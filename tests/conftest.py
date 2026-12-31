import glob
import importlib.util
import os
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="desk-test-")).resolve()
os.environ.update(DESK_REPO=str(ROOT / "repo"), DESK_DATA=str(ROOT / "data"), DESK_NO_GITHUB="1")
os.environ.pop("DESK_CHAT_MODEL", None)
# The web version's tests need its packages: `uv run --extra web pytest`.
if not all(importlib.util.find_spec(m) for m in ("psycopg", "argon2", "cryptography", "jwt")):
    collect_ignore = ["web"]
SETTINGS = """github: sam/content
name: Sam
hide_label: content-desk
folders: [videos/*, scripts, posts/*]
video_folders: [videos/*]
script_folders: [scripts]
not_content: [docs/*, tools/*]
commit_as: {name: Sam Doe, email: sam@example.com}
"""
(ROOT / "repo/content-desk").mkdir(parents=True)
(ROOT / "repo/content-desk/config.yml").write_text(SETTINGS)

import pytest
from sqlalchemy import select

from desk import db, github, space
from desk.models import Base

from desk.web import schema, team
from desk.web.schema import Trash


class Place:
    """A path in the content folder, whether that's a folder or a team's tables. So the tests are the same for both."""

    def __init__(self, path=""):
        self.path = path

    disk = property(lambda self: ROOT / "repo" / self.path)
    files = property(lambda self: None if space.local() is DISK else space.local().files)
    __truediv__ = lambda self, more: Place(f"{self.path}/{more}".lstrip("/"))
    __str__ = __fspath__ = lambda self: str(self.disk)

    def read_text(self):
        return self.files.read(self.path) if self.files else self.disk.read_text()

    def write_text(self, text):
        if self.files:
            self.files.write(self.path, text)
        else:
            self.disk.parent.mkdir(parents=True, exist_ok=True)
            self.disk.write_text(text)

    def exists(self):
        return self.files.exists(self.path) if self.files else self.disk.exists()

    def unlink(self):
        self.files.delete(self.path) if self.files else self.disk.unlink()

    def rename(self, to):
        if not self.files:
            return self.disk.rename(to.disk)
        for p in self.files.list([self.path]):
            self.files.write(to.path + p[len(self.path):], self.files.read(p))
            self.files.delete(p)


REPO = Place()
PLAN = REPO / "content-desk/planning.json"
DISK = space.local()
POSTS = """# Social posts

## LinkedIn

*Not posted yet.*

A post about feature A.

It has [article link] in it.

## X / Bluesky

```text
Short text for both.
```

Count again.

## Sources

Not a post.
"""
ARTICLE = """# Feature A

*Draft, not published. Check the end.*

*Made with AI agents.*

Body text.

## A heading

```python
# not a heading
```

## Before publishing

- [ ] Check
"""


class FakeGithub:
    """Answers like GitHub does, and counts the calls."""

    def __init__(self):
        self.calls = []
        self.issues = {}
        self.sent = []
        self.error = None

    def add(self, number, *labels, title=None, at="2026-12-01T00:00:00Z", state="OPEN"):
        self.issues[number] = {"id": f"I{number}", "number": number, "title": title or f"Idea {number}", "body": "", "state": state, "url": f"https://github.com/x/{number}", "createdAt": at, "updatedAt": at,
                               "labels": {"nodes": [{"id": f"L{n}", "name": n, "color": "ffffff", "description": "Project: x" if n == "garden" else ""} for n in labels]},
                               "projectItems": {"nodes": [{"id": f"PI{number}", "project": {"id": "P8"}, "fieldValueByName": None}]}}

    def pull(self, since=None):
        self.calls.append(since)
        if self.error:
            raise github.GithubError(self.error)
        return sorted((i for i in self.issues.values() if not since or i["updatedAt"] >= since), key=lambda i: i["updatedAt"]), 1

    def settings(self, board_ids):
        names = [p + w for p in ("priority:", "post-priority:") for w in ("very-high", "high", "mid-high", "mid", "mid-low", "low")]
        return {"repo": "R", "labels": {n: f"L{n}" for n in names}, "boards": {"P8": {"field": "F", "title": "All", "options": [{"id": "Ohigh", "name": "high"}, {"id": "Olow", "name": "low"}]}}}

    def send(self, changes):
        if self.error:
            raise github.GithubError(self.error)
        for c in changes:
            have = self.issues[c["number"]]["labels"]["nodes"]
            have[:] = [x for x in have if x["id"] not in c["remove"]] + [{"id": x, "name": x[1:], "color": "ffffff", "description": ""} for x in c["add"]]
        self.sent.append([{k: c[k] for k in ("number", "add", "remove", "boards")} for c in changes])


def write(path, text):
    (REPO / path).write_text(text)
    return REPO / path


def trash():
    """The texts in it."""
    if space.local() is DISK:
        return [p.read_text() for p in (ROOT / "data/trash").iterdir()]
    with db.session() as s:
        return list(s.scalars(select(Trash.text)))


def new_database():
    """An empty one, as on another computer. The files stay."""
    if space.local() is not DISK:
        with db.session() as s:
            for table in reversed(Base.metadata.sorted_tables):
                s.execute(table.delete())
        return
    DISK.close()
    for f in DISK.data.glob("content.db*"):
        f.unlink()
    db.migrate()


# ---------- Postgres ----------
def programs():
    """Where initdb is. Linux keeps it out of the PATH."""
    found = [shutil.which("initdb"), *sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"), reverse=True)]
    return next((Path(x).parent for x in found if x), None)


@pytest.fixture(scope="session")
def pg_url():
    """TEST_DATABASE_URL, or a server of our own for this run: no port, only a socket in a temporary folder."""
    if url := os.environ.get("TEST_DATABASE_URL"):
        yield url
        return
    if not (bin_ := programs()):
        pytest.skip("Postgres isn't installed")
    home = Path(tempfile.mkdtemp(prefix="pg-"))
    run = lambda *a: subprocess.run([str(x) for x in a], check=True, capture_output=True, env={**os.environ, "LC_ALL": "C"})
    # It sorts by language, as many servers do: the app's own order may not depend on that.
    run(bin_ / "initdb", "-D", home / "db", "-U", "desk", "-A", "trust", "-E", "UTF8", "--no-sync", "--locale=C", "--locale-provider=icu", "--icu-locale=en")
    run(bin_ / "pg_ctl", "-D", home / "db", "-w", "-l", home / "log", "-o", f"-k {home} -c listen_addresses= -c fsync=off -c synchronous_commit=off -c full_page_writes=off", "start")
    try:
        yield f"postgresql://desk@/postgres?host={home}"
    finally:
        run(bin_ / "pg_ctl", "-D", home / "db", "-m", "immediate", "stop")
        shutil.rmtree(home, ignore_errors=True)


@pytest.fixture(scope="session")
def pg(pg_url):
    engine = schema.connect(pg_url)
    space.web_only(False)
    yield engine
    engine.dispose()


@pytest.fixture
def new_team(pg):
    """Makes teams, and removes them again."""
    made = []

    def make():
        made.append(random.randrange(10**6, 10**9))
        with pg.begin() as con:
            schema.create(con, made[-1])
        return made[-1]
    yield make
    for id_ in made:
        schema.drop(pg, id_)


def pytest_configure(config):
    config.addinivalue_line("markers", "disk_only: about git, SQLite or the chat on your own computer. The other tests run for a team on the web too")


def pytest_generate_tests(metafunc):
    if "kind" in metafunc.fixturenames:
        metafunc.parametrize("kind", ["disk"] if metafunc.definition.get_closest_marker("disk_only") else ["disk", "web"])


@pytest.fixture
def kind():
    return "disk"


FILES = {"content-desk/config.yml": SETTINGS, "posts/a/blog-post.md": ARTICLE, "posts/a/social-posts.md": POSTS, "posts/a/content.yml": "issues: [1]\n",
         "posts/b/blog-post.md": "# Feature B\n\nText B is long enough to be recognized again after it moves.\n"}


@pytest.fixture
def gh(kind, monkeypatch, request):
    if kind == "web":
        here = team.open_space(request.getfixturevalue("pg"), request.getfixturevalue("new_team")())
        monkeypatch.setattr(space, "local", lambda: here)       # for the tests' own threads too
        monkeypatch.setattr(db, "migrate", lambda: None)
        for path, text in FILES.items():
            write(path, text)
        here.files.commit(list(FILES), "x")
    else:
        subprocess.run(["rm", "-rf", str(REPO), str(ROOT / "data")], check=True)
        (ROOT / "repo").mkdir()
        subprocess.run(["git", "init", "-q", str(REPO)], check=True)
        for path, text in FILES.items():
            write(path, text)
        subprocess.run(["git", "-C", str(REPO), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(REPO), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"], check=True)
        new_database()
    f = FakeGithub()
    f.add(1, "priority:high", "garden")
    f.add(2, "priority:low", at="2026-12-02T00:00:00Z")
    monkeypatch.setattr(github, "issues", f.pull)
    monkeypatch.setattr(github, "settings", f.settings)
    monkeypatch.setattr(github, "change_labels", f.send)
    return f
