"""A94.1: ``tools/tasks/task_github.py`` — one test per scenario of the specification's R4 that a unit test can carry.

The responses are recorded (``fixtures/task/github_issue_134.json``): no network, no token.
"""

from __future__ import annotations

import copy
import json
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
for _entry in (_TOOLS, _TOOLS / "tasks"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import task_github  # noqa: E402
import task_model  # noqa: E402
import task_registry  # noqa: E402

TEXTS = task_model.task_texts()
ISSUE = json.loads((Path(__file__).parent / "fixtures" / "task" / "github_issue_134.json").read_text(encoding="utf-8"))
RESOURCE = task_registry.Resource(
    "github",
    "github",
    "https://github.com/example-owner/example-repo",
    "GITHUB_TOKEN",
    options={"blocked_label": "blocked", "deferred_label": "on hold"},
)


class Recorded:
    """A fetch that answers from a recorded response and remembers what it was asked."""

    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.calls: list[tuple[str, Mapping[str, str]]] = []

    def __call__(self, url: str, headers: Mapping[str, str]) -> object:
        self.calls.append((url, headers))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _adapter(fetch: Recorded) -> task_github.GithubAdapter:
    return task_github.GithubAdapter(task_github.repository_of(RESOURCE, TEXTS), "recorded-fixture-token", fetch, TEXTS)


def _issue(state: str, *labels: str) -> dict:
    issue = copy.deepcopy(ISSUE)
    issue["state"] = state
    issue["labels"] = [{"name": name} for name in labels]
    return issue


def test_issue_read() -> None:
    fetch = Recorded(ISSUE)
    task = _adapter(fetch).read("134")
    assert fetch.calls[0][0] == "https://api.github.com/repos/example-owner/example-repo/issues/134"
    assert fetch.calls[0][1]["Authorization"] == "Bearer recorded-fixture-token"
    assert task.id == "github:134"
    assert task.title == "Reject a description with no Done when"
    assert task.status == "active"
    assert [section.name for section in task.description] == ["Goal", "Scope", "Done when"]
    assert task.description[2].lines == ("- R2.1", "- `uv run pytest -q → exit 0`")
    assert (task.spec, task.scale) == ("docs/design/task-model.spec.md", "medium")


def test_status_map() -> None:
    def status(state: str, *labels: str) -> str:
        return _adapter(Recorded(_issue(state, *labels))).read("134").status

    assert status("open") == "active"
    assert status("closed") == "done"
    assert status("open", "task", "blocked") == "blocked"
    assert status("open", "on hold") == "deferred"
    assert status("closed", "blocked") == "done"


def test_label_names_default_to_blocked_and_deferred() -> None:
    undeclared = task_registry.Resource("github", "github", RESOURCE.url, RESOURCE.token_env)

    def status(resource: task_registry.Resource, *labels: str) -> str:
        repository = task_github.repository_of(resource, TEXTS)
        return task_github.GithubAdapter(repository, "t", Recorded(_issue("open", *labels)), TEXTS).read("134").status

    assert status(undeclared, "blocked") == "blocked"  # an absent key names the label of the same name (ADR 0036/D07)
    assert status(undeclared, "deferred") == "deferred"
    assert status(undeclared, "on hold") == "active"
    assert status(RESOURCE, "deferred") == "active"  # a declared key replaces the default
    assert status(RESOURCE, "on hold") == "deferred"
    assert status(RESOURCE, "blocked", "on hold") == "blocked"  # both labels set: blocked takes precedence


def test_failures_are_one_line_each() -> None:
    def refused(status: int) -> str:
        failure = task_github.HttpFailure("raw", status)
        with pytest.raises(task_model.TaskError) as caught:
            _adapter(Recorded(failure)).read("134")
        return str(caught.value)

    assert "no issue 134" in refused(404)
    assert "GITHUB_TOKEN" in refused(401)
    assert "HTTP 500" in refused(500)
    with pytest.raises(task_model.TaskError, match="not an issue number"):
        _adapter(Recorded(ISSUE)).read("abc")
    with pytest.raises(task_model.TaskError, match="not an issue"):
        _adapter(Recorded({"message": "Not Found"})).read("134")
    bad = task_registry.Resource("github", "github", "https://github.com/only-owner", "GITHUB_TOKEN")
    with pytest.raises(task_model.TaskError, match="<owner>/<repository>"):
        task_github.repository_of(bad, TEXTS)


def test_enterprise_host_reads_its_own_api() -> None:
    resource = task_registry.Resource("gh", "github", "https://git.example.invalid/team/app.git", "T")
    assert task_github.repository_of(resource, TEXTS).api == "https://git.example.invalid/api/v3/repos/team/app"
