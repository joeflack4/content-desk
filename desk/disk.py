"""The space on your own computer: a folder with git, SQLite, and the `gh` command.

Other agents work in the same checkout. So a commit has only the files it's about, leaves whatever else is changed or
staged alone, and waits when the checkout isn't on its branch, has unpushed commits, or is in the middle of something.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from . import backup, db, github, planning, settings, sync
from .backup import TEXT, Later
from .space import PLAN, Space

QUIET = 180        # seconds without a change


class DiskFiles:
    def __init__(self, root: Path, data: Path, set_: settings.Settings):
        self.root, self.data, self.branch = root, data, set_.branch
        self.who = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", set_.commit_as.get("name")), ("EMAIL", set_.commit_as.get("email"))) if v}
        self.busy = threading.Lock()     # one commit at a time

    # ---------- reading and writing ----------
    def ask(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), "-c", "core.quotepath=off", *args], check=True, capture_output=True, text=True).stdout

    def list(self, only: list[str] | None = None) -> dict[str, tuple[int, int]]:
        out = {}
        for path in self.ask("ls-files", "-co", "--exclude-standard", "-z", "--", *(only or [])).split("\0"):
            if path:
                try:
                    st = (self.root / path).stat()
                except FileNotFoundError:
                    continue
                out[path] = (st.st_size, st.st_mtime_ns)
        return out

    def fetch(self, paths) -> None:
        pass

    def exists(self, path: str) -> bool:
        return (self.root / path).exists()

    def read(self, path: str) -> str:
        return (self.root / path).read_text(encoding="utf-8", errors="replace")

    def get(self, path: str) -> str | None:
        return self.read(path) if self.exists(path) else None

    def write(self, path: str, text: str, whole: bool = False) -> None:
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        if whole:
            tmp = p.with_suffix(".tmp")
            tmp.write_text(text)
            tmp.replace(p)
        else:
            p.write_text(text)

    def delete(self, path: str) -> None:
        (self.root / path).unlink()

    def trash(self, path: str, text: str) -> str:
        trash = self.data / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        copy = trash / f"{datetime.now():%Y%m%d-%H%M%S-%f} {path.replace('/', '_')}"
        copy.write_text(text)
        return str(copy)

    def link(self, path: str) -> None:
        return None

    def dates(self, only: list[str] | None = None) -> dict[str, str]:
        """A file's own time is only when it was checked out."""
        out: dict[str, str] = {}
        if not self.ask("rev-list", "-n1", "--all").strip():            # nothing committed yet
            return out
        when = ""
        for line in self.ask("log", "--format=%x01%cI", "--name-only", "--", *(only or [])).splitlines():
            if line.startswith("\x01"):
                when = datetime.fromisoformat(line[1:]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            elif line:
                out.setdefault(line, when)
        return out

    def changed(self, only: list[str] | None = None) -> set[str]:
        return {line[3:].strip('"') for line in self.ask("status", "--porcelain", "-uall", "--", *(only or [])).splitlines()}

    # ---------- committing ----------
    def git(self, *args: str) -> str:
        try:
            r = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, timeout=90, env={**os.environ, **self.who, "GIT_TERMINAL_PROMPT": "0", "GIT_LITERAL_PATHSPECS": "1"})
        except subprocess.TimeoutExpired:
            raise Later(f"git {args[0]} took too long") from None
        if r.returncode:
            raise Later(f"git {args[0]}: {(r.stderr or r.stdout).strip()[:200]}")
        return r.stdout

    def uncommitted(self, folders: list[str]) -> list[dict]:
        out = []
        for row in self.git("status", "--porcelain", "--no-renames", "-uall", "-z", "--", *folders).split("\0") if folders else []:
            if row:
                code, path = row[:2], row[3:]
                out.append({"path": path, "kind": "deleted" if "D" in code else "new" if code[0] in "?A" else "changed", "text": Path(path).suffix.lower() in TEXT})
        return out

    def waiting(self) -> list[dict]:
        return []                # texts wait for the Commit button here, and planning.json has its own message

    def pushes(self) -> bool:
        return "origin" in self.git("remote").split()

    def pull(self, force: bool = False) -> None:
        """You, or your agents, pull. The app only reads what's there."""

    def ready(self) -> None:
        """Stops when a commit now could mix with somebody else's work."""
        if self.git("rev-parse", "--abbrev-ref", "HEAD").strip() != self.branch:
            raise Later(f"The content folder isn't on the {self.branch} branch")
        folder = self.root / self.git("rev-parse", "--git-dir").strip()
        if any((folder / x).exists() for x in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "index.lock")):
            raise Later("Another git command is at work in the content folder")

    def forward(self, s) -> str:
        """Takes over what's new on GitHub, and returns its commit. Files that are changed here are never overwritten."""
        git, plan = self.git, self.root / PLAN
        planning.load(s)
        planning.save(s)
        head, there = git("rev-parse", "HEAD").strip(), git("rev-parse", f"origin/{self.branch}").strip()
        if git("merge-base", head, there).strip() != head:
            raise Later("The content folder has commits that aren't on GitHub yet")
        if head != there:
            ours = plan.read_text()
            base, theirs = (git("show", f"{x}:{PLAN}") if git("ls-tree", x, "--", PLAN).strip() else "" for x in (head, there))
            changed = theirs != base
            if changed:
                plan.write_text(base)        # git only moves forward over a file that's as it was
            try:
                git("merge", "-q", "--ff-only", there)
            except Later:
                plan.write_text(ours)
                both = sorted({x["path"] for x in self.uncommitted(["."])} & set(git("diff", "--name-only", "-z", head, there).split("\0")) - {PLAN})
                if both:                              # planning.json can be merged item by item, a text can't
                    raise Later(f"{both[0]} was also changed on GitHub. Bring the two together first, in a terminal or with an agent") from None
                raise
            if changed:
                plan.write_text(json.dumps(backup.merge(*(json.loads(x or "{}") for x in (base, ours, theirs)))))
                planning.load(s)
                planning.save(s)
        return there

    def record(self, paths: list[str], message: str) -> str:
        """Commits these files and no others, also when others are staged."""
        try:
            self.git("add", "-A", "--", *paths)
            self.git("commit", "-q", "--only", "-m", message, "--", *paths)
        except Later:
            self.git("reset", "-q", "--", *paths)
            raise
        return self.git("rev-parse", "HEAD").strip()

    def send(self, mine: str, there: str, paths: list[str]) -> None:
        try:
            self.git("push", "-q", "origin", f"{mine}:refs/heads/{self.branch}")
        except Later:
            with db.LOCK:                             # take the commit back, so that the next round starts clean
                self.git("update-ref", f"refs/heads/{self.branch}", there, mine)
                self.git("reset", "-q", "--", *paths)
            raise

    def save_decisions(self) -> bool:
        changed = lambda: self.git("status", "--porcelain", "--", PLAN).strip()
        with self.busy:
            if not changed():
                return False
            self.ready()
            self.git("fetch", "-q", "origin", self.branch)
            with db.session() as s:                   # nobody changes the file meanwhile
                there = self.forward(s)
                if not changed():
                    return False                      # GitHub already had the same
                mine = self.record([PLAN], backup.MESSAGE)
            self.send(mine, there, [PLAN])
        return True

    def commit(self, paths: list[str], message: str) -> bool:
        with self.busy:
            self.ready()
            pushes = self.pushes()
            if pushes:
                self.git("fetch", "-q", "origin", self.branch)
            with db.session() as s:
                there = self.forward(s) if pushes else ""
                mine = self.record(paths, message)
            if pushes:
                self.send(mine, there, paths)
        return pushes


class Local(Space):
    shows_media = True

    def __init__(self):
        self.root, self.data = settings.content_folder(), settings.data_folder()
        self._settings = settings.Settings.read(self.root)       # a change to them counts after a restart
        self.repo = self._settings.github
        self.files = DiskFiles(self.root, self.data, self._settings)
        self.example = os.environ.get("DESK_ISSUES")
        self.talking = threading.Lock()
        self._engine = None

    settings = property(lambda self: self._settings)

    def read_settings(self, kind):
        return kind.read(self.root)

    @property
    def offline(self) -> bool:
        return not self.repo or bool(os.environ.get("DESK_NO_GITHUB"))

    @property
    def place(self) -> str:
        home = Path.home()
        return f"~/{self.root.relative_to(home)}" if self.root.is_relative_to(home) else str(self.root)

    @property
    def engine(self):
        if self._engine is None:
            self.data.mkdir(parents=True, exist_ok=True)
            self._engine = create_engine(f"sqlite:///{self.data / 'content.db'}", connect_args={"timeout": 30})

            @event.listens_for(self._engine, "connect")
            def setup(con, _):
                con.execute("PRAGMA foreign_keys=ON")
                con.execute("PRAGMA journal_mode=WAL")
        return self._engine

    def close(self) -> None:
        """Lets go of the database, so that its file can be replaced."""
        if self._engine:
            self._engine.dispose()
            self._engine = None

    @contextmanager
    def session(self):
        with db.LOCK, Session(self.engine, expire_on_commit=False) as s:
            with s.begin():
                yield s

    def sync(self, force: bool) -> dict:
        return sync.run(force=force, offline=self.offline)

    def graphql(self, query: str, variables: dict) -> dict:
        """Through the `gh` command, which is signed in already."""
        try:
            r = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=json.dumps({"query": query, "variables": variables}), capture_output=True, text=True, timeout=90)
        except FileNotFoundError:
            raise github.GithubError("The gh command isn't installed") from None
        except subprocess.TimeoutExpired:
            raise github.GithubError("GitHub took too long to answer") from None
        try:
            d = json.loads(r.stdout or "{}")
        except ValueError:
            d = {}
        return github.checked(d, r.stderr.strip() if r.returncode else "")


class Saver(threading.Thread):
    """Commits planning.json and pushes it, a few minutes after the last change."""

    def __init__(self, space: Local):
        super().__init__(daemon=True)
        self.plan = space.root / PLAN
        self.stop = threading.Event()

    def run(self) -> None:
        told = ""
        while not self.stop.wait(30):
            problem = ""
            try:
                if time.time() - self.plan.stat().st_mtime < QUIET:
                    continue
                if backup.save():
                    print(db.now(), "Priorities and blasts pushed to GitHub", flush=True)
            except Exception as e:                # it must never stop trying
                problem = str(e) if isinstance(e, Later) else repr(e)
            if problem != told:
                told = problem
                if problem:
                    print(db.now(), f"Priorities not pushed yet: {problem}", flush=True)
                with db.session() as s:
                    db.put(s, "backup_error", problem)
