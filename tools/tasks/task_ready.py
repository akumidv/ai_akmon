"""Readiness, the mechanical half: the first decision point on a task (design task-model §3.3, specification R5).

*Could a session that never saw the conversation do this task from its description alone?* The first half is the
contract check in the task's mode: a failure is ``not ready``, with the check's problems, and nothing is asked of a
model. A task that passes goes on to the judged half, which A94.3 supplies as ``judge``: a callable that takes the
task and returns its :class:`Readiness`. With no judge the verdict is the mechanical half's alone.

Stdlib-only; nothing happens at import time.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_check
import task_model


@dataclass(frozen=True)
class Readiness:
    """A verdict: whether the task is ready, why not, the headings the contract does not know, and who judged."""

    ready: bool
    problems: tuple[str, ...] = ()
    unknown_sections: tuple[str, ...] = ()
    judged: bool = False


Judge = Callable[[task_model.Task], Readiness]


def assess(
    task: task_model.Task,
    mode: str,
    context: task_check.CheckContext,
    texts: Mapping,
    judge: Judge | None = None,
) -> Readiness:
    """The task's readiness: the contract check in ``mode`` first, the ``judge`` only for a task that passes it.

    ``texts`` are the contract's (``task_check.contract_texts()``).
    """
    try:
        unknown = task_check.check(task.description, mode, context, texts)
    except task_check.ContractError as exc:
        return Readiness(ready=False, problems=exc.problems)
    if judge is None:
        return Readiness(ready=True, unknown_sections=unknown)
    return judge(task)
