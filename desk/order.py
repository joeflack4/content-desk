"""The manual order of the blasts: 1, 2, 3 and so on, without gaps. 1 goes out first.

A new blast gets its place from its post priority: last among those with the same one. After that only you move it."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Blast, BlastItem, Item

NONE = float("inf")      # no post priority: after everything that has one


def levels(s: Session) -> dict[int, float]:
    """The post priority of each blast: the average of its posts, as the table shows it."""
    found: dict[int, list[int]] = {}
    for blast, level in s.execute(select(BlastItem.blast_id, Item.post_priority).join(Item).where(~Item.missing, Item.post_priority.is_not(None))):
        found.setdefault(blast, []).append(level)
    return {b: sum(x) / len(x) for b, x in found.items()}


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
    level = levels(s)
    rows = sorted(s.scalars(select(Blast)), key=lambda b: (b.manual is None, b.manual or 0, b.id))
    # One that had no priority yet waits for its real place, unless you moved it.
    new = [b for b in rows if b.manual is None or (b.waiting and b.id in level)]
    rows = [b for b in rows if b not in new]
    for b in sorted(new, key=lambda b: b.id):
        rows.insert(spot([level.get(x.id, NONE) for x in rows], level.get(b.id, NONE)), b)
        b.waiting = b.id not in level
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
    blast.waiting = False
    for n, b in enumerate(rows, 1):
        b.manual = n
    s.flush()
    return was
