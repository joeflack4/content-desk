"""What the app and the command line can do: set priorities, edit text, group posts into blasts."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from itertools import count as count_from
from pathlib import Path

from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from . import composing, db, order, scan, space, unlinked
from . import text as T
from .models import Blast, BlastItem, Comment, File, Issue, Item, ItemIssue, ItemLink, Label, LabelChange, SyncState
from .space import Conflict, Problem
from .vocab import AUDIENCES, GROUP_OF, LEVEL_NAMES, LEVELS, LINK_KINDS, PLATFORM, PLATFORMS, PREFIX, STATUSES, level_from


def count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


# ---------- reading ----------
def label_group(x: Label) -> str:
    head = x.description.split(":")[0].lower() if ":" in x.description else ""
    return head if head in ("format", "type", "topic", "project", "setup") else "setup" if x.name in ("setup", "new-skill") else "other"


def live(s: Session) -> list[Item]:
    return list(s.scalars(select(Item).where(~Item.missing).order_by(Item.key)))


def wanted_post(number: int, issue: Issue, items: list[Item]) -> int | None:
    """An issue shows the most urgent post priority of what's still to be posted. With nothing to post, it has its own."""
    mine = to_post(items)
    return min((i.post_priority for i in mine if i.post_priority), default=None) if mine else issue.post_priority


def to_post(items: list[Item]) -> list[Item]:
    return [i for i in items if i.kind != "clip" and i.status not in ("posted", "parked")]


def by_issue(items: list[Item]) -> dict[int, list[Item]]:
    out: dict[int, list[Item]] = defaultdict(list)
    for i in items:
        for x in i.issues:
            out[x.issue_number].append(i)
    return out


def new_parent(items: list[Item], cfg: scan.Config) -> str | None:
    """Where a new content folder goes: beside most of the written ones."""
    parents = [p[:-2] for p in cfg.folders if p.endswith("/*") and p.count("*") == 1 and p not in cfg.video_folders]
    n = Counter(str(Path(i.folder).parent) for i in items if GROUP_OF[i.kind] == "written")
    return max(parents, key=lambda p: n[p], default=None)


def home(b: Blast, parent: str | None) -> tuple[str | None, bool]:
    """The folder for a new post of this blast, and whether it's still to be made. It's the one with most of its written posts."""
    n = Counter(x.item.folder for x in b.items if not x.item.missing and GROUP_OF[x.item.kind] == "written")
    if n:
        return max(n, key=lambda f: n[f]), False
    if parent is None:
        return None, True
    names = (b.slug if k == 1 else f"{b.slug}-{k}" for k in count_from(1))
    return next(f"{parent}/{x}" for x in names if not space.current().files.exists(f"{parent}/{x}")), True


def data(s: Session) -> dict:
    here, hide = space.current(), space.current().settings.hide_label
    items = live(s)
    ids = {i.id for i in items}
    issues = {i.number: i for i in s.scalars(select(Issue).order_by(Issue.number.desc()))}
    labels = list(s.scalars(select(Label).order_by(Label.name)))
    group = {x.name: label_group(x) for x in labels}
    plain = lambda i: sorted(x.name for x in i.labels if not x.name.startswith(("priority:", "effort:", PREFIX["post"])))
    project = lambda i: next((x for x in plain(i) if group[x] == "project"), None)
    links: dict[int, list] = defaultdict(list)
    for l in s.scalars(select(ItemLink)):
        if l.from_id in ids and l.to_id in ids:
            links[l.from_id].append({"item": l.to_id, "kind": l.kind, "out": True})
            links[l.to_id].append({"item": l.from_id, "kind": l.kind, "out": False})
    holds = by_issue(items)
    cover = unlinked.coverage(s, items, bool(here.repo))
    linked_files = cover.pop("linked")
    parent = new_parent(items, scan.Config.load())
    video = {i.id: scan.description_path(i.key, i.folder, i.path) for i in items if GROUP_OF[i.kind] == "video"}
    here.files.fetch(video.values())
    state = dict(s.execute(select(SyncState.key, SyncState.value).where(SyncState.key.in_(["github_error", "last_sync", "last_push", "backup_error"]))).all())
    _held = list(s.scalars(select(Item).where(Item.missing, Item.id.in_(select(BlastItem.item_id)))))     # so that the blasts below don't load them one by one
    talk = dict(s.execute(select(Comment.item_id, func.count()).group_by(Comment.item_id)).all())
    waiting = here.files.waiting()
    rows = []
    for i in items:
        numbers = [x.issue_number for x in i.issues]
        known = [issues[n] for n in numbers if n in issues]
        main = known[0] if known else None
        rows.append({
            "id": i.id, "number": i.number, "audience": i.audience, "key": i.key, "title": i.title, "title_set": i.title_set, "group": GROUP_OF[i.kind], "kind": i.kind, "platform": i.platform, "status": i.status,
            "post_priority": i.post_priority, "post_priority_from": i.post_priority_from, "creation_priority": main.creation_priority if main else None,
            "issues": numbers, "labels": sorted({x for k in known for x in plain(k)}), "project": next((p for k in known if (p := project(k))), None) or i.project,
            "effort": main.effort if main else None, "blasts": [b.blast_id for b in i.blasts], "links": links[i.id], "folder": i.folder, "path": i.path, "section": i.section,
            "words": i.words, "chars": i.chars, "over_limit": i.over_limit, "no_description": i.id in video and not scan.description(video[i.id])[1], "gaps": i.gaps, "seconds": i.seconds, "url": i.url, "posted_at": i.posted_at, "updated_at": i.updated_at, "text": i.text,
            "notes": i.notes, "scheduled_on": i.scheduled_on, "scheduled_time": i.scheduled_time, "comments": talk.get(i.id, 0)})
    out_issues = [{
        "number": n, "title": i.title, "state": i.state, "url": i.url, "body": i.body, "labels": plain(i), "creation_priority": i.creation_priority,
        "post_priority": wanted_post(n, i, holds[n]), "effort": i.effort, "project": project(i), "setup": any(x.name == "setup" for x in i.labels),
        "items": [x.id for x in holds[n]], "files": linked_files.get(n, []), "created_at": i.created_at, "updated_at": i.updated_at} for n, i in issues.items() if not any(x.name == hide for x in i.labels)]
    return {
        "items": rows, "issues": out_issues,
        "labels": [{"name": x.name, "color": x.color, "description": x.description, "group": group[x.name]} for x in labels if x.name != hide and not x.name.startswith(("priority:", "effort:", PREFIX["post"]))],
        "blasts": [{"id": b.id, "number": b.number, "slug": b.slug, "name": b.name, "description": b.description, "audience": b.audience, "project": b.project, "manual": b.manual, "folder": home(b, parent)[0], "items": [x.item_id for x in b.items if x.item_id in ids]} for b in s.scalars(select(Blast).order_by(Blast.name))],
        "coverage": {
            **cover,
            "ideas_without_content": [x["number"] for x in out_issues if x["state"] == "open" and not x["setup"] and not x["items"]],
            "files": s.scalar(select(func.count()).select_from(File))},
        "github": {"files": waiting, "waiting": s.scalar(select(func.count(func.distinct(LabelChange.issue_number)))), "error": state.get("github_error") or None, **{k: state.get(k) or None for k in ("last_sync", "last_push", "backup_error")}},
        "platforms": PLATFORMS, "posting": composing.addresses(s)}


# ---------- priorities ----------
def seed(s: Session) -> int:
    """A new post starts with the priority of its main issue. Clips aren't posted on their own, so they get none."""
    n = 0
    new = [i for i in live(s) if i.post_priority is None and i.post_priority_from is None and i.kind != "clip" and i.status != "parked" and i.issues]
    issues = {x.number: x for x in s.scalars(select(Issue).where(Issue.number.in_({i.issues[0].issue_number for i in new})))} if new else {}
    for i in new:
        issue = issues.get(i.issues[0].issue_number)
        level = issue and (issue.post_priority or issue.creation_priority)
        if level:
            i.post_priority, i.post_priority_from = level, "seed"
            n += 1
    s.flush()
    return n


def queue(s: Session, number: int, which: str, level: int | None) -> None:
    """Writes down a label change to send, or drops one that isn't needed any more."""
    if issue := s.get(Issue, number):
        queue_one(s, issue, which, level, s.scalar(select(LabelChange).where(LabelChange.issue_number == number, LabelChange.which == which)))


def queue_one(s: Session, issue: Issue, which: str, level: int | None, row: LabelChange | None) -> None:
    if level_from([x.name for x in issue.labels], which) == level:
        if row:
            s.delete(row)
    elif row:
        if row.level != level:
            row.level, row.created_at = level, db.now()
    else:
        s.add(LabelChange(issue_number=issue.number, which=which, level=level, created_at=db.now()))
    s.flush()


def queue_post_labels(s: Session, numbers: set[int]) -> None:
    if not numbers:
        return
    holds = by_issue(live(s))
    waiting = {x.issue_number: x for x in s.scalars(select(LabelChange).where(LabelChange.which == "post"))}
    for issue in list(s.scalars(select(Issue).where(Issue.number.in_(numbers)).order_by(Issue.number))):
        queue_one(s, issue, "post", wanted_post(issue.number, issue, holds[issue.number]), waiting.get(issue.number))


def issues_of(items: list[Item]) -> set[int]:
    return {x.issue_number for i in items for x in i.issues}


def pick(s: Session, model, ids: list[int]) -> list:
    key = inspect(model).primary_key[0]
    found = {inspect(x).identity[0]: x for x in s.scalars(select(model).where(key.in_(ids)))}
    rows = [found.get(i) for i in dict.fromkeys(ids)]
    if not rows or None in rows:
        raise Problem("Some of these are no longer there. Sync and try again")
    return rows


def set_priority(s: Session, target: str, ids: list[int], which: str, level: int | None) -> tuple[str, dict]:
    if level is not None and level not in LEVELS:
        raise Problem("A priority is 1 to 6")
    undo: dict = {"items": [], "issues": []}
    name = f"{LEVEL_NAMES[level]} ({level})" if level else "none"
    touched: list[Item] = []

    def set_item(i: Item, value: int | None, source: str) -> None:
        undo["items"].append([i.id, i.post_priority, i.post_priority_from])
        i.post_priority, i.post_priority_from = value, source
        touched.append(i)

    if which == "creation":
        if target == "blasts":
            raise Problem("Creation priority belongs to ideas, not to blasts")
        rows = pick(s, Item if target == "items" else Issue, ids)
        numbers = list(dict.fromkeys(i.issues[0].issue_number for i in rows if i.issues)) if target == "items" else [i.number for i in rows]
        issues = [i for n in numbers if (i := s.get(Issue, n))]
        if not issues:
            raise Problem("No issue to change: link these to an issue first")
        for i in issues:
            undo["issues"].append([i.number, "creation", i.creation_priority])
            i.creation_priority = level
            queue(s, i.number, "creation", level)
        shown = ", ".join(f"#{i.number}" for i in issues[:4]) + (f" and {len(issues) - 4} more" if len(issues) > 4 else "")
        skipped = sum(1 for i in rows if not i.issues) if target == "items" else 0
        return f"Creation priority {name}: {shown}" + (f". {skipped} without an issue left as they were" if skipped else ""), undo

    if target == "items":
        rows = pick(s, Item, ids)
        for i in rows:
            set_item(i, level, "you")
        text = f"Post priority {name}: {count(len(rows), 'post')}"
    elif target == "issues":
        rows = pick(s, Issue, ids)
        holds = by_issue(live(s))
        for n in rows:
            mine = to_post(holds[n.number])
            for i in mine:
                if i not in touched:
                    set_item(i, level, "you")
            if not mine:
                undo["issues"].append([n.number, "post", n.post_priority])
                n.post_priority = level
        text = f"Post priority {name}: {count(len(rows), 'idea')}" + (f" and {count(len(touched), 'post')}" if touched else "")
    elif target == "blasts":
        rows = pick(s, Blast, ids)
        for i in {x.item for b in rows for x in b.items}:
            set_item(i, level, "blast")
        text = f"Post priority {name}: {count(len(rows), 'blast')}, {count(len(touched), 'post')}"
    else:
        raise Problem("Unknown target")
    queue_post_labels(s, issues_of(touched) | ({n.number for n in rows} if target == "issues" else set()))
    return text, undo


def move_blast(s: Session, b: Blast, to: int, seen: list[int]) -> tuple[str, dict]:
    """`seen`: the order on the screen. If another program changed it meanwhile, the place there means something else here."""
    if seen != [x.id for x in order.arrange(s)]:
        raise Conflict("The order had changed meanwhile, so nothing was moved. This is the new one")
    was = order.move(s, b, to)
    return f"{b.name}: manual priority {b.manual}", {"moved": [b.id, was]}


def undo(s: Session, u: dict) -> None:
    if u.get("moved") and (b := s.get(Blast, u["moved"][0])):
        order.move(s, b, u["moved"][1])
    if u.get("title") and (i := s.get(Item, u["title"][0])):
        from .versions import set_title
        set_title(s, i, u["title"][1])
    for row in u.get("settled", []):
        unlinked.put(s, *row)
    items = []
    for id_, status, at in u.get("status", []):
        if i := s.get(Item, id_):
            i.status, i.posted_at = status, at
            items.append(i)
    if u.get("finished"):
        s.flush()
        order.put_back(s, u["finished"])
    for id_, level, source in u.get("items", []):
        if i := s.get(Item, id_):
            i.post_priority, i.post_priority_from = level, source
            items.append(i)
    touched = issues_of(items)
    for number, which, level in u.get("issues", []):
        if n := s.get(Issue, number):
            setattr(n, f"{which}_priority", level)
            if which == "creation":
                queue(s, number, "creation", level)
            else:
                touched.add(number)
    queue_post_labels(s, touched)


# ---------- posts ----------
def update_items(s: Session, ids: list[int], changes: dict) -> dict:
    """Returns how to undo a change of status."""
    rows = pick(s, Item, ids)
    if "status" in changes and changes["status"] not in STATUSES:
        raise Problem("Unknown status")
    if "audience" in changes:
        known_audience(changes["audience"])
    url = changes.get("url")
    if url and not re.match(r"https?://", url):
        raise Problem("The address has to start with http:// or https://")
    for k, form, what in (("scheduled_on", "%Y-%m-%d", "date"), ("scheduled_time", "%H:%M", "time")):
        if changes.get(k):
            try:
                changes[k] = datetime.strptime(changes[k], form).strftime(form)
            except ValueError:
                raise Problem(f"That isn't a {what}") from None
    if len(changes.get("notes") or "") > 100_000:
        raise Problem("The notes can have up to 100,000 characters")
    u: dict = {}
    if "status" in changes:
        u = {"status": [[i.id, i.status, i.posted_at] for i in rows]}
        before = order.finished(s)
        places = {b.id: b.manual for b in s.scalars(select(Blast))}
    for i in rows:
        for k in ("status", "url", "audience", "notes", "scheduled_on", "scheduled_time"):
            if k in changes:
                setattr(i, k, changes[k] or None if k in ("url", "scheduled_on", "scheduled_time") else changes[k] or "" if k == "notes" else changes[k])
        if not i.scheduled_on:
            i.scheduled_time = None
        if "status" in changes:
            i.posted_at = (i.posted_at or db.now()) if i.status == "posted" else None
    if u:
        s.flush()
        u["finished"] = [[b, places[b]] for b in order.finished(s) - before]
    queue_post_labels(s, issues_of(rows))
    return u


def known_audience(name: str | None) -> str:
    if name not in AUDIENCES:
        raise Problem(f"An audience is one of: {', '.join(AUDIENCES)}")
    return name


def set_platform(s: Session, i: Item, platform: str) -> None:
    """The platform is a fact about the text, so it goes in content.yml."""
    if platform not in PLATFORM:
        raise Problem("Unknown platform")
    if platform == i.platform:
        return
    if i.section and shared(s, i):
        raise Problem("Two platforms share this text. Change it first, so that it gets its own")
    if s.scalar(select(Item).where(Item.key == i.key.rsplit("@", 1)[0] + "@" + platform)) and i.section:
        raise Problem("There's already a post like this for that platform")
    m = scan.manifest(i.folder)
    entry = m.setdefault("items", {}).setdefault(manifest_name(i), {})
    if not isinstance(entry, dict):
        raise Problem(f"Change {i.folder}/content.yml by hand")
    entry.pop("platforms", None)
    entry["platform"] = platform
    scan.write_manifest(i.folder, m)
    if i.section:
        i.key = i.key.rsplit("@", 1)[0] + "@" + platform
    i.platform = platform


def manifest_name(i: Item) -> str:
    """How content.yml refers to an item: see scan.folder_items."""
    if i.path == i.folder or i.key == i.folder:
        name = Path(i.path).name
        return name if name in ("video.json", "module.json") else "."
    name = i.path[len(i.folder) + 1:]
    return f"{name}#{i.section}" if i.section else name


def link_issues(s: Session, i: Item, numbers: list[int]) -> None:
    numbers = list(dict.fromkeys(numbers))
    for n in numbers:
        if not s.get(Issue, n):
            raise Problem(f"There's no issue #{n}. Sync first if it's new")
    before = issues_of([i])
    m = scan.manifest(i.folder)
    others = [x for x in live(s) if x.folder == i.folder and x.id != i.id]
    # The folder's own list when nothing disagrees with it, else a line for this item alone.
    if not others or (not m.get("issues") and all(not x.issues for x in others) and scan.matches(i.folder, space.current().settings.one_story)):
        m["issues"] = numbers
        entry = (m.get("items") or {}).get(manifest_name(i))
        if isinstance(entry, dict):
            entry.pop("issues", None)
        for x in others:
            if not x.issues:
                relink(s, x, numbers)
    else:
        entry = m.setdefault("items", {}).setdefault(manifest_name(i), {})
        if not isinstance(entry, dict):
            raise Problem(f"Change {i.folder}/content.yml by hand")
        entry["issues"] = numbers
        for x in others:                       # the same text on another platform has the same line
            if x.section and (x.path, x.section) == (i.path, i.section):
                relink(s, x, numbers)
    order = {k: m[k] for k in ("issues", "items") if m.get(k)}
    scan.write_manifest(i.folder, {**order, **{k: v for k, v in m.items() if k not in ("issues", "items")}})
    relink(s, i, numbers)
    if numbers:
        unlinked.put(s, "post", i.key, False, None)     # it isn't hidden any more if it loses its issue again
    seed(s)
    queue_post_labels(s, before | set(numbers))


def relink(s: Session, i: Item, numbers: list[int]) -> None:
    i.issues = []
    s.flush()
    i.issues = [ItemIssue(issue_number=n, position=k) for k, n in enumerate(numbers)]


def shared(s: Session, i: Item) -> list[int]:
    return [x.id for x in s.scalars(select(Item).where(Item.path == i.path, Item.section == i.section, Item.id != i.id, ~Item.missing))] if i.section else []


def locate(i: Item) -> tuple[str, T.Piece]:
    raw = scan.read(i.path)
    if not i.section:
        return raw, T.find_article(raw)
    sec = T.find_section(raw, i.section)
    if not sec:
        raise Conflict("This post's heading is no longer in the file. Sync first")
    return raw, T.find_post(raw, sec.start, sec.end)


def get_text(s: Session, i: Item) -> dict:
    out = {"id": i.id, "has_subject": PLATFORM[i.platform]["has_subject"] or i.kind == "article", "subject": "", "body": "", "notes": "", "script": None, "shared_with": shared(s, i)}
    try:
        if GROUP_OF[i.kind] == "written":
            raw, p = locate(i)
            out |= {"body": raw[p.start:p.end], "notes": p.notes, "subject": raw[slice(*p.subject)] if p.subject else ""}
        elif i.kind == "clip":
            out["script"] = i.text
        else:
            out["subject"], out["body"] = scan.description(scan.description_path(i.key, i.folder, i.path))
            out["subject"] = out["subject"] or i.title
            script = i.path if i.path.endswith(".md") else f"{i.folder}/script.md" if i.key == i.folder else re.sub(r"\.json$", ".md", i.path)
            out["script"] = scan.script_text(scan.read(script)) if space.current().files.exists(script) else None
    except FileNotFoundError:
        raise Conflict("The file is gone. Sync first") from None
    out["hash"] = T.digest(out["subject"] + "\0" + out["body"])
    pictures = [f.path for f in s.scalars(select(File).where(File.folder == i.folder).order_by(File.path)) if Path(f.path).suffix.lower() in scan.MEDIA]
    if i.key != i.folder and GROUP_OF[i.kind] == "video":     # one of several in the folder: only its own
        pictures = [p for p in pictures if Path(p).stem.lower().startswith(Path(i.path).stem.lower())]
    here = space.current()
    out["previews"] = pictures[:24] if here.shows_media else []
    out["media"] = [] if here.shows_media else [{"path": p, "url": here.files.link(p)} for p in pictures[:24]]
    return out


def save_text(s: Session, i: Item, subject: str, body: str, hash_: str, together: bool = False) -> dict:
    """Writes the file. A text that other platforms share changes for this one only, unless `together`."""
    if i.kind == "clip":
        raise Problem("A clip has no text to post")
    old = get_text(s, i)
    if old["hash"] != hash_:
        raise Conflict("The file has changed since you opened it")
    subject = " ".join(subject.split())
    body = body.replace("\r\n", "\n").strip()
    if not body and GROUP_OF[i.kind] == "written":
        raise Problem("The text is empty. To drop a post, delete it or set its status to parked")
    if out_of_reach(body, i):
        raise Problem("A post can't hold a line that starts with ``` here: the file uses those to mark the post")
    if old["shared_with"] and not together:
        if body != old["body"]:
            from .versions import split
            split(s, i, body)
        return get_text(s, i)
    if GROUP_OF[i.kind] == "video":
        space.current().files.write(scan.description_path(i.key, i.folder, i.path), f"{subject}\n\n{body}\n")
        i.title = i.title if i.title_set else subject or i.title
        i.text = "\n\n".join(x for x in (body, old["script"]) if x)
    else:
        raw, p = locate(i)
        new = raw[:p.start] + body + raw[p.end:]
        if p.subject and subject:                # it comes before the body, so the body's place is still right
            new = raw[:p.subject[0]] + subject + raw[p.subject[1]:p.start] + body + raw[p.end:]
        if i.section:                            # the text must not turn into another section, or lose its end
            sec = T.find_section(new, i.section)
            q = T.find_post(new, sec.start, sec.end) if sec else None
            if not q or new[q.start:q.end] != body:
                raise Problem("That text would break the file apart: a post can't have its own headings, or be empty")
        space.current().files.write(i.path, new)
        i.text = body
        i.title = i.title if i.title_set else subject if i.kind == "article" and subject else scan.post_title(body) if i.section else i.title
    rows = [i] + [s.get(Item, x) for x in old["shared_with"]]
    for x in rows:
        x.text, x.text_hash, x.updated_at = i.text, T.digest(i.text), db.now()
        x.title = i.title if x.section else x.title
        for k, v in T.measure(x.text, x.platform, x.kind == "thread").items():
            setattr(x, k, v)
    s.flush()
    return get_text(s, i)


def out_of_reach(body: str, i: Item) -> bool:
    return bool(i.section) and bool(re.search(r"(?m)^```", body))


# ---------- blasts and links ----------
def slugify(s: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "blast"
    slug, n = base, 2
    while s.scalar(select(Blast).where(Blast.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    return slug


def add_blast(s: Session, name: str, description: str = "", items: list[int] | None = None, audience: str | None = None, project: str | None = None, post_priority: int | None = None) -> Blast:
    if not name.strip():
        raise Problem("A blast needs a name")
    b = Blast(slug=slugify(s, name), name=name.strip(), description=description.strip(), audience=audience and known_audience(audience), project=(project or "").strip() or None)
    s.add(b)
    s.flush()
    set_blast_items(s, b, items or [])
    if post_priority:
        set_priority(s, "blasts", [b.id], "post", post_priority)
    return b


def set_blast_items(s: Session, b: Blast, ids: list[int]) -> None:
    rows = pick(s, Item, ids) if ids else []
    hidden = [x.item for x in b.items if x.item.missing and x.item_id not in ids]   # not here now, but still part of it
    b.items = []
    s.flush()
    b.items = [BlastItem(item=i, position=n) for n, i in enumerate([*rows, *hidden])]
    s.flush()


def set_link(s: Session, a: int, b: int, kind: str, on: bool) -> None:
    pick(s, Item, [a, b])
    if a == b or kind not in LINK_KINDS:
        raise Problem("Pick two different posts, and how they're linked")
    row = s.get(ItemLink, (a, b, kind))
    if on and not row:
        s.add(ItemLink(from_id=a, to_id=b, kind=kind))
    elif row and not on:
        s.delete(row)
    s.flush()
