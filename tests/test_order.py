import json
import random

import pytest
from conftest import REPO, write
from fastapi.testclient import TestClient

from desk import backup, cli, db, order, planning, sync
from desk.api import app
from desk.models import Blast, Item


def client():
    return TestClient(app, base_url="http://127.0.0.1", headers={"Content-Type": "application/json"})


@pytest.fixture
def c(gh):
    """Three posts for each level, and calls that make blasts from them."""
    for n in range(1, 7):
        write(f"posts/p{n}/blog-post.md", f"# Post {n}\n\nText of post {n}, long enough to tell apart.\n")
    sync.run()
    with db.session() as s:
        for n in range(1, 7):
            s.query(Item).filter(Item.key == f"posts/p{n}/blog-post.md").one().post_priority = n
        planning.save(s)
    with client() as c:
        yield c


def item(c, n):
    return next(i["id"] for i in c.get("/api/data").json()["items"] if i["key"] == f"posts/p{n}/blog-post.md")


def blast(c, name, *of):
    r = c.post("/api/blasts", json={"name": name, "items": [item(c, n) for n in of]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def names(d):
    rows = sorted(d["blasts"], key=lambda b: b["manual"])
    assert [b["manual"] for b in rows] == list(range(1, len(rows) + 1))       # never a gap, never one twice
    return [b["name"] for b in rows]


def now(c):
    return names(c.get("/api/data").json())


def seen(c):
    return [b["id"] for b in sorted(c.get("/api/data").json()["blasts"], key=lambda b: b["manual"])]


def move(c, name, to, order_=None):
    id_ = next(b["id"] for b in c.get("/api/data").json()["blasts"] if b["name"] == name)
    return c.post(f"/api/blasts/{id_}/move", json={"to": to, "seen": order_ or seen(c)})


def test_a_new_blast_goes_last_among_those_as_urgent(c):
    """Five with priority 2, five with 3 and five with 4. A new one with 3 takes place 11."""
    for level in (2, 3, 4):
        for n in range(5):
            blast(c, f"{level}{n}", level)
    before = now(c)
    assert before == [f"{level}{n}" for level in (2, 3, 4) for n in range(5)]
    blast(c, "new", 3)
    assert now(c) == [*before[:10], "new", *before[10:]]


def test_the_first_order_comes_from_the_priority_then_from_the_database(c):
    for name, of in (("d", [4]), ("a", [2, 3]), ("none", []), ("b", [2]), ("c", [2, 3]), ("e", [2])):
        blast(c, name, *of)
    with db.session() as s:                       # as after the update that adds the column
        for b in order.arrange(s):
            b.manual, b.waiting, b.new_until, b.placed_for = None, False, None, None
        planning.PATH.write_text(json.dumps({k: v for k, v in json.loads(planning.PATH.read_text()).items() if k != "manual_order"}))
    with client() as fresh:
        assert now(fresh) == ["b", "e", "a", "c", "d", "none"]
    sync.run()
    assert json.loads(planning.PATH.read_text())["manual_order"] == ["b", "e", "a", "c", "d", "none"]


def test_moving_renumbers_the_rest_and_stays(c):
    for n in range(1, 11):
        blast(c, f"b{n}", 3)
    r = move(c, "b8", 3)
    assert names(r.json()["data"]) == ["b1", "b2", "b8", "b3", "b4", "b5", "b6", "b7", "b9", "b10"]
    assert r.json()["message"] == "b8: manual priority 3"
    move(c, "b1", 10)                              # and down
    after = ["b2", "b8", "b3", "b4", "b5", "b6", "b7", "b9", "b10", "b1"]
    assert now(c) == after
    c.post("/api/undo", json={"undo": r.json()["undo"]})
    assert now(c) == ["b2", "b3", "b4", "b5", "b6", "b7", "b9", "b8", "b10", "b1"]      # back to 8. The other move stays
    # A new database, made from the file, has the same order.
    kept = now(c)
    db._engine.dispose()
    db._engine = None
    for f in db.DATA.glob("content.db*"):
        f.unlink()
    db.migrate()
    sync.run()
    assert now(c) == kept


def test_a_move_from_an_old_screen_changes_nothing(c):
    for n in "abc":
        blast(c, n, 3)
    old = seen(c)
    blast(c, "urgent", 1)
    r = move(c, "c", 1, old)
    assert r.status_code == 409 and "nothing was moved" in r.json()["detail"]
    assert now(c) == ["urgent", "a", "b", "c"]
    assert move(c, "c", 0).status_code == 422
    assert names(move(c, "a", 99).json()["data"]) == ["urgent", "b", "c", "a"]       # past the end is the end


def test_deleting_closes_the_gap(c):
    ids = {n: blast(c, n, 3) for n in "abcd"}
    assert names(c.delete(f"/api/blasts/{ids['b']}").json()["data"]) == ["a", "c", "d"]


def test_a_blast_without_a_priority_waits_for_its_place(c):
    for n in (2, 3, 4):
        blast(c, f"l{n}", n)
    one, two = blast(c, "one"), blast(c, "two")
    assert now(c) == ["l2", "l3", "l4", "one", "two"]
    move(c, "two", 1)
    for id_ in (one, two):
        c.put(f"/api/blasts/{id_}/items", json={"items": [item(c, 3)]})
    assert now(c) == ["two", "l2", "l3", "one", "l4"]                 # the one that was moved by hand stays
    c.post("/api/priority", json={"target": "blasts", "ids": [one], "which": "post", "level": 1})
    assert now(c) == ["two", "l3", "one", "l2", "l4"]                 # still new, so it moves along. l3 holds the same post


def old(name=None):
    """Its first day is over."""
    with db.session() as s:
        for b in s.query(Blast):
            if b.new_until and name in (None, b.name):
                b.new_until = "2020-01-01T00:00:00Z"
        planning.save(s)


def level(c, level, *ids, target="items"):
    r = c.post("/api/priority", json={"target": target, "ids": list(ids), "which": "post", "level": level})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_priority_that_is_set_after_making_the_blast_still_counts(c):
    """What happened on 2026-12-28: posts got 4 from their issue, the blast was made, then the posts were set to 1 one by one."""
    for n in (1, 2, 4):
        blast(c, f"l{n}", n)
    old()
    id_ = blast(c, "new", 5, 6)
    assert now(c) == ["l1", "l2", "l4", "new"]
    level(c, 1, item(c, 5))
    assert now(c) == ["l1", "l2", "new", "l4"]                        # 1 and 6: 3.5
    level(c, 1, item(c, 6))
    assert now(c) == ["l1", "new", "l2", "l4"]
    level(c, 4, id_, target="blasts")
    assert now(c) == ["l1", "l2", "l4", "new"]
    assert json.loads(planning.PATH.read_text())["manual_order"] == ["l1", "l2", "l4", "new"]


def test_after_its_first_day_a_priority_moves_nothing(c):
    for n in (2, 3, 4):
        blast(c, f"l{n}", n)
    old()
    assert "new_until" not in planning.PATH.read_text()
    level(c, 1, item(c, 4))
    assert now(c) == ["l2", "l3", "l4"]


def test_a_new_blast_that_you_moved_stays(c):
    for n in (2, 3, 4):
        blast(c, f"l{n}", n)
    move(c, "l4", 2)
    level(c, 1, item(c, 4))
    assert now(c) == ["l2", "l4", "l3"]


def test_a_new_blast_doesnt_undo_your_moves_of_others(c):
    for name in "abc":
        blast(c, name, 3)
    old("a")
    move(c, "a", 3)
    sync.run()
    c.patch(f"/api/blasts/{seen(c)[0]}", json={"description": "changed"})
    assert now(c) == ["b", "c", "a"]


def test_a_blast_can_be_made_with_its_priority(c):
    blast(c, "l2", 2)
    r = c.post("/api/blasts", json={"name": "urgent", "items": [item(c, 5), item(c, 6)], "post_priority": 1})
    assert r.status_code == 200 and now(c) == ["urgent", "l2"]
    assert {i["post_priority"] for i in r.json()["data"]["items"] if i["id"] in (item(c, 5), item(c, 6))} == {1}
    assert c.post("/api/blasts", json={"name": "x", "post_priority": 9}).status_code == 422


def desk(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["desk", *args])
    try:
        cli.main()
    except SystemExit as e:
        assert not e.code, e.code


def test_the_command_line_places_blasts_too(c, monkeypatch):
    for n in (1, 2, 4):
        blast(c, f"l{n}", n)
    old()
    desk(monkeypatch, "blast", "new", "posts/p5/blog-post.md", "posts/p6/blog-post.md")
    assert now(c) == ["l1", "l2", "l4", "new"]
    for n in (5, 6):
        desk(monkeypatch, "set", f"posts/p{n}/blog-post.md", "--priority", "1")
    assert now(c) == ["l1", "new", "l2", "l4"]
    desk(monkeypatch, "blast", "at once", "posts/p3/blog-post.md", "--priority", "1")
    assert now(c) == ["l1", "new", "at once", "l2", "l4"]
    desk(monkeypatch, "blast", "at once", "posts/p3/blog-post.md", "--priority", "6")
    assert now(c) == ["l1", "new", "l2", "l4", "at once"]


def test_a_new_blast_is_still_new_in_another_database(c):
    for n in (1, 2, 4):
        blast(c, f"l{n}", n)
    old()
    blast(c, "new", 6)
    db._engine.dispose()
    db._engine = None
    for f in db.DATA.glob("content.db*"):
        f.unlink()
    db.migrate()
    sync.run()
    assert now(c) == ["l1", "l2", "l4", "new"]
    level(c, 1, item(c, 6))
    assert now(c) == ["l1", "new", "l2", "l4"]


def status(c, value, *of):
    r = c.patch("/api/items", json={"ids": [item(c, n) for n in of], "status": value})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_finished_blast_goes_last_and_undo_brings_it_back(c):
    for name, of in (("a", [1, 2]), ("b", [3]), ("c", [4])):
        blast(c, name, *of)
    move(c, "c", 1)
    assert now(c) == ["c", "a", "b"]
    first = status(c, "posted", 1)
    assert now(c) == ["c", "a", "b"]                                  # one of its two is still to go out
    r = status(c, "posted", 2)
    assert now(c) == ["c", "b", "a"]
    blast(c, "new", 6)
    assert now(c) == ["c", "b", "new", "a"]                           # a new one comes before what's finished
    assert names(move(c, "a", 1).json()["data"]) == ["c", "b", "new", "a"]
    assert names(move(c, "c", 99).json()["data"]) == ["b", "new", "c", "a"]
    d = c.post("/api/undo", json={"undo": r["undo"]}).json()["data"]
    assert names(d) == ["b", "a", "new", "c"]                         # its old place, 2
    c.post("/api/undo", json={"undo": first["undo"]})
    i = next(i for i in c.get("/api/data").json()["items"] if i["id"] == item(c, 1))
    assert i["status"] == "draft" and i["posted_at"] is None


def test_several_finished_at_once_come_back_together(c):
    for n in range(1, 6):
        blast(c, f"b{n}", n)
    r = status(c, "posted", 1, 2, 4)
    assert now(c) == ["b3", "b5", "b1", "b2", "b4"]
    assert json.loads(planning.PATH.read_text())["manual_order"] == now(c)
    c.post("/api/undo", json={"undo": r["undo"]})
    assert now(c) == ["b1", "b2", "b3", "b4", "b5"]


def test_dragged_blasts_dont_pull_new_ones_along():
    assert order.spot([], 3) == 0
    assert order.spot([2, 2, 3, 3, 4], 3) == 4
    assert order.spot([2, 2, 3, 3, 4, 4, 4, 2], 3) == 4               # a 2 at the bottom
    assert order.spot([4, 2, 2, 3, 4], 3) == 4                        # a 4 on top
    assert order.spot([2, 3, order.NONE], order.NONE) == 3


def test_many_random_changes_keep_the_numbers_whole(c):
    """The numbers are always 1 to n, and only the blast that was moved changes places with the others."""
    rnd = random.Random(7)
    for step in range(60):
        have = now(c)
        what = rnd.choice(["add", "move", "move", "delete"]) if len(have) > 3 else "add"
        if what == "add":
            blast(c, f"n{step}", rnd.randint(1, 6))
            assert [x for x in now(c) if x != f"n{step}"] == have
        elif what == "move":
            name, to = rnd.choice(have), rnd.randint(1, len(have))
            after = names(move(c, name, to).json()["data"])
            assert after.index(name) == to - 1 and [x for x in after if x != name] == [x for x in have if x != name]
        else:
            name = rnd.choice(have)
            c.delete(f"/api/blasts/{next(b['id'] for b in c.get('/api/data').json()['blasts'] if b['name'] == name)}")
            assert now(c) == [x for x in have if x != name]
        assert json.loads(planning.PATH.read_text())["manual_order"] == [b["slug"] for b in sorted(c.get("/api/data").json()["blasts"], key=lambda b: b["manual"])]


def test_two_orders_from_two_computers():
    m = backup.merge_order
    assert m(["a", "b", "c"], ["c", "a", "b"], ["b", "a", "c", "d"]) == ["c", "a", "b"]        # moved here: this one counts
    assert m(["a", "b", "c"], ["a", "new", "b", "c"], ["b", "a", "c"]) == ["b", "a", "c"]      # only added here: the other
    assert m([], ["a"], []) == ["a"]


def test_an_order_from_git_with_mistakes_in_it(c):
    for n in "abcd":
        blast(c, n, 3)
    d = json.loads(planning.PATH.read_text())
    d["manual_order"] = ["d", "gone", "b", "d", "a"]                    # one twice, one unknown, one missing
    planning.PATH.write_text(json.dumps(d))
    sync.run()
    assert now(c) == ["d", "b", "a", "c"]
    assert (REPO / "content-desk/planning.json").read_text().count('"c"') >= 1
