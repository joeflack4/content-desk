"""Accounts, passwords and sessions. No answer says whether an address has an account. See docs/web.md."""
from __future__ import annotations

from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import log, mail, teams
from .common import SESSION, account_id, address, at_least, db, forget_tries, hashed, limit, name_of, new_token, now
from .config import Config
from .tables import Account, MailToken, SessionRow

PASSWORDS = PasswordHasher()       # Argon2id
NOBODY = PASSWORDS.hash(new_token())      # checked when there's no account, so that it takes as long
SHORTEST, LONGEST = 10, 200
VERIFY, RESET = timedelta(days=3), timedelta(hours=1)
WRONG = "Wrong email or password. If you just signed up, open the link in the mail first."
TAKEN = "Couldn't sign up with these details. If you have an account, sign in, then open the invite link again."
OLD_LINK = "This link doesn't work any more. Ask for a new one."

routes = APIRouter(prefix="/api")


class SignUp(BaseModel):
    name: str = Field(max_length=200)
    email: str = Field(max_length=300)
    password: str = Field(max_length=1000)
    team: str | None = Field(None, max_length=200)
    invite: str | None = Field(None, max_length=200)


class SignIn(BaseModel):
    email: str = Field(max_length=300)
    password: str = Field(max_length=1000)


class Forgot(BaseModel):
    email: str = Field(max_length=300)


class Reset(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=1000)


class NewPassword(BaseModel):
    current: str = Field(max_length=1000)
    password: str = Field(max_length=1000)


def good_password(password: str) -> str:
    if not SHORTEST <= len(password) <= LONGEST:
        raise HTTPException(400, f"A password needs {SHORTEST} to {LONGEST} characters")
    return password


def right(hash_: str, password: str) -> bool:
    try:
        return PASSWORDS.verify(hash_, password)
    except Argon2Error:
        return False


def by_email(s: Session, email: str) -> Account | None:
    return s.scalar(select(Account).where(Account.email == email))


def set_cookie(response: Response, cfg: Config, token: str) -> None:
    response.set_cookie(cfg.cookie, token, max_age=int(SESSION.total_seconds()), path="/", secure=cfg.secure, httponly=True, samesite="lax")


def start_session(s: Session, account: int) -> str:
    token = new_token()
    s.execute(delete(SessionRow).where(SessionRow.expires_at <= now()))
    s.add(SessionRow(token_hash=hashed(token), account_id=account, created_at=now(), expires_at=now() + SESSION))
    log.write("Signed in", account=account)
    return token


def mail_token(s: Session, account: int, kind: str, lasts: timedelta) -> str:
    """The older ones of this kind stop working."""
    token = new_token()
    s.execute(delete(MailToken).where(MailToken.account_id == account, MailToken.kind == kind))
    s.add(MailToken(token_hash=hashed(token), account_id=account, kind=kind, expires_at=now() + lasts))
    return token


def use_mail_token(s: Session, token: str, kind: str) -> Account:
    """Deletes it in the same step as it finds it, so it works once."""
    row = s.execute(delete(MailToken).where(MailToken.token_hash == hashed(token), MailToken.kind == kind, MailToken.expires_at > now()).returning(MailToken.account_id)).first()
    if not row:
        raise HTTPException(400, OLD_LINK)
    return s.get(Account, row[0], with_for_update=True)


def proven(account: Account) -> None:
    """Somebody opened a link from a mail to this address."""
    account.verified_at = account.verified_at or now()
    account.must_verify = False


def first_team(s: Session, account: Account) -> int | None:
    """The team named at sign up, once the address is checked."""
    name, account.pending_team = account.pending_team, None
    return teams.add(s, account.id, name) if name else None


@routes.get("/me")
def me(request: Request):
    cfg = request.app.state.cfg
    out = {"mode": "web", "account": None, "teams": [], "email_works": cfg.email_works, "connect": {"github": bool(cfg.github_app), "drive": False}}
    if id_ := request.state.account_id:
        with db(request.app.state.engine) as s:
            a = s.get(Account, id_)
            out |= {"account": {"name": a.name, "email": a.email, "verified": a.verified_at is not None}, "teams": teams.mine(s, id_)}
    return out


@routes.post("/auth/signup")
def sign_up(b: SignUp, request: Request, response: Response):
    """With an invite: signs you in. Without: the same answer for a new address and a known one, and a mail."""
    cfg, engine = request.app.state.cfg, request.app.state.engine
    if not b.invite and not cfg.email_works:
        raise HTTPException(403, "Email isn't set up yet, so you can only sign up with an invite link")
    name, email, password = name_of(b.name, "Your name"), address(b.email), good_password(b.password)
    team = None if b.invite else name_of(b.team or "", "A team name", 60)
    limit(engine, "signup", request.state.sender, 20, 60)
    if b.invite:
        return invited(b.invite, name, email, password, request, response)
    limit(engine, "signup-to", email, 5, 60)
    with at_least(cfg.min_seconds):
        hash_ = PASSWORDS.hash(password)
        token = None
        try:
            with db(engine) as s:
                a = by_email(s, email)
                if not a:
                    a = Account(email=email, name=name, password_hash=hash_, must_verify=True, pending_team=team, created_at=now())
                    s.add(a)
                    s.flush()
                    log.write("Account made", account=a.id)
                elif a.must_verify:       # never signed in: the last sign up counts
                    a.name, a.password_hash, a.pending_team = name, hash_, team
                if a.must_verify:
                    token = mail_token(s, a.id, "verify", VERIFY)
        except IntegrityError:            # the same address at the same moment
            return {"signed_in": False}
        mail.verify(cfg, email, token) if token else mail.known(cfg, email)
    return {"signed_in": False}


def invited(invite: str, name: str, email: str, password: str, request: Request, response: Response) -> dict:
    cfg, engine = request.app.state.cfg, request.app.state.engine
    limit(engine, "signup-invite", hashed(invite), 8, 60)     # one link can't be used to ask about many addresses
    hash_ = PASSWORDS.hash(password)
    verify = None
    try:
        with db(engine) as s:
            row = teams.live_invite(s, invite)
            if by_email(s, email):
                raise HTTPException(400, TAKEN)
            a = Account(email=email, name=name, password_hash=hash_, created_at=now())
            if row.mail_hash == hashed(invite) and row.email == email:
                a.verified_at = now()
            s.add(a)
            s.flush()
            log.write("Account made", account=a.id)
            team = teams.use_invite(s, row, a.id)
            if not a.verified_at and cfg.email_works:
                verify = mail_token(s, a.id, "verify", VERIFY)
            session = start_session(s, a.id)
    except IntegrityError:
        raise HTTPException(400, TAKEN) from None
    if verify:
        mail.verify(cfg, email, verify)
    set_cookie(response, cfg, session)
    return {"signed_in": True, "team": team}


@routes.post("/auth/signin")
def sign_in(b: SignIn, request: Request, response: Response):
    cfg, engine = request.app.state.cfg, request.app.state.engine
    email = b.email.strip().lower()
    limit(engine, "signin-from", request.state.sender, 30, 15)
    limit(engine, "signin", email, 10, 15)
    with db(engine) as s:
        a = by_email(s, email)
    ok = right(a.password_hash if a else NOBODY, b.password[:LONGEST])
    if not a or not ok or a.must_verify:
        raise HTTPException(401, WRONG)
    forget_tries(engine, "signin", email)
    with db(engine) as s:
        if PASSWORDS.check_needs_rehash(a.password_hash):
            s.get(Account, a.id).password_hash = PASSWORDS.hash(b.password)
        session = start_session(s, a.id)
    set_cookie(response, cfg, session)
    return {"ok": True}


@routes.post("/auth/signout")
def sign_out(request: Request, response: Response):
    cfg = request.app.state.cfg
    if token := request.cookies.get(cfg.cookie):
        with db(request.app.state.engine) as s:
            s.execute(delete(SessionRow).where(SessionRow.token_hash == hashed(token)))
    request.state.renewed = None
    response.delete_cookie(cfg.cookie, path="/", secure=cfg.secure, httponly=True, samesite="lax")
    return {"ok": True}


@routes.post("/auth/verify")
def verify(b: teams.Token, request: Request):
    engine = request.app.state.engine
    limit(engine, "verify", request.state.sender, 30, 15)
    with db(engine) as s:
        a = use_mail_token(s, b.token, "verify")
        proven(a)
        team = first_team(s, a)
    if team:
        teams.make_schema(engine, team)
    log.write("Email verified", account=a.id)
    return {"ok": True}


@routes.post("/auth/verify/send")
def verify_again(request: Request):
    id_, cfg, engine = account_id(request), request.app.state.cfg, request.app.state.engine
    if not cfg.email_works:
        raise HTTPException(409, "Email isn't set up yet")
    limit(engine, "verify-send", str(id_), 3, 60)
    with db(engine) as s:
        a = s.get(Account, id_)
        if a.verified_at:
            return {"ok": True}
        token = mail_token(s, a.id, "verify", VERIFY)
    mail.verify(cfg, a.email, token)
    return {"ok": True}


@routes.post("/auth/forgot")
def forgot(b: Forgot, request: Request):
    cfg, engine = request.app.state.cfg, request.app.state.engine
    if not cfg.email_works:
        raise HTTPException(409, "Email isn't set up yet, so a password can't be reset by mail")
    email = address(b.email)
    limit(engine, "forgot-from", request.state.sender, 20, 60)
    limit(engine, "forgot", email, 3, 60)
    with at_least(cfg.min_seconds):
        with db(engine) as s:
            a = by_email(s, email)
            token = mail_token(s, a.id, "reset", RESET) if a else None
        if token:
            mail.reset(cfg, email, token)
    return {"ok": True}


@routes.post("/auth/reset")
def reset(b: Reset, request: Request):
    engine = request.app.state.engine
    password = good_password(b.password)
    limit(engine, "reset", request.state.sender, 30, 15)
    with db(engine) as s:
        a = use_mail_token(s, b.token, "reset")
        a.password_hash = PASSWORDS.hash(password)
        proven(a)
        team = first_team(s, a)
        s.execute(delete(SessionRow).where(SessionRow.account_id == a.id))
    if team:
        teams.make_schema(engine, team)
    forget_tries(engine, "signin", a.email)
    log.write("Password reset", account=a.id)
    return {"ok": True}


@routes.post("/account/password")
def change_password(b: NewPassword, request: Request):
    """Ends your other sessions, and the mail links that could set the password."""
    id_, cfg, engine = account_id(request), request.app.state.cfg, request.app.state.engine
    password = good_password(b.password)
    limit(engine, "password", str(id_), 10, 15)
    with db(engine) as s:
        a = s.get(Account, id_)
        if not right(a.password_hash, b.current[:LONGEST]):
            raise HTTPException(400, "That isn't your password")
        a.password_hash = PASSWORDS.hash(password)
        keep = hashed(request.cookies.get(cfg.cookie, ""))
        s.execute(delete(SessionRow).where(SessionRow.account_id == id_, SessionRow.token_hash != keep))
        s.execute(delete(MailToken).where(MailToken.account_id == id_, MailToken.kind == "reset"))
    log.write("Password changed", account=id_)
    return {"ok": True}


@routes.patch("/account")
def change_name(b: teams.Name, request: Request):
    id_ = account_id(request)
    name = name_of(b.name, "Your name")
    with db(request.app.state.engine) as s:
        s.get(Account, id_).name = name
    return {"name": name}
