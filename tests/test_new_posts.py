"""Add new, in a blast: a post that's written into the content folder."""
import yaml
from conftest import REPO, write
from test_desk import ART, B, LI, X, client, state

from desk import db, scan, sync


def ids():
    return {k: v["id"] for k, v in state()[0].items()}


def new(c, blast, platforms, body, subject=""):
    return c.post(f"/api/blasts/{blast}/posts", json={"platforms": platforms, "subject": subject, "body": body})


def blast(c, name, *items):
    return c.post("/api/blasts", json={"name": name, "items": list(items)}).json()["id"]


def of(d, id_):
    return next(b for b in d["blasts"] if b["id"] == id_)


def test_a_post_goes_beside_the_others(gh):
    sync.run()
    i = ids()
    with client() as c:
        b = blast(c, "Launch", i[LI], i[ART], i[B])
        c.post("/api/priority", json={"target": "blasts", "ids": [b], "which": "post", "level": 2})
        assert of(c.get("/api/data").json(), b)["folder"] == "posts/a"
        r = new(c, b, ["bluesky", "x"], "One text for both.")
        assert r.status_code == 200, r.text
        d, made = r.json()["data"], r.json()["ids"]
        posts = [next(p for p in d["items"] if p["id"] == n) for n in made]
        assert [(p["platform"], p["text"], p["issues"], p["post_priority"], p["status"], p["path"]) for p in posts] == [(k, "One text for both.", [1], 2, "draft", f"posts/a/{k}.md") for k in ("x", "bluesky")]
        assert of(d, b)["items"] == [i[LI], i[ART], i[B], *made]
    assert (REPO / "posts/a/x.md").read_text() == (REPO / "posts/a/bluesky.md").read_text() == "One text for both.\n"
    sync.run(force=True)
    assert {k: v for k, v in ids().items() if v in made} == {f"posts/a/{p['platform']}.md": p["id"] for p in posts}


def test_a_blast_without_written_posts_gets_a_folder(gh):
    write("videos/v/video.json", '{"title": "A video", "format": "wide"}')
    write("videos/v/content.yml", "issues: [2]\n")
    sync.run()
    with client() as c:
        b = blast(c, "Big launch", ids()["videos/v"])
        write("posts/big-launch/notes.md", "somebody else's")
        assert of(c.get("/api/data").json(), b)["folder"] == "posts/big-launch-2"
        r = new(c, b, ["medium"], "The body.\n\n## More\n\nText.", "On this launch")
        assert r.status_code == 200, r.text
        post = next(p for p in r.json()["data"]["items"] if p["id"] == r.json()["ids"][0])
        assert (post["path"], post["title"], post["platform"], post["issues"]) == ("posts/big-launch-2/medium.md", "On this launch", "medium", [2])
        r = new(c, b, ["linkedin"], "And a short one.").json()
        assert of(r["data"], b)["folder"] == "posts/big-launch-2" and len(of(r["data"], b)["items"]) == 3
    assert (REPO / "posts/big-launch-2/linkedin.md").read_text() == "And a short one.\n"
    assert yaml.safe_load((REPO / "posts/big-launch-2/content.yml").read_text())["issues"] == [2]
    assert (REPO / "posts/big-launch-2/AGENTS.md").exists()
    assert not (REPO / "posts/a/AGENTS.md").exists()                      # the other folders are left alone


def test_an_article_with_the_short_posts(gh):
    sync.run()
    with client() as c:
        b = blast(c, "Launch")
        r = new(c, b, ["x", "medium"], "Text.").json()
        assert [i["platform"] for i in r["data"]["items"] if i["id"] in r["ids"]].count("medium") == 1 and len(r["ids"]) == 2
    assert (REPO / "posts/launch/medium.md").read_text() == "# Launch\n\nText.\n" and (REPO / "posts/launch/x.md").read_text() == "Text.\n"


def test_an_empty_blast(gh):
    sync.run()
    with client() as c:
        b = blast(c, "Nothing yet")
        r = new(c, b, ["linkedin", "x", "bluesky"], "First.").json()
        assert len(of(r["data"], b)["items"]) == 3 and set(r["ids"]) <= set(r["data"]["coverage"]["unlinked_items"])     # no issue to take over
        assert not (REPO / "posts/nothing-yet/content.yml").exists()


def test_what_cant_be_added_leaves_nothing_behind(gh):
    sync.run()
    with client() as c:
        b = blast(c, "Launch")
        for platforms, body, subject in ((["x"], "  ", ""), ([], "text", ""), (["youtube"], "text", ""), (["medium"], "text\n\n## Before publishing\n\n- check", "s")):
            assert new(c, b, platforms, body, subject).status_code == 400, platforms
        assert of(c.get("/api/data").json(), b)["items"] == []
    assert not (REPO / "posts/launch").exists()


def test_the_usual_place_is_where_most_written_posts_are(gh):
    sync.run()
    cfg = scan.Config.load()
    with db.session() as s:
        from desk import actions as A
        assert A.new_parent(A.live(s), cfg) == "posts"
        cfg.folders = ["videos/*", "scripts", "all/*/*"]
        assert A.new_parent(A.live(s), cfg) is None                       # videos are no place for a text
