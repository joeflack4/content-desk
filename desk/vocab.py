"""Words the whole app shares: priority levels, platforms, statuses."""
from __future__ import annotations

import os

from . import settings

APP = settings.APP
REPO = settings.content_folder()
DATA = settings.data_folder()
SET = settings.Settings.read(REPO)
GITHUB = SET.github
NAME = SET.name or "the author"

# 1 is the most urgent. The words are the ones GitHub's labels use.
LEVELS = {1: "very-high", 2: "high", 3: "mid-high", 4: "mid", 5: "mid-low", 6: "low"}
LEVEL_NAMES = {1: "very high", 2: "high", 3: "medium high", 4: "medium", 5: "medium low", 6: "low"}
LEVEL_OF = {word: level for level, word in LEVELS.items()}
PREFIX = {"creation": "priority:", "post": "post-priority:"}
POST_COLORS = {1: "0B3D91", 2: "1D5FBF", 3: "4C8BD9", 4: "8FB8EA", 5: "BDD5F2", 6: "DCE8F7"}

PLATFORMS = [
    {"id": "medium", "name": "Medium", "has_subject": True, "limit": None},
    {"id": "linkedin", "name": "LinkedIn", "has_subject": False, "limit": 3000},
    {"id": "x", "name": "X", "has_subject": False, "limit": 280},
    {"id": "bluesky", "name": "Bluesky", "has_subject": False, "limit": 300},
    {"id": "youtube", "name": "YouTube", "has_subject": True, "limit": 5000},
    {"id": "none", "name": "Unaffiliated", "has_subject": False, "limit": None},
]
PLATFORM = {p["id"]: p for p in PLATFORMS}
STATUSES = ["draft", "ready", "unlisted", "posted", "parked"]
AUDIENCES = {"users": "Users", "devs": "Devs / Employers"}
LINK_KINDS = ["derived_from", "promotes", "same_text", "version_of"]
GROUP_OF = {"article": "written", "post": "written", "thread": "written", "video": "video", "short": "video", "clip": "clip"}


EXAMPLE = os.environ.get("DESK_ISSUES")     # the demo: a file that stands in for GitHub


def offline() -> bool:
    return not GITHUB or bool(os.environ.get("DESK_NO_GITHUB"))


def level_from(labels: list[str], which: str) -> int | None:
    """The most urgent level among an issue's labels."""
    found = [LEVEL_OF.get(name.removeprefix(PREFIX[which])) for name in labels if name.startswith(PREFIX[which])]
    return min((x for x in found if x), default=None)
