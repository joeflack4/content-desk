"""Teams, their members and invites, and their connections. Everybody in a team may do the same."""
from __future__ import annotations

from datetime import timedelta

from cryptography.fernet import Fernet
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine, delete, func, or_, select
from sqlalchemy.orm import Session

from . import bridge, log, mail
from .common import account_id, address, db, hashed, limit, name_of, new_token, now
from .config import Config
from .tables import Account, Connection, Invite, Member, Team

MOST_TEAMS, MOST_MEMBERS, MOST_INVITES = 10, 50, 20
INVITE_DAYS = 7
NO_INVITE = "This invite link doesn't work any more. Ask for a new one."

routes = APIRouter(prefix="/api")


class Name(BaseModel):
    name: str = Field(max_length=200)


class Address(BaseModel):
    email: str = Field(max_length=300)


class Token(BaseModel):
    token: str = Field(max_length=200)


# ---------- also used by accounts.py and admin.py ----------
def mine(s: Session, account: int) -> list[dict]:
    rows = s.execute(select(Team.id, Team.name).join(Member, Member.team_id == Team.id).where(Member.account_id == account).order_by(Member.joined_at, Team.id))
    return [{"id": id_, "name": name} for id_, name in rows]


def count(s: Session, model, *where) -> int:
    return s.scalar(select(func.count()).select_from(model).where(*where))


def join(s: Session, account: int, team: int) -> None:
    """Both limits are checked with the rows locked, so that two requests at once can't pass them."""
    s.execute(select(Account.id).where(Account.id == account).with_for_update())
    s.execute(select(Team.id).where(Team.id == team).with_for_update())
    if s.get(Member, (team, account)):
        return
    if count(s, Member, Member.account_id == account) >= MOST_TEAMS:
        raise HTTPException(409, f"You can be in {MOST_TEAMS} teams at most")
    if count(s, Member, Member.team_id == team) >= MOST_MEMBERS:
        raise HTTPException(409, f"This team is full: {MOST_MEMBERS} members at most")
    s.add(Member(team_id=team, account_id=account, joined_at=now()))
    s.flush()


def add(s: Session, account: int, name: str) -> int:
    team = Team(name=name, created_at=now())
    s.add(team)
    s.flush()
    join(s, account, team.id)
    return team.id


def make_schema(engine: Engine, team: int) -> None:
    """After the team is saved. A team that can't get its tables is taken away again."""
    try:
        bridge.make_team_schema(engine, team)
    except Exception:
        with db(engine) as s:
            s.execute(delete(Team).where(Team.id == team))
        raise
    log.write("Team made", team=team)


def live_invite(s: Session, token: str) -> Invite:
    h = hashed(token)
    found = s.scalar(select(Invite).where(or_(Invite.token_hash == h, Invite.mail_hash == h), Invite.expires_at > now()))
    if not found:
        raise HTTPException(404, NO_INVITE)
    return found


def use_invite(s: Session, invite: Invite, account: int) -> int:
    """Once only: of two at the same time, the second finds no row to delete."""
    team = invite.team_id
    if not s.execute(delete(Invite).where(Invite.id == invite.id).returning(Invite.id)).first():
        raise HTTPException(404, NO_INVITE)
    join(s, account, team)
    log.write("Invite accepted", team=team, account=account)
    return team


def set_connection(engine: Engine, cfg: Config, team: int, kind: str, token: str, config: dict, by: int | None) -> None:
    with db(engine) as s:
        s.execute(delete(Connection).where(Connection.team_id == team))
        s.add(Connection(team_id=team, kind=kind, token=Fernet(cfg.fernet_key()).encrypt(token.encode()).decode(), config=config, created_by=by, created_at=now()))


def connection(engine: Engine, cfg: Config, team: int) -> dict | None:
    with db(engine) as s:
        row = s.get(Connection, team)
    if not row:
        return None
    return {"kind": row.kind, "config": row.config, "token": Fernet(cfg.fernet_key()).decrypt(row.token.encode()).decode()}


def member_of(s: Session, account: int, team: int) -> Team:
    """A team you aren't in looks like one that isn't there."""
    if not (0 < team < 2**31) or not s.get(Member, (team, account)):
        raise HTTPException(404, "No such team")
    return s.get(Team, team)


def shown(s: Session, account: int, team: Team) -> dict:
    members = s.execute(select(Account.id, Account.name, Account.email).join(Member, Member.account_id == Account.id).where(Member.team_id == team.id).order_by(Member.joined_at, Account.id))
    invites = s.scalars(select(Invite).where(Invite.team_id == team.id, Invite.expires_at > now()).order_by(Invite.created_at, Invite.id))
    return {"id": team.id, "name": team.name,
            "members": [{"id": i, "name": n, "email": e, "you": i == account} for i, n, e in members],
            "invites": [{"id": i.id, "email": i.email, "expires_at": i.expires_at.isoformat()} for i in invites]}


# ---------- routes ----------
@routes.post("/teams")
def make_team(b: Name, request: Request):
    me, engine = account_id(request), request.app.state.engine
    name = name_of(b.name, "A team name", 60)
    limit(engine, "team", str(me), 20, 60)
    with db(engine) as s:
        team = add(s, me, name)
    make_schema(engine, team)
    return {"id": team, "name": name}


@routes.get("/teams/{team_id}")
def get_team(team_id: int, request: Request):
    me = account_id(request)
    with db(request.app.state.engine) as s:
        return shown(s, me, member_of(s, me, team_id))


@routes.patch("/teams/{team_id}")
def rename_team(team_id: int, b: Name, request: Request):
    me = account_id(request)
    with db(request.app.state.engine) as s:
        team = member_of(s, me, team_id)
        team.name = name_of(b.name, "A team name", 60)
        return shown(s, me, team)


@routes.post("/teams/{team_id}/invites")
def invite(team_id: int, b: Address, request: Request):
    """A new invite for an address replaces the open one. The answer holds a link to copy: it can't be shown again."""
    me, engine, cfg = account_id(request), request.app.state.engine, request.app.state.cfg
    email = address(b.email)
    with db(engine) as s:
        member_of(s, me, team_id)
    limit(engine, "invite", str(me), 30, 60)
    limit(engine, "invite-to", email, 5, 60)
    token, mailed_token = new_token(), new_token()
    with db(engine) as s:
        team = member_of(s, me, team_id)
        s.execute(select(Team.id).where(Team.id == team_id).with_for_update())
        if s.scalar(select(Member.account_id).join(Account, Account.id == Member.account_id).where(Member.team_id == team_id, Account.email == email)):
            raise HTTPException(409, "They're in this team already")
        s.execute(delete(Invite).where(Invite.team_id == team_id, or_(Invite.email == email, Invite.expires_at <= now())))
        if count(s, Invite, Invite.team_id == team_id) >= MOST_INVITES:
            raise HTTPException(409, f"{MOST_INVITES} invites are open already. Withdraw one first.")
        # No mail from an account whose own address was never checked: the server mustn't send for just anybody.
        can_mail = cfg.email_works and s.get(Account, me).verified_at is not None
        row = Invite(team_id=team_id, email=email, token_hash=hashed(token), mail_hash=hashed(mailed_token) if can_mail else None,
                     created_by=me, created_at=now(), expires_at=now() + timedelta(days=INVITE_DAYS))
        s.add(row)
        s.flush()
        name = team.name
    log.write("Invite made", team=team_id, account=me, invite=row.id)
    mailed = can_mail and mail.invite(cfg, email, name, mailed_token)
    return {"id": row.id, "email": email, "link": f"{cfg.app_url}/#/invite/{token}", "mailed": mailed, "expires_at": row.expires_at.isoformat()}


@routes.delete("/teams/{team_id}/invites/{invite_id}")
def withdraw(team_id: int, invite_id: int, request: Request):
    me = account_id(request)
    with db(request.app.state.engine) as s:
        team = member_of(s, me, team_id)
        row = s.get(Invite, invite_id) if 0 < invite_id < 2**31 else None
        if not row or row.team_id != team_id:
            raise HTTPException(404, "No such invite")
        s.delete(row)
        s.flush()
        return shown(s, me, team)


@routes.post("/teams/{team_id}/leave")
def leave(team_id: int, request: Request):
    me = account_id(request)
    with db(request.app.state.engine) as s:
        member_of(s, me, team_id)
        s.execute(select(Team.id).where(Team.id == team_id).with_for_update())     # two can't leave at once
        if count(s, Member, Member.team_id == team_id) < 2:
            raise HTTPException(409, "You're the only member, so you can't leave this team")
        s.execute(delete(Member).where(Member.team_id == team_id, Member.account_id == me))
        out = mine(s, me)
    log.write("Left a team", team=team_id, account=me)
    return {"teams": out}


@routes.post("/invites/read")
def read_invite(b: Token, request: Request):
    """In the body, not the address, so that no log along the way holds it."""
    engine = request.app.state.engine
    limit(engine, "read-invite", request.state.sender, 60, 15)
    with db(engine) as s:
        return {"team": s.get(Team, live_invite(s, b.token).team_id).name}


@routes.post("/invites/accept")
def accept_invite(b: Token, request: Request):
    me, engine = account_id(request), request.app.state.engine
    limit(engine, "accept", str(me), 30, 15)
    with db(engine) as s:
        team = use_invite(s, live_invite(s, b.token), me)
        return {"id": team, "name": s.get(Team, team).name}


@routes.get("/account/usage")
def usage(request: Request):
    """What the team in X-Team uses of what it may."""
    me, engine = account_id(request), request.app.state.engine
    given = request.headers.get("x-team", "")
    if not given.isdigit():
        return {"usage": [], "unavailable": ["Pick a team to see what it uses."]}
    team = int(given)
    with db(engine) as s:
        member_of(s, me, team)
    used, most = bridge.text_usage(engine, team)
    theirs, unavailable = bridge.github_usage(connection(engine, request.app.state.cfg, team))
    text = {"id": "text", "name": "Text stored", "used": used, "limit": most, "unit": "bytes", "resets_at": None, "share": used / most if most else 0, "note": "All the text of this team's content."}
    return {"usage": [text, *theirs], "unavailable": unavailable}
