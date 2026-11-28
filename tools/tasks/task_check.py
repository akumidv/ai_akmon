"""The description contract check: one code path, three modes (design task-model §3.2, specification R2).

A description is the contract's sections (sessions-and-checkpoints §3.7), in its order: Goal, Sources, Scope,
Out of scope, Working shape, Decided, Open, Do, Done when, Report. A **mode** says which of them it requires and
which rules it adds:

- ``task`` (a backlog task or an issue): Goal, Scope and Done when;
- ``brief`` (one stage handed to a session): every section, Scope naming the stage's checkpoint path, Do holding
  a numbered step — the rules ``tools/park/brief.py`` carried, moved here;
- ``portable`` (any text a tracker carries): as ``task``, and no reference another reader cannot open (a local
  file, a plan, a checkpoint).

Across modes: every Source carries its status or its pin and resolves from the project root; every Open item is
``D-<code>: <question> — <who answers> — <what the work does until then>``; every gate in Done when ends in
``→ <expected result>``; a requirement id in Done when resolves in the linked specification. A section the mode
does not know is listed, not failed. The mode table and every text live in ``task_check.json``.

Reads only; stdlib-only, and nothing happens at import time.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_model

from common import jsondata

if TYPE_CHECKING:
    import spec as spec_tool

_BULLET = re.compile(r"^[-*]\s+")
_CHECKPOINT_PATH = re.compile(r"checkpoint[^\n]*\.md", re.IGNORECASE)
_PIN = re.compile(r"^(.+)@[0-9a-f]{7,40}$")
_URL = re.compile(r"^https?://")
_OPEN_ITEM = re.compile(r"^(D-[A-Za-z0-9][A-Za-z0-9_-]*):\s*(.+)$")
_NUMBERED = re.compile(r"^[0-9]+[.)]\s+\S")
_ARROW = re.compile(r"(?:→|->)\s*[^\s`]")
_CODE_SPAN = re.compile(r"`[^`]*`")
_REFERENCE_TOKEN = re.compile(r"[^\s`()\[\],;]+")
_PART_SEPARATOR = " — "


class ContractError(task_model.TaskError):
    """A description that breaks its contract; ``problems`` holds one line for each break."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = tuple(problems)


@dataclass(frozen=True)
class CheckContext:
    """What the check reads besides the sections: the project root and the linked specification, if any."""

    root: Path
    spec: spec_tool.Spec | None = None


def contract_texts() -> dict:
    """The contract's texts (``task_check.json``), read on the call that needs them: the entry point's own."""
    return jsondata.read(Path(__file__).parent / "task_check.json")


def _problem(texts: Mapping, rule: str, **values: object) -> str:
    return jsondata.fill(texts["problems"][rule], {name: str(value) for name, value in values.items()})


def present_sections(sections: Sequence[task_model.Section]) -> dict[str, tuple[str, ...]]:
    """The non-empty sections by lower-cased name; a repeated heading counts once, the first."""
    present: dict[str, tuple[str, ...]] = {}
    for section in sections:
        if section.lines:
            present.setdefault(section.name.lower(), section.lines)
    return present


def section_items(lines: Sequence[str]) -> list[str]:
    """The items of a section: one per line without its bullet; an indented line continues the item above."""
    items: list[str] = []
    for line in lines:
        if line[0] in " \t" and items:
            items[-1] = f"{items[-1]} {line.strip()}"
        else:
            items.append(_BULLET.sub("", line.strip()))
    return items


def is_none(items: Sequence[str], texts: Mapping) -> bool:
    """Whether a section's items say it holds none (``none``)."""
    return len(items) == 1 and items[0].rstrip(".").lower() in texts["none_words"]


def _missing(present: Mapping[str, object], required: Sequence[str], texts: Mapping) -> list[str]:
    order = ", ".join(texts["contract_sections"])
    return [
        _problem(texts, "missing_section", name=name, order=order) for name in required if name.lower() not in present
    ]


def _out_of_order(sections: Sequence[task_model.Section], texts: Mapping) -> list[str]:
    known = texts["contract_sections"]
    ranks = {name.lower(): index for index, name in enumerate(known)}
    seen = [ranks[section.name.lower()] for section in sections if section.lines and section.name.lower() in ranks]
    return [] if seen == sorted(seen) else [_problem(texts, "section_order", order=", ".join(known))]


def _unknown(sections: Sequence[task_model.Section], texts: Mapping) -> tuple[str, ...]:
    """The headings the contract does not know, in file order, each once."""
    known = {name.lower() for name in texts["contract_sections"]}
    found: dict[str, str] = {}
    for section in sections:
        if section.name.lower() not in known:
            found.setdefault(section.name.lower(), section.name)
    return tuple(found.values())


def _source_problems(item: str, root: Path, texts: Mapping) -> list[str]:
    spelled = re.match(r"^`([^`]+)`", item)
    reference = (spelled.group(1) if spelled else item).split()[0]
    pin = _PIN.match(reference)
    path = pin.group(1) if pin else reference
    statuses = texts["source_statuses"]
    stated = any(re.search(rf"\b{re.escape(word)}\b", item.lower()) for word in statuses)
    problems = []
    if not pin and not stated:
        problems.append(_problem(texts, "source_status", source=reference, statuses=", ".join(statuses)))
    if _URL.match(path):
        return problems
    if path.startswith("/"):
        problems.append(_problem(texts, "source_absolute", source=reference))
    elif not (root / path).exists():
        problems.append(_problem(texts, "source_missing", source=reference, path=path))
    return problems


def _open_problems(item: str, texts: Mapping) -> list[str]:
    match = _OPEN_ITEM.match(item)
    if match is None:
        return [_problem(texts, "open_shape", item=item)]
    parts = [part.strip() for part in match.group(2).split(_PART_SEPARATOR)]
    if len(parts) < 2 or not parts[1]:  # noqa: PLR2004 — the question, who answers, the default
        return [_problem(texts, "open_default", code=match.group(1), part=texts["parts"]["who_and_default"])]
    if len(parts) < 3 or not parts[2]:  # noqa: PLR2004
        return [_problem(texts, "open_default", code=match.group(1), part=texts["parts"]["default"])]
    return []


def _gate_problems(item: str, texts: Mapping) -> list[str]:
    if not item.startswith("`") or _ARROW.search(item):
        return []
    return [_problem(texts, "gate_expected", gate=item)]


def _requirement_problems(items: Sequence[str], spec: spec_tool.Spec, texts: Mapping) -> list[str]:
    """One problem for each requirement id in Done when that the linked specification does not hold."""
    pattern = re.compile(texts["requirement_id"])
    requirements = {requirement.number for requirement in spec.requirements}
    scenarios = {(scenario.requirement, scenario.number) for scenario in spec.scenarios}
    named: dict[str, bool] = {}
    for item in items:
        for match in pattern.finditer(_CODE_SPAN.sub("", item)):
            number = int(match.group(1))
            held = (number, int(match.group(2))) in scenarios if match.group(2) else number in requirements
            named.setdefault(match.group(0), held)
    return [
        _problem(texts, "requirement_unresolved", id=name, spec=spec.path) for name, held in named.items() if not held
    ]


def _portable_problems(
    present: Mapping[str, tuple[str, ...]], sections: Sequence[task_model.Section], texts: Mapping
) -> list[str]:
    patterns = [re.compile(pattern) for pattern in texts["unportable_references"]]
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    for section in sections:
        if section.name.lower() not in present:
            continue
        for line in section.lines:
            for token in _REFERENCE_TOKEN.findall(line):
                reference = token.strip(texts["reference_trim"])
                key = (section.name, reference)
                if (
                    reference
                    and key not in seen
                    and not _URL.match(reference)
                    and any(p.search(reference) for p in patterns)
                ):
                    seen.add(key)
                    problems.append(_problem(texts, "unportable", section=section.name, reference=reference))
    return problems


def _items_of(present: Mapping[str, tuple[str, ...]], name: str, texts: Mapping) -> list[str]:
    """The items of the section ``name``, none when it is absent or says it holds none."""
    items = section_items(present.get(name.lower(), ()))
    return [] if is_none(items, texts) else items


def _section_problems(
    present: Mapping[str, tuple[str, ...]], context: CheckContext, mode: Mapping, texts: Mapping
) -> list[str]:
    names = texts["sections"]
    problems: list[str] = []
    scope = present.get(names["scope"].lower())
    if mode["checkpoint"] and scope is not None and not _CHECKPOINT_PATH.search("\n".join(scope)):
        problems.append(_problem(texts, "scope_checkpoint"))
    checks: tuple[tuple[str, Callable[[str], list[str]]], ...] = (
        (names["sources"], lambda item: _source_problems(item, context.root, texts)),
        (names["open"], lambda item: _open_problems(item, texts)),
        (names["done_when"], lambda item: _gate_problems(item, texts)),
    )
    for name, check_item in checks:
        problems.extend(problem for item in _items_of(present, name, texts) for problem in check_item(item))
    steps = present.get(names["do"].lower())
    if mode["numbered_steps"] and steps is not None and not any(_NUMBERED.match(line.strip()) for line in steps):
        problems.append(_problem(texts, "do_numbered"))
    if context.spec is not None:
        problems.extend(_requirement_problems(_items_of(present, names["done_when"], texts), context.spec, texts))
    return problems


def check(sections: Sequence[task_model.Section], mode: str, context: CheckContext, texts: Mapping) -> tuple[str, ...]:
    """Check a description's sections against the contract in ``mode``; return the headings the contract does not know.

    ``context.root`` resolves the sources' paths; ``context.spec``, when the task links one, resolves the
    requirement ids in Done when.

    Raises:
        ContractError: one problem for each unknown mode, missing or empty required section, misplaced order,
            source without its status or pin or whose path does not exist, Open item without its default, gate
            without its expected result, requirement id the specification does not hold and, by mode, Scope
            without a checkpoint path, Do without a numbered step and a reference another reader cannot open.
    """
    modes = texts["modes"]
    if mode not in modes:
        raise ContractError([_problem(texts, "unknown_mode", mode=mode, modes=", ".join(modes))])
    rules = modes[mode]
    present = present_sections(sections)
    problems = _missing(present, rules["required"], texts)
    problems.extend(_out_of_order(sections, texts))
    problems.extend(_section_problems(present, context, rules, texts))
    if rules["portable"]:
        problems.extend(_portable_problems(present, sections, texts))
    if problems:
        raise ContractError(problems)
    return _unknown(sections, texts)
