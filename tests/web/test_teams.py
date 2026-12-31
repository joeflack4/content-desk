import pytest
import io
import json
from datetime import timedelta

from sqlalchemy import func, select, text, update

from desk.web import admin, bridge, tables, teams
from desk.web.common import db, now

from .conftest import PASSWORD, URL, Person, token_of

SAM, KIM = "sam@example.com", "kim@example.com"


def join_new(app, owner, team, email, password=PASSWORD):
    p = Person(app)
    r = p.post("/api/auth/signup", {"name": email.split("@")[0], "email": email, "password": password, "invite": token_of(owner.invite(team, email)["link"])})
    assert r.status_code == 200, r.text
    return p


def schemas(app):
    with db(app.state.engine) as s:
        return set(s.execute(text("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'team_%'")).scalars())


def test_make_rename_and_list_teams(app, signed_up):
    p = signed_up(app)
    first = p.team
    r = p.post("/api/teams", {"name": " Cooks "})
    assert r.json()["name"] == "Cooks"
    second = r.json()["id"]
    assert schemas(app) == {f"team_{first}", f"team_{second}"}
    assert [t["name"] for t in p.me["teams"]] == ["Gardeners", "Cooks"]
    assert p.patch(f"/api/teams/{second}", {"name": "Bakers"}).json()["name"] == "Bakers"
    assert p.patch(f"/api/teams/{second}", {"name": ""}).status_code == 400
    got = p.get(f"/api/teams/{second}").json()
    assert got["members"] == [{"id": got["members"][0]["id"], "name": "Sam", "email": SAM, "you": True}] and got["invites"] == []


def test_at_most_ten_teams(app, signed_up):
    p = signed_up(app)
    for n in range(9):
        assert p.post("/api/teams", {"name": f"Team {n}"}).status_code == 200
    r = p.post("/api/teams", {"name": "One more"})
    assert r.status_code == 409 and "10 teams" in r.json()["detail"]
    assert len(schemas(app)) == 10


def test_a_team_without_tables_is_taken_away(app, signed_up, monkeypatch):
    p = signed_up(app)

    def broken(*_):
        raise RuntimeError("no")
    monkeypatch.setattr(bridge, "make_team_schema", broken)
    assert p.post("/api/teams", {"name": "Cooks"}).status_code == 500
    assert len(p.me["teams"]) == 1


@pytest.mark.important
def test_somebody_who_is_not_in_the_team(app, signed_up):
    sam = signed_up(app)
    kim = signed_up(app, KIM, "Kim", "Cooks")
    team, other = sam.team, Person(app)
    invite = sam.invite(team, "lee@example.com")
    for r in (kim.get(f"/api/teams/{team}"), kim.patch(f"/api/teams/{team}", {"name": "Mine"}), kim.post(f"/api/teams/{team}/invites", {"email": "a@example.com"}),
              kim.delete(f"/api/teams/{team}/invites/{invite['id']}"), kim.post(f"/api/teams/{team}/leave"), kim.get("/api/data", headers={"x-team": str(team)}),
              kim.get("/api/account/usage", headers={"x-team": str(team)}), kim.get("/api/teams/999999999999"), kim.delete(f"/api/teams/{kim.team}/invites/{invite['id']}")):
        assert r.status_code == 404, r.request.url
    for r in (other.get(f"/api/teams/{team}"), other.post("/api/teams", {"name": "x"}), other.get("/api/data", headers={"x-team": str(team)}),
              other.get("/api/account/usage"), other.post(f"/api/teams/{team}/leave"), other.post("/api/invites/accept", {"token": "x"})):
        assert r.status_code == 401, r.request.url
    assert sam.get(f"/api/teams/{team}").json()["name"] == "Gardeners"


@pytest.mark.important
def test_content_needs_the_team_of_a_member(app, signed_up, monkeypatch):
    p = signed_up(app)
    team, opened = p.team, []
    real = bridge.team_space

    def watch(engine, cfg, team_id, connection, who):
        opened.append((team_id, connection))
        assert who[1] == "Sam"
        return real(engine, cfg, team_id, connection, who)
    monkeypatch.setattr(bridge, "team_space", watch)
    assert p.get("/api/data").status_code == 404 and p.get("/api/data", headers={"x-team": "1 OR 1"}).status_code == 404
    assert p.get("/api/data?team=%s" % team).status_code == 404            # the address can't say it
    assert p.get("/api/data", headers={"x-team": str(team)}).json()["items"] == []
    assert opened == [(team, None)]
    teams.set_connection(app.state.engine, app.state.cfg, team, "github", "made-up-token", {"repo": "sam/garden"}, None)
    p.get("/api/data", headers={"x-team": str(team)})
    assert opened[-1] == (team, {"kind": "github", "config": {"repo": "sam/garden"}, "token": "made-up-token"})
    with db(app.state.engine) as s:
        assert "made-up" not in s.scalar(select(tables.Connection.token))
    for path in ("/api/chat?item=1", "/api/chat/blast-x/live"):
        assert p.get(path, headers={"x-team": str(team)}).status_code == 404


def test_invite_by_mail_and_join(app, outbox, signed_up):
    sam = signed_up(app)
    team = sam.team
    got = sam.invite(team, " KIM@example.com ")
    assert got["mailed"] is True and got["email"] == KIM and got["link"].startswith(URL + "/#/invite/")
    mailed, copied = outbox.token("invite", KIM), token_of(got["link"])
    assert mailed != copied and "Gardeners" in outbox.sent[-1]["text"]
    assert [i["email"] for i in sam.get(f"/api/teams/{team}").json()["invites"]] == [KIM]
    kim = Person(app)
    assert kim.post("/api/invites/read", {"token": copied}).json() == {"team": "Gardeners"} == kim.post("/api/invites/read", {"token": mailed}).json()
    r = kim.post("/api/auth/signup", {"name": "Kim", "email": KIM, "password": PASSWORD, "invite": mailed})
    assert r.json() == {"signed_in": True, "team": team} and "__Host-session" in r.headers["set-cookie"]
    assert kim.me["account"]["verified"] is True and kim.team == team
    for token in (mailed, copied):                        # one invite, used once
        assert kim.post("/api/invites/read", {"token": token}).status_code == 404
    lee = Person(app)
    assert lee.post("/api/auth/signup", {"name": "Lee", "email": "lee@example.com", "password": PASSWORD, "invite": mailed}).status_code == 404
    assert lee.me["account"] is None
    assert sam.get(f"/api/teams/{team}").json()["invites"] == []
    assert sam.post(f"/api/teams/{team}/invites", {"email": KIM}).status_code == 409


def test_invites_without_an_email_service(make_app, database, outbox):
    app = make_app(email=False)
    admin.make_account(app.state.engine, SAM, PASSWORD, "Gardeners", "Sam")
    sam = Person(app)
    sam.signin(SAM)
    got = sam.invite(sam.team, KIM)
    assert got["mailed"] is False and got["link"].startswith(URL + "/#/invite/")
    kim = Person(app)
    assert kim.post("/api/auth/signup", {"name": "Kim", "email": KIM, "password": PASSWORD, "invite": token_of(got["link"])}).json()["signed_in"]
    assert kim.me["account"]["verified"] is False and kim.me["email_works"] is False
    assert kim.post("/api/auth/verify/send").status_code == 409
    assert not outbox.sent


def test_the_sender_can_have_a_name(database, make_app, outbox, monkeypatch):
    from desk.web import config
    monkeypatch.setenv("DATABASE_URL", "postgres://u@h/db")
    monkeypatch.setenv("APP_URL", URL + "/")
    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    monkeypatch.setenv("RESEND_API_KEY", "key\n")
    monkeypatch.setenv("MAIL_FROM", "Content Desk <desk@example.com>")
    cfg = config.from_env()
    assert cfg.email_works and cfg.database_url == "postgresql+psycopg://u@h/db" and cfg.app_url == URL
    app = make_app()
    app.state.cfg = cfg
    Person(app).post("/api/auth/signup", {"name": "Sam", "email": SAM, "password": PASSWORD, "team": "G"})
    assert outbox.sent[-1]["from"] == "Content Desk <desk@example.com>" and outbox.sent[-1]["auth"] == "Bearer key"
    monkeypatch.delenv("RESEND_API_KEY")
    assert not config.from_env().email_works


def test_the_mail_link_proves_only_its_own_address(app, outbox, signed_up):
    sam = signed_up(app)
    sam.invite(sam.team, KIM)
    p = Person(app)
    p.post("/api/auth/signup", {"name": "Lee", "email": "lee@example.com", "password": PASSWORD, "invite": outbox.token("invite", KIM)})
    assert p.me["account"]["verified"] is False


def test_an_account_that_is_not_verified_sends_no_mail(app, outbox, signed_up):
    sam = signed_up(app)
    kim = join_new(app, sam, sam.team, KIM)
    before = len(outbox.sent)
    got = kim.invite(sam.team, "lee@example.com")
    assert got["mailed"] is False and got["link"] and len(outbox.sent) == before


def test_accept_when_signed_in(app, signed_up):
    sam = signed_up(app)
    kim = signed_up(app, KIM, "Kim", "Cooks")
    token = token_of(sam.invite(sam.team, KIM)["link"])
    # signing up with an address that has an account: refused, and the invite stays
    r = Person(app).post("/api/auth/signup", {"name": "X", "email": KIM, "password": PASSWORD, "invite": token})
    assert r.status_code == 400 and "sign in" in r.json()["detail"]
    assert sam.post("/api/invites/accept", {"token": "wrong"}).status_code == 404
    assert kim.post("/api/invites/accept", {"token": token}).json() == {"id": sam.team, "name": "Gardeners"}
    assert kim.post("/api/invites/accept", {"token": token}).status_code == 404
    assert [t["name"] for t in kim.me["teams"]] == ["Cooks", "Gardeners"]


def test_withdrawn_replaced_and_expired_invites(app, signed_up):
    sam = signed_up(app)
    team, p = sam.team, Person(app)
    old = sam.invite(team, KIM)
    new = sam.invite(team, KIM)
    assert p.post("/api/invites/read", {"token": token_of(old["link"])}).status_code == 404
    assert len(sam.get(f"/api/teams/{team}").json()["invites"]) == 1
    assert sam.delete(f"/api/teams/{team}/invites/{new['id']}").json()["invites"] == []
    assert p.post("/api/invites/read", {"token": token_of(new["link"])}).status_code == 404
    assert sam.delete(f"/api/teams/{team}/invites/{new['id']}").status_code == 404
    late = sam.invite(team, KIM)
    with db(app.state.engine) as s:
        s.execute(update(tables.Invite).values(expires_at=now() - timedelta(seconds=1)))
    assert p.post("/api/invites/read", {"token": token_of(late["link"])}).status_code == 404
    assert p.post("/api/auth/signup", {"name": "Kim", "email": KIM, "password": PASSWORD, "invite": token_of(late["link"])}).status_code == 404
    assert sam.get(f"/api/teams/{team}").json()["invites"] == []


def test_limits_on_invites_and_members(app, signed_up, monkeypatch):
    sam = signed_up(app)
    team = sam.team
    for n in range(20):
        sam.invite(team, f"n{n}@example.com")
    r = sam.post(f"/api/teams/{team}/invites", {"email": "one-more@example.com"})
    assert r.status_code == 409 and "20 invites" in r.json()["detail"]
    sam.invite(team, "n0@example.com")            # a new one for the same address is fine
    token = token_of(sam.invite(team, "n1@example.com")["link"])
    monkeypatch.setattr(teams, "MOST_MEMBERS", 1)
    p = Person(app)
    r = p.post("/api/auth/signup", {"name": "K", "email": KIM, "password": PASSWORD, "invite": token})
    assert r.status_code == 409 and "full" in r.json()["detail"]
    assert p.signin(KIM).status_code == 401 and p.post("/api/invites/read", {"token": token}).status_code == 200


def test_leaving(app, signed_up):
    sam = signed_up(app)
    team = sam.team
    r = sam.post(f"/api/teams/{team}/leave")
    assert r.status_code == 409 and "only member" in r.json()["detail"]
    kim = join_new(app, sam, team, KIM)
    assert sam.post(f"/api/teams/{team}/leave").json() == {"teams": []}
    assert sam.get("/api/data", headers={"x-team": str(team)}).status_code == 404
    assert kim.get("/api/data", headers={"x-team": str(team)}).status_code == 200


def test_usage(app, signed_up, monkeypatch):
    sam = signed_up(app)
    monkeypatch.setattr(bridge.team, "usage", lambda here: {"files": 1, "text_bytes": 24_000_000, "limits": {}})
    got = sam.get("/api/account/usage", headers={"x-team": str(sam.team)}).json()
    assert got["usage"] == [{"id": "text", "name": "Text stored", "used": 24_000_000, "limit": 30_000_000, "unit": "bytes", "resets_at": None, "share": 0.8, "note": got["usage"][0]["note"]}]
    assert got["unavailable"]
    assert sam.get("/api/account/usage").json()["usage"] == []


@pytest.mark.important
def test_logs_hold_no_address_token_password_or_name(app, outbox, signed_up, capsys):
    sam = signed_up(app, team="Secretgarden", name="Samantha")
    team = sam.team
    got = sam.invite(team, KIM)
    kim = Person(app)
    kim.post("/api/invites/read", {"token": token_of(got["link"])})
    kim.post("/api/auth/signup", {"name": "Kimberly", "email": KIM, "password": "kims own password", "invite": outbox.token("invite")})
    sam.post("/api/auth/forgot", {"email": SAM})
    sam.post("/api/auth/reset", {"token": outbox.token("reset"), "password": "the newest password"})
    sam.signin(SAM, "a wrong password")
    sam.get("/api/me?email=%s" % SAM)
    sam.get("/sam@example.com")
    out = capsys.readouterr().out
    secrets = [SAM, KIM, "sam@", "kim@", PASSWORD, "kims own", "newest password", "wrong password", "Samantha", "Kimberly", "Secretgarden", token_of(got["link"]),
               *[outbox.token(k) for k in ("verify", "invite", "reset")], sam.http.cookies.get("__Host-session") or "kims own"]
    assert not [x for x in secrets if x in out]
    lines = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
    assert all(x["severity"] and x["message"] for x in lines)
    made = [x for x in lines if x.get("httpRequest", {}).get("requestUrl") == "/api/teams/{team_id}/invites"]
    assert made and made[0]["team_id"] == team and made[0]["account"]


def test_the_trace_is_in_the_log(app, capsys, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj")
    Person(app).get("/api/health", headers={"x-cloud-trace-context": "abc123/4;o=1"})
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["logging.googleapis.com/trace"] == "projects/proj/traces/abc123"


def test_admin(database, make_app, monkeypatch, capsys):
    app = make_app()
    monkeypatch.setenv("DATABASE_URL", database)
    monkeypatch.setenv("APP_URL", URL)
    monkeypatch.setenv("SECRET_KEY", "x" * 40)

    def run(lines, *args):
        monkeypatch.setattr("sys.stdin", io.StringIO(lines))
        code = admin.main(list(args))
        return code, capsys.readouterr()
    make = ("make-account", "--email-stdin", "--team", "Gardeners")
    code, got = run(f"Sam@example.com\n{PASSWORD}\n", *make)
    assert code == 0 and got.out.splitlines()[-1].startswith("account ")
    assert "sam@" not in got.out + got.err and PASSWORD not in got.out + got.err
    p = Person(app)
    assert p.signin(SAM).status_code == 200 and p.me["account"]["verified"] and p.me["teams"][0]["name"] == "Gardeners"
    assert schemas(app) == {f"team_{p.team}"}
    for lines in (f"{SAM}\n{PASSWORD}\n", "kim@example.com\nshort\n", "not-an-address\nwhatever it is\n"):
        code, got = run(lines, *make)
        assert code == 1 and not any(x in got.out + got.err for x in (SAM, "kim@", "short", "not-an-address", "whatever"))
    with db(app.state.engine) as s:
        assert s.scalar(select(func.count()).select_from(tables.Account)) == 1
    code, got = run("", "migrate")
    assert code == 0 and "0 teams brought up to date" in got.out


def test_tables_are_made_once(make_app):
    app = make_app()
    tables.create(app.state.engine)
    with db(app.state.engine) as s:
        assert s.scalars(select(tables.Version.version)).all() == [tables.VERSION]
