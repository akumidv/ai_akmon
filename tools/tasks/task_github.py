"""The GitHub adapter: an issue of the declared repository, read through the REST API into a task record.

The client is the standard library's ``urllib`` (ADR 0036/D06). The credential is the environment variable the
resource's ``token_env`` names, read by the entry point and handed down in the context; nothing here reads the
environment. The issue's state maps to the backlog's status words: open is ``active``, closed is ``done``, and an
open issue carrying the label the declaration names as ``blocked_label`` or ``deferred_label`` is ``blocked`` or
``deferred`` (ADR 0036/D07); a key the declaration leaves out names the label ``blocked`` or ``deferred``, and
``blocked`` takes precedence when an issue carries both. The issue body is the description, in ``portable`` mode,
with the same ``Spec:`` and ``Scale:`` lines ahead of its first section as the local adapter reads.

A host other than ``github.com`` is read as GitHub Enterprise, at ``https://<host>/api/v3``. Stdlib-only; nothing
happens at import time.
"""

from __future__ import annotations

import functools
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_model
import task_registry

_KEY = re.compile(r"^[0-9]+$")
_UNAUTHORIZED = (401, 403)
_NOT_FOUND = 404

Fetch = Callable[[str, Mapping[str, str]], object]
"""``fetch(url, headers)`` returns the parsed JSON the URL answers, or raises ``TaskError``."""


class HttpFailure(task_model.TaskError):
    """The host answered an HTTP error; ``status`` is its code, so the adapter can say what it means."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Repository:
    """The declared repository: where its issues are read and what the declaration says about labels."""

    url: str
    api: str
    token_env: str
    blocked_label: str = ""
    deferred_label: str = ""


def repository_of(resource: task_registry.Resource, texts: Mapping) -> Repository:
    """The repository ``resource`` declares.

    Raises:
        TaskError: the url is not ``https://<host>/<owner>/<repository>``.
    """
    github = texts["github"]
    parts = urllib.parse.urlsplit(resource.url)
    segments = [segment for segment in parts.path.split("/") if segment]
    if parts.scheme != "https" or not parts.netloc or len(segments) != 2:  # noqa: PLR2004 — owner and repository
        raise task_model.error(texts, "bad_github_url", resource=resource.name, url=resource.url)
    host = parts.netloc
    base = f"https://{github['api_host']}" if host == github["default_host"] else f"https://{host}/api/v3"
    owner, name = segments[0], segments[1].removesuffix(".git")
    return Repository(
        url=f"https://{host}/{owner}/{name}",
        api=f"{base}/repos/{owner}/{name}",
        token_env=resource.token_env,
        blocked_label=resource.options.get(github["blocked_label_key"], github["blocked_label_default"]),
        deferred_label=resource.options.get(github["deferred_label_key"], github["deferred_label_default"]),
    )


def fetch_json(url: str, headers: Mapping[str, str], texts: Mapping) -> object:
    """Read ``url`` with the standard library and parse its JSON answer.

    Raises:
        TaskError: the host cannot be reached, or answers an HTTP error; each is one line saying what fixes it.
    """
    request = urllib.request.Request(url, headers=dict(headers))  # noqa: S310 — the url is built https-only
    timeout = texts["github"]["timeout_seconds"]
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 — https-only, see above
            return json.load(response)
    except urllib.error.HTTPError as exc:
        failure = task_model.error(texts, "github_http", status=exc.code, api=url)
        raise HttpFailure(str(failure), exc.code) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise task_model.error(texts, "github_unreachable", api=url, reason=getattr(exc, "reason", exc)) from exc


def _status_of(issue: Mapping, repository: Repository, texts: Mapping) -> str:
    if issue["state"] == texts["github"]["closed_state"]:
        return "done"
    labels = {label["name"] if isinstance(label, dict) else label for label in issue.get("labels", [])}
    if repository.blocked_label and repository.blocked_label in labels:
        return "blocked"
    if repository.deferred_label and repository.deferred_label in labels:
        return "deferred"
    return "active"


def issue_task(issue: object, key: str, repository: Repository, texts: Mapping) -> task_model.Task:
    """The task record of a GitHub issue as the API answered it.

    Raises:
        TaskError: the answer is not an issue: it has no title or state of the shapes GitHub documents.
    """
    if (
        not isinstance(issue, dict)
        or not isinstance(issue.get("title"), str)
        or not isinstance(issue.get("state"), str)
    ):
        raise task_model.error(texts, "github_bad_response", key=key, problem=texts["github"]["bad_response_problem"])
    body = issue.get("body") or ""
    fields = task_model.preamble_fields(body)
    return task_model.Task(
        f"github:{key}",
        issue["title"],
        _status_of(issue, repository, texts),
        task_model.parse_sections(body),
        spec=fields.get("spec", ""),
        scale=fields.get("scale", ""),
    )


class GithubAdapter:
    """Reads an issue of one repository; its descriptions are checked in ``portable`` mode."""

    mode = "portable"

    def __init__(self, repository: Repository, token: str, fetch: Fetch, texts: Mapping) -> None:
        self._repository = repository
        self._token = token
        self._fetch = fetch
        self._texts = texts

    def read(self, key: str) -> task_model.Task:
        """The record of issue ``key``.

        Raises:
            TaskError: the key is not an issue number, the issue does not exist or the token cannot read it, or
                the answer is not an issue.
        """
        texts, repository = self._texts, self._repository
        if not _KEY.match(key):
            raise task_model.error(texts, "bad_issue_key", key=key)
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": texts["github"]["api_version"],
            "User-Agent": texts["github"]["user_agent"],
        }
        try:
            issue = self._fetch(f"{repository.api}/issues/{key}", headers)
        except HttpFailure as exc:
            raise self._http_error(exc, key) from exc
        return issue_task(issue, key, repository, texts)

    def _http_error(self, failure: HttpFailure, key: str) -> task_model.TaskError:
        """The failure as the one line the status calls for: not found, refused, or another status."""
        status = failure.status
        values = {"key": key, "url": self._repository.url, "variable": self._repository.token_env}
        if status == _NOT_FOUND:
            return task_model.error(self._texts, "github_not_found", **values)
        if status in _UNAUTHORIZED:
            return task_model.error(self._texts, "github_refused", status=status, **values)
        return task_model.error(self._texts, "github_failed", status=status, **values)


def create_adapter(resource: task_registry.Resource, context: task_registry.Context) -> GithubAdapter:
    """The factory the registry holds for kind ``github``: the repository from the url, the credential from the context.

    Raises:
        TaskError: the url is malformed, or the variable ``token_env`` names is not set (naming it).
    """
    repository = repository_of(resource, context.texts)
    token = task_registry.token_of(resource, context)
    return GithubAdapter(repository, token, functools.partial(fetch_json, texts=context.texts), context.texts)
