"""desk: the command line for Content Desk."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser

from sqlalchemy import select

from . import actions as A
from . import db, planning, push, scan, settings, space, sync, versions
from .models import Blast, Item
from .vocab import AUDIENCES, LEVEL_NAMES, STATUSES


def find(s, key: str) -> Item:
    i = s.scalar(select(Item).where(Item.number == int(key) if key.isdigit() else Item.key == key, ~Item.missing))
    if i:
        return i
    near = [x.key for x in A.live(s) if key.lower() in x.key.lower()]
    if len(near) == 1:
        return s.scalar(select(Item).where(Item.key == near[0]))
    raise A.Problem(f"{key!r} matches {len(near)} posts" + (": " + ", ".join(near[:8]) if near else ". Run: desk list"))


def report(s, full: bool) -> int:
    """What isn't linked yet. The number is for the exit code."""
    d = A.data(s)
    c = d["coverage"]
    key = {i["id"]: i for i in d["items"]}
    show = lambda rows: "".join(f"\n    {x}" for x in (rows if full else rows[:15])) + (f"\n    ... and {len(rows) - 15} more (--all)" if len(rows) > 15 and not full else "")
    groups = {g: sum(i["group"] == g for i in d["items"]) for g in ("written", "video", "clip")}
    print(f"{len(d['issues'])} issues. {groups['written']} written posts, {groups['video']} videos, {groups['clip']} clips, {len(d['blasts'])} blasts.")
    print(f"  Posts without an issue: {len(c['unlinked_items'])}" + show([key[i]["key"] for i in c["unlinked_items"]]))
    print(f"  Files that belong to no post: {len(c['unclaimed_files'])} of {c['files']}" + show([f["path"] for f in c["unclaimed_files"]]))
    print(f"  Links to issues that don't exist: {len(c['unknown_issues'])}" + show([f"{x['key']}: #{x['issue']}" for x in c["unknown_issues"]]))
    if hidden := sum(x["count"] for x in c["settled"] if not x["issue"]):
        print(f"  Hidden on the Unlinked page, so not counted: {hidden}")
    print(f"  Open ideas without content: {len(c['ideas_without_content'])}")
    print(f"  Label changes waiting for GitHub: {d['github']['waiting']}" + (f" ({d['github']['error']})" if d["github"]["error"] else ""))
    return len(c["unlinked_items"]) + len(c["unclaimed_files"]) + len(c["unknown_issues"])


def main() -> None:
    p = argparse.ArgumentParser(prog="desk", description="See and prioritize every content idea and post")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("sync", help="read what changed on GitHub and on disk, then say what isn't linked")
    c.add_argument("--force", action="store_true", help="read everything again")
    c.add_argument("--offline", action="store_true", help="files only")
    c.add_argument("--all", action="store_true", help="don't shorten the lists")
    c.add_argument("--push", action="store_true", help="also send waiting label changes to GitHub")
    c = sub.add_parser("check", help="only say what isn't linked. Exit code 1 when something isn't")
    c.add_argument("--all", action="store_true")
    c = sub.add_parser("list", help="posts, most urgent first")
    c.add_argument("--written", action="store_true", help="only X, LinkedIn, Medium and Bluesky")
    c.add_argument("--unlinked", action="store_true")
    c = sub.add_parser("link", help="say which issues a post belongs to: desk link <post> 151 147")
    c.add_argument("post")
    c.add_argument("issues", nargs="+", type=int)
    c = sub.add_parser("set", help="change a post, by its ID or a part of its path: desk set <post> --status unlisted --url https://...")
    c.add_argument("post")
    c.add_argument("--status", choices=STATUSES)
    c.add_argument("--url")
    c.add_argument("--audience", choices=AUDIENCES)
    c.add_argument("--notes", help="replaces the post's notes, which are never posted. '' clears them")
    c.add_argument("--add-note", help="a new line under the notes that are there")
    c.add_argument("--date", help="when you want to post it: 2027-01-31. '' clears it")
    c.add_argument("--time", help="09:30, together with a date")
    c.add_argument("--priority", type=int, choices=range(1, 7), help="post priority, 1 very high to 6 low")
    c = sub.add_parser("blast", help="make a blast, or replace what's in it: desk blast 'Name' <post> <post>")
    c.add_argument("name")
    c.add_argument("posts", nargs="+")
    c.add_argument("--description", default="")
    c.add_argument("--audience", choices=AUDIENCES, help="who it's for: people who use the app, or developers and employers")
    c.add_argument("--project", help="only when it isn't the project of its posts, such as Multiple")
    c.add_argument("--priority", type=int, choices=range(1, 7), help="post priority of all its posts, 1 very high to 6 low")
    sub.add_parser("init", help="set up: desk init <your content folder>")
    sub.add_parser("demo", help="try the app on example content")
    sub.add_parser("agents", help="put an AGENTS.md in every content folder that has none")
    c = sub.add_parser("split", help="give every post a file of its own, in folders that still have social-posts.md")
    c.add_argument("--dry-run", action="store_true", help="only say which folders")
    sub.add_parser("push", help="send waiting label changes to GitHub now")
    c = sub.add_parser("serve", help="start the app")
    c.add_argument("--port", type=int, default=8765)
    c.add_argument("--no-open", action="store_true")
    c.add_argument("--commit", action="store_true", help="commit planning.json and push it, a few minutes after a change")
    c.add_argument("--sync-minutes", type=float, default=30, help="read what's new this often. 0: only with the Sync button")
    a = p.parse_args()
    space.local()              # without a content folder, it says what to do

    if a.cmd == "serve":
        import uvicorn
        if not (settings.APP / "web/dist").exists():
            sys.exit("The interface isn't built yet. Use run.sh, which builds it")
        if a.commit:
            os.environ["DESK_COMMIT"] = "1"
        os.environ["DESK_SYNC_MINUTES"] = str(a.sync_minutes)
        if not a.no_open:
            threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{a.port}"]).start()
        uvicorn.run("desk.api:app", host="127.0.0.1", port=a.port, log_level="warning", timeout_graceful_shutdown=3)
        return
    if a.cmd == "agents":
        for f in scan.add_agents():
            print(f"{f}/AGENTS.md")
        return
    db.migrate()
    try:
        code = 0
        if a.cmd == "sync":
            r = sync.run(a.force, a.offline or space.current().offline)
            print(sync.message(r))
            if a.push and not space.current().offline:
                n, error = push.push()
                print(f"{A.count(n, 'issue')} updated on GitHub" + (f". {error}" if error else ""))
            with db.session() as s:
                report(s, a.all)
            code = 2 if r["error"] else 0
        elif a.cmd == "check":
            with db.session() as s:
                code = 1 if report(s, a.all) else 0
        elif a.cmd == "push":
            if space.current().offline:
                raise A.Problem("GitHub isn't set up, or is switched off for this run")
            n, error = push.push()
            print(f"{A.count(n, 'issue')} updated on GitHub" + (f". {error}" if error else ""))
            code = 2 if error else 0
        elif a.cmd == "list":
            with db.session() as s:
                for i in sorted(A.live(s), key=lambda i: (i.post_priority or 9, i.key)):
                    if (a.written and A.GROUP_OF[i.kind] != "written") or (a.unlinked and i.issues):
                        continue
                    print(f"{i.number or 0:4} {i.audience or '-':5} {LEVEL_NAMES.get(i.post_priority, '-'):12} {i.platform:9} {i.status:9} {i.key}  {' '.join(f'#{x.issue_number}' for x in i.issues)}")
        else:
            with db.session() as s:
                planning.load(s)
                if a.cmd == "split":
                    folders = versions.older(s)
                    for f in folders:
                        print(f)
                        for old, new in [] if a.dry_run else versions.split(s, f):
                            print(f"  {old} -> {new}")
                    print(A.count(len(folders), "folder"))
                    if a.dry_run:
                        sys.exit(0)
                elif a.cmd == "link":
                    i = find(s, a.post)
                    A.link_issues(s, i, a.issues)
                    print(f"{i.key}: {' '.join(f'#{n}' for n in a.issues)}")
                elif a.cmd == "set":
                    i = find(s, a.post)
                    changes = {k: v for k, v in (("status", a.status), ("url", a.url), ("audience", a.audience), ("notes", a.notes), ("scheduled_on", a.date), ("scheduled_time", a.time)) if v is not None}
                    if a.add_note:
                        changes["notes"] = "\n".join(x for x in (changes.get("notes", i.notes), a.add_note) if x)
                    if changes:
                        A.update_items(s, [i.id], changes)
                    if a.priority:
                        A.set_priority(s, "items", [i.id], "post", a.priority)
                    print(f"{i.key}: {i.status}, {LEVEL_NAMES.get(i.post_priority, 'no priority')}" + (f", {i.url}" if i.url else "") + (f", {i.scheduled_on} {i.scheduled_time or ''}".rstrip() if i.scheduled_on else ""))
                elif a.cmd == "blast":
                    ids = [find(s, x).id for x in a.posts]
                    b = s.scalar(select(Blast).where(Blast.name == a.name))
                    if b:
                        A.set_blast_items(s, b, ids)
                        b.description, b.audience, b.project = a.description or b.description, a.audience or b.audience, a.project or b.project
                        if a.priority:
                            A.set_priority(s, "blasts", [b.id], "post", a.priority)
                    else:
                        b = A.add_blast(s, a.name, a.description, ids, a.audience, a.project, a.priority)
                    print(f"{b.name}: {A.count(len(ids), 'post')}")
                planning.save(s)
        sys.exit(code)
    except A.Problem as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
