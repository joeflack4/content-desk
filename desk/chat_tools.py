"""The tools that Content Desk itself gives Claude in the chat, over MCP (JSON-RPC in a POST).

A post's text changes here through the same code as in the editor, so a text for one platform can't replace another's.
GitHub can only be read, and only the repos of the owner of the content repo.
"""
from __future__ import annotations

import json
import re
import subprocess

from . import actions as A
from . import db, versions
from .models import Issue, Item
from .space import local

HERE = local()
OWNER = HERE.repo.split("/")[0]
WORD, NUMBER = {"type": "string"}, {"type": "integer"}


def tool(name: str, about: str, needs: dict, may: dict | None = None) -> dict:
    return {"name": name, "description": about, "inputSchema": {"type": "object", "properties": {**needs, **(may or {})}, "required": list(needs), "additionalProperties": False}}


LIST = [
    tool("read_post", "The text of one post as it is now, with the hash that save_post needs, and which posts share it.", {"post": NUMBER}),
    tool("save_post", "Replaces the whole text of one post, for its platform only: if another platform shares the text, this post gets its own and the other keeps the old one. The only way to change a text in social-posts.md.",
         {"post": NUMBER, "body": WORD, "hash": {**WORD, "description": "From read_post, or from the <desk> block"}},
         {"subject": {**WORD, "description": "For articles and videos. Leave it out to keep it"}, "together": {"type": "boolean", "description": "Also change the posts that share this text"}}),
    tool("add_post", "Writes a text for another platform, beside an existing post. It joins the same blasts and issues.",
         {"from_post": NUMBER, "platform": {"type": "string", "enum": ["medium", "linkedin", "x", "bluesky"]}, "body": WORD}, {"subject": {**WORD, "description": "Needed for medium"}}),
    tool("read_issue", f"A GitHub issue of {OWNER}'s, with its comments. Read only.", {"number": NUMBER}, {"repo": {**WORD, "description": "Only the repo's name. The content repo if left out"}}),
    tool("read_pull_request", f"A GitHub pull request of {OWNER}'s: description, comments, changed files. Read only.", {"number": NUMBER, "repo": {**WORD, "description": "Only the repo's name"}},
         {"diff": {"type": "boolean", "description": "Also the changed lines"}}),
]


def gh(*args: str) -> str:
    if HERE.offline or HERE.example:
        raise A.Problem("GitHub isn't set up, or is switched off for this run")
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=40)
    except FileNotFoundError:
        raise A.Problem("The gh command isn't installed") from None
    except subprocess.TimeoutExpired:
        raise A.Problem("GitHub didn't answer in time") from None
    if r.returncode:
        raise A.Problem(f"GitHub: {r.stderr.strip()[-300:]}")
    return r.stdout


def where(a: dict) -> list[str]:
    repo = str(a.get("repo") or HERE.repo.partition("/")[2]).removeprefix(f"{OWNER}/")
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", repo):
        raise A.Problem(f"Give only the name of one of {OWNER}'s repos")
    return [str(int(a["number"])), "--repo", f"{OWNER}/{repo}"]


def post(turn, s, id_) -> Item:
    i = A.pick(s, Item, [int(id_)])[0]
    if i.folder not in turn.folders:
        raise A.Problem("That post isn't in this blast's folders")
    return i


def run(turn, name: str, a: dict) -> str:
    if name == "read_post":
        with db.session() as s:
            t = A.get_text(s, post(turn, s, a["post"]))
        return json.dumps({k: t[k] for k in ("id", "has_subject", "subject", "body", "notes", "hash", "shared_with")}, ensure_ascii=False)
    if name == "save_post":
        def save(s):
            i = post(turn, s, a["post"])
            old = A.get_text(s, i)
            new = A.save_text(s, i, a["subject"] if a.get("subject") is not None else old["subject"], a["body"], a["hash"], bool(a.get("together")))
            whole = lambda t: "\n\n".join(x for x in (t["subject"], t["body"]) if x)
            return i.id, whole(old), whole(new)
        id_ = turn.by_tool(save)
        with db.session() as s:
            return f"Saved. Its hash is now {A.get_text(s, s.get(Item, id_))['hash']}"
    if name == "add_post":
        id_ = turn.by_tool(lambda s: (versions.add(s, post(turn, s, a["from_post"]), a["platform"], a.get("subject") or "", a["body"]).id, "", a["body"]))
        turn.posts.add(id_)
        return f"Saved as post {id_}"
    if name == "read_issue":
        if (HERE.offline or HERE.example) and not a.get("repo"):
            with db.session() as s:
                n = s.get(Issue, int(a["number"]))
                return f"#{n.number} {n.title} ({n.state})\n\n{n.body}" if n else "There's no such issue"
        return gh("issue", "view", *where(a), "--json", "number,title,state,labels,body,comments,url")[:60000]
    if name == "read_pull_request":
        out = gh("pr", "view", *where(a), "--json", "number,title,state,body,comments,files,url,mergedAt")[:60000]
        return out + ("\n\n" + gh("pr", "diff", *where(a))[:60000] if a.get("diff") else "")
    raise A.Problem(f"There's no tool named {name}")


def answer(turn, m: dict) -> dict | None:
    """One JSON-RPC message. None: a notification, which gets no answer."""
    if "id" not in m:
        return None
    method, given = m.get("method"), m.get("params") or {}
    ok = lambda result: {"jsonrpc": "2.0", "id": m["id"], "result": result}
    if method == "initialize":
        return ok({"protocolVersion": given.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "content-desk", "version": "1"}})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": LIST})
    if method == "tools/call":
        try:
            text, bad = run(turn, given.get("name", ""), given.get("arguments") or {}), False
        except A.Problem as e:
            text, bad = str(e), True
        except (KeyError, TypeError, ValueError) as e:
            text, bad = f"Something is missing or wrong in the call: {e!r}", True
        return ok({"content": [{"type": "text", "text": text}], "isError": bad})
    return {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": f"Unknown method {method}"}}
