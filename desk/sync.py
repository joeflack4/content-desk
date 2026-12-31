"""Brings the database up to date with GitHub and the files, reading only what changed."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import actions, db, github, planning, scan, space
from . import text as T
from .models import File, Issue, Item, ItemIssue, Label, LabelChange
from .settings import APP
from .space import CONFIG, PLAN
from .vocab import level_from


def iso(mtime_ns: int) -> str:
    return datetime.fromtimestamp(mtime_ns / 1e9, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_issues(s: Session, nodes: list[dict], calls: int, force: bool) -> dict:
    waiting = {(c.issue_number, c.which) for c in s.scalars(select(LabelChange))}
    labels = {x.name: x for x in s.scalars(select(Label))}
    by_node = {x.node_id: x for x in labels.values()}
    known = {i.number: i for i in s.scalars(select(Issue).where(Issue.number.in_([n["number"] for n in nodes])))}
    changed = 0
    for n in nodes:
        i = known.get(n["number"])
        if i and i.updated_at == n["updatedAt"] and not force:
            continue                                  # `since` includes the last one seen
        changed += 1
        if not i:
            i = known[n["number"]] = Issue(number=n["number"])
            s.add(i)
        for x in n["labels"]["nodes"]:
            row = labels.get(x["name"]) or by_node.get(x["id"])   # the second: it was renamed
            if not row:
                row = Label(name=x["name"])
                s.add(row)
            row.name, row.node_id, row.color, row.description = x["name"], x["id"], x["color"], x["description"] or ""
            labels[row.name] = by_node[row.node_id] = row
        names = [x["name"] for x in n["labels"]["nodes"]]
        i.node_id, i.title, i.body, i.state, i.url = n["id"], n["title"], n["body"] or "", n["state"].lower(), n["url"]
        i.created_at, i.updated_at = n["createdAt"], n["updatedAt"]
        i.labels = [labels[x] for x in names]
        i.effort = next((x.split(":")[1] for x in names if x.startswith("effort:")), None)
        i.boards = [{"item": p["id"], "project": p["project"]["id"], "priority": (p["fieldValueByName"] or {}).get("name")} for p in n["projectItems"]["nodes"]]
        if (i.number, "creation") not in waiting:     # a change made here wins until it's sent
            i.creation_priority = level_from(names, "creation")
    if force:                                         # only a full read can tell that one was deleted
        for i in s.scalars(select(Issue).where(Issue.number.not_in([n["number"] for n in nodes]))):
            s.delete(i)
    if nodes:
        db.put(s, "issues_since", max(n["updatedAt"] for n in nodes))
    db.put(s, "last_sync", db.now())
    s.flush()
    return {"calls": calls, "changed": changed}


def ids_in_plan() -> dict[str, int]:
    """{key: ID} in planning.json. So a post that was moved somewhere else is known again, also with another text."""
    try:
        return {k: v.get("id") for k, v in json.loads(space.current().files.get(PLAN) or "{}").get("items", {}).items()}
    except (ValueError, AttributeError):
        return {}


def scan_files(s: Session, force: bool, only: list[str] | None = None, back: bool = False) -> dict:
    """`only`: these content folders, and nothing else. `back`: a change by the chat is undone, so a post that's gone is the one that came back."""
    cfg = scan.Config.load()
    # A change to the reading code or to the settings means that everything has to be read again.
    rules = T.digest("".join((APP / "desk" / x).read_text() for x in ("scan.py", "text.py")) + (space.current().files.get(CONFIG) or ""))
    force = force or (not only and db.get(s, "rules") != rules)
    files = space.current().files
    now = scan.files(cfg, only)
    old = {f.path: f for f in s.scalars(select(File).where(File.folder.in_(only)) if only else select(File))}
    paths = [p for p, v in now.items() if force or p not in old or (old[p].folder, old[p].size, old[p].mtime) != v]
    gone = set(old) - set(now)
    folders = {now[p][0] for p in paths} | {old[p].folder for p in gone}
    if force:
        folders |= set(only or s.scalars(select(Item.folder).where(~Item.missing)))
    for p in gone:
        s.delete(old[p])
    for p in paths:
        f = old.get(p) or File(path=p)
        f.folder, f.size, f.mtime = now[p]
        s.add(f)
    members: dict[str, list[str]] = defaultdict(list)
    for p, (folder, _, _) in now.items():
        members[folder].append(p)

    dates = files.dates(only) if folders else {}
    dirty = files.changed(only) if folders else set()
    rows = {i.key: i for i in s.scalars(select(Item))}
    files.fetch([*(p for f in folders if f for p in members[f]), *(f"{f}/{scan.MANIFEST}" for f in folders if f)])
    found = {folder: scan.folder_items(folder, members[folder], cfg) for folder in folders if folder and members.get(folder)}
    keys = {f.key for fs in found.values() for f in fs}
    lost = [i for i in rows.values() if i.folder in folders and i.key not in keys and not i.missing]
    planned = ids_in_plan() if lost and keys - set(rows) else {}
    new = 0
    for folder, fs in found.items():
        for f in fs:
            i = rows.get(f.key)
            text_hash = T.digest(f.text)
            if not i:   # renamed or moved: the same text under a new name keeps its decisions
                i = next((x for x in lost if x.number and x.number == planned.get(f.key)), None) or next((x for x in lost if x.text_hash == text_hash and x.platform == f.platform and len(f.text) > 40), None)
                if not i and only:   # the chat, or its Undo, changed a name and its text at once: one gone, one new
                    gone_here = [x for x in lost if (x.folder, x.platform) == (f.folder, f.platform)]
                    new_here = [x for x in fs if x.key not in rows and x.platform == f.platform]
                    if len(gone_here) == len(new_here) == 1 and (back or gone_here[0].status not in ("posted", "unlisted")):
                        i = gone_here[0]
                if i:
                    lost.remove(i)
                    i.key = f.key
                else:
                    i = Item(key=f.key, status="draft")
                    s.add(i)
                    new += 1
                rows[f.key] = i
            for k in ("folder", "path", "title", "title_set", "kind", "platform", "section", "text", "seconds", "project"):
                setattr(i, k, getattr(f, k))
            i.text_hash, i.missing = text_hash, False
            for k, v in T.measure(f.text, f.platform, f.kind == "thread").items():
                setattr(i, k, v)
            when = [iso(now[p][2]) if p in dirty or p not in dates else dates[p] for p in {f.path, *f.also} if p in now]
            i.updated_at = max(when, default=db.now())
            if [x.issue_number for x in i.issues] != f.issues:
                i.issues = []
                s.flush()
                i.issues = [ItemIssue(issue_number=n, position=k) for k, n in enumerate(f.issues)]
    for i in lost:
        i.missing = True
    s.flush()
    held = {i.folder for i in s.scalars(select(Item).where(~Item.missing))}
    for f in s.scalars(select(File).where(File.folder.in_(folders))):
        m = scan.manifest(f.folder) if f.folder and f.folder not in held else {}
        f.claimed = f.folder in held or bool(m.get("issues") or m.get("not_a_post"))
    if not only:
        db.put(s, "rules", rules)
    s.flush()
    return {"read": len(paths), "files": len(now), "folders": len([f for f in folders if f]), "new": new, "lost": len(lost)}


def run(force: bool = False, offline: bool = False) -> dict:
    """What's new elsewhere, then GitHub's issues, then files, then decisions. If the issues can't be read, the rest still happens."""
    out: dict = {"github": None, "error": None}
    here = space.current()
    here.files.pull(force)
    if here.repo and not offline:
        try:
            with here.talking:                        # no label change may go out between reading and saving
                with db.session() as s:
                    since = None if force else db.get(s, "issues_since") or None
                nodes, calls = github.issues(since)   # not holding the database: the app stays usable
                with db.session() as s:
                    out["github"] = save_issues(s, nodes, calls, force)
                    db.put(s, "github_error", "")
        except github.GithubError as e:
            out["error"] = str(e)
            with db.session() as s:
                db.put(s, "github_error", str(e))
    with db.session() as s:
        out["files"] = scan_files(s, force)
        out["planning"] = planning.load(s)
        out["seeded"] = actions.seed(s)
        actions.queue_post_labels(s, {n.number for n in s.scalars(select(Issue))})
        planning.save(s)
    return out


def refresh(s: Session, folders: list[str], back: bool = False) -> dict:
    """Reads only these folders again. GitHub isn't asked."""
    out = scan_files(s, False, folders, back)
    actions.seed(s)
    return out


def message(r: dict) -> str:
    g, f = r["github"], r["files"]
    parts = [f"{g['changed']} {'issue' if g['changed'] == 1 else 'issues'} changed on GitHub ({g['calls']} {'call' if g['calls'] == 1 else 'calls'})" if g else f"GitHub wasn't read: {r['error']}" if r["error"] else "GitHub wasn't read",
             f"{f['read']} of {f['files']} files read", f"{f['new']} new {'post' if f['new'] == 1 else 'posts'}"]
    if f["lost"]:
        parts.append(f"{f['lost']} no longer on disk")
    return ". ".join(parts) + "."
