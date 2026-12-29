import pytest
import time
from datetime import timedelta

from sqlalchemy import select, update

from desk.web import tables
from desk.web.common import db, now

from .conftest import PASSWORD, URL, Person, token_of

SIGNUP = {"name": "Sam", "email": " Sam@Example.com ", "password": PASSWORD, "team": "Gardeners"}
SAM = "sam@example.com"


def expire(app, model):
    with db(app.state.engine) as s:
        s.execute(update(model).values(expires_at=now() - timedelta(seconds=1)))


def test_the_hosts_own_address_forwards_to_ours(app):
    r = Person(app).get("/some/page?x=1", headers={"host": "content-desk-1.example.run.app"}, follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == URL + "/"
    assert Person(app).get("/api/health", headers={"host": "content-desk-1.example.run.app"}).status_code == 200


def test_health_robots_headers_and_nobody_signed_in(app):
    p = Person(app)
    r = p.get("/api/health")
    assert r.json() == {"ok": True}
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and r.headers["strict-transport-security"]
    assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
    assert p.get("/robots.txt").text == "User-agent: *\nDisallow: /\n"
    assert p.me == {"mode": "web", "account": None, "teams": [], "email_works": True, "connect": {"github": False, "drive": False}}


@pytest.mark.important
def test_other_sites_and_bodies_that_are_not_json(app):
    http = Person(app).http
    assert http.get("/api/me", headers={"origin": "https://evil.example"}).status_code == 403
    assert http.get("/api/me", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert http.get("/api/me", headers={"sec-fetch-site": "same-site"}).status_code == 403
    assert http.get("/robots.txt", headers={"sec-fetch-site": "cross-site"}).status_code == 200      # a link from a mail
    assert http.post("/api/auth/signin", content="email=a", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 415
    assert http.post("/api/auth/signout").status_code == 415
    assert http.post("/api/auth/signin", content=b"x" * 3_000_000, headers={"content-type": "application/json"}).status_code == 413
    bad = http.post("/api/auth/signin", json={"password": "secret-that-must-not-come-back"})
    assert bad.status_code == 422 and "secret" not in bad.text


@pytest.mark.important
def test_sign_up_verify_sign_in_sign_out(app, outbox):
    p = Person(app)
    assert p.post("/api/auth/signup", SIGNUP).json() == {"signed_in": False}
    assert p.me["account"] is None
    assert outbox.sent[0]["to"] == [SAM] and outbox.sent[0]["auth"] == "Bearer key" and outbox.sent[0]["url"].startswith("https://api.resend.com/")
    assert URL + "/#/verify/" in outbox.sent[0]["text"]
    assert p.signin(SAM).status_code == 401                    # not before the link
    token = outbox.token("verify")
    assert p.post("/api/auth/verify", {"token": "wrong"}).status_code == 400
    assert p.post("/api/auth/verify", {"token": token}).status_code == 200
    assert p.post("/api/auth/verify", {"token": token}).status_code == 400          # once
    r = p.signin("SAM@example.com")
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-session=") and all(x in cookie.lower() for x in ("secure", "httponly", "samesite=lax", "path=/", "max-age=2592000"))
    me = p.me
    assert me["account"] == {"name": "Sam", "email": SAM, "verified": True}
    assert [t["name"] for t in me["teams"]] == ["Gardeners"]
    with db(app.state.engine) as s:
        stored = s.scalar(select(tables.SessionRow.token_hash))
        assert stored not in cookie and s.scalar(select(tables.Account.password_hash)).startswith("$argon2id$")
    assert p.post("/api/auth/signout").status_code == 200
    assert p.me["account"] is None
    with db(app.state.engine) as s:
        assert not s.scalar(select(tables.SessionRow.token_hash))


def test_answers_do_not_say_whether_there_is_an_account(app, outbox, signed_up):
    signed_up(app)
    p = Person(app)
    known = p.post("/api/auth/signup", {**SIGNUP, "password": "another password"})
    new = p.post("/api/auth/signup", {**SIGNUP, "email": "kim@example.com"})
    assert (known.status_code, known.json()) == (new.status_code, new.json())
    assert "already have a Content Desk account" in outbox.sent[-2]["subject"]
    assert p.signin(SAM, "another password").status_code == 401
    # a new one and a known one say the same after that sign up, too
    assert p.signin("kim@example.com").json() == p.signin(SAM, "another password").json()
    assert p.signin("nobody@example.com").json() == p.signin(SAM, "wrong password").json()
    before = len(outbox.sent)
    assert p.post("/api/auth/forgot", {"email": "nobody@example.com"}).json() == p.post("/api/auth/forgot", {"email": SAM}).json() == {"ok": True}
    assert len(outbox.sent) == before + 1


def test_signing_up_again_before_verifying_takes_the_last_password_and_team(app, outbox):
    p = Person(app)
    p.post("/api/auth/signup", {**SIGNUP, "password": "the first one here"})
    first = outbox.token("verify")
    p.post("/api/auth/signup", {**SIGNUP, "team": "Cooks"})
    assert p.post("/api/auth/verify", {"token": first}).status_code == 400
    p.post("/api/auth/verify", {"token": outbox.token("verify")})
    assert p.signin(SAM, "the first one here").status_code == 401 and p.signin(SAM).status_code == 200
    assert [t["name"] for t in p.me["teams"]] == ["Cooks"]


def test_what_sign_up_refuses(app):
    p = Person(app)
    for bad in ({"password": "short"}, {"password": "x" * 201}, {"email": "not an address"}, {"name": "  "}, {"team": None}, {"team": "x" * 61}):
        assert p.post("/api/auth/signup", {**SIGNUP, **bad}).status_code == 400, bad


def test_expired_links(app, outbox, signed_up):
    p = Person(app)
    p.post("/api/auth/signup", SIGNUP)
    expire(app, tables.MailToken)
    assert p.post("/api/auth/verify", {"token": outbox.token("verify")}).status_code == 400
    signed_up(app, "kim@example.com")
    p.post("/api/auth/forgot", {"email": "kim@example.com"})
    expire(app, tables.MailToken)
    assert p.post("/api/auth/reset", {"token": outbox.token("reset"), "password": PASSWORD}).status_code == 400


@pytest.mark.important
def test_forgot_and_reset(app, outbox, signed_up):
    p = signed_up(app)
    other = Person(app)
    other.post("/api/auth/forgot", {"email": SAM})
    token = outbox.token("reset")
    assert other.post("/api/auth/verify", {"token": token}).status_code == 400      # a link does only its own job
    assert other.post("/api/auth/reset", {"token": token, "password": "short"}).status_code == 400
    assert other.post("/api/auth/reset", {"token": token, "password": "a brand new password"}).status_code == 200
    assert other.post("/api/auth/reset", {"token": token, "password": "a brand new password"}).status_code == 400
    assert p.me["account"] is None                  # every session ended
    assert other.signin(SAM).status_code == 401 and other.signin(SAM, "a brand new password").status_code == 200


@pytest.mark.important
def test_change_password_ends_other_sessions_and_reset_links(app, outbox, signed_up):
    p = signed_up(app)
    other = Person(app)
    other.signin(SAM)
    p.post("/api/auth/forgot", {"email": SAM})
    assert p.post("/api/account/password", {"current": "wrong password!", "password": "a brand new password"}).status_code == 400
    assert p.post("/api/account/password", {"current": PASSWORD, "password": "short"}).status_code == 400
    assert p.post("/api/account/password", {"current": PASSWORD, "password": "a brand new password"}).status_code == 200
    assert p.me["account"] and other.me["account"] is None
    assert other.get("/api/data").status_code == 401
    assert other.post("/api/auth/reset", {"token": outbox.token("reset"), "password": PASSWORD}).status_code == 400


def test_name_and_verify_again(app, outbox):
    owner = Person(app)
    owner.post("/api/auth/signup", SIGNUP)
    owner.post("/api/auth/verify", {"token": outbox.token("verify")})
    owner.signin(SAM)
    assert owner.patch("/api/account", {"name": "  Sam   Doe "}).json() == {"name": "Sam Doe"}
    assert owner.patch("/api/account", {"name": " "}).status_code == 400
    # somebody who joined by the copied link isn't verified yet
    link = owner.invite(owner.team, "kim@example.com")["link"]
    kim = Person(app)
    kim.post("/api/auth/signup", {"name": "Kim", "email": "kim@example.com", "password": PASSWORD, "invite": token_of(link)})
    assert kim.me["account"]["verified"] is False
    before = len(outbox.sent)
    assert kim.post("/api/auth/verify/send").status_code == 200
    assert len(outbox.sent) == before + 1
    kim.post("/api/auth/verify", {"token": outbox.token("verify", "kim@example.com")})
    assert kim.me["account"]["verified"] is True
    assert kim.post("/api/auth/verify/send").status_code == 200 and len(outbox.sent) == before + 1
    assert Person(app).post("/api/auth/verify/send").status_code == 401


def test_renewed_and_ended_sessions(app, signed_up):
    p = signed_up(app)
    assert "set-cookie" not in p.get("/api/me").headers
    with db(app.state.engine) as s:
        s.execute(update(tables.SessionRow).values(expires_at=now() + timedelta(days=3)))
    assert p.get("/api/me").headers["set-cookie"].startswith("__Host-session=")
    with db(app.state.engine) as s:
        assert s.scalar(select(tables.SessionRow.expires_at)) > now() + timedelta(days=29)
    expire(app, tables.SessionRow)
    assert p.me["account"] is None


def test_limits_on_tries(app, outbox, signed_up):
    signed_up(app)
    p = Person(app)
    codes = [p.signin(SAM, "wrong password").status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    assert p.signin(SAM).status_code == 429                       # also with the right one
    assert p.signin("kim@example.com").status_code == 401         # another address
    assert [p.post("/api/auth/forgot", {"email": SAM}).status_code for _ in range(4)] == [200] * 3 + [429]
    assert [p.post("/api/auth/signup", {**SIGNUP, "email": "new@example.com"}).status_code for _ in range(6)] == [200] * 5 + [429]
    codes = [p.signin(f"n{n}@example.com").status_code for n in range(40)]      # one sender, many addresses
    assert codes[-1] == 429
    with db(app.state.engine) as s:
        assert not [k for k in s.scalars(select(tables.Try.key)) if "@" in k]
        s.execute(update(tables.Try).values(at=now() - timedelta(hours=2)))
    assert p.signin(SAM).status_code == 200


def test_a_sender_behind_a_proxy_is_the_address_the_proxy_added(make_app):
    app = make_app(behind_proxy=True)
    p = Person(app)
    for n in range(30):
        assert p.post("/api/auth/signin", {"email": f"n{n}@example.com", "password": "x"}, headers={"x-forwarded-for": "10.0.0.1"}).status_code == 401
    spoofed = {"x-forwarded-for": "10.9.9.9, 10.0.0.1"}
    assert p.post("/api/auth/signin", {"email": "a@example.com", "password": "x"}, headers=spoofed).status_code == 429
    assert p.post("/api/auth/signin", {"email": "a@example.com", "password": "x"}, headers={"x-forwarded-for": "10.0.0.2"}).status_code == 401


def test_unknown_address_takes_as_long(make_app):
    app = make_app()
    app.state.cfg.min_seconds = 0.4
    p = Person(app)
    start = time.monotonic()
    p.post("/api/auth/forgot", {"email": "nobody@example.com"})
    assert time.monotonic() - start >= 0.4


def test_without_email(make_app, outbox):
    app = make_app(email=False)
    p = Person(app)
    assert p.me["email_works"] is False
    r = p.post("/api/auth/signup", SIGNUP)
    assert r.status_code == 403 and "invite" in r.json()["detail"]
    r = p.post("/api/auth/forgot", {"email": SAM})
    assert r.status_code == 409 and "isn't set up" in r.json()["detail"]
    assert not outbox.sent


def test_a_mail_that_fails_does_not_break_the_request(app, outbox, capsys):
    outbox.fail = True
    p = Person(app)
    assert p.post("/api/auth/signup", SIGNUP).json() == {"signed_in": False}
    out = capsys.readouterr().out
    assert "Mail wasn't sent" in out and SAM not in out


def test_an_error_shows_nothing(app, signed_up, monkeypatch, capsys):
    from desk.web import accounts

    def broken(*_):
        raise RuntimeError("sam@example.com broke it")
    p = signed_up(app)
    monkeypatch.setattr(accounts.teams, "mine", broken)
    r = p.get("/api/me")
    assert r.status_code == 500 and r.json() == {"detail": "Something went wrong"}
    out = capsys.readouterr().out
    assert "Failed: RuntimeError" in out and "sam@" not in out and '"severity": "ERROR"' in out
