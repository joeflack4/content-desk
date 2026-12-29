import json
import subprocess

import pytest
from conftest import PLAN, POSTS, REPO, ROOT, write

from desk import actions as A
from desk import backup, chat, chat_tools, db, planning, sync
from test_desk import ART, B, LI, client, state

FILE = "content-desk/planning.json"
pytestmark = pytest.mark.disk_only       # test_provider.py is the same for the web


def git(*a, at=REPO):
    return subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def pushed(gh, monkeypatch):
    """The content folder with a GitHub copy, and another agent's checkout of it."""
    subprocess.run(["rm", "-rf", str(ROOT / "origin"), str(ROOT / "other")], check=True)
    sync.run()
    git("branch", "-M", "main")
    git("add", "-A")
    git("commit", "-qm", "start")
    git("init", "-q", "--bare", "-b", "main", str(ROOT / "origin"))
    git("remote", "add", "origin", str(ROOT / "origin"))
    git("push", "-q", "-u", "origin", "main")
    git("clone", "-q", str(ROOT / "origin"), str(ROOT / "other"))
    return ROOT / "other"


def choose(key, level):
    with db.session() as s:
        A.set_priority(s, "items", [state()[0][key]["id"]], "post", level)
        planning.save(s)


def on_github():
    return json.loads(git("show", f"main:{FILE}", at=ROOT / "origin"))["items"]


def other_agent(other, key, level, also=None):
    git("pull", "-q", at=other)
    p = other / FILE
    d = json.loads(p.read_text())
    d["items"][key] = {"post_priority": level, "post_priority_from": "you"}
    p.write_text(json.dumps(d))
    if also:
        (other / also).write_text("new")
    git("add", "-A", at=other)
    git("commit", "-qm", "theirs", at=other)
    git("push", "-q", at=other)


def test_commits_only_its_own_file(pushed):
    assert backup.save() is False                       # nothing to do
    choose(LI, 1)
    write("posts/a/notes.md", "someone's work")
    write("posts/b/blog-post.md", "# Changed\n\nStaged by another agent\n")
    git("add", "posts/b/blog-post.md")
    assert backup.save() is True
    assert on_github()[LI]["post_priority"] == 1
    assert git("show", "--name-only", "--format=%an", "HEAD").split("\n")[:3] == ["Sam Doe", "", FILE]
    assert git("status", "--porcelain").splitlines() == ["M  posts/b/blog-post.md", "?? posts/a/notes.md"]
    assert backup.save() is False


@pytest.mark.important
def test_merges_with_what_others_changed(pushed):
    other_agent(pushed, ART, 6, also="posts/new.md")
    choose(LI, 1)
    choose(B, 3)
    assert backup.save() is True
    items = state()[0]
    assert [items[k]["post_priority"] for k in (LI, B, ART)] == [1, 3, 6]
    assert [on_github()[k]["post_priority"] for k in (LI, B, ART)] == [1, 3, 6]
    assert (REPO / "posts/new.md").exists() and git("status", "--porcelain") == ""


def test_the_choice_in_the_app_wins(pushed):
    other_agent(pushed, LI, 6)
    choose(LI, 1)
    backup.save()
    assert on_github()[LI]["post_priority"] == 1 == state()[0][LI]["post_priority"]


@pytest.mark.important
def test_takes_the_commit_back_when_the_push_fails(pushed):
    choose(LI, 1)
    head = git("rev-parse", "HEAD")
    hook = ROOT / "origin/hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(backup.Later):
        backup.save()
    assert git("rev-parse", "HEAD") == head and git("status", "--porcelain").strip() == f"M {FILE}"
    hook.unlink()
    assert backup.save() is True and on_github()[LI]["post_priority"] == 1


def test_waits_when_the_checkout_is_busy(pushed):
    choose(LI, 1)
    text = PLAN.read_text()
    git("switch", "-qc", "work")
    with pytest.raises(backup.Later, match="main branch"):
        backup.save()
    git("switch", "-q", "main")
    write("posts/a/x.md", "x")
    git("add", "posts/a/x.md")
    git("commit", "-qm", "not pushed", "--", "posts/a/x.md")
    with pytest.raises(backup.Later, match="aren't on GitHub"):
        backup.save()
    git("reset", "-q", "--soft", "HEAD~1")
    git("reset", "-q")
    other_agent(pushed, ART, 6, also="posts/a/x.md")    # their new file is in the way of ours
    with pytest.raises(backup.Later):
        backup.save()
    assert PLAN.read_text() == text and (REPO / "posts/a/x.md").read_text() == "x"
    (REPO / "posts/a/x.md").unlink()
    assert backup.save() is True and on_github()[ART]["post_priority"] == 6


# ---------- the button that commits a blast's texts ----------
def press(paths, key=LI):
    with client() as c:
        i = state()[0][key]["id"]
        seen = c.get(f"/api/items/{i}/uncommitted").json()
        r = c.post(f"/api/items/{i}/commit", json={"paths": paths})
    return seen, r


def test_the_button_commits_only_the_chosen_files(pushed):
    write("posts/a/social-posts.md", POSTS.replace("feature A", "feature AA"))
    write("posts/a/pic.png", "not really")
    write("posts/a/half done.md", "someone's work")
    write("posts/b/blog-post.md", "# Staged by another agent\n")
    git("add", "posts/b/blog-post.md")
    seen, r = press(["posts/a/social-posts.md"])
    assert seen["pushes"] and sorted((f["path"], f["kind"], f["text"]) for f in seen["files"]) == [
        ("posts/a/half done.md", "new", True), ("posts/a/pic.png", "new", False), ("posts/a/social-posts.md", "changed", True)]
    assert r.status_code == 200 and r.json()["message"] == "Committed and pushed 1 file"
    assert "feature AA" in git("show", "main:posts/a/social-posts.md", at=ROOT / "origin")
    assert git("show", "--name-only", "--format=%an|%s", "HEAD").splitlines() == ["Sam Doe|posts/a: social-posts.md", "", "posts/a/social-posts.md"]
    assert set(git("status", "--porcelain", "posts").splitlines()) == {"M  posts/b/blog-post.md", '?? "posts/a/half done.md"', "?? posts/a/pic.png"}


def test_a_deleted_file_can_be_committed_and_other_folders_cannot(pushed):
    write("posts/b/blog-post.md", "# Changed\n")
    (REPO / ART).unlink()
    seen, r = press(["posts/b/blog-post.md"])
    assert [f["kind"] for f in seen["files"]] == ["deleted"] and r.status_code == 409
    assert press([ART, "../../etc/passwd"])[1].status_code == 409 and press([])[1].status_code == 409
    assert press([ART])[1].status_code == 200
    assert ART not in git("ls-tree", "-r", "--name-only", "main", at=ROOT / "origin").splitlines()


@pytest.mark.important
def test_takes_over_what_is_new_on_github_but_never_over_a_changed_text(pushed):
    new = POSTS.replace("feature A", "feature AA")
    write("posts/a/social-posts.md", new)
    choose(LI, 1)
    other_agent(pushed, ART, 6, also="posts/new.md")
    assert press(["posts/a/social-posts.md"])[1].status_code == 200
    assert (REPO / "posts/new.md").exists() and state()[0][LI]["post_priority"] == 1 and state()[0][ART]["post_priority"] == 6
    write("posts/a/social-posts.md", new + "\nMine.\n")
    other_agent(pushed, ART, 5, also="posts/a/social-posts.md")
    head, before = git("rev-parse", "HEAD"), PLAN.read_text()
    r = press(["posts/a/social-posts.md"])[1]
    assert r.status_code == 409 and r.json()["detail"].startswith("posts/a/social-posts.md was also changed on GitHub")
    assert (REPO / "posts/a/social-posts.md").read_text() == new + "\nMine.\n" and git("rev-parse", "HEAD") == head and PLAN.read_text() == before


def test_the_button_takes_its_commit_back_when_the_push_fails(pushed):
    write(ART, "# Changed\n\nText.\n")
    head = git("rev-parse", "HEAD")
    hook = ROOT / "origin/hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    assert press([ART])[1].status_code == 409
    assert git("rev-parse", "HEAD") == head and git("status", "--porcelain", ART).strip() == f"M {ART}" and (REPO / ART).read_text() == "# Changed\n\nText.\n"


def test_without_a_github_copy_it_only_commits(pushed):
    git("remote", "remove", "origin")
    write(ART, "# Changed\n\nText.\n")
    seen, r = press([ART])
    assert not seen["pushes"] and r.json()["message"] == "Committed 1 file" and git("status", "--porcelain", ART) == ""


def test_the_chat_cannot_commit(pushed, monkeypatch):
    assert not any("commit" in t["name"] for t in chat_tools.LIST) and not any("commit" in t for t in chat.TOOLS)
    write(ART, "# Changed\n")
    monkeypatch.setattr(chat, "LIVE", type("Busy", (), {"settle": lambda s: None, "look_again": lambda s: None, "stop": lambda s, why="": None})())
    r = press([ART])[1]
    assert r.status_code == 409 and "answer is finished" in r.json()["detail"]


def test_a_removed_blast_stays_removed():
    b = lambda *names: {"blasts": [{"slug": n, "name": n} for n in names]}
    assert [x["slug"] for x in backup.merge(b("one", "two"), b("two"), b("one", "two", "three"))["blasts"]] == ["two", "three"]


def test_two_sides_keep_the_highest_id():
    side = lambda n, key: {"last_id": {"item": n, "blast": 1}, "items": {key: {"id": n}}, "ideas": {}, "blasts": [], "links": []}
    out = backup.merge({"items": {}}, side(5, "a"), side(7, "b"))
    assert out["last_id"] == {"item": 7, "blast": 1} and set(out["items"]) == {"a", "b"}
