"""Sending in the background: what Google is asked, who may call, and that nothing is lost or sent twice."""
import base64
import json
import time
from datetime import datetime
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import text

from desk import db, space
from desk.web import bridge, config, github_app, tasks, team

from .conftest import URL
from .test_connect import APP, connected, hub      # noqa: F401 (a fixture)

QUEUE = "projects/demo/locations/us-central1/queues/desk"
CALLER = "tasks@example.com"
KEY, OTHER = (rsa.generate_private_key(65537, 2048) for _ in range(2))
PATH = "posts/garlic/blog-post.md"


class Google:
    """The metadata server, Cloud Tasks and the public keys."""
    def __init__(self):
        self.tasks, self.calls, self.fail = {}, [], set()

    def answer(self, r: httpx.Request):
        what = "token" if r.url.host == "metadata.google.internal" else "keys" if r.url.path.endswith("/certs") else "task"
        self.calls.append(what)
        if what in self.fail:
            raise httpx.ConnectTimeout("too slow")
        if what == "token":
            assert r.headers["metadata-flavor"] == "Google"
            return httpx.Response(200, json={"access_token": "server", "expires_in": 3600})
        if what == "keys":
            return httpx.Response(200, json={"keys": [{**json.loads(RSAAlgorithm.to_jwk(KEY.public_key())), "kid": "one"}]})
        assert r.headers["authorization"] == "Bearer server" and str(r.url) == f"https://cloudtasks.googleapis.com/v2/{QUEUE}/tasks"
        task = json.loads(r.content)["task"]
        if task["name"] in self.tasks:
            return httpx.Response(409, json={})
        self.tasks[task["name"]] = task
        return httpx.Response(200, json=task)


class Clock:
    def __init__(self):
        self.now = 3_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def google(monkeypatch):
    g = Google()
    monkeypatch.setattr(tasks, "TRANSPORT", httpx.MockTransport(g.answer))
    monkeypatch.setattr(tasks, "_token", ("", 0))
    monkeypatch.setattr(tasks, "_asked", float("-inf"))
    tasks._made.clear()
    tasks._keys.clear()
    return g


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(tasks, "time", SimpleNamespace(time=c, monotonic=time.monotonic))
    return c


@pytest.fixture
def app(make_app, google):
    return make_app(github_app=APP, tasks_queue=QUEUE, tasks_account=CALLER)


def token(key=KEY, kid="one", **other):
    claims = {"iss": "https://accounts.google.com", "aud": URL, "email": CALLER, "email_verified": True, "iat": int(time.time()), "exp": int(time.time()) + 600, **other}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def call(app, path, given=None, **headers):
    """As Google does it: no cookie, no Origin."""
    given = token() if given is None else given
    return TestClient(app, base_url=URL).post(path, json={}, headers={**({"authorization": f"Bearer {given}"} if given else {}), **headers})


def change(sam, h, body):
    id_ = sam.get("/api/data", headers=h).json()["items"][0]["id"]
    now = sam.get(f"/api/items/{id_}/text", headers=h).json()
    r = sam.http.put(f"/api/items/{id_}/text", headers=h, json={"subject": now.get("subject", ""), "body": body, "hash": now["hash"]})
    assert r.status_code == 200, r.text


def waiting_text(app, signed_up, hub, google):
    """A team with a text that was committed here, and waits to be sent: the commit button would send it itself."""
    sam = signed_up(app)
    h = connected(sam, sam.team)
    change(sam, h, "Six centimetres deep, and long enough to be a text of its own.")
    return sam, h


def send_path(sam):
    return f"/api/internal/flush/{sam.team}"


# ---------- who may call ----------
@pytest.mark.important
def test_only_google_with_our_account_may_call(app, google):
    bad = {"not a token": "abc", "another key": token(OTHER), "a key that isn't known": token(kid="two"), "another server": token(aud="https://other.example.com"),
           "another account": token(email="other@example.com"), "no checked address": token(email_verified=False), "too old": token(exp=int(time.time()) - 3600),
           "another issuer": token(iss="https://example.com"), "no signature": jwt.encode({"aud": URL, "email": CALLER}, None, algorithm="none", headers={"kid": "one"}),
           "signed with a word": jwt.encode({"aud": URL, "email": CALLER}, "x" * 40, algorithm="HS256", headers={"kid": "one"})}
    for path in ("/api/internal/daily", "/api/internal/flush/1"):
        for what, given in bad.items():
            r = call(app, path, given)
            assert (r.status_code, r.json()) == (403, {"detail": "Not allowed"}), what
        r = call(app, path, "", cookie="__Host-session=x", **{"x-team": "1"})
        assert (r.status_code, r.json()) == (401, {"detail": "Not allowed"})
        assert call(app, path).status_code == 200
    assert google.calls.count("keys") == 1                              # kept, also for one that isn't known


def test_a_signed_in_person_is_not_google(app, signed_up, hub):
    sam = signed_up(app)
    assert sam.post("/api/internal/daily").status_code == 401
    assert sam.post(send_path(sam), headers={"x-team": str(sam.team)}).status_code == 401
    # and other sites are turned away as everywhere
    assert call(app, "/api/internal/daily", origin="https://other.example.com").status_code == 403


def test_when_the_keys_cant_be_read(app, google):
    google.fail = {"keys"}
    assert call(app, "/api/internal/daily").status_code == 503


@pytest.mark.parametrize("given", [{}, {"tasks_queue": QUEUE}, {"tasks_account": CALLER}])
def test_not_set_up(make_app, signed_up, hub, google, given):
    app = make_app(github_app=APP, **given)
    for path in ("/api/internal/daily", "/api/internal/flush/1"):
        assert call(app, path).status_code == 404
    sam = signed_up(app)
    change(sam, connected(sam, sam.team), "A change that waits for the page, as it always did.")
    assert google.calls == []


def test_the_environment(monkeypatch):
    for k, v in {"SECRET_KEY": "x" * 40, "DATABASE_URL": "postgresql://a@b/c", "APP_URL": URL, "TASKS_QUEUE": "", "TASKS_ACCOUNT": ""}.items():
        monkeypatch.setenv(k, v)
    assert not config.from_env().background                              # empty, as the deploy sends them without the variables
    monkeypatch.setenv("TASKS_QUEUE", QUEUE)
    monkeypatch.setenv("TASKS_ACCOUNT", CALLER)
    assert config.from_env().background


# ---------- making tasks ----------
def test_changes_share_a_task_and_each_has_one_that_runs_after_it(app, signed_up, hub, google, clock):
    sam = signed_up(app)
    h = connected(sam, sam.team)
    google.tasks.clear()
    google.calls.clear()
    tasks._made.clear()
    saved = []
    for n, later in enumerate((0, 1, 28, 31, 59, 95)):                  # the windows are 30 seconds
        clock.now = 3_000_000 + later
        change(sam, h, f"Change number {n}, and long enough to be a text of its own.")
        saved.append(clock.now)
    due = sorted(datetime.fromisoformat(t["scheduleTime"]).timestamp() for t in google.tasks.values())
    assert len(due) == 3 and google.calls.count("task") == 3
    for at in saved:
        assert any(at + 30 <= d <= at + 60 for d in due)
    task = next(iter(google.tasks.values()))
    assert task["name"].startswith(f"{QUEUE}/tasks/team-{sam.team}-")
    assert task["httpRequest"]["url"] == f"{URL}/api/internal/flush/{sam.team}" and base64.b64decode(task["httpRequest"]["body"]) == b"{}"
    assert task["httpRequest"]["oidcToken"] == {"serviceAccountEmail": CALLER, "audience": URL}
    tasks._made.clear()                                                  # another server: Google says it has the task
    change(sam, h, "One more in the same window, long enough to be a text.")
    assert len(google.tasks) == 3 and tasks._made


def test_reading_makes_no_task(app, signed_up, hub, google):
    sam = signed_up(app)
    h = connected(sam, sam.team)
    google.calls.clear()
    tasks._made.clear()
    sam.get("/api/data", headers=h)
    sam.post("/api/open", headers=h)
    assert google.calls == []


@pytest.mark.parametrize("broken", ["token", "task"])
def test_a_save_works_when_no_task_can_be_made(app, signed_up, hub, google, capsys, broken):
    sam = signed_up(app)
    h = connected(sam, sam.team)
    google.fail = {broken}
    google.tasks.clear()
    tasks._made.clear()
    tasks._token = ("", 0)
    capsys.readouterr()
    change(sam, h, "Kept although Google doesn't answer, about garlic.")
    out = capsys.readouterr().out
    assert "No task made" in out and not [x for x in ("garlic", "server", "sam/content") if x in out]
    assert "Kept although" in sam.get(f"/api/items/{sam.get('/api/data', headers=h).json()['items'][0]['id']}/text", headers=h).json()["body"]
    google.fail = set()
    change(sam, h, "The next change tries again.")
    assert len(google.tasks) == 1


# ---------- sending ----------
def commits(hub):
    return len(hub.repo.commits)


def test_the_task_sends_once(app, signed_up, hub, google):
    sam, h = waiting_text(app, signed_up, hub, google)
    before = commits(hub)
    r = call(app, send_path(sam))
    assert (r.status_code, r.json()) == (200, {"sent": True}) and b"Six centimetres" in hub.repo.files[PATH] and commits(hub) == before + 1
    hub.repo.asked.clear()
    for _ in range(2):                                                   # twice, or late
        r = call(app, send_path(sam))
        assert (r.status_code, r.json()) == (200, {"sent": False})
    assert hub.repo.asked == []


def test_trying_again_only_when_it_can_help(app, signed_up, hub, google):
    sam, h = waiting_text(app, signed_up, hub, google)
    for answer, code in ((httpx.Response(502), 503), (httpx.Response(403, json={"message": "rate limit"}, headers={"x-ratelimit-remaining": "0"}), 503),
                         (httpx.Response(401, json={}), 200)):
        hub.repo.fail = {"commit": answer}
        assert call(app, send_path(sam)).status_code == code, answer.status_code
    hub.repo.fail = {}
    github_app._tokens.clear()
    hub.revoked = True                                                   # the app was removed from the repo
    assert call(app, send_path(sam)).status_code == 200
    hub.revoked = False
    hub.repo.push({PATH: "# Garlic\n\nTheirs.\n"})
    before = commits(hub)
    r = call(app, send_path(sam))                                        # changed in both places: a person chooses
    assert r.status_code == 200 and b"Theirs" in hub.repo.files[PATH]
    assert sam.get("/api/data", headers=h).json()["github"]["files"]
    assert commits(hub) <= before + 1                                    # at most planning.json


def test_nothing_to_retry_for_a_team_that_is_gone_or_disconnected(app, signed_up, hub, google):
    sam, h = waiting_text(app, signed_up, hub, google)
    sam.delete(f"/api/teams/{sam.team}/connection")
    for path in (send_path(sam), "/api/internal/flush/999999", "/api/internal/flush/0", "/api/internal/flush/x", f"/api/internal/flush/{2**40}"):
        r = call(app, path)
        assert (r.status_code, r.json()) == (200, {"sent": False}), path


@pytest.mark.important
def test_two_sends_at_once_lose_nothing_and_send_nothing_twice(app, signed_up, hub, google):
    sam, h = waiting_text(app, signed_up, hub, google)
    before, during = commits(hub), []

    def meanwhile():
        change(sam, h, "Seven centimetres, saved while the first one is on its way.")
        during.append((call(app, send_path(sam)), sam.post("/api/flush", headers=h)))
    hub.repo.before_commit = meanwhile
    assert call(app, send_path(sam)).json() == {"sent": True}
    task, page = during[0]
    assert task.status_code == 503                                       # Google comes back for it
    assert page.json() == {"committed": False, "labels": 0, "error": None, "waiting": True}
    assert commits(hub) == before + 1 and b"Six" in hub.repo.files[PATH]
    assert call(app, send_path(sam)).json() == {"sent": True}
    assert commits(hub) == before + 2 and b"Seven" in hub.repo.files[PATH]
    assert sam.get("/api/data", headers=h).json()["github"]["files"] == []


def test_a_send_that_died_does_not_block_for_good(app, signed_up, hub, google):
    sam, h = waiting_text(app, signed_up, hub, google)
    here = bridge.open_team(app.state.engine, app.state.cfg, sam.team, None)
    for until, code in ((time.time() + 100, 503), (time.time() - 1, 200)):
        with space.use(here), db.session() as s:
            db.put(s, "flushing", str(until))
        assert call(app, send_path(sam)).status_code == code
    assert b"Six" in hub.repo.files[PATH]


# ---------- once a day ----------
def test_the_daily_run(app, signed_up, hub, google):
    sam, h = waiting_text(app, signed_up, hub, google)
    kim, lee = signed_up(app, "kim@example.com", "Kim", "Cooks"), signed_up(app, "lee@example.com", "Lee", "Bakers")
    connected(kim, kim.team)
    connected(lee, lee.team)
    for p in (kim, lee):                                                 # nothing of theirs waits
        assert p.post("/api/flush", headers={"x-team": str(p.team)}).status_code == 200
    google.tasks.clear()
    tasks._made.clear()
    r = call(app, "/api/internal/daily")
    assert (r.status_code, r.json()) == (200, {"waiting": 1, "failed": 0})
    assert [t["httpRequest"]["url"] for t in google.tasks.values()] == [f"{URL}{send_path(sam)}"]
    # A team that can't be read doesn't stop the others
    with app.state.engine.begin() as con:
        con.execute(text(f"DROP TABLE team_{kim.team}.store_edits"))
    tasks._made.clear()
    google.tasks.clear()
    r = call(app, "/api/internal/daily")
    assert (r.status_code, r.json()) == (503, {"waiting": 1, "failed": 1}) and len(google.tasks) == 1
    google.fail = {"task"}
    tasks._made.clear()
    assert call(app, "/api/internal/daily").json() == {"waiting": 1, "failed": 2}
