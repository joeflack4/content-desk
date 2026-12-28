"""Each platform has its own text, and every change lands in the files of the repo."""
import json

import pytest
import yaml
from conftest import ARTICLE, POSTS, REPO, ROOT, write
from test_desk import ART, B, BS, LI, X, client, state

from desk import db, planning, sync

SOCIAL = REPO / "posts/a/social-posts.md"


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
    raw = SOCIAL.read_text()
    assert all(raw.count(x) == 1 for x in ("Only for X.", "Only for Bluesky.", "Only for LinkedIn.")) and "Only for Medium." in (REPO / ART).read_text()


def test_splitting_a_shared_text_keeps_the_rest_of_the_file_and_the_decisions(gh):
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        c.post("/api/priority", json={"target": "items", "ids": [ids[X]], "which": "post", "level": 1})
        b = c.post("/api/blasts", json={"name": "Launch", "items": [ids[X], ids[BS]]}).json()["id"]
        out = save(c, ids[X], "My X text.")
        assert out["text"]["shared_with"] == [] and out["text"]["body"] == "My X text."
        assert out["data"]["blasts"][0]["items"] == [ids[X], ids[BS]] and out["data"]["blasts"][0]["id"] == b
    assert SOCIAL.read_text() == POSTS.replace("## X / Bluesky\n", "## X\n\nMy X text.\n\n## X / Bluesky\n")
    assert manifest() == {"issues": [1], "items": {"social-posts.md#X / Bluesky": {"platforms": ["bluesky"]}}}
    x = by_id()[ids[X]]
    assert x["key"] == "posts/a/social-posts.md#X@x" and x["post_priority"] == 1 and x["issues"] == [1]
    assert {"item": ids[BS], "kind": "version_of", "out": True} in x["links"]
    assert json.loads(planning.PATH.read_text())["items"]["posts/a/social-posts.md#X@x"]["post_priority"] == 1


def test_saving_the_same_text_or_choosing_both_does_not_split(gh):
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        save(c, ids[X], "Short text for both.")
        assert SOCIAL.read_text() == POSTS
        save(c, ids[X], "New for both.", together=True)
        assert SOCIAL.read_text() == POSTS.replace("Short text for both.", "New for both.")
        assert text(c, ids[BS])["body"] == "New for both."


def test_splitting_under_a_shared_heading(gh):
    write("posts/a/social-posts.md", "# Posts\n\n## X / Bluesky\n\nThe main one.\n\n### Idle cost\n\nCosts nothing.\n\n### Rejected\n\nNo branch.\n")
    sync.run()
    key = lambda name, p: f"posts/a/social-posts.md#{name}@{p}"
    items = state()[0]
    a, main = items[key("X / Bluesky/Idle cost", "x")]["id"], items[key("X / Bluesky", "bluesky")]["id"]
    with client() as c:
        save(c, a, "X only.")
        save(c, main, "Bluesky only.")
    sync.run(force=True)
    now = {i["key"].split("#")[-1]: i["text"] for i in state()[0].values() if i["section"]}
    assert now == {"X / Bluesky@x": "The main one.", "Bluesky@bluesky": "Bluesky only.", "X / Bluesky/Idle cost@bluesky": "Costs nothing.", "X / Bluesky/Idle cost (X)@x": "X only.",
                   "X / Bluesky/Rejected@x": "No branch.", "X / Bluesky/Rejected@bluesky": "No branch."}
    assert by_id()[a]["text"] == "X only."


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
    path = REPO / "posts/b/social-posts.md"
    assert path.read_text().startswith("# Feature B: social posts\n\n## X\n\n") and body in path.read_text()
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
        assert c.post(f"/api/items/{ids[LI]}/versions", json={"platform": "medium", "body": "No subject"}).status_code == 400
        assert c.post(f"/api/items/{ids[LI]}/versions", json={"platform": "x", "body": " "}).status_code == 400
        assert c.post(f"/api/items/{ids[LI]}/versions", json={"platform": "youtube", "body": "x"}).status_code == 400
    assert SOCIAL.read_text() == POSTS + "\n## LinkedIn 2\n\nSecond.\n\n## LinkedIn 3\n\nThird.\n"
    assert (REPO / ART).read_text() == ARTICLE and (REPO / "posts/a/article.md").read_text() == "# On Medium\n\nAn article.\n"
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
    assert manifest()["items"] == {"social-posts.md#The short version": {"platform": "x"}, "blog-post.md": {"platform": "medium"}}
    sync.run(force=True)
    now = by_id()
    assert now[items[key]["id"]]["platform"] == "x" and now[items[ART]["id"]]["platform"] == "medium"


def test_deleting_takes_only_that_text_out_and_keeps_a_copy(gh):
    sync.run()
    ids = {k: v["id"] for k, v in state()[0].items()}
    with client() as c:
        c.post("/api/blasts", json={"name": "Launch", "items": [ids[LI], ids[X], ids[B]]})
        assert c.delete(f"/api/items/{ids[X]}").status_code == 200                # Bluesky still uses it
        assert SOCIAL.read_text() == POSTS and text(c, ids[BS])["body"] == "Short text for both."
        d = c.delete(f"/api/items/{ids[LI]}").json()["data"]
        assert d["blasts"][0]["items"] == [ids[B]]
        assert SOCIAL.read_text() == POSTS[:POSTS.index("## LinkedIn")] + POSTS[POSTS.index("## X / Bluesky"):]
        c.delete(f"/api/items/{ids[B]}")
        assert not (REPO / B).exists()
    sync.run(force=True)
    assert set(state()[0]) == {ART, BS}
    copies = " ".join(p.read_text() for p in (ROOT / "data/trash").iterdir())
    assert "A post about feature A." in copies and "Text B is long" in copies


def test_a_deleted_heading_stays_when_others_are_under_it(gh):
    write("posts/a/social-posts.md", "# Posts\n\n## X\n\nThe main one.\n\n### Idle cost\n\nCosts nothing.\n")
    sync.run()
    with client() as c:
        c.delete(f"/api/items/{state()[0]['posts/a/social-posts.md#X@x']['id']}")
    assert SOCIAL.read_text() == "# Posts\n\n## X\n\n### Idle cost\n\nCosts nothing.\n"
    assert "posts/a/social-posts.md#X/Idle cost@x" in state()[0]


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
    assert "Changed in the app." in SOCIAL.read_text()
    assert manifest("posts/b") == {"issues": [2], "items": {"blog-post.md": {"platform": "medium"}}}
    d = json.loads(planning.PATH.read_text())
    assert d["items"][LI]["status"] == "posted" and d["items"][LI]["url"] == "https://example.com/1" and d["blasts"][0]["items"] == [LI, B]
    # The files alone are enough to get everything back.
    db._engine.dispose()
    db._engine = None
    for p in (ROOT / "data").glob("content.db*"):
        p.unlink()
    db.migrate()
    sync.run()
    after = state()[0]
    for k in before:
        assert {f: after[k][f] for f in ("text", "platform", "status", "url", "issues", "post_priority")} == {f: before[k][f] for f in ("text", "platform", "status", "url", "issues", "post_priority")}
