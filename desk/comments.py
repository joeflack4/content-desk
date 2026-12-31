"""Comments on a post. They're only in the database: a repo would keep names, and comments that somebody deleted."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import actions as A
from . import db, space
from .models import Comment, Item

LONGEST = 20_000


def shown(s: Session, item: int) -> list[dict]:
    """The newest first."""
    me = space.current().who[0]
    rows = s.scalars(select(Comment).where(Comment.item_id == item).order_by(Comment.created_at.desc(), Comment.id.desc()))
    return [{"id": c.id, "author": c.author, "mine": c.author_id == me, "text": c.text, "created_at": c.created_at, "edited_at": c.edited_at} for c in rows]


def words(text: str) -> str:
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise A.Problem("The comment is empty")
    if len(text) > LONGEST:
        raise A.Problem(f"A comment can have up to {LONGEST:,} characters")
    return text


def mine(s: Session, id_: int) -> Comment:
    c = s.get(Comment, id_)
    if not c:
        raise A.Problem("This comment is no longer there")
    if c.author_id != space.current().who[0]:
        raise A.Problem("Only who wrote a comment can change it")
    return c


def add(s: Session, item: Item, text: str) -> int:
    author_id, author = space.current().who
    s.add(Comment(item_id=item.id, author_id=author_id, author=author, text=words(text), created_at=db.now()))
    s.flush()
    return item.id


def change(s: Session, id_: int, text: str) -> int:
    c = mine(s, id_)
    if (text := words(text)) != c.text:
        c.text, c.edited_at = text, db.now()
    return c.item_id


def delete(s: Session, id_: int) -> int:
    c = mine(s, id_)
    item = c.item_id
    s.delete(c)
    return item
