"""Connecting a team to GitHub, and that no team gets at another's repo or posts."""
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from desk.web import bridge, github_app
from fake_github import FakeApi

from .conftest import URL, token_of

PEM = rsa.generate_private_key(65537, 2048).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()
APP = {"id": 7, "slug": "content-desk-test", "client_id": "Iv1.x", "client_secret": "shh", "pem": PEM}
POST = "# How to plant garlic\n\nIn autumn, five centimetres deep, with the pointed end up.\n"
CONFIG = "github: sam/content\nfolders: [posts/*]\n"


class Hub:
    """GitHub's sign-in and installations. The repo itself is FakeApi."""
    def __init__(self):
        self.repo = FakeApi({"posts/garlic/blog-post.md": POST, "content-desk/config.yml": CONFIG})
        self.repos = [{"full_name": "sam/content", "permissions": {"push": True}}, {"full_name": "kim/read-only", "permissions": {"push": False}}]
        self.made, self.revoked = [], False

    def answer(self, r: httpx.Request):
        path, bearer = r.url.path, r.headers.get("authorization", "").removeprefix("Bearer ")
        if path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": "theirs"} if b'"good"' in r.content else {"error": "bad_verification_code"})
        if path == "/user/installations":
            assert bearer == "theirs"
            return httpx.Response(200, json={"installations": [{"id": 55}]})
        if path == "/user/installations/55/repositories":
            return httpx.Response(200, json={"repositories": self.repos})
        if path == "/app/installations/55/access_tokens":
            assert bearer.count(".") == 2
            self.made.append(r.content)
            return httpx.Response(404 if self.revoked else 201, json={"token": "secret"})
        raise AssertionError(path)


@pytest.fixture
def hub(monkeypatch):
    hub = Hub()
    github_app._tokens.clear()
    monkeypatch.setattr(github_app, "TRANSPORT", httpx.MockTransport(hub.answer))
    monkeypatch.setattr(bridge, "HTTP", hub.repo.client())
    return hub


@pytest.fixture
def app(make_app):
    return make_app(github_app=APP)


def begin(p, team, code="good"):
    url = p.post(f"/api/teams/{team}/github/start").json()["url"]
    q = parse_qs(urlsplit(url).query)
    assert q["redirect_uri"] == [f"{URL}/?from=github"] and q["client_id"] == ["Iv1.x"]
    return p.post("/api/teams/github/repos", {"code": code, "state": q["state"][0]})


def connected(p, team):
    got = begin(p, team).json()
    r = p.post(f"/api/teams/{team}/github/connect", {"ticket": got["ticket"], "repo": "sam/content"})
    assert r.status_code == 200, r.text
    return {"x-team": str(team)}


@pytest.mark.important
def test_connect_change_commit(app, signed_up, hub, capsys):
    sam = signed_up(app)
    team = sam.team
    got = begin(sam, team).json()
    assert got["repos"] == ["sam/content"] and got["team"] == team and got["install"].endswith("/apps/content-desk-test/installations/new")     # not the one she can only read
    h = connected(sam, team)
    assert sam.get(f"/api/teams/{team}").json()["connection"] == {"kind": "github", "repo": "sam/content"}
    items = sam.get("/api/data", headers=h).json()["items"]
    assert [i["title"] for i in items] == ["How to plant garlic"]
    id_ = items[0]["id"]
    text = sam.get(f"/api/items/{id_}/text", headers=h).json()
    r = sam.http.put(f"/api/items/{id_}/text", headers=h, json={"subject": text.get("subject", ""), "body": text["body"].replace("five", "six"), "hash": text["hash"]})
    assert r.status_code == 200, r.text
    assert b"five" in hub.repo.files["posts/garlic/blog-post.md"]          # it waits for Commit
    r = sam.post(f"/api/items/{id_}/commit", {"paths": ["posts/garlic/blog-post.md"]}, headers=h)
    assert r.status_code == 200, r.text
    assert b"six" in hub.repo.files["posts/garlic/blog-post.md"]
    sam.post("/api/flush", headers=h)
    assert "content-desk/planning.json" in hub.repo.files
    names = [u["id"] for u in sam.get("/api/account/usage", headers=h).json()["usage"]]
    assert names == ["text", "core", "graphql"]
    assert len(hub.made) == 1 and b'"repositories": ["content"]' in hub.made[0].replace(b'":[', b'": [')
    assert not [x for x in ("theirs", "secret", "garlic", "sam/content") if x in capsys.readouterr().out]


@pytest.mark.important
def test_a_conflict_and_its_way_out(app, signed_up, hub):
    sam = signed_up(app)
    h = connected(sam, sam.team)
    path = "posts/garlic/blog-post.md"
    id_ = sam.get("/api/data", headers=h).json()["items"][0]["id"]
    text = sam.get(f"/api/items/{id_}/text", headers=h).json()
    sam.http.put(f"/api/items/{id_}/text", headers=h, json={"subject": text.get("subject", ""), "body": "Mine, and long enough to be a text of its own.", "hash": text["hash"]})
    hub.repo.push({path: POST + "\nTheirs.\n"})
    assert sam.post(f"/api/items/{id_}/commit", {"paths": [path]}, headers=h).status_code == 409
    assert b"Theirs" in hub.repo.files[path]
    r = sam.post("/api/files/discard", {"paths": [path]}, headers=h)
    assert r.status_code == 200 and r.json()["data"]["items"]
    sam.post("/api/sync", {}, headers=h)
    assert "Theirs" in sam.get(f"/api/items/{id_}/text", headers=h).json()["body"]


@pytest.mark.important
def test_nobody_connects_for_somebody_else(app, signed_up, hub):
    sam, kim = signed_up(app), signed_up(app, "kim@example.com", "Kim", "Cooks")
    state = parse_qs(urlsplit(sam.post(f"/api/teams/{sam.team}/github/start").json()["url"]).query)["state"][0]
    ticket = begin(sam, sam.team).json()["ticket"]
    assert kim.post(f"/api/teams/{sam.team}/github/start").status_code == 404
    assert kim.post("/api/teams/github/repos", {"code": "good", "state": state}).status_code == 400
    for team, repo in ((kim.team, "sam/content"), (sam.team, "sam/content")):
        assert kim.post(f"/api/teams/{team}/github/connect", {"ticket": ticket, "repo": repo}).status_code in (400, 404)
    assert sam.post(f"/api/teams/{sam.team}/github/connect", {"ticket": ticket, "repo": "kim/read-only"}).status_code == 400
    assert sam.post(f"/api/teams/{sam.team}/github/connect", {"ticket": state, "repo": "sam/content"}).status_code == 400     # a state isn't a ticket
    assert begin(sam, sam.team, code="old").status_code == 400
    assert kim.delete(f"/api/teams/{sam.team}/connection").status_code == 404


@pytest.mark.important
def test_teams_see_only_their_own_posts(app, signed_up, hub):
    sam, kim = signed_up(app), signed_up(app, "kim@example.com", "Kim", "Cooks")
    h = connected(sam, sam.team)
    id_ = sam.get("/api/data", headers=h).json()["items"][0]["id"]
    theirs = {"x-team": str(kim.team)}
    assert kim.get("/api/data", headers=theirs).json()["items"] == []
    for headers in (theirs, h):
        assert kim.get(f"/api/items/{id_}/text", headers=headers).status_code in (400, 404)
        assert kim.post(f"/api/items/{id_}/commit", {"paths": ["posts/garlic/blog-post.md"]}, headers=headers).status_code in (400, 404)
    # In the team after an invite, and out again after leaving
    link = sam.invite(sam.team, "kim@example.com")["link"]
    assert kim.post("/api/invites/accept", {"token": token_of(link)}).status_code == 200
    assert "garlic" in kim.get(f"/api/items/{id_}/text", headers=h).text
    kim.post(f"/api/teams/{sam.team}/leave")
    assert kim.get("/api/data", headers=h).status_code == 404


def test_disconnect_keeps_the_texts(app, signed_up, hub):
    sam = signed_up(app)
    h = connected(sam, sam.team)
    assert sam.delete(f"/api/teams/{sam.team}/connection").status_code == 200
    assert sam.get(f"/api/teams/{sam.team}").json()["connection"] is None
    assert [i["title"] for i in sam.get("/api/data", headers=h).json()["items"]] == ["How to plant garlic"]
    assert sam.post("/api/flush", headers=h).json() == {"committed": False, "labels": 0, "error": None, "waiting": False}
    assert sam.post("/api/open", headers=h).json() == {"fresh": False}


def test_a_connection_that_was_withdrawn(app, signed_up, hub):
    sam = signed_up(app)
    h = connected(sam, sam.team)
    github_app._tokens.clear()
    hub.revoked = True
    r = sam.post("/api/sync", {}, headers=h)
    assert r.status_code in (400, 502) and "Connect the repo again" in r.text
    assert sam.get("/api/data", headers=h).status_code == 200              # the posts are still there


def test_a_token_is_renewed_before_it_ends(hub, monkeypatch):
    ask = lambda: github_app.token(APP, 55, "sam/content")
    ask(), ask()
    assert len(hub.made) == 1
    later = time.time() + 3400
    monkeypatch.setattr(github_app.time, "time", lambda: later)
    ask()
    assert len(hub.made) == 2


def test_not_set_up(make_app, signed_up):
    app = make_app()
    sam = signed_up(app)
    assert sam.me["connect"] == {"github": False, "drive": False}
    assert sam.post(f"/api/teams/{sam.team}/github/start").status_code == 409
