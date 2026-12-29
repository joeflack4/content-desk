"""What a team's connection can do, whoever is behind it: GitHub now (github_api.py), others later."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Entry:
    size: int
    sha: str            # hex, at least 15 digits. Another one when the contents change


@dataclass
class Listing:
    files: dict[str, Entry]
    gone: set[str] = field(default_factory=set)
    whole: bool = True              # `files` is everything there is, so what isn't in it is gone


class Moved(Exception):
    """Somebody else changed something since the version this was based on. Nothing was sent."""


class Provider(Protocol):
    source: str                     # what it's connected to, such as "github:owner/repo@main". Another one: start again
    label: str                      # its name in a sentence
    repo: str                       # owner/repo whose issues are the ideas. Empty: it has none
    limits: dict[str, dict]         # {what: {limit, remaining, used, reset}}, as the last answers said. For the usage page

    def head(self) -> str: ...                                                       # the newest version. Empty: nothing there yet
    def list(self, since: str | None, head: str) -> Listing: ...                     # what there is, or only what's new since a version
    def read(self, files: dict[str, Entry], head: str) -> dict[str, str | None]: ... # {path: text}. None: it isn't a text
    def dates(self, paths: list[str], head: str) -> dict[str, str]: ...              # when each was last changed, for all of them
    def commit(self, changes: dict[str, str | None], message: str, base: str) -> str: ...   # None deletes. Returns the new version. Raises Moved
    def link(self, path: str) -> str: ...                                            # where a person can see this file
    def graphql(self, query: str, variables: dict) -> dict: ...                      # for issues and labels: desk/github.py


def blob_sha(text: str) -> str:
    """What git calls these contents."""
    data = text.encode()
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()
