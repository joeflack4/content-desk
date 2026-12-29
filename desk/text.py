"""Finds the part of a markdown file that gets posted, and puts an edited version back in the same place."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import space
from .vocab import PLATFORM

NAMES = {"linkedin": r"\blinkedin\b", "x": r"\bx\b|\btwitter\b", "bluesky": r"\bbluesky\b", "medium": r"\bmedium\b"}
NOTE = re.compile(r"not (yet )?(published|posted)", re.I)
FENCE = re.compile(r"^(```|~~~)")
URL = re.compile(r"https?://[^\s)\]>]+|(?<![\w@.])(?:[\w-]+\.)+(?:com|dev|org|io|net|app)(?:/[^\s)\]>]*)?")


@lru_cache
def marks(name: str) -> tuple[re.Pattern, re.Pattern]:
    """What says that something is missing, and which parts of an article's file are for you, not for readers."""
    me = "|".join(["todo", *([re.escape(name)] if name else [])])
    return (re.compile(rf"\[(?:(?:{me})\b[^\]]*|[^\]\n]{{0,40}}\blink\b[^\]\n]*)\](?!\()", re.I),
            re.compile(rf"^(before (publishing|posting)|notes for (?:me|{me})|publishing checklist)\b", re.I))


@dataclass
class Section:
    """A heading and its own text, up to the next heading."""
    level: int
    heading: str
    line: int      # where the heading line starts
    start: int     # where the text under it starts
    end: int
    parents: list[str] = field(default_factory=list)


@dataclass
class Piece:
    """The posted text is raw[start:end]. For an article the subject is raw[subject[0]:subject[1]]."""
    start: int
    end: int
    notes: str
    subject: tuple[int, int] | None = None


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:20]


def sections(raw: str) -> list[Section]:
    out: list[Section] = []
    pos, fenced = 0, None
    for line in raw.splitlines(keepends=True):
        mark = FENCE.match(line)
        if mark:
            fenced = None if fenced == mark[1] else fenced or mark[1]
        elif not fenced and (h := re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)):
            if out:
                out[-1].end = pos
            level = len(h[1])
            parents: list[str] = []
            want = level
            for s in reversed(out):
                if s.level < want:
                    parents.insert(0, s.heading)
                    want = s.level
            out.append(Section(level, h[2], pos, pos + len(line), len(raw), parents))
        pos += len(line)
    return out


def trim(raw: str, start: int, end: int) -> tuple[int, int]:
    while start < end and raw[start].isspace():
        start += 1
    while end > start and raw[end - 1].isspace():
        end -= 1
    return start, end


def skip_notes(raw: str, start: int, end: int, only: re.Pattern | None = None) -> tuple[int, list[str]]:
    """Leading paragraphs in italics are notes about the text. `only` limits it to the ones that match."""
    notes = []
    while True:
        start, _ = trim(raw, start, end)
        para = re.match(r"(?s)(?:(?!\n\s*\n).)+", raw[start:end])
        text = para[0].strip() if para else ""
        if re.fullmatch(r"(?s)\*[^*\s].*[^*]\*|\*\S\*|_[^_].*_", text) and "**" not in text[:3] and (not only or only.search(text)):
            notes.append(text.strip("*_"))
            start += len(para[0])
        else:
            return start, notes


def find_post(raw: str, start: int, end: int) -> Piece:
    """A social post: the one code block if there is exactly one, else everything after the notes."""
    fences = list(re.finditer(r"(?ms)^```(?:text|txt|md|markdown)?[ \t]*\n(.*?)\n?^```[ \t]*$", raw[start:end]))
    if len(fences) == 1:
        a, b = start + fences[0].start(1), start + fences[0].end(1)
        around = (raw[start:start + fences[0].start()].strip(), raw[start + fences[0].end():end].strip())
        return Piece(a, b, "\n\n".join(x for x in around if x))
    begin, notes = skip_notes(raw, start, end)
    a, b = trim(raw, begin, end)
    return Piece(a, b, "\n\n".join(notes))


def find_article(raw: str) -> Piece:
    S, tail = sections(raw), marks(space.current().settings.name)[1]
    head = S[0] if S and S[0].level == 1 else None
    start, end, notes = (head.start if head else 0), len(raw), []
    for s in S[1:]:
        if s.level == 2 and tail.match(s.heading):
            end = s.line
            notes.append(raw[s.line:].strip())
            break
    begin, lead = skip_notes(raw, start, end, NOTE)
    a, b = trim(raw, begin, end)
    subject = None
    if head:
        at = raw.index(head.heading, head.line)
        subject = (at, at + len(head.heading))
    return Piece(a, b, "\n\n".join(lead + notes), subject)


def platforms_in(heading: str) -> list[str]:
    return [p for p, rx in NAMES.items() if re.search(rx, heading, re.I)]


def find_section(raw: str, name: str) -> Section | None:
    """`name` is the headings joined by '/', as in an item's key."""
    for s in sections(raw):
        if "/".join([*s.parents[1:], s.heading]) == name:
            return s
    return None


def thread_parts(text: str) -> list[str]:
    parts = re.split(r"(?m)^\s*\d+[.)/]\s+", text)
    return [p.strip() for p in parts[1:]] if len(parts) > 3 and not parts[0].strip() else []


def length(text: str, platform: str) -> int:
    """Characters as the platform counts them. X counts every link as 23, and emoji and CJK as 2."""
    if platform != "x":
        return len(text)
    rest = URL.sub("", text)
    wide = sum(1 for c in rest if not (ord(c) < 0x1100 or 0x2000 <= ord(c) <= 0x200D or 0x2010 <= ord(c) <= 0x201F or 0x2032 <= ord(c) <= 0x2037))
    return len(rest) + wide + 23 * len(URL.findall(text))


def measure(text: str, platform: str, thread: bool) -> dict:
    limit = PLATFORM[platform]["limit"]
    parts = thread_parts(text) if thread else [text]
    return {"words": len(re.findall(r"\b[\w'’-]+\b", text)), "chars": length(text, platform),
            "over_limit": bool(limit) and any(length(p, platform) > limit for p in parts), "gaps": marks(space.current().settings.name)[0].findall(text)}
