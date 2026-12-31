"""Each platform has its own text, and every change lands in the files of the repo."""
import json

import pytest
import yaml
from conftest import ARTICLE, PLAN, POSTS, REPO, new_database, trash, write
from test_desk import ART, B, BS, LI, X, client, state

from desk import db, planning, sync, versions


def manifest(folder="posts/a"):
    return yaml.safe_load((REPO / folder / "content.yml").read_text())


def by_id():
    return {i["id"]: i for i in state()[0].values()}


def text(c, i):
    return c.get(f"/api/items/{i}/text").json()


def save(c, i, body, **more):
    t = text(c, i)
    r = c.put(f"/api/items/{i}/text", json={"subject": t["subject"], "body": body, "hash": t["hash"], **more})
    assert r.status_code == 200, r.text
    return r.json()


def test_each_platform_keeps_its_own_text(gh):
    """What went wrong: text saved for X also showed up as the Medium article."""
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        assert c.patch("/api/items", json={"ids": [ids[ART]], "platform": "medium"}).status_code == 200
        want = {ids[k]: text(c, ids[k])["body"] for k in (ART, LI, X, BS)}
        for key, new in ((X, "Only for X."), (BS, "Only for Bluesky."), (LI, "Only for LinkedIn."), (ART, "Only for Medium.")):
            save(c, ids[key], new)
            want[ids[key]] = new
            assert {i: text(c, i)["body"] for i in want} == want          # after every save, all the others are as they were
    sync.run(force=True)                                                  # read from the files again: the same
    now = by_id()
    assert {i: now[i]["text"] for i in want} == want
    assert [now[ids[k]]["platform"] for k in (ART, LI, X, BS)] == ["medium", "linkedin", "x", "bluesky"]
    assert len(now) == 5
    assert {p: (REPO / "posts/a" / p).read_text() for p in ("x.md", "bluesky.md", "linkedin.md")} == {"x.md": "Only for X.\n", "bluesky.md": "Only for Bluesky.\n", "linkedin.md": "Only for LinkedIn.\n"}
    assert "Only for Medium." in (REPO / "posts/a/medium.md").read_text() and not (REPO / ART).exists()


@pytest.mark.important
def test_splitting_keeps_every_decision(gh):
    write("posts/a/content.yml", "issues: [1]\nitems:\n  'social-posts.md#X / Bluesky': {title: Both, issues: [2]}\n  blog-post.md: {platform: medium}\n")
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        c.post("/api/priority", json={"target": "items", "ids": [ids[X]], "which": "post", "level": 1})
        c.patch("/api/items", json={"ids": [ids[X]], "status": "ready", "scheduled_on": "2027-01-31", "scheduled_time": "09:30", "notes": "Mine"})
        c.post(f"/api/items/{ids[X]}/comments", json={"text": "Nice"})
        c.post("/api/links", json={"from": ids[X], "to": ids[LI], "kind": "derived_from"})
        b = c.post("/api/blasts", json={"name": "Launch", "items": [ids[X], ids[BS], ids[ART]]}).json()["id"]
    before = by_id()
    with db.session() as s:
        planning.load(s)
        assert versions.older(s) == ["posts/a"]
        moved = dict(versions.split(s, "posts/a"))
        planning.save(s)
        assert versions.older(s) == [] and versions.split(s, "posts/a") == []
    assert moved == {LI: "posts/a/linkedin.md", X: "posts/a/x.md", BS: "posts/a/bluesky.md", ART: "posts/a/medium.md"}
    assert manifest() == {"issues": [1], "items": {"x.md": {"title": "Both", "issues": [2]}, "bluesky.md": {"title": "Both", "issues": [2]}}}
    assert (REPO / "posts/a/medium.md").read_text() == ARTICLE and (REPO / "posts/a/notes.md").read_text() == "# Notes\n\n## Sources\n\nNot a post.\n"
    same = lambda i: {k: v for k, v in i.items() if k not in ("key", "path", "section", "notes", "updated_at")}
    files = {p: (REPO / "posts/a" / p).read_text() for p in ("linkedin.md", "x.md", "bluesky.md", "medium.md", "notes.md", "content.yml")}
    for again in range(3):
        now = by_id()
        assert {k: same(v) for k, v in now.items()} == {k: same(v) for k, v in before.items()}
        assert now[ids[X]]["notes"] == "Mine\n\nCount again." and now[ids[X]]["comments"] == 1 and client().get("/api/data").json()["blasts"][0]["items"] == [ids[X], ids[BS], ids[ART]]
        sync.run(force=again > 0)
    assert files == {p: (REPO / "posts/a" / p).read_text() for p in files}
    d = json.loads(PLAN.read_text())
    assert set(d["items"]) == {*moved.values(), B} and d["blasts"][0]["items"] == ["posts/a/x.md", "posts/a/bluesky.md", "posts/a/medium.md"]


@pytest.mark.important
def test_another_computer_split_the_files(gh):
    """The posts come with a pull: the IDs in planning.json say which is which, also for a text that was changed too."""
    write("posts/a/social-posts.md", "# Posts\n\n## X\n\nShort.\n\n## Bluesky\n\nAlso short.\n")
    sync.run()
    items = state()[0]
    x, bs = items["posts/a/social-posts.md#X@x"], items["posts/a/social-posts.md#Bluesky@bluesky"]
    with client() as c:
        c.post(f"/api/items/{x['id']}/comments", json={"text": "Nice"})
    (REPO / "posts/a/social-posts.md").unlink()
    write("posts/a/x.md", "Something else.\n")
    write("posts/a/bluesky.md", "Also short, but not the same.\n")
    PLAN.write_text(PLAN.read_text().replace("social-posts.md#X@x", "x.md").replace("social-posts.md#Bluesky@bluesky", "bluesky.md"))
    sync.run()
    now = state()[0]
    assert (now["posts/a/x.md"]["id"], now["posts/a/x.md"]["number"], now["posts/a/x.md"]["comments"]) == (x["id"], x["number"], 1) and now["posts/a/bluesky.md"]["id"] == bs["id"]


def test_the_names_of_several_posts_for_one_platform(gh):
    write("posts/a/social-posts.md", "# Posts\n\n## X / Bluesky\n\nThe main one.\n\n### Idle cost\n\n*A note.*\n\nCosts nothing.\n\n## X 2\n\nSecond.\n\n## X 3\n\n```text\nThird.\n```\n\n## Before posting\n\n- [ ] Check\n")
    write("posts/a/notes.md", "# Mine\n\nStays.\n")
    sync.run()
    with db.session() as s:
        planning.load(s)
        versions.split(s, "posts/a")
        planning.save(s)
    assert {k.removeprefix("posts/a/"): v["text"] for k, v in state()[0].items() if v["folder"] == "posts/a" and k != ART} == {
        "x.md": "The main one.", "bluesky.md": "The main one.", "x-idle-cost.md": "Costs nothing.", "bluesky-idle-cost.md": "Costs nothing.", "x-2.md": "Second.", "x-3.md": "Third."}
    assert (REPO / "posts/a/notes.md").read_text() == "# Mine\n\nStays.\n\n## Before posting\n\n- [ ] Check\n"


@pytest.mark.parametrize("body", ["Plain text.", "## With a heading\n\nand *more*", "*all in italics*", "1. one\n\n2. two\n\n3. three"])
def test_a_new_version_is_written_beside_the_others(gh, body):
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        c.put(f"/api/items/{ids[B]}/issues", json={"issues": [2]})
        blast = c.post("/api/blasts", json={"name": "Launch", "items": [ids[B]]}).json()["id"]
        c.post("/api/priority", json={"target": "blasts", "ids": [blast], "which": "post", "level": 3})
        r = c.post(f"/api/items/{ids[B]}/versions", json={"platform": "x", "body": body})
        assert r.status_code == 200, r.text
        new = r.json()["id"]
        assert text(c, new)["body"] == body and text(c, ids[B])["body"].startswith("Text B is long")
    assert (REPO / "posts/b/x.md").read_text() == body + "\n"
    sync.run(force=True)
    i = by_id()[new]
    assert (i["text"], i["platform"], i["issues"], i["blasts"], i["post_priority"]) == (body, "x", [2], [blast], 3)
    assert i["links"] == [{"item": ids[B], "kind": "derived_from", "out": True}]


def test_new_versions_in_a_folder_that_has_some(gh):
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        two = [c.post(f"/api/items/{ids[ART]}/versions", json={"platform": "linkedin", "body": x}).json()["id"] for x in ("Second.", "Third.")]
        m = c.post(f"/api/items/{ids[LI]}/versions", json={"platform": "medium", "subject": "On Medium", "body": "An article."}).json()["id"]
        assert c.post(f"/api/items/{ids[LI]}/versions", json={"platform": "x", "body": " "}).status_code == 400
        assert c.post(f"/api/items/{ids[LI]}/versions", json={"platform": "youtube", "body": "x"}).status_code == 400
    assert (REPO / "posts/a/linkedin.md").read_text() == "Second.\n" and (REPO / "posts/a/linkedin-2.md").read_text() == "Third.\n"
    assert (REPO / ART).read_text() == ARTICLE and (REPO / "posts/a/medium.md").read_text() == "# On Medium\n\nAn article.\n"
    sync.run(force=True)
    now = by_id()
    assert [now[i]["text"] for i in (*two, m)] == ["Second.", "Third.", "An article."] and now[m]["platform"] == "medium"


def test_text_without_a_platform_is_unaffiliated_until_moved(gh):
    write("posts/a/social-posts.md", POSTS + "\n## The short version\n\nWhere does this go?\n\n## Before posting\n\n- [ ] Check\n")
    write("posts/c/blog-post.md", "# Feature C\n\nText C.\n\n## Before publishing\n\n- [ ] Medium: upload the pictures\n")
    sync.run()
    key = "posts/a/social-posts.md#The short version@none"
    items = state()[0]
    assert set(items) == {LI, X, BS, ART, B, key, "posts/c/blog-post.md"}        # not the sources or the checklist
    assert [items[k]["platform"] for k in (key, ART, B, "posts/c/blog-post.md")] == ["none", "none", "none", "medium"]
    with client() as c:
        assert c.patch("/api/items", json={"ids": [items[key]["id"]], "platform": "x"}).status_code == 200
        assert c.patch("/api/items", json={"ids": [items[ART]["id"]], "platform": "medium"}).status_code == 200
    assert manifest() == {"issues": [1]} and (REPO / "posts/a/x-2.md").read_text() == "Where does this go?\n"
    sync.run(force=True)
    now = by_id()
    assert now[items[key]["id"]]["platform"] == "x" and now[items[ART]["id"]]["platform"] == "medium"


@pytest.mark.important
def test_deleting_takes_only_that_text_out_and_keeps_a_copy(gh):
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        c.post("/api/blasts", json={"name": "Launch", "items": [ids[LI], ids[X], ids[B]]})
        assert c.delete(f"/api/items/{ids[X]}").status_code == 200
        assert text(c, ids[BS])["body"] == "Short text for both." and text(c, ids[LI])["body"].startswith("A post about")
        d = c.delete(f"/api/items/{ids[LI]}").json()["data"]
        assert d["blasts"][0]["items"] == [ids[B]]
        c.delete(f"/api/items/{ids[B]}")
        assert not any((REPO / p).exists() for p in (B, "posts/a/x.md", "posts/a/linkedin.md", "posts/a/social-posts.md"))
    sync.run(force=True)
    assert set(state()[0]) == {ART, "posts/a/bluesky.md"}
    copies = " ".join(trash())
    assert "A post about feature A." in copies and "Text B is long" in copies and "Short text for both." in copies


@pytest.mark.important
@pytest.mark.parametrize("subject", ["", "My own"])
def test_an_article_without_a_subject_can_be_saved(gh, subject):
    """What went wrong: a new text for Medium couldn't be saved, and nothing said that the subject was missing."""
    sync.run()
    li = state()[0][LI]
    with client() as c:
        r = c.post(f"/api/items/{li['id']}/versions", json={"platform": "medium", "subject": subject, "body": "Only a body."})
        assert r.status_code == 200, r.text
        t = text(c, r.json()["id"])
        assert (t["subject"], t["body"]) == (subject or li["title"], "Only a body.")
        c.put(f"/api/items/{r.json()['id']}/text", json={"subject": "", "body": "Changed.", "hash": t["hash"]})
        assert text(c, r.json()["id"])["subject"] == (subject or li["title"])


def test_every_change_in_the_app_is_in_the_files(gh):
    """Text goes in the post's own file, facts about it in content.yml, decisions in planning.json."""
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        save(c, ids[LI], "Changed in the app.")
        c.patch("/api/items", json={"ids": [ids[LI]], "status": "posted", "url": "https://example.com/1"})
        c.patch("/api/items", json={"ids": [ids[B]], "platform": "medium"})
        c.put(f"/api/items/{ids[B]}/issues", json={"issues": [2]})
        c.post("/api/priority", json={"target": "items", "ids": [ids[LI]], "which": "post", "level": 4})
        c.post("/api/blasts", json={"name": "Launch", "items": [ids[LI], ids[B]]})
    before = state()[0]
    li, b = "posts/a/linkedin.md", "posts/b/medium.md"
    assert (REPO / li).read_text() == "Changed in the app.\n" and manifest("posts/b") == {"issues": [2]}
    d = json.loads(PLAN.read_text())
    assert d["items"][li]["status"] == "posted" and d["items"][li]["url"] == "https://example.com/1" and d["blasts"][0]["items"] == [li, b]
    # The files alone are enough to get everything back.
    new_database()
    sync.run()
    after = state()[0]
    for k in before:
        assert {f: after[k][f] for f in ("text", "platform", "status", "url", "issues", "post_priority")} == {f: before[k][f] for f in ("text", "platform", "status", "url", "issues", "post_priority")}
