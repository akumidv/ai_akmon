"""The task record: one value type read from any tracker, its id, and the description's sections.

A task is named ``<resource>:<key>`` (ADR 0036/D01, design task-model §3.1). The record is data and nothing
else: the reading (an adapter), the check and the writing are functions over it. A description is the
contract's ``## `` sections (design §3.2); the optional lines ``Spec: <path>`` and ``Scale: <word>`` ahead of the
first section link the result specification and say which stages the task takes.

Stdlib-only; nothing happens at import time.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# The tree root, so the shared ``common`` package resolves from the mounted tree and from a materialized copy.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import jsondata

_ID = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(\S+)$")
_SECTION_PREFIX = "## "
_FIELD = re.compile(r"^([A-Za-z]+):\s*(\S.*)$")


class TaskError(Exception):
    """A task cannot be located, read or checked; the message is one line saying what failed and what fixes it."""


@dataclass(frozen=True)
class TaskId:
    """A task id parsed into the resource it names and its key within that resource."""

    resource: str
    key: str

    def __str__(self) -> str:
        return f"{self.resource}:{self.key}"


@dataclass(frozen=True)
class Section:
    """One ``## `` section of a description: its heading and its non-blank lines."""

    name: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Task:
    """The task record (design §3.1); ``events`` and ``decisions`` are given their value types by A94.2 and A94.4."""

    id: str
    title: str
    status: str
    description: tuple[Section, ...]
    spec: str = ""
    scale: str = ""
    events: tuple[object, ...] = ()
    decisions: tuple[object, ...] = ()


def task_texts() -> dict:
    """The tool's texts (``task.json``), read on the call that needs them: the entry point's own."""
    return jsondata.read(Path(__file__).resolve().parents[1] / "task.json")


def error(texts: Mapping, code: str, **values: object) -> TaskError:
    """A ``TaskError`` from the stored message ``errors.<code>``, its placeholders filled."""
    return TaskError(jsondata.fill(texts["errors"][code], {name: str(value) for name, value in values.items()}))


def parse_id(text: str, texts: Mapping) -> TaskId:
    """``<resource>:<key>`` as its two parts.

    Raises:
        TaskError: the text is not of that shape.
    """
    match = _ID.match(text)
    if match is None:
        raise error(texts, "bad_id", id=text)
    return TaskId(match.group(1), match.group(2))


def parse_sections(text: str) -> tuple[Section, ...]:
    """The ``## `` sections of ``text`` in file order, each with its non-blank lines."""
    names: list[str] = []
    lines: list[list[str]] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(_SECTION_PREFIX):
            names.append(line[len(_SECTION_PREFIX) :].strip())
            lines.append([])
        elif names and line.strip():
            lines[-1].append(line.rstrip())
    return tuple(Section(name, tuple(body)) for name, body in zip(names, lines, strict=True))


def preamble_fields(text: str) -> dict[str, str]:
    """The ``Key: value`` lines ahead of the first section, keys lower-cased; the first of a repeated key wins."""
    fields: dict[str, str] = {}
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(_SECTION_PREFIX):
            break
        match = _FIELD.match(line.strip())
        if match is not None:
            fields.setdefault(match.group(1).lower(), match.group(2).strip())
    return fields
