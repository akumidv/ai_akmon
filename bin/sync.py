#!/usr/bin/env python3
"""Synchronize generated agent pointers for an akmon-consuming project.

The source of truth stays in AGENTS.md, akmon docs, and SKILL.md files. This tool writes
thin vendor pointers and hook wiring so assistants do not need duplicated instruction
copies. It is intentionally stdlib-only and safe to run repeatedly.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

# The shared utilities live in the tree's ``common`` package, not beside this script:
# ``bin/`` is the launcher directory. A launcher is run as ``python3 <tree>/bin/sync.py``, so
# ``sys.path[0]`` is ``bin/`` — the tree root has to be added for the package to resolve. Done
# here rather than left to the caller because both launchers are entry points in their own right.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import always_loaded, jsondata
from common.findings import Finding, line_safe, print_findings, read_findings_data
from common.materialization import (
    generated_banner,
    generated_marker,
    imported_dirs,
    materialized_text,
)
from common.project_root import (
    aitna_root,
    aitna_root_name,
    resolve_project_root,
)
from common.project_root import akmon_mount as akmon_root
from common.record import _strip_inline_comment, read_akmon_toml, recorded_ecosystem, recorded_mount  # noqa: F401

# Two shared owners, both for the same reason a hook must reach them. The integration record
# (C69, ADR-0009/D02): the hooks needed it too, and a sixth narrow copy is what that decision refused.
# The banner rule and the materialized-guardrail format (C77): a hook answers "is this copy of
# the guardrails still current?" at SessionStart, and it must not hold a second copy of the
# format to answer with. Both are re-exported here because `verify`, `init` and the tests
# already reach them through this module.

# The dev-layer (LOCAL) root is configurable and the project root is discovered, not assumed;
# both answers come from the single owner in ``common/project_root.py`` (C73) and are
# re-exported here because every generated pointer and hook command is templated from them, and
# because callers and tests already reach them through this module.


# This file's own tree root (``bin/``'s parent) — in a mounted checkout that is the mount
# itself; in package mode it is whatever copy of the standard is actually running this
# script (an installed wheel's embedded ``akmon/_tree``, or a plain source checkout during
# akmon's own development). A plain ``Path(__file__)`` derivation, not ``importlib.resources``
# or an import of the ``akmon`` package: bin/ must stay runnable standalone
# (``python3 <tree>/bin/sync.py``) in mounted mode, where no Python package is installed at
# all (ADR 0009 §4).
_TREE_ROOT = Path(__file__).resolve().parent.parent


def read_mount_mode(project_root: Path) -> str:
    """The recorded ``mount`` value from ``<dev root>/.akmon.toml`` (ADR 0009 §3).

    ``"submodule" | "vendored" | "subtree" | "package"``. An absent record or key defaults
    to ``"submodule"`` — the traditional mounted-tree default, kept for backward
    compatibility with every project that predates this field.
    """
    return recorded_mount(project_root) or "submodule"


def is_package_mode(project_root: Path) -> bool:
    """Whether ``project_root`` is governed by mount mode ``package`` (ADR 0009 §4).

    Driven solely by the recorded ``.akmon.toml`` ``mount`` field, never by whether
    ``<dev root>/akmon`` happens to exist on disk: a stale mount directory left over from
    a prior mode must not shadow a project that has since switched to package mode (and,
    symmetrically, an absent record must not be misread as package mode just because no
    mount exists yet — see ``read_mount_mode``'s backward-compatible default).
    """
    return read_mount_mode(project_root) == "package"


def node_cli(project_root: Path, data: Mapping[str, Any]) -> str:
    """How the JavaScript implementation is run for ``project_root``'s record (``sync.json`` ``node_cli``).

    ``npx akmon`` in mode ``package``, the mount's own ``cli.mjs`` in a mounted mode (the C129
    amendment of ADR 0020 D02): the command a refusal of a Node record names.
    """
    variant = "package" if is_package_mode(project_root) else "mounted"
    return jsondata.fill(data["node_cli"][variant], {"aitna": aitna_root_name(project_root)})


def has_python(project_root: Path, data: Mapping[str, Any], aitna: str) -> bool:
    """Whether ``project_root`` holds Python (``sync.json`` ``python_markers``) — the one answer (C129).

    A marker file at the root (a manifest, a requirements file, a lockfile, by glob), else a
    Python source outside the dev layer ``aitna`` and ``node_modules``: the files git tracks in a
    work tree, otherwise a walk that also skips dot-directories and stops after ``walk_limit``
    entries. ``init``'s ecosystem inference and check default and ``verify``'s
    ``check.ruff-without-python`` and ``attach.mount-ecosystem`` all ask this function; the
    JavaScript twin is ``hasPython`` in ``js/bin/sync.mjs``.
    """
    markers = data["python_markers"]
    try:
        names = [entry.name for entry in os.scandir(project_root) if entry.is_file()]
    except OSError:
        return False
    if any(fnmatchcase(name, pattern) for name in names for pattern in markers["files"]):
        return True
    sources = _tracked_files(project_root, markers["sources"])
    if sources is None:
        sources = _walked_files(project_root, markers["sources"], aitna, markers["walk_limit"])
    return any(not _outside_project_code(path, aitna) for path in sources)


def _outside_project_code(relative: str, aitna: str) -> bool:
    """Whether a root-relative path sits in the dev layer or a ``node_modules`` directory."""
    parts = relative.split("/")
    return relative == aitna or relative.startswith(f"{aitna}/") or "node_modules" in parts


def _tracked_files(project_root: Path, pattern: str) -> list[str] | None:
    """The files git tracks under ``project_root`` matching ``pattern``; ``None`` outside a work tree."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--", pattern],
            cwd=project_root,
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if listed.returncode != 0:
        return None
    return [name for name in listed.stdout.decode("utf-8", "surrogateescape").split("\0") if name]


def _walked_files(project_root: Path, pattern: str, aitna: str, limit: int) -> list[str]:
    """Root-relative files matching ``pattern``, skipping the dev layer, ``node_modules`` and dot-directories.

    Breadth first, in directory order, as the JavaScript twin walks; it stops after ``limit``
    directory entries — a project too large to walk counts only what was seen by then.
    """
    found: list[str] = []
    seen = 0
    pending = [""]
    while pending:
        relative = pending.pop(0)
        try:
            with os.scandir(project_root / relative if relative else project_root) as listing:
                entries = list(listing)
        except OSError:
            continue
        seen += len(entries)
        if seen > limit:
            return found
        for entry in entries:
            path = f"{relative}/{entry.name}" if relative else entry.name
            if entry.is_dir(follow_symlinks=False):
                if not entry.name.startswith(".") and entry.name != "node_modules" and path != aitna:
                    pending.append(path)
            elif fnmatchcase(entry.name, pattern):
                found.append(path)
    return found


# A requirement string *naming* akmon. PEP 508 puts the distribution name first, so it is matched
# at the start: `akmon @ git+...`, `akmon==0.4.0`, `akmon[all]>=0.4; python_version >= '3.11'`.
# `(?![\w.-])` rather than `\b` so a different distribution whose name merely starts with it
# (`akmon-plugin`) is not read as the pin. The poetry table form (`akmon = { git = ... }`) names
# the distribution by its key instead — ``_keys_akmon``.
_AKMON_REQUIREMENT_RE = re.compile(r"\s*akmon(?![\w.-])", re.IGNORECASE)


def _read_manifest(project_root: Path) -> dict | None:
    """The consumer's ``pyproject.toml`` parsed as TOML.

    ``{}`` when there is none, ``None`` when it does not parse.

    A parse, not a line scan. One requirement per array line is what ``uv add --dev`` and
    formatters write, and the scan this replaced split every line at its first ``=``: it read
    ``"akmon==0.4.0",`` as a key named ``"akmon``, so the ordinary versioned pin classified as no
    pin at all, and inline-table and dotted-key spellings were never read. ``tomllib`` is stdlib
    on the 3.12 floor (ADR 0009, C68 and C122 amendments), so the parse adds no dependency. A file that
    does not parse is reported rather than read leniently: uv cannot read it either, and "no
    pin" would name the wrong cause.
    """
    manifest = project_root / "pyproject.toml"
    if not manifest.is_file():
        return {}
    import tomllib  # noqa: PLC0415 — the one-reader carrier (test_record_owner) keys on the importing function

    try:
        with manifest.open("rb") as handle:
            return tomllib.load(handle)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None


def _table(value: object, *keys: str) -> dict:
    """``value[keys[0]][keys[1]]…`` when every step is a table, else ``{}``.

    A manifest that parses can still hold a string where a table belongs.
    """
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, dict) else {}


def _names_akmon(declaration: object) -> bool:
    """Whether a requirement array — or a table of them — holds an entry naming akmon.

    A table of them: extras, PEP 735 groups, pdm dev groups. A PEP 735
    ``{include-group = ...}`` entry is not a requirement; the group it names is read in its
    own right.
    """
    groups = declaration.values() if isinstance(declaration, dict) else [declaration]
    return any(
        isinstance(requirement, str) and _AKMON_REQUIREMENT_RE.match(requirement)
        for group in groups
        if isinstance(group, list)
        for requirement in group
    )


def _keys_akmon(table: object) -> bool:
    """Whether a poetry dependency table has akmon as a key (``akmon = "^0.4"``)."""
    return isinstance(table, dict) and any(str(key).casefold() == "akmon" for key in table)


def package_pin_status(project_root: Path) -> str:
    """How the consumer's manifest pins akmon: ``"dev"``, ``"runtime"``, ``"none"`` or ``"unreadable"``.

    Mode ``package`` mounts no tree: the pin *is* the consumer's dependency declaration, and
    ADR 0009 §4 locks which class it may be — a **dev** group, never a runtime dependency and
    never an extra, because akmon is dev tooling and must not reach the consumer's own users.
    So a pin in the wrong class is a finding, not a pass, and so is a manifest that does not
    parse (``_read_manifest``).

    Every declaration is read and the **worst** answer wins — stopping at the first match let a
    correct dev pin hide a runtime one declared further down the same file. Only declarations
    count: a mention in prose or a comment is not a pin, and neither is a ``[tool.uv.sources]``
    entry, which says where a package comes from, not that it is required. Both used to read as
    "declared", which let a package-mode attach finish green over a project where
    ``uv run akmon`` cannot resolve at all.

    Shared by ``akmon init`` (which reports it as a next step) and ``verify.py`` (which gates
    on it) so the two cannot disagree about what a valid pin looks like.
    """
    manifest = _read_manifest(project_root)
    if manifest is None:
        return "unreadable"
    project, tool = _table(manifest, "project"), _table(manifest, "tool")
    poetry = _table(tool, "poetry")
    if (
        _names_akmon(project.get("dependencies"))
        # an extra ships to the consumer's users too — ADR 0009 §4 rules it out with the rest
        or _names_akmon(project.get("optional-dependencies"))
        # poetry's runtime table, one key per package
        or _keys_akmon(poetry.get("dependencies"))
    ):
        return "runtime"
    if (
        _names_akmon(manifest.get("dependency-groups"))  # PEP 735
        or _names_akmon(_table(tool, "uv").get("dev-dependencies"))  # uv's pre-PEP 735 list
        or _names_akmon(_table(tool, "pdm").get("dev-dependencies"))
        or _keys_akmon(poetry.get("dev-dependencies"))  # poetry before dependency groups
        or any(_keys_akmon(_table(group, "dependencies")) for group in _table(poetry, "group").values())
    ):
        return "dev"
    return "none"


def _akmon_source_paths(manifest: dict) -> list[str]:
    """Every local path the manifest takes akmon from: ``[tool.uv.sources]``, then poetry's tables.

    uv accepts one source table or a list of them (one per marker); poetry writes the path in the
    dependency itself.
    """
    tool = _table(manifest, "tool")
    poetry = _table(tool, "poetry")
    tables = [
        _table(tool, "uv", "sources"),
        _table(poetry, "dev-dependencies"),
        *(_table(group, "dependencies") for group in _table(poetry, "group").values()),
    ]
    declared = [value for table in tables for name, value in table.items() if str(name).casefold() == "akmon"]
    sources = [source for value in declared for source in (value if isinstance(value, list) else [value])]
    return [source["path"] for source in sources if isinstance(source, dict) and isinstance(source.get("path"), str)]


def outside_source_path(project_root: Path) -> str | None:
    """The path the manifest takes akmon from when it leaves ``project_root``, else ``None``.

    Such a path exists on the machine that wrote it and in no fresh checkout, so a CI job that
    installs akmon from it cannot start. The path is returned as the manifest spells it.
    """
    root = project_root.resolve()
    for path in _akmon_source_paths(_read_manifest(project_root) or {}):
        if not (root / path).resolve().is_relative_to(root):
            return path
    return None


def standard_tree_root(project_root: Path) -> Path:
    """The standard-tree content this script operates against for ``project_root``.

    The mount at ``<dev root>/akmon`` for mounted modes; this script's own tree
    (``_TREE_ROOT``) in package mode — the installed package *is* the pin, so a lingering
    stale mount directory from a prior mode must not shadow it (ADR 0009 §4-5, mirrored from
    the CLI's dispatch rule).
    """
    mounted = akmon_root(project_root)
    if not is_package_mode(project_root) and mounted.exists():
        return mounted
    return _TREE_ROOT


def _claude_md(data: Mapping[str, Any], root: Path) -> str:
    """The generated ``CLAUDE.md`` body (``sync.json``)."""
    return jsondata.fill(
        data["vendor_pointers"]["claude_md"], {"banner": generated_banner(root), "aitna": aitna_root_name(root)}
    )


def _copilot_md(data: Mapping[str, Any], root: Path) -> str:
    """The generated Copilot instructions body (``sync.json``)."""
    return jsondata.fill(data["vendor_pointers"]["copilot_md"], {"banner": generated_banner(root)})


def _gemini_md(data: Mapping[str, Any], root: Path) -> str:
    """The generated ``GEMINI.md`` body (``sync.json``)."""
    return jsondata.fill(data["vendor_pointers"]["gemini_md"], {"banner": generated_banner(root)})


def _qwen_md(data: Mapping[str, Any], root: Path) -> str:
    """The generated ``QWEN.md`` body (``sync.json``): Qwen Code's head carrier for the owner-dialogue rules.

    Qwen Code loads ``QWEN.md`` and ``AGENTS.md`` and expands ``@``-imports (M253), but a consumer's
    project hooks do not run there (M255), so the hook that delivers the head layer elsewhere cannot.
    The pointer imports it under the project's own import prefix (A49, D-A49-QWEN-CARRIER).
    """
    return jsondata.fill(
        data["vendor_pointers"]["qwen_md"],
        {"banner": generated_banner(root), "import_prefix": import_prefix(root)},
    )


def _codex_readme(data: Mapping[str, Any], root: Path) -> str:
    """The generated Codex ``README.md`` body (``sync.json``)."""
    return jsondata.fill(data["vendor_pointers"]["codex_readme"], {"banner": generated_banner(root)})


def is_self_hosted(project_root: Path) -> bool:
    """Whether ``project_root`` is the standard's own tree, running itself (C207).

    Not package mode, no mount at ``<dev root>/akmon``, and the project root is the tree this
    script runs from: akmon developing on its own layer. Its hooks are in the tree, so the wiring
    names them in place (``hooks/``) instead of a mount that does not exist. A consumer never
    matches: its tree is a mount or an installed package, never its own project root. The
    JavaScript twin is ``isSelfHosted`` in ``js/bin/sync.mjs``.
    """
    if is_package_mode(project_root) or akmon_root(project_root).exists():
        return False
    return project_root.resolve() == _TREE_ROOT


# The mounted hooks dir, as a POSIX suffix appended after a vendor's root anchor (Codex: git
# toplevel · Claude: $CLAUDE_PROJECT_DIR). Mounted modes only: mode ``package`` names no
# directory at all — see ``launcher_relative``. Self-hosted, the hooks are in the project's tree.
def _mounted_hooks_dir(root: Path) -> str:
    if is_self_hosted(root):
        return "hooks"
    return f"{aitna_root_name(root)}/akmon/hooks"


def read_sync_data() -> dict[str, Any]:
    """The shared sync text and tables (``sync.json``, beside this launcher).

    Read once by the entry point (:func:`main`, or ``verify``'s ``Verifier``) and passed down:
    never at import time, with no module-level cache and no swallowed ``DataFileError`` (C102,
    ``common/jsondata.py``). A public function here called without ``data`` reads it itself.
    """
    return jsondata.read(Path(__file__).parent / "sync.json")


def _or_read(data: Mapping[str, Any] | None) -> Mapping[str, Any]:
    return data if data is not None else read_sync_data()


def _cli_name(data: Mapping[str, Any]) -> str:
    """The akmon console script's name (``sync.json``)."""
    return data["cli_name"]


def _default_launcher_rel(data: Mapping[str, Any]) -> str:
    """The conventional launcher path inside the project root (``sync.json``)."""
    return data["default_launcher_rel"]


def is_executable_file(path: Path) -> bool:
    """Whether ``path`` is a regular file the generated POSIX command can execute."""
    return path.is_file() and os.access(path, os.X_OK)


def launcher_relative(root: Path, data: Mapping[str, Any] | None = None) -> str:
    """Where the ``akmon`` console script sits **inside ``root``**, as a POSIX relative path.

    Mode ``package`` wires its hooks as ``"<anchor>/<this>" hook <name>`` (C77), and that
    wiring is a committed file every developer on the project runs. So the answer must be a
    property of the *project*, not of whoever happened to run ``sync``: the conventional venvs
    first, and an interpreter-adjacent or ``PATH`` script only when it resolves inside the
    project root. A pipx install and akmon's own dev checkout running ``sync`` over a fixture
    are both normal and both outside — neither says anything about the consumer's layout, and
    an absolute path in a shared file is a silent break for the next developer.

    Never fails. When nothing is found the convention is returned: the prediction becomes true
    the moment the pin is installed, which is exactly the state a first attach is in — ``init``
    runs ``sync`` *before* the dev group is installed by construction, so a hard error here
    would break the one flow that has to work out of the box. The diagnostic lives in
    ``verify`` (``hooks.launcher``), which runs in the consumer's CI.
    """
    data = _or_read(data)
    for candidate in (_default_launcher_rel(data), f"venv/bin/{_cli_name(data)}"):
        if is_executable_file(root / candidate):
            return candidate
    resolved_root = root.resolve()
    found = shutil.which(_cli_name(data))
    # ``Path(sys.executable).parent``, deliberately unresolved: a venv's ``python3`` is usually a
    # symlink to the system interpreter, so resolving first would look for the console script
    # beside ``/usr/bin/python3`` instead of in the venv that is actually running.
    for candidate in (Path(sys.executable).parent / _cli_name(data), Path(found) if found else None):
        if candidate is None or not is_executable_file(candidate):
            continue
        try:
            return candidate.resolve().relative_to(resolved_root).as_posix()
        except ValueError:
            continue
    return _default_launcher_rel(data)


# Every spelling the generator has ever emitted, independent of the project's *current* mode:
# recognising an entry as akmon-managed must not depend on which mode (or which version) wrote
# it, so switching modes replaces the other spelling's entries instead of leaving them
# orphaned beside the new ones (ADR 0009 §4).
def _akmon_hook_markers(data: Mapping[str, Any], root: Path) -> tuple[str, ...]:
    # The stored shapes (``sync.json``): mounted modes, package mode before C77 (the hooks were
    # materialized), and package mode today — the console script, no path into the repo. The
    # closing quote is part of the marker: a bare `akmon hook ` would also match a project's own
    # hook that merely mentions the word.
    aitna = aitna_root_name(root)
    shapes = data["akmon_hook_markers"]
    markers = [jsondata.fill(shape, {"aitna": aitna, "cli": _cli_name(data)}) for shape in shapes]
    # Self-hosted (C207) the entries sync wrote are spelled in-tree; they are recognised so the
    # next run replaces them rather than keeping them as a user's and appending a duplicate set.
    if is_self_hosted(root):
        markers.extend(data["akmon_in_tree_hook_markers"])
    return tuple(markers)


def _codex_hook_command(root: Path, data: Mapping[str, Any]) -> str:
    """The Codex wiring's command prefix; the advisory name is appended by the caller.

    Package mode calls the console script (``akmon hook codex-hook``) rather than a file: the
    only file it could name would be inside the wheel, and that path carries the venv's Python
    version, so it breaks on the next interpreter bump — silently, because a hook command the
    harness cannot find produces no output and no error. Mounted modes are unchanged: there the
    path is both spellable and pinned.
    """
    anchor = "$(git rev-parse --show-toplevel)"
    if is_package_mode(root):
        return f'"{anchor}/{launcher_relative(root, data)}" hook codex-hook'
    return jsondata.fill(data["python_codex_hook_command"], {"anchor": anchor, "hooks_dir": _mounted_hooks_dir(root)})


def _codex_hooks(root: Path, data: Mapping[str, Any] | None = None) -> dict:
    data = _or_read(data)
    base = _codex_hook_command(root, data)
    # The matcher/command table (``sync.json``): routes, not spellings — `Edit`, `Write` and
    # `apply_patch` are three live aliases for the same patch call, while the shell (the route
    # its model took when a denied patch was refused) matches as `Bash` (C49, measured on
    # codex 0.146.0). Not widened to `.*`: an unconditional hook on every shell call costs
    # latency and noise on the hottest tool and buys precision nowhere.
    hooks = {}
    for event, entries in data["codex_hooks"].items():
        built = []
        for entry in entries:
            hooks_list = [
                {"type": "command", "command": f"{base} {script}", "statusMessage": status}
                for script, status in entry["commands"]
            ]
            # A per-turn event takes no matcher (M65): a null one is left out, as Claude's are.
            if entry["matcher"] is None:
                built.append({"hooks": hooks_list})
            else:
                built.append({"matcher": entry["matcher"], "hooks": hooks_list})
        hooks[event] = built
    return {"hooks": hooks}


def _claude_hooks(root: Path, data: Mapping[str, Any] | None = None) -> dict:
    data = _or_read(data)
    package_mode = is_package_mode(root)
    launcher = launcher_relative(root, data) if package_mode else ""

    def cmd(script: str) -> str:
        """One hook command.

        Package mode names the console script (see ``_codex_hook_command`` for why a path
        cannot be committed there); mounted modes name the file, unchanged.
        """
        if package_mode:
            return f'"$CLAUDE_PROJECT_DIR/{launcher}" hook {script}'
        return jsondata.fill(
            data["python_hook_command"],
            {"anchor": "$CLAUDE_PROJECT_DIR", "hooks_dir": _mounted_hooks_dir(root), "script": script},
        )

    # The matcher/command table (``sync.json``). The Bash entry also carries the
    # unclassified-shell-route diagnostic (C49, ADR-0012/D02): the edit-tool advisories would
    # not see a write that arrives through Bash. The combined-matcher entry stays one entry
    # because _merge_hook_entries dedups by command; it includes Read|Grep|Glob so the
    # nudge/ask also see read/sweep drift. UserPromptSubmit is per-turn (a mid-session
    # /model switch rebinds silently); Stop holds a turn at or above the gate's count floors
    # (C25) — Claude only; not wired on Codex until a live probe confirms its main-agent Stop (M151).
    hooks = {}
    for event, entries in data["claude_hooks"].items():
        built = []
        for entry in entries:
            hooks_list = [{"type": "command", "command": cmd(script)} for script in entry["commands"]]
            if entry["matcher"] is None:
                built.append({"hooks": hooks_list})
            else:
                built.append({"matcher": entry["matcher"], "hooks": hooks_list})
        hooks[event] = built
    return {"hooks": hooks}


@dataclass(frozen=True)
class PlannedFile:
    """One generated file's target path and wanted content."""

    path: Path
    content: str


@dataclass
class Result:
    """The outcome of applying a plan: what changed, what was deleted, what was already right."""

    changed: list[Path]
    deleted: list[Path]
    ok: list[Path]
    errors: list[str]


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def _hook_commands(entry: object) -> set[str]:
    if not isinstance(entry, dict):
        return set()
    hooks = entry.get("hooks")
    if not isinstance(hooks, list):
        return set()
    commands: set[str] = set()
    for hook in hooks:
        if isinstance(hook, dict) and isinstance(hook.get("command"), str):
            commands.add(hook["command"])
    return commands


def _is_akmon_entry(entry: object, root: Path, data: Mapping[str, Any] | None = None) -> bool:
    commands = _hook_commands(entry)
    markers = _akmon_hook_markers(_or_read(data), root)
    return bool(commands) and all(any(marker in command for marker in markers) for command in commands)


def _merge_hook_entries(
    existing: object, wanted: list[dict], root: Path, data: Mapping[str, Any] | None = None
) -> list[object]:
    if not isinstance(existing, list):
        return list(wanted)
    # Drop stale akmon-managed entries first, then re-append the wanted ones. This keeps
    # user-authored hooks untouched while letting sync rewrite its own (e.g. a renamed hook
    # path) instead of leaving a dangling duplicate.
    data = _or_read(data)
    merged = [entry for entry in existing if not _is_akmon_entry(entry, root, data)]
    existing_commands = set().union(*(_hook_commands(entry) for entry in merged)) if merged else set()
    for entry in wanted:
        commands = _hook_commands(entry)
        if not commands or commands.isdisjoint(existing_commands):
            merged.append(entry)
            existing_commands.update(commands)
    return merged


def _claude_settings(root: Path, data: Mapping[str, Any] | None = None) -> PlannedFile:
    data = _or_read(data)
    path = root / ".claude" / "settings.json"
    settings = _read_json(path)
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError(f"{path}: expected hooks to be a JSON object")
    for event_name, wanted_entries in _claude_hooks(root, data)["hooks"].items():
        hooks[event_name] = _merge_hook_entries(hooks.get(event_name), wanted_entries, root, data)
    return PlannedFile(path, json.dumps(settings, indent=2) + "\n")


def _skill_sources(root: Path) -> tuple[list[Path], list[str]]:
    aitna = aitna_root(root)
    search_roots = (
        standard_tree_root(root) / "skills",
        aitna / "skills",
        root / "skills",
    )
    sources: list[Path] = []
    errors: list[str] = []
    names: dict[str, Path] = {}
    # Two roots can be one folder (akmon on itself: the running tree is the project root); it is
    # read once, and the sources keep the spelling of the root that reached it first.
    seen: set[Path] = set()
    for search_root in search_roots:
        if not search_root.is_dir() or search_root.resolve() in seen:
            continue
        seen.add(search_root.resolve())
        for source in sorted(search_root.glob("*/SKILL.md")):
            name = source.parent.name
            if name in names:
                errors.append(f"duplicate skill name {name!r}: {names[name]} and {source}")
                continue
            names[name] = source
            sources.append(source)
    return sources, errors


def _skill_stub_dirs(data: Mapping[str, Any]) -> tuple[str, ...]:
    """Where a harness looks for project skills (``sync.json``).

    Claude Code reads `.claude/skills`; Codex, and Copilot, Gemini CLI and Cursor beside it,
    read `.agents/skills` (C79, ADR-0017/D01).
    """
    return tuple(data["skill_stub_dirs"])


def _skill_frontmatter_block(text: str) -> str | None:
    """The lines between a SKILL.md's opening and closing ``---``, or ``None`` without both."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[1:index])
    return None


def _skill_stubs(root: Path, source: Path, data: Mapping[str, Any] | None = None) -> list[PlannedFile]:
    """One skill's stub in each harness's skills directory: its frontmatter, then a pointer.

    The frontmatter is the source's, copied verbatim, because it is what a harness selects a
    skill by — and only from the file in its own directory: Claude Code lists a stub without
    frontmatter under its first line, the bare name, and Codex refuses to load it at all
    (M54, M55). The body stays a pointer, so the instructions keep one source. The banner goes
    inside the frontmatter as a YAML comment, since the frontmatter has to open the file and
    both harnesses read the comment as a comment (M54, M55). A source without frontmatter
    keeps the bare pointer; ``verify`` reports that source.

    A relative link whenever the source is in the repository — the project's own skills, and
    every mounted mode. When it is not (mode ``package``: the source is inside the installed
    wheel), the relative link would spell ``../../../.venv/lib/python3.13/site-packages/...``
    and be committed: a path carrying the venv's Python version, wrong on the next bump and on
    any differently laid out environment. ADR 0009 §4 already answers that for package-mode
    docs — reach the standard through ``akmon path``, not through a path that is not there.
    """
    name = source.parent.name
    frontmatter = _skill_frontmatter_block(source.read_text(encoding="utf-8"))
    # Mode ``package`` keeps the venv inside the project root (BOOTSTRAP §F), so being under the root
    # does not make an installed source part of the repository.
    in_repo = source.is_relative_to(root) and "site-packages" not in source.relative_to(root).parts
    data = _or_read(data)
    stubs = []
    shapes = data["skill_stubs"]
    for skills_dir in _skill_stub_dirs(data):
        path = root / skills_dir / name / "SKILL.md"
        if in_repo:
            relative_source = os.path.relpath(source, path.parent).replace(os.sep, "/")
            pointer = f"Source skill: [{relative_source}]({relative_source})"
        else:
            pointer = f"Source skill: `$({_cli_name(data)} path)/skills/{name}/SKILL.md`"
        body = f"{pointer}\n\nRead and follow the source SKILL.md. Do not duplicate its contents here.\n"
        if frontmatter is None:
            content = jsondata.fill(
                shapes["no_frontmatter"], {"name": name, "banner": generated_banner(root), "body": body}
            )
        else:
            content = jsondata.fill(
                shapes["with_frontmatter"],
                {"name": name, "banner": generated_banner(root), "body": body, "frontmatter": frontmatter},
            )
        stubs.append(PlannedFile(path, content))
    return stubs


# Fenced blocks first, then inline code spans: the akmon block in AGENTS.md *documents* the
# import as well as making it ("add any other (`@_aitna/.akmon/profiles/<name>.md`)"), and read
# literally the quoted form is indistinguishable from the real thing. Code spans are exactly
# where prose quotes a path it does not mean, so stripping them separates the two without
# requiring a real import to sit in any particular column.
_FENCED_BLOCK_RE = re.compile(r"^(?P<fence>```|~~~).*?(?:^(?P=fence)[^\n]*$|\Z)", re.MULTILINE | re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


def always_imported(data: Mapping[str, Any] | None = None) -> list[str]:
    """The standard's rule files every consumer loads at session start, in import order (``sync.json``).

    Package mode materializes them whether or not the scan finds them: the common guardrail is
    the anchor ``verify`` requires of a package-mode AGENTS.md, so its absence is a finding about
    AGENTS.md, not a licence to ship the consumer a broken import target. The akmon block's
    managed region imports exactly these files (:func:`imports_region`).
    """
    return list(_or_read(data)["always_imported"])


def hook_delivered(data: Mapping[str, Any] | None = None) -> list[str]:
    """The standard's rule files a hook delivers instead of an ``@``-import (``sync.json``).

    The head layer and the unattended layer (``common/audience.json``): no consumer file imports them,
    so a project's context carries each only for the audience it is meant for. Package mode still
    materializes them, because the consumer's fallback section of ``AGENTS.md`` and its ``QWEN.md``
    point at the materialized copy.
    """
    return list(_or_read(data)["hook_delivered"])


def moved_imports(data: Mapping[str, Any] | None = None) -> dict[str, str]:
    """Imports of a file the standard has moved, and where it went (``sync.json``).

    A closed list rather than a guess by file name: an unresolved ``@``-import produces no
    diagnostic anywhere, so the plan error is the only place a consumer learns the new line,
    and it has to name that line exactly.
    """
    return dict(_or_read(data)["moved_imports"])


def import_base(root: Path) -> str:
    """The directory the standard's files are imported from, ``@`` and trailing slash left out.

    The materialized copy in package mode, the mount otherwise; empty when the project is the
    standard's own tree (:func:`is_self_hosted`, C207), whose files are imported in place.
    """
    if is_self_hosted(root):
        return ""
    name = aitna_root_name(root)
    return f"{name}/.akmon" if is_package_mode(root) else f"{name}/akmon"


def _import_line(base: str, name: str) -> str:
    """The ``@``-import of the standard's ``name`` from ``base`` (see :func:`import_base`)."""
    return f"@{base}/{name}" if base else f"@{name}"


def import_prefix(root: Path) -> str:
    """The ``@``-import prefix of the standard's files in this project's ``AGENTS.md``."""
    return _import_line(import_base(root), "")


def imports_region(base: str, data: Mapping[str, Any] | None = None) -> list[str]:
    """The managed region of the akmon block: its markers and one import line per ``always_imported`` file.

    ``base`` is where the standard's files are imported from (:func:`import_base`). ``init`` writes
    the region into a fresh block and ``sync`` rewrites it; the rest of the block stays hand-owned
    (ADR 0018/D02).
    """
    data = _or_read(data)
    markers = data["imports_region"]
    return [markers["open"], *(_import_line(base, name) for name in always_imported(data)), markers["close"]]


def _fence_flags(lines: Sequence[str]) -> list[bool]:
    """Per line, whether it sits inside (or opens or closes) a fenced block."""
    flags = []
    fence = ""
    for line in lines:
        stripped = line.lstrip()
        marker = stripped[:3] if stripped[:3] in ("```", "~~~") else ""
        if fence:
            flags.append(True)
            if marker == fence:
                fence = ""
        elif marker:
            flags.append(True)
            fence = marker
        else:
            flags.append(False)
    return flags


def _sync_block_region(block: str, root: Path, data: Mapping[str, Any]) -> str:
    """``block`` with the imports region rewritten, or put in place when it has none.

    Without a region the existing import of a standard rule file (current or moved path) becomes
    the region; failing that it goes right before the first profile import, else at the end.
    """
    region = imports_region(import_base(root), data)
    markers = data["imports_region"]
    lines = block.split("\n")
    fenced = _fence_flags(lines)
    opened = [i for i, line in enumerate(lines) if line.strip() == markers["open"] and not fenced[i]]
    closed = [i for i, line in enumerate(lines) if line.strip() == markers["close"] and not fenced[i]]
    if opened or closed:
        if len(opened) != 1 or len(closed) != 1 or closed[0] < opened[0]:
            raise ValueError(
                f"AGENTS.md akmon block has an unbalanced imports region: expected one {markers['open']} line "
                f"followed by one {markers['close']} line"
            )
        return "\n".join([*lines[: opened[0]], *region, *lines[closed[0] + 1 :]])
    base = import_base(root)
    moved = moved_imports(data)
    wanted = always_imported(data)
    rule_lines = {_import_line(base, name) for name in wanted}
    rule_lines.update(_import_line(base, old) for old, new in moved.items() if new in wanted)
    standard = [i for i, line in enumerate(lines) if line.strip() in rule_lines and not fenced[i]]
    if standard:
        first = standard[0]
        kept = [line for i, line in enumerate(lines) if i not in standard[1:]]
        return "\n".join([*kept[:first], *region, *kept[first + 1 :]])
    profiles = _import_line(base, "profiles/")
    before = next(
        (i for i, line in enumerate(lines) if line.strip().startswith(profiles) and not fenced[i]),
        None,
    )
    if before is not None:
        return "\n".join([*lines[:before], *region, *lines[before:]])
    end = max((i for i, line in enumerate(lines) if line.strip()), default=-1) + 1
    return "\n".join([*lines[:end], "", *region, *lines[end:]])


def sync_imports_region(agents_text: str, root: Path, data: Mapping[str, Any] | None = None) -> str:
    """``agents_text`` with its akmon block's imports region as the standard wants it.

    Text with no akmon block comes back unchanged, and nothing outside the region (or the lines it
    replaces) is touched. Raises ``ValueError`` for a region with a missing or doubled marker.
    """
    block = always_loaded.marked_block(agents_text)
    if block is None:
        return agents_text
    start = agents_text.index(block)
    synced = _sync_block_region(block, root, _or_read(data))
    return agents_text[:start] + synced + agents_text[start + len(block) :]


def _agents_md_plan(root: Path, data: Mapping[str, Any]) -> tuple[list[PlannedFile], list[str]]:
    """AGENTS.md with its imports region, when the file carries an akmon block; else no plan at all."""
    path = root / "AGENTS.md"
    if not path.is_file():
        return [], []
    text = path.read_text(encoding="utf-8")
    if always_loaded.marked_block(text) is None:
        return [], []
    try:
        return [PlannedFile(path, sync_imports_region(text, root, data))], []
    except ValueError as exc:
        return [], [str(exc)]


@dataclass(frozen=True)
class LanguageProfile:
    """A language profile a project calls for, and what named its language.

    ``source`` is the manifest that named it (``pyproject.toml``) or, when no manifest did, the
    language value that matched, spelled as the caller passed it.
    """

    profile: str
    source: str


def language_profiles(
    root: Path, languages: Sequence[str], data: Mapping[str, Any] | None = None
) -> list[LanguageProfile]:
    """The language profiles ``root`` calls for, in the table's order (``sync.json``).

    A profile is called for when one of ``languages`` names its language — a value is split on
    ``/`` and compared without case, so a recorded ``package/python`` names ``python`` — or when
    one of its manifests is a file at ``root``. An unknown or unclassified language calls for
    none. ``init`` writes one import per answer; ``verify`` warns on an answer with no import.
    """
    found = []
    for entry in _or_read(data)["language_profiles"]:
        manifest = next((name for name in entry["manifests"] if (root / name).is_file()), None)
        named = next(
            (
                value
                for value in languages
                if any(part.strip().lower() in entry["languages"] for part in value.split("/"))
            ),
            None,
        )
        source = manifest or named
        if source is not None:
            found.append(LanguageProfile(entry["profile"], source))
    return found


@dataclass(frozen=True)
class ProfileImport:
    """One ``@``-import of a file under a ``profiles/`` directory."""

    prefix: str
    """Everything between ``@`` and ``profiles/`` (``_aitna/.akmon/``; empty when relative)."""
    name: str
    """The profile's file name (``python.md``)."""

    @property
    def line(self) -> str:
        """The import as ``AGENTS.md`` spells it."""
        return f"@{self.prefix}profiles/{self.name}"


# A profile import as the harness reads it: a token starting a line or following whitespace.
_PROFILE_IMPORT_RE = re.compile(r"(?:^|(?<=\s))@([^\s`]*?)profiles/([A-Za-z0-9._-]+\.md)(?=\s|$)", re.ASCII)


def profile_imports(text: str) -> list[ProfileImport]:
    """Every profile ``@``-import ``text`` makes, in order.

    Code spans and fenced blocks are skipped as the materialization scan skips them: there the
    block quotes the form (``@<prefix>profiles/<name>.md``) without making the import.
    """
    visible = _INLINE_CODE_RE.sub(" ", _FENCED_BLOCK_RE.sub("\n", text))
    return [ProfileImport(match.group(1), match.group(2)) for match in _PROFILE_IMPORT_RE.finditer(visible)]


def _ruff_configs(data: Mapping[str, Any]) -> list[tuple[str, tuple[str, ...]]]:
    """The project's ruff configuration files, and the table in each that holds `extend`.

    Loaded from ``sync.json``.
    """
    return [(name, tuple(keys)) for name, keys in data["ruff_configs"]]


def ruff_extends(root: Path, data: Mapping[str, Any] | None = None) -> list[tuple[str, str]]:
    """``(file, value)`` for every ruff configuration of the project that ``extend``s a file.

    This is how a project runs akmon's Python rules the standard way — ``extend`` pointing at
    ``profiles/ruff.toml`` in the standard tree — so the target is owed the same guarantee an
    ``@``-import is: it resolves, and in package mode it is materialized. A file that does not
    parse is skipped here; ruff itself reports it.
    """
    import tomllib  # noqa: PLC0415 — the one-reader carrier (test_record_owner) keys on the importing function

    found = []
    for name, keys in _ruff_configs(_or_read(data)):
        path = root / name
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                table: object = tomllib.load(handle)
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        for key in keys:
            table = table.get(key, {}) if isinstance(table, dict) else {}
        value = table.get("extend") if isinstance(table, dict) else None
        if isinstance(value, str):
            found.append((name, value))
    return found


def imported_standard_files(root: Path, data: Mapping[str, Any] | None = None) -> tuple[list[str], list[str]]:
    """The standard's files the project actually uses, and any plan errors.

    The files — as ``guardrails/<name>``, ``rules/<name>`` and ``profiles/<name>`` — are every file
    ``AGENTS.md`` ``@``-imports, and the ruff rules a ruff configuration of the project
    ``extend``s.

    Read from the documents rather than derived from the recorded archetype: ``init`` writes a
    fresh block's language-profile imports from :func:`language_profiles`, but the block is
    hand-owned from then on — a human adds the profile of a language ``init`` did not detect,
    or an environment profile, and removes one — so the document, not a derivation, is what
    the harness loads.

    Checked in every mode, against the tree the project runs: an import whose target the
    standard does not ship resolves to nothing, silently, whether it names the materialized copy
    or the mount. A mounted consumer loses a moved profile exactly as a packaged one would, and
    this error is the only thing that says so.
    """
    data = _or_read(data)
    prefix = import_prefix(root)
    path_prefix = prefix.removeprefix("@")
    origins = dict.fromkeys(always_imported(data), "AGENTS.md imports") if is_package_mode(root) else {}
    text_path = root / "AGENTS.md"
    if text_path.is_file():
        text = _INLINE_CODE_RE.sub(" ", _FENCED_BLOCK_RE.sub("\n", text_path.read_text(encoding="utf-8")))
        directories = "|".join(imported_dirs())
        for name in re.findall(re.escape(prefix) + rf"((?:{directories})/[A-Za-z0-9._-]+)", text):
            origins.setdefault(name, "AGENTS.md imports")
    for config, value in ruff_extends(root, data):
        name = value.removeprefix(path_prefix)
        if value.startswith(path_prefix) and name.split("/", 1)[0] in imported_dirs():
            origins.setdefault(name, f"{config} extends")
    source = standard_tree_root(root)
    errors: list[str] = []
    for name, origin in sorted(origins.items()):
        if (source / name).is_file():
            continue
        moved = moved_imports(data).get(name)
        line = prefix if origin == "AGENTS.md imports" else path_prefix
        if moved:
            errors.append(f"{origin} {name}, which the standard moved to {moved}: replace the line with {line}{moved}")
        else:
            errors.append(f"{origin} a file the standard does not ship: {name}")
    return sorted(origins), errors


def _materialized_files(root: Path, data: Mapping[str, Any] | None = None) -> tuple[list[PlannedFile], list[str]]:
    """Package-mode materialization (ADR 0009 §4, narrowed by C77, widened to profiles by ADR 0014).

    The guardrails, rules and profiles the consumer's ``AGENTS.md`` imports (the ``always_imported``
    files whether or not it does yet), the rule files a hook delivers (:func:`hook_delivered`, A49), the
    ruff rules its ruff configuration extends, and nothing else.

    Nothing executable is copied any more. The hooks, the ``common`` package they import, the
    routing library and its registry are already installed beside the consumer, inside the
    wheel, and ``akmon hook`` runs them from there — a second copy in the repository was never
    a second implementation, only ~20 files of the standard rewritten into the project's
    history on every version bump.

    The guardrails are the one exception, and the reason is the *path*, not containment. The
    import lives in ``AGENTS.md``: a committed, hand-owned file shared by every developer, and
    the only path from there into the package carries the venv's Python version
    (``.venv/lib/python3.14/site-packages/...``) — the exact string C77 took out of the wiring.
    Claude's import syntax would follow an absolute path; it simply cannot be written down once
    and stay true. And it fails harder than the wiring did: a hook command with a missing
    executable at least runs, while an unresolved ``@``-import produces no diagnostic anywhere.
    Codex does not expand the import at all (it reads ``AGENTS.md`` literally — see
    ``docs/design/codex-runtime-contract.md``), so the copy serves the one harness that does.

    Outside package mode nothing is written, but the import errors are still returned: the
    mount is imported directly, and a target it lacks is just as silent there.
    """
    names, errors = imported_standard_files(root, data)
    if not is_package_mode(root):
        return [], errors
    source = standard_tree_root(root)
    dest = aitna_root(root) / ".akmon"
    delivered = [name for name in hook_delivered(data) if name not in names]
    errors.extend(
        f"the standard does not ship a hook-delivered file: {name}"
        for name in delivered
        if not (source / name).is_file()
    )
    files = [
        PlannedFile(
            dest / name,
            materialized_text(name, (source / name).read_text(encoding="utf-8"), root),
        )
        for name in [*names, *delivered]
        if (source / name).is_file()
    ]
    return files, errors


def _upsert_toml_key(text: str, key: str, value: str) -> str:
    """Set a top-level ``key = "value"`` line in TOML-ish ``text``, preserving everything else verbatim.

    Verbatim covers comments, other keys, and ``[section]``s. Updates an existing top-level
    (pre-first-``[section]``) line for ``key`` in place; else inserts one just before the
    first ``[section]`` header (or appends at the end if none).
    A minimal, comment-preserving alternative to a full parse+rewrite — ``.akmon.toml`` mixes
    tool-written fields (``mount``, ``akmon_version``, and ``last_realign`` — the last written
    by ``_init._mark_realign_complete`` once every stage has succeeded, never here) with
    hand-written ones (``attached_archetype``, ``[test]``…) that a full round-trip would risk
    losing.
    """
    lines = text.splitlines()
    new_line = f'{key} = "{value}"'
    section_index = next((i for i, line in enumerate(lines) if line.strip().startswith("[")), None)
    top_lines = lines[:section_index] if section_index is not None else lines
    for i, line in enumerate(top_lines):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        found_key, sep, _ = stripped.partition("=")
        if sep and found_key.strip() == key:
            lines[i] = new_line
            break
    else:
        insert_at = section_index if section_index is not None else len(lines)
        lines[insert_at:insert_at] = [new_line]
    trailing_newline = "\n" if text.endswith("\n") or not text else ""
    return "\n".join(lines) + trailing_newline


def _installed_akmon_version() -> str | None:
    """The installed ``akmon`` package's version, via metadata lookup only.

    No import of the ``akmon`` package itself — bin/ must stay standalone-runnable with
    zero dependency on ``akmon`` being importable, e.g. when this file is the
    mounted-submodule copy with no package installed at all. ``None`` when not installed
    (mounted modes, or a raw embedded/editable checkout with no ``pip``/``uv`` install).
    """
    try:
        from importlib.metadata import PackageNotFoundError, version  # noqa: PLC0415 — only this lookup needs it

        return version("akmon")
    except PackageNotFoundError:
        return None


def _package_mode_akmon_toml(root: Path) -> PlannedFile | None:
    """Package-mode ``.akmon.toml`` stamping (ADR 0009 §4).

    The installed package version *is* the pin, so sync keeps ``akmon_version`` in sync
    with reality on every run. Only the ``mount``/``akmon_version`` keys are touched; every
    other field is preserved verbatim (see ``_upsert_toml_key``). ``None`` outside package
    mode, when the record does not exist yet (``init`` creates it), or when the installed
    version cannot be determined.

    **Stamping the pin is not a realign**, and this function must not be read as one. It moves
    the recorded pin while ``last_realign`` and the model-routing binding stay where the last
    completed realign left them. ``sync`` owns generated pointers, vendor wiring and imported
    guardrails. An existing AGENTS.md block and existing CI workflows are hand-owned: ``init``
    preserves them and reports any manual next steps instead of rewriting them. A package-mode
    bump therefore runs ``init`` before ``sync`` (BOOTSTRAP §E), and the gap between the two
    recorded versions is an error in ``verify`` (``verify.py::_check_realign_freshness``) rather
    than a silent success here.
    """
    if not is_package_mode(root):
        return None
    version = _installed_akmon_version()
    if version is None:
        return None
    path = aitna_root(root) / ".akmon.toml"
    if not path.is_file():
        return None
    text = _upsert_toml_key(path.read_text(encoding="utf-8"), "mount", "package")
    text = _upsert_toml_key(text, "akmon_version", version)
    return PlannedFile(path, text)


def _codex_hooks_text(root: Path, data: Mapping[str, Any] | None = None) -> str:
    """The exact text ``.codex/hooks.json`` is generated with.

    One spelling for both readers: the plan below writes it, and ``verify``'s C70 host-trust
    check compares the file against it before parsing anything, so "current wiring" there means
    byte-for-byte what ``sync --check`` means by it.
    """
    return json.dumps(_codex_hooks(root, data), indent=2) + "\n"


def _planned_files(root: Path, data: Mapping[str, Any] | None = None) -> tuple[list[PlannedFile], list[str]]:
    """The generated files, in plan order (``sync.json``, ``planned_files``)."""
    data = _or_read(data)
    errors: list[str] = []
    generators = {
        "claude_md": _claude_md,
        "copilot_md": _copilot_md,
        "gemini_md": _gemini_md,
        "qwen_md": _qwen_md,
        "codex_readme": _codex_readme,
        "codex_hooks_text": lambda data, root: _codex_hooks_text(root, data),
    }
    files = [PlannedFile(root / relative, generators[name](data, root)) for relative, name in data["planned_files"]]
    try:
        files.append(_claude_settings(root, data))
    except ValueError as exc:
        errors.append(str(exc))
    sources, skill_errors = _skill_sources(root)
    errors.extend(skill_errors)
    for source in sources:
        files.extend(_skill_stubs(root, source, data))
    materialized, materialization_errors = _materialized_files(root, data)
    files.extend(materialized)
    errors.extend(materialization_errors)
    agents_plan, agents_errors = _agents_md_plan(root, data)
    files.extend(agents_plan)
    errors.extend(agents_errors)
    toml_plan = _package_mode_akmon_toml(root)
    if toml_plan is not None:
        files.append(toml_plan)
    return files, errors


_BYTECODE_CACHE_DIR = "__pycache__"


def materialization_root(root: Path) -> Path:
    """``<dev root>/.akmon`` — the one directory this tool owns outright."""
    return aitna_root(root) / ".akmon"


def _obsolete_generated_files(root: Path, files: list[PlannedFile], data: Mapping[str, Any]) -> list[Path]:
    """Generated files present on disk that the current plan no longer wants.

    Two kinds of directory, two recognition rules, and the difference is deliberate. Under
    ``.claude/skills/`` and ``.agents/skills/`` the project keeps its **own** skills beside
    ours, so only a file carrying the generated banner is ours to delete. Under ``<dev root>/.akmon/`` nobody
    writes but us, so everything unplanned is stale **whether or not it carries a banner** —
    which is load-bearing rather than tidy: the materialized routing registry never carried one
    (it has to stay parseable JSON), so a banner-only sweep would leave exactly that file
    behind forever.
    """
    planned_paths = {planned.path for planned in files}
    obsolete: list[Path] = []

    for skills_dir in _skill_stub_dirs(data):
        for path in sorted((root / skills_dir).glob("*/SKILL.md")):
            if path in planned_paths:
                continue
            if generated_marker() in path.read_text(encoding="utf-8"):
                obsolete.append(path)

    materialization = materialization_root(root)
    if materialization.is_dir():
        for path in sorted(materialization.rglob("*")):
            if path.is_dir() or path in planned_paths:
                continue
            if _BYTECODE_CACHE_DIR in path.parts:
                continue  # swept separately and silently — see _sweep_materialization_bytecode
            obsolete.append(path)
    return obsolete


def _sweep_materialization_bytecode(root: Path) -> None:
    """Delete ``__pycache__`` under the materialization — silently, and before the deletions.

    Any project that has ever *run* a materialized hook has bytecode beside it. Deleting the
    source files leaves that cache untouched, so the directories survive the migration and the
    tree this change exists to remove stays in the repository, unread and uncomplained-about.

    Silent because ``sync --check`` must not fail a project for having executed a hook since
    the last sync — that is not drift. Before the deletion loop because only then do the parent
    directories actually empty and get pruned. Nothing regenerates it: the hooks now execute
    inside the wheel and cache beside it.
    """
    materialization = materialization_root(root)
    if not materialization.is_dir():
        return
    for cache in sorted(materialization.rglob(_BYTECODE_CACHE_DIR), reverse=True):
        if not cache.is_dir():
            continue
        for entry in sorted(cache.iterdir()):
            if entry.is_file() and entry.suffix in (".pyc", ".pyo"):
                entry.unlink()
        with contextlib.suppress(OSError):
            cache.rmdir()


def _prune_stop(root: Path, path: Path, data: Mapping[str, Any]) -> Path:
    """How far up to prune emptied directories after deleting ``path``.

    ``<dev root>`` for the materialization, so ``.akmon`` itself disappears once its last
    file is gone; the skills directory the stub sat in otherwise.
    """
    try:
        path.relative_to(materialization_root(root))
    except ValueError:
        return next(
            (root / skills_dir for skills_dir in _skill_stub_dirs(data) if (root / skills_dir) in path.parents),
            root / ".claude" / "skills",
        )
    return aitna_root(root)


def _remove_empty_parents(path: Path, stop: Path) -> None:
    current = path.parent
    while current != stop and current.is_dir():
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def _apply(
    files: list[PlannedFile], *, write: bool, root: Path | None = None, data: Mapping[str, Any] | None = None
) -> Result:
    result = Result(changed=[], deleted=[], ok=[], errors=[])
    for planned in files:
        current = planned.path.read_text(encoding="utf-8") if planned.path.exists() else None
        if current == planned.content:
            result.ok.append(planned.path)
            continue
        result.changed.append(planned.path)
        if write:
            planned.path.parent.mkdir(parents=True, exist_ok=True)
            planned.path.write_text(planned.content, encoding="utf-8")
    if root is not None:
        data = _or_read(data)
        if write:
            _sweep_materialization_bytecode(root)
        for path in _obsolete_generated_files(root, files, data):
            result.deleted.append(path)
            if write:
                path.unlink()
                _remove_empty_parents(path, _prune_stop(root, path, data))
    return result


def _check_findings(result: Result, data: Mapping[str, Any], *, root: Path) -> list[Finding]:
    """``--check``'s observations as the shared envelope (C51).

    Only the non-writing ``--check`` mode speaks findings: ``--dry-run`` and a real write
    print an action log, because "updated this file" is a record of what happened, not a
    diagnostic about the tree. This is the stream ``akmon status`` consumes (F22).
    """
    findings: list[Finding] = []
    texts = data["check_findings"]
    # One read of the envelope's vocabulary for the whole report, not one per finding.
    record = read_findings_data()

    def one(key: str, value: str) -> tuple[str, str]:
        return jsondata.fill(texts[key]["message"], {"relative": value, "error": value}), texts[key]["fix"]

    for path in result.changed:
        relative = str(path.relative_to(root))
        message, fix = one("stale", relative)
        if path == root / "AGENTS.md":
            region = imports_region(import_base(root), data)
            message = jsondata.fill(
                texts["stale_imports_region"]["message"], {"relative": relative, "lines": " ".join(region)}
            )
            fix = texts["stale_imports_region"]["fix"]
        findings.append(
            Finding("error", "sync.stale-generated", line_safe(message), line_safe(relative), fix, data=record)
        )
    for path in result.deleted:
        relative = str(path.relative_to(root))
        message, fix = one("obsolete", relative)
        findings.append(
            Finding("error", "sync.obsolete-generated", line_safe(message), line_safe(relative), fix, data=record)
        )
    for path in result.ok:
        relative = str(path.relative_to(root))
        message, fix = one("up_to_date", relative)
        findings.append(Finding("ok", "sync.up-to-date", line_safe(message), line_safe(relative), fix, data=record))
    for error in result.errors:
        message, fix = one("plan_error", error)
        findings.append(Finding("error", "sync.plan-error", line_safe(message), "", fix, data=record))
    return findings


def _print_summary(result: Result, data: Mapping[str, Any], *, root: Path, mode: str) -> None:
    """The action log for the writing modes: ``dry-run`` and a real write.

    ``--check`` speaks findings instead, see :func:`_check_findings`.
    """
    verbs = data["summary_verbs"]
    variant = "dry_run" if mode == "dry-run" else "write"
    for path in result.changed:
        print(f"{verbs['changed'][variant]}: {path.relative_to(root)}")
    for path in result.deleted:
        print(f"{verbs['deleted'][variant]}: {path.relative_to(root)}")
    for path in result.ok:
        print(f"{verbs['ok']}: {path.relative_to(root)}")
    for error in result.errors:
        print(f"{verbs['error']}: {error}", file=sys.stderr)
    if not result.changed and not result.deleted and not result.errors:
        print(verbs["no_changes"])


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, plan the generated files, and apply, check, or dry-run the plan."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, help="Project root. Defaults to cwd or a parent with AGENTS.md.")
    parser.add_argument("--check", action="store_true", help="Do not write; exit 1 when generated files are stale.")
    parser.add_argument("--dry-run", action="store_true", help="Print changes without writing them.")
    args = parser.parse_args(argv)

    if args.check and args.dry_run:
        parser.error("--check and --dry-run are mutually exclusive")

    root, root_notice = resolve_project_root(args.project_root)
    if root_notice:
        print(root_notice, file=sys.stderr)
    data = read_sync_data()
    # A record another implementation wrote (C105): this file would spell the wiring for the
    # Python launcher, and a wrong-spelling write is worse than a refusal.
    ecosystem = recorded_ecosystem(root)
    if ecosystem != "python":
        refusal = {"value": line_safe(ecosystem), "cli": node_cli(root, data)}
        print(jsondata.fill(data["python_refuses_ecosystem"], refusal), file=sys.stderr)
        return 2
    files, errors = _planned_files(root, data)
    write = not args.check and not args.dry_run
    result = _apply(files, write=write, root=root, data=data)
    result.errors.extend(errors)

    if args.check:
        print_findings(_check_findings(result, data, root=root))
    else:
        _print_summary(result, data, root=root, mode="dry-run" if args.dry_run else "write")
    # `sync` keeps its own exit vocabulary rather than the envelope's `exit_code`, by owner
    # decision at C51: 2 separates "could not even plan the files" from 1's "the plan and the
    # tree disagree", and no `--strict` exists here because nothing in this stream warns.
    if result.errors:
        return 2
    if args.check and (result.changed or result.deleted):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
