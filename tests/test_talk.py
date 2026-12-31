"""Comments, notes, a date to post, and where new posts are written."""
import json

import pytest
from conftest import PLAN, new_database
from test_desk import B, LI, X, client, state

from desk import backup, db, space, sync
from desk.models import Comment


@pytest.fixture
def c(gh):
    sync.run()
    with client() as c:
        yield c


def test_comments(c):
    me = space.current().who[1]
    i, other = state()[0][LI]["id"], state()[0][X]["id"]
    before = PLAN.read_text()
    for text in ("First", " Second\r\nline "):
        r = c.post(f"/api/items/{i}/comments", json={"text": text})
        assert r.status_code == 200, r.text
    said = r.json()["comments"]
    assert [(x["text"], x["author"], x["mine"], x["edited_at"]) for x in said] == [("Second\nline", me, True, None), ("First", me, True, None)]
    assert state()[0][LI]["comments"] == 2 and state()[0][X]["comments"] == 0 and c.get(f"/api/items/{other}/comments").json() == {"comments": []}
    r = c.put(f"/api/comments/{said[1]['id']}", json={"text": "Better"}).json()
    assert [x["text"] for x in r["comments"]] == ["Second\nline", "Better"] and r["comments"][1]["edited_at"]
    assert [x["text"] for x in c.delete(f"/api/comments/{said[0]['id']}").json()["comments"]] == ["Better"]
    for r in (c.post(f"/api/items/{i}/comments", json={"text": " "}), c.put("/api/comments/999", json={"text": "x"}), c.delete("/api/comments/999")):
        assert r.status_code == 400
    assert PLAN.read_text() == before                     # nothing of it goes to the repo
    c.delete(f"/api/items/{i}")
    with db.session() as s:
        assert s.query(Comment).count() == 0


def test_notes_and_a_date_are_kept_with_the_files(c):
    i = state()[0][LI]["id"]
    set_ = lambda **more: c.patch("/api/items", json={"ids": [i], **more})
    assert set_(notes="Some\nnotes", scheduled_on="2027-01-31", scheduled_time="09:30").status_code == 200
    for wrong in ({"scheduled_on": "2027-02-30"}, {"scheduled_on": "01/31/2027"}, {"scheduled_time": "25:00"}):
        assert set_(**wrong).status_code == 400
    get = lambda: [state()[0][LI][k] for k in ("notes", "scheduled_on", "scheduled_time")]
    assert get() == ["Some\nnotes", "2027-01-31", "09:30"]
    new_database()
    sync.run()
    i = state()[0][LI]["id"]
    assert get() == ["Some\nnotes", "2027-01-31", "09:30"]
    set_(scheduled_time=None)
    assert get()[1:] == ["2027-01-31", None]
    set_(scheduled_time="10:00")
    set_(scheduled_on=None, notes="")
    assert get() == ["", None, None] and not {"notes", "scheduled_on", "scheduled_time"} & set(json.loads(PLAN.read_text())["items"][LI])


def test_addresses(c):
    get = lambda: c.get("/api/data").json()["posting"]
    usual = get()
    assert all(v["url"] == v["usual"] and v["username"] is None for v in usual.values()) and set(usual) == {"medium", "linkedin", "x", "bluesky", "youtube"}
    put = lambda **b: c.put("/api/posting", json=b).status_code
    assert put(platform="medium", url="https://medium.com/@{username}/new") == 200 and put(platform="medium", username="@sam.doe") == 200
    assert get()["medium"] == {"url": "https://medium.com/@{username}/new", "usual": usual["medium"]["usual"], "username": "sam.doe"}
    for wrong in ({"url": "javascript:alert(1)"}, {"url": "http://example.com"}, {"url": "https://a.example/{who}"}, {"username": "a b"}, {"username": "a/b"}):
        assert put(platform="x", **wrong) == 400, wrong
    assert put(platform="none", url="https://a.example") == 400
    new_database()
    sync.run()
    assert get()["medium"]["username"] == "sam.doe"
    assert put(platform="medium", url="", username="") == 200 and get() == usual and json.loads(PLAN.read_text())["posting"] == {}


def test_two_people_set_different_things():
    base = {"posting": {"x": {"username": "a"}}, "items": {}}
    ours, theirs = {"posting": {"x": {"username": "a"}, "medium": {"username": "b"}}}, {"posting": {}}
    assert backup.merge(base, ours, theirs)["posting"] == {"medium": {"username": "b"}}
