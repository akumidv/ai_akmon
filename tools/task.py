#!/usr/bin/env python3
"""The task model's verbs: check a task's description against the contract, and say whether it is ready.

A task is named ``<resource>:<key>`` (ADR 0036/D01) and read through the adapter of its resource, declared in
the project's record as ``[trackers.<name>]`` (D02); ``local`` needs no declaration. ``check`` reads the task and
checks its description in the mode of its adapter (``task`` for the local backlog, ``portable`` for a tracker's
text) or in ``--mode``; ``ready`` runs the same check first and reports ``not ready`` with its problems, asking no
model (design task-model §3.3). Every problem is one line on stderr and the command exits 1 when there is any.
Reads only; stdlib-only, and nothing happens at import time.

    akmon tool task check ID [--mode task|brief|portable] [--root DIR]
    akmon tool task ready ID [--root DIR]
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tasks"))

import spec as spec_tool
import task_check
import task_github
import task_local
import task_model
import task_ready
import task_registry

from common import jsondata
from common.project_root import aitna_root, resolve_project_root
from common.record import RecordError, read_akmon_toml_strict


def default_registry() -> task_registry.Registry:
    """The registry with the adapters akmon ships: ``local`` and ``github``."""
    registry = task_registry.Registry()
    registry.register("local", task_local.create_adapter)
    registry.register("github", task_github.create_adapter)
    return registry


def _resources(root: Path, texts: Mapping) -> dict[str, task_registry.Resource]:
    record = aitna_root(root) / texts["record_file"]
    try:
        return task_registry.resources_of(read_akmon_toml_strict(record), texts)
    except RecordError as exc:
        raise task_model.error(texts, "bad_record", record=texts["record_file"], reason=exc) from exc


def read_task(
    task_id: task_model.TaskId, root: Path, environment: Mapping[str, str], texts: Mapping
) -> tuple[task_model.Task, str]:
    """The task ``task_id`` names and the contract mode of its adapter's descriptions."""
    context = task_registry.Context(root, environment, texts)
    adapter = task_registry.locate(task_id, _resources(root, texts), default_registry(), context)
    return adapter.read(task_id.key), adapter.mode


def linked_spec(task: task_model.Task, root: Path, texts: Mapping) -> spec_tool.Spec | None:
    """The specification the task links, parsed; ``None`` when it links none.

    Raises:
        TaskError: the link does not name a readable file under the project root.
    """
    if not task.spec:
        return None
    path = root / task.spec
    try:
        return spec_tool.parse_spec(task.spec, path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise task_model.error(
            texts, "spec_unreadable", path=task.spec, id=task.id, reason=exc.strerror or exc
        ) from exc


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("id", help="The task, as <resource>:<key>, e.g. local:A94 or github:134.")
    common.add_argument("--root", "--project-root", dest="root", type=Path, help="Project root.")
    parser = argparse.ArgumentParser(
        description="Check a task's description and say whether it is ready.", allow_abbrev=False
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", parents=[common], allow_abbrev=False)
    check.add_argument("--mode", help="The contract mode: task, brief or portable (default: the adapter's own).")
    commands.add_parser("ready", parents=[common], allow_abbrev=False)
    return parser


def _root_of(args: argparse.Namespace, texts: Mapping) -> Path:
    root, notice = resolve_project_root(args.root)
    if notice:
        raise task_model.TaskError(notice)
    if args.root is not None and not root.is_dir():
        raise task_model.error(texts, "no_project_root_dir", path=root)
    return root


def _say(texts: Mapping, key: str, **values: object) -> str:
    return jsondata.fill(texts["output"][key], {name: str(value) for name, value in values.items()})


def _run(args: argparse.Namespace, texts: Mapping, contract: Mapping) -> int:
    root = _root_of(args, texts)
    sys.path.insert(0, str(root))  # an adapter a declaration names is imported from the project
    task_id = task_model.parse_id(args.id, texts)
    task, adapter_mode = read_task(task_id, root, dict(os.environ), texts)
    mode = getattr(args, "mode", None) or adapter_mode
    context = task_check.CheckContext(root, linked_spec(task, root, texts))
    verdict = (
        task_ready.assess(task, mode, context, contract)
        if args.command == "ready"
        else _checked(task, mode, context, contract)
    )
    for problem in verdict.problems:
        key = "not_ready" if args.command == "ready" else "refused"
        print(f"error: {_say(texts, key, id=task.id, problem=problem)}", file=sys.stderr)
    if verdict.problems:
        return 1
    if verdict.unknown_sections:
        print(_say(texts, "unknown_sections", id=task.id, names=", ".join(verdict.unknown_sections)))
    print(_say(texts, "ready_mechanical" if args.command == "ready" else "check_ok", id=task.id, mode=mode))
    return 0


def _checked(
    task: task_model.Task, mode: str, context: task_check.CheckContext, contract: Mapping
) -> task_ready.Readiness:
    try:
        unknown = task_check.check(task.description, mode, context, contract)
        return task_ready.Readiness(ready=True, unknown_sections=unknown)
    except task_check.ContractError as exc:
        return task_ready.Readiness(ready=False, problems=exc.problems)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; a refused description is one stderr line per problem and exit 1."""
    args = _build_parser().parse_args(argv)
    texts = task_model.task_texts()
    try:
        return _run(args, texts, task_check.contract_texts())
    except task_model.TaskError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
