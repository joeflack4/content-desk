from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from .models import SyncState
from .vocab import APP, DATA

LOCK = threading.RLock()   # one change at a time: the app has one user
_engine = None


def engine():
    global _engine
    if _engine is None:
        DATA.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(f"sqlite:///{DATA / 'content.db'}", connect_args={"timeout": 30})

        @event.listens_for(_engine, "connect")
        def setup(con, _):
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA journal_mode=WAL")
    return _engine


def migrate() -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(APP / "migrations"))
    with engine().begin() as con:
        cfg.attributes["connection"] = con
        command.upgrade(cfg, "head")


@contextmanager
def session():
    """One change: saved at the end, or not at all."""
    with LOCK, Session(engine(), expire_on_commit=False) as s:
        with s.begin():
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
