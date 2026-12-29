"""For whoever runs the server.

    python -m desk.web.admin make-account --email-stdin --team "Name" [--name "Name"]     (address and password: two lines of input)
    python -m desk.web.admin migrate
"""
from __future__ import annotations

import argparse
import sys

from fastapi import HTTPException
from sqlalchemy import select

from . import accounts, bridge, config, tables, teams
from .app import engine_for
from .common import address, db, name_of, now


def make_account(engine, email: str, password: str, team: str, name: str) -> tuple[int, int]:
    email, password = address(email), accounts.good_password(password)
    team, name = name_of(team, "A team name", 60), name_of(name, "A name")
    with db(engine) as s:
        if accounts.by_email(s, email):
            raise HTTPException(409, "There's an account with this address already")
        a = tables.Account(email=email, name=name, password_hash=accounts.PASSWORDS.hash(password), verified_at=now(), created_at=now())
        s.add(a)
        s.flush()
        team_id = teams.add(s, a.id, team)
    teams.make_schema(engine, team_id)
    return a.id, team_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="desk.web.admin")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("make-account", help="a verified account with its team")
    make.add_argument("--email-stdin", action="store_true", required=True, help="read the address and the password as two lines")
    make.add_argument("--team", required=True)
    make.add_argument("--name", help="the person's name. Default: the team's")
    commands.add_parser("migrate", help="bring every team's tables up to date")
    args = parser.parse_args(argv)
    engine = engine_for(config.from_env().database_url)
    tables.create(engine)
    if args.command == "migrate":
        with db(engine) as s:
            ids = list(s.scalars(select(tables.Team.id).order_by(tables.Team.id)))
        for id_ in ids:
            bridge.migrate_team_schema(engine, id_)
        print(f"{len(ids)} teams up to date")
        return 0
    email, password = sys.stdin.readline().strip(), sys.stdin.readline().rstrip("\r\n")
    try:
        account, team = make_account(engine, email, password, args.team, args.name or args.team)
    except HTTPException as e:          # these words never hold what was given
        print(e.detail, file=sys.stderr)
        return 1
    except Exception as e:              # an error's own words could
        print(f"Couldn't make the account: {type(e).__name__}", file=sys.stderr)
        return 1
    print(f"account {account}, team {team}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
