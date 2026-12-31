"""A team that's connected to GitHub: reading, committing, and what happens when somebody else was faster."""
import json

import httpx
import pytest
from conftest import FILES, POSTS
from fake_github import FakeApi
from fastapi import FastAPI
from fastapi.testclient import TestClient

from desk import actions as A
from desk import backup, db, space
from desk.github import GithubError
from desk.routes import handlers, router
from desk.web import bridge, files, github_api, team
from desk.web.github_api import GithubApi

SOCIAL, ART, B, PLAN = "posts/a/social-posts.md", "posts/a/blog-post.md", "posts/b/blog-post.md", space.PLAN
LI = f"{SOCIAL}#LinkedIn@linkedin"
PNG = b"\x89PNG\xff\x00"


@pytest.fixture
def hub():
    return FakeApi({**FILES, "posts/a/picture one.png": PNG})


@pytest.fixture
def here(pg, new_team, hub, monkeypatch):
    space.web_only()
    yield connected(pg, new_team(), hub)
    space.web_only(False)


def connected(pg, id_, hub):
    return team.open_space(pg, id_, GithubApi(hub.repo, lambda: "secret", client=hub.client()))


def items(here):
    with space.use(here), db.session() as s:
        return {i["key"]: i for i in A.data(s)["items"]}


def choose(here, key, level):
    from desk import planning
    with space.use(here), db.session() as s:
        A.set_priority(s, "items", [items(here)[key]["id"]], "post", level)
        planning.save(s)


def web(here):
    """The app as the web will have it: a space around each request."""
    app = FastAPI()
    handlers(app)
    app.include_router(router)
    app.include_router(bridge.router)

    async def chosen(scope, receive, send):
        with space.use(here):
            await app(scope, receive, send)
    return TestClient(chosen)


def edit(here, path, text):
    here.files.write(path, text)


def commit(here, paths, name="A"):
    with space.use(here):
        return backup.commit_texts(["posts"], paths, name)


def test_reads_only_what_changed(here, hub):
    r = team.pull(here)
    assert hub.asked == ["repo", "head", "tree", "read 5", "dates", "dates", "issues"]
    assert r["files"]["new"] == 5 and set(items(here)) == {LI, f"{SOCIAL}#X / Bluesky@x", f"{SOCIAL}#X / Bluesky@bluesky", ART, B}
    assert items(here)[LI]["updated_at"] == "2026-12-01T08:00:00Z"
    assert here.files.exists("posts/a/picture one.png") and not here.files.exists("a-link.md")
    hub.asked.clear()
    assert team.pull(here)["files"]["read"] == 0 and hub.asked == ["head", "issues"]
    hub.push({B: "# Feature B\n\nAnother text.\n", "posts/c/blog-post.md": "# C\n\nNew.\n", ART: None})
    hub.asked.clear()
    assert team.pull(here)["files"]["read"] == 2 and "read 2" in hub.asked
    now = items(here)
    assert "Another text." in now[B]["text"] and ART not in now and now[B]["updated_at"] == "2026-12-02T08:00:00Z" != now[LI]["updated_at"]
    assert team.pull(here, always=False) is None                  # it was read a moment ago


def test_a_picture_is_a_link(here, hub):
    team.pull(here)
    c, i = web(here), items(here)[LI]["id"]
    t = c.get(f"/api/items/{i}/text").json()
    assert t["previews"] == [] and t["media"] == [{"path": "posts/a/picture one.png", "url": "https://github.com/sam/content/blob/main/posts/a/picture%20one.png"}]
    assert c.get("/api/file", params={"path": "posts/a/picture one.png"}).status_code == 404


LINKEDIN = "posts/a/linkedin.md"


def test_commits_only_what_was_chosen(here, hub):
    hub.files.pop(SOCIAL)
    hub.push({LINKEDIN: "Good.\n"})
    team.pull(here)
    c, i = web(here), items(here)[LINKEDIN]["id"]
    t = c.get(f"/api/items/{i}/text").json()
    assert c.put(f"/api/items/{i}/text", json={"body": "Better.", "hash": t["hash"]}).status_code == 200
    edit(here, "posts/a/new.md", "Not ready.\n")
    here.files.delete(ART)
    seen = c.get(f"/api/items/{i}/uncommitted").json()
    assert seen == {"pushes": True, "files": [{"path": ART, "kind": "deleted", "text": True}, {"path": LINKEDIN, "kind": "changed", "text": True}, {"path": "posts/a/new.md", "kind": "new", "text": True}]}
    r = c.post(f"/api/items/{i}/commit", json={"paths": [LINKEDIN, ART]})
    assert r.status_code == 200 and r.json()["message"] == "Committed and pushed 2 files"
    assert b"Better." in hub.files[LINKEDIN] and ART not in hub.files and "posts/a/new.md" not in hub.files and hub.commits[-1][2] == "posts/a: linkedin.md, blog-post.md"
    assert [f["path"] for f in c.get(f"/api/items/{i}/uncommitted").json()["files"]] == ["posts/a/new.md"]
    hub.asked.clear()
    team.pull(here)
    assert hub.asked == ["head", "issues"]                             # it knows its own commit


def test_a_moved_head_without_a_conflict(here, hub):
    team.pull(here)
    edit(here, SOCIAL, POSTS.replace("feature A", "feature AA"))
    hub.before_commit = lambda: hub.push({B: "# Feature B\n\nTheirs.\n"})
    assert commit(here, [SOCIAL]) == "Committed and pushed 1 file"
    assert b"feature AA" in hub.files[SOCIAL] and b"Theirs." in hub.files[B] and len(hub.commits) == 3
    assert "Theirs." in here.files.read(B)


@pytest.mark.important
def test_a_commit_whose_answer_was_lost(here, hub):
    team.pull(here)
    edit(here, SOCIAL, "mine")
    hub.lose = True
    with pytest.raises(backup.Later, match="has a problem now"):
        commit(here, [SOCIAL])
    assert commit(here, [SOCIAL]) and len(hub.commits) == 2 and here.files.uncommitted(["posts"]) == []


@pytest.mark.important
def test_a_conflict_changes_nothing(here, hub):
    team.pull(here)
    edit(here, SOCIAL, "mine")
    hub.before_commit = lambda: hub.push({SOCIAL: "theirs"})
    with pytest.raises(backup.Later, match="was also changed on GitHub"):
        commit(here, [SOCIAL])
    assert hub.files[SOCIAL] == b"theirs" and here.files.read(SOCIAL) == "mine" and len(hub.commits) == 2
    team.pull(here)                                                   # the same after a sync
    with pytest.raises(backup.Later, match="was also changed"):
        commit(here, [SOCIAL])
    here.files.discard([SOCIAL])
    assert here.files.read(SOCIAL) == "theirs" and here.files.uncommitted(["posts"]) == []


def test_the_same_change_on_both_sides_is_no_conflict(here, hub):
    team.pull(here)
    edit(here, SOCIAL, "same")
    edit(here, "posts/a/new.md", "same")
    hub.push({SOCIAL: "same", "posts/a/new.md": "same"})
    team.pull(here)
    assert here.files.uncommitted(["posts"]) == []


@pytest.mark.important
def test_decisions_are_merged_item_by_item(here, hub):
    team.pull(here)
    assert team.flush(here) == {"committed": True, "labels": 0, "error": None, "waiting": False}
    d = json.loads(hub.files[PLAN])
    d["items"][ART] |= {"post_priority": 6, "post_priority_from": "you"}
    d["items"][LI] |= {"post_priority": 6, "post_priority_from": "you"}
    hub.push({PLAN: json.dumps(d)})
    choose(here, LI, 1)
    choose(here, B, 3)
    assert team.flush(here)["committed"] and hub.commits[-1][2] == backup.MESSAGE
    there = json.loads(hub.files[PLAN])["items"]
    assert [there[k]["post_priority"] for k in (LI, B, ART)] == [1, 3, 6] == [items(here)[k]["post_priority"] for k in (LI, B, ART)]
    hub.asked.clear()
    assert team.flush(here) == {"committed": False, "labels": 0, "error": None, "waiting": False} and hub.asked == []


@pytest.mark.important
def test_everything_that_waits_goes_in_one_commit(here, hub):
    team.pull(here)
    team.flush(here)
    n = len(hub.commits)
    edit(here, SOCIAL, POSTS.replace("feature A", "feature AA"))
    edit(here, "posts/a/new.md", "New.\n")
    choose(here, B, 5)
    assert {x["path"] for x in here.files.waiting()} == {SOCIAL, "posts/a/new.md", PLAN} and not any(x["conflict"] for x in here.files.waiting())
    assert team.flush(here) == {"committed": True, "labels": 0, "error": None, "waiting": False}
    assert len(hub.commits) == n + 1 and hub.commits[-1][2].startswith("Content Desk: posts/a/") and b"feature AA" in hub.files[SOCIAL] and here.files.waiting() == []


@pytest.mark.important
def test_a_file_changed_in_both_places_does_not_hold_up_the_rest(here, hub):
    team.pull(here)
    team.flush(here)
    for choice in ("keep", "discard"):
        edit(here, B, f"# Feature B\n\nMine, {choice}.\n")
        edit(here, "posts/a/new.md", f"New, {choice}.\n")
        hub.push({B: f"# Feature B\n\nTheirs, {choice}.\n"})
        out = team.flush(here)
        assert out["committed"] and "posts/b/blog-post.md was also changed on GitHub" in out["error"] and not out["waiting"]
        assert hub.files["posts/a/new.md"] == f"New, {choice}.\n".encode() and b"Theirs" in hub.files[B] and "Mine" in here.files.read(B)
        assert here.files.waiting() == [{"path": B, "conflict": True}]
        assert web(here).post(f"/api/files/{choice}", json={"paths": [B]}).status_code == 200
        team.flush(here)
        assert here.files.waiting() == [] and hub.files[B].decode() == here.files.read(B) and ("Mine" if choice == "keep" else "Theirs") in here.files.read(B)


@pytest.mark.important
def test_people_can_save_while_a_commit_is_on_its_way(here, hub):
    team.pull(here)
    edit(here, B, "# Feature B\n\nOne.\n")
    edit(here, "posts/a/new.md", "New.\n")

    def meanwhile():
        edit(here, B, "# Feature B\n\nTwo.\n")
        here.files.delete("posts/a/new.md")
    hub.before_commit = meanwhile
    assert team.flush(here)["committed"] and b"One." in hub.files[B] and "Two." in here.files.read(B)
    hub.before_commit = None
    assert team.flush(here) == {"committed": True, "labels": 0, "error": None, "waiting": False}
    assert b"Two." in hub.files[B] and here.files.waiting() == []


def test_github_out_of_reach_keeps_everything(here, hub):
    team.pull(here)
    edit(here, B, "# Feature B\n\nMine.\n")
    hub.fail = {"commit": httpx.Response(502)}
    out = team.flush(here)
    assert out["waiting"] and out["error"] and not out["committed"] and "Mine" in here.files.read(B)
    hub.fail = {}
    assert team.flush(here)["committed"] and b"Mine" in hub.files[B]


def test_label_changes_go_over_the_connection(here, hub):
    hub.issues[1] = {"id": "I1", "number": 1, "title": "Idea", "body": "", "state": "OPEN", "url": "https://github.com/x/1", "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z",
                     "labels": {"nodes": [{"id": "Lhigh", "name": "priority:high", "color": "ffffff", "description": ""}]}, "projectItems": {"nodes": []}}
    hub.no_boards = True                                               # an app that may read issues, but no project boards
    team.pull(here)
    assert items(here)[LI]["post_priority"] == 2                       # from its issue
    out = team.flush(here)
    assert out == {"committed": True, "labels": 1, "error": None, "waiting": False} and "labels" in hub.asked


def test_the_rate_limit(here, hub):
    team.pull(here)
    u = team.usage(here)
    assert u["limits"]["graphql"]["limit"] == 5000 and u["limits"]["core"]["remaining"] < 5000 and u["files"] == 7 and u["text_bytes"] > 100      # with planning.json, new here
    hub.fail["head"] = httpx.Response(403, json={"message": "API rate limit exceeded"}, headers={"x-ratelimit-remaining": "0", "x-ratelimit-limit": "5000", "x-ratelimit-used": "5000", "x-ratelimit-resource": "core"})
    with pytest.raises(space.Problem, match="rate limit is used up"):
        team.pull(here)
    assert team.usage(here)["limits"]["core"] == {"limit": 5000, "remaining": 0, "used": 5000, "reset": 0}
    r = web(here).post("/api/sync", json={})
    assert r.status_code == 400 and "rate limit" in r.json()["detail"]
    hub.fail = {"commit": httpx.Response(200, json={"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]})}
    choose(here, B, 1)
    assert team.flush(here)["error"] == "GitHub's rate limit is used up for now"
    assert here.files.changed() == {PLAN}                              # it stays, and goes next time
    hub.fail = {}
    assert team.flush(here)["committed"]


@pytest.mark.parametrize("answer,says", [(httpx.Response(401, json={}), "Connect the repo again"), (httpx.Response(502), "has a problem now"), (httpx.Response(404, json={}), "can't be read")])
def test_other_answers_are_told(here, hub, answer, says):
    hub.fail["repo"] = answer
    with pytest.raises(space.Problem, match=says):
        team.pull(here)


def test_a_tree_that_is_too_large(here, hub, monkeypatch):
    hub.fail["tree"] = httpx.Response(200, json={"truncated": True, "tree": []})
    with pytest.raises(space.Problem, match="too many files"):
        team.pull(here)
    hub.fail = {}
    monkeypatch.setattr(files, "MOST_FILES", 3)
    with pytest.raises(space.Problem, match="up to 3"):
        team.pull(here)
    monkeypatch.setattr(files, "MOST_FILES", 100)
    monkeypatch.setattr(files, "MOST_TEXT", 50)
    with pytest.raises(space.Problem, match="MB of text"):
        team.pull(here)
    assert items(here) == {} and "read 5" not in hub.asked


def test_large_and_strange_files(here, hub, monkeypatch):
    hub.push({"posts/a/long.md": "x" * 600_000, "posts/a/too-long.md": "x" * 1_000_001, "posts/a/odd.md": PNG, "posts/a/zero.txt": "a\0b", "posts/a/windows.md": "one\r\ntwo\r\n"})
    monkeypatch.setattr(github_api, "AT_ONCE", 4)
    team.pull(here)
    assert hub.asked.count("blob") == 1 and hub.asked.count("read 4") == 2        # the rest of the long one
    assert len(here.files.read("posts/a/long.md")) == 600_000 and here.files.read("posts/a/windows.md") == "one\ntwo\n"
    for path in ("posts/a/too-long.md", "posts/a/odd.md", "posts/a/zero.txt"):
        assert here.files.read(path) == ""
        with pytest.raises(space.Problem, match="too large to change"):          # or its contents would be lost
            here.files.write(path, "new")
    for path in ("../x.md", "/x.md", "a//b.md", ".git/config"):
        with pytest.raises(space.Problem):
            here.files.write(path, "new")


def test_an_empty_repo(here, hub):
    hub.commits.clear()
    team.pull(here)
    edit(here, "posts/a/new.md", "Hello\n")
    with pytest.raises(space.Problem, match="is empty"):
        commit(here, ["posts/a/new.md"])


def test_a_team_that_had_files_before_it_was_connected(pg, here, hub):
    alone = team.open_space(pg, here.id)
    edit(alone, B, "Ours, and different there.\n")
    edit(alone, "posts/a/blog-post.md", FILES["posts/a/blog-post.md"])
    edit(alone, "posts/z/blog-post.md", "# Z\n\nOnly ours.\n")
    assert commit(alone, [B, ART, "posts/z/blog-post.md"]) == "Committed 3 files" and alone.files.uncommitted(["posts"]) == []
    team.pull(here)
    assert [(f["path"], f["kind"]) for f in here.files.uncommitted(["posts"])] == [(B, "changed"), ("posts/z/blog-post.md", "new")]     # nothing is lost
    assert here.files.read(B).startswith("Ours")
    assert commit(here, ["posts/z/blog-post.md"]) and "posts/z/blog-post.md" in hub.files
    with pytest.raises(backup.Later, match="was also changed"):
        commit(here, [B])


def test_connected_to_another_repo(pg, here, hub):
    team.pull(here)
    team.flush(here)
    other = FakeApi({"posts/new/blog-post.md": "# Other\n\nText.\n"}, repo="sam/second")
    there = connected(pg, here.id, other)
    team.pull(there)
    assert set(items(there)) == {"posts/new/blog-post.md"} and other.asked.count("issues") == 1


def test_broken_settings_are_a_message_not_the_end(here, hub):
    hub.push({space.CONFIG: "gihub: x\n"})
    with pytest.raises(space.Problem, match="unknown setting gihub"):
        team.pull(here)
    assert web(here).get("/api/data").status_code == 400
    hub.push({space.CONFIG: "a: [\n"})
    with pytest.raises(space.Problem, match="can't be read"):
        team.pull(here)
    hub.push({space.CONFIG: FILES[space.CONFIG]})
    assert team.pull(here)["files"]["new"] == 5
    hub.push({"posts/a/content.yml": "a: [\n"})
    with pytest.raises(space.Problem, match="can't be read"):
        team.pull(here)


def test_a_repo_has_to_look_like_one():
    for bad in ("sam", "sam/content/../x", "sam/con tent", "https://github.com/sam/content"):
        with pytest.raises(space.Problem):
            GithubApi(bad, lambda: "secret")


def test_no_answer(here, hub):
    def slow(_):
        raise httpx.ConnectTimeout("")
    p = GithubApi("sam/content", lambda: "secret", client=httpx.Client(transport=httpx.MockTransport(slow)))
    with pytest.raises(GithubError, match="too long"):
        p.head()


def test_a_label_change_that_waits_is_told_once_it_is_saved(here, hub):
    hub.issues[1] = {"id": "I1", "number": 1, "title": "Idea", "body": "", "state": "OPEN", "url": "https://github.com/x/1", "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z",
                     "labels": {"nodes": []}, "projectItems": {"nodes": []}}
    team.pull(here)
    team.flush(here)
    told = []
    here.later = told.append
    with space.use(here), db.session() as s:
        A.set_priority(s, "issues", [1], "creation", 2)
        assert told == []                                             # not before it's saved
    assert told == [here.id]
    with pytest.raises(RuntimeError), space.use(here), db.session() as s:
        A.set_priority(s, "issues", [1], "creation", 3)
        raise RuntimeError
    assert told == [here.id]
