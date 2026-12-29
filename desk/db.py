"""The database of the current space: SQLite on your computer, a schema of Postgres for each team on the web."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from . import space
from .models import SyncState
from .settings import APP

LOCK = threading.RLock()   # one change at a time: the app on your computer has one user


def engine():
    return space.local().engine


def migrate() -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(APP / "migrations"))
    with engine().begin() as con:
        cfg.attributes["connection"] = con
        command.upgrade(cfg, "head")


@contextmanager
def session():
    """One change: saved at the end, or not at all."""
    with space.current().session() as s:
        yield s


def get(s: Session, key: str, default: str = "") -> str:
    row = s.get(SyncState, key)
    return row.value if row else default


def put(s: Session, key: str, value: str) -> None:
    row = s.get(SyncState, key)
    if row:
        row.value = value
    else:
        s.add(SyncState(key=key, value=value))
        s.flush()


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
