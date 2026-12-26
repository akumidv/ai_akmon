#!/usr/bin/env python3
"""Run the conformance corpus against one implementation (C101).

The corpus is the normative behavioral spec both permanent implementations must pass
(ADR 0020 D01/D03). This runner executes the scenarios at the process boundary — the same
surface a harness invokes — against the Python implementation by default; the Node
implementation joins here as ``--impl node``: the unit tables through ``probe.mjs`` (C103) and
the hooks, run as ``node node_modules/akmon/js/hooks/<name>.mjs`` in a Node-package project
(C104), and the CLI commands whose port has landed (C105), run as ``node node_modules/akmon/js/akmon/cli.mjs``;
in a mounted project (C129) the same files run from the mount, ``node _aitna/akmon/js/...``;
a scenario of a command or tool whose Python file is still unpaired in ``pairing.toml`` is *pending* on node
(a skip that names the file), so the pairing list stays the one honest record of what is outstanding.

Usage:
    python3 meta/conformance/runner.py [--tree REPO] [--impl python] [--area hooks]
                                       [--scenario cli/version] [--record]

``--record`` reseeds the ``[expected]`` section of the named scenario(s) from the live
behavior of the implementation under test. Seeding is a mechanical half of a two-step act:
the corpus records what the implementation does, a human reviews that the recorded behavior
is what the standard means, and only then does the record become the spec.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

CORPUS_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(CORPUS_ROOT))
sys.path.insert(0, str(CORPUS_ROOT.parents[1]))

from corpus import (  # noqa: E402
    CORPUS_ROOT as CORPUS,
)
from corpus import (  # noqa: E402
    REPO_ROOT,
    CorpusError,
    ExpectedSpec,
    RunEnv,
    Scenario,
    build_snapshot,
    load_scenarios,
    materialize_fixture,
    python_metadata,
)
from coverage import check_coverage, load_exceptions, table_rows  # noqa: E402
from normalize import NORM_VERSION, Ctx, normalize  # noqa: E402
from pairing import check_pairing, is_ported  # noqa: E402

from common import versions  # noqa: E402
from common.runtime import harness_binaries  # noqa: E402

#: The variable Claude Code sets in a hook process to say whether an owner is present (ADR-0025/D06).
SESSION_ATTENDED_ENV = "CLAUDE_CODE_SESSION_ATTENDED"
RETIRED_DEV_ROOT_ENV = "AITNA_ROOT"
IMPL_SCOPE = {"python": ("shared", "python"), "node": ("shared", "node")}
#: The Python file that owns each CLI command: the node implementation runs a CLI scenario only when
#: that file has its port (``pairing.is_ported``). ``path``, ``hook`` and ``version`` live in the dispatcher.
COMMAND_FILE = {
    "init": "src/akmon/_init.py",
    "update": "src/akmon/_update.py",
    "sync": "bin/sync.py",
    "verify": "bin/verify.py",
    "check": "bin/check.py",
    "trust": "src/akmon/_trust.py",
    "learn": "src/akmon/_learn.py",
    "path": "src/akmon/cli.py",
    "hook": "src/akmon/cli.py",
    "tool": "src/akmon/cli.py",
    "version": "src/akmon/cli.py",
}
#: One finding line as ``common.findings.render`` prints it: ``SEVERITY code[ target]: …``.
FINDING_LINE = re.compile(r"^(OK|WARN|ERROR) ([a-z][a-z_]*\.[a-z0-9-]+)[ :]")


@dataclass
class Outcome:
    """One scenario's report line: its id, its status, and the detail on failure."""

    scenario: str
    status: str  # pass | fail | skip
    detail: str = ""


def _hide_binaries_from_path(binaries: Sequence[str], scratch: Path) -> str:
    """PATH with every directory holding one of ``binaries`` shadowed by a copy that lacks them all.

    The corpus tests the corpus's own contract, not the host's live harnesses: verify's
    ``codex.host-trust`` would otherwise run a live app-server RPC against the host's Codex
    (slow, and host-state-dependent), and the second-opinion chain's head — which init prints and
    the status line shows — is the first *present* carrier, so an installed harness would change
    an expected line from host to host (ADR 0024/D11 takes presence from `PATH` and nothing else).
    Live harness probes are N10's job.
    """
    hidden = set(binaries)
    entries = []
    for index, entry in enumerate(os.environ.get("PATH", "").split(os.pathsep)):
        directory = Path(entry).absolute() if entry else None
        if directory and any((directory / binary).exists() for binary in hidden):
            shadow = scratch / f"path-{index}"
            shadow.mkdir(parents=True, exist_ok=True)
            for child in directory.iterdir():
                if child.name not in hidden and not os.path.lexists(shadow / child.name):
                    (shadow / child.name).symlink_to(child)
            entries.append(str(shadow))
        else:
            entries.append(entry)
    return os.pathsep.join(entries)


def _hidden_programs(tree: Path) -> tuple[str, ...]:
    """The host's programs no scenario may reach: the harnesses, and the terminal wrapper the tree delivers through.

    One set for every caller, because they fill the same shadow folders: a program one of them left
    in would be found by the next.
    """
    data = tree / "tools" / "model_routing" / "delivery.json"
    wrapper = [json.loads(data.read_text(encoding="utf-8"))["wrapper"]["program"]] if data.is_file() else []
    return (*harness_binaries(), *wrapper)


def _run_days() -> tuple[str, ...]:
    """The calendar days of this moment: the host's local day and the UTC day, when they differ.

    A process under test stamps its dates in either (``akmon learn`` records UTC), so near
    midnight both are the run's own.
    """
    now = datetime.datetime.now().astimezone()
    return tuple(dict.fromkeys((now.date().isoformat(), now.astimezone(datetime.UTC).date().isoformat())))


def _impl_version(repo: Path, impl: str) -> str:
    """The version the run's ``{{version}}`` token normalizes to: the CLI's for python, package.json's for node.

    The Python side keeps its CLI probe (the corpus exercises the real entry point); the node
    side reads the repo's ``package.json`` directly — the version carrier at C103, before the
    CLI exists to probe it.
    """
    if impl == "python":
        result = subprocess.run(
            [sys.executable, str(repo / "src" / "akmon" / "cli.py"), "version"],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(repo / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
            check=True,
        )
        return result.stdout.strip()
    manifest = repo / "package.json"
    if not manifest.is_file():
        raise CorpusError(
            f"prerequisite of --impl node: {manifest} (the node implementation's version carrier) is absent"
        )
    try:
        version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
    except (ValueError, KeyError) as exc:
        raise CorpusError(
            f"prerequisite of --impl node: {manifest} carries no version field ({type(exc).__name__})"
        ) from exc
    return str(version)


def _materialize_tokens(text: str, ctx: Ctx) -> str:
    """Scenario-side token substitution (fixture files, payloads, argv).

    The mirror of normalize in the reverse direction: a token in scenario text becomes the
    host fact.
    """
    for token, raw in (
        ("{{root}}", ctx.root),
        ("{{mount}}", ctx.mount),
        ("{{tree}}", ctx.tree),
        ("{{repo}}", ctx.repo),
        ("{{tmp}}", ctx.tmp),
    ):
        if raw:
            text = text.replace(token, raw)
    return text.replace("{{version}}", ctx.version)


def _normalize_leaves(value: object, ctx: Ctx) -> object:
    if isinstance(value, str):
        return normalize(value, ctx)
    if isinstance(value, list):
        return [_normalize_leaves(item, ctx) for item in value]
    if isinstance(value, dict):
        return {key: _normalize_leaves(item, ctx) for key, item in value.items()}
    return value


def json_text(value: object) -> str:
    """``json.dumps(value)``, spelled without recursion: a payload member nested thousands deep is carried.

    ``json.dumps`` recurses once per level: the floor's interpreter (3.12) stops it past 9996
    levels and 3.11 stopped it near a thousand, while a scenario that pins a deep payload
    (``hooks/delegation-nudge-deep-tool-name``) nests five thousand. Same separators, escaping
    and number spelling as the default ``json.dumps``.
    """
    out: list[str] = []
    # Literal text (a str) or a value still to spell (a 1-tuple), in reverse output order.
    stack: list[str | tuple[object]] = [(value,)]
    while stack:
        entry = stack.pop()
        if isinstance(entry, str):
            out.append(entry)
            continue
        (item,) = entry
        if not isinstance(item, dict | list):
            out.append(json.dumps(item))
            continue
        members = list(item.items()) if isinstance(item, dict) else [(None, element) for element in item]
        parts: list[str | tuple[object]] = ["{" if isinstance(item, dict) else "["]
        for index, (key, element) in enumerate(members):
            prefix = (", " if index else "") + ("" if key is None else f"{json.dumps(key)}: ")
            if prefix:
                parts.append(prefix)
            parts.append((element,))
        parts.append("}" if isinstance(item, dict) else "]")
        stack.extend(reversed(parts))
    return "".join(out)


def _toml_string(value: str) -> str:
    """A TOML basic string literal: JSON escaping is a subset of TOML's, and valid as such."""
    return json.dumps(value, ensure_ascii=False)


def _toml_value(value: object) -> str:
    """One TOML inline value: a scalar, an array, or an inline table (arrays of objects included)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        members = ", ".join(f"{_toml_key(k)} = {_toml_value(v)}" for k, v in value.items())
        return f"{{ {members} }}" if value else "{}"
    if value is None:
        raise CorpusError("a JSON null has no TOML spelling: pin this output with `stdout` instead of `stdout_json`")
    raise CorpusError(f"not a JSON value: {value!r}")


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else _toml_string(key)


def _toml_tables(value: dict, table: str) -> str:
    """A JSON object as TOML under ``[<table>]``: its non-object members, then one sub-table per object member.

    A TOML table must not be re-opened, and a key after a ``[<table>.<key>]`` header belongs to
    that header — so every non-object member is written before the first sub-table. Header
    segments are quoted like keys, so a member name holding a dot stays one segment.
    """
    lines = [f"[{table}]"]
    lines.extend(f"{_toml_key(k)} = {_toml_value(v)}" for k, v in value.items() if not isinstance(v, dict))
    for key, item in value.items():
        if isinstance(item, dict):
            lines.append(_toml_tables(item, f"{table}.{_toml_key(key)}"))
    return "\n".join(lines)


def _build_local_repo(snapshot: Path, work: Path, version: str) -> Path:
    """The local standard-tree git repo an init/update scenario's --repo names.

    A copy of the corpus snapshot (the controlled tree), committed and tagged
    ``v<version>`` — so a scenario can attach from a repository without network or
    credentials, and the tagged content is corpus-controlled.
    """
    local = work / "repo"
    shutil.rmtree(local, ignore_errors=True)
    local.mkdir(parents=True)
    for child in snapshot.iterdir():
        target = local / child.name
        if child.is_dir():
            shutil.copytree(child, target, symlinks=True)
        else:
            shutil.copy2(child, target)
    subprocess.run(["git", "init", "-b", "main"], cwd=local, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Corpus"], cwd=local, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "corpus@akmon.local"], cwd=local, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=local, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "standard tree snapshot"], cwd=local, check=True, capture_output=True)
    subprocess.run(["git", "tag", f"v{version}"], cwd=local, check=True, capture_output=True)
    return local


@dataclass
class RunCtx:
    """The run's inputs: the tree, the work dir and the implementation under test."""

    repo: Path
    snapshot: Path
    work: Path
    version: str
    impl: str = "python"


def _run_node_unit(scenario: Scenario, ctx: RunCtx) -> tuple[int, str, str, Ctx]:
    """The node implementation's unit run: the same table through ``probe.mjs``, no consumer project.

    Units test the functions of the tree that a JS port cannot inherit — stdlib gaps and shared
    data-driven answers alike — against its recorded answer, not process
    behavior, so no fixture is materialized: the snapshot (the corpus-controlled copy of the
    tree under test) is the tree, the work dir is the cwd, and the document the probe prints
    is compared with the scenario's pinned stdout byte for byte, as on the Python side.
    """
    run_spec = scenario.run
    node = shutil.which("node")
    if node is None:
        raise CorpusError("prerequisite of --impl node units: the node binary is not on PATH (node >= 22 is the floor)")
    probe = CORPUS / "probe.mjs"
    if not probe.is_file():
        raise CorpusError(
            "prerequisite of --impl node units: probe.mjs (the JS mouth for unit tables, at probe.py's "
            "contract) has not landed yet"
        )
    first_days = _run_days()
    result = subprocess.run(
        [node, str(probe), "--tree", str(ctx.snapshot), run_spec.probe, str(CORPUS / "units" / run_spec.table)],
        cwd=ctx.work,
        env={
            **{key: value for key, value in os.environ.items() if key != RETIRED_DEV_ROOT_ENV},
            "PATH": _hide_binaries_from_path(_hidden_programs(ctx.snapshot), ctx.work / "path-shadow"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return (
        result.returncode,
        result.stdout,
        result.stderr,
        Ctx(root="", mount="", tree=str(ctx.snapshot), tmp="", version=ctx.version, repo="", days=first_days),
    )


def _python_path(tree: Path, ctx: Ctx) -> str:
    """``PYTHONPATH`` of a Python CLI run: the snapshot's ``src`` and the installed-package metadata."""
    return os.pathsep.join([str(tree / "src"), str(python_metadata(Path(ctx.tmp).parent, ctx.version))])


def _node_carrier_dir(proj_dir: Path, attach: str) -> Path | None:
    """Where a Node consumer's akmon tree sits: ``node_modules/akmon`` (package), the mount, or none.

    Both are links to the tree under test, spelled unresolved the way the consumer's wiring and
    CLI calls name them (ADR 0020 D05; the C129 amendment of D02 for the mount).
    """
    if attach == "native":
        return proj_dir / "node_modules" / "akmon"
    if attach == "mount":
        return proj_dir / "_aitna" / "akmon"
    return None


def _command_for(
    scenario: Scenario, tree: Path, proj_dir: Path, ctx: Ctx, impl: str = "python"
) -> tuple[list[str], str, dict]:
    """The process-boundary command for one scenario: argv, the stdin payload, and the env additions."""
    run_spec = scenario.run
    fixture = scenario.fixture
    argv = tuple(_materialize_tokens(a, ctx) for a in run_spec.argv)
    args = tuple(_materialize_tokens(a, ctx) for a in run_spec.args)
    if scenario.kind == "hook":
        # The harness's own entry: package wiring calls the launcher (Python) or the script inside
        # node_modules/akmon (Node, ADR 0020 D05); mounted wiring the script inside the mount.
        if impl == "node" and fixture.attach in ("native", "mount"):
            script = _node_carrier_dir(proj_dir, fixture.attach) / "js" / "hooks" / f"{run_spec.script}.mjs"
            command = ["node", str(script), *args]
        elif fixture.attach == "native":
            command = [str(proj_dir / ".venv" / "bin" / "akmon"), "hook", run_spec.script, *args]
        else:
            command = [sys.executable, str(tree / "hooks" / f"{run_spec.script}.py"), *args]
        payload = _materialize_tokens(json_text(run_spec.payload), ctx) if run_spec.payload else ""
        return command, payload, {}
    if scenario.kind == "cli":
        if impl == "node":
            # A consumer runs the package it installed, or its mount; the carrier link makes that the tree.
            cli = _node_carrier_dir(proj_dir, fixture.attach) or tree
            return ["node", str(cli / "js" / "akmon" / "cli.mjs"), *argv], "", {}
        command = [sys.executable, str(tree / "src" / "akmon" / "cli.py"), *argv]
        return command, "", {"PYTHONPATH": _python_path(tree, ctx)}
    if scenario.kind == "tool":
        if impl == "node":
            # The tool inside the package the consumer installed, as `akmon tool` will run it (C108).
            carrier = _node_carrier_dir(proj_dir, fixture.attach) or tree
            return ["node", str(carrier / "js" / "tools" / f"{run_spec.tool}.mjs"), *argv], "", {}
        return [sys.executable, str(tree / "tools" / f"{run_spec.tool}.py"), *argv], "", {}
    # unit: the table is the expectation; the probe is only the implementation's mouth.
    return (
        [
            sys.executable,
            str(CORPUS / "probe.py"),
            "--tree",
            str(tree),
            run_spec.probe,
            str(CORPUS / "units" / run_spec.table),
        ],
        "",
        {},
    )


def _with_fixture_programs(path: str, proj: Path, programs: Sequence[str]) -> str:
    """``path`` with the folders of the scenario's fake programs first."""
    folders = dict.fromkeys(str((proj / relative).parent) for relative in programs)
    return os.pathsep.join([*folders, path])


def scenario_env(scenario: Scenario, run: RunCtx, run_tmp: Path) -> dict[str, str]:
    """The environment of the process under test: the host's, a private TMPDIR, no harness, the scenario's own."""
    # The host's attendance statement (ADR-0025/D06) is the host's, not the scenario's: a scenario that
    # needs it sets it in its own `[env]`; one that does not runs as if the host stated nothing.
    # The retired `AITNA_ROOT` (ADR 0022 D09) is scrubbed the same way: `verify` warns while it is set, so a
    # developer shell that exports it would change every scenario's output.
    unstated = {SESSION_ATTENDED_ENV, RETIRED_DEV_ROOT_ENV}
    host = {key: value for key, value in os.environ.items() if key not in unstated}
    return {
        **host,
        "TMPDIR": str(run_tmp),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PATH": _hide_binaries_from_path(_hidden_programs(run.snapshot), run.work / "path-shadow"),
        **scenario.env,
    }


def warmup_sync(scenario: Scenario, run: RunCtx, env: dict[str, str]) -> Callable[[Path, Path], None]:
    """The fixture's warmup: the project's sync (write) by the implementation under test.

    The mounted script, or the implementation's own package CLI. A node fixture is synced by
    the JS ``sync`` (C105): the hooks and the CLI commands under test then read a project the
    implementation itself wrote, as a consumer's does.
    """

    def warmup(proj: Path, tree: Path) -> None:
        if run.impl == "node":
            carrier = _node_carrier_dir(proj, scenario.fixture.attach) or tree
            warm = ["node", str(carrier / "js" / "akmon" / "cli.mjs"), "sync", "--project-root", str(proj)]
        elif scenario.fixture.attach == "mount":
            warm = [sys.executable, str(proj / "_aitna" / "akmon" / "bin" / "sync.py"), "--project-root", str(proj)]
        else:
            warm = [sys.executable, str(tree / "src" / "akmon" / "cli.py"), "sync", "--project-root", str(proj)]
        metadata = python_metadata(run.work, run.version)
        result = subprocess.run(
            warm,
            cwd=proj,
            env={**env, "PYTHONPATH": os.pathsep.join([str(tree / "src"), str(metadata)])},
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise CorpusError(
                f"{scenario.id}: warmup sync failed (exit {result.returncode}):\n" + result.stdout + result.stderr
            )

    return warmup


def run_ctx_for(scenario: Scenario, run: RunCtx, located: tuple[Path, Path, Path], local_repo: Path | None) -> Ctx:
    """The normalization ctx of one materialized run; ``located`` is (project root, tree, run tempdir)."""
    proj_dir, tree, run_tmp = located
    fixture = scenario.fixture
    native_node = run.impl == "node" and fixture.attach == "native"
    return Ctx(
        root=str(proj_dir),
        mount=str(proj_dir / "_aitna" / "akmon") if fixture.attach == "mount" else "",
        tree=str(tree),
        tmp=str(run_tmp),
        version=run.version,
        repo=str(local_repo) if local_repo else "",
        days=_run_days(),
        carrier=str(proj_dir / "node_modules" / "akmon") if native_node else "",
    )


def seed_tmp_files(scenario: Scenario, run_tmp: Path, ctx: Ctx) -> None:
    """Write the fixture's ``tmp_files`` (hook markers and counters) into the run tempdir, tokens materialized."""
    for relative, content in scenario.fixture.tmp_files.items():
        target = run_tmp / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_materialize_tokens(content, ctx), encoding="utf-8")


def _run(scenario: Scenario, run: RunCtx) -> tuple[int, str, str, Ctx]:
    """Execute one scenario; returns (exit, stdout, stderr, the run's normalization ctx)."""
    if run.impl == "node" and scenario.kind == "unit":
        return _run_node_unit(scenario, run)
    tag = scenario.id.replace("/", "-")
    run_tmp = run.work / f"tmp-{tag}"
    run_tmp.mkdir(parents=True)
    fixture = scenario.fixture
    first_days = _run_days()
    env = scenario_env(scenario, run, run_tmp)
    # The tree is the corpus-controlled snapshot (or a private override copy): a mounted
    # consumer links it, a native one runs the CLI inside it as its embedded tree.
    run_env = RunEnv(snapshot=run.snapshot, repo=run.repo, work=run.work, version=run.version, impl=run.impl)
    proj_dir, tree = materialize_fixture(fixture, run_env, tag, warmup_sync(scenario, run, env))
    local_repo = _build_local_repo(run.snapshot, run.work, run.version) if fixture.repo else None
    ctx = dataclasses.replace(run_ctx_for(scenario, run, (proj_dir, tree, run_tmp), local_repo), days=first_days)
    seed_tmp_files(scenario, run_tmp, ctx)
    # A scenario's own env may name the run's private directories (`HOME = "{{tmp}}"`): the files it
    # seeds in `tmp_files` then stand in for the home directory a tool reads one declared file from.
    env.update({key: _materialize_tokens(value, ctx) for key, value in scenario.env.items()})
    env["PATH"] = _with_fixture_programs(env["PATH"], proj_dir, fixture.on_path)
    command, payload, extra_env = _command_for(scenario, tree, proj_dir, ctx, run.impl)
    env.update(extra_env)
    result = subprocess.run(command, cwd=proj_dir, env=env, input=payload, capture_output=True, text=True, check=False)
    last_days = _run_days()
    if last_days != first_days:  # a run across midnight: both days are the run's own
        ctx = dataclasses.replace(ctx, days=tuple(dict.fromkeys(first_days + last_days)))
    return result.returncode, result.stdout, result.stderr, ctx


def _stream_diff(want: str, actual: str) -> str:
    """A unified diff between two normalized streams (the expectation first)."""
    return "".join(
        difflib.unified_diff(
            want.splitlines(keepends=True),
            actual.splitlines(keepends=True),
            fromfile="expected",
            tofile="actual",
        )
    )


def _stdout_json_problem(stdout: str, expected_json: dict, ctx: Ctx) -> str | None:
    """The stdout_json mismatch text, or None when the parsed JSON equals the expectation."""
    try:
        actual_json = _normalize_leaves(json.loads(stdout), ctx)
    except (ValueError, TypeError) as exc:
        return f"stdout_json: actual stdout is not one JSON document ({exc!r})"
    want = _normalize_leaves(expected_json, ctx)
    if actual_json != want:
        rendered_want = json.dumps(want, indent=2, sort_keys=True, ensure_ascii=False)
        rendered_actual = json.dumps(actual_json, indent=2, sort_keys=True, ensure_ascii=False)
        return "stdout_json:\n" + _stream_diff(rendered_want, rendered_actual)
    return None


def _file_problems(expected: ExpectedSpec, proj: Path, tree: Path, ctx: Ctx) -> list[str]:
    """Every mismatch of the expected files (and absent files) against the run's project."""
    problems: list[str] = []
    for relative, recorded in expected.files.items():
        want = recorded
        if want.startswith("ref:tree:"):
            want = normalize((tree / want.removeprefix("ref:tree:")).read_text(encoding="utf-8"), ctx)
        target = proj / relative
        if not target.is_file():
            problems.append(f"file {relative}: expected to exist, missing")
            continue
        actual = normalize(target.read_text(encoding="utf-8"), ctx)
        if actual != want:
            problems.append(f"file {relative}:\n" + _stream_diff(want, actual))
    problems.extend(
        f"file {relative}: expected absent, present" for relative in expected.file_absent if (proj / relative).exists()
    )
    return problems


def claimed_codes(covers: tuple[str, ...]) -> set[str]:
    """The finding codes a scenario claims (its ``code:<id>`` covers entries)."""
    return {item.removeprefix("code:") for item in covers if item.startswith("code:")}


def owned_codes() -> frozenset[str]:
    """Codes one ecosystem owns whole (coverage.toml ``[ecosystem]`` ``code:<code>`` entries)."""
    return load_exceptions().owned_codes()


def finding_lines(stdout: str, excluded: frozenset[str]) -> list[str]:
    """Every finding line of a normalized stdout but those of ``excluded`` codes, in output order.

    ``findings`` mode: a shared scenario pins every shared finding line; a code an ecosystem
    owns whole (the standard-tree layout, the carrier's pin, the launcher) prints lines only
    that ecosystem's scenarios pin (ADR 0020 D02).
    """
    lines = []
    for line in stdout.splitlines():
        match = FINDING_LINE.match(line)
        if match and match.group(2) not in excluded:
            lines.append(line)
    return lines


def _cover_problems(covers: tuple[str, ...], stdout: str) -> list[str]:
    """The claimed codes no finding line of the actual stdout carries (a line match, not a substring)."""
    printed = {match.group(2) for line in stdout.splitlines() if (match := FINDING_LINE.match(line))}
    missing = sorted(claimed_codes(covers) - printed)
    return [f"covers 'code:{code}': no finding line of the actual stdout carries it" for code in missing]


#: The release ref the running version names, as an expectation spells it: ``v{{version}}`` for a
#: final release, ``main`` for any other version (``_init._tag_for_version`` and its JS twin). A
#: scenario writes it where an output names that ref, so it holds at a development version and at
#: a release alike.
REF_PLACEHOLDER = "{{ref}}"


def ref_spelling(version: str) -> str:
    """What :data:`REF_PLACEHOLDER` stands for at ``version``, in normalized form."""
    return "v{{version}}" if versions.is_final(version) else "main"


def _expand_ref(expected: ExpectedSpec, ctx: Ctx) -> ExpectedSpec:
    """``expected`` with :data:`REF_PLACEHOLDER` spelled for the running version in its text expectations."""
    ref = ref_spelling(ctx.version)

    def spell(text: str) -> str:
        return text.replace(REF_PLACEHOLDER, ref)

    return dataclasses.replace(
        expected,
        stdout=None if expected.stdout is None else spell(expected.stdout),
        stderr=None if expected.stderr is None else spell(expected.stderr),
        stderr_contains=tuple(spell(item) for item in expected.stderr_contains),
        findings=None if expected.findings is None else tuple(spell(line) for line in expected.findings),
        files={relative: spell(text) for relative, text in expected.files.items()},
    )


def _kept(written: str | None, recorded: str, ctx: Ctx) -> str:
    """The text a re-record writes: the scenario's own spelling (tokens and all) when it still holds."""
    if written is not None and written.replace(REF_PLACEHOLDER, ref_spelling(ctx.version)) == recorded:
        return written
    return recorded


def _compare(scenario: Scenario, exit_code: int, stdout: str, stderr: str, ctx: Ctx) -> str:
    """Empty string on match; a diff of every mismatch on failure."""
    expected = _expand_ref(scenario.expected, ctx)
    actual_stdout = normalize(stdout, ctx)
    actual_stderr = normalize(stderr, ctx)
    problems: list[str] = []
    if exit_code != expected.exit:
        problems.append(f"exit: expected {expected.exit}, got {exit_code}")
    if expected.stdout is not None and actual_stdout != expected.stdout:
        problems.append("stdout:\n" + _stream_diff(expected.stdout, actual_stdout))
    if expected.findings is not None:
        actual_findings = finding_lines(actual_stdout, owned_codes())
        if actual_findings != list(expected.findings):
            problems.append(
                "findings:\n" + _stream_diff("\n".join(expected.findings) + "\n", "\n".join(actual_findings) + "\n")
            )
    if expected.stdout_json is not None:
        json_problem = _stdout_json_problem(stdout, expected.stdout_json, ctx)
        if json_problem:
            problems.append(json_problem)
    if expected.stderr is not None and actual_stderr != expected.stderr:
        problems.append("stderr:\n" + _stream_diff(expected.stderr, actual_stderr))
    problems.extend(
        f"stderr: expected to contain {needle!r}" for needle in expected.stderr_contains if needle not in actual_stderr
    )
    problems.extend(_file_problems(expected, Path(ctx.root), Path(ctx.tree), ctx))
    problems.extend(_cover_problems(scenario.covers, stdout))
    if scenario.kind == "unit":
        problems.extend(_answered_problems(scenario, stdout))
    return "\n".join(problems)


def _answered_problems(scenario: Scenario, stdout: str) -> list[str]:
    """A unit run must have answered every row of its table, and at least one (C116).

    ``ok`` alone is green for a probe that answered nothing — an emptied table, a probe that
    skips a family — so the probe's ``answered`` count is held to the table's row count.
    """
    rows = table_rows(tomllib.loads((CORPUS / "units" / scenario.run.table).read_text(encoding="utf-8")))
    try:
        answered = json.loads(stdout).get("answered")
    except (json.JSONDecodeError, AttributeError):
        return [f"units: the probe printed no answer document for {scenario.run.table}"]
    if not isinstance(answered, int) or isinstance(answered, bool) or answered <= 0:
        return [f"units: the probe answered {answered!r} rows of {scenario.run.table}; at least one is owed"]
    if answered != rows:
        return [f"units: the probe answered {answered} rows of {scenario.run.table}, which holds {rows}"]
    return []


def _records_findings(scenario: Scenario, stdout: str) -> bool:
    """Whether ``--record`` writes ``findings`` rather than the exact stdout.

    Exact stdout wherever it can be shared spec. A shared scenario whose output carries a line
    of an ecosystem-owned code cannot pin that output whole, so it pins its shared finding lines.
    """
    if scenario.ecosystem != "shared":
        return False
    owned = owned_codes()
    return any((match := FINDING_LINE.match(line)) and match.group(2) in owned for line in stdout.splitlines())


def _record_block(scenario: Scenario, exit_code: int, stdout: str, stderr: str, ctx: Ctx) -> str:
    """The [expected] section a --record run writes back into the scenario file.

    A key after a ``[expected.<sub>]`` header belongs to that sub-table (C128), so every
    top-level ``expected`` key is written first and the sub-tables (``stdout_json``, ``files``)
    after them.
    """
    proj = Path(ctx.root)
    expected = scenario.expected
    lines = ["[expected]", f"exit = {exit_code}"]
    tables: list[str] = []
    if expected.stderr_contains:  # hand-written, never recorded: keep it as the author left it
        lines.append(f"stderr_contains = [{', '.join(_toml_string(item) for item in expected.stderr_contains)}]")
    else:
        lines.append(f"stderr = {_toml_string(_kept(expected.stderr, normalize(stderr, ctx), ctx))}")
    if expected.stdout_json is not None:
        tables.append(_toml_tables(_normalize_leaves(json.loads(stdout), ctx), "expected.stdout_json"))
    elif _records_findings(scenario, normalize(stdout, ctx)):
        recorded = finding_lines(normalize(stdout, ctx), owned_codes())
        lines.append("findings = [" + "".join(f"\n  {_toml_string(line)}," for line in recorded) + "\n]")
    else:
        lines.append(f"stdout = {_toml_string(_kept(expected.stdout, normalize(stdout, ctx), ctx))}")
    if expected.file_absent:
        lines.append(f"file_absent = [{', '.join(_toml_string(item) for item in expected.file_absent)}]")
    if expected.files:
        tables.append("[expected.files]")
        for relative in expected.files:
            target = proj / relative
            actual = normalize(target.read_text(encoding="utf-8"), ctx) if target.is_file() else "<missing>"
            tables.append(f"{_toml_string(relative)} = {_toml_string(_kept(expected.files[relative], actual, ctx))}")
    return "\n".join(lines + tables)


def _apply_record(path: Path, block: str) -> None:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    index = next((i for i, line in enumerate(lines) if line.strip() == "[expected]"), None)
    if index is None:
        lines.append("")
    else:
        lines = lines[:index]
    path.write_text("\n".join(lines).rstrip() + "\n\n" + block + "\n", encoding="utf-8")


def _wanted_scenarios(scenarios: list[Scenario], scenario_ids: list[str]) -> list[Scenario]:
    """The subset an explicit --scenario list selects: a full id, or its stem when unambiguous."""
    stems = {sid.split("/")[-1]: sid for sid in scenario_ids if "/" not in sid}
    full = {sid for sid in scenario_ids if "/" in sid}
    return [s for s in scenarios if s.id in full or (s.id.split("/")[-1] in stems and s.id in stems.values())]


def _pending_file(scenario: Scenario, repo: Path) -> str | None:
    """The unported Python file a node run of this scenario waits for, or ``None`` when it can run.

    A CLI scenario waits for the file of its command (``akmon tool <tool>`` for the tool's file
    too), a tool scenario for the tool's file; a hook scenario never waits (the hooks are
    paired). Derived from the pairing gate's own answer, so
    the moment a port lands its scenarios are in scope, and nothing is listed twice.

    Only a file that exists can wait for a port (C116): ``akmon tool`` naming a tool the tree does
    not carry is the CLI's refusal, which runs on both implementations, and a tool scenario naming
    a missing tool is a corpus error, never a skip.
    """
    if scenario.kind == "cli":
        command = scenario.run.argv[0] if scenario.run.argv else None
        rel = COMMAND_FILE.get(command or "")
        if rel is None:
            raise CorpusError(f"{scenario.id}: the runner knows no source file for command {command!r}")
        tool = f"tools/{scenario.run.argv[1]}.py" if command == "tool" and len(scenario.run.argv) > 1 else None
        if tool is not None and (repo / tool).is_file() and not is_ported(repo, tool):
            return tool
    elif scenario.kind == "tool":
        rel = f"tools/{scenario.run.tool}.py"
        if not (repo / rel).is_file():
            raise CorpusError(f"{scenario.id}: the tool {rel} does not exist in the tree under test")
    else:
        return None
    return None if is_ported(repo, rel) else rel


def _skip(scenario: Scenario, impl: str) -> Outcome:
    """A skip for a scenario outside the implementation's ecosystem scope."""
    return Outcome(scenario.id, "skip", f"ecosystem {scenario.ecosystem} not in scope of impl {impl}")


def _record_outcome(scenario: Scenario, ctx: RunCtx) -> Outcome:
    """Run a scenario and write its observed behavior back into the scenario file."""
    exit_code, stdout, stderr, norm = _run(scenario, ctx)
    path = CORPUS / "scenarios" / f"{scenario.id}.toml"
    _apply_record(path, _record_block(scenario, exit_code, stdout, stderr, norm))
    return Outcome(scenario.id, "recorded", f"exit={exit_code}")


def _judge_outcome(scenario: Scenario, ctx: RunCtx) -> Outcome:
    """Run a scenario and compare it with its recorded expectations."""
    exit_code, stdout, stderr, norm = _run(scenario, ctx)
    problems = _compare(scenario, exit_code, stdout, stderr, norm)
    if problems:
        return Outcome(scenario.id, "fail", problems)
    return Outcome(scenario.id, "pass")


def _print_report(impl: str, version: str, outcomes: list[Outcome], repo: Path, *, run_gates: bool = True) -> int:
    """The runner's final report: every outcome, the gates on a full run, and the process exit code."""
    print(f"conformance corpus v{NORM_VERSION} · impl {impl} · version {version}")
    for outcome in outcomes:
        print(f"  {outcome.status:<8} {outcome.scenario}")
        if outcome.detail:
            for line in outcome.detail.splitlines():
                print(f"           {line}")
    failed = [o for o in outcomes if o.status == "fail"]
    if not run_gates:
        if failed:
            print(f"{len(failed)} of {len(outcomes)} scenarios failed")
            return 1
        print(
            f"{len(outcomes)} scenarios: "
            f"{sum(o.status == 'pass' for o in outcomes)} pass, "
            f"{sum(o.status == 'skip' for o in outcomes)} skip"
        )
        return 0
    coverage_gaps = 0
    for finding in check_coverage(repo):
        severity = finding.severity.upper()
        print(f"  {severity:<8} {finding.code} {finding.message}")
        coverage_gaps += finding.severity != "ok"
    pairing_gaps = 0
    for finding in check_pairing(repo):
        severity = finding.severity.upper()
        print(f"  {severity:<8} {finding.code} {finding.message}")
        pairing_gaps += finding.severity != "ok"
    if failed or coverage_gaps or pairing_gaps:
        print(
            f"{len(failed)} of {len(outcomes)} scenarios failed; "
            f"coverage gate: {coverage_gaps} finding(s), pairing gate: {pairing_gaps} finding(s)"
        )
        return 1
    print(
        f"{len(outcomes)} scenarios: "
        f"{sum(o.status == 'pass' for o in outcomes)} pass, "
        f"{sum(o.status == 'skip' for o in outcomes)} skip; coverage gate ok, pairing gate ok"
    )
    return 0


def run_scenarios(repo: Path, impl: str, areas: list[str], scenario_ids: list[str], *, record: bool) -> int:
    """Run the corpus against one implementation, print the report, and return the exit code.

    The gates (coverage, pairing) run on a full run only: with ``--area`` the run is a slice
    of the corpus (one area, or several named ones) and its gate verdicts would be about the rest
    as much as the slice.
    """
    areas = list(dict.fromkeys(areas))  # `--area x --area x` is one slice: each scenario runs once
    version = _impl_version(repo, impl)
    run_gates = not areas
    with tempfile.TemporaryDirectory(prefix="akmon-conformance-") as raw:
        work = Path(raw)
        snapshot = build_snapshot(repo, work)
        scenarios = (
            [s for area in areas for s in load_scenarios(area, strict_seeded=not record)]
            if areas
            else load_scenarios(None, strict_seeded=not record)
        )
        if scenario_ids:
            scenarios = _wanted_scenarios(scenarios, scenario_ids)
        scope = IMPL_SCOPE[impl]
        run_ctx = RunCtx(repo=repo, snapshot=snapshot, work=work, version=version, impl=impl)
        outcomes: list[Outcome] = []
        for scenario in scenarios:
            if scenario.ecosystem not in scope:
                outcomes.append(_skip(scenario, impl))
                continue
            try:
                pending = _pending_file(scenario, repo) if impl == "node" else None
                if pending is not None:
                    outcomes.append(
                        Outcome(scenario.id, "skip", f"pending on node: {pending} has no port yet (pairing.toml)")
                    )
                    continue
                if record and scenario.kind == "unit":  # a unit table is its own expectation
                    outcomes.append(_judge_outcome(scenario, run_ctx))
                elif record:
                    outcomes.append(_record_outcome(scenario, run_ctx))
                else:
                    outcomes.append(_judge_outcome(scenario, run_ctx))
            except CorpusError as exc:
                outcomes.append(Outcome(scenario.id, "fail", str(exc)))
    return _print_report(impl, version, outcomes, repo, run_gates=run_gates)


def main(argv: list[str] | None = None) -> int:
    """Parse the runner's CLI and run the corpus once; return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tree",
        default=str(REPO_ROOT),
        help="the repository under test (default: the corpus's own repo)",
    )
    parser.add_argument("--impl", choices=sorted(IMPL_SCOPE), default="python")
    parser.add_argument(
        "--area",
        action="append",
        default=[],
        choices=["hooks", "cli", "tools", "units"],
        help="run this area only (repeatable: several areas are one slice)",
    )
    parser.add_argument("--scenario", action="append", default=[], help="run one scenario id (repeatable)")
    parser.add_argument("--record", action="store_true", help="reseed [expected] from live behavior")
    args = parser.parse_args(argv)
    if args.record and args.impl != "python":
        parser.error("--record reseeds the expectations from the reference: it runs with --impl python only")
    try:
        return run_scenarios(Path(args.tree).resolve(), args.impl, args.area, args.scenario, record=args.record)
    except CorpusError as exc:  # a scenario the loader refuses, or a missing prerequisite: one line
        print(f"conformance: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
