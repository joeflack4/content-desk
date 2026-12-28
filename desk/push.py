"""Sends waiting label changes to GitHub, many in one call. When GitHub refuses, they stay and go later."""
from __future__ import annotations

import json
import threading
import time

from sqlalchemy import select

from . import db, github
from .models import Issue, Label, LabelChange
from .vocab import LEVELS, PREFIX

BATCH = 10        # issues in a call. GitHub stops a call after 10 seconds
TALKING = threading.Lock()   # one conversation with GitHub at a time


def ids(s, refresh: bool = False) -> dict:
    """Label and board ids. Read once, then kept."""
    kept = db.get(s, "github_ids")
    if kept and not refresh:
        return json.loads(kept)
    d = github.settings(sorted({b["project"] for i in s.scalars(select(Issue)) for b in i.boards}))
    d["labels"] |= github.create_labels(d["repo"], d["labels"])
    db.put(s, "github_ids", json.dumps(d))
    return d


def plan(s, changes: list[LabelChange], g: dict) -> list[dict]:
    out = []
    for number in dict.fromkeys(c.issue_number for c in changes):
        issue = s.get(Issue, number)
        have = {x.name for x in issue.labels}
        c = {"number": number, "issue": issue.node_id, "add": [], "remove": [], "boards": [], "names": set(have), "sent": []}
        for x in (x for x in changes if x.issue_number == number):
            prefix = PREFIX[x.which]
            new = prefix + LEVELS[x.level] if x.level else None
            old = {n for n in have if n.startswith(prefix) and n != new}
            c["remove"] += [g["labels"][n] for n in old if n in g["labels"]]
            c["names"] -= old
            if new and new not in have:
                c["add"].append(g["labels"][new])
                c["names"].add(new)
            if x.which == "creation":            # the boards have their own Priority field
                for b in issue.boards:
                    board = g["boards"].get(b["project"])
                    option = next((o["id"] for o in board["options"] if o["name"] == LEVELS.get(x.level)), None) if board else None
                    if board and (option or not x.level):
                        c["boards"].append({"project": b["project"], "item": b["item"], "field": board["field"], "option": option})
            c["sent"].append((x.id, x.level))
        out.append(c)
    return out


def push() -> tuple[int, str | None]:
    """Sends everything that waits. Returns how many issues changed, and what went wrong."""
    done = 0
    with TALKING:
        try:
            while True:
                with db.session() as s:
                    changes = list(s.scalars(select(LabelChange).order_by(LabelChange.id)))
                    if not changes:
                        break
                    g = ids(s)
                    if any(PREFIX[c.which] + LEVELS[c.level] not in g["labels"] for c in changes if c.level):
                        g = ids(s, refresh=True)
                    todo = plan(s, changes, g)[:BATCH]
                github.change_labels(todo)          # not holding the lock: the app stays usable
                with db.session() as s:
                    labels = {x.name: x for x in s.scalars(select(Label))}
                    for c in todo:
                        for name in c["names"] - set(labels):
                            labels[name] = Label(name=name, node_id=g["labels"][name])
                            s.add(labels[name])
                        s.get(Issue, c["number"]).labels = [labels[n] for n in sorted(c["names"])]
                        for id_, level in c["sent"]:
                            row = s.get(LabelChange, id_)
                            if row and row.level == level:   # else it was changed again meanwhile, and goes next
                                s.delete(row)
                    db.put(s, "last_push", db.now())
                    db.put(s, "github_error", "")
                done += len(todo)
        except github.GithubError as e:
            with db.session() as s:
                db.put(s, "github_error", str(e))
            return done, str(e)
    return done, None


class Sender(threading.Thread):
    """Waits until the keys have been quiet for a few seconds, then sends. After an error it waits longer each time."""

    def __init__(self, quiet: float = 5):
        super().__init__(daemon=True)
        self.quiet, self.due, self.wait = quiet, None, 60.0
        self.stop = threading.Event()

    def poke(self) -> None:
        self.due = time.monotonic() + self.quiet

    def run(self) -> None:
        while not self.stop.wait(0.5):
            if self.due and time.monotonic() >= self.due:
                self.due = None
                _, error = push()
                if error:
                    self.due = time.monotonic() + self.wait
                    self.wait = min(self.wait * 2, 3600)
                else:
                    self.wait = 60.0
