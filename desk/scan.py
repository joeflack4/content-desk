"""Reads the content folders: which files there are, and which posts they hold."""
from __future__ import annotations

import fnmatch
import json
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import text as T
from .settings import FOLDER, Settings
from .vocab import REPO

MANIFEST = "content.yml"
NOTE = "# Which GitHub issue this content belongs to: the first is the main one. See the README of Content Desk.\n"
# Headings in social-posts.md that aren't posts.
ASIDE = re.compile(r"^(sources?|before (posting|publishing)|notes?|checklist|publishing|posting|status|facts|claims|images?|pictures|media|hashtags|schedule|plan)\b", re.I)
MEDIA = {".mp4", ".mov", ".webm", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


@dataclass
class Found:
    key: str
    folder: str
    path: str
    title: str
    kind: str
    platform: str
    section: str | None = None
    text: str = ""
    seconds: float | None = None
    issues: list[int] = field(default_factory=list)
    project: str | None = None
    title_set: bool = False
    also: list[str] = field(default_factory=list)   # other files that say when it changed


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


class Config(Settings):
    """The settings, as they are now: a change to them counts at the next sync."""

    @classmethod
    def load(cls) -> "Config":
        return cls.read(REPO)

    def folder_of(self, path: str) -> str | None:
        """The piece of work a file belongs to. None: not content. '': nobody knows."""
        if any(part.startswith(".") for part in path.split("/")):       # .claude, .agents, .github: tools, never content
            return None
        if matches(path, [*self.not_content, f"{FOLDER}/*", "*/AGENTS.md", "*/CLAUDE.md"]):
            return None
        if str(Path(path).parent) in self.not_content_here:
            return None
        parts = path.split("/")
        for pattern in self.folders:
            n = pattern.count("/") + 1
            if len(parts) > n and fnmatch.fnmatchcase("/".join(parts[:n]), pattern):
                return "/".join(parts[:n])
        return ""


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), "-c", "core.quotepath=off", *args], check=True, capture_output=True, text=True).stdout


def files(cfg: Config, only: list[str] | None = None) -> dict[str, tuple[str, int, int]]:
    """{path: (folder, size, time)} for every tracked or new file that should be content. `only`: in these folders."""
    out = {}
    for path in git("ls-files", "-co", "--exclude-standard", "-z", "--", *(only or [])).split("\0"):
        folder = cfg.folder_of(path) if path else None
        if folder is None:
            continue
        try:
            st = (REPO / path).stat()
        except FileNotFoundError:
            continue
        out[path] = (folder, st.st_size, st.st_mtime_ns)
    return out


def add_agents(only: str | None = None) -> list[str]:
    """Every content folder has an AGENTS.md that says where an agent finds its instructions. `only`: just this one."""
    cfg = Config.load()
    text = (REPO / cfg.agents_file).read_text() if cfg.agents_file else "".join(f"Read `{g}`, from the root of this repo.\n" for g in cfg.guides[:1])
    new = [f for f in ([only] if only else sorted({v[0] for v in files(cfg).values() if v[0]})) if not (REPO / f / "AGENTS.md").exists()]
    for f in new:
        (REPO / f / "AGENTS.md").write_text(text)
    return new


def commit_dates(only: list[str] | None = None) -> dict[str, str]:
    """{path: when it was last committed}. A file's own time is only when it was checked out."""
    out: dict[str, str] = {}
    if not git("rev-list", "-n1", "--all").strip():            # nothing committed yet
        return out
    when = ""
    for line in git("log", "--format=%x01%cI", "--name-only", "--", *(only or [])).splitlines():
        if line.startswith("\x01"):
            when = datetime.fromisoformat(line[1:]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif line:
            out.setdefault(line, when)
    return out


def changed_files(only: list[str] | None = None) -> set[str]:
    return {line[3:].strip('"') for line in git("status", "--porcelain", "-uall", "--", *(only or [])).splitlines()}


def manifest(folder: str) -> dict:
    p = REPO / folder / MANIFEST
    d = yaml.safe_load(p.read_text()) if p.exists() else None
    return d if isinstance(d, dict) else {}


def write_manifest(folder: str, d: dict) -> None:
    (REPO / folder / MANIFEST).write_text(NOTE + yaml.safe_dump(d, sort_keys=False, allow_unicode=True, default_flow_style=None, width=1000))


def numbers(v) -> list[int]:
    return list(dict.fromkeys(int(x) for x in (v if isinstance(v, list) else [v]) if x))


def read(path: str) -> str:
    return (REPO / path).read_text(encoding="utf-8", errors="replace")


def script_text(raw: str) -> str:
    return re.sub(r"\A#[^\n]*\n", "", raw).strip()


def first_heading(raw: str, path: str) -> str:
    m = re.search(r"(?m)^#\s+(.+)$", raw)
    return m[1].strip() if m else Path(path).stem.replace("-", " ").capitalize()


def description_path(key: str, folder: str, path: str) -> str:
    """Where a video's title and description for YouTube are kept."""
    if key == folder:
        return f"{folder}/description.txt"
    return re.sub(r"\.\w+$", "", path) + ".description.txt"


def description(path: str) -> tuple[str, str]:
    p = REPO / path
    if not p.exists():
        return "", ""
    head, _, rest = p.read_text().strip().partition("\n")
    return head.strip(), rest.strip()


def folder_items(folder: str, paths: list[str], cfg: Config) -> list[Found]:
    m = manifest(folder)
    if m.get("not_a_post"):                                    # a reason, in words
        return []
    base = numbers(m.get("issues"))
    own: dict = m.get("items") or {}
    project = next((v for word, v in cfg.projects.items() if word in folder), None)
    out: list[Found] = []

    def add(f: Found, name: str) -> None:
        """`name` is how content.yml refers to it: the path inside the folder, and #heading for a section."""
        o = own.get(name, {})
        if o == "support" or (isinstance(o, dict) and o.get("support")):
            return
        f.issues = numbers(o.get("issues")) or f.issues or base
        f.title, f.title_set, f.kind = str(o.get("title") or f.title), bool(o.get("title")), o.get("kind", f.kind)
        f.project = project
        for p in o.get("platforms") or [o.get("platform", f.platform)]:
            key = f"{f.key}@{p}" if f.section else f.key
            out.append(Found(**{**f.__dict__, "key": key, "platform": p}))

    def video(key: str, path: str, title: str, tall: bool, seconds: float | None, name: str, script: str | None, issues=(), also=()) -> None:
        desc = description_path(key, folder, path)
        head, body = description(desc)
        spoken = script_text(read(script)) if script else ""
        kind = "short" if tall and (seconds or 0) <= 180 else "video"
        add(Found(key, folder, path, head or title, kind, "youtube", text="\n\n".join(x for x in (body, spoken) if x), seconds=seconds, issues=list(issues), also=[desc, *([script] if script else []), *also]), name)

    here = {p[len(folder) + 1:]: p for p in paths}
    if "video.json" in here:                                   # a video that's built from this file
        d = json.loads(read(here["video.json"]))
        try:
            seconds = json.loads(read(here["timing.json"]))["seconds"]
        except (KeyError, ValueError):
            seconds = None
        video(folder, here["video.json"], d.get("title") or Path(folder).name, d.get("format") == "tall", seconds, "video.json", here.get("script.md"))
        return out
    if "module.json" in here:                                  # a clip that other videos use
        d = json.loads(read(here["module.json"]))
        seconds = max((f.get("seconds", 0) for f in d.get("formats", {}).values()), default=None)
        script = here.get("script.md")
        add(Found(folder, folder, here["module.json"], d["title"], "clip", "none", text=script_text(read(script)) if script else "", seconds=seconds, issues=numbers(d.get("issues", [])), also=[script] if script else []), "module.json")
        return out
    whole = own.get(".")                                       # content.yml says that the folder itself is one video
    if isinstance(whole, dict) or ("description.txt" in here and matches(folder, cfg.video_folders)):
        path = here.get("script.md") or here.get("description.txt") or here.get("README.md") or f"{folder}/{MANIFEST}"
        w = whole or {}
        video(folder, path, w.get("title") or Path(folder).name, w.get("kind", "short" if "short" in folder else "video") == "short", w.get("seconds"), ".", here.get("script.md"))
        return out
    for name, path in sorted(here.items()):
        stem = Path(name).name
        if isinstance(own.get(name), dict) and own[name].get("kind") == "article" or re.fullmatch(r"(blog-post|article|.*-article)\.md", stem):
            raw = read(path)
            piece = T.find_article(raw)
            # Nothing says where it goes: Unaffiliated, until you or content.yml do.
            says = raw + (read(here["social-posts.md"]) if "social-posts.md" in here else "")
            add(Found(path, folder, path, first_heading(raw, path), "article", "medium" if re.search(r"\bMedium\b", says) else "none", text=raw[piece.start:piece.end]), name)
        elif stem == "social-posts.md":
            raw = read(path)
            for s in T.sections(raw):
                if s.level == 1:
                    continue
                label = "/".join([*s.parents[1:], s.heading])
                o = own.get(f"{name}#{label}")
                on = [None] if isinstance(o, dict) and (o.get("platforms") or o.get("platform")) else T.platforms_in(s.heading) or (T.platforms_in(s.parents[1]) if len(s.parents) > 1 else [])
                if not on and not any(ASIDE.match(h) for h in [*s.parents[1:], s.heading]):
                    on = ["none"]
                piece = T.find_post(raw, s.start, s.end)
                body = raw[piece.start:piece.end]
                if not body.strip():
                    continue
                thread = len(T.thread_parts(body)) > 1
                for p in on:
                    add(Found(f"{path}#{label}", folder, path, post_title(body), "thread" if thread else "post", p or "x", section=label, text=body), f"{name}#{label}")
        elif name.endswith(".json") and "/" not in name and isinstance(d := safe_json(path), dict) and "parts" in d and "title" in d:   # a planned cut of clips
            script = here.get(name[:-5] + ".md")
            video(path[:-5], path, d["title"], d.get("format") == "tall", d.get("seconds"), name, script, numbers(d.get("issue") or []))
        elif is_script(name, folder, cfg) or (isinstance(own.get(name), dict) and own[name].get("kind") in ("video", "short")):
            script = path if path.endswith(".md") else None    # a video without a script is known by its source file
            video(path, path, first_heading(read(path), path) if script else Path(path).stem, False, None, name, script)
    return out


def is_script(name: str, folder: str, cfg: Config) -> bool:
    if not name.endswith(".md") or Path(name).name == "README.md":
        return False
    return matches(folder, cfg.script_folders) or "scripts" in Path(name).parts[:-1] or Path(name).name in ("script.md", "short-script.md")


def safe_json(path: str):
    try:
        return json.loads(read(path))
    except ValueError:
        return None


def post_title(body: str) -> str:
    """A social post has no title, so its first sentence stands in."""
    line = next((x for x in body.splitlines() if x.strip()), "")
    line = re.sub(r"^\d+[.)]\s+|[*_`#]+", "", line.strip())
    first = re.match(r".{25,}?[.!?](?=\s|$)", line)
    line = first[0] if first else line
    return line if len(line) <= 90 else line[:88].rsplit(" ", 1)[0] + "…"
