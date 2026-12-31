"""The web server: `uvicorn desk.web.app:create_app --factory`. See docs/web.md."""
from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders

from . import accounts, bridge, config, github_app, internal, log, schema, tables, teams
from .common import SESSION, db, hashed, now, sender

# As in the local app: nothing from other sites is loaded, and no site may show the app in a frame.
POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
OWN = ("/api/health", "/api/me", "/api/auth/", "/api/account", "/api/teams", "/api/invites/")     # everything else is a team's content
BIGGEST = 2_000_000


def signed_in(engine, token: str) -> tuple[int | None, bool]:
    """Whose session this is, and whether it was renewed just now."""
    with db(engine) as s:
        row = s.get(tables.SessionRow, hashed(token))
        if not row or row.expires_at <= now():
            return None, False
        renew = row.expires_at - now() < SESSION - SESSION / 30      # once a day is enough
        if renew:
            row.expires_at = now() + SESSION
        return row.account_id, renew


def team_of(engine, cfg, account: int, given: str) -> tuple[int, dict | None, tuple[int, str]] | None:
    if not given.isdigit() or not 0 < int(given) < 2**31:
        return None
    with db(engine) as s:
        if not s.get(tables.Member, (int(given), account)):
            return None
        name = s.get(tables.Account, account).name
    return int(given), teams.connection(engine, cfg, int(given)), (account, name)


class Gate:
    """Around everything: turns away other sites, finds who is signed in, opens the team's space for its content, and logs.

    Plain ASGI, so that the space that it opens is the one that the route sees.
    """
    def __init__(self, app, main: FastAPI):
        self.app, self.main = app, main

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = time.monotonic()
        request = Request(scope, receive)
        cfg, engine = self.main.state.cfg, self.main.state.engine
        path, method = scope["path"], scope["method"]
        api = path == "/api" or path.startswith("/api/")
        trace = request.headers.get("x-cloud-trace-context", "")
        state = scope.setdefault("state", {})
        state.update(account_id=None, renewed=None, sender=sender(request))
        status, started, team = 500, False, None

        async def respond(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                status, started = message["status"], True
                h = MutableHeaders(scope=message)
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
                h["Referrer-Policy"] = "same-origin"        # with no-referrer, some browsers send "Origin: null" to us
                h.setdefault("Content-Security-Policy", POLICY)
                if api:
                    h["Cache-Control"] = "no-store"
                if token := state["renewed"]:
                    cookie = JSONResponse({})
                    accounts.set_cookie(cookie, cfg, token)
                    h.append("set-cookie", cookie.headers["set-cookie"])
            await send(message)

        async def refuse(code: int, detail: str):
            await JSONResponse({"detail": detail}, code)(scope, receive, respond)

        try:
            origin = request.headers.get("origin")
            length = request.headers.get("content-length", "0")
            if origin and origin != cfg.origin:
                return await refuse(403, "Only Content Desk's own page can use this")
            if api and request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
                return await refuse(403, "Only Content Desk's own page can use this")
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                body = method != "DELETE" or length != "0" or "transfer-encoding" in request.headers
                if body and request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                    return await refuse(415, "Send JSON")
                if not length.isdigit() or int(length) > BIGGEST:
                    return await refuse(413, "That's too big")
            if not api:
                if cfg.secure and request.headers.get("host") != cfg.host:      # Cloud Run's own address: signing in works only at ours
                    return await RedirectResponse(cfg.app_url + "/", 308)(scope, receive, respond)
                return await self.app(scope, receive, respond)
            if path.startswith("/api/internal/"):       # Google's calls. No cookie counts: internal.py checks the token
                return await self.app(scope, receive, respond)
            if token := request.cookies.get(cfg.cookie):
                state["account_id"], renew = await run_in_threadpool(signed_in, engine, token)
                state["renewed"] = token if renew else None
            if any(path == p.rstrip("/") or path.startswith(p if p.endswith("/") else p + "/") for p in OWN):
                return await self.app(scope, receive, respond)
            if not state["account_id"]:
                return await refuse(401, "Sign in first")
            if path == "/api/chat" or path.startswith("/api/chat/"):
                return await refuse(404, "The chat isn't available on the web. It works in the local app")
            found = await run_in_threadpool(team_of, engine, cfg, state["account_id"], request.headers.get("x-team", ""))
            if not found:
                return await refuse(404, "No such team")
            team = found[0]
            with bridge.team_space(engine, cfg, *found):
                await self.app(scope, receive, respond)
        except Exception as e:
            log.failure(e, trace)
            if not started:
                await refuse(500, "Something went wrong")
        finally:
            route = scope.get("route")      # the route's pattern, never what was typed into the address
            shown = getattr(route, "path", None) if api else "(page)"
            ids = {k: int(v) for k, v in scope.get("path_params", {}).items() if str(v).isdigit()}
            ids |= {k: v for k, v in (("account", state.get("account_id")), ("team", team)) if v}
            log.request(method, shown or "/api/?", status, time.monotonic() - start, trace, **ids)


def create_app(cfg: config.Config | None = None) -> FastAPI:
    cfg = cfg or config.from_env()
    logging.getLogger("uvicorn.access").disabled = True     # its lines hold the query, with names of files
    app = FastAPI(title="Content Desk", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg = cfg
    app.state.engine = schema.connect(cfg.database_url)
    tables.create(app.state.engine)

    @app.exception_handler(RequestValidationError)
    async def unclear(_, __):
        """The usual answer repeats what was sent, a password too."""
        return JSONResponse({"detail": "Something is missing or too long"}, 422)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/robots.txt")
    def robots():
        return PlainTextResponse("User-agent: *\nDisallow: /\n")

    app.include_router(accounts.routes)
    app.include_router(github_app.routes)
    app.include_router(teams.routes)
    app.include_router(internal.routes)
    bridge.mount_content_routes(app)
    if DIST.exists():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    app.add_middleware(Gate, main=app)
    return app
