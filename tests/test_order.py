import json
import random

import pytest
from conftest import REPO, write
from fastapi.testclient import TestClient

from desk import backup, db, order, planning, sync
from desk.api import app
from desk.models import Item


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
            b.manual, b.waiting = None, False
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
    assert now(c) == ["two", "l2", "l3", "one", "l4"]                 # it has its place now: priorities don't move it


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
