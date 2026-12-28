"""Setting up: `desk init`, the demo's content, and the limits of the settings file."""
import json
import os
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


def test_the_example_is_read_as_posts(tmp_path):
    import shutil
    f = tmp_path / "content"
    shutil.copytree(settings.APP / "example", f)
    subprocess.run(["git", "init", "-q", str(f)], check=True)
    r = desk(tmp_path, "list", DESK_REPO=str(f), DESK_NO_GITHUB="1")
    assert r.returncode == 0
    r = desk(tmp_path, "sync", DESK_REPO=str(f), DESK_NO_GITHUB="1")
    assert "6 written posts, 1 videos, 0 clips, 2 blasts" in r.stdout and "belong to no post: 0" in r.stdout, r.stdout + r.stderr
    known = json.loads((f / "content-desk/planning.json").read_text())
    listed = desk(tmp_path, "list", DESK_REPO=str(f)).stdout
    assert all(k in listed for k in [*known["items"], *(k for b in known["blasts"] for k in b["items"])])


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
