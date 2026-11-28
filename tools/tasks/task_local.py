"""The local adapter: a backlog row, its detail file and its ergon plan, read into one task record (design §4).

The row is ``- <id> · <title> · <status> · <goal> · [detail](link)`` (pipelines/tasks.md). Its goal is the
description's Goal unless the detail file, the file the row links, has a Goal of its own; the detail file's
``## `` sections are the description. ``Spec: <path>`` and ``Scale: <word>`` lines ahead of the first section of
the detail file, or the same keys in the front matter of the task's ergon plan (``<dev root>/.ergon/<id>-*/PLAN.md``),
link the specification and say which stages the task takes. The adapter only reads.

Stdlib-only; nothing happens at import time.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_model
import task_registry

from common.project_root import aitna_root, ergon_root

_FIELD_SEPARATOR = "·"
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_ID_SUFFIX = re.compile(r"\[[^\]]*\]$")
_FENCE = "---"


def _read(path: Path, texts: Mapping) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise task_model.error(texts, "unreadable", path=path, reason=exc.strerror or exc) from exc


def _row_of(backlog: str, key: str) -> list[str] | None:
    """The ``·``-separated fields of the top-level entry whose id is ``key``, with the entry's own line first."""
    for line in backlog.split("\n"):
        if not line.startswith("- "):
            continue
        fields = [field.strip() for field in line[2:].split(_FIELD_SEPARATOR)]
        if _ID_SUFFIX.sub("", fields[0]).strip() == key:
            return [line, *fields]
    return None


def _detail_path(line: str, backlog: Path) -> Path | None:
    """The file the row's last relative link points to, resolved from the backlog's folder."""
    targets = [target.split("#", 1)[0] for target in _LINK.findall(line)]
    local = [target for target in targets if target and "://" not in target]
    return backlog.parent / local[-1] if local else None


def _plan_fields(root: Path, key: str) -> dict[str, str]:
    """The front matter of the ergon plan of task ``key`` as ``key: value`` fields, empty when it has none."""
    ergons = ergon_root(root)
    plans = sorted(ergons.glob(f"{key}-*/PLAN.md")) if ergons.is_dir() else []
    if not plans:
        return {}
    lines = plans[0].read_text(encoding="utf-8").split("\n")
    if not lines or lines[0] != _FENCE or _FENCE not in lines[1:]:
        return {}
    return task_model.preamble_fields("\n".join(lines[1 : lines.index(_FENCE, 1)]))


class LocalAdapter:
    """Reads a task from the project's own backlog; its descriptions are checked in ``task`` mode."""

    mode = "task"

    def __init__(self, context: task_registry.Context) -> None:
        self._context = context

    def read(self, key: str) -> task_model.Task:
        """The record of backlog task ``key``.

        Raises:
            TaskError: there is no backlog file or no row for the id (naming the id and the file), the row's
                status is not one of the backlog's words, or a linked detail file cannot be read.
        """
        texts = self._context.texts
        backlog = aitna_root(self._context.root) / texts["backlog_file"]
        shown = backlog.relative_to(self._context.root).as_posix()
        if not backlog.is_file():
            raise task_model.error(texts, "no_backlog", path=shown)
        task_id = f"{task_registry.LOCAL}:{key}"
        row = _row_of(_read(backlog, texts), key)
        if row is None:
            raise task_model.error(texts, "unknown_id", id=task_id, path=shown)
        line, _identifier, title, status, goal = [*row, "", "", ""][:5]
        status = status.split(" ", 1)[0].lower()
        if status not in texts["statuses"]:
            raise task_model.error(
                texts, "bad_status", id=task_id, status=status, path=shown, statuses=", ".join(texts["statuses"])
            )
        detail = _detail_path(line, backlog)
        detail_text = _read(detail, texts) if detail is not None else ""
        fields = {**_plan_fields(self._context.root, key), **task_model.preamble_fields(detail_text)}
        return task_model.Task(
            task_id,
            title,
            status,
            _description(detail_text, goal),
            spec=fields.get("spec", ""),
            scale=fields.get("scale", ""),
        )


def _description(detail_text: str, goal: str) -> tuple[task_model.Section, ...]:
    """The detail file's sections, with the row's goal as Goal unless the file has a Goal of its own."""
    sections = task_model.parse_sections(detail_text)
    if any(section.name.lower() == "goal" and section.lines for section in sections):
        return sections
    return (task_model.Section("Goal", (goal,)), *sections) if goal else sections


def create_adapter(resource: task_registry.Resource, context: task_registry.Context) -> LocalAdapter:
    """The factory the registry holds for kind ``local``: the backlog needs no declaration, url or credential."""
    del resource  # the local adapter reads the project's own files; the declaration carries nothing it needs
    return LocalAdapter(context)
