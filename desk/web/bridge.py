"""All that the accounts and teams need from the content side of the web version, in one place.

These are stand-ins. To swap them: import the real ones from schema.py, provider.py, team.py and desk/api.py.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from fastapi import FastAPI
from sqlalchemy import Engine, text

TEXT_LIMIT = 30_000_000


def make_team_schema(engine: Engine, team_id: int) -> None:
    """Makes the team's schema and its tables. Fine to call again."""
    with engine.begin() as con:
        con.execute(text(f'CREATE SCHEMA IF NOT EXISTS "team_{int(team_id)}"'))


def migrate_team_schema(engine: Engine, team_id: int) -> None:
    """Brings a team's tables up to the newest migration."""
    make_team_schema(engine, team_id)


def mount_content_routes(app: FastAPI) -> None:
    """Adds the routes of posts, blasts and files, with their own handlers of errors.

    The app calls them only for a member, inside `team_space`. The stand-in has only an empty /api/data.
    """
    @app.get("/api/data")
    def data():
        return {"items": [], "issues": [], "labels": [], "blasts": [], "platforms": [],
                "coverage": {"settled": [], "unlinked_items": [], "unclaimed_files": [], "unknown_issues": [], "ideas_without_content": [], "files": 0},
                "github": {"waiting": 0, "error": None, "last_sync": None, "last_push": None, "backup_error": None}}


@contextmanager
def team_space(engine: Engine, team_id: int, connection: dict | None) -> Iterator[None]:
    """Makes this team the current space while a request runs. `connection`: {kind, token, config} or None.

    It's entered on the server's event loop, so it mustn't wait for the network or the database: do that on first use.
    """
    yield


def text_usage(engine: Engine, team_id: int) -> tuple[int, int]:
    """Bytes of text that the team stores, and how many it may."""
    return 0, TEXT_LIMIT


def github_usage(connection: dict | None) -> tuple[list[dict], list[str]]:
    """What GitHub says about the team's use of its API, in the shape of /api/account/usage, and what can't be shown."""
    return [], ["GitHub's limits on requests aren't shown yet."]


def connect_options() -> dict[str, bool]:
    """Which services this server can connect a team to."""
    return {"github": False, "drive": False}
