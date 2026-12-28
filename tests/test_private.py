"""The check before a push. Private things are put together here from parts, so that this file passes it too."""
import os
import subprocess
import sys

import pytest

from desk.settings import APP

AT = "@"


@pytest.fixture
def repo(tmp_path):
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path / "config"), "GIT_CONFIG_GLOBAL": "/dev/null"}
    (tmp_path / "config/content-desk").mkdir(parents=True)
    (tmp_path / "config/content-desk/private-words.txt").write_text("# names\nSecret Client\n")
    at = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(at)], check=True)

    def push(path="a.txt", text="Hello\n", email="sam@example.com", message="A change", args=("--all",), given=None):
        (at / path).parent.mkdir(parents=True, exist_ok=True)
        (at / path).write_text(text)
        subprocess.run(["git", "add", "-A", "-f"], cwd=at, check=True)
        subprocess.run(["git", "-c", "user.name=Sam", "-c", f"user.email={email}", "commit", "-qm", message], cwd=at, check=True, env=env)
        return subprocess.run([sys.executable, str(APP / "tools/check_private.py"), *args], cwd=at, env=env, input=given and given(at), capture_output=True, text=True)
    return push


def test_ordinary_work_passes(repo):
    r = repo(text="Write to sam@example.com, or see /Users/you/content\n")
    assert r.returncode == 0, r.stderr
    assert repo(text="Fine", email=f"me{AT}gmail.com").returncode == 0      # who made a commit is meant to be public


@pytest.mark.parametrize("change", [
    {"text": f"mail me{AT}gmail.com"}, {"text": "/Users/" + "jane/notes"}, {"text": "sk-" + "a1B2" * 8}, {"text": "For secret client only"}, {"path": "Secret Client.md"},
    {"path": "content.db"}, {"path": "content-desk/planning.json"}, {"path": ".env"}, {"message": "For Secret Client"}])
def test_private_things_are_refused(repo, change):
    r = repo(**change)
    assert r.returncode == 1 and "would become public" in r.stderr


def test_taking_it_out_again_is_not_enough(repo):
    repo(text="Secret Client")
    assert repo(text="Nothing").returncode == 1               # it's still in the history


def test_a_push_checks_only_what_is_new(repo):
    head = lambda at, ref: subprocess.run(["git", "rev-parse", ref], cwd=at, capture_output=True, text=True).stdout.strip()
    repo(text="Secret Client")
    given = lambda at: f"refs/heads/main {head(at, 'HEAD')} refs/heads/main {head(at, 'HEAD~1')}\n"
    assert repo(text="Fine", args=(), given=given).returncode == 0
    assert repo(text="Secret Client again", args=(), given=given).returncode == 1
