"""Teams in Postgres: apart from each other, moved in from a computer, and kept up to date."""
import subprocess
import threading
import time

import pytest
from conftest import DISK, FILES, REPO, ROOT, write
from sqlalchemy import event, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from desk import actions as A
from desk import db, planning, space, sync
from desk.models import Base, Item
from desk.web import schema, team
from desk.web.schema import Web


@pytest.fixture
def two(pg, new_team):
    space.web_only()
    yield [team.open_space(pg, new_team()) for _ in range(2)]
    space.web_only(False)


def fill(here, title):
    with space.use(here):
        here.files.write("posts/a/blog-post.md", f"# {title}\n\nText.\n")
        sync.run(offline=True)


def titles(here):
    with space.use(here), db.session() as s:
        return [i["title"] for i in A.data(s)["items"]]


@pytest.mark.important
def test_teams_dont_see_each_other(two):
    one, other = two
    fill(one, "One")
    fill(other, "Other")
    assert titles(one) == ["One"] and titles(other) == ["Other"]
    with space.use(one), db.session() as s:
        s.scalars(select(Item)).one().title = "Changed"
        with pytest.raises(FileNotFoundError):
            one.files.delete("posts/b.md")
    one.files.write("posts/a/blog-post.md", "# Again\n\nText.\n")
    assert titles(one) == ["Changed"] and titles(other) == ["Other"] and other.files.read("posts/a/blog-post.md").startswith("# Other")


@pytest.mark.important
def test_without_a_team_nothing_works(pg, two):
    with pytest.raises(space.NoSpace):
        with db.session():
            pass
    with pytest.raises(space.NoSpace):
        sync.run()
    with Session(pg) as s, pytest.raises(ProgrammingError, match="does not exist"):       # nor past the space: there's no such table
        s.scalars(select(Item)).all()
    for bad in ("1", 0, -1, True, 1.0):
        with pytest.raises(ValueError):
            team.open_space(pg, bad)


def test_what_fails_leaves_nothing_also_not_in_the_files(two):
    one, _ = two
    fill(one, "One")
    with space.use(one), pytest.raises(RuntimeError):
        with db.session() as s:
            one.files.write("posts/a/new.md", "x")
            s.scalars(select(Item)).one().title = "Changed"
            raise RuntimeError
    assert titles(one) == ["One"] and not one.files.exists("posts/a/new.md")


def test_a_team_changes_one_thing_at_a_time_and_others_dont_wait(two):
    one, other = two
    fill(other, "Other")
    order, started = [], threading.Event()

    def slow():
        with one.session():
            started.set()
            time.sleep(0.4)
            order.append("first")

    def second():
        with one.session():
            order.append("second")
    a, b = threading.Thread(target=slow), threading.Thread(target=second)
    a.start()
    started.wait(5)
    b.start()
    assert titles(other) == ["Other"] and order == []
    a.join()
    b.join()
    assert order == ["first", "second"]


def test_a_page_takes_few_queries_however_much_there_is(two, pg):
    one, _ = two
    n = []
    event.listen(pg, "before_cursor_execute", count := lambda *a: n.append(a[2]))
    try:
        took = []
        for many in (3, 60):
            for k in range(many):
                one.files.write(f"posts/p{k}/blog-post.md", f"# Post {k}\n\nText of {k}, long enough to know again.\n")
                one.files.write(f"videos/v{k}/video.json", '{"title": "V", "format": "wide"}')
            with space.use(one):
                sync.run(offline=True)
                with db.session() as s:
                    ids = [i.id for i in A.live(s)]
                    for k in range(many // 3):
                        A.add_blast(s, f"b{k}", items=ids[k::7])
                    planning.save(s)
            fresh = team.open_space(pg, one.id)
            n.clear()
            titles(fresh)
            took.append(len(n))
        assert took[1] <= took[0] + 2 and took[1] < 30, took
        fresh = team.open_space(pg, one.id)
        n.clear()
        with space.use(fresh), db.session() as s:
            planning.load(s)
            A.set_priority(s, "items", ids[:20], "post", 2)
            planning.save(s)
        assert len(n) < 60, n
    finally:
        event.remove(pg, "before_cursor_execute", count)


# ---------- the schema ----------
def columns(pg, id_):
    with pg.connect() as con:
        return sorted(con.execute(text("SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns WHERE table_schema = :n"), {"n": schema.name(id_)}).all())


@pytest.mark.important
def test_an_older_schema_is_brought_up_to_date(pg, new_team):
    old, new = new_team(), new_team()
    with pg.begin() as con:
        con.execute(text(f"ALTER TABLE {schema.name(old)}.items DROP COLUMN title_set, DROP COLUMN notes, DROP COLUMN scheduled_on, DROP COLUMN scheduled_time"))
        con.execute(text(f"DROP TABLE {schema.name(old)}.comments, {schema.name(old)}.posting"))
        con.execute(text(f"UPDATE {schema.name(old)}.alembic_version SET version_num = '0006'"))
    assert schema.migrate(pg) == [old] and schema.migrate(pg) == []
    assert columns(pg, old) == columns(pg, new)
    assert {t for t, *_ in columns(pg, new)} == {*Base.metadata.tables, *Web.metadata.tables, "alembic_version"}


@pytest.mark.important
def test_a_newer_schema_does_not_stop_the_server(pg, new_team):
    """What went wrong: the database had been updated, and the version that was still online couldn't start any more."""
    id_ = new_team()
    with pg.begin() as con:
        con.execute(text(f"UPDATE {schema.name(id_)}.alembic_version SET version_num = '9999'"))
    assert id_ not in schema.migrate(pg)
    with pg.connect() as con:
        assert con.scalar(text(f"SELECT version_num FROM {schema.name(id_)}.alembic_version")) == "9999"


def test_a_team_and_its_schema_come_together_or_not_at_all(pg):
    with pytest.raises(RuntimeError), pg.begin() as con:
        schema.create(con, 999)
        assert con.get_execution_options().get("schema_translate_map") is None
        raise RuntimeError
    with pg.connect() as con:
        assert 999 not in schema.teams(con)


# ---------- moving in ----------
@pytest.mark.disk_only
@pytest.mark.important
def test_moving_in_from_a_computer(gh, two, monkeypatch):
    space.web_only(False)
    write("posts/a/pic.png", "not really")
    write("posts/ü/blog-post.md", "# Umlaut\n\nA text with ünusual letters.\n")
    git = lambda *a: subprocess.run(["git", "-C", str(REPO), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True, text=True).stdout
    git("add", "-A")
    git("commit", "-qm", "more")
    sync.run()
    with db.session() as s:
        items = A.live(s)
        gone = A.add_blast(s, "Gone", items=[items[0].id])
        A.add_blast(s, "Launch", "About", [items[1].id, items[0].id], "devs", None, 3)
        planning.save(s)
        s.delete(gone)
        A.update_items(s, [items[2].id], {"status": "posted", "url": "https://example.com/1"})
        planning.save(s)
    write("posts/b/blog-post.md", "# Feature B\n\nChanged, not committed.\n")
    write("posts/a/loose.md", "New.\n")
    (REPO / "posts/a/content.yml").unlink()
    write("posts/a/new.png", "left out")
    sync.run()

    def all_of(s):
        d = A.data(s)
        for i in d["items"]:
            i.pop("updated_at")                 # of a changed file it's to the second
        return {k: d[k] for k in ("items", "blasts", "issues", "labels", "coverage")}
    with db.session() as s:
        before = all_of(s)
    DISK.close()                                # as a copy of the database would be
    status = git("status", "--porcelain")
    one, other = two
    n = team.load_local(one, ROOT / "repo", ROOT / "data/content.db")
    assert git("status", "--porcelain") == status
    assert n["items"] == len(before["items"]) and n["uncommitted texts"] == 4 and n["uncommitted others, left out"] == 1     # with planning.json
    space.web_only()
    for again in range(2):
        with space.use(one), db.session() as s:
            now = all_of(s)
            before["coverage"]["files"] -= bool(again)          # the picture that isn't committed
            assert now == before
        with space.use(one):
            sync.run(force=True, offline=True)
    assert {f["path"]: f["kind"] for f in one.files.uncommitted(["posts"])} == {"posts/b/blog-post.md": "changed", "posts/a/loose.md": "new", "posts/a/content.yml": "deleted"}
    with space.use(one), db.session() as s:     # the next ones come after what's there
        b = A.add_blast(s, "Next")
        planning.save(s)
        assert b.number == 3 and b.id > max(x["id"] for x in before["blasts"])
    with pytest.raises(space.Problem, match="isn't empty"):
        team.load_local(one, ROOT / "repo", ROOT / "data/content.db")
    assert titles(other) == []


@pytest.mark.disk_only
def test_moving_in_and_then_connecting(gh, two, pg):
    from fake_github import FakeApi
    from test_provider import connected
    space.web_only(False)
    sync.run()
    DISK.close()
    team.load_local(two[0], ROOT / "repo", ROOT / "data/content.db")
    hub = FakeApi(FILES)
    space.web_only()
    there = connected(pg, two[0].id, hub)
    team.pull(there)
    assert there.files.uncommitted(["posts"]) == [] and len(titles(there)) == 5 and not any(x.startswith("read") for x in hub.asked)     # the same contents: nothing to read
    assert team.flush(there)["committed"]
