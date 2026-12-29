import importlib.util
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="desk-test-")).resolve()
os.environ.update(DESK_REPO=str(ROOT / "repo"), DESK_DATA=str(ROOT / "data"), DESK_NO_GITHUB="1")
os.environ.pop("DESK_CHAT_MODEL", None)
# The web version's tests need its packages: `uv run --extra web pytest`.
if not all(importlib.util.find_spec(m) for m in ("psycopg", "argon2", "cryptography")):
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

from desk import db, github

REPO = ROOT / "repo"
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
    p = REPO / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


@pytest.fixture
def gh(monkeypatch):
    subprocess.run(["rm", "-rf", str(REPO), str(ROOT / "data")], check=True)
    REPO.mkdir()
    subprocess.run(["git", "init", "-q", str(REPO)], check=True)
    write("content-desk/config.yml", SETTINGS)
    write("posts/a/blog-post.md", ARTICLE)
    write("posts/a/social-posts.md", POSTS)
    write("posts/a/content.yml", "issues: [1]\n")
    write("posts/b/blog-post.md", "# Feature B\n\nText B is long enough to be recognized again after it moves.\n")
    subprocess.run(["git", "-C", str(REPO), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(REPO), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"], check=True)
    if db._engine:
        db._engine.dispose()
        db._engine = None
    db.migrate()
    f = FakeGithub()
    f.add(1, "priority:high", "garden")
    f.add(2, "priority:low", at="2026-12-02T00:00:00Z")
    monkeypatch.setattr(github, "issues", f.pull)
    monkeypatch.setattr(github, "settings", f.settings)
    monkeypatch.setattr(github, "change_labels", f.send)
    return f
