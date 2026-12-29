"""GitHub over HTTPS: files, commits, and the calls of desk/github.py. No git and no `gh`, because a server keeps no folder."""
from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timezone
from typing import Callable, Iterator
from urllib.parse import quote

import httpx

from .. import github
from ..github import GithubError
from ..space import Problem
from .provider import Entry, Listing, Moved

API = "https://api.github.com"
AT_ONCE = 80                    # files in one call
BYTES_AT_ONCE = 2_000_000       # and how much text. GitHub stops a call after 10 seconds
DATED = 400                     # more new files than this get the date of the newest commit


class GithubApi:
    label = "GitHub"

    def __init__(self, repo: str, token: Callable[[], str], branch: str | None = None, client: httpx.Client | None = None):
        """`token` is asked before each call, so it can renew itself. `branch`: the repo's usual one if left out."""
        if not re.fullmatch(r"[\w-][\w.-]*/[\w.-]+", repo):
            raise Problem("A repo is written as owner/name")
        self.repo, self.token, self._branch = repo, token, branch
        self.client = client or httpx.Client(timeout=httpx.Timeout(60, connect=10))
        self.limits: dict[str, dict] = {}

    # ---------- one call ----------
    def call(self, method: str, path: str, accept: str = "application/vnd.github+json", **more) -> httpx.Response:
        try:
            r = self.client.request(method, API + path, follow_redirects=method == "GET", **more,
                                    headers={"Authorization": f"Bearer {self.token()}", "Accept": accept, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "content-desk"})
        except httpx.TimeoutException:
            raise GithubError("GitHub took too long to answer") from None
        except httpx.HTTPError:
            raise GithubError("GitHub can't be reached now") from None
        h = r.headers
        if "x-ratelimit-limit" in h:
            self.limits[h.get("x-ratelimit-resource", "core")] = {k: int(h.get(f"x-ratelimit-{k}") or 0) for k in ("limit", "remaining", "used", "reset")}
        if r.status_code in (403, 429) and (h.get("x-ratelimit-remaining") == "0" or "retry-after" in h or "rate limit" in r.text.lower()):
            raise GithubError("GitHub's rate limit is used up for now")
        if r.status_code == 401:
            raise GithubError("GitHub no longer accepts this connection. Connect the repo again")
        if r.status_code >= 500:
            raise GithubError("GitHub has a problem now. Try again later")
        return r

    def get(self, path: str) -> dict:
        r = self.call("GET", f"/repos/{self.repo}{path}")
        if r.status_code in (403, 404):
            raise GithubError(f"{self.repo} can't be read. It was renamed or removed, or the connection may no longer see it")
        return self.good(r).json()

    @staticmethod
    def good(r: httpx.Response) -> httpx.Response:
        if r.status_code == 200:
            return r
        try:
            said = str(r.json().get("message") or "")
        except (ValueError, AttributeError):
            said = ""
        raise GithubError(f"GitHub said: {said[:300] or f'error {r.status_code}'}")

    def ask(self, query: str, variables: dict) -> dict:
        return self.good(self.call("POST", "/graphql", json={"query": query, "variables": variables})).json()

    def graphql(self, query: str, variables: dict) -> dict:
        d = self.ask(query, variables)
        return github.checked(d, "" if d.get("data") is not None else "nothing")

    # ---------- reading ----------
    @property
    def branch(self) -> str:
        if not self._branch:
            self._branch = self.get("")["default_branch"]
        return self._branch

    @property
    def source(self) -> str:
        return f"github:{self.repo.lower()}@{self.branch}"

    def link(self, path: str) -> str:
        return f"https://github.com/{self.repo}/blob/{quote(self._branch or 'HEAD')}/{quote(path)}"

    def head(self) -> str:
        r = self.call("GET", f"/repos/{self.repo}/git/ref/heads/{quote(self.branch)}")
        if r.status_code == 409:                      # a repo without a commit
            return ""
        if r.status_code == 404:
            self.get("")                              # says so if it's the repo that can't be seen
            raise GithubError(f"{self.repo} has no branch {self.branch}")
        return self.good(r).json()["object"]["sha"]

    def list(self, since: str | None, head: str) -> Listing:
        """The whole tree in one call. Its hashes say what's new, so `since` isn't needed."""
        if not head:
            return Listing({})
        d = self.get(f"/git/trees/{head}?recursive=1")
        if d.get("truncated"):
            raise Problem(f"{self.repo} has too many files to read")
        # 120000 is a link to another file, and "commit" a repo in the repo: neither has contents of its own.
        return Listing({x["path"]: Entry(x.get("size", 0), x["sha"]) for x in d["tree"] if x["type"] == "blob" and x["mode"] != "120000"})

    @staticmethod
    def pages(files: dict[str, Entry]) -> Iterator[list[str]]:
        page, total = [], 0
        for path, e in files.items():
            if page and (len(page) >= AT_ONCE or total + e.size > BYTES_AT_ONCE):
                yield page
                page, total = [], 0
            page.append(path)
            total += e.size
        if page:
            yield page

    def read(self, files: dict[str, Entry], head: str) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for page in self.pages(files):
            parts = " ".join(f"f{n}:object(oid:{json.dumps(files[p].sha)}){{... on Blob{{text isBinary isTruncated}}}}" for n, p in enumerate(page))
            got = self.graphql("query($owner:String!,$name:String!){repository(owner:$owner,name:$name){" + parts + "}}", self.names())["repository"]
            for n, path in enumerate(page):
                b = got[f"f{n}"] or {}
                out[path] = self.whole(files[path].sha) if b.get("isTruncated") else None if b.get("isBinary") else b.get("text")
        return out

    def whole(self, sha: str) -> str | None:
        """GraphQL cuts a text off after half a megabyte or so."""
        try:
            return self.good(self.call("GET", f"/repos/{self.repo}/git/blobs/{sha}", accept="application/vnd.github.raw+json")).content.decode()
        except UnicodeDecodeError:
            return None

    def names(self) -> dict:
        owner, _, name = self.repo.partition("/")
        return {"owner": owner, "name": name}

    def dates(self, paths: list[str], head: str) -> dict[str, str]:
        """Each date is a search through the history, so there's a limit, and a failure isn't the end."""
        utc = lambda t: datetime.fromisoformat(t).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ask = lambda parts: self.graphql("query($owner:String!,$name:String!,$head:GitObjectID!){repository(owner:$owner,name:$name){object(oid:$head){... on Commit{committedDate " + parts + "}}}}", {**self.names(), "head": head})["repository"]["object"]
        out = dict.fromkeys(paths, utc(ask("")["committedDate"])) if paths else {}
        for n in range(0, len(paths) if len(paths) <= DATED else 0, 50):
            some = paths[n:n + 50]
            try:
                got = ask(" ".join(f"f{k}:history(first:1,path:{json.dumps(p, ensure_ascii=False)}){{nodes{{committedDate}}}}" for k, p in enumerate(some)))
            except GithubError:
                break
            out |= {p: utc(got[f"f{k}"]["nodes"][0]["committedDate"]) for k, p in enumerate(some) if got[f"f{k}"]["nodes"]}
        return out

    # ---------- writing ----------
    def commit(self, changes: dict[str, str | None], message: str, base: str) -> str:
        if not base:
            raise Problem(f"{self.repo} is empty. Add a first file on GitHub, then try again")
        head, _, body = message.partition("\n")
        d = self.ask("mutation($input:CreateCommitOnBranchInput!){createCommitOnBranch(input:$input){commit{oid}}}", {"input": {
            "branch": {"repositoryNameWithOwner": self.repo, "branchName": self.branch}, "expectedHeadOid": base,
            "message": {"headline": head, "body": body.strip()},
            "fileChanges": {"additions": [{"path": p, "contents": base64.b64encode(t.encode()).decode()} for p, t in changes.items() if t is not None],
                            "deletions": [{"path": p} for p, t in changes.items() if t is None]}}})
        if any(e.get("type") == "STALE_DATA" or "expected branch to point to" in e.get("message", "").lower() for e in d.get("errors", [])):
            raise Moved
        return github.checked(d, "" if d.get("data") is not None else "nothing")["createCommitOnBranch"]["commit"]["oid"]
