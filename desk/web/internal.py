"""The addresses that only Google calls: Cloud Tasks for one team, Cloud Scheduler once a day. No cookie and no X-Team
counts here, only Google's token. They're 404 unless sending in the background is set up.

What they answer decides whether Google calls again: 2xx when it's done, or when calling again wouldn't help."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, exists, select

from ..models import LabelChange
from . import bridge, log, schema, tasks, team, teams
from .common import db
from .config import Config
from .schema import StoreEdit
from .tables import Connection, Team

routes = APIRouter(prefix="/api/internal")


def check(request: Request) -> Config:
    cfg = request.app.state.cfg
    if not cfg.background:
        raise HTTPException(404, "Not Found")
    given = request.headers.get("authorization", "")
    try:
        ok = tasks.from_google(cfg, given)
    except tasks.Unknown:
        raise HTTPException(503, "Try again later") from None
    if not ok:
        raise HTTPException(403 if given else 401, "Not allowed")
    return cfg


def waits(engine: Engine, team_id: int) -> bool:
    """One look, without holding the team."""
    with engine.execution_options(schema_translate_map={None: schema.name(team_id)}).connect() as con:
        return con.scalar(select(exists(select(StoreEdit.path)) | exists(select(LabelChange.id))))


@routes.post("/flush/{team_id}")
def flush(team_id: str, request: Request):
    """Safe to call twice, and while a page does the same: see team.send."""
    cfg, engine = check(request), request.app.state.engine
    if not (team_id.isdecimal() and 0 < int(team_id) < 2**31):
        return {"sent": False}
    with db(engine) as s:
        if not s.get(Team, int(team_id)):
            return {"sent": False}                  # it's gone since the task was made
    here = bridge.open_team(engine, cfg, int(team_id), teams.connection(engine, cfg, int(team_id)))
    try:
        out, again = team.send(here)
    except team.Conflict:                           # somebody is saving something large
        raise HTTPException(503, "Try again later") from None
    except team.Problem:
        return {"sent": False}                      # a person has to do something first
    if again:
        return JSONResponse({"sent": False}, 503)
    return {"sent": bool(out["committed"] or out["labels"])}


@routes.post("/daily")
def daily(request: Request):
    """The safety net: a task for each team with something waiting. So one team can't hold up or break another's."""
    cfg, engine = check(request), request.app.state.engine
    with db(engine) as s:
        connected = list(s.scalars(select(Connection.team_id).order_by(Connection.team_id)))      # the others have nowhere to send to
    waiting = failed = 0
    for team_id in connected:
        try:
            if waits(engine, team_id):
                waiting += 1
                failed += not tasks.enqueue(cfg, team_id)
        except Exception as e:
            log.failure(e)
            failed += 1
    log.write("Daily run", "WARNING" if failed else "INFO", teams=waiting, failed=failed)
    return JSONResponse({"waiting": waiting, "failed": failed}, 503 if failed else 200)
