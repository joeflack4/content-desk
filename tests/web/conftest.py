"""A private Postgres for these tests, or the one that TEST_DATABASE_URL names. Its tables are dropped for each test."""
import json
import os
import re

import pytest

pytest.importorskip("psycopg", reason="run with: uv run --extra web pytest")
pytest.importorskip("argon2")
pytest.importorskip("cryptography")
pytest.importorskip("httpx")

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from desk.web import mail
from desk.web.app import create_app
from desk.web.config import Config, database_url

from .postgres import Postgres

URL = "https://desk.test"
PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def database():
    if given := os.environ.get("TEST_DATABASE_URL"):
        yield database_url(given)
        return
    with Postgres() as url:
        yield url


def wipe(engine):
    with engine.begin() as con:
        teams = con.execute(text("SELECT nspname FROM pg_namespace WHERE nspname ~ '^team_[0-9]+$'")).scalars().all()
        for name in teams:
            con.execute(text(f'DROP SCHEMA "{name}" CASCADE'))
        for name in ("sessions", "members", "invites", "mail_tokens", "connections", "tries", "schema_version", "teams", "accounts"):
            con.execute(text(f"DROP TABLE IF EXISTS public.{name} CASCADE"))


class Outbox:
    """Stands in for Resend. `fail`: it refuses every mail."""
    def __init__(self):
        self.sent, self.fail = [], False

    def __call__(self, request: httpx.Request):
        if self.fail:
            return httpx.Response(500, text="no")
        self.sent.append({"auth": request.headers["authorization"], "url": str(request.url), **json.loads(request.content)})
        return httpx.Response(200, json={"id": "1"})

    def token(self, kind: str, to: str | None = None) -> str:
        for m in reversed(self.sent):
            if (not to or m["to"] == [to]) and (found := re.search(rf"#/{kind}/([\w-]+)", m["text"])):
                return found[1]
        raise AssertionError(f"No {kind} mail")


@pytest.fixture
def outbox(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(mail, "TRANSPORT", httpx.MockTransport(box))
    return box


@pytest.fixture
def make_app(database, outbox):
    engines = []

    def make(email=True, **more):
        cfg = Config(database, URL, "x" * 40, "key" if email else "", "desk@example.com" if email else "", min_seconds=0, **more)
        app = create_app(cfg)
        engines.append(app.state.engine)
        return app

    engine = create_engine(database)
    wipe(engine)
    yield make
    for e in [*engines, engine]:
        e.dispose()


class Person:
    """A browser: its own cookies."""
    def __init__(self, app):
        self.app, self.http = app, TestClient(app, base_url=URL, headers={"origin": URL, "sec-fetch-site": "same-origin"})

    def get(self, path, **kw):
        return self.http.get(path, **kw)

    def post(self, path, body=None, **kw):
        return self.http.post(path, json={} if body is None else body, **kw)

    def patch(self, path, body):
        return self.http.patch(path, json=body)

    def delete(self, path):
        return self.http.delete(path)

    @property
    def me(self):
        return self.get("/api/me").json()

    @property
    def team(self) -> int:
        return self.me["teams"][0]["id"]

    def signin(self, email, password=PASSWORD):
        return self.post("/api/auth/signin", {"email": email, "password": password})

    def invite(self, team, email):
        r = self.post(f"/api/teams/{team}/invites", {"email": email})
        assert r.status_code == 200, r.text
        return r.json()


def token_of(link: str) -> str:
    return link.rsplit("/", 1)[1]


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def signed_up(outbox):
    """Somebody who signed up, verified and signed in."""
    def make(app, email="sam@example.com", name="Sam", team="Gardeners"):
        p = Person(app)
        assert p.post("/api/auth/signup", {"name": name, "email": email, "password": PASSWORD, "team": team}).status_code == 200
        assert p.post("/api/auth/verify", {"token": outbox.token("verify", email)}).status_code == 200
        assert p.signin(email).status_code == 200
        return p
    return make
