"""Where the shared code finds the files, the database and GitHub. See docs/web.md, "A space".

On your computer there's one space, made from your setup (disk.py). On the web each team has its own (web/team.py), and a
request has to say which with `use`. Nothing here is worked out when a module is imported."""
from __future__ import annotations

import threading
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import Iterable, Protocol, TypeVar

from sqlalchemy.orm import Session

from .settings import FOLDER, Settings

CONFIG = f"{FOLDER}/config.yml"
PLAN = f"{FOLDER}/planning.json"
S = TypeVar("S", bound=Settings)


class Problem(Exception):
    """Something the person can fix, in plain words."""
    status = 400


class Conflict(Problem):
    status = 409


class NoSpace(RuntimeError):
    """The code asked for a team's data without saying which team."""


class Files(Protocol):
    """The content folder. Paths are relative to it, with `/`. `only`: in these folders."""

    def list(self, only: list[str] | None = None) -> dict[str, tuple[int, int]]: ...   # {path: (size, version)}, tracked and new. Of a file that isn't committed, the version is its time in ns
    def fetch(self, paths: Iterable[str]) -> None: ...                 # these are about to be read: get them in one go
    def exists(self, path: str) -> bool: ...                           # a file or a folder
    def read(self, path: str) -> str: ...                              # FileNotFoundError when it isn't there
    def get(self, path: str) -> str | None: ...                        # None when it isn't there
    def write(self, path: str, text: str, whole: bool = False) -> None: ...   # `whole`: others never see half of it
    def delete(self, path: str) -> None: ...
    def trash(self, path: str, text: str) -> str: ...                  # keeps a copy of what's deleted, and says where
    def dates(self, only: list[str] | None = None) -> dict[str, str]: ...     # when each was last committed, if known
    def changed(self, only: list[str] | None = None) -> set[str]: ...  # not committed yet
    def uncommitted(self, folders: list[str]) -> list[dict]: ...
    def waiting(self) -> list[dict]: ...                               # what goes to GitHub by itself, but isn't there yet: [{path, conflict}]
    def pushes(self) -> bool: ...                                      # a commit also goes somewhere else
    def commit(self, paths: list[str], message: str) -> bool: ...      # these and no others. True: pushed too
    def save_decisions(self) -> bool: ...                              # the same for planning.json. True: something was pushed
    def pull(self, force: bool = False) -> None: ...                   # takes over what's new elsewhere
    def link(self, path: str) -> str | None: ...                       # where to see it, if that's somewhere else


class Space:
    files: Files
    repo: str = ""                     # owner/repo whose issues are the ideas. Empty: no GitHub
    offline: bool = True               # GitHub isn't set up, or is switched off
    example: str | None = None         # the demo: a file that stands in for GitHub
    place: str = ""                    # the content folder, in the words of a prompt
    shows_media: bool = False          # it can open pictures and videos itself. Else the page gets links
    talking: threading.Lock            # one conversation with GitHub at a time

    @property
    def settings(self) -> Settings:
        raise NotImplementedError

    @property
    def name(self) -> str:
        return self.settings.name or "the author"

    @property
    def who(self) -> tuple[int | None, str]:
        """Whoever is working now: their account, if there is one, and their name."""
        return None, self.settings.name or "You"

    def read_settings(self, kind: type[S]) -> S:
        """As they are in the file now."""
        raise NotImplementedError

    def session(self):
        """One change to the database: saved at the end, or not at all."""
        raise NotImplementedError

    def sync(self, force: bool) -> dict:
        """What the Sync button does. See sync.run."""
        raise NotImplementedError

    def graphql(self, query: str, variables: dict) -> dict:
        raise NotImplementedError

    # What only the local app has: its chat and its threads. See api.py
    aside = staticmethod(nullcontext)  # around everything the app itself writes

    def poke(self) -> None:
        """Something changed that GitHub should get."""

    def busy(self) -> str | None:
        """Why nothing can be committed now."""


_now: ContextVar[Space | None] = ContextVar("space", default=None)
_local: Space | None = None
_making = threading.Lock()
_web = False
OPEN: ContextVar[tuple[int, Session] | None] = ContextVar("open", default=None)      # (team, its session) that's open here. See web/team.py


def local() -> Space:
    """The one on this computer."""
    global _local
    with _making:
        if _local is None:
            from .disk import Local
            _local = Local()
        return _local


def web_only(on: bool = True) -> None:
    """From now on a space has to be named: there's no local one to fall back on. The web's `schema.connect` calls this."""
    global _web
    _web = on


def current() -> Space:
    if found := _now.get():
        return found
    if _web:
        raise NoSpace("No team was chosen for this")
    return local()


@contextmanager
def use(space: Space):
    before = _now.set(space)
    try:
        yield space
    finally:
        _now.reset(before)
