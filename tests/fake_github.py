"""GitHub over HTTPS, as far as desk/web/github_api.py uses it. It checks the queries only by what they ask for."""
import base64
import json
import re

import httpx

from desk.web.provider import blob_sha

DAY = "2026-12-{:02}T10:00:00+02:00"


class FakeApi:
    def __init__(self, files, repo="sam/content"):
        self.repo = repo
        self.commits = []           # (sha, {path: bytes}, message)
        self.asked = []             # what each call was about
        self.issues = {}
        self.fail = {}              # {what: a response to give instead}
        self.before_commit = None   # somebody who's faster
        self.lose = self.no_boards = False
        self.used = 0
        self.push({p: t.encode() if isinstance(t, str) else t for p, t in files.items()}, "start")

    head = property(lambda self: self.commits[-1][0] if self.commits else "")
    files = property(lambda self: self.commits[-1][1])

    def push(self, changes, message="theirs"):
        now = {**(self.commits[-1][1] if self.commits else {}), **{p: t.encode() if isinstance(t, str) else t for p, t in changes.items() if t is not None}}
        for p in (p for p, t in changes.items() if t is None):
            now.pop(p)
        self.commits.append((f"{len(self.commits) + 1:040x}", now, message))

    @staticmethod
    def sha(data):
        try:
            return blob_sha(data.decode())
        except UnicodeDecodeError:
            return "f" * 20 + f"{len(data):020x}"

    def date(self, path):
        last = next(n for n in range(len(self.commits), 0, -1) if n == 1 or self.commits[n - 1][1].get(path) != self.commits[n - 2][1].get(path))
        return DAY.format(last)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.answer))

    def answer(self, r):
        assert r.headers["authorization"] == "Bearer secret" and r.url.host == "api.github.com"
        what, reply = self.graphql(json.loads(r.content)) if r.url.path == "/graphql" else self.rest(r.url.path.removeprefix(f"/repos/{self.repo}"))
        self.asked.append(what)
        if what in self.fail:
            return self.fail[what]
        self.used += 1
        kind = "graphql" if r.url.path == "/graphql" else "core"
        limits = {"x-ratelimit-resource": kind, "x-ratelimit-limit": "5000", "x-ratelimit-used": str(self.used), "x-ratelimit-remaining": str(5000 - self.used), "x-ratelimit-reset": "1800000000"}
        if isinstance(reply, bytes):
            return httpx.Response(200, content=reply, headers=limits)
        return httpx.Response(reply.pop("status", 200), json=reply, headers=limits)

    def rest(self, path):
        if path == "":
            return "repo", {"default_branch": "main"}
        if path == "/git/ref/heads/main":
            return "head", {"object": {"sha": self.head}} if self.head else {"status": 409, "message": "Git Repository is empty."}
        if m := re.fullmatch(r"/git/trees/(\w+)", path):
            files = next(f for s, f, _ in self.commits if s == m[1])
            return "tree", {"truncated": False, "tree": [{"path": p, "type": "blob", "mode": "100644", "size": len(d), "sha": self.sha(d)} for p, d in files.items()]
                            + [{"path": "posts", "type": "tree", "mode": "040000", "sha": "0" * 40}, {"path": "a-link.md", "type": "blob", "mode": "120000", "size": 3, "sha": "0" * 40}]}
        if m := re.fullmatch(r"/git/blobs/(\w+)", path):
            return "blob", next(d for _, f, _ in self.commits for d in f.values() if self.sha(d) == m[1])
        return "nothing", {"status": 404, "message": "Not Found"}

    def graphql(self, d):
        q, v = d["query"], d["variables"]
        if "createCommitOnBranch" in q:
            if "commit" in self.fail:
                return "commit", {}
            if self.before_commit:
                go, self.before_commit = self.before_commit, None
                go()
            i = v["input"]
            assert i["branch"] == {"repositoryNameWithOwner": self.repo, "branchName": "main"}
            if i["expectedHeadOid"] != self.head:
                return "commit", {"data": {"createCommitOnBranch": None}, "errors": [{"type": "STALE_DATA", "message": f'Expected branch to point to "{i["expectedHeadOid"]}" but it did not.'}]}
            c = i["fileChanges"]
            self.push({**{x["path"]: base64.b64decode(x["contents"]) for x in c["additions"]}, **{x["path"]: None for x in c["deletions"]}}, i["message"]["headline"])
            if self.lose:                   # it worked, but the answer never came
                self.lose = False
                return "commit", {"status": 502}
            return "commit", {"data": {"createCommitOnBranch": {"commit": {"oid": self.head}}}}
        if "committedDate" in q:
            got = {f: {"nodes": [{"committedDate": self.date(json.loads(p))}]} for f, p in re.findall(r'(f\d+):history\(first:1,path:("(?:[^"\\]|\\.)*")\)', q)}
            return "dates", {"data": {"repository": {"object": {"committedDate": DAY.format(len(self.commits)), **got}}}}
        if "isBinary" in q:
            by = {self.sha(x): x for _, f, _ in self.commits for x in f.values()}

            def blob(data):
                try:
                    return {"text": data.decode()[:500_000], "isBinary": False, "isTruncated": len(data) > 500_000}
                except UnicodeDecodeError:
                    return {"text": None, "isBinary": True, "isTruncated": False}
            asked = re.findall(r'(f\d+):object\(oid:"(\w+)"\)', q)
            return f"read {len(asked)}", {"data": {"repository": {f: blob(by[s]) for f, s in asked}}}
        if "issues(first" in q:
            if self.no_boards and "projectItems" in q:
                return "issues", {"data": {"repository": None}, "errors": [{"type": "FORBIDDEN", "message": "Resource not accessible by integration"}]}
            assert (v["owner"], v["name"]) == tuple(self.repo.split("/"))
            return "issues", {"data": {"repository": {"issues": {"nodes": [n for n in self.issues.values() if not v["since"] or n["updatedAt"] >= v["since"]], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}}
        if "labels(first:100)" in q:
            return "settings", {"data": {"repository": {"id": "R", "labels": {"nodes": [{"id": "Lhigh", "name": "priority:high"}]}}, "nodes": []}}
        if "createLabel" in q:
            return "create labels", {"data": {f"l{n}": {"label": {"id": f"L{n}", "name": name}} for n, name in enumerate(re.findall(r'name:"([^"]+)"', q))}}
        assert "LabelsToLabelable" in q or "LabelsFromLabelable" in q, q
        return "labels", {"data": {}}
