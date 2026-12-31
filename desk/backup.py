"""Commits planning.json and pushes it, a while after the last change. Texts too, but only when you press the button.

How it's done depends on the space: with git on your computer (disk.py), over the provider's API on the web (web/files.py).
"""
from __future__ import annotations

from pathlib import Path

from . import space

MESSAGE = "Content Desk: priorities, statuses and blasts"
TEXT = {".md", ".txt", ".yml", ".yaml", ".json"}


class Later(Exception):
    """Not now, in plain words. It's tried again."""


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
            "manual_order": merge_order(*(d.get("manual_order", []) for d in (base, ours, theirs))), "blasts": list(each(slugs(base), slugs(ours), slugs(theirs)).values()), "posting": each(*(d.get("posting", {}) for d in (base, ours, theirs))), "links": list(each(links(base), links(ours), links(theirs)).values()), "unlinked": list(each(settled(base), settled(ours), settled(theirs)).values())}


def merge_order(base: list, ours: list, theirs: list) -> list:
    """The order isn't merged row by row, which would mix two orders into one that nobody chose. If blasts were moved in
    the app, its order counts, else the other one. A blast that's missing from it gets its place when it's saved."""
    was, now = [x for x in base if x in ours], [x for x in ours if x in base]
    return ours if was != now or not theirs else theirs


def save() -> bool:
    """One round for planning.json. True when something was pushed."""
    return space.current().files.save_decisions()


# ---------- the texts of one blast, when you press the button ----------
def uncommitted(folders: list[str]) -> list[dict]:
    """What's changed in these folders since the last commit, by the app, the chat or anybody else."""
    return space.current().files.uncommitted(folders)


def remote() -> bool:
    return space.current().files.pushes()


def commit_texts(folders: list[str], paths: list[str], name: str) -> str:
    """Commits the files that were chosen, and pushes them if there's somewhere to push to. Returns what to tell."""
    if not paths or not set(paths) <= {x["path"] for x in uncommitted(folders)}:
        raise Later("These files have changed since. Look at the list again")
    names = list(dict.fromkeys(Path(x).name for x in paths))
    message = f"{name}: {', '.join(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    pushed = space.current().files.commit(paths, message)
    return f"{'Committed and pushed' if pushed else 'Committed'} {len(paths)} {'file' if len(paths) == 1 else 'files'}"
