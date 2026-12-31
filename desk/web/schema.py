"""A schema for each team in Postgres, with the tables of the local database and a few for its files.

The tables come from the models, and are stamped with the newest migration. Later migrations run in every schema."""
from __future__ import annotations

import re
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import BigInteger, Connection, Engine, Identity, MetaData, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .. import space
from ..models import WORDS, Base
from ..settings import APP

LOCKS = 7364        # the first half of an advisory lock's number. The team is the second


class Web(DeclarativeBase):
    """What only the web needs in a team's schema. A migration for these has to skip SQLite."""
    metadata = MetaData(naming_convention=Base.metadata.naming_convention)
    type_annotation_map = {str: WORDS}


class StoreFile(Web):
    """A file as it was last read from the provider. No text: it isn't one, or it's too large."""
    __tablename__ = "store_files"
    path: Mapped[str] = mapped_column(primary_key=True)
    size: Mapped[int] = mapped_column(BigInteger)
    sha: Mapped[str]
    text: Mapped[str | None] = mapped_column(Text)
    committed_at: Mapped[str]


class StoreEdit(Web):
    """What the app changed since then. No text: deleted."""
    __tablename__ = "store_edits"
    path: Mapped[str] = mapped_column(primary_key=True)
    text: Mapped[str | None] = mapped_column(Text)
    base_sha: Mapped[str | None]               # what it was changed from. None: it's new
    edited_at: Mapped[int] = mapped_column(BigInteger)      # ns


class Trash(Web):
    __tablename__ = "trash"
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    path: Mapped[str]
    text: Mapped[str] = mapped_column(Text)
    at: Mapped[str]


def connect(url: str, **more) -> Engine:
    """The one engine that all teams share. From here on nothing falls back on a content folder of this computer."""
    space.web_only()
    url = re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg://", url)
    # No prepared statements: a pooler in front of Postgres may give each transaction another connection.
    return create_engine(url, **{"pool_pre_ping": True, "pool_size": 5, "max_overflow": 5, "pool_recycle": 240, "connect_args": {"prepare_threshold": None}, **more})


def name(team_id: int) -> str:
    if type(team_id) is not int or not 0 < team_id < 2**31:
        raise ValueError("A team's number is a whole number")
    return f"team_{team_id}"


def lock(con, team_id: int, seconds: int = 20) -> None:
    """Until the end of the transaction, nobody else changes this team."""
    con.execute(text("SELECT set_config('lock_timeout', :wait, true), pg_advisory_xact_lock(:a, :b)"), {"wait": f"{seconds}s", "a": LOCKS, "b": team_id})


@contextmanager
def inside(con: Connection, team_id: int):
    """What names no schema means the team's, until the end of this block."""
    before = con.get_execution_options().get("schema_translate_map")
    con.execution_options(schema_translate_map={None: name(team_id)})
    try:
        yield con
    finally:
        con.execution_options(schema_translate_map=before)


def scripts() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(APP / "migrations"))
    return cfg


def newest() -> str:
    return ScriptDirectory.from_config(scripts()).get_current_head()


def create(con: Connection, team_id: int) -> None:
    """In the caller's transaction, so that a team and its schema come together or not at all."""
    con.execute(text(f"CREATE SCHEMA {name(team_id)}"))
    with inside(con, team_id):
        Base.metadata.create_all(con, checkfirst=False)
        Web.metadata.create_all(con, checkfirst=False)
    MigrationContext.configure(con, opts={"version_table_schema": name(team_id)}).stamp(ScriptDirectory.from_config(scripts()), "head")


def teams(con: Connection) -> list[int]:
    return sorted(int(m[1]) for x in inspect(con).get_schema_names() if (m := re.fullmatch(r"team_(\d+)", x)))


def migrate(engine: Engine) -> list[int]:
    """Brings every team's schema up to date, each in its own transaction. Returns the teams that weren't.

    A schema that's newer than this program stays as it is. That happens while a new version goes online, and after going back
    to an older one, which then has to start: so a migration may add things, but not take away or rename what the version before needs."""
    known = {x.revision for x in ScriptDirectory.from_config(scripts()).walk_revisions()}
    with engine.connect() as con:
        all_ = teams(con)
    done = []
    for team_id in all_:
        with engine.begin() as con:
            lock(con, team_id, 60)
            now = con.scalar(text(f"SELECT version_num FROM {name(team_id)}.alembic_version"))
            if now == newest() or now not in known:
                continue
            con.execute(text(f"SET LOCAL search_path TO {name(team_id)}"))      # migrations name no schema
            cfg = scripts()
            cfg.attributes["connection"] = con
            command.upgrade(cfg, "head")
            done.append(team_id)
    return done


def drop(engine: Engine, team_id: int) -> None:
    """Only for tests: everything of this team is gone."""
    with engine.begin() as con:
        con.execute(text(f"DROP SCHEMA IF EXISTS {name(team_id)} CASCADE"))
