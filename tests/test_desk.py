import json
import subprocess
import sys

import pytest
from conftest import ARTICLE, PLAN, POSTS, REPO, new_database, write
from fastapi.testclient import TestClient

from desk import actions as A
from desk import db, planning, push, settings, space, sync
from desk import text as T
from desk.api import app
from desk.models import Issue, Item

LI = "posts/a/social-posts.md#LinkedIn@linkedin"
X = "posts/a/social-posts.md#X / Bluesky@x"
BS = "posts/a/social-posts.md#X / Bluesky@bluesky"
ART = "posts/a/blog-post.md"
B = "posts/b/blog-post.md"


def state():
    with db.session() as s:
        d = A.data(s)
    return {i["key"]: i for i in d["items"]}, {i["number"]: i for i in d["issues"]}, d


def client():
    return TestClient(app, base_url="http://127.0.0.1")


# ---------- finding ----------
def test_finds_posts_and_seeds_priority_from_the_issue(gh):
    sync.run()
    items, issues, d = state()
    assert set(items) == {LI, X, BS, ART, B}
    assert items[LI]["post_priority"] == 2 and items[LI]["post_priority_from"] == "seed"
    assert items[LI]["project"] == "garden" and items[LI]["labels"] == ["garden"]
    assert items[LI]["gaps"] == ["[article link]"]
    assert items[X]["text"] == "Short text for both."
    assert items[B]["post_priority"] is None
    assert d["coverage"]["unlinked_items"] == [items[B]["id"]]
    assert d["coverage"]["ideas_without_content"] == [2]


def test_only_reads_what_changed(gh):
    assert sync.run()["files"]["read"] == 4
    r = sync.run()
    assert r["files"]["read"] == 0 and r["github"]["changed"] == 0
    assert gh.calls == [None, "2026-12-02T00:00:00Z"]       # the second call asks only for what's new
    write("posts/c/blog-post.md", "# New\n\nText\n")
    gh.add(3, "priority:mid", at="2026-12-03T00:00:00Z")
    r = sync.run()
    assert (r["files"]["read"], r["files"]["folders"], r["files"]["new"], r["github"]["changed"]) == (1, 1, 1, 1)
    assert sync.run(force=True)["files"]["read"] == 5
    assert gh.calls[-1] is None


def test_files_nobody_knows_are_reported(gh):
    write("somewhere/post.md", "hello")
    write("posts/d/notes.md", "hello")
    write("posts/e/report.md", "hello")
    write("posts/e/content.yml", "not_a_post: A report\n")
    write("tools/x.py", "")
    sync.run()
    assert [f["path"] for f in state()[2]["coverage"]["unclaimed_files"]] == ["posts/d/notes.md", "somewhere/post.md"]


def test_unknown_issue_is_reported(gh):
    write("posts/a/content.yml", "issues: [99]\n")
    sync.run()
    assert {x["issue"] for x in state()[2]["coverage"]["unknown_issues"]} == {99}


def test_a_moved_file_keeps_its_decisions_and_a_missing_one_comes_back(gh):
    sync.run()
    with db.session() as s:
        A.set_priority(s, "items", [state()[0][B]["id"]], "post", 1)
    (REPO / "posts/b").rename(REPO / "posts/moved")
    sync.run()
    items = state()[0]
    assert B not in items and items["posts/moved/blog-post.md"]["post_priority"] == 1
    text = (REPO / "posts/moved/blog-post.md").read_text()
    (REPO / "posts/moved/blog-post.md").unlink()
    sync.run()
    assert "posts/moved/blog-post.md" not in state()[0]
    write("posts/moved/blog-post.md", text)
    sync.run()
    assert state()[0]["posts/moved/blog-post.md"]["post_priority"] == 1


def test_github_down_still_reads_files(gh):
    gh.error = "GitHub's rate limit is used up for now"
    r = sync.run()
    assert r["error"] and r["files"]["new"] == 5
    assert "rate limit" in state()[2]["github"]["error"]
    gh.error = None
    sync.run()
    assert state()[2]["github"]["error"] is None and state()[0][LI]["post_priority"] == 2


# ---------- priorities ----------
def test_a_blast_sets_all_its_posts_and_keeps_no_priority_itself(gh):
    sync.run()
    items = state()[0]
    with db.session() as s:
        one = A.add_blast(s, "Feature A", items=[items[LI]["id"], items[ART]["id"]]).id
        two = A.add_blast(s, "Feature B", items=[items[ART]["id"], items[B]["id"]]).id
    with db.session() as s:
        A.set_priority(s, "blasts", [one], "post", 1)
    with db.session() as s:
        _, undo = A.set_priority(s, "blasts", [two], "post", 5)
    now = state()[0]
    assert [now[k]["post_priority"] for k in (LI, ART, B)] == [1, 5, 5]
    assert now[ART]["post_priority_from"] == "blast" and len(now[ART]["blasts"]) == 2
    with db.session() as s:
        A.undo(s, undo)
        A.set_blast_items(s, s.get(A.Blast, one), [items[LI]["id"], items[X]["id"]])
        planning.save(s)
    now, _, d = state()
    assert [now[k]["post_priority"] for k in (LI, ART, B)] == [1, 1, None]
    assert now[X]["post_priority"] == 2                  # joining a blast doesn't change a post's own
    assert all("post_priority" not in b for b in d["blasts"]) and '"post_priority": null' not in PLAN.read_text()


def test_an_older_planning_file_with_blast_priorities_still_loads(gh):
    sync.run()
    d = json.loads(PLAN.read_text())
    d["blasts"] = [{"slug": "a", "name": "A", "description": "", "post_priority": 3, "items": [LI]}]
    PLAN.write_text(json.dumps(d))
    sync.run()
    assert state()[2]["blasts"][0]["name"] == "A" and "post_priority" not in json.loads(PLAN.read_text())["blasts"][0]


@pytest.mark.disk_only
def test_the_migration_keeps_what_is_in_the_blasts(gh):
    sync.run()
    items = state()[0]
    with db.session() as s:
        A.add_blast(s, "A", items=[items[X]["id"], items[LI]["id"]])
    space.local().close()
    run = lambda *a: subprocess.run([sys.executable, "-m", "alembic", *a], cwd=settings.APP, capture_output=True, text=True, check=True)
    run("downgrade", "0001")
    run("upgrade", "head")
    assert state()[2]["blasts"][0]["items"] == [items[X]["id"], items[LI]["id"]]


def test_issue_label_is_the_most_urgent_of_what_is_left_to_post(gh):
    sync.run()
    items = state()[0]
    with db.session() as s:
        A.set_priority(s, "items", [items[LI]["id"]], "post", 1)
    assert state()[1][1]["post_priority"] == 1
    with db.session() as s:
        A.update_items(s, [items[LI]["id"]], {"status": "posted", "url": "https://example.com/1"})
    items, issues, _ = state()
    assert issues[1]["post_priority"] == 2 and items[LI]["posted_at"]


def test_push_sends_once_and_keeps_changes_when_github_refuses(gh):
    sync.run()
    push.push()
    assert [[c["number"] for c in x] for x in gh.sent] == [[1]]      # the seeded post priority of issue 1
    assert gh.sent[0][0]["add"] == ["Lpost-priority:high"]
    ids = [state()[0][k]["id"] for k in (LI, X)]
    gh.error = "GitHub's rate limit is used up for now"
    with db.session() as s:
        message, _ = A.set_priority(s, "items", ids, "creation", 6)
    assert message == "Creation priority low (6): #1"
    assert push.push() == (0, gh.error) and state()[2]["github"]["waiting"] == 1
    sync.run()                                                          # GitHub still says high: ours waits, and wins
    gh.error = None
    sync.run(force=True)
    assert state()[1][1]["creation_priority"] == 6
    assert push.push() == (1, None)
    assert gh.sent[-1] == [{"number": 1, "add": ["Lpriority:low"], "remove": ["Lpriority:high"], "boards": [{"project": "P8", "item": "PI1", "field": "F", "option": "Olow"}]}]
    assert push.push() == (0, None) and state()[2]["github"]["waiting"] == 0


def test_changing_back_sends_nothing(gh):
    sync.run()
    push.push()
    n = len(gh.sent)
    with db.session() as s:
        _, undo = A.set_priority(s, "issues", [2], "creation", 1)
    with db.session() as s:
        A.undo(s, undo)
    push.push()
    assert len(gh.sent) == n


def test_an_idea_without_posts_keeps_its_own_post_priority_for_later(gh):
    sync.run()
    with db.session() as s:
        A.set_priority(s, "issues", [2], "post", 1)
    assert state()[1][2]["post_priority"] == 1
    write("posts/b/content.yml", "issues: [2]\n")
    sync.run()
    assert state()[0][B]["post_priority"] == 1


# ---------- planning.json ----------
@pytest.mark.important
def test_everything_can_be_rebuilt(gh):
    sync.run()
    items = state()[0]
    with db.session() as s:
        b = A.add_blast(s, "Feature A", "About A", [items[X]["id"], items[LI]["id"]])
        A.set_priority(s, "blasts", [b.id], "post", 3)
        A.set_link(s, items[LI]["id"], items[ART]["id"], "promotes", True)
        A.update_items(s, [items[B]["id"]], {"status": "ready"})
        planning.save(s)
    before = PLAN.read_text()
    new_database()
    sync.run()
    assert PLAN.read_text() == before
    items, _, d = state()
    assert items[X]["post_priority"] == 3 and items[B]["status"] == "ready" and items[LI]["links"] == [{"item": items[ART]["id"], "kind": "promotes", "out": True}]
    assert d["blasts"][0]["items"] == [items[X]["id"], items[LI]["id"]]


def decisions():
    return json.loads(PLAN.read_text())


def test_ids_stay_the_same_and_are_never_given_twice(gh):
    sync.run()
    items = state()[0]
    assert sorted(i["number"] for i in items.values()) == [1, 2, 3, 4, 5]
    with client() as c:
        one, two = (c.post("/api/blasts", json={"name": n, "items": [items[B]["id"]]}).json()["id"] for n in "ab")
        numbers = lambda d: {b["name"]: b["number"] for b in d["blasts"]}
        assert numbers(c.get("/api/data").json()) == {"a": 1, "b": 2}
        c.delete(f"/api/blasts/{two}")
        assert numbers(c.post("/api/blasts", json={"name": "c"}).json()["data"]) == {"a": 1, "c": 3}
    before = {k: i["number"] for k, i in state()[0].items()}
    new_database()
    write("posts/0/blog-post.md", "# First in the alphabet\n\nBut the last to come.\n")
    sync.run()
    after = {k: i["number"] for k, i in state()[0].items()}
    assert {k: after[k] for k in before} == before and after["posts/0/blog-post.md"] == 6
    assert [b["number"] for b in state()[2]["blasts"]] == [1, 3] and decisions()["last_id"] == {"item": 6, "blast": 3}


def test_two_things_with_the_same_id_after_a_git_merge(gh):
    sync.run()
    d = decisions()
    d["items"][LI]["id"] = d["items"][B]["id"]
    d["blasts"] = [{"id": 4, "slug": x, "name": x, "description": "", "items": [LI]} for x in "ab"]
    PLAN.write_text(json.dumps(d))
    sync.run()
    items, _, now = state()
    assert items[B]["number"] == d["items"][B]["id"] and items[LI]["number"] == 6        # the one that had it keeps it
    assert [b["number"] for b in now["blasts"]] == [4, 5]


def test_audience_comes_from_the_blast_and_the_folder(gh):
    sync.run()
    items = state()[0]
    with client() as c:
        assert c.patch("/api/items", json={"ids": [items[LI]["id"]], "audience": "everybody"}).status_code == 400
        d = c.post("/api/blasts", json={"name": "A", "items": [items[LI]["id"]], "audience": "devs", "project": "Multiple"}).json()["data"]
        now = {i["key"]: i["audience"] for i in d["items"]}
        assert now[LI] == now[ART] == now[X] == "devs" and now[B] is None          # the rest of the folder, too
        assert (d["blasts"][0]["audience"], d["blasts"][0]["project"]) == ("devs", "Multiple")
        c.patch("/api/items", json={"ids": [items[B]["id"]], "audience": "users"})
        d = c.post("/api/blasts", json={"name": "B", "items": [items[B]["id"]]}).json()["data"]
        assert d["blasts"][1]["audience"] == "users" and d["blasts"][1]["project"] is None
        c.patch(f"/api/blasts/{d['blasts'][1]['id']}", json={"audience": "devs"})
        c.patch(f"/api/blasts/{d['blasts'][0]['id']}", json={"project": ""})
    items, _, d = state()
    assert items[B]["audience"] == "users"                                         # a post keeps its own
    assert [(b.get("audience"), b.get("project")) for b in decisions()["blasts"]] == [("devs", None), ("devs", None)]
    assert decisions()["items"][B]["audience"] == "users"


@pytest.mark.important
def test_a_change_from_git_is_taken_over_not_overwritten(gh):
    sync.run()
    text = PLAN.read_text()
    PLAN.write_text(text.replace('"post_priority": 2, "post_priority_from": "seed"', '"post_priority": 5, "post_priority_from": "you"'))
    assert PLAN.read_text() != text
    with client() as c:
        r = c.post("/api/priority", json={"target": "items", "ids": [state()[0][B]["id"]], "which": "post", "level": 1})
        assert r.status_code == 200
    items = state()[0]
    assert items[LI]["post_priority"] == 5 and items[B]["post_priority"] == 1


# ---------- text ----------
@pytest.mark.important
def test_editing_touches_only_the_post(gh):
    """The first change to a file of the older kind gives each of its posts a file."""
    sync.run()
    with client() as c:
        items = state()[0]
        t = c.get(f"/api/items/{items[X]['id']}/text").json()
        assert t["body"] == "Short text for both." and t["notes"] == "Count again."
        r = c.put(f"/api/items/{items[X]['id']}/text", json={"subject": "", "body": "New text.\n\nTwo lines.", "hash": t["hash"]})
        assert r.status_code == 200
        assert not (REPO / "posts/a/social-posts.md").exists()
        assert (REPO / "posts/a/x.md").read_text() == "New text.\n\nTwo lines.\n" and (REPO / "posts/a/bluesky.md").read_text() == "Short text for both.\n"
        now = {i["id"]: i for i in state()[0].values()}
        assert now[items[BS]["id"]]["text"] == "Short text for both." and now[items[X]["id"]]["notes"] == "Count again."
        assert c.put(f"/api/items/{items[X]['id']}/text", json={"body": "Late", "hash": t["hash"]}).status_code == 409
        a = c.get(f"/api/items/{items[ART]['id']}/text").json()
        assert a["subject"] == "Feature A" and a["body"].startswith("*Made with AI agents.*") and a["body"].endswith("```")
        assert "Draft, not published" in a["notes"] and "Before publishing" in a["notes"]
        r = c.put(f"/api/items/{items[ART]['id']}/text", json={"subject": "A better title", "body": a["body"].replace("Body text.", "Better text."), "hash": a["hash"]})
        assert r.json()["text"]["subject"] == "A better title"
        assert (REPO / ART).read_text() == ARTICLE.replace("# Feature A", "# A better title").replace("Body text.", "Better text.")


@pytest.mark.parametrize("body", ["## Another heading\n\ntext", "```\ncode\n```", "*all of it in italics*", "# Only a heading"])
def test_a_post_can_hold_any_text(gh, body):
    sync.run()
    with client() as c:
        i = state()[0][LI]["id"]
        t = c.get(f"/api/items/{i}/text").json()
        assert c.put(f"/api/items/{i}/text", json={"body": " ", "hash": t["hash"]}).status_code == 400
        assert (REPO / "posts/a/social-posts.md").read_text() == POSTS            # nothing was changed, so nothing was split
        assert c.put(f"/api/items/{i}/text", json={"body": body, "hash": t["hash"]}).json()["text"]["body"] == body
        sync.run(force=True)
        assert c.get(f"/api/items/{i}/text").json()["body"] == body


def test_counting():
    assert T.length("a https://example.com/a/very/long/address/that/goes/on", "x") == 25
    assert T.length("🧵", "x") == 2
    assert T.thread_parts("1. one\n\n2. two\n\n3. three") == ["one", "two", "three"]
    assert T.measure("x" * 281, "x", False)["over_limit"] and not T.measure("x" * 281, "bluesky", False)["over_limit"]


# ---------- links and safety ----------
def test_linking_writes_beside_the_file(gh):
    sync.run()
    with client() as c:
        items = state()[0]
        assert c.put(f"/api/items/{items[B]['id']}/issues", json={"issues": [2]}).status_code == 200
        assert "issues: [2]" in (REPO / "posts/b/content.yml").read_text()
        assert c.put(f"/api/items/{items[LI]['id']}/issues", json={"issues": [2, 1]}).status_code == 200
        assert c.put(f"/api/items/{items[LI]['id']}/issues", json={"issues": [77]}).status_code == 400
    sync.run(force=True)
    now = state()[0]
    assert (now[B]["issues"], now["posts/a/linkedin.md"]["issues"], now[ART]["issues"], now["posts/a/x.md"]["issues"]) == ([2], [2, 1], [1], [1])


def test_platform_change_survives_a_sync(gh):
    sync.run()
    with client() as c:
        items = state()[0]
        assert c.patch("/api/items", json={"ids": [items[LI]["id"]], "platform": "x"}).status_code == 200
        assert c.patch("/api/items", json={"ids": [items[X]["id"]], "platform": "youtube"}).status_code == 400
        assert c.patch("/api/items", json={"ids": [items[BS]["id"]], "platform": "none"}).status_code == 200
    sync.run(force=True)
    now = state()[0]
    assert {k: now[k]["id"] for k in ("posts/a/x.md", "posts/a/x-2.md", "posts/a/post.md")} == {"posts/a/x.md": items[X]["id"], "posts/a/x-2.md": items[LI]["id"], "posts/a/post.md": items[BS]["id"]}


@pytest.mark.important
def test_other_websites_cannot_use_it(gh):
    sync.run()
    with client() as c:
        assert c.get("/api/data", headers={"host": "evil.example"}).status_code == 403
        assert c.post("/api/sync", json={}, headers={"origin": "https://evil.example"}).status_code == 403
        assert c.post("/api/sync", content="{}", headers={"content-type": "text/plain"}).status_code == 415
        assert c.get("/api/file", params={"path": "../../etc/passwd"}).status_code == 404
        assert c.get("/api/file", params={"path": "posts/a/blog-post.md"}).status_code == 404


def test_blasts_and_links_over_the_api(gh):
    sync.run()
    with client() as c:
        items = state()[0]
        ids = [items[LI]["id"], items[X]["id"]]
        b = c.post("/api/blasts", json={"name": "Launch", "items": ids}).json()["id"]
        assert c.put(f"/api/blasts/{b}/items", json={"items": ids[::-1]}).json()["data"]["blasts"][0]["items"] == ids[::-1]
        assert c.patch(f"/api/blasts/{b}", json={"name": "Big launch"}).json()["data"]["blasts"][0]["name"] == "Big launch"
        assert c.post("/api/links", json={"from": ids[0], "to": ids[1], "kind": "promotes"}).status_code == 200
        assert c.request("DELETE", "/api/links", json={"from": ids[0], "to": ids[1], "kind": "promotes"}).status_code == 200
        assert c.delete(f"/api/blasts/{b}").json()["data"]["blasts"] == []
        assert len(state()[0]) == 5


@pytest.mark.disk_only
@pytest.mark.important
def test_migrations_match_the_models(gh):
    r = subprocess.run([sys.executable, "-m", "alembic", "check"], cwd=settings.APP, capture_output=True, text=True)
    assert "No new upgrade operations" in r.stdout + r.stderr


def test_the_app_stays_usable_while_github_is_slow(gh, monkeypatch):
    import threading
    sync.run()
    asked, answer = threading.Event(), threading.Event()

    def slow(since=None):
        asked.set()
        assert answer.wait(10)
        return gh.pull(since)
    monkeypatch.setattr("desk.github.issues", slow)
    t = threading.Thread(target=sync.run)
    t.start()
    assert asked.wait(5)
    with client() as c:                         # a key press while the sync waits
        assert c.post("/api/priority", json={"target": "issues", "ids": [2], "which": "creation", "level": 1}).status_code == 200
    answer.set()
    t.join(10)
    assert state()[1][2]["creation_priority"] == 1 and state()[2]["github"]["waiting"] == 2    # it, and the seeded one


def test_issues_about_the_app_itself_are_not_shown(gh):
    gh.add(3, "content-desk", "setup")
    gh.add(4, "content-desk")
    sync.run()
    _, issues, d = state()
    assert set(issues) == {1, 2} and d["coverage"]["ideas_without_content"] == [2]
    assert "content-desk" not in {x["name"] for x in d["labels"]}
