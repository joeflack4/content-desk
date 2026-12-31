"""One story, a text of its own for each platform. The versions of a post are the written ones in the same folder.

Each has its own file: docs/posts.md. A file of the older kind, with several posts, is split before one of them changes."""
from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import actions as A
from . import order, scan, space
from . import text as T
from .models import Blast, Item, Settled
from .vocab import GROUP_OF, PLATFORM, WRITTEN

SOCIAL, NOTES = "social-posts.md", "notes.md"
STEM = {"none": "post"}                         # a post that nobody has given a platform yet
SAYS = re.compile(r"\b(?:linkedin|x|twitter|bluesky|medium)\b", re.I)


def entries(m: dict) -> dict:
    if not isinstance(m.get("items"), dict):
        m["items"] = {}
    return m["items"]


def entry_of(folder: str, own: dict, name: str) -> dict:
    entry = own.get(name) or {}
    if not isinstance(entry, dict):
        raise A.Problem(f"Change {folder}/content.yml by hand")
    return entry


def keep_manifest(folder: str, m: dict) -> None:
    """Only if there's something new to say: a file without a change stays as you wrote it."""
    m = m if m.get("items") else {k: v for k, v in m.items() if k != "items"}
    if m == scan.manifest(folder):
        return
    scan.write_manifest(folder, m)


def reread(s: Session) -> None:
    from .sync import scan_files      # sync needs actions, which needs this
    s.flush()
    scan_files(s, False)


# ---------- files ----------
def free_name(folder: str, platform: str, called: str = "", taken=()) -> str:
    """`x.md`, then `x-<called>.md`, then with a number."""
    stem, called = STEM.get(platform, platform), re.sub(r"[^a-z0-9]+", "-", called.lower()).strip("-")[:40].strip("-")
    files = space.current().files
    names = [stem, *([f"{stem}-{called}"] if called else [])]
    for name in (*names, *(f"{names[-1]}-{n}" for n in range(2, 1000))):
        if f"{name}.md" not in taken and not files.exists(f"{folder}/{name}.md"):
            return f"{name}.md"
    raise A.Problem("There are too many posts for this platform here")


def moved(s: Session, i: Item, path: str) -> None:
    """The post has another file now. It stays the same post, with its ID, blasts, links and comments."""
    old = i.key
    i.key, i.path, i.section = path, path, None
    for x in list(s.scalars(select(Settled).where(Settled.kind.in_(("post", "link"))))):
        if x.key == old or x.kind == "link" and x.key.startswith(f"{old} #"):
            x.key = path + x.key[len(old):]
    s.flush()


def split(s: Session, folder: str) -> list[tuple[str, str]]:
    """Gives every post of this folder a file of its own. Returns what moved: [(old key, new path)]."""
    files = space.current().files
    here = [i for i in s.scalars(select(Item).where(Item.folder == folder, ~Item.missing)) if GROUP_OF[i.kind] == "written"]
    m = scan.manifest(folder)
    own, out = entries(m), []

    def rename(name: str, new: str) -> None:
        """Its line in content.yml, without the platform: the file's name says that."""
        o = own.get(name)
        if isinstance(o, dict) and (rest := {k: v for k, v in o.items() if k not in ("platform", "platforms", "kind")}):
            own[new] = rest

    for path in sorted({i.path for i in here if i.section}):
        at, raw = str(Path(path).parent), scan.read(path)
        sections = ["/".join([*x.parents[1:], x.heading]) for x in T.sections(raw)]
        mine = sorted((i for i in here if i.path == path and i.section), key=lambda i: (sections.index(i.section) if i.section in sections else 999, list(PLATFORM).index(i.platform)))
        if any(i.section not in sections for i in mine):
            raise A.Conflict("A post's heading is no longer in the file. Sync first")
        used: set[int] = set()
        prefix = at[len(folder) + 1:]
        inside = lambda name: f"{prefix}/{name}" if prefix else name
        for i in mine:
            sec = T.find_section(raw, i.section)
            piece = T.find_post(raw, sec.start, sec.end)
            used.add(sec.line)
            called = re.sub(r"^\d+$", "", SAYS.sub("", i.section).strip(" /&+,:-"))
            name = free_name(at, i.platform, called, taken=("post.md",) if called else ())
            files.write(f"{at}/{name}", raw[piece.start:piece.end].strip() + "\n")
            i.notes = "\n\n".join(x for x in (i.notes, piece.notes) if x)
            rename(f"{path[len(folder) + 1:]}#{i.section}", inside(name))
            out.append((i.key, f"{at}/{name}"))
            moved(s, i, f"{at}/{name}")
        rest = [x for x in T.sections(raw) if x.line not in used and raw[x.start:x.end].strip()]
        if rest:
            old = files.get(f"{at}/{NOTES}")
            files.write(f"{at}/{NOTES}", (old.rstrip("\n") + "\n\n" if old else "# Notes\n\n") + "\n\n".join(f"## {x.heading}\n\n{raw[x.start:x.end].strip()}" for x in rest) + "\n")
        for name in [n for n in own if n.startswith(f"{path[len(folder) + 1:]}#")]:
            del own[name]
        files.delete(path)
    for i in here:
        name = Path(i.path).name
        if i.kind == "article" and i.platform == "medium" and not scan.POST.fullmatch(name):
            at = str(Path(i.path).parent)
            new = f"{at}/{free_name(at, 'medium', '' if name in ('blog-post.md', 'article.md') else name[:-3])}"
            files.write(new, scan.read(i.path))
            files.delete(i.path)
            rename(i.path[len(folder) + 1:], new[len(folder) + 1:])
            own.pop(i.path[len(folder) + 1:], None)
            out.append((i.key, new))
            moved(s, i, new)
    if out:
        keep_manifest(folder, m)
        reread(s)
    return out


def older(s: Session) -> list[str]:
    """The folders that `split` would change."""
    return sorted({i.folder for i in A.live(s) if i.section or i.kind == "article" and i.platform == "medium" and not scan.POST.fullmatch(Path(i.path).name)})


def own_file(s: Session, i: Item) -> Item:
    """Before a post changes: it's alone in its file."""
    if i.section:
        split(s, i.folder)
    return i


# ---------- changes ----------
def set_title(s: Session, i: Item, title: str) -> tuple[str, dict]:
    """A title of your own, in content.yml. Empty: the one that comes from the text."""
    title = " ".join(title.split())
    if len(title) > 200:
        raise A.Problem("A title can have up to 200 characters")
    was = i.title if i.title_set else ""
    if title != was:
        own_file(s, i)
        m, name = scan.manifest(i.folder), A.manifest_name(i)
        own = entries(m)
        entry = {**{k: v for k, v in entry_of(i.folder, own, name).items() if k != "title"}, **({"title": title} if title else {})}
        own.pop(name, None)
        if entry:
            own[name] = entry
        keep_manifest(i.folder, m)
        reread(s)
    return ("Title changed" if title else "The title comes from the text again"), {"title": [i.id, was]}


def set_platform(s: Session, i: Item, platform: str) -> None:
    """For a text that's under the wrong one. The text stays the same, its file gets another name."""
    if platform not in PLATFORM:
        raise A.Problem("Unknown platform")
    if platform == i.platform:
        return
    if GROUP_OF[i.kind] != "written" or platform not in (*WRITTEN, "none"):
        raise A.Problem("This can't go to that platform")
    own_file(s, i)
    if platform == i.platform:                   # splitting has settled it
        return
    files, m, old = space.current().files, scan.manifest(i.folder), i.path
    own, at = entries(m), str(Path(old).parent)
    new = f"{at}/{free_name(at, platform)}"
    entry = {k: v for k, v in entry_of(i.folder, own, A.manifest_name(i)).items() if k not in ("platform", "platforms", "kind")}
    own.pop(A.manifest_name(i), None)
    files.write(new, scan.read(old))
    files.delete(old)
    if entry:
        own[new[len(i.folder) + 1:]] = entry
    keep_manifest(i.folder, m)
    moved(s, i, new)
    reread(s)


def subject_for(subject: str, title: str, body: str) -> str:
    """An article needs one. What you typed, else its title, else how the text starts."""
    return " ".join(subject.split()) or " ".join(title.split()) or scan.post_title(body)


def write(s: Session, folder: str, title: str, platforms: list[str], subject: str, body: str, numbers: list[int], own_title: str = "") -> list[Item]:
    """Puts a new text in this folder, in a file for each platform. `title`: the subject of an article that was given none."""
    body, own_title = body.replace("\r\n", "\n").strip(), " ".join(own_title.split())[:200]
    if not platforms or not set(platforms) <= set(WRITTEN):
        raise A.Problem("This can't have a version for that platform" if platforms else "Choose a platform")
    if not body:
        raise A.Problem("The text is empty")
    files, m = space.current().files, scan.manifest(folder)
    own, fresh, changed, keys = entries(m), not files.exists(folder), False, []
    if fresh and numbers:
        m["issues"], changed = numbers, True
    for platform in [p for p in WRITTEN if p in platforms]:
        text = body
        if platform == "medium":
            text = f"# {subject_for(subject, own_title or title, body)}\n\n{body}"
            p = T.find_article(text)
            if text[p.start:p.end] != body:
                raise A.Problem("That text starts with a note, or ends with a checklist, which wouldn't be posted")
        name = free_name(folder, platform, taken=own)
        entry: dict = {}
        if own_title:
            entry["title"] = own_title
        if not fresh and numbers and numbers != scan.numbers(m.get("issues")):
            entry["issues"] = numbers
        if entry:
            own[name], changed = entry, True
        files.write(f"{folder}/{name}", text + "\n")
        keys.append(f"{folder}/{name}")
    if changed:
        keep_manifest(folder, m)
    if fresh:
        scan.add_agents(folder)
    reread(s)
    found = {i.key: i for i in s.scalars(select(Item).where(Item.key.in_(keys)))}
    if len(found) != len(keys):
        raise A.Problem(f"Saved in {folder}, but it couldn't be read back as a post")
    return [found[k] for k in keys]


def add(s: Session, source: Item, platform: str, subject: str, body: str) -> Item:
    """A new text for another platform. It takes over the source's issues, blasts and post priority."""
    if GROUP_OF[source.kind] != "written":
        raise A.Problem("This can't have a version for that platform")
    [i] = write(s, source.folder, source.title, [platform], subject, body, [x.issue_number for x in source.issues])
    i.post_priority, i.post_priority_from = source.post_priority, source.post_priority_from
    A.set_link(s, i.id, source.id, "derived_from", True)
    for b in [x.blast for x in source.blasts]:
        join(s, b, [i])
    A.queue_post_labels(s, A.issues_of([i]))
    return i


def join(s: Session, b: Blast, new: list[Item]) -> None:
    A.set_blast_items(s, b, [x.item_id for x in b.items if not x.item.missing] + [i.id for i in new])


def add_to_blast(s: Session, b: Blast, platforms: list[str], subject: str, body: str, title: str = "") -> list[Item]:
    """A new post in a blast. It takes over the issues of the posts beside it, and the blast's post priority."""
    here = [x.item for x in b.items if not x.item.missing]
    folder, _ = A.home(b, A.new_parent(A.live(s), scan.Config.load()))
    if not folder:
        raise A.Problem("There's no place for a new folder. Add one such as posts/* to folders in your settings")
    beside = [i for i in here if i.folder == folder and GROUP_OF[i.kind] == "written"]
    numbers = [x.issue_number for x in beside[0].issues] if beside else list(dict.fromkeys(i.issues[0].issue_number for i in here if i.issues))
    level = order.levels(s).get(b.id)
    new = write(s, folder, b.name, platforms, subject, body, numbers, title)
    if level:
        for i in new:
            i.post_priority, i.post_priority_from = int(level + 0.5), "blast"
    join(s, b, new)
    A.queue_post_labels(s, A.issues_of(new))
    return new


def remove(s: Session, i: Item) -> str:
    """Deletes the text's file. A copy goes to the trash."""
    if GROUP_OF[i.kind] != "written":
        raise A.Problem("Only written posts can be deleted here")
    own_file(s, i)
    files, m, touched = space.current().files, scan.manifest(i.folder), A.issues_of([i])
    copy = files.trash(i.path, scan.read(i.path))
    if entries(m).pop(A.manifest_name(i), None) is not None:
        keep_manifest(i.folder, m)
    files.delete(i.path)
    s.delete(i)
    reread(s)
    A.queue_post_labels(s, touched)
    return copy
