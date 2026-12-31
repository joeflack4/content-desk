"""A team's content folder, kept in its schema: the files as the provider has them, and what the app changed since.

A change to a file is part of the same transaction as the change to the posts, so both are saved, or neither. What was
read stays with the open session (`Seen`), so that one request asks the database for a few lists, not for each file."""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from .. import backup, db, planning, space
from ..backup import TEXT, Later
from ..github import GithubError
from ..space import PLAN, Problem
from .provider import Entry, Listing, Moved, Provider, blob_sha
from .schema import StoreEdit, StoreFile, Trash

LARGE = 1_000_000               # bytes. A longer text isn't kept, only its size
MOST_TEXT, MOST_FILES = 30_000_000, 20_000
CHUNK = 5_000                   # paths in a query


def readable(path: str, size: int) -> bool:
    return Path(path).suffix.lower() in TEXT and size <= LARGE


def under(path: str, only: list[str] | None) -> bool:
    return not only or any(o in (".", "") or path == o or path.startswith(o + "/") for o in only)


def iso(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def too_much(files: int, size: int) -> None:
    if files > MOST_FILES:
        raise Problem(f"That's {files:,} files. A team can have up to {MOST_FILES:,}")
    if size > MOST_TEXT:
        raise Problem(f"That's {size / 1e6:.0f} MB of text. A team can have up to {MOST_TEXT / 1e6:.0f} MB")


class Seen:
    """What this session has read already."""

    def __init__(self, edits: dict[str, StoreEdit]):
        self.edits = edits                                       # all of them: there are few
        self.rows: dict | None = None                            # {path: (size, sha, committed_at, whether its text is here)}, once all are needed
        self.texts: dict[str, str | None] = {}
        self.names: dict[str, set[str]] = {}                     # {folder: what's in it}


class TableFiles:
    def __init__(self, here: space.Space, provider: Provider | None):
        self.space, self.provider = here, provider

    @contextmanager
    def at(self):
        with self.space.session() as s:
            if "files" not in s.info:
                s.info["files"] = Seen({e.path: e for e in s.execute(select(StoreEdit.path, StoreEdit.text, StoreEdit.base_sha, StoreEdit.edited_at))})
            yield s, s.info["files"]

    # ---------- reading ----------
    def rows(self, s, seen: Seen) -> dict:
        if seen.rows is None:
            seen.rows = {p: (size, sha, at, has) for p, size, sha, at, has in s.execute(select(StoreFile.path, StoreFile.size, StoreFile.sha, StoreFile.committed_at, StoreFile.text.is_not(None)))}
        return seen.rows

    def list(self, only: list[str] | None = None) -> dict[str, tuple[int, int]]:
        with self.at() as (s, seen):
            out = {p: (r[0], int(r[1][:15], 16)) for p, r in self.rows(s, seen).items() if under(p, only)}
            for p, e in seen.edits.items():
                if e.text is None:
                    out.pop(p, None)
                elif under(p, only):
                    out[p] = (len(e.text.encode()), e.edited_at)
            return out

    def fetch(self, paths: Iterable[str]) -> None:
        with self.at() as (s, seen):
            want = sorted({p for p in paths if p not in seen.texts and p not in seen.edits})
            seen.texts |= dict.fromkeys(want)
            if seen.rows is not None:
                want = [p for p in want if p in seen.rows]
            for n in range(0, len(want), CHUNK):
                for path, text in s.execute(select(StoreFile.path, StoreFile.text).where(StoreFile.path.in_(want[n:n + CHUNK]))):
                    seen.texts[path] = (text or "").replace("\r\n", "\n")       # as when a file is opened. `write` refuses the ones without a text

    def get(self, path: str) -> str | None:
        with self.at() as (_, seen):
            if e := seen.edits.get(path):
                return e.text
            self.fetch([path])
            return seen.texts[path]

    def read(self, path: str) -> str:
        if (text := self.get(path)) is None:
            raise FileNotFoundError(path)
        return text

    def exists(self, path: str) -> bool:
        with self.at() as (s, seen):
            if e := seen.edits.get(path):
                if e.text is not None:
                    return True
            elif seen.texts.get(path) is not None:
                return True
            folder, _, name = path.rpartition("/")
            if folder not in seen.names:
                gone = {p for p, e in seen.edits.items() if e.text is None}
                rest = StoreFile.path if not folder else func.substr(StoreFile.path, len(folder) + 2)
                q = select(func.split_part(rest, "/", 1)).distinct()
                if folder:
                    q = q.where(StoreFile.path.startswith(folder + "/", autoescape=True))
                if gone:
                    q = q.where(StoreFile.path.not_in(gone))
                seen.names[folder] = set(s.scalars(q))
            head = folder + "/" if folder else ""
            return name in seen.names[folder] or any(e.text is not None and p.startswith(f"{head}{name}/") for p, e in seen.edits.items())

    def dates(self, only: list[str] | None = None) -> dict[str, str]:
        with self.at() as (s, seen):
            return {p: r[2] for p, r in self.rows(s, seen).items() if under(p, only)}

    def changed(self, only: list[str] | None = None) -> set[str]:
        with self.at() as (_, seen):
            return {p for p in seen.edits if under(p, only)}

    def uncommitted(self, folders: list[str]) -> list[dict]:
        with self.at() as (s, seen):
            mine = sorted(p for p in seen.edits if under(p, folders)) if folders else []
            have = self.shas(s, mine)
            return [{"path": p, "kind": "deleted" if seen.edits[p].text is None else "changed" if p in have else "new", "text": True} for p in mine]

    def shas(self, s, paths: Iterable[str]) -> dict[str, str]:
        return dict(s.execute(select(StoreFile.path, StoreFile.sha).where(StoreFile.path.in_(list(paths)))).all())

    def usage(self) -> dict[str, int]:
        with self.at() as (s, seen):
            files, size = s.execute(select(func.count(), func.coalesce(func.sum(StoreFile.size).filter(StoreFile.text.is_not(None)), 0)).select_from(StoreFile)).one()
            return {"files": files + sum(e.base_sha is None for e in seen.edits.values()), "text_bytes": int(size) + sum(len((e.text or "").encode()) for e in seen.edits.values())}

    # ---------- changing ----------
    def edit(self, s, seen: Seen, path: str, text: str | None, base: str | None) -> None:
        row = {"path": path, "text": text, "base_sha": base, "edited_at": time.time_ns()}
        q = insert(StoreEdit).values(row)
        s.execute(q.on_conflict_do_update(index_elements=["path"], set_={k: q.excluded[k] for k in ("text", "base_sha", "edited_at")}))
        s.info["queued"] = True                 # something waits to be sent: see Team.session
        seen.edits[path] = StoreEdit(**row)
        seen.names.clear()

    def forget(self, s, seen: Seen, paths: Iterable[str]) -> None:
        """These are as the provider has them."""
        if paths := list(paths):
            s.execute(delete(StoreEdit).where(StoreEdit.path.in_(paths)))
            for p in paths:
                seen.edits.pop(p, None)
                seen.texts.pop(p, None)
            seen.names.clear()

    def write(self, path: str, text: str, whole: bool = False) -> None:
        if "\0" in text or "\0" in path or path.startswith("/") or any(x in ("", ".", "..", ".git") for x in path.split("/")):
            raise Problem("That can't be saved in a file")
        if len(text.encode()) > LARGE:
            raise Problem(f"{path} would be larger than 1 MB")
        with self.at() as (s, seen):
            row = s.execute(select(StoreFile.sha, StoreFile.size, StoreFile.text.is_(None)).where(StoreFile.path == path)).one_or_none()
            if row and row[2]:
                raise Problem(f"{path} is too large to change here, or isn't a text")
            old = seen.edits.get(path)
            if not row and not old:
                now = self.usage()
                too_much(now["files"] + 1, now["text_bytes"] + len(text.encode()))
            if row and row[0] == blob_sha(text):
                self.forget(s, seen, [path])
            else:
                self.edit(s, seen, path, text, old.base_sha if old else row[0] if row else None)

    def delete(self, path: str) -> None:
        with self.at() as (s, seen):
            old, sha = seen.edits.get(path), self.shas(s, [path]).get(path)
            if old and old.text is None or not old and not sha:
                raise FileNotFoundError(path)
            if sha:
                self.edit(s, seen, path, None, old.base_sha if old else sha)
            else:
                self.forget(s, seen, [path])

    def trash(self, path: str, text: str) -> str:
        with self.at() as (s, _):
            return f"trash/{s.scalar(insert(Trash).values(path=path, text=text, at=db.now()).returning(Trash.id))}"

    def discard(self, paths: list[str]) -> None:
        """Back to how the provider has them. What was changed goes to the trash."""
        with self.at() as (s, seen):
            for p in (mine := [p for p in paths if p in seen.edits]):
                if seen.edits[p].text is not None:
                    self.trash(p, seen.edits[p].text)
            self.forget(s, seen, mine)

    def keep(self, paths: list[str]) -> None:
        """The other way out: what was changed here counts, and replaces what the provider has now."""
        with self.at() as (s, seen):
            have = self.shas(s, paths)
            for p in paths:
                if e := seen.edits.get(p):
                    self.edit(s, seen, p, e.text, have.get(p))

    def link(self, path: str) -> str | None:
        return self.provider.link(path) if self.provider else None

    # ---------- the provider ----------
    def pushes(self) -> bool:
        return self.provider is not None

    def waiting(self) -> list[dict]:
        """`conflict`: it was also changed at the provider, so somebody has to choose. planning.json is merged instead."""
        if not self.provider:
            return []
        with self.at() as (s, seen):
            have = self.shas(s, seen.edits)
            return [{"path": p, "conflict": p != PLAN and have.get(p) != e.base_sha} for p, e in sorted(seen.edits.items())]

    def push(self) -> dict:
        """Sends everything that waits, in one commit. The team isn't held while the provider answers, so people can go on saving.
        {sent: paths, conflicts: paths}"""
        for _ in range(3):
            with self.at() as (s, seen):
                base, have = db.get(s, "head"), self.shas(s, seen.edits)
                edits = {p: (e.text, e.base_sha, e.edited_at) for p, e in seen.edits.items()}
            if not base:
                if not edits:
                    return {"sent": [], "conflicts": []}
                self.pull()
                continue
            conflicts = [p for p, e in edits.items() if p != PLAN and have.get(p) != e[1]]
            going = {p: e for p, e in edits.items() if p not in conflicts}
            if not going:
                return {"sent": [], "conflicts": conflicts}
            try:
                head = self.provider.commit({p: e[0] for p, e in going.items()}, self.about(list(going)), base)
            except Moved:
                self.pull()
                continue
            except GithubError as e:
                raise Later(str(e)) from e          # team.send looks at what it was
            with self.at() as (s, seen):
                ours, have = db.get(s, "head") == base, self.shas(s, going)
                for p, (text, _, at) in going.items():
                    sha, e = blob_sha(text) if text is not None else None, seen.edits.get(p)
                    if ours:                                # else somebody read the provider meanwhile, and what's stored is newer
                        if text is None:
                            self.remove(s, [p])
                        else:
                            self.store(s, [{"path": p, "size": len(text.encode()), "sha": sha, "text": text, "committed_at": db.now()}])
                    if e and e.edited_at == at:
                        if ours or have.get(p) == sha:
                            self.forget(s, seen, [p])
                    elif e and (ours or have.get(p) == sha):    # changed again while this was on its way: based on what was sent
                        self.edit(s, seen, p, e.text, sha)
                if ours:
                    db.put(s, "head", head)
                seen.rows = None
            return {"sent": list(going), "conflicts": conflicts}
        raise Later(f"{self.provider.label} keeps changing. Try again in a moment")

    @staticmethod
    def about(paths: list[str]) -> str:
        names = [p for p in paths if p != PLAN]
        if not names:
            return backup.MESSAGE
        return f"Content Desk: {', '.join(names[:3])}" + (f" and {len(names) - 3} more" if len(names) > 3 else "")

    def store(self, s, rows: list[dict]) -> None:
        q = insert(StoreFile)
        q = q.on_conflict_do_update(index_elements=["path"], set_={k: q.excluded[k] for k in ("size", "sha", "text", "committed_at")})
        for n in range(0, len(rows), 500):
            s.execute(q, rows[n:n + 500])

    def remove(self, s, paths: Iterable[str]) -> None:
        paths = list(paths)
        for n in range(0, len(paths), CHUNK):
            s.execute(delete(StoreFile).where(StoreFile.path.in_(paths[n:n + CHUNK])))

    def pull(self, force: bool = False) -> None:
        """Takes over what's new there. The calls are made without holding the team, unless a commit already does."""
        if not (p := self.provider):
            return
        for _ in range(3):
            with self.at() as (s, seen):
                source, base = db.get(s, "source"), db.get(s, "head")
            head = p.head()
            if head == base and source in ("", p.source) and head and not force:
                if not source:
                    with self.at() as (s, _):
                        db.put(s, "source", p.source)
                return
            other = source not in ("", p.source)           # connected to something else now
            there = p.list(None if other else base or None, head)
            too_much(len(there.files), sum(e.size for path, e in there.files.items() if readable(path, e.size)))
            with self.at() as (s, seen):
                have = {path: r[1] for path, r in self.rows(s, seen).items()}
            new = {path: e for path, e in there.files.items() if have.get(path) != e.sha}
            texts = p.read({path: e for path, e in new.items() if readable(path, e.size)}, head)
            dates = p.dates(sorted(new, key=lambda path: path not in texts), head)
            with self.at() as (s, _), space.use(self.space):
                if (db.get(s, "source"), db.get(s, "head")) != (source, base):
                    continue                               # another request was faster
                self.take(s, there, new, texts, dates, adopt=not base and not other)
                if other:                                  # its issues aren't ours any more
                    for k in ("github_ids", "issues_since"):
                        db.put(s, k, "")
                db.put(s, "head", head)
                db.put(s, "source", p.source)
                return
        raise Later(f"{p.label} keeps changing. Try again in a moment")

    def take(self, s, there: Listing, new: dict[str, Entry], texts: dict[str, str | None], dates: dict[str, str], adopt: bool) -> None:
        """`adopt`: the team had files before it was connected. What isn't there, or is different there, waits to be committed."""
        seen: Seen = s.info["files"]
        rows = self.rows(s, seen)
        gone = set(rows) - set(there.files) if there.whole else there.gone & set(rows)
        touched = gone | {p for p in new}
        if adopt:
            for p, e in list(seen.edits.items()):
                self.edit(s, seen, p, e.text, None)
            self.fetch(mine := [p for p in touched if p in rows and rows[p][3] and p not in seen.edits])
            for p in mine:
                self.edit(s, seen, p, seen.texts[p], None)
        merging = PLAN in touched and PLAN in seen.edits
        if merging:
            planning.load(s)
            planning.save(s)
            base = "" if adopt else self.stored(s, PLAN)
            ours = self.get(PLAN) or ""
        self.remove(s, gone)
        # A text can hold a zero byte and still be a text to GitHub. Postgres can't keep it.
        clean = {p: t if t is not None and "\0" not in t else None for p, t in texts.items()}
        self.store(s, [{"path": p, "size": e.size, "sha": e.sha, "text": clean.get(p), "committed_at": dates.get(p) or db.now()} for p, e in new.items()])
        s.info["files"] = seen = Seen(seen.edits)
        self.forget(s, seen, [p for p, e in seen.edits.items() if p in touched and (e.text is None and p in gone or e.text is not None and p in new and blob_sha(e.text) == new[p].sha)])
        if merging:
            theirs = self.stored(s, PLAN)
            if ours != theirs:
                try:
                    both = backup.merge(*(json.loads(x or "{}") for x in (base, ours, theirs)))
                except (ValueError, AttributeError, TypeError, KeyError, IndexError):
                    raise Problem(f"{PLAN} in {self.provider.label} can't be read. Repair it there first") from None
                self.edit(s, seen, PLAN, json.dumps(both), new[PLAN].sha if PLAN in new else None)
                planning.load(s)
                planning.save(s)

    def stored(self, s, path: str) -> str:
        return s.scalar(select(StoreFile.text).where(StoreFile.path == path)) or ""

    def commit(self, paths: list[str], message: str) -> bool:
        with self.at() as (s, _), space.use(self.space):
            if self.provider:
                return self.send(s, paths, message)
            self.settle(s, paths)
            db.put(s, "head", "")          # from here on it isn't what a provider had. See `adopt`
            return False

    def save_decisions(self) -> bool:
        """Without a connection they simply stay."""
        with self.at() as (s, seen), space.use(self.space):
            return bool(self.provider) and PLAN in seen.edits and self.send(s, [PLAN], backup.MESSAGE)

    def send(self, s, paths: list[str], message: str) -> bool:
        try:
            for _ in range(3):
                if not (base := db.get(s, "head")):
                    self.pull()
                    base = db.get(s, "head")
                edits = s.info["files"].edits
                left = [p for p in paths if p in edits]
                if not left:
                    return False                           # the provider already had the same
                have = self.shas(s, left)
                if other := next((p for p in left if have.get(p) != edits[p].base_sha), None):      # planning.json can be merged item by item, a text can't
                    raise Later(f"{other} was also changed on {self.provider.label}. Bring the two together first")
                try:
                    head = self.provider.commit({p: edits[p].text for p in left}, message, base)
                except Moved:
                    self.pull()
                    continue
                self.settle(s, left)
                db.put(s, "head", head)
                return True
        except GithubError as e:
            raise Later(str(e)) from None
        raise Later(f"{self.provider.label} keeps changing. Try again in a moment")

    def settle(self, s, paths: list[str]) -> None:
        """What was changed is now how it is."""
        seen: Seen = s.info["files"]
        done = {p: seen.edits[p] for p in paths if p in seen.edits}
        self.remove(s, [p for p, e in done.items() if e.text is None])
        self.store(s, [{"path": p, "size": len(e.text.encode()), "sha": blob_sha(e.text), "text": e.text, "committed_at": db.now()} for p, e in done.items() if e.text is not None])
        self.forget(s, seen, done)
        seen.rows = None
