"""The tables that all teams share, in the schema `public`. Each team's own tables are in its schema: see schema.py."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Engine, ForeignKey, MetaData, String, Text, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

VERSION = 1
STEPS: dict[int, list[str]] = {}    # {2: ["ALTER TABLE public.accounts ..."]}: what a database that has version 1 still needs


class Shared(DeclarativeBase):
    metadata = MetaData(schema="public", naming_convention={"ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s", "fk": "fk_%(table_name)s_%(column_0_name)s", "pk": "pk_%(table_name)s"})
    type_annotation_map = {datetime: DateTime(timezone=True)}


def of(column: str, on_delete: str = "CASCADE"):
    return ForeignKey(f"public.{column}", ondelete=on_delete)


class Account(Shared):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)      # trimmed, lower case
    name: Mapped[str]
    password_hash: Mapped[str]
    verified_at: Mapped[datetime | None]
    must_verify: Mapped[bool] = mapped_column(default=False)          # signed up without an invite: no way in before the mail's link
    pending_team: Mapped[str | None]                                   # made when the address is verified
    created_at: Mapped[datetime]


class SessionRow(Shared):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(of("accounts.id"), index=True)
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class Team(Shared):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    created_at: Mapped[datetime]


class Member(Shared):
    __tablename__ = "members"
    team_id: Mapped[int] = mapped_column(of("teams.id"), primary_key=True)
    account_id: Mapped[int] = mapped_column(of("accounts.id"), primary_key=True, index=True)
    joined_at: Mapped[datetime]


class Invite(Shared):
    """Two links to one invite. Only the mailed one shows that its reader has the mailbox: the other one the inviter saw."""
    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(of("teams.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    token_hash: Mapped[str] = mapped_column(unique=True)
    mail_hash: Mapped[str | None] = mapped_column(unique=True)
    created_by: Mapped[int | None] = mapped_column(of("accounts.id", "SET NULL"))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class MailToken(Shared):
    __tablename__ = "mail_tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(of("accounts.id"), index=True)
    kind: Mapped[str]          # verify, reset
    expires_at: Mapped[datetime]


class Connection(Shared):
    """A team's way to its content at a provider."""
    __tablename__ = "connections"
    team_id: Mapped[int] = mapped_column(of("teams.id"), primary_key=True)
    kind: Mapped[str]          # github, drive
    token: Mapped[str] = mapped_column(Text)          # encrypted
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(of("accounts.id", "SET NULL"))
    created_at: Mapped[datetime]


class Try(Shared):
    """One go at something that's limited. The key is a hash, so no address is kept here."""
    __tablename__ = "tries"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(index=True)
    at: Mapped[datetime] = mapped_column(index=True)


class Version(Shared):
    __tablename__ = "schema_version"
    version: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)


def create(engine: Engine) -> None:
    """Makes what's missing. Safe when several servers start at once."""
    with engine.begin() as con:
        con.execute(text("SELECT pg_advisory_xact_lock(8791001)"))
        Shared.metadata.create_all(con)
        with Session(con) as s:
            row = s.scalars(select(Version)).first()
            have = row.version if row else VERSION
            for n in range(have + 1, VERSION + 1):
                for step in STEPS[n]:
                    con.execute(text(step))
            if row:
                s.delete(row)
                s.flush()
            s.add(Version(version=max(have, VERSION)))
            s.flush()
