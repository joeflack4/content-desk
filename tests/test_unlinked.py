import json

from conftest import write
from fastapi.testclient import TestClient

from desk import backup, db, planning, sync
from desk.api import app
from desk.models import File, Settled


def client():
    return TestClient(app, base_url="http://127.0.0.1", headers={"Content-Type": "application/json"})


def cover(c):
    return c.get("/api/data").json()["coverage"]


def paths(d):
    return [f["path"] for f in d["unclaimed_files"]]


def settle(c, how, *entries, issue=None):
    return c.post("/api/unlinked", json={"entries": entries, "how": how, "issue": issue})


def test_folders_that_start_with_a_dot_are_never_read(gh):
    sync.run()
    write(".agents/skills/one/SKILL.md", "x")
    write("posts/a/.draft/notes.md", "x")
    write(".hidden.md", "x")
    write("loose/note.md", "x")
    with db.session() as s:                          # what an older version had read
        s.add(File(path=".agents/skills/one/SKILL.md", folder="", size=1, mtime=1, claimed=False))
    sync.run()
    with client() as c:
        assert paths(cover(c)) == ["loose/note.md"]
    with db.session() as s:
        assert not [f.path for f in s.query(File) if "/." in f"/{f.path}"]


def test_hiding_and_showing_again(gh):
    write("loose/a.md", "x")
    write("loose/b.md", "x")
    write("posts/a/content.yml", "issues: [99]\n")
    sync.run()
    with client() as c:
        before = cover(c)
        post = next(i for i in c.get("/api/data").json()["items"] if i["id"] == before["unlinked_items"][0])
        wrong = before["unknown_issues"][0]
        r = settle(c, "hide", ("file", "loose/a.md"), ("post", post["key"]), ("link", f"{wrong['key']} #99")).json()
        d = r["data"]["coverage"]
        assert paths(d) == ["loose/b.md"] and d["unlinked_items"] == [] and wrong not in d["unknown_issues"]
        assert len(d["unknown_issues"]) == len(before["unknown_issues"]) - 1
        assert {(x["kind"], x["title"]) for x in d["settled"]} == {("file", "loose/a.md"), ("post", post["title"]), ("link", f"{wrong['key']} #99")}
        # It lasts: after a sync, and in a new database.
        db._engine.dispose()
        db._engine = None
        for f in db.DATA.glob("content.db*"):
            f.unlink()
        db.migrate()
        sync.run(force=True)
        now = cover(c)
        assert paths(now) == ["loose/b.md"] and now["unlinked_items"] == []
        settle(c, "open", ("file", "loose/a.md"))
        assert paths(cover(c)) == ["loose/a.md", "loose/b.md"]
        c.post("/api/undo", json={"undo": settle(c, "hide", ("file", "loose/b.md")).json()["undo"]})
        assert paths(cover(c)) == ["loose/a.md", "loose/b.md"]


def test_a_hidden_folder_hides_what_comes_later_but_not_its_neighbours(gh):
    write("loose/a.md", "x")
    write("loose/deeper/b.md", "x")
    write("loose-too/c.md", "x")
    sync.run()
    with client() as c:
        settle(c, "hide", ("folder", "loose"))
        write("loose/later.md", "x")
        sync.run()
        d = cover(c)
        assert paths(d) == ["loose-too/c.md", "loose/deeper/b.md"]
        assert [(x["key"], x["count"]) for x in d["settled"]] == [("loose", 2)]


def test_linking_files_to_an_issue(gh):
    write("loose/a.md", "x")
    write("loose/b.md", "x")
    sync.run()
    with client() as c:
        d = settle(c, "link", ("folder", "loose"), issue=1).json()["data"]
        assert paths(d["coverage"]) == [] and next(i for i in d["issues"] if i["number"] == 1)["files"] == ["loose/a.md", "loose/b.md"]
        d = settle(c, "link", ("file", "loose/b.md"), issue=2).json()["data"]      # a file's own link counts before its folder's
        assert {i["number"]: i["files"] for i in d["issues"]} == {1: ["loose/a.md"], 2: ["loose/b.md"]}
        assert settle(c, "link", ("file", "loose/a.md"), issue=77).status_code == 400
        assert settle(c, "link", ("post", "x"), issue=1).status_code == 400
        assert settle(c, "hide", ("else", "x")).status_code == 400 and settle(c, "hide").status_code == 400
    assert json.loads(planning.PATH.read_text())["unlinked"] == [["file", "loose/b.md", 2], ["folder", "loose", 1]]


def test_a_hidden_post_that_gets_an_issue_isnt_hidden_any_more(gh):
    sync.run()
    with client() as c:
        id_ = cover(c)["unlinked_items"][0]
        key = next(i["key"] for i in c.get("/api/data").json()["items"] if i["id"] == id_)
        settle(c, "hide", ("post", key))
        c.put(f"/api/items/{id_}/issues", json={"issues": [1]})
        c.put(f"/api/items/{id_}/issues", json={"issues": []})
        assert cover(c)["unlinked_items"] == [id_]
    with db.session() as s:
        assert not s.query(Settled).count()


def test_two_computers_can_both_hide():
    side = lambda *rows: {"items": {}, "ideas": {}, "blasts": [], "links": [], "unlinked": list(rows)}
    out = backup.merge(side(["file", "old"]), side(["file", "a"]), side(["file", "old"], ["file", "b", 3]))
    assert sorted(out["unlinked"]) == [["file", "a"], ["file", "b", 3]]
