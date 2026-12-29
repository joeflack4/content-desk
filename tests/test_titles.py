"""A title that you set by hand, instead of the one from the text."""
import yaml
from conftest import REPO, write
from test_desk import ART, BS, LI, X, client, state

from desk import sync


def put(c, id_, title):
    return c.put(f"/api/items/{id_}/title", json={"title": title})


def titles():
    return {k: v["title"] for k, v in state()[0].items()}


def test_a_title_stays_when_the_text_changes_and_can_be_taken_back(gh):
    write("posts/a/content.yml", "issues: [1]\n")
    sync.run()
    i, first = state()[0], titles()
    file = (REPO / "posts/a/social-posts.md").read_text()
    with client() as c:
        r = put(c, i[LI]["id"], '  My "own"  title: with, signs #1 ')
        assert r.status_code == 200, r.text
        assert titles() == {**first, LI: 'My "own" title: with, signs #1'} and state()[0][LI]["title_set"]
        assert (REPO / "posts/a/social-posts.md").read_text() == file                    # the text isn't touched
        t = c.get(f"/api/items/{i[LI]['id']}/text").json()
        c.put(f"/api/items/{i[LI]['id']}/text", json={"subject": "", "body": "Another first line, long enough.", "hash": t["hash"]})
        assert titles()[LI].startswith("My ")
        sync.run(force=True)
        assert titles()[LI].startswith("My ")
        assert put(c, i[LI]["id"], "").status_code == 200
        assert titles()[LI] == "Another first line, long enough." and not state()[0][LI]["title_set"]
        c.post("/api/undo", json={"undo": put(c, i[LI]["id"], "Two").json()["undo"]})
        assert titles()[LI] == "Another first line, long enough."
        assert put(c, i[LI]["id"], "x" * 201).status_code == 400
    assert yaml.safe_load((REPO / "posts/a/content.yml").read_text()) == {"issues": [1]}   # nothing left behind


def test_a_shared_text_has_one_title_until_it_is_split(gh):
    sync.run()
    i = state()[0]
    with client() as c:
        put(c, i[X]["id"], "Both")
        assert titles()[X] == titles()[BS] == "Both"
        t = c.get(f"/api/items/{i[X]['id']}/text").json()
        c.put(f"/api/items/{i[X]['id']}/text", json={"subject": "", "body": "Only for X now.", "hash": t["hash"]})
        now = {v["id"]: v["title"] for v in state()[0].values()}
        assert now[i[X]["id"]] == now[i[BS]["id"]] == "Both"
        put(c, i[X]["id"], "X alone")
        now = {v["id"]: v["title"] for v in state()[0].values()}
        assert (now[i[X]["id"]], now[i[BS]["id"]]) == ("X alone", "Both")


def test_articles_and_videos(gh):
    write("videos/v/video.json", '{"title": "A video", "format": "wide"}')
    write("videos/w/description.txt", "On YouTube\n\nWhat it is.\n")
    write("scripts/one.md", "# One\n\nSpoken words.\n")
    sync.run()
    i = state()[0]
    with client() as c:
        for key in (ART, "videos/v", "videos/w", "scripts/one.md"):
            before = state()[0][key]
            assert put(c, i[key]["id"], f"Mine: {key}").status_code == 200
            now = state()[0][key]
            assert now == {**before, "title": f"Mine: {key}", "title_set": True, "updated_at": now["updated_at"]}
            put(c, i[key]["id"], "")
            assert state()[0][key]["title"] == before["title"]
        put(c, i[ART]["id"], "Mine")
        assert c.get(f"/api/items/{i[ART]['id']}/text").json()["subject"] == "Feature A"     # what gets posted
        t = c.get(f"/api/items/{i[ART]['id']}/text").json()
        c.put(f"/api/items/{i[ART]['id']}/text", json={"subject": "New subject", "body": t["body"], "hash": t["hash"]})
        assert titles()[ART] == "Mine"


def test_a_new_post_can_have_one(gh):
    sync.run()
    with client() as c:
        b = c.post("/api/blasts", json={"name": "Launch", "items": [state()[0][LI]["id"]]}).json()["id"]
        r = c.post(f"/api/blasts/{b}/posts", json={"platforms": ["x", "bluesky"], "title": "Named", "body": "A text."}).json()
        assert [i["title"] for i in r["data"]["items"] if i["id"] in r["ids"]] == ["Named", "Named"]
