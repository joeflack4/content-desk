"""What the web app calls for a team. It checks first that the account is in it: nothing here does."""
from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path
from typing import Callable

import yaml
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .. import backup, db, push, settings, space, sync
from ..github import GithubError, Refused
from ..models import Base, Issue, Item, LabelChange
from ..space import CONFIG, OPEN, Conflict, Problem, Space
from .files import TableFiles, iso, readable, too_much
from .provider import Provider, blob_sha
from .schema import StoreEdit, StoreFile, lock, name, newest

log = logging.getLogger("desk.team")
TALKING: dict[int, threading.Lock] = defaultdict(threading.Lock)
FRESH = 300         # seconds. A team that was read this recently isn't read again when it's opened
LEASE = 150         # seconds. Longer than a request may take: then a send that died no longer stops the next one


class Team(Space):
    """Made for one request, and cheap: nothing is read until it's needed."""
    offline = property(lambda self: not (self.provider and self.provider.repo))
    who = property(lambda self: self._who)
    refused = False             # the provider no longer lets us in

    def __init__(self, engine: Engine, team_id: int, provider: Provider | None, who: tuple[int | None, str] = (None, ""),
                 later: Callable[[int], object] | None = None):
        self.later = later                      # has somebody send what waits, though no page is open
        self.engine = engine.execution_options(schema_translate_map={None: name(team_id)})
        self.id, self.provider, self._who = team_id, provider, who
        self.files = TableFiles(self, provider)
        self.talking = TALKING[team_id]
        self._read: tuple[str, settings.Settings] | None = None

    @contextmanager
    def session(self):
        """Inside another session of the same team it's that one: a second would wait for the first forever."""
        if (outer := OPEN.get()) and outer[0] == self.id:
            yield outer[1]
            return
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            try:
                lock(s, self.id)
            except OperationalError as e:
                if getattr(e.orig, "sqlstate", "") == "55P03":
                    raise Conflict("Somebody in your team is saving something large. Try again in a moment") from None
                raise
            before = OPEN.set((self.id, s))
            try:
                yield s
            finally:
                OPEN.reset(before)
        if self.later and self.provider and s.info.get("queued"):      # only now it's saved
            self.later(self.id)

    @property
    def settings(self) -> settings.Settings:
        raw = self.files.get(CONFIG) or ""
        if not self._read or self._read[0] != raw:
            self._read = raw, self.parsed(settings.Settings, raw)
        return self._read[1]

    def read_settings(self, kind):
        return self.parsed(kind, self.files.get(CONFIG) or "")

    @staticmethod
    def parsed(kind, raw: str):
        try:
            return kind.parse(raw, Path(CONFIG))
        except (SystemExit, yaml.YAMLError, TypeError, ValueError, AttributeError) as e:      # locally the first ends the program. A server goes on
            raise Problem(str(e) if isinstance(e, SystemExit) else f"{CONFIG} can't be read. Check how it's written") from None

    @cached_property
    def repo(self) -> str:
        return self.provider.repo if self.provider else self.settings.github

    @property
    def place(self) -> str:
        return self.repo or "the folder of this team"

    def sync(self, force: bool) -> dict:
        return pull(self, force)

    def graphql(self, query: str, variables: dict) -> dict:
        if self.offline:
            raise GithubError("This team isn't connected to GitHub")
        try:
            return self.provider.graphql(query, variables)
        except Refused:
            self.refused = True
            raise


def open_space(engine: Engine, team_id: int, connection: Provider | None = None, who: tuple[int | None, str] = (None, ""),
               later: Callable[[int], object] | None = None) -> Team:
    """`engine`: from schema.connect. `connection`: None if the team has none. `who`: the account and its name."""
    return Team(engine, team_id, connection, who, later)


def remember(here: Team) -> None:
    """The limits that GitHub told, for the usage page."""
    if here.provider and here.provider.limits:
        with here.session() as s:
            db.put(s, "limits", json.dumps({**json.loads(db.get(s, "limits") or "{}"), **here.provider.limits}))


def pull(here: Team, force: bool = False, always: bool = True) -> dict | None:
    """Reads what's new in the files and issues. `always=False` is for opening a team: None if it was read a moment ago."""
    with space.use(here):
        if not (always or force):
            with db.session() as s:
                if time.time() - float(db.get(s, "last_pull") or 0) < FRESH:
                    return None
                db.put(s, "last_pull", str(time.time()))        # now, so that a second page doesn't do it too
        try:
            r = sync.run(force=force, offline=here.offline)
        except GithubError as e:
            with db.session() as s:
                db.put(s, "github_error", str(e))
            raise Problem(str(e)) from None
        except (yaml.YAMLError, json.JSONDecodeError):
            raise Problem("One of the team's .yml or .json files can't be read. Check the ones that were changed last") from None
        finally:
            remember(here)
        with db.session() as s:
            db.put(s, "last_pull", str(time.time()))
        log.info("team %s: read %s of %s files, %s issues changed", here.id, r["files"]["read"], r["files"]["files"], (r["github"] or {}).get("changed", 0))
        return r


def flush(here: Team) -> dict:
    """Sends every change that waits: files in one commit, then labels. {committed, labels, error, waiting}. Safe to call often: with nothing to send it's one look at the database.

    `waiting`: something is left, and it's worth trying again. A file that was changed in both places isn't: that needs a person."""
    return send(here)[0]


def send(here: Team) -> tuple[dict, bool]:
    """`flush`, and whether trying again by itself can help: not when a person has to do something first.

    One at a time for each team, also across servers: a second one leaves it to the first, and is told to come back."""
    out: dict = {"committed": False, "labels": 0, "error": None, "waiting": False}
    again = False
    if not here.provider:
        return out, again
    with space.use(here):
        mine = ""
        with db.session() as s:
            waits = bool(here.files.changed()), not here.offline and bool(s.scalar(select(func.count()).select_from(LabelChange)))
            if any(waits) and float(db.get(s, "flushing") or 0) < time.time():
                mine = str(time.time() + LEASE)
                db.put(s, "flushing", mine)
        if not any(waits):
            return out, again
        if not mine:
            out["waiting"] = True
            return out, True
        try:
            if waits[0]:
                try:
                    r = here.files.push()
                    out["committed"] = bool(r["sent"])
                    if n := len(r["conflicts"]):
                        out["error"] = f"{r['conflicts'][0]}{f' and {n - 1} more' if n > 1 else ''} {'was' if n == 1 else 'were'} also changed on GitHub. Choose which version to keep"
                except (backup.Later, Problem, GithubError) as e:
                    out["error"], out["waiting"] = str(e), True
                    # A Problem needs a person, except a busy team. So does a connection that was withdrawn
                    again = not (isinstance(e, Refused) or isinstance(e.__cause__, Refused) or isinstance(e, Problem) and not isinstance(e, Conflict))
                with db.session() as s:
                    db.put(s, "backup_error", out["error"] or "")
            if waits[1]:
                out["labels"], error = push.push()
                out["error"], out["waiting"] = out["error"] or error, out["waiting"] or bool(error)
                again = again or bool(error) and not here.refused
            remember(here)
        finally:
            with db.session() as s:
                if db.get(s, "flushing") == mine:
                    db.put(s, "flushing", "")
    log.info("team %s: files %s, %s issues labelled%s", here.id, "sent" if out["committed"] else "not sent", out["labels"], ", with a problem" if out["error"] else "")
    return out, again


def usage(here: Team) -> dict:
    """{files, text_bytes, limits: {core, graphql: {limit, remaining, used, reset}}}: the last are as GitHub told them last time."""
    with here.session() as s:
        return {**here.files.usage(), "limits": json.loads(db.get(s, "limits") or "{}")}


# ---------- moving in ----------
def load_local(here: Team, folder: Path, sqlite_file: Path, commit: str = "HEAD") -> dict[str, int]:
    """Copies a local installation into an empty team, in one transaction. Reads only: the folder and the database stay as they are.

    `commit` has to be one that's on GitHub if the team is, or will be, connected. What's different in the folder waits to be
    committed. Posts, blasts and the rest keep their ids and numbers. Returns, and logs, only how many there were."""
    folder = Path(folder)
    git = lambda *a, **k: subprocess.run(["git", "-C", str(folder), *a], check=True, capture_output=True, **k).stdout
    commit = git("rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip()
    files = {}
    for row in git("ls-tree", "-r", "-l", "-z", "--full-tree", commit).decode().split("\0"):
        if row:
            (mode, kind, sha, size), path = row.partition("\t")[0].split(), row.partition("\t")[2]
            if kind == "blob" and mode != "120000":
                files[path] = sha, int(size)
    texts = contents(git, {p: sha for p, (sha, size) in files.items() if readable(p, size)})
    dates = {}
    when = ""
    for row in git("-c", "core.quotepath=off", "log", "--format=%x01%ct", "--name-only", commit).decode().splitlines():
        if row.startswith("\x01"):
            when = iso(int(row[1:]) * 10**9)
        elif row:
            dates.setdefault(row, when)
    changed = [p for p in (git("diff", "--name-only", "--no-renames", "-z", commit) + git("ls-files", "-o", "--exclude-standard", "-z")).decode().split("\0") if p]
    edits, left = {}, 0
    for p in dict.fromkeys(changed):
        at = folder / p
        if at.is_symlink() or at.exists() and not readable(p, at.stat().st_size) or not at.exists() and p not in files:
            left += 1
            continue
        edits[p] = at.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n") if at.exists() else None
    too_much(len(files) + len(edits), sum(len((t or "").encode()) for t in [*texts.values(), *edits.values()]))

    old = create_engine(f"sqlite:///file:{sqlite_file}?mode=ro&uri=true")
    n: dict[str, int] = {}
    try:
        with old.connect() as con, space.use(here), db.session() as s:
            if con.scalar(text("SELECT version_num FROM alembic_version")) != newest():
                raise Problem("The local database is of another version. Start the local app once, or update this one")
            if any(s.scalar(select(func.count()).select_from(m)) for m in (Item, Issue, StoreFile, StoreEdit)):
                raise Problem("This team isn't empty")
            for table in Base.metadata.sorted_tables:
                rows = [dict(r) for r in con.execute(table.select()).mappings()]
                if table.name == "sync_state":
                    rows = [r for r in rows if r["key"] != "rules"]          # so that all files are read once, which checks them
                for k in range(0, len(rows), 1000):
                    s.execute(table.insert(), rows[k:k + 1000])
                n[table.name] = len(rows)
                if "id" in table.c and rows:                                  # the next one comes after these
                    s.execute(text(f"SELECT setval(pg_get_serial_sequence('{name(here.id)}.{table.name}', 'id'), :top)"), {"top": max(r["id"] for r in rows)})
            here.files.store(s, [{"path": p, "size": size, "sha": sha, "text": texts.get(p), "committed_at": dates.get(p) or db.now()} for p, (sha, size) in files.items()])
            now = time.time_ns()
            rows = [{"path": p, "text": t, "base_sha": files[p][0] if p in files else None, "edited_at": (folder / p).stat().st_mtime_ns if t is not None else now} for p, t in edits.items()
                    if t is None or p not in files or blob_sha(t) != files[p][0]]
            if rows:
                s.execute(StoreEdit.__table__.insert(), rows)
            db.put(s, "head", commit)
            s.info.pop("files", None)
    finally:
        old.dispose()
    n |= {"stored files": len(files), "with their text": sum(t is not None for t in texts.values()), "uncommitted texts": len(rows), "uncommitted others, left out": left}
    log.info("team %s: moved in, %s", here.id, ", ".join(f"{v} {k}" for k, v in n.items()))
    return n


def contents(git, shas: dict[str, str]) -> dict[str, str | None]:
    """The texts of many files in one go."""
    if not shas:
        return {}
    raw = git("cat-file", "--batch", input="\n".join(shas.values()).encode())
    out, at = {}, 0
    for path in shas:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[2])
        body = raw[end + 1:end + 1 + size]
        at = end + size + 2
        try:
            out[path] = None if b"\0" in body else body.decode()
        except UnicodeDecodeError:
            out[path] = None
    return out
