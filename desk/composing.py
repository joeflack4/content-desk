"""Where a new post is written on each platform. Your own address, or a user name for it, is a decision: see planning.py."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Posting
from .space import Problem
from .vocab import PLATFORM, WRITE_AT

HOLES = {"text", "username"}


def addresses(s: Session) -> dict[str, dict]:
    """`url`: the one that counts. It can hold {text} and {username}, which the page fills in."""
    own = {p.platform: p for p in s.scalars(select(Posting))}
    return {k: {"url": own[k].url or usual if k in own else usual, "usual": usual, "username": own[k].username if k in own else None} for k, usual in WRITE_AT.items()}


def set_address(s: Session, platform: str, changes: dict) -> None:
    """Empty: the usual address, or no user name."""
    if platform not in WRITE_AT:
        raise Problem("Unknown platform")
    p = s.get(Posting, platform) or Posting(platform=platform)
    if "url" in changes:
        url = (changes["url"] or "").strip()
        if url and (not re.match(r"https://[^\s/]+", url) or re.search(r"\s", url) or len(url) > 1000):
            raise Problem(f"The address for {PLATFORM[platform]['name']} has to start with https://")
        if unknown := set(re.findall(r"\{([^}]*)\}", url)) - HOLES:
            raise Problem(f"An address can hold {{text}} and {{username}}, but not {{{sorted(unknown)[0]}}}")
        p.url = url if url != WRITE_AT[platform] else None
        p.url = p.url or None
    if "username" in changes:
        name = (changes["username"] or "").strip().lstrip("@")
        if name and not re.fullmatch(r"[\w.\-]{1,100}", name):
            raise Problem("A user name has only letters, digits, dots, dashes and underscores")
        p.username = name or None
    if p.url or p.username:
        s.add(p)
    elif p in s:
        s.delete(p)
    s.flush()
