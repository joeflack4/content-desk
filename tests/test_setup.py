"""Setting up: `desk init`, the demo's content, and the limits of the settings file."""
import json
import os
import shutil
import subprocess
import sys

import pytest
from conftest import SETTINGS, write

from desk import scan, settings, sync


def desk(home, *args, **env):
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("DESK_", "XDG_"))}
    return subprocess.run([sys.executable, "-m", "desk.start", *args], capture_output=True, text=True, cwd=settings.APP, env={**keep, "HOME": str(home), **env})


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "my content"
    f.mkdir()
    subprocess.run(["git", "init", "-q", str(f)], check=True)
    subprocess.run(["git", "-C", str(f), "remote", "add", "origin", "git@github.com:sam/words.git"], check=True)
    return f


def test_init_makes_what_is_missing_and_keeps_the_rest(tmp_path, folder):
    r = desk(tmp_path, "init", str(folder))
    assert r.returncode == 0, r.stderr
    own = folder / "content-desk"
    assert settings.Settings.read(folder).github == "sam/words" and (own / "blast-agent.md").exists()
    (own / "config.yml").write_text("name: Mine\n")
    assert desk(tmp_path, "init", str(folder)).returncode == 0 and (own / "config.yml").read_text() == "name: Mine\n"
    p = folder / "posts/one/social-posts.md"
    p.parent.mkdir(parents=True)
    p.write_text("# One\n\n## LinkedIn\n\nHello.\n")
    r = desk(tmp_path, "sync")                         # no github in the settings now: files only
    assert r.returncode == 0 and "1 written posts" in r.stdout and "Posts without an issue: 0" in r.stdout, r.stdout + r.stderr
    assert (own / "planning.json").exists() and (tmp_path / ".local/share/content-desk/content.db").exists()


def test_init_needs_the_top_of_a_git_repo(tmp_path, folder):
    (folder / "sub").mkdir()
    for f in (tmp_path / "none", folder / "sub"):
        assert desk(tmp_path, "init", str(f)).returncode == 1
    assert not (tmp_path / ".config").exists()


def test_without_setup_it_says_what_to_do(tmp_path):
    r = desk(tmp_path, "sync")
    assert r.returncode == 1 and "desk init" in r.stderr and "Traceback" not in r.stderr


def test_the_demo_shows_every_feature_and_never_asks_github(tmp_path):
    """The example content is what screenshots and videos are made from, so it has to stay whole."""
    f = tmp_path / "content"
    shutil.copytree(settings.APP / "example", f)
    subprocess.run(["git", "init", "-q", str(f)], check=True)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/gh").write_text('#!/bin/sh\ntouch "$HOME/asked"\nexit 1\n')
    (tmp_path / "bin/gh").chmod(0o755)
    env = {"DESK_REPO": str(f), "DESK_ISSUES": str(f / "issues.json"), "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"}
    r = desk(tmp_path, "sync", "--push", **env)
    assert r.returncode == 0, r.stderr
    look = "import json; from desk import db, actions\nwith db.session() as s: print(json.dumps(actions.data(s), default=str))"
    rest = {k: v for k, v in os.environ.items() if not k.startswith("DESK_")}
    r = subprocess.run([sys.executable, "-c", look], cwd=settings.APP, capture_output=True, text=True, env={**rest, "DESK_DATA": str(tmp_path / ".local/share/content-desk"), **env})
    d = json.loads(r.stdout)
    assert not (tmp_path / "asked").exists() and d["github"]["error"] is None and d["github"]["waiting"] == 0
    items, keys = d["items"], {i["key"] for i in d["items"]}
    known = json.loads((settings.APP / "example/content-desk/planning.json").read_text())
    assert {*known["items"], *(k for b in known["blasts"] for k in b["items"])} <= keys        # nothing points at a post that isn't there
    assert {i["platform"] for i in items} == {"medium", "linkedin", "x", "bluesky", "youtube", "none"}
    assert {i["status"] for i in items} >= {"draft", "ready", "unlisted", "posted"} and {i["kind"] for i in items} >= {"article", "post", "thread", "video", "short"}
    assert {i["audience"] for i in items} == {b["audience"] for b in d["blasts"]} == {"users", "devs"} and len({i["number"] for i in items}) == len(items)
    assert any(i["gaps"] for i in items) and sum(i["over_limit"] for i in items) == 1 and any(len(i["blasts"]) == 2 for i in items)
    c = d["coverage"]
    assert c["unlinked_items"] and c["unclaimed_files"] and c["ideas_without_content"] and not c["unknown_issues"]
    assert {x["group"] for x in d["labels"]} >= {"project", "format", "type", "topic"}


@pytest.mark.disk_only
def test_a_wrong_setting_is_named(gh):
    write("content-desk/config.yml", "gihub: sam/content\n")
    with pytest.raises(SystemExit, match="unknown setting gihub"):
        scan.Config.load()
    write("content-desk/config.yml", "github: content\n")
    with pytest.raises(SystemExit, match="owner/repo"):
        scan.Config.load()


def test_a_changed_setting_counts_at_the_next_sync(gh):
    sync.run()
    write("content-desk/config.yml", SETTINGS + "projects: {posts/b: second}\n")
    assert sync.run()["files"]["read"] == 4
    from test_desk import B, state
    assert state()[0][B]["project"] == "second"
