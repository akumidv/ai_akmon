"""Shared fixtures of the route and delivery tests: a fake ``hc`` on PATH and a project to route in.

No test starts a real session: the fake records every argument list it gets and answers from a file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_FAKE_HC = """#!{python}
import json, sys
from pathlib import Path

here = Path(__file__).resolve().parent
state = json.loads((here / "state.json").read_text())
args = sys.argv[1:]
with (here / "calls.jsonl").open("a") as log:
    log.write(json.dumps(args) + "\\n")


def fail(kind, code):
    print(json.dumps({{"error": {{"kind": kind, "message": kind}}}}), file=sys.stderr)
    raise SystemExit(code)


if args[0] == "get":
    terminal = state["terminals"].get(args[1])
    if terminal is None:
        fail("not_found", 3)
    print(json.dumps(terminal))
elif args[0] == "send":
    if args[1] not in state["terminals"]:
        fail("not_found", 3)
    if state["send"] != 0:
        fail("status_mismatch", state["send"])
    print("{{}}")
elif args[0] == "run":
    print(json.dumps({{"address": state["opens"]}}))
"""


def terminal(
    address: str = "t1", *, pid: int = 100, program: str = "claude", cwd: str = "/work", **status: str
) -> dict:
    """A terminal document as ``hc get --json`` gives it; ``status`` is the session's own, absent when empty."""
    return {
        "address": address,
        "state": "live",
        "pid": 10,
        "created_ms": 1000,
        "cwd": cwd,
        "foreground": {"argv": [program], "cwd": cwd, "pid": pid},
        "status": status or None,
    }


class FakeHc:
    """A fake ``hc``: its folder goes on PATH."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        program = folder / "hc"
        program.write_text(_FAKE_HC.format(python=sys.executable), encoding="utf-8")
        program.chmod(0o755)
        self.set({"t1": terminal(app="claude-code", state="idle")})

    def set(self, terminals: dict, *, send: int = 0, opens: str = "t9") -> None:
        """What the fake answers from now on; ``send`` is the exit status of a send."""
        state = {"terminals": terminals, "send": send, "opens": opens}
        (self.folder / "state.json").write_text(json.dumps(state), encoding="utf-8")

    def calls(self, verb: str = "") -> list[list[str]]:
        """The argument lists it was run with, those of ``verb`` when given."""
        log = self.folder / "calls.jsonl"
        lines = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
        return [args for args in map(json.loads, lines) if not verb or args[0] == verb]


BRIEF = """# Brief

## Goal

Read one file.

## Sources

- `docs/d.md@abc1234` — design

## Scope

Checkpoint: meta/.ergon/A1-x/sessions/s1.md

## Out of scope

Everything else.

## Working shape

one pass

## Decided

none

## Open

none

## Do

1. Read it.

## Done when

- R1.1

## Report

As the report contract.
"""

REPORT_BODY = """
## Files changed

- tools/x.py

## Public signatures changed

none

## Tests changed

none

## Accept-when

| id | status | test |
|---|---|---|
| R1.1 | green | test_a |

## Decisions

none

## Out-of-scope findings

none

## Gates

- pytest → exit 0

## Commit

abc1234

## For the orchestrator

Done.
"""


class Project:
    """A project root, a brief in it, a fake ``hc``, and a clock the test moves."""

    def __init__(self, tmp_path: Path, name: str = "project") -> None:
        self.root = tmp_path / name
        self.add_marker(self.root)
        self.brief = self.add_brief(self.root, "job")
        self.hc = FakeHc(tmp_path / "bin")
        self.now = 1_000_000.0
        self.env = {"PATH": f"{self.hc.folder}:/usr/bin:/bin"}

    @staticmethod
    def add_marker(root: Path) -> None:
        """What makes ``root`` a project root, with the one source the brief names."""
        (root / "_aitna").mkdir(parents=True, exist_ok=True)
        (root / "_aitna" / ".akmon.toml").write_text("", encoding="utf-8")
        (root / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
        (root / "docs").mkdir(exist_ok=True)
        (root / "docs" / "d.md").write_text("design\n", encoding="utf-8")

    @staticmethod
    def add_brief(root: Path, folder: str) -> Path:
        """Write the brief that follows its contract into ``folder``."""
        path = root / folder / "BRIEF.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(BRIEF, encoding="utf-8")
        return path

    def clock(self) -> float:
        """The test's time."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Move the time on, without waiting."""
        self.now += seconds

    def set_style(self, style: str) -> None:
        """Set the developer's work style."""
        path = self.root / "_aitna" / ".local" / "work.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"style": style}), encoding="utf-8")
