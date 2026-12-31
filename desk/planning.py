"""planning.json: the decisions that can't be worked out from files or GitHub. One line per item, so that git can merge it."""
from __future__ import annotations

import json
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db, order, space
from .models import Blast, BlastItem, Issue, Item, ItemLink, Posting, Settled
from .text import digest
from .space import PLAN

FIELDS = ["post_priority", "post_priority_from", "status", "url", "posted_at", "audience", "scheduled_on", "scheduled_time", "notes"]
KINDS = {"item": Item, "blast": Blast}


def last(s: Session) -> dict[str, int]:
    """The highest ID ever given, so that a deleted one doesn't come back for something else."""
    return {k: max(int(db.get(s, f"last_{k}") or 0), s.scalar(select(func.max(m.number))) or 0) for k, m in KINDS.items()}


def fill(s: Session) -> None:
    """What's new gets the next ID, and the audience of its blast, or of its folder when everything there has the same."""
    s.flush()
    top = last(s)
    for kind, model in KINDS.items():
        for row in s.scalars(select(model).where(model.number.is_(None)).order_by(model.id)):
            top[kind] += 1
            row.number = top[kind]
        db.put(s, f"last_{kind}", str(top[kind]))
    items = list(s.scalars(select(Item).where(~Item.missing)))
    blasts, folders = defaultdict(set), defaultdict(set)
    for item, audience in s.execute(select(BlastItem.item_id, Blast.audience).join(Blast).where(Blast.audience.is_not(None))):
        blasts[item].add(audience)
    for near, of in ((blasts, lambda i: i.id), (folders, lambda i: i.folder)):
        for i in items:
            if not i.audience and len(near[of(i)]) == 1:
                i.audience = next(iter(near[of(i)]))
        if near is blasts:
            for i in items:
                if i.audience:
                    folders[i.folder].add(i.audience)
    s.flush()
    if nobody := list(s.scalars(select(Blast).where(Blast.audience.is_(None)))):
        found = defaultdict(set)
        for blast, audience in s.execute(select(BlastItem.blast_id, Item.audience).join(Item)):
            found[blast].add(audience)
        for b in nobody:
            if len(found[b.id]) == 1:
                b.audience = next(iter(found[b.id]))
    s.flush()


def take(rows: dict, wanted: dict) -> None:
    """The IDs in the file win. If two things have the same one, after two branches came together, the second gets a new one."""
    taken: set[int] = set()
    for key in sorted(wanted, key=lambda k: rows[k].number != wanted[k]):
        rows[key].number = None if wanted[key] in taken else wanted[key]
        taken.add(wanted[key])
    for key, row in rows.items():
        if key not in wanted and row.number in taken:
            row.number = None


def dump(s: Session) -> str:
    items, rows = {}, list(s.scalars(select(Item).order_by(Item.key)))       # kept, so that the blasts below don't load them one by one
    for i in rows:
        d = {f: getattr(i, f) for f in FIELDS if getattr(i, f) is not None and (f, getattr(i, f)) not in (("status", "draft"), ("notes", ""))}
        if d or not i.missing:
            items[i.key] = {"id": i.number, **d}
    issues = {str(n): p for n, p in s.execute(select(Issue.number, Issue.post_priority).where(Issue.post_priority.is_not(None)).order_by(Issue.number))}
    blasts = [{"id": b.number, "slug": b.slug, "name": b.name, "description": b.description, **{f: v for f in ("audience", "project", "waiting", "new_until") if (v := getattr(b, f))}, "items": [x.item.key for x in b.items]} for b in s.scalars(select(Blast).order_by(Blast.slug))]
    in_order = s.scalars(select(Blast.slug).where(Blast.manual.is_not(None)).order_by(Blast.manual))
    key = {i.id: i.key for i in rows}
    links = sorted([key[l.from_id], l.kind, key[l.to_id]] for l in s.scalars(select(ItemLink)))
    settled = [[x.kind, x.key, *([x.issue] if x.issue else [])] for x in s.scalars(select(Settled).order_by(Settled.kind, Settled.key))]     # with an issue: linked, without: hidden
    where = {p.platform: {k: v for k in ("url", "username") if (v := getattr(p, k))} for p in s.scalars(select(Posting).order_by(Posting.platform))}
    line = lambda v: json.dumps(v, ensure_ascii=False)
    block = lambda rows, a, b: a + ("\n" + ",\n".join("  " + r for r in rows) + "\n " if rows else "") + b
    return ("{\n \"about\": \"Decisions made in Content Desk. Post priority: 1 very high to 6 low. The app writes this file.\",\n"
            f' "last_id": {line(last(s))},\n'
            f' "items": {block([f"{line(k)}: {line(v)}" for k, v in items.items()], "{", "}")},\n'
            f' "ideas": {block([f"{line(k)}: {v}" for k, v in issues.items()], "{", "}")},\n'
            f' "manual_order": {block([line(x) for x in in_order], "[", "]")},\n'
            f' "blasts": {block([line(b) for b in blasts], "[", "]")},\n'
            f' "links": {block([line(x) for x in links], "[", "]")},\n'
            f' "posting": {line(where)},\n'
            f' "unlinked": {block([line(x) for x in settled], "[", "]")}\n}}\n')


def save(s: Session) -> None:
    fill(s)
    order.arrange(s)
    text = dump(s)
    files = space.current().files
    if digest(text) != db.get(s, "planning") or not files.exists(PLAN):
        files.write(PLAN, text, whole=True)
        db.put(s, "planning", digest(text))


def load(s: Session) -> bool:
    """Takes over the file when something else changed it, such as a git pull."""
    text = space.current().files.get(PLAN) or ""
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
        i.status, i.notes = i.status or "draft", i.notes or ""
    take(known, {k: v["id"] for k, v in d["items"].items() if v.get("id")})
    for n in s.scalars(select(Issue)):
        n.post_priority = d["ideas"].get(str(n.number))
    s.flush()
    have = {b.slug: b for b in s.scalars(select(Blast))}
    for slug in set(have) - {b["slug"] for b in d["blasts"]}:
        s.delete(have[slug])
    for b in d["blasts"]:
        row = have.get(b["slug"]) or Blast(slug=b["slug"])
        row.name, row.description, row.audience, row.project = b["name"], b["description"], b.get("audience"), b.get("project")
        row.waiting, row.new_until = b.get("waiting", False), b.get("new_until")
        s.add(row)
        have[b["slug"]] = row
        row.items = []
        s.flush()
        row.items = [BlastItem(item=known[k], position=n) for n, k in enumerate(dict.fromkeys(b["items"]))]
    take({b["slug"]: have[b["slug"]] for b in d["blasts"]}, {b["slug"]: b["id"] for b in d["blasts"] if b.get("id")})
    if "manual_order" in d:                       # one that isn't in it gets its place when this is saved
        place = {slug: n for n, slug in reversed(list(enumerate(d["manual_order"], 1)))}
        for b in d["blasts"]:
            have[b["slug"]].manual = place.get(b["slug"])
    for kind, n in d.get("last_id", {}).items():
        db.put(s, f"last_{kind}", str(max(n, last(s)[kind])))
    for l in s.scalars(select(ItemLink)):
        s.delete(l)
    s.flush()
    for a, kind, b in d["links"]:
        s.add(ItemLink(from_id=known[a].id, to_id=known[b].id, kind=kind))
    if "posting" in d:
        for x in s.scalars(select(Posting)):
            s.delete(x)
        s.flush()
        for platform, v in d["posting"].items():
            s.add(Posting(platform=platform, url=v.get("url"), username=v.get("username")))
    if "unlinked" in d:
        for x in s.scalars(select(Settled)):
            s.delete(x)
        s.flush()
        for kind, key, *issue in {(x[0], x[1]): x for x in d["unlinked"]}.values():
            s.add(Settled(kind=kind, key=key, issue=issue[0] if issue else None))
    db.put(s, "planning", digest(text))
    s.flush()
    s.expire_all()
    return True
