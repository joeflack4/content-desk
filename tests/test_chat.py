"""The chat, with a made-up Claude (fake_claude.py) that does what the question says."""
import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from conftest import ARTICLE, POSTS, REPO, ROOT, write
from test_desk import ART, B, BS, LI, X, client, state

from desk import chat, chat_tools, sync
from desk.api import app
from desk.chat import DATA

SOCIAL = "posts/a/social-posts.md"

pytestmark = pytest.mark.disk_only


@pytest.fixture
def fake(gh, monkeypatch):
    home = ROOT / "fake"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir()
    shutil.copy(Path(__file__).parent / "fake_claude.py", home / "claude")
    (home / "claude").chmod(0o755)
    monkeypatch.setenv("DESK_CLAUDE", str(home / "claude"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "costs-money")
    sync.run()
    yield home
    if chat.LIVE:
        chat.LIVE.stop()
        finish()


def finish():
    turn = chat.LIVE
    if turn:
        turn.thread.join(10)
        assert not turn.thread.is_alive()


def ids():
    return {k: v["id"] for k, v in state()[0].items()}


def ask(c, item, *steps, blast=None, wait=True):
    r = c.post("/api/chat", json={"item": item, "blast": blast, "text": "\n".join(json.dumps(x) for x in steps)})
    assert r.status_code == 200, r.text
    if wait:
        finish()
    return c.get("/api/chat", params={"item": item, **({"blast": blast} if blast else {})}).json()


def calls(home):
    return [json.loads(x) for x in (home / "calls.jsonl").read_text().splitlines()]


def until(true):
    end = time.time() + 10
    while not true():
        assert time.time() < end
        time.sleep(0.02)


def text(c, i):
    return c.get(f"/api/items/{i}/text").json()


def test_a_change_shows_up_without_a_sync_and_can_be_undone(fake, gh):
    i, before = ids(), len(gh.calls)
    with client() as c:
        old = state()[0][ART]
        m = ask(c, i[ART], ["say", "On it."], ["edit", ART, "Body text.", "Better text."], ["say", "Done."])["messages"]
        assert [x["role"] for x in m] == ["user", "assistant"] and not m[1]["running"] and m[1]["error"] is None
        assert [(p["type"], p["text"].strip()) for p in m[1]["parts"]] == [("text", "On it."), ("step", f"Changing {ART}"), ("text", "Done.")]
        change = m[1]["changes"][0]
        assert change["path"] == ART and not change["created"]
        assert [[op, t] for op, t in change["diff"][0] if op != "same"] == [["del", "Body"], ["add", "Better"]]
        assert "Better text." in state()[0][ART]["text"] and "Better text." in text(c, i[ART])["body"]
        assert state()[0][ART]["text"] != old["text"] and len(gh.calls) == before          # GitHub wasn't asked
        key = chat.load("folder-posts-a-" + chat.T.digest("posts/a")[:6])["key"]
        r = c.post("/api/chat/undo", json={"key": key, "change": change["id"]})
        assert r.status_code == 200 and r.json()["messages"][1]["changes"][0]["undone"]
        assert (REPO / ART).read_text() == ARTICLE and "Body text." in state()[0][ART]["text"]
        c.post("/api/chat/undo", json={"key": key, "change": change["id"]})                 # and again: redone
        assert "Better text." in (REPO / ART).read_text()
        write(ART, "# Something else\n\nBy somebody else.\n")
        assert c.post("/api/chat/undo", json={"key": key, "change": change["id"]}).status_code == 409
        assert "somebody else" in (REPO / ART).read_text()


def test_unsaved_text_in_the_editor_is_never_lost(fake):
    """Sam has typed something, and Claude changes the same file: that save is refused, not merged or dropped."""
    i = ids()
    with client() as c:
        t = text(c, i[ART])
        ask(c, i[ART], ["edit", ART, "Body text.", "Claude's text."])
        r = c.put(f"/api/items/{i[ART]}/text", json={"subject": t["subject"], "body": "Sam's text.", "hash": t["hash"]})
        assert r.status_code == 409 and "Claude's text." in (REPO / ART).read_text()
        r = c.put(f"/api/items/{i[ART]}/text", json={"subject": t["subject"], "body": "Sam's text.", "hash": text(c, i[ART])["hash"]})
        assert r.status_code == 200 and "Sam's text." in (REPO / ART).read_text()


def test_what_sam_saves_meanwhile_is_not_claudes_change(fake):
    i = ids()
    with client() as c:
        ask(c, i[ART], ["edit", ART, "Body text.", "Claude's text."], ["wait", "go"], wait=False)
        until(lambda: chat.LIVE.answer["changes"])
        for k, new in ((LI, "Sam's LinkedIn."), (ART, None)):
            t = text(c, i[k])
            assert c.put(f"/api/items/{i[k]}/text", json={"subject": t["subject"], "body": new or t["body"] + "\n\nSam's line.", "hash": t["hash"]}).status_code == 200
        (fake / "go").touch()
        finish()
        m = c.get("/api/chat", params={"item": i[ART]}).json()["messages"][1]
        assert [x["path"] for x in m["changes"]] == [ART] and "Sam" not in json.dumps(m["changes"])


def test_only_the_blasts_folders_are_read_again(fake, gh):
    i = ids()
    with client() as c:
        b = c.post("/api/blasts", json={"name": "Launch", "items": [i[LI], i[ART]]}).json()["id"]
        before = len(gh.calls)
        write(ART, "# Feature A\n\nNew in a.\n")
        write(B, "# Feature B\n\nNew in b.\n")
        write("posts/a/article.md", "# One more\n\nIt is new.\n")
        d = c.post(f"/api/items/{i[LI]}/refresh?blast={b}", json={}).json()["data"]
        now = {x["key"]: x for x in d["items"]}
        assert now[ART]["text"] == "New in a." and "posts/a/article.md" in now
        assert "New in b." not in now[B]["text"] and len(gh.calls) == before
    assert sync.run()["files"]["read"] == 1                                                  # the other one is still to be read


def test_a_blast_in_several_folders(fake):
    i = ids()
    with client() as c:
        b = c.post("/api/blasts", json={"name": "Launch", "items": [i[B], i[LI], i[ART]]}).json()["id"]
        other = c.post("/api/blasts", json={"name": "Second", "items": [i[LI]]}).json()["id"]
        v = ask(c, i[LI], ["say", "Hi"], blast=b)
        assert (v["key"], v["blast"], v["folders"]) == ("blast-launch", b, ["posts/a", "posts/b"])
        assert c.get("/api/chat", params={"item": i[B]}).json()["messages"] == v["messages"]          # one chat for the whole blast
        assert c.get("/api/chat", params={"item": i[LI], "blast": other}).json()["messages"] == []
        assert c.get("/api/chat", params={"item": i[X]}).json()["blast"] is None                       # in no blast: about its folder
        ask(c, i[B], ["say", "Again"])
        first, second = calls(fake)
        assert first["cwd"] == second["cwd"] == str(REPO / "posts/a")
        assert "--resume" not in first["args"] and second["args"][second["args"].index("--resume") + 1] == "s-1"
        assert "as saved (hash" in first["prompt"] and "Idea 1" in first["prompt"]
        assert "Idea 1" not in second["prompt"] and "Text B is long" in second["prompt"]               # only what's new
        c.post("/api/chat/new", json={"key": "blast-launch"})
        assert c.get("/api/chat", params={"item": i[B]}).json()["messages"] == [] and len(list((DATA / "chats/old").iterdir())) == 1


def test_claude_gets_the_least_it_needs(fake):
    i = ids()
    with client() as c:
        ask(c, i[ART], ["say", "Hi"])
    call = calls(fake)[0]
    a = call["args"]
    assert {"--restricted", "--strict-mcp-config", "--disable-slash-commands"} <= set(a)
    assert a[a.index("--permission-mode") + 1] == "dontAsk" and a[a.index("--tools") + 1] == "Read,Glob,Grep,Edit,Write"
    allowed = a[a.index("--allowedTools") + 1:a.index("--disallowedTools")]
    assert [x for x in allowed if x.startswith("Edit")] == [f"Edit(/{REPO}/posts/a/**/*{x})" for x in (".md", ".txt", ".json")]
    assert not any("Bash" in x or "bypass" in x or x in ("Edit", "Write") for x in a)
    refused = a[a.index("--disallowedTools"):]
    assert any("social-posts.md" in x for x in refused) and {f"Edit(/{REPO}/**/.*)", f"Edit(/{REPO}/**/.*/**)", f"Read(/{DATA}/**)"} <= set(refused)
    assert "ANTHROPIC_API_KEY" not in call["env"]                                            # always the plan, never a key that costs


@pytest.fixture
def served(fake):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", timeout_graceful_shutdown=1))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    until(lambda: server.started)
    import httpx
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
        yield c
    server.should_exit = True
    t.join(5)


def test_a_shared_text_changes_for_one_platform_only(served):
    c, i = served, ids()
    b = c.post("/api/blasts", json={"name": "Launch", "items": [i[X], i[BS]]}).json()["id"]
    c.post("/api/priority", json={"target": "items", "ids": [i[X]], "which": "post", "level": 1})
    h = text(c, i[X])["hash"]
    m = ask(c, i[X], ["tool", "save_post", {"post": i[X], "body": "Only for X.", "hash": h}], ["tool", "add_post", {"from_post": i[X], "platform": "linkedin", "body": "For LinkedIn."}])["messages"][1]
    assert m["error"] is None and sorted(x["path"] for x in m["changes"]) == ["posts/a/content.yml", SOCIAL]
    social = next(x for x in m["changes"] if x["path"] == SOCIAL)
    assert social["posts"] == ["X", "LinkedIn"] and ["add", "For LinkedIn."] in social["diff"][-1] and "Short text for both." not in json.dumps(social["diff"][-1])
    assert text(c, i[X])["body"] == "Only for X." and text(c, i[BS])["body"] == "Short text for both." and "Body text." in text(c, i[ART])["body"]
    new = next(k for k, v in state()[0].items() if v["text"] == "For LinkedIn.")
    assert state()[0][new]["blasts"] == [b]
    changed = (REPO / SOCIAL).read_text()
    for x in reversed(m["changes"]):                                                          # undo puts all of it back, and keeps the decisions
        assert c.post("/api/chat/undo", json={"key": "blast-launch", "change": x["id"]}).status_code == 200
        assert (REPO / SOCIAL).read_text() == (POSTS if x is m["changes"][-1] else changed)      # the text and its line in content.yml go together
    c.post("/api/chat/undo", json={"key": "blast-launch", "change": m["changes"][0]["id"]})
    now = state()[0]
    assert now[X]["id"] == i[X] and now[X]["post_priority"] == 1 and now[X]["blasts"] == [b]


def test_the_tools_have_limits(served):
    c, i = served, ids()
    ask(c, i[ART], ["wait", "go"], wait=False)
    url = f"/api/chat/tools/{chat.LIVE.pass_}"

    def use(name, **a):
        r = c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}).json()["result"]
        return r["isError"], r["content"][0]["text"]
    assert use("save_post", post=i[B], body="x", hash="y") == (True, "That post isn't in this blast's folders")
    assert use("save_post", post=i[ART], body="x", hash="old")[0] and use("save_post", post=i[ART])[0]
    assert use("read_issue", number=1) == (False, "#1 Idea 1 (open)\n\n")
    assert use("read_issue", number=1, repo="../../evil/x")[1].startswith("Give only the name")
    assert use("delete_everything")[0]
    assert {t["name"] for t in c.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]} == set(chat.TOOLS)
    assert c.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    assert c.post("/api/chat/tools/wrong", json={}).status_code == 403
    (ROOT / "fake/go").touch()
    finish()
    assert c.post(url, json={}).status_code == 403 and (REPO / ART).read_text() == ARTICLE


def test_github_is_only_read_and_only_in_sams_repos(monkeypatch):
    ran = []
    monkeypatch.delenv("DESK_NO_GITHUB", raising=False)
    monkeypatch.setattr(subprocess, "run", lambda a, **k: ran.append(a) or subprocess.CompletedProcess(a, 0, "{}", ""))
    chat_tools.run(None, "read_pull_request", {"number": 5, "repo": "garden", "diff": True})
    chat_tools.run(None, "read_issue", {"number": "7"})
    assert [a[:6] for a in ran] == [["gh", "pr", "view", "5", "--repo", "sam/garden"], ["gh", "pr", "diff", "5", "--repo", "sam/garden"], ["gh", "issue", "view", "7", "--repo", "sam/content"]]


def test_the_answer_arrives_while_it_is_written(served, fake):
    c, i = served, ids()
    v = ask(c, i[ART], ["say", "One two three"], ["wait", "go"], ["say", "four"], wait=False)
    got = []
    with c.stream("GET", f"/api/chat/{v['key']}/live") as r:
        for row in r.iter_lines():
            if row.startswith("data: {\"id"):
                got.append(json.loads(row[6:]))
                if "three" in json.dumps(got[-1]):
                    (fake / "go").touch()
            if row == "event: end":
                break
    assert got[0]["running"] and not got[-1]["running"] and "four" in got[-1]["parts"][-1]["text"]
    with c.stream("GET", f"/api/chat/{v['key']}/live") as r:                                  # nothing is running: it ends at once
        assert "event: end" in r.read().decode()


def test_one_at_a_time_and_stop(fake):
    i = ids()
    with client() as c:
        v = ask(c, i[ART], ["edit", ART, "Body text.", "Half done."], ["wait", "never"], wait=False)
        until(lambda: chat.LIVE.answer["changes"])
        assert c.post("/api/chat", json={"item": i[B], "text": "Me too"}).status_code == 409
        assert c.post("/api/chat/new", json={"key": v["key"]}).status_code == 409
        assert c.post("/api/chat/stop", json={"key": v["key"]}).status_code == 200
        finish()
        m = c.get("/api/chat", params={"item": i[ART]}).json()["messages"][1]
        assert m["error"] == "Stopped." and not m["running"] and len(m["changes"]) == 1       # what it did is still shown


def test_when_claude_fails(fake, monkeypatch):
    i = ids()
    with client() as c:
        m = ask(c, i[ART], ["fail", "Not logged in · Please run /login"])["messages"][-1]
        assert "isn't signed in" in m["error"]
        m = ask(c, i[ART], ["fail", "You've hit your session limit · resets 3pm"])["messages"][-1]
        assert m["error"].startswith("You've hit your session limit")
        (fake / "forgotten").touch()                                                          # Claude's record is gone: it starts over, with the briefing
        m = ask(c, i[ART], ["say", "Hello"])["messages"][-1]
        assert m["error"] is None and "as saved (hash" in calls(fake)[-1]["prompt"]
        monkeypatch.setenv("DESK_CLAUDE", "")
        monkeypatch.setattr(chat, "installed", lambda: [])
        assert c.get("/api/chat", params={"item": i[ART]}).json()["problem"].startswith("Claude Code isn't installed")
        assert c.post("/api/chat", json={"item": i[ART], "text": "Hi"}).status_code == 400


def test_files_that_changed_since_the_last_sync_are_read_first(fake):
    i = ids()
    write(SOCIAL, POSTS.replace("## LinkedIn", "## Something new\n\nNew text.\n\n## LinkedIn (long)").replace("Short text for both.", "Newer text."))
    with client() as c:
        assert ask(c, i[X], ["say", "Hi"])["messages"][1]["error"] is None
        assert "Newer text." in calls(fake)[0]["prompt"] and "Short text for both." not in calls(fake)[0]["prompt"]
        write(SOCIAL, "# Social posts\n")
        assert c.post("/api/chat", json={"item": i[X], "text": "Hi"}).status_code == 409


def test_the_newest_claude_that_has_the_limits_is_used(tmp_path, monkeypatch):
    """What went wrong: at login the PATH starts with an old one, which doesn't know --restricted."""
    def install(name, number, flags):
        (tmp_path / name).mkdir(exist_ok=True)
        p = tmp_path / name / "claude"
        p.write_text(f'#!/bin/sh\n[ "$1" = --version ] && echo "{number} (Claude Code)" || echo "{flags}"\n')
        p.chmod(0o755)
        return str(p)
    limits = "--restricted --permission-prompts --strict-mcp-config"
    monkeypatch.delenv("DESK_CLAUDE", raising=False)
    old, a, b = install("old", "2.1.170", "--strict-mcp-config"), install("a", "2.1.99", limits), install("b", "2.1.341", limits)
    monkeypatch.setattr(chat, "installed", lambda: [old, a, b])
    assert chat.program() == b and chat.problem() is None
    monkeypatch.setattr(chat, "installed", lambda: [old])
    assert chat.program() is None and "too old" in chat.problem()


def test_a_file_that_would_break_the_sync_is_put_back(fake):
    good = '{"title": "V", "format": "wide"}'
    write("videos/v/video.json", good)
    sync.run()
    i = ids()
    with client() as c:
        m = ask(c, i["videos/v"], ["write", "videos/v/video.json", '{"title": '])["messages"][1]
    assert m["changes"] == [] and "put back" in m["notes"][0] and (REPO / "videos/v/video.json").read_text() == good


def test_a_restart_halfway_is_said(fake):
    i = ids()
    with client() as c:
        v = ask(c, i[ART], ["say", "Hi"])
        path = DATA / "chats" / f"{v['key']}.json"
        d = json.loads(path.read_text())
        d["messages"][1]["running"] = True
        path.write_text(json.dumps(d))
        assert "restarted" in c.get("/api/chat", params={"item": i[ART]}).json()["messages"][1]["error"]


def test_other_pages_cannot_use_the_chat(fake):
    i = ids()
    with client() as c:
        q = {"item": i[ART], "text": "Hi"}
        assert c.post("/api/chat", json=q, headers={"origin": "https://evil.example"}).status_code == 403
        assert c.post("/api/chat", json=q, headers={"host": "evil.example"}).status_code == 403
        r = c.get("/api/health")
        assert r.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in r.headers["content-security-policy"] and "img-src 'self' data:;" in r.headers["content-security-policy"]
        assert c.post("/api/chat", json=q, headers={"origin": "http://127.0.0.1:3000", "sec-fetch-site": "same-site"}).status_code == 403
        assert c.post("/api/chat", content=json.dumps(q), headers={"content-type": "text/plain"}).status_code == 415
        assert c.post("/api/chat/new", json={"key": "../../planning"}).status_code == 422
    assert not (fake / "calls.jsonl").exists()


def test_every_content_folder_gets_an_agents_file_that_is_not_content(fake):
    from desk import scan
    write("posts/a/AGENTS.md", "Mine.\n")
    assert scan.add_agents() == ["posts/b"] and scan.add_agents() == []
    assert (REPO / "posts/a/AGENTS.md").read_text() == "Mine.\n"
    assert "content-desk/blast-agent.md" in (REPO / "posts/b/AGENTS.md").read_text()
    before = set(state()[0])
    sync.run(force=True)
    assert set(state()[0]) == before and state()[2]["coverage"]["unclaimed_files"] == []


def test_differences_read_well():
    a, b = "One. Two three four five six.", "One, and two three four five six."
    d = chat.words(a, b)
    assert d == [["same", "One"], ["del", ". Two"], ["add", ", and two"], ["same", " three four five six."]]
    for x, y in ((a, b), ("a b c", "a x c"), ("same", "same"), ("gone here", "gone"), ("", "new"), ("x, y, z.", "p, q, z")):
        d = chat.words(x, y)
        assert "".join(t for o, t in d if o != "add") == x and "".join(t for o, t in d if o != "del") == y
