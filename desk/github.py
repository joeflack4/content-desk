"""Reads issues from GitHub and changes labels, with as few calls as possible."""
from __future__ import annotations

import json
from pathlib import Path

from . import space
from .vocab import LEVELS, POST_COLORS, PREFIX


class GithubError(Exception):
    pass


class Refused(GithubError):
    """The connection no longer works. Trying again won't help: somebody has to connect again."""


def checked(d: dict, problem: str = "") -> dict:
    """The data in an answer. Raises GithubError in plain words, also when only part of it failed."""
    errors = d.get("errors", [])
    if text := " ".join(e.get("message", "") for e in errors) or problem:
        if "rate limit" in text.lower() or "RATE_LIMITED" in json.dumps(errors):
            raise GithubError("GitHub's rate limit is used up for now")
        raise GithubError(f"GitHub said: {text[:300]}")
    return d["data"]


def graphql(query: str, **variables) -> dict:
    """One call: through the `gh` command, or the team's connection."""
    return space.current().graphql(query, variables)


def repo() -> dict[str, str]:
    owner, _, name = space.current().repo.partition("/")
    return {"owner": owner, "name": name}


ISSUES = """query($owner:String!,$name:String!,$since:DateTime,$after:String){
 rateLimit{cost remaining}
 repository(owner:$owner,name:$name){issues(first:100,after:$after,filterBy:{since:$since},orderBy:{field:UPDATED_AT,direction:ASC}){
  pageInfo{hasNextPage endCursor}
  nodes{id number title body state url createdAt updatedAt
   labels(first:40){nodes{id name color description}}
BOARDS}}}}"""
BOARDS = """projectItems(first:10){nodes{id project{id} fieldValueByName(name:"Priority"){... on ProjectV2ItemFieldSingleSelectValue{name}}}}"""


def example() -> dict:
    """issues.json of the demo, in the form that GitHub answers in."""
    here = space.current()
    d = json.loads(Path(here.example).read_text())
    label = lambda n: {"id": n, "name": n, "color": d["labels"].get(n, ["ededed", ""])[0], "description": d["labels"].get(n, ["", ""])[1]}
    return {"labels": [*d["labels"], *(p + w for p in PREFIX.values() for w in LEVELS.values())],
            "issues": [{**x, "id": str(x["number"]), "url": f"https://github.com/{here.repo}/issues/{x['number']}", "labels": {"nodes": [label(n) for n in x["labels"]]}, "projectItems": {"nodes": []}} for x in d["issues"]]}


def issues(since: str | None = None) -> tuple[list[dict], int]:
    """Issues with labels and board fields: all of them, or only the ones changed since then. Also how many calls it took."""
    if space.current().example:
        return [] if since else example()["issues"], 0
    out, after, calls, boards = [], None, 0, BOARDS
    while True:
        calls += 1
        try:
            page = graphql(ISSUES.replace("BOARDS", boards), **repo(), since=since, after=after)["repository"]["issues"]
        except GithubError as e:
            if not boards or not any(x in str(e) for x in ("scope", "not accessible")):
                raise
            boards = ""                  # `gh auth login` doesn't ask for project boards, and a GitHub App may not have them. Issues work without
            continue
        out += [{"projectItems": {"nodes": []}, **n} for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            return out, calls
        after = page["pageInfo"]["endCursor"]


SETTINGS = """query($owner:String!,$name:String!,$boards:[ID!]!){
 repository(owner:$owner,name:$name){id labels(first:100){nodes{id name}}}
 nodes(ids:$boards){... on ProjectV2{id number title field(name:"Priority"){... on ProjectV2SingleSelectField{id options{id name color description}}}}}}"""


def settings(board_ids: list[str]) -> dict:
    """The ids needed to change things: {repo, labels: {name: id}, boards: {id: {field, title, options: [...]}}}."""
    if space.current().example:
        return {"repo": "", "labels": {n: n for n in example()["labels"]}, "boards": {}}
    d = graphql(SETTINGS, **repo(), boards=board_ids)
    boards = {p["id"]: {"field": p["field"]["id"], "title": p["title"], "number": p["number"], "options": p["field"]["options"]}
              for p in d["nodes"] if p and p.get("field")}
    return {"repo": d["repository"]["id"], "labels": {x["name"]: x["id"] for x in d["repository"]["labels"]["nodes"]}, "boards": boards}


def create_labels(repo: str, have: dict[str, str]) -> dict[str, str]:
    """Makes the missing post-priority labels, all in one call."""
    want = {PREFIX["post"] + word: (POST_COLORS[n], f"Order to post in: {n} of 6") for n, word in LEVELS.items() if PREFIX["post"] + word not in have}
    if not want:
        return {}
    parts = [f'l{i}:createLabel(input:{{repositoryId:{json.dumps(repo)},name:{json.dumps(n)},color:"{c}",description:{json.dumps(d)}}}){{label{{id name}}}}' for i, (n, (c, d)) in enumerate(want.items())]
    return {v["label"]["name"]: v["label"]["id"] for v in graphql("mutation{" + " ".join(parts) + "}").values()}


def change_labels(changes: list[dict]) -> None:
    """changes: {issue, add: [label ids], remove: [label ids], boards: [{project, item, field, option or None}]}. All in one call."""
    if space.current().example:
        return
    parts = []
    for i, c in enumerate(changes):
        q = json.dumps
        if c["remove"]:
            parts.append(f"r{i}:removeLabelsFromLabelable(input:{{labelableId:{q(c['issue'])},labelIds:{q(c['remove'])}}}){{clientMutationId}}")
        if c["add"]:
            parts.append(f"a{i}:addLabelsToLabelable(input:{{labelableId:{q(c['issue'])},labelIds:{q(c['add'])}}}){{clientMutationId}}")
        for j, b in enumerate(c["boards"]):
            head = f"projectId:{q(b['project'])},itemId:{q(b['item'])},fieldId:{q(b['field'])}"
            parts.append(f"b{i}_{j}:updateProjectV2ItemFieldValue(input:{{{head},value:{{singleSelectOptionId:{q(b['option'])}}}}}){{clientMutationId}}" if b["option"]
                         else f"b{i}_{j}:clearProjectV2ItemFieldValue(input:{{{head}}}){{clientMutationId}}")
    if parts:
        graphql("mutation{" + " ".join(parts) + "}")
