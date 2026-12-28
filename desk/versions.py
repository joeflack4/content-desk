"""One story, a text of its own for each platform. The versions of a post are the written ones in the same folder."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import actions as A
from . import scan
from . import text as T
from .models import Item
from .vocab import DATA, GROUP_OF, PLATFORM, REPO

SOCIAL = "social-posts.md"
WORDS = r"(?:linkedin|x|twitter|bluesky|medium)"


def labels(raw: str) -> dict[str, str]:
    """{section: the text it posts}"""
    out: dict[str, str] = {}
    for s in T.sections(raw):
        p = T.find_post(raw, s.start, s.end)
        out.setdefault("/".join([*s.parents[1:], s.heading]), raw[p.start:p.end])
    return out


def insert(raw: str, at: int, level: int, heading: str, label: str, body: str) -> str:
    """A new section with this text. The other sections must stay as they are."""
    before = labels(raw)
    for text in (body, f"```text\n{body}\n```"):      # the second: for text that markdown would read as something else
        head = raw[:at].rstrip("\n")
        new = (head + "\n\n" if head else "") + f"{'#' * level} {heading}\n\n{text}\n" + ("\n" + raw[at:] if raw[at:].strip() else "")
        if labels(new) == {**before, label: body}:
            return new
    raise A.Problem("That text would break the file apart")


def free(s: Session, raw: str, path: str, parents: list[str], heading: str, platform: str) -> tuple[str, str]:
    """A heading that isn't taken, and how it's written in the item's key."""
    taken, n = labels(raw), 1
    while True:
        h = heading if n == 1 else f"{heading} {n}"
        label = "/".join([*parents, h])
        if label not in taken and not s.scalar(select(Item).where(Item.key == f"{path}#{label}@{platform}")):
            return h, label
        n += 1


def entries(m: dict) -> dict:
    if not isinstance(m.get("items"), dict):
        m["items"] = {}
    return m["items"]


def reread(s: Session) -> None:
    from .sync import scan_files      # sync needs actions, which needs this
    s.flush()
    scan_files(s, False)


def split(s: Session, i: Item, body: str) -> None:
    """Gives a post that shares its text with other platforms a text of its own. Theirs stays."""
    raw = scan.read(i.path)
    sec = T.find_section(raw, i.section)
    rest = [s.get(Item, x) for x in A.shared(s, i)]
    name = PLATFORM[i.platform]["name"]
    heading, n = re.subn(rf"(?i)\b{WORDS}\b(?:\s*(?:/|,|&|\+|\band\b|\bor\b)\s*{WORDS}\b)+", name, sec.heading, count=1)
    heading, label = free(s, raw, i.path, sec.parents[1:], heading if n else f"{sec.heading} ({name})", i.platform)
    new = insert(raw, sec.line, sec.level, heading, label, body)

    m = scan.manifest(i.folder)
    own, old = entries(m), A.manifest_name(i)
    entry = own.get(old) if isinstance(own.get(old), dict) else {}
    plain = {k: v for k, v in entry.items() if k not in ("platform", "platforms")}
    own[old] = {**plain, "platforms": [x.platform for x in rest]}
    if plain or T.platforms_in(heading) != [i.platform]:
        own[f"{i.path[len(i.folder) + 1:]}#{label}"] = {**plain, "platform": i.platform}
    (REPO / i.path).write_text(new)
    scan.write_manifest(i.folder, m)
    i.key, i.section = f"{i.path}#{label}@{i.platform}", label
    reread(s)
    for x in rest:
        A.set_link(s, i.id, x.id, "version_of", True)


def add(s: Session, source: Item, platform: str, subject: str, body: str) -> Item:
    """A new text for another platform. It takes over the source's issues, blasts and post priority."""
    subject, body = " ".join(subject.split()), body.replace("\r\n", "\n").strip()
    if GROUP_OF[source.kind] != "written" or platform not in ("medium", "linkedin", "x", "bluesky"):
        raise A.Problem("This can't have a version for that platform")
    if not body:
        raise A.Problem("The text is empty")
    m = scan.manifest(source.folder)
    own = entries(m)
    entry: dict = {}
    if platform == "medium":
        if not subject:
            raise A.Problem("An article needs a subject")
        names = (x for k in range(1, 99) for x in (("blog-post.md", "article.md", "medium-article.md") if k == 1 else (f"medium-{k}-article.md",)))
        name = next(x for x in names if not (REPO / source.folder / x).exists() and x not in own)
        path = f"{source.folder}/{name}"
        text = f"# {subject}\n\n{body}\n"
        p = T.find_article(text)
        if text[p.start:p.end] != body:
            raise A.Problem("That text starts with a note, or ends with a checklist, which wouldn't be posted")
        key, entry["platform"] = path, platform
    else:
        path = f"{source.folder}/{SOCIAL}"
        raw = scan.read(path) if (REPO / path).exists() else f"# {source.title}: social posts\n"
        heading, label = free(s, raw, path, [], PLATFORM[platform]["name"], platform)
        text = insert(raw, len(raw), 2, heading, label, body)
        name, key = f"{SOCIAL}#{label}", f"{path}#{label}@{platform}"
    numbers = [x.issue_number for x in source.issues]
    if numbers and numbers != scan.numbers(m.get("issues")):
        entry["issues"] = numbers
    if entry:
        own[name] = entry
        scan.write_manifest(source.folder, m)
    (REPO / path).write_text(text)
    reread(s)
    i = s.scalar(select(Item).where(Item.key == key))
    if not i:
        raise A.Problem(f"Saved in {path}, but it couldn't be read back as a post")
    i.post_priority, i.post_priority_from = source.post_priority, source.post_priority_from
    A.set_link(s, i.id, source.id, "derived_from", True)
    for b in [x.blast for x in source.blasts]:
        A.set_blast_items(s, b, [x.item_id for x in b.items if not x.item.missing] + [i.id])
    A.queue_post_labels(s, A.issues_of([i]))
    return i


def remove(s: Session, i: Item) -> str:
    """Takes a text out of its file. A copy goes to the data folder's trash."""
    if GROUP_OF[i.kind] != "written":
        raise A.Problem("Only written posts can be deleted here")
    raw = scan.read(i.path)
    m = scan.manifest(i.folder)
    own, name, touched = entries(m), A.manifest_name(i), A.issues_of([i])
    rest = [s.get(Item, x) for x in A.shared(s, i)]
    gone, new = raw, None
    if i.section:
        sec = T.find_section(raw, i.section)
        if not sec:
            raise A.Conflict("This post's heading is no longer in the file. Sync first")
        inside = next((x for x in T.sections(raw) if x.line == sec.end), None)
        keep = bool(inside and inside.level > sec.level)          # posts under this heading need it
        gone = raw[sec.line:sec.end]
        new = raw[:sec.start if keep else sec.line] + ("\n" if keep else "") + raw[sec.end:]
    trash = DATA / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    copy = trash / f"{datetime.now():%Y%m%d-%H%M%S-%f} {i.path.replace('/', '_')}"
    copy.write_text(gone)
    if rest:
        entry = own.get(name) if isinstance(own.get(name), dict) else {}
        own[name] = {**{k: v for k, v in entry.items() if k != "platform"}, "platforms": [x.platform for x in rest]}
        scan.write_manifest(i.folder, m)
    else:
        if own.pop(name, None) is not None:
            scan.write_manifest(i.folder, m if own else {k: v for k, v in m.items() if k != "items"})
        if new is None:
            (REPO / i.path).unlink()
        else:
            (REPO / i.path).write_text(new)
    s.delete(i)
    reread(s)
    A.queue_post_labels(s, touched)
    return str(copy)
