"""Commits planning.json and pushes it, a few minutes after the last change.

Other agents work in the same checkout. So this commits that one file only, leaves whatever else is changed or
staged alone, and waits when the checkout isn't on its branch, has unpushed commits, or is in the middle of something.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time

from . import db, planning
from .vocab import REPO, SET

QUIET = 180        # seconds without a change
WHO = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", SET.commit_as.get("name")), ("EMAIL", SET.commit_as.get("email"))) if v}
BRANCH = SET.branch


class Later(Exception):
    """Not now, in plain words. It's tried again."""


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, timeout=90, env={**os.environ, **WHO, "GIT_TERMINAL_PROMPT": "0"})
    if r.returncode:
        raise Later(f"git {args[0]}: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


def merge(base: dict, ours: dict, theirs: dict) -> dict:
    """Item by item: whoever changed it wins. If both did, the choice made in the app does."""
    def each(b: dict, o: dict, t: dict) -> dict:
        out = {k: (o if o.get(k) != b.get(k) else t).get(k) for k in [*t, *(k for k in o if k not in t)]}
        return {k: v for k, v in out.items() if v is not None}
    slugs = lambda d: {b["slug"]: b for b in d.get("blasts", [])}
    links = lambda d: {tuple(x): x for x in d.get("links", [])}
    return {"items": each(*(d.get("items", {}) for d in (base, ours, theirs))), "ideas": each(*(d.get("ideas", {}) for d in (base, ours, theirs))),
            "blasts": list(each(slugs(base), slugs(ours), slugs(theirs)).values()), "links": list(each(links(base), links(ours), links(theirs)).values())}


def save() -> bool:
    """One round. True when something was pushed."""
    path = str(planning.PATH.relative_to(REPO))
    if not git("status", "--porcelain", "--", path).strip():
        return False
    if git("rev-parse", "--abbrev-ref", "HEAD").strip() != BRANCH:
        raise Later(f"The content folder isn't on the {BRANCH} branch")
    folder = REPO / git("rev-parse", "--git-dir").strip()
    if any((folder / x).exists() for x in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "index.lock")):
        raise Later("Another git command is at work in the content folder")
    git("fetch", "-q", "origin", BRANCH)
    with db.session() as s:                       # nobody changes the file meanwhile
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
                planning.PATH.write_text(base)    # git only moves forward over a file that's as it was
            try:
                git("merge", "-q", "--ff-only", there)
            except Later:
                planning.PATH.write_text(ours)
                raise
            if changed:
                planning.PATH.write_text(json.dumps(merge(*(json.loads(x or "{}") for x in (base, ours, theirs)))))
                planning.load(s)
                planning.save(s)
        if not git("status", "--porcelain", "--", path).strip():
            return False                          # GitHub already had the same
        git("add", "--", path)
        git("commit", "-q", "--only", "-m", "Content Desk: priorities, statuses and blasts", "--", path)
        mine = git("rev-parse", "HEAD").strip()
    try:
        git("push", "-q", "origin", f"{mine}:refs/heads/{BRANCH}")
    except (Later, subprocess.TimeoutExpired):
        with db.LOCK:                             # take the commit back, so that the next round starts clean
            git("update-ref", f"refs/heads/{BRANCH}", there, mine)
            git("reset", "-q", "--", path)
        raise
    return True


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
