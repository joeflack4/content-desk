"""planning.json: the decisions that can't be worked out from files or GitHub. One line per item, so that git can merge it."""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db
from .models import Blast, BlastItem, Issue, Item, ItemLink
from .text import digest
from .settings import FOLDER
from .vocab import REPO

PATH = REPO / FOLDER / "planning.json"
FIELDS = ["post_priority", "post_priority_from", "status", "url", "posted_at"]


def dump(s: Session) -> str:
    items = {}
    for i in s.scalars(select(Item).order_by(Item.key)):
        d = {f: getattr(i, f) for f in FIELDS if getattr(i, f) is not None and (f, getattr(i, f)) != ("status", "draft")}
        if d:
            items[i.key] = d
    issues = {str(n): p for n, p in s.execute(select(Issue.number, Issue.post_priority).where(Issue.post_priority.is_not(None)).order_by(Issue.number))}
    blasts = [{"slug": b.slug, "name": b.name, "description": b.description, "items": [x.item.key for x in b.items]} for b in s.scalars(select(Blast).order_by(Blast.slug))]
    key = dict(s.execute(select(Item.id, Item.key)).all())
    links = sorted([key[l.from_id], l.kind, key[l.to_id]] for l in s.scalars(select(ItemLink)))
    line = lambda v: json.dumps(v, ensure_ascii=False)
    block = lambda rows, a, b: a + ("\n" + ",\n".join("  " + r for r in rows) + "\n " if rows else "") + b
    return ("{\n \"about\": \"Decisions made in Content Desk. Post priority: 1 very high to 6 low. The app writes this file.\",\n"
            f' "items": {block([f"{line(k)}: {line(v)}" for k, v in items.items()], "{", "}")},\n'
            f' "ideas": {block([f"{line(k)}: {v}" for k, v in issues.items()], "{", "}")},\n'
            f' "blasts": {block([line(b) for b in blasts], "[", "]")},\n'
            f' "links": {block([line(x) for x in links], "[", "]")}\n}}\n')


def save(s: Session) -> None:
    s.flush()
    text = dump(s)
    if digest(text) != db.get(s, "planning") or not PATH.exists():
        PATH.parent.mkdir(exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(text)
        tmp.replace(PATH)
        db.put(s, "planning", digest(text))


def load(s: Session) -> bool:
    """Takes over the file when something else changed it, such as a git pull."""
    text = PATH.read_text() if PATH.exists() else ""
    if not text or digest(text) == db.get(s, "planning"):
        return False
    d = json.loads(text)
    items = {i.key: i for i in s.scalars(select(Item))}
    known = {**items}
    for key in {*d["items"], *(k for b in d["blasts"] for k in b["items"]), *(k for x in d["links"] for k in (x[0], x[2]))} - set(items):
        # Decided for a file that isn't here now. Kept, so it comes back with the file.
        known[key] = Item(key=key, folder="", path=key.split("#")[0], title=key, kind="post", platform="none", missing=True, status="draft")
        s.add(known[key])
    for key, i in known.items():
        v = d["items"].get(key, {})
        for f in FIELDS:
            setattr(i, f, v.get(f))
        i.status = i.status or "draft"
    for n in s.scalars(select(Issue)):
        n.post_priority = d["ideas"].get(str(n.number))
    s.flush()
    have = {b.slug: b for b in s.scalars(select(Blast))}
    for slug in set(have) - {b["slug"] for b in d["blasts"]}:
        s.delete(have[slug])
    for b in d["blasts"]:
        row = have.get(b["slug"]) or Blast(slug=b["slug"])
        row.name, row.description = b["name"], b["description"]
        s.add(row)
        row.items = []
        s.flush()
        row.items = [BlastItem(item=known[k], position=n) for n, k in enumerate(dict.fromkeys(b["items"]))]
    for l in s.scalars(select(ItemLink)):
        s.delete(l)
    s.flush()
    for a, kind, b in d["links"]:
        s.add(ItemLink(from_id=known[a].id, to_id=known[b].id, kind=kind))
    db.put(s, "planning", digest(text))
    s.flush()
    s.expire_all()
    return True
