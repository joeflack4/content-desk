"""The Unlinked page: what isn't linked yet, and what you decided about it.

Posts and wrong links can be hidden. Files, and all files of a folder, can be hidden or linked to an issue. That's kept
in planning.json, because most of these files have no content.yml to write it in."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import File, Issue, Item, Settled

KINDS = ["post", "file", "folder", "link"]
FILES = ("file", "folder")


def link_key(item: str, issue: int) -> str:
    return f"{item} #{issue}"


def folder_of(f: File) -> str:
    return f.folder or str(Path(f.path).parent)


def coverage(s: Session, items: list[Item], github: bool) -> dict:
    """What's still open, and what's settled. `files`: by the issue they're linked to."""
    known = set(s.scalars(select(Issue.number)))
    done = {(x.kind, x.key): x.issue for x in s.scalars(select(Settled))}
    used: dict[tuple[str, str], int] = defaultdict(int)          # how many it's about, now
    linked: dict[int, list[str]] = defaultdict(list)

    def is_open(*keys: tuple[str, str]) -> bool:
        for k in keys:
            if k in done:
                used[k] += 1
                return False
        return True

    unclaimed = []
    for f in s.scalars(select(File).where(~File.claimed).order_by(File.path)):
        keys = ("file", f.path), ("folder", folder_of(f))
        if is_open(*keys):
            unclaimed.append({"path": f.path, "folder": folder_of(f), "size": f.size})
        elif n := done[keys[0] if keys[0] in done else keys[1]]:
            linked[n].append(f.path)
    out = {
        "unlinked_items": [i.id for i in items if not i.issues and is_open(("post", i.key))] if github else [],
        "unclaimed_files": unclaimed,
        "unknown_issues": [{"key": i.key, "issue": x.issue_number} for i in items for x in i.issues if x.issue_number not in known and is_open(("link", link_key(i.key, x.issue_number)))] if known else []}
    titles = {i.key: i.title for i in items}
    settled = [{"kind": k, "key": key, "issue": done[k, key], "count": n, "title": titles.get(key, key) if k == "post" else key} for (k, key), n in sorted(used.items())]
    return {**out, "settled": settled, "linked": linked}


def settle(s: Session, entries: list[tuple[str, str]], how: str, issue: int | None) -> tuple[str, dict]:
    """`how`: hide, link, or open, which takes it back."""
    from .actions import Problem, count
    if not entries or any(k not in KINDS for k, _ in entries):
        raise Problem("Nothing to change")
    if how == "link":
        if any(k not in FILES for k, _ in entries):
            raise Problem("Link a post in its own file, not here")
        if not issue or not s.get(Issue, issue):
            raise Problem(f"There's no issue #{issue}. Sync first if it's new")
    old = []
    for kind, key in dict.fromkeys(entries):
        row = s.get(Settled, (kind, key))
        old.append([kind, key, bool(row), row.issue if row else None])
        put(s, kind, key, how != "open", issue if how == "link" else None)
    what = entries[0][1] if len(old) == 1 and entries[0][0] in FILES else count(len(old), "thing")
    message = {"hide": f"Hidden: {what}", "link": f"Linked to #{issue}: {what}", "open": f"Back in the list: {what}"}[how]
    return message, {"settled": old}


def put(s: Session, kind: str, key: str, on: bool, issue: int | None) -> None:
    row = s.get(Settled, (kind, key))
    if on:
        row = row or Settled(kind=kind, key=key)
        row.issue = issue
        s.add(row)
    elif row:
        s.delete(row)
    s.flush()
