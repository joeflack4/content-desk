"""Your setup. None of it is in this repo.

~/.config/content-desk/config.yml       which folder holds your content
<content folder>/content-desk/config.yml     everything about that content. See docs/setup.md
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parent.parent
FOLDER = "content-desk"         # in the content folder: the settings and the decisions
NONE_YET = "Content Desk doesn't know your content folder yet. Run: uv run desk init <folder>"


# What a prompt of your own can hold. See posting.py
HOLES = {"post": {"how", "skill", "folder", "title", "platform", "id", "key", "text"}, "blast": {"how", "skill", "folder", "name", "id", "posts"}}
POSTS_ON = {"medium", "linkedin", "x", "bluesky", "youtube", "all"}


def home(name: str, usual: str) -> Path:
    return Path(os.environ.get(name) or Path.home() / usual) / "content-desk"


USER_FILE = home("XDG_CONFIG_HOME", ".config") / "config.yml"


def content_folder() -> Path:
    where = os.environ.get("DESK_REPO")
    if not where and USER_FILE.exists():
        where = (yaml.safe_load(USER_FILE.read_text()) or {}).get("content")
    if not where:
        raise SystemExit(NONE_YET)
    path = Path(where).expanduser().resolve()
    if not path.is_dir():
        raise SystemExit(f"The content folder isn't there: {path}")
    return path


def data_folder() -> Path:
    """The database, chats and deleted texts. Outside this repo, so that they can't be pushed with it."""
    return Path(os.environ.get("DESK_DATA") or home("XDG_DATA_HOME", ".local/share")).expanduser().resolve()


def posting(path: Path, given: dict) -> dict:
    """The setting with all its parts there. A mistake in it is named, as for the others."""
    wrong = lambda what: SystemExit(f"{path}: {what}")
    if not isinstance(given, dict) or (unknown := set(given) - {"skills", *HOLES}):
        raise wrong(f"unknown setting {', '.join(sorted(f'posting.{x}' for x in unknown))}" if isinstance(given, dict) else "posting has to be a list of names and values")
    skills = given.get("skills") or {}
    if not isinstance(skills, dict) or set(skills) - POSTS_ON or not all(isinstance(x, str) for x in skills.values()):
        raise wrong(f"posting.skills takes a skill's name for each of: {', '.join(sorted(POSTS_ON))}")
    for name, holes in HOLES.items():
        text = given.get(name) or ""
        if not isinstance(text, str) or set(re.findall(r"\{(\w+)\}", text)) - holes:
            raise wrong(f"posting.{name} is a text that can hold {', '.join('{' + x + '}' for x in sorted(holes))}")
    return {"skills": skills, "post": given.get("post") or "", "blast": given.get("blast") or ""}


@dataclass
class Settings:
    github: str = ""                                                 # owner/repo whose issues are the ideas. Empty: no GitHub
    name: str = ""                                                   # what the chat calls you
    hide_label: str = ""                                             # issues with this label aren't ideas for content
    folders: list[str] = field(default_factory=lambda: ["posts/*"])  # each folder that matches is a content folder
    not_content: list[str] = field(default_factory=list)
    not_content_here: list[str] = field(default_factory=lambda: ["."])
    one_story: list[str] | None = None                               # folders whose posts all tell one story. Usually all
    video_folders: list[str] = field(default_factory=list)           # each with a description.txt is one video
    script_folders: list[str] = field(default_factory=list)          # each .md in them is a video's script
    projects: dict[str, str] = field(default_factory=dict)           # a word in the path: the project
    guides: list[str] = field(default_factory=lambda: [f"{FOLDER}/blast-agent.md"])   # what the chat is told
    agents_file: str = ""                                            # what `desk agents` copies into content folders
    chat_model: str = "sonnet"
    branch: str = "main"
    commit_as: dict[str, str] = field(default_factory=dict)          # name and email, if not git's own
    posting: dict = field(default_factory=dict)                      # skills, and the words of the prompts to post with

    @classmethod
    def read(cls, repo: Path) -> "Settings":
        path = repo / FOLDER / "config.yml"
        return cls.parse(path.read_text() if path.exists() else "", path)

    @classmethod
    def parse(cls, text: str, path: Path) -> "Settings":
        d = yaml.safe_load(text) or {}
        if unknown := set(d) - {f.name for f in fields(cls)}:
            raise SystemExit(f"{path}: unknown setting {', '.join(sorted(unknown))}")
        s = cls(**{k: v for k, v in d.items() if v is not None})
        if s.github and s.github.count("/") != 1:
            raise SystemExit(f"{path}: github has to be owner/repo")
        s.posting = posting(path, s.posting)
        s.one_story = s.folders if s.one_story is None else s.one_story
        return s
