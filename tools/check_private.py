#!/usr/bin/env python3
"""Stops a push that holds something private. Git runs it before each push, after: git config core.hooksPath .githooks

It reads every line and commit message that would be new on GitHub, and refuses:
- email addresses, also those of the commits, except example.com and GitHub's noreply ones
- paths with somebody's user name, keys and tokens (with gitleaks too, if that's installed)
- databases, .env files, and a config.yml or planning.json that isn't in example/
- the words in ~/.config/content-desk/private-words.txt, one on each line: names of people, clients or private projects
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

WORDS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "content-desk/private-words.txt"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I)
FINE = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org)|users\.noreply\.github\.com)$|^noreply@github\.com$|^git@github\.com$", re.I)
SHAPES = {
    "a path with a user name": re.compile(r"(?:/Users|/home)/(?!runner\b|you\b|sam\b)[\w.-]+"),
    "a key or token": re.compile(r"\b(?:sk-[\w-]{20,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|xox[abprs]-[\w-]{10,}|hf_[A-Za-z]{30,})|-----BEGIN [A-Z ]*PRIVATE KEY"),
}
FILES = re.compile(r"(^|/)\.env(?!\.example)|\.(db|sqlite3?|pem|p12)(-\w+)?$|(^|/)(AGENTS|CLAUDE)\.local\.md$|^(?!example/)(.*/)?(planning\.json|config\.yml)$")
NONE = "0" * 40


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout.decode("utf-8", "replace")


def wrong(text: str, words: list[str]) -> list[str]:
    out = [f"an email address ({m})" for m in EMAIL.findall(text) if not FINE.search(m)]
    out += [name for name, shape in SHAPES.items() if shape.search(text)]
    return out + [f"the private word {w!r}" for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.I)]


def check(commits: list[str], words: list[str]) -> list[str]:
    bad = []
    for c in commits:
        who, message = git("show", "-s", "--format=%ae%n%ce%x00%B", c).split("\0", 1)
        bad += [f"{c[:8]} its author or committer: {x}" for x in wrong(who, [])] + [f"{c[:8]} its message: {x}" for x in wrong(message, words)]
        name, n = "", 0
        for line in git("-c", "core.quotepath=off", "show", "--format=", "--no-ext-diff", "--no-renames", "-U0", "-m", "--first-parent", c).splitlines():
            if line.startswith("diff --git "):
                name = line.rsplit(" b/", 1)[-1]
            elif line.startswith("+++ "):
                continue
            elif m := re.match(r"@@ -\S+ \+(\d+)", line):
                n = int(m[1]) - 1
            elif line.startswith("+"):
                n += 1
                bad += [f"{c[:8]} {name}:{n}: {x}" for x in wrong(line[1:], words)]
        for path in git("-c", "core.quotepath=off", "diff-tree", "--root", "-r", "--no-commit-id", "--name-only", "--diff-filter=d", "-m", c).splitlines():
            bad += [f"{c[:8]} {path}: this file doesn't belong in a public repo"] if FILES.search(path) else []
            bad += [f"{c[:8]} {path}: its name has {x}" for x in wrong(path, words)]
    return list(dict.fromkeys(bad))


def main() -> None:
    words = [w.strip() for w in WORDS.read_text().splitlines() if w.strip() and not w.startswith("#")] if WORDS.exists() else []
    if "--all" in sys.argv:
        commits = git("rev-list", "--all").split()
    else:                                             # what git tells a pre-push hook: local ref, local id, remote ref, remote id
        commits = []
        for row in sys.stdin.read().splitlines():
            _, new, _, old = row.split()
            if new != NONE:
                commits += git("rev-list", new, *([f"^{old}"] if old != NONE and subprocess.run(["git", "cat-file", "-e", old], capture_output=True).returncode == 0 else ["--not", "--remotes"])).split()
    commits = list(dict.fromkeys(commits))
    bad = check(commits, words)
    if commits and shutil.which("gitleaks"):
        r = subprocess.run(["gitleaks", "git", "--no-banner", "--redact", "--exit-code", "9", "."], capture_output=True, text=True)
        bad += [f"gitleaks found something. Run: gitleaks git --redact -v .\n{r.stderr.strip()[-400:]}"] if r.returncode else []
    if bad:
        print("Not pushed. This would become public:", *(f"  {x}" for x in bad[:40]), *([f"  ... and {len(bad) - 40} more"] if len(bad) > 40 else []), sep="\n", file=sys.stderr)
        sys.exit(1)
    print(f"Nothing private found in {len(commits)} commits ({len(words)} private words)")


if __name__ == "__main__":
    main()
