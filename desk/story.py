"""The posts that belong together on the screen: a blast, or a folder. And reading just their files again."""
from __future__ import annotations

import re
from collections import Counter

from sqlalchemy.orm import Session

from . import actions as A
from . import db, planning, sync
from . import text as T
from .models import Blast, Item


class About:
    """What a chat, or a commit, is about: a blast, or the folder of a post that's in none."""

    def __init__(self, s: Session, item: Item, blast_id: int | None):
        mine = [b.blast for b in item.blasts]
        self.blast: Blast | None = next((b for b in mine if b.id == blast_id), mine[0] if mine else None)
        if self.blast:
            self.key, self.name = f"blast-{self.blast.slug}", self.blast.name
            self.items = [x.item for x in self.blast.items if not x.item.missing]
        else:
            self.key, self.name = "folder-" + re.sub(r"[^\w-]+", "-", item.folder) + "-" + T.digest(item.folder)[:6], item.folder
            self.items = [i for i in A.live(s) if i.folder == item.folder]
        # It starts where most of the written posts are: that's where the story is. Videos often have a folder each.
        n = Counter(i.folder for i in self.items)
        written = Counter(i.folder for i in self.items if A.GROUP_OF[i.kind] == "written")
        self.folders = sorted(n, key=lambda f: (-written[f], -n[f], f))


def commit(folders: list[str], work=lambda s: None, back: bool = False):
    """One change to these folders: does it, reads the blast's folders again, and keeps planning.json in step. GitHub isn't asked."""
    with db.session() as s:
        planning.load(s)
        out = work(s)
        s.flush()
        sync.refresh(s, folders, back)
        s.flush()
        s.expire_all()
        planning.save(s)
        return out
