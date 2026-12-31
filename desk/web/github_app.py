"""Connecting a team to a repo through a GitHub App. The person picks the repo, and GitHub says whether they may.

1. The page sends them to GitHub, which sends them back with a code. 2. The code shows which repos they can write to and
the app is installed on. 3. They pick one. Their own token is used once, for step 2, and never kept: from then on the
app's token for that one repo is enough, and it lasts an hour."""
from __future__ import annotations

import base64
import json
import threading
import time
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete

from ..github import GithubError, Refused
from ..space import Problem
from . import log
from .common import account_id, db, limit
from .tables import Connection

API, WEB = "https://api.github.com", "https://github.com"
TRANSPORT: httpx.BaseTransport | None = None      # tests put their own here
LASTS = 1800                                      # seconds between leaving for GitHub and picking a repo
PERMISSIONS = {"contents": "write", "issues": "write", "metadata": "read"}
OLD = "That took too long, or was started elsewhere. Click Connect GitHub again"
_tokens: dict[tuple[int, str], tuple[str, float]] = {}
_lock = threading.Lock()

routes = APIRouter(prefix="/api/teams")


class Code(BaseModel):
    code: str = Field(max_length=300)
    state: str = Field(max_length=2000)


class Pick(BaseModel):
    ticket: str = Field(max_length=60_000)
    repo: str = Field(max_length=200)


def ask(method: str, url: str, bearer: str = "", **more) -> httpx.Response:
    try:
        with httpx.Client(transport=TRANSPORT, timeout=20) as c:
            return c.request(method, url, headers={"Accept": "application/vnd.github+json" if url.startswith(API) else "application/json", "User-Agent": "content-desk",
                                                   "X-GitHub-Api-Version": "2022-11-28", **({"Authorization": f"Bearer {bearer}"} if bearer else {})}, **more)
    except httpx.HTTPError:
        raise GithubError("GitHub can't be reached now") from None


def app_token(app: dict) -> str:
    """Says that this is the app: signed with its key, for a few minutes."""
    part = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
    now = int(time.time())
    body = part(b'{"alg":"RS256","typ":"JWT"}') + b"." + part(json.dumps({"iat": now - 60, "exp": now + 540, "iss": str(app["id"])}).encode())
    key = serialization.load_pem_private_key(app["pem"].encode(), None)
    return (body + b"." + part(key.sign(body, padding.PKCS1v15(), hashes.SHA256()))).decode()


def token(app: dict, installation: int, repo: str) -> str:
    """For this one repo and what the app needs there. Kept until shortly before it ends."""
    with _lock:
        kept = _tokens.get((installation, repo))
    if kept and kept[1] > time.time() + 300:
        return kept[0]
    r = ask("POST", f"{API}/app/installations/{int(installation)}/access_tokens", app_token(app), json={"repositories": [repo.partition("/")[2]], "permissions": PERMISSIONS})
    if r.status_code != 201:
        kind = Refused if r.status_code in (401, 403, 404, 422) else GithubError
        raise kind("GitHub no longer accepts this connection. Connect the repo again")
    with _lock:
        _tokens[installation, repo] = r.json()["token"], time.time() + 3600
    return r.json()["token"]


def sealed(cfg, **what) -> str:
    return Fernet(cfg.fernet_key()).encrypt(json.dumps(what).encode()).decode()


def opened(cfg, given: str, kind: str, me: int) -> dict:
    """What we gave this person ourselves, a short while ago."""
    try:
        d = json.loads(Fernet(cfg.fernet_key()).decrypt(given.encode(), ttl=LASTS))
    except (InvalidToken, ValueError):
        raise HTTPException(400, OLD) from None
    if d.get("kind") != kind or d.get("account") != me:
        raise HTTPException(400, OLD)
    return d


def app_of(cfg) -> dict:
    if not cfg.github_app:
        raise HTTPException(409, "GitHub isn't set up on this server yet")
    return cfg.github_app


def pages(url: str, bearer: str, name: str) -> list[dict]:
    out: list[dict] = []
    for page in range(1, 11):
        r = ask("GET", f"{url}?per_page=100&page={page}", bearer)
        if r.status_code != 200:
            raise GithubError("GitHub didn't say which repos you have. Try again")
        out += (new := r.json()[name])
        if len(new) < 100:
            break
    return out


def member(request: Request, team_id: int) -> int:
    from .teams import member_of
    me = account_id(request)
    with db(request.app.state.engine) as s:
        member_of(s, me, team_id)
    return me


@routes.post("/{team_id}/github/start")
def start(team_id: int, request: Request):
    me, cfg = member(request, team_id), request.app.state.cfg
    app = app_of(cfg)
    state = sealed(cfg, kind="state", account=me, team=team_id)
    return {"url": f"{WEB}/login/oauth/authorize?" + urlencode({"client_id": app["client_id"], "state": state, "redirect_uri": f"{cfg.app_url}/?from=github"})}


@routes.post("/github/repos")
def repos(b: Code, request: Request):
    """Only repos that this person can write to themselves. So nobody gets into a repo through a colleague's installation."""
    me, cfg = account_id(request), request.app.state.cfg
    app, d = app_of(cfg), opened(cfg, b.state, "state", me)
    member(request, d["team"])
    limit(request.app.state.engine, "github-code", str(me), 20, 60)
    r = ask("POST", f"{WEB}/login/oauth/access_token", json={"client_id": app["client_id"], "client_secret": app["client_secret"], "code": b.code})
    theirs = r.json().get("access_token") if r.status_code == 200 else None
    if not theirs:
        raise HTTPException(400, OLD)
    found = {}
    for i in pages(f"{API}/user/installations", theirs, "installations"):
        for x in pages(f"{API}/user/installations/{int(i['id'])}/repositories", theirs, "repositories"):
            if (x.get("permissions") or {}).get("push") and not x.get("archived"):
                found[x["full_name"]] = i["id"]
    names = sorted(found, key=str.lower)[:300]
    return {"team": d["team"], "repos": names, "ticket": sealed(cfg, kind="ticket", account=me, team=d["team"], repos={n: found[n] for n in names}),
            "install": f"{WEB}/apps/{app['slug']}/installations/new"}


@routes.post("/{team_id}/github/connect")
def connect(team_id: int, b: Pick, request: Request):
    """Nothing is saved if the files can't be read."""
    from . import bridge, team, teams
    me, cfg, engine = member(request, team_id), request.app.state.cfg, request.app.state.engine
    app_of(cfg)
    d = opened(cfg, b.ticket, "ticket", me)
    if d["team"] != team_id or b.repo not in d["repos"]:
        raise HTTPException(400, OLD)
    where = {"kind": "github", "config": {"repo": b.repo, "installation": d["repos"][b.repo]}, "token": ""}
    where["config"]["branch"] = bridge.provider(cfg, where).branch
    before = teams.connection(engine, cfg, team_id)
    if before and before["config"].get("repo") != b.repo:
        raise Problem("This team has another repo. Disconnect that first")
    r = team.pull(bridge.open_team(engine, cfg, team_id, where), force=True)
    teams.set_connection(engine, cfg, team_id, "github", "", where["config"], me)
    log.write("Connected GitHub", team=team_id, account=me, files=r["files"]["files"])
    return {"repo": b.repo, "files": r["files"]["files"]}


@routes.delete("/{team_id}/connection")
def disconnect(team_id: int, request: Request):
    """The team keeps its texts here. Nothing changes at GitHub."""
    me = member(request, team_id)
    with db(request.app.state.engine) as s:
        s.execute(delete(Connection).where(Connection.team_id == team_id))
    log.write("Disconnected", team=team_id, account=me)
    return {"ok": True}
