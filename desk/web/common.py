"""Small things that the routes of accounts and teams share."""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator

from fastapi import HTTPException, Request
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.orm import Session

from .tables import Try

SESSION = timedelta(days=30)
LIMITED = "Too many tries. Wait a while and try again."


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hashed(token: str) -> str:
    """Tokens are long and random, so a plain hash is enough, and lets the database find them."""
    return hashlib.sha256(token.encode()).hexdigest()


@contextmanager
def db(engine: Engine) -> Iterator[Session]:
    """One change: saved at the end, or not at all."""
    with Session(engine, expire_on_commit=False) as s, s.begin():
        yield s


def limit(engine: Engine, kind: str, who: str, most: int, minutes: int) -> None:
    """Counts a try in its own transaction, so that it stays counted when the request fails."""
    key = hashed(f"{kind}:{who}")
    with db(engine) as s:
        s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})
        s.execute(delete(Try).where(Try.at < now() - timedelta(days=1)))
        over = s.scalar(select(func.count()).select_from(Try).where(Try.key == key, Try.at > now() - timedelta(minutes=minutes))) >= most
        if not over:
            s.add(Try(key=key, at=now()))
    if over:
        raise HTTPException(429, LIMITED)


def forget_tries(engine: Engine, kind: str, who: str) -> None:
    with db(engine) as s:
        s.execute(delete(Try).where(Try.key == hashed(f"{kind}:{who}")))


def sender(request: Request) -> str:
    """Whose connection this is, for limits. Behind a proxy, the address that the proxy added."""
    if request.app.state.cfg.behind_proxy and (given := request.headers.get("x-forwarded-for")):
        return given.split(",")[-1].strip()
    return request.client.host if request.client else ""


def address(given: str) -> str:
    out = given.strip().lower()
    if len(out) > 254 or not re.fullmatch(r"[^@\s<>,;:\"]+@[^@\s<>,;:\"]+\.[^@\s<>,;:\"]+", out):
        raise HTTPException(400, "That isn't an email address")
    return out


def name_of(given: str, what: str, most: int = 80) -> str:
    out = " ".join(given.split())
    if not out or len(out) > most or not out.isprintable():
        raise HTTPException(400, f"{what} needs 1 to {most} characters")
    return out


def account_id(request: Request) -> int:
    """Who is signed in: the gate in app.py looked it up."""
    if not (id_ := getattr(request.state, "account_id", None)):
        raise HTTPException(401, "Sign in first")
    return id_


@contextmanager
def at_least(seconds: float) -> Iterator[None]:
    """So that the time an answer takes doesn't tell whether there's an account."""
    start = time.monotonic()
    try:
        yield
    finally:
        time.sleep(max(0, seconds - (time.monotonic() - start)))
