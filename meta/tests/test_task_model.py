"""A94.1: ``tools/tasks/task_model.py`` and ``task_registry.py`` — one test per scenario of the specification's R1."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
for _entry in (_TOOLS, _TOOLS / "tasks"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import task_github  # noqa: E402
import task_local  # noqa: E402
import task_model  # noqa: E402
import task_registry  # noqa: E402

TEXTS = task_model.task_texts()
GITHUB = {"kind": "github", "url": "https://github.com/example-owner/example-repo", "token_env": "GITHUB_TOKEN"}


def _registry() -> task_registry.Registry:
    registry = task_registry.Registry()
    registry.register("local", task_local.create_adapter)
    registry.register("github", task_github.create_adapter)
    return registry


def _context(root: Path, environment: dict[str, str] | None = None) -> task_registry.Context:
    return task_registry.Context(root, environment or {}, TEXTS)


def _locate(text: str, record: dict, root: Path, environment: dict[str, str] | None = None):
    resources = task_registry.resources_of(record, TEXTS)
    return task_registry.locate(task_model.parse_id(text, TEXTS), resources, _registry(), _context(root, environment))


def test_id_parses() -> None:
    local = task_model.parse_id("local:A94", TEXTS)
    remote = task_model.parse_id("github:134", TEXTS)
    assert (local.resource, local.key) == ("local", "A94")
    assert (remote.resource, remote.key) == ("github", "134")
    assert str(remote) == "github:134"
    for bad in ("A94", ":A94", "local:", "local: A94", "github 134"):
        with pytest.raises(task_model.TaskError, match="<resource>:<key>"):
            task_model.parse_id(bad, TEXTS)


def test_undeclared_resource(tmp_path: Path) -> None:
    with pytest.raises(task_model.TaskError, match=r"\[trackers\.jira\]"):
        _locate("jira:X-1", {}, tmp_path)
    with pytest.raises(task_model.TaskError, match=r"\[trackers\.jira\]"):
        _locate("jira:X-1", {"trackers": {"github": GITHUB}}, tmp_path)


def test_missing_token(tmp_path: Path) -> None:
    record = {"trackers": {"github": GITHUB}}
    with pytest.raises(task_model.TaskError, match="GITHUB_TOKEN") as caught:
        _locate("github:134", record, tmp_path, {})
    assert "\n" not in str(caught.value)
    adapter = _locate("github:134", record, tmp_path, {"GITHUB_TOKEN": "recorded-fixture-token"})
    assert adapter.mode == "portable"
    with pytest.raises(task_model.TaskError, match="token_env"):
        _locate("github:134", {"trackers": {"github": {k: v for k, v in GITHUB.items() if k != "token_env"}}}, tmp_path)


def test_local_implicit(tmp_path: Path) -> None:
    resource = task_registry.resource_of(task_model.parse_id("local:A94", TEXTS), {}, TEXTS)
    assert (resource.name, resource.kind) == ("local", "local")
    assert _locate("local:A94", {}, tmp_path).mode == "task"


def test_outside_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "outside_tracker_adapter.py").write_text(
        "from task_model import Task\n"
        "class Adapter:\n"
        "    mode = 'task'\n"
        "    def read(self, key):\n"
        "        return Task('acme:' + key, 'from outside', 'active', ())\n"
        "def create_adapter(resource, context):\n"
        "    return Adapter()\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    record = {
        "trackers": {"acme": {"kind": "acme", "adapter": "outside_tracker_adapter", "url": "https://acme.example"}}
    }
    task = _locate("acme:7", record, tmp_path).read("7")
    assert (task.id, task.title) == ("acme:7", "from outside")


def test_unknown_kind(tmp_path: Path) -> None:
    record = {"trackers": {"lab": {"kind": "gitlab", "url": "https://gitlab.example/g/p"}}}
    with pytest.raises(task_model.TaskError) as caught:
        _locate("lab:1", record, tmp_path)
    message = str(caught.value)
    assert "gitlab" in message
    assert "github, local" in message
    assert 'adapter = "pkg.module"' in message
    unreachable = {"trackers": {"lab": {"kind": "gitlab", "adapter": "no_such_adapter_module_anywhere"}}}
    with pytest.raises(task_model.TaskError, match="cannot be imported"):
        _locate("lab:1", unreachable, tmp_path)
