"""The `desk` command. Setting up and the demo come first, because the rest needs a content folder."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import settings


def git(folder: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, env={**os.environ, **(env or {})}).stdout.strip()


def init(args: list[str]) -> None:
    """Remembers the content folder, and puts a config.yml in it if it has none. Changes nothing that's there."""
    if len(args) != 1 or args[0].startswith("-"):
        sys.exit("Use: desk init <your content folder>")
    folder = Path(args[0]).expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"There's no folder {folder}")
    if git(folder, "rev-parse", "--show-toplevel") != str(folder):
        sys.exit(f"{folder} has to be the top folder of a git repo. Run `git init` there first")
    own = folder / settings.FOLDER
    own.mkdir(exist_ok=True)
    remote = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", git(folder, "remote", "get-url", "origin"))
    example = (Path(__file__).parent / "guides/new-config.yml").read_text()
    if remote:
        example = example.replace("# github: you/your-content", f"github: {remote[1]}")
    new = not (own / "config.yml").exists()
    for name, text in (("config.yml", example), ("blast-agent.md", (Path(__file__).parent / "guides/blast-agent.md").read_text())):
        if (own / name).exists():
            print(f"Kept  {own / name}")
        elif new:                          # a folder that's set up already may keep its guide elsewhere
            (own / name).write_text(text)
            print(f"Made  {own / name}")
    file = settings.USER_FILE
    file.parent.mkdir(parents=True, exist_ok=True)
    line = f"content: {str(folder)!r}\n"
    if file.exists() and file.read_text() != line:
        shutil.copy(file, file.with_suffix(".yml.old"))
    file.write_text(line)
    print(f"Made  {file}\n")
    if not settings.Settings.read(folder).github:
        print("To get ideas from GitHub issues, put your repo under `github:` in that config.yml.")
    print("Start the app with ./run.sh")


def demo() -> None:
    """The app on a copy of the example content. It leaves your own setup, and GitHub, alone."""
    home = settings.home("XDG_DATA_HOME", ".local/share").with_name("content-desk-demo")
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(settings.APP / "example", home / "content")
    git(home / "content", "init", "-q", "-b", "main")
    # A commit for each story, some days apart, so that they weren't all changed today.
    stories = sorted((home / "content/posts").iterdir(), key=lambda p: hashlib.sha256(p.name.encode()).digest())
    for n, path in enumerate([*stories, "."]):
        when = f"{int(time.time()) - (len(stories) - n) * 86400 * 5 // 2} +0000"
        git(home / "content", "add", "-A", "--", str(path))
        git(home / "content", "-c", "user.name=Demo", "-c", "user.email=demo@example.com", "commit", "-qm", "Example content", env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
    # Something to push to, so that Commit works here too.
    git(home, "clone", "-q", "--bare", str(home / "content"), str(home / "pushed.git"))
    git(home / "content", "remote", "add", "origin", str(home / "pushed.git"))
    git(home / "content", "push", "-q", "-u", "origin", "main")
    git(home / "content", "config", "user.name", "Demo")
    git(home / "content", "config", "user.email", "demo@example.com")
    os.environ.pop("DESK_NO_GITHUB", None)
    os.environ.update(DESK_REPO=str(home / "content"), DESK_DATA=str(home / "data"), DESK_ISSUES=str(settings.APP / "example/issues.json"))
    print(f"Example content, in {home}. Every start makes a new copy.\nCtrl+C stops it", flush=True)


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["init"]:
        return init(args[1:])
    if args[:1] == ["demo"]:
        demo()
        port = args[args.index("--port") + 1] if "--port" in args[:-1] else "8766"
        print(f"http://127.0.0.1:{port}", flush=True)
        sys.argv[1:] = ["serve", "--port", "8766", *args[1:]]
    from .cli import main as run
    run()


if __name__ == "__main__":
    main()
