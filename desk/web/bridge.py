"""Where the accounts and teams meet the content: a team's schema, its space, its connection, and the routes of posts and blasts."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import partial

import httpx
from fastapi import APIRouter, FastAPI
from pydantic import BaseModel, Field
from sqlalchemy import Engine

from .. import routes as content
from .. import space
from . import github_app, schema, tasks, team
from .config import Config
from .files import MOST_TEXT
from .github_api import GithubApi

HTTP = httpx.Client(timeout=httpx.Timeout(60, connect=10))      # shared, so that connections are kept
router = APIRouter(prefix="/api")


class Paths(BaseModel):
    paths: list[str] = Field(max_length=500)


def make_team_schema(engine: Engine, team_id: int) -> None:
    with engine.begin() as con:
        schema.create(con, team_id)


def mount_content_routes(app: FastAPI) -> None:
    """Only for a member, inside `team_space`: the gate in app.py sees to both."""
    app.include_router(router)
    app.include_router(content.router)
    content.handlers(app)


def provider(cfg: Config, connection: dict | None) -> GithubApi | None:
    if not connection or connection["kind"] != "github" or not cfg.github_app:
        return None
    c = connection["config"]
    return GithubApi(c["repo"], lambda: github_app.token(cfg.github_app, c["installation"], c["repo"]), c.get("branch"), HTTP)


def open_team(engine: Engine, cfg: Config, team_id: int, connection: dict | None, who: tuple[int | None, str] = (None, "")) -> team.Team:
    later = partial(tasks.enqueue, cfg) if cfg.background else None
    return team.open_space(engine, team_id, provider(cfg, connection), who, later)


def team_space(engine: Engine, cfg: Config, team_id: int, connection: dict | None, who: tuple[int | None, str]):
    """This team is the current space while a request runs. Entered on the server's event loop, and it doesn't wait for anything."""
    return space.use(open_team(engine, cfg, team_id, connection, who))


def usage(engine: Engine, cfg: Config, team_id: int, connection: dict | None) -> dict:
    """What can be known. Each limit of GitHub is this team's own: every installation has its own."""
    here = open_team(engine, cfg, team_id, connection)
    u = team.usage(here)
    out = [{"id": "text", "name": "Text stored", "used": u["text_bytes"], "limit": MOST_TEXT, "unit": "bytes", "resets_at": None, "share": u["text_bytes"] / MOST_TEXT, "note": "All the text of this team's content."}]
    names = {"core": "GitHub: requests for files", "graphql": "GitHub: points for texts, issues and commits"}
    for id_, name in names.items():
        n = u["limits"].get(id_)
        if here.provider and n and n["limit"]:
            over = n["reset"] <= datetime.now(timezone.utc).timestamp()        # the hour is over since GitHub told
            used = 0 if over else n["used"]
            out.append({"id": id_, "name": name, "used": used, "limit": n["limit"], "unit": "this hour", "resets_at": None if over else datetime.fromtimestamp(n["reset"], timezone.utc).isoformat(),
                        "share": used / n["limit"], "note": "As GitHub told it last time."})
    hidden = ["GitHub also slows down very fast use. It doesn't say how close you are to that."] if here.provider else ["GitHub's limits show up here once this team is connected and has read its files."]
    return {"usage": out, "unavailable": [*hidden, "The size of the repo: GitHub advises less than 1 GB, but has no limit that it reports.", "What the server and its database use: only whoever runs Content Desk sees that."]}


@router.post("/open")
def opened():
    """Reads what's new at the provider, if that's some minutes ago. `fresh`: the page has to load everything again."""
    here = space.current()
    return {"fresh": bool(here.provider and team.pull(here, always=False))}


@router.post("/flush")
def flush():
    """The page calls this some seconds after a change: a server that sleeps can't do it by itself. See also internal.py."""
    return team.flush(space.current())


@router.post("/files/keep")
def keep(b: Paths):
    """A way out of a conflict: what was changed here replaces what's at the provider, with the next flush."""
    space.current().files.keep(b.paths)
    return content.all_data()


@router.post("/files/discard")
def discard(b: Paths):
    """The way out of a conflict: these files are again as they are at the provider. What was changed here is kept in the trash."""
    here = space.current()

    def work(s):
        here.files.discard(b.paths)
        content.sync.refresh(s, sorted({p.rpartition("/")[0] for p in b.paths}), True)
    return content.change(work)
