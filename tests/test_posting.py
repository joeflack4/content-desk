"""The prompts to copy into Claude Code, and the settings behind them."""
import pytest
from conftest import SETTINGS, write
from test_desk import ART, LI, X, client, state

from desk import settings, space, sync


@pytest.fixture
def app(gh, monkeypatch):
    sync.run()
    monkeypatch.setitem(space.current().settings.posting, "skills", {"x": "/post-x", "all": "/post-blast"})
    with client() as c:
        yield c


def prompt(c, id_, what="items"):
    r = c.get(f"/api/{what}/{id_}/prompt")
    return r.status_code, r.json().get("prompt") or r.json()["detail"]


def test_a_post_has_its_skill_id_key_and_text(app):
    i = state()[0][X]
    status, p = prompt(app, i["id"])
    assert status == 200 and p.startswith("Start a sub-session with the latest Opus model")      # not with the skill: the first agent would run it itself
    assert f"Use the skill /post-x for the post with ID {i['number']}." in p and f"Key: {X}\n" in p
    assert "<post>\nShort text for both.\n</post>" in p and "Stop before the last button" in p


def test_the_id_is_the_number_on_screen(app):
    from desk import db
    from desk.models import Item
    id_ = state()[0][X]["id"]
    with db.session() as s:
        s.get(Item, id_).number = 4711
    assert "ID in Content Desk: 4711\n" in prompt(app, id_)[1]


def test_without_a_skill_it_says_what_to_do(app):
    p = prompt(app, state()[0][LI]["id"])[1]
    assert "Open LinkedIn in my browser" in p and "skill" not in p and "[article link] in it." in p
    app.patch("/api/items", json={"ids": [state()[0][ART]["id"]], "platform": "medium"})
    p = prompt(app, state()[0]["posts/a/medium.md"]["id"])[1]
    assert "<post>\nFeature A\n\n" in p and "Before publishing" not in p


def test_a_blast_lists_what_is_left(app):
    items = state()[0]
    app.patch("/api/items", json={"ids": [items[LI]["id"]], "status": "posted"})
    app.patch("/api/items", json={"ids": [items[ART]["id"]], "platform": "medium"})
    r = app.post("/api/blasts", json={"name": "Feature A", "items": [items[k]["id"] for k in (LI, X, ART)]}).json()
    number = next(b["number"] for b in r["data"]["blasts"] if b["id"] == r["id"])
    p = prompt(app, r["id"], "blasts")[1]
    assert f"Use the skill /post-blast for the blast with ID {number}." in p and 'Blast: "Feature A"' in p
    assert "1. X: " in p and f"key {X}\n2. Medium: " in p and LI not in p
    app.patch("/api/items", json={"ids": [items[k]["id"] for k in (X, ART)], "status": "parked"})
    assert prompt(app, r["id"], "blasts") == (400, "Nothing is left to post in this blast")


@pytest.mark.parametrize("change,why", [({"status": "posted"}, "It's posted"), ({"status": "parked"}, "It's parked"), ({"platform": "none"}, "Choose its platform")])
def test_nothing_to_post(app, change, why):
    id_ = state()[0][LI]["id"]
    assert app.patch("/api/items", json={"ids": [id_], **change}).status_code == 200
    status, detail = prompt(app, id_)
    assert status == 400 and why in detail


def test_a_video_without_a_description(app):
    write("scripts/tour.md", "# The tour\n\nHello.\n")
    sync.run()
    i = state()[0]["scripts/tour.md"]
    status, p = prompt(app, i["id"])
    assert i["no_description"] and status == 200 and "no description yet. Ask me" in p
    write("scripts/tour.description.txt", "The tour\n\nAll of it.\n")
    sync.run()
    i = state()[0]["scripts/tour.md"]
    assert not i["no_description"] and "<post>\nThe tour\n\nAll of it.\n</post>" in prompt(app, i["id"])[1]


def test_your_own_words_and_braces_in_a_post(app, monkeypatch):
    monkeypatch.setitem(space.current().settings.posting, "post", "{skill} {id}: {text}")
    i = state()[0][X]
    r = app.put(f"/api/items/{i['id']}/text", json={"body": "Type {id} or {x}", "hash": app.get(f"/api/items/{i['id']}/text").json()["hash"]})
    assert r.status_code == 200
    assert prompt(app, i["id"])[1] == f"/post-x {i['number']}: Type {{id}} or {{x}}\n"


@pytest.mark.disk_only
def test_the_setting(gh):
    read = lambda text: (write("content-desk/config.yml", SETTINGS + text), settings.Settings.read(settings.content_folder()).posting)[1]
    assert read("") == {"skills": {}, "post": "", "blast": ""}
    assert read("posting:\n") == read("")
    assert read("posting: {skills: {x: /post-x}}")["skills"] == {"x": "/post-x"}
    for bad, says in (("{skill: {}}", "posting.skill"), ("{skills: {tiktok: /t}}", "posting.skills"), ("{skills: [x]}", "posting.skills"), ("{post: 'Do {thing}'}", "posting.post"), ("[x]", "posting has to be"), ("{blast: '{text}'}", "posting.blast")):
        with pytest.raises(SystemExit, match=says):
            read(f"posting: {bad}")
