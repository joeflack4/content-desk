import json
import subprocess

import pytest
from conftest import REPO, ROOT, write

from desk import actions as A
from desk import backup, db, planning, sync
from test_desk import ART, B, LI, state

FILE = "content-desk/planning.json"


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
    text = planning.PATH.read_text()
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
    assert planning.PATH.read_text() == text and (REPO / "posts/a/x.md").read_text() == "x"
    (REPO / "posts/a/x.md").unlink()
    assert backup.save() is True and on_github()[ART]["post_priority"] == 6


def test_a_removed_blast_stays_removed():
    b = lambda *names: {"blasts": [{"slug": n, "name": n} for n in names]}
    assert [x["slug"] for x in backup.merge(b("one", "two"), b("two"), b("one", "two", "three"))["blasts"]] == ["two", "three"]
