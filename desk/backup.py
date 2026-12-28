"""Commits planning.json and pushes it, a few minutes after the last change. Texts too, but only when you press the button.

Other agents work in the same checkout. So this commits only the files it's about, leaves whatever else is changed or
staged alone, and waits when the checkout isn't on its branch, has unpushed commits, or is in the middle of something.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from . import db, planning
from .vocab import REPO, SET

QUIET = 180        # seconds without a change
WHO = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", SET.commit_as.get("name")), ("EMAIL", SET.commit_as.get("email"))) if v}
BRANCH = SET.branch
BUSY = threading.Lock()     # one commit at a time
TEXT = {".md", ".txt", ".yml", ".yaml", ".json"}


class Later(Exception):
    """Not now, in plain words. It's tried again."""


def git(*args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, timeout=90, env={**os.environ, **WHO, "GIT_TERMINAL_PROMPT": "0", "GIT_LITERAL_PATHSPECS": "1"})
    except subprocess.TimeoutExpired:
        raise Later(f"git {args[0]} took too long") from None
    if r.returncode:
        raise Later(f"git {args[0]}: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


def merge(base: dict, ours: dict, theirs: dict) -> dict:
    """Item by item: whoever changed it wins. If both did, the choice made in the app does."""
    def each(b: dict, o: dict, t: dict) -> dict:
        out = {k: (o if o.get(k) != b.get(k) else t).get(k) for k in [*t, *(k for k in o if k not in t)]}
        return {k: v for k, v in out.items() if v is not None}
    slugs = lambda d: {b["slug"]: b for b in d.get("blasts", [])}
    settled = lambda d: {(x[0], x[1]): x for x in d.get("unlinked", [])}
    links = lambda d: {tuple(x): x for x in d.get("links", [])}
    top = [d.get("last_id", {}) for d in (ours, theirs)]
    return {"last_id": {k: max(t.get(k, 0) for t in top) for k in ("item", "blast")}, "items": each(*(d.get("items", {}) for d in (base, ours, theirs))), "ideas": each(*(d.get("ideas", {}) for d in (base, ours, theirs))),
            "manual_order": merge_order(*(d.get("manual_order", []) for d in (base, ours, theirs))), "blasts": list(each(slugs(base), slugs(ours), slugs(theirs)).values()), "links": list(each(links(base), links(ours), links(theirs)).values()), "unlinked": list(each(settled(base), settled(ours), settled(theirs)).values())}


def merge_order(base: list, ours: list, theirs: list) -> list:
    """The order isn't merged row by row, which would mix two orders into one that nobody chose. If blasts were moved in
    the app, its order counts, else the other one. A blast that's missing from it gets its place when it's saved."""
    was, now = [x for x in base if x in ours], [x for x in ours if x in base]
    return ours if was != now or not theirs else theirs


def remote() -> bool:
    return "origin" in git("remote").split()


def ready() -> None:
    """Stops when a commit now could mix with somebody else's work."""
    if git("rev-parse", "--abbrev-ref", "HEAD").strip() != BRANCH:
        raise Later(f"The content folder isn't on the {BRANCH} branch")
    folder = REPO / git("rev-parse", "--git-dir").strip()
    if any((folder / x).exists() for x in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "index.lock")):
        raise Later("Another git command is at work in the content folder")


def forward(s) -> str:
    """Takes over what's new on GitHub, and returns its commit. Files that are changed here are never overwritten."""
    path = str(planning.PATH.relative_to(REPO))
    planning.load(s)
    planning.save(s)
    head, there = git("rev-parse", "HEAD").strip(), git("rev-parse", f"origin/{BRANCH}").strip()
    if git("merge-base", head, there).strip() != head:
        raise Later("The content folder has commits that aren't on GitHub yet")
    if head != there:
        ours = planning.PATH.read_text()
        base, theirs = (git("show", f"{x}:{path}") if git("ls-tree", x, "--", path).strip() else "" for x in (head, there))
        changed = theirs != base
        if changed:
            planning.PATH.write_text(base)        # git only moves forward over a file that's as it was
        try:
            git("merge", "-q", "--ff-only", there)
        except Later:
            planning.PATH.write_text(ours)
            both = sorted({x["path"] for x in uncommitted(["."])} & set(git("diff", "--name-only", "-z", head, there).split("\0")) - {path})
            if both:                              # planning.json can be merged item by item, a text can't
                raise Later(f"{both[0]} was also changed on GitHub. Bring the two together first, in a terminal or with an agent") from None
            raise
        if changed:
            planning.PATH.write_text(json.dumps(merge(*(json.loads(x or "{}") for x in (base, ours, theirs)))))
            planning.load(s)
            planning.save(s)
    return there


def record(paths: list[str], message: str) -> str:
    """Commits these files and no others, also when others are staged."""
    try:
        git("add", "-A", "--", *paths)
        git("commit", "-q", "--only", "-m", message, "--", *paths)
    except Later:
        git("reset", "-q", "--", *paths)
        raise
    return git("rev-parse", "HEAD").strip()


def send(mine: str, there: str, paths: list[str]) -> None:
    try:
        git("push", "-q", "origin", f"{mine}:refs/heads/{BRANCH}")
    except Later:
        with db.LOCK:                             # take the commit back, so that the next round starts clean
            git("update-ref", f"refs/heads/{BRANCH}", there, mine)
            git("reset", "-q", "--", *paths)
        raise


def save() -> bool:
    """One round for planning.json. True when something was pushed."""
    path = str(planning.PATH.relative_to(REPO))
    changed = lambda: git("status", "--porcelain", "--", path).strip()
    with BUSY:
        if not changed():
            return False
        ready()
        git("fetch", "-q", "origin", BRANCH)
        with db.session() as s:                   # nobody changes the file meanwhile
            there = forward(s)
            if not changed():
                return False                      # GitHub already had the same
            mine = record([path], "Content Desk: priorities, statuses and blasts")
        send(mine, there, [path])
    return True


# ---------- the texts of one blast, when you press the button ----------
def uncommitted(folders: list[str]) -> list[dict]:
    """What's changed in these folders since the last commit, by the app, the chat or anybody else."""
    out = []
    for row in git("status", "--porcelain", "--no-renames", "-uall", "-z", "--", *folders).split("\0") if folders else []:
        if row:
            code, path = row[:2], row[3:]
            out.append({"path": path, "kind": "deleted" if "D" in code else "new" if code[0] in "?A" else "changed", "text": Path(path).suffix.lower() in TEXT})
    return out


def commit_texts(folders: list[str], paths: list[str], name: str) -> str:
    """Commits the files that were chosen, and pushes them if there's somewhere to push to. Returns what to tell."""
    with BUSY:
        if not paths or not set(paths) <= {x["path"] for x in uncommitted(folders)}:
            raise Later("These files have changed since. Look at the list again")
        ready()
        pushes = remote()
        if pushes:
            git("fetch", "-q", "origin", BRANCH)
        names = list(dict.fromkeys(Path(x).name for x in paths))
        message = f"{name}: {', '.join(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else "")
        with db.session() as s:
            there = forward(s) if pushes else ""
            mine = record(paths, message)
        if pushes:
            send(mine, there, paths)
    return f"{'Committed and pushed' if pushes else 'Committed'} {len(paths)} {'file' if len(paths) == 1 else 'files'}"


class Saver(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.stop = threading.Event()

    def run(self) -> None:
        told = ""
        while not self.stop.wait(30):
            problem = ""
            try:
                if time.time() - planning.PATH.stat().st_mtime < QUIET:
                    continue
                if save():
                    print(db.now(), "Priorities and blasts pushed to GitHub", flush=True)
            except Exception as e:                # it must never stop trying
                problem = str(e) if isinstance(e, Later) else repr(e)
            if problem != told:
                told = problem
                if problem:
                    print(db.now(), f"Priorities not pushed yet: {problem}", flush=True)
                with db.session() as s:
                    db.put(s, "backup_error", problem)
