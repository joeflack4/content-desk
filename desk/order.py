"""The manual order of the blasts: 1, 2, 3 and so on, without gaps. 1 goes out first.

A new blast gets its place from its post priority: last among those with the same one. For its first day it
moves along when that priority changes, because whoever makes it often sets the priority a moment later. After that, or
once you move it by hand, only you move it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Blast, BlastItem, Item

NEW = timedelta(days=1)
NONE = float("inf")      # no post priority: after everything that has one


def stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def levels(s: Session) -> dict[int, float]:
    """The post priority of each blast: the average of its posts, as the table shows it."""
    found: dict[int, list[int]] = {}
    for blast, level in s.execute(select(BlastItem.blast_id, Item.post_priority).join(Item).where(~Item.missing, Item.post_priority.is_not(None))):
        found.setdefault(blast, []).append(level)
    return {b: sum(x) / len(x) for b, x in found.items()}


def finished(s: Session) -> set[int]:
    """Blasts with nothing left to post. Clips aren't posted on their own, so they don't count."""
    found: dict[int, set[bool]] = {}
    for blast, status in s.execute(select(BlastItem.blast_id, Item.status).join(Item).where(~Item.missing, Item.kind != "clip")):
        found.setdefault(blast, set()).add(status == "posted")
    return {b for b, x in found.items() if x == {True}}


def spot(there: list[float], mine: float) -> int:
    """Where to put a new one: with the fewest others on the wrong side of it, and the last such place.

    In an order nobody has touched, that's right after the last one that's as urgent. It also holds when some were
    dragged: one urgent blast at the very bottom doesn't pull all the new ones down with it."""
    wrong = sum(x <= mine for x in there)
    best, at = wrong, 0
    for n, x in enumerate(there, 1):
        wrong += 1 if x > mine else -1
        if wrong <= best:
            best, at = wrong, n
    return at


def arrange(s: Session) -> list[Blast]:
    """Gives new blasts their place, and closes gaps. Returns all of them in order."""
    s.flush()
    level, done = levels(s), finished(s)
    now = datetime.now(timezone.utc)
    rows = sorted(s.scalars(select(Blast)), key=lambda b: (b.manual is None, b.manual or 0, b.id))
    first = len(rows) > 1 and all(b.manual is None for b in rows)          # the first order of a folder: none of these is new
    for b in rows:
        if b.new_until and b.new_until <= stamp(now):
            b.new_until = b.placed_for = None
        elif b.new_until and b.placed_for is None:                         # from planning.json, with its place
            b.placed_for = level.get(b.id)

    def due(b: Blast) -> bool:
        if b.manual is None or (b.waiting and b.id in level):
            return True
        return bool(b.new_until) and b.id in level and level[b.id] != b.placed_for

    # Finished ones come last. They're out of sight, so the others still count from 1 without gaps.
    new = [b for b in rows if b.id not in done and due(b)]
    last = [b for b in rows if b.id in done]
    rows = [b for b in rows if b not in new and b not in last]
    for b in sorted(new, key=lambda b: b.id):
        rows.insert(spot([level.get(x.id, NONE) for x in rows], level.get(b.id, NONE)), b)
        b.waiting = b.id not in level
        if not first and not b.new_until:
            b.new_until = stamp(now + NEW)
        b.placed_for = level.get(b.id) if b.new_until else None
    rows += last
    for n, b in enumerate(rows, 1):
        if b.manual != n:
            b.manual = n
    s.flush()
    return rows


def move(s: Session, blast: Blast, to: int) -> int:
    """Puts one at this place, and renumbers the rest. Returns where it was."""
    rows = arrange(s)
    was = rows.index(blast) + 1
    rows.remove(blast)
    rows.insert(max(1, min(to, len(rows) + 1)) - 1, blast)
    blast.waiting, blast.new_until, blast.placed_for = False, None, None
    done = finished(s)
    rows.sort(key=lambda b: b.id in done)
    for n, b in enumerate(rows, 1):
        b.manual = n
    s.flush()
    return was


def put_back(s: Session, places: list[list[int]]) -> None:
    """Undo of finishing them: each gets the place it had, and is as new as it was."""
    for id_, place in sorted(places, key=lambda x: x[1]):
        if (b := s.get(Blast, id_)) and place:
            was = b.waiting, b.new_until, b.placed_for
            move(s, b, place)
            b.waiting, b.new_until, b.placed_for = was
