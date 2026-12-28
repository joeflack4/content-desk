import json
import subprocess

import pytest

from desk import github


def answers(monkeypatch, *replies):
    asked, left = [], list(replies)

    def run(cmd, input, **_):
        asked.append(json.loads(input)["query"])
        return subprocess.CompletedProcess(cmd, 0, json.dumps(left.pop(0)), "")
    monkeypatch.setattr(subprocess, "run", run)
    return asked


PAGE = {"data": {"repository": {"issues": {"nodes": [{"number": 1}], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}}


def test_a_token_that_may_not_read_boards_still_gets_the_issues(monkeypatch):
    no = {"errors": [{"message": "Your token has not been granted the required scopes to execute this query."}]}
    asked = answers(monkeypatch, no, PAGE)
    assert github.issues() == ([{"projectItems": {"nodes": []}, "number": 1}], 2)
    assert "projectItems" in asked[0] and "projectItems" not in asked[1] and all(q.count("{") == q.count("}") for q in asked)


def test_other_errors_are_told(monkeypatch):
    answers(monkeypatch, {"errors": [{"message": "Could not resolve to a Repository"}]})
    with pytest.raises(github.GithubError, match="Could not resolve"):
        github.issues()
