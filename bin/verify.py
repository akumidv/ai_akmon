#!/usr/bin/env python3
"""Validate a akmon-consuming project's USE contract.

This is the USE-layer verifier: it checks the structural contract a *consuming* project
must satisfy — AGENTS.md, generated vendor pointers, hooks, skills, memory, the local
_aitna layout, and the USE-surface isolation rule. It deliberately knows nothing about
akmon's own development artifacts; akmon's self-checks live in the dev-layer
validator (run in-tree from akmon's own repo, not shipped as part of the contract a
consumer follows). It does not modify files; run ``sync.py`` for generated pointer fixes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

# The shared utilities live in the tree's ``common`` package, not beside this script:
# ``bin/`` is the launcher directory. A launcher is run as ``python3 <tree>/bin/sync.py``, so
# ``sys.path[0]`` is ``bin/`` — the tree root has to be added for the package to resolve. Done
# here rather than left to the caller because both launchers are entry points in their own right.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# The SessionStart hook text the always-loaded counter adds (A49) is built by the hooks' own library.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))

import session_start_text
import sync as sync_tool

from common import always_loaded, jsondata
from common.check_runner import (
    check_table_ok,
    config_target,
    correct_entry_fix,
    read_checks,
    repair_record_verify_fix,
)
from common.codex_hooks import (
    CodexProtocolError,
    expected_codex_hooks,
    hook_trust_problems,
    query_hooks_list,
)
from common.codex_hooks import (
    default_runner as _default_codex_hooks_runner,
)
from common.findings import Finding, exit_code, line_safe, print_findings, read_findings_data
from common.model_ref import split_model_effort, split_opinion_entry
from common.project_root import (
    ergon_root,
    legacy_local_root,
    local_root,
    resolve_project_root,
)
from common.record import RecordError, read_akmon_toml_strict, recorded_ecosystem
from common.runtime import codex_hooks_list_command, harness_commands
from common.versions import split_version, switch_tag

_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b", re.ASCII)
# A backlog entry's ``·``-separated fields (pipelines/tasks.md): id, title, status, goal,
# detail. Reading the status field needs at least the first three.
_MIN_STATUS_FIELDS = 3

# A CommonMark code fence opens with at most three leading spaces (C158); four makes the line
# indented code, whose own backticks are literal text and must join the inline-code pairing.
_MAX_FENCE_INDENT = 3


def read_verify_data() -> dict[str, Any]:
    """The shared verify text and tables (``verify.json``, beside this launcher).

    Read once by the :class:`Verifier` and passed down: never at import time, with no
    module-level cache and no swallowed ``DataFileError`` (C102, ``common/jsondata.py``).
    """
    return jsondata.read(Path(__file__).parent / "verify.json")


def _tasks_max_lines(data: Mapping[str, Any]) -> int:
    """The length a TASKS.md index must stay under (``verify.json``)."""
    return data["tasks_max_lines"]


def _task_statuses(data: Mapping[str, Any]) -> tuple[str, ...]:
    """The valid backlog entry statuses (``verify.json``)."""
    return tuple(data["task_statuses"])


def _ladder_problem(spec: Mapping[str, Any]) -> str | None:
    """Why a vendor's committed ladder is malformed (ADR-0004/D04), or ``None`` when it is well-formed or absent."""
    rungs = spec.get("harness_rungs")
    auditor_only = spec.get("auditor_only_rungs")
    if rungs is not None and (
        not isinstance(rungs, list)
        or not rungs
        or not all(isinstance(rung, str) and rung for rung in rungs)
        or len(set(rungs)) != len(rungs)
    ):
        return "harness_rungs must be a non-empty list of unique non-empty strings"
    if auditor_only is not None and (
        not isinstance(auditor_only, list) or not all(isinstance(rung, str) for rung in auditor_only)
    ):
        return "auditor_only_rungs must be a list of strings"
    if rungs is not None and auditor_only is not None and set(rungs) & set(auditor_only):
        return "auditor_only_rungs must not repeat a harness_rungs alias"
    return None


def _merge_overlay(base: Mapping[str, Any], overlay: Mapping[str, Any]) -> dict[str, Any]:
    """``overlay`` merged over ``base`` as the routing loader does: objects key by key, anything else replaced whole.

    Verify reads no routing module (it runs from a bare checkout), so the rule is restated here; a
    test pins it to ``routing.load_registry`` by merging the same pair both ways.
    """
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_overlay(merged[key], value)
        else:
            merged[key] = value
    return merged


def _family_names(policy: Mapping[str, Any]) -> tuple[str, ...]:
    """The family vocabulary a ``second_opinion_policy`` declares: the keys of its ``families`` object."""
    families = policy.get("families")
    return tuple(str(name) for name in families) if isinstance(families, dict) else ()


def _family_problems(row: Mapping[str, Any], vocabulary: Sequence[str] | None) -> list[str]:
    """A provider row's family defects: the key missing, or a family (the row's or a model's) outside the vocabulary.

    ``family: null`` is declared, not missing: a carrier that fronts several families states each
    model's in ``model_families``. A ``None`` vocabulary skips the membership test (it is its own error).
    """
    problems: list[str] = []
    stated = [("family", row["family"])] if row.get("family") is not None else []
    if "family" not in row:
        problems.append("family key is missing (null for a multi-family carrier)")
    by_model = row.get("model_families")
    if isinstance(by_model, dict):
        stated += [(f"model_families.{model}", family) for model, family in by_model.items()]
    elif by_model is not None:
        problems.append("model_families must be an object of model id to family")
    for label, family in stated:
        if not isinstance(family, str):
            problems.append(f"{label} must be a family name")
        elif vocabulary is not None and family not in vocabulary:
            problems.append(f"{label} {family!r} is not in second_opinion_policy.families ({', '.join(vocabulary)})")
    return problems


def _alias_problems(row: Mapping[str, Any], formats: Sequence[str], token: str) -> list[str]:
    """A provider row's alias and catalog defects (ADR 0024/D16): a row that says ``aliases: true`` needs a catalog.

    ``aliases`` is ``true`` or absent; a ``catalog`` is an object with a string ``file`` and a
    ``format`` from the closed list; an ``aliases: true`` row without one cannot be resolved by
    ``models.py``; and the reserved model token (``default``) is never a declared model.
    """
    problems: list[str] = []
    if "aliases" in row and row["aliases"] is not True:
        problems.append("aliases must be true, or the key left out")
    catalog = row.get("catalog")
    if "catalog" in row and not (
        isinstance(catalog, dict) and isinstance(catalog.get("file"), str) and catalog.get("format") in formats
    ):
        problems.append(f"catalog must be an object with a string file and a format of: {', '.join(formats)}")
    elif row.get("aliases") is True and "catalog" not in row:
        problems.append("aliases: true needs a catalog (file and format) to resolve the aliases from")
    models = row.get("models")
    if isinstance(models, list) and any(_entry_model(entry) == token for entry in models):
        problems.append(f"models must not list the reserved token {token!r}; a ladder entry says carrier:{token}")
    return problems


def _env_table_problems(owner: Mapping[str, Any], keys: Sequence[str]) -> list[str]:
    """The environment tables of a row or of ``opinion_env``: each an object of non-empty names to true or false.

    An object, not a list, so an overlay adds a name by key; an empty name would, as a prefix, pass every variable.
    """
    problems: list[str] = []
    for key in keys:
        table = owner.get(key, {})
        if not (isinstance(table, dict) and all(name and isinstance(on, bool) for name, on in table.items())):
            problems.append(f"{key} must be an object of non-empty names to true or false")
    return problems


def _entry_model(entry: object) -> object:
    """A ``models`` entry without its ``@effort`` (the last ``@``, ADR 0024/D17); a non-string stays as it is."""
    if isinstance(entry, str) and "@" in entry:
        return split_model_effort(entry)[0] or entry
    return entry


def _effort_problems(row: Mapping[str, Any]) -> list[str]:
    """A provider row's ``efforts`` defects and the ``models`` entries whose ``@effort`` it cannot take (ADR 0024/D17).

    ``efforts`` is an object whose ``flag`` holds ``{effort}`` and whose ``levels`` are a non-empty list
    of unique strings, weakest first; a ``models`` entry ``m@level`` names a level of that row, and a row
    with no ``efforts`` takes none.
    """
    problems: list[str] = []
    efforts = row.get("efforts")
    levels = efforts.get("levels") if isinstance(efforts, dict) else None
    if "efforts" in row and not (
        isinstance(efforts, dict)
        and isinstance(efforts.get("flag"), str)
        and "{effort}" in efforts["flag"]
        and isinstance(levels, list)
        and levels
        and all(isinstance(level, str) for level in levels)
        and len(set(levels)) == len(levels)
    ):
        problems.append("efforts must be an object with a flag holding {effort} and a non-empty list of unique levels")
        levels = None
    models = row.get("models")
    for entry in models if isinstance(models, list) else []:
        if not (isinstance(entry, str) and "@" in entry):
            continue
        effort = split_model_effort(entry)[1]
        if "efforts" not in row:
            problems.append(f"models entry {entry!r} carries an effort, but the row declares no efforts")
        elif levels is not None and effort not in levels:
            problems.append(
                f"models entry {entry!r} names the effort {effort!r}, which is not one of: {', '.join(levels)}"
            )
    return problems


def _argv_problems(row: Mapping[str, Any], *, pinned: bool) -> list[str]:
    """A declared ``argv``'s defects: not a non-empty list of strings, or no ``{model}`` where a pin must go (D12)."""
    argv = row["argv"]
    if not (isinstance(argv, list) and argv and all(isinstance(part, str) for part in argv)):
        return ["argv must be a non-empty list of strings (it is never split or passed through a shell)"]
    if not any("{model}" in part for part in argv) and (row.get("models") or pinned):
        return ["argv holds no {model} placeholder, but a model is declared or pinned for it"]
    return []


def _write_fence_problems(row: Mapping[str, Any]) -> list[str]:
    """A declared ``write_fence``'s defect: not a non-empty list of non-empty strings (A85.2).

    It is the whole argv a write-capable launch starts the carrier with, so a blank part or an empty
    list could never run.
    """
    if "write_fence" not in row:
        return []
    fence = row["write_fence"]
    if isinstance(fence, list) and fence and all(isinstance(part, str) and part for part in fence):
        return []
    return ["write_fence must be a non-empty list of non-empty strings (the whole argv of a write launch)"]


def _reasoner_policy_values(data: Mapping[str, Any]) -> tuple[str, ...]:
    """The registry values a vendor's reasoner selection may name (``verify.json``).

    "orchestrator" is the ADR 0005/0006 dynamic default (reasoner rides the orchestrator's own
    model, tools/model_routing/routing.py::compute_binding); "highest" is the pre-ADR-0005
    static default, still a valid fallback for any non-"orchestrator" value there. The routing
    side keeps its own copy of the fact in its own data file — no cross-read (C102).
    """
    return tuple(data["reasoner_policy_values"])


def _sample(ids: list[str], limit: int = 4) -> str:
    """Name the offenders, not just their count — a finding a reader cannot locate is half a finding."""
    shown = ", ".join(ids[:limit])
    return shown if len(ids) <= limit else f"{shown}, +{len(ids) - limit} more"


_DELEGATION_DEFAULT_RE = re.compile(r"\bdelegation\s+is\s+the\s+default\b", re.IGNORECASE | re.ASCII)
_SKILL_NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _skill_required_frontmatter(data: Mapping[str, Any]) -> tuple[str, ...]:
    """The Agent Skills standard's two required keys, plus akmon's owner.

    The standard admits the owner under `metadata` only (C79, ADR-0017/D01); a nested key is
    spelled `parent.child`.
    """
    return tuple(data["skill_required_frontmatter"])


def _skill_name_max(data: Mapping[str, Any]) -> int:
    """The standard's skill-name limit (agentskills.io/specification).

    A name of lowercase letters, digits and single inner hyphens (``verify.json``).
    """
    return data["skill_name_max"]


def _skill_description_max(data: Mapping[str, Any]) -> int:
    """The standard's skill-description limit (agentskills.io/specification) (``verify.json``)."""
    return data["skill_description_max"]


# USE-surface isolation: the documentary surface a consumer reads as guidance must be
# self-contained and must not even *name* akmon's own development artifacts. A deployed
# external agent should not learn they exist — naming them costs tokens and invites it to chase
# inert files. The rule forbids three things, while leaving generic process vocabulary ("file an
# ADR", "run sync and verify") intact:
#   1. a citation of a specific numbered standard-level decision record (DR + a number), or a
#      roadmap item/file, even in plain prose;
#   2. any link or inline-code *path* into the development tree or its artifacts;
#   3. an unambiguous dev-artifact name in plain prose (e.g. "self_ci") — names that mean nothing
#      but a akmon dev file, unlike generic words ("sync", "verify", "pytest").
# Scanned surface = the documentary USE docs only. tools/ *executables* (.py) are NOT scanned:
# the release tool legitimately operates on the dev tree (it runs meta/self_ci.py) — that is code
# doing its job, not guidance naming an inert artifact. README.md, CHANGELOG.md, and examples/
# are deliberate bridges and are not in this surface: examples/ is meta-documentation *about* the
# mechanism (worked examples with provenance citations into meta/reviews/, docs/design/, etc.), read
# by a maintainer studying how akmon works — not operative guidance a deployed consumer agent
# executes. Same class as README/CHANGELOG citing dev history; a consumer never attaches examples/.
# (C35: decided explicitly rather than left as an accidental gap in ``verify.json``'s
# ``use_operative_globs`` below.)


def _use_operative_globs(data: Mapping[str, Any]) -> tuple[str, ...]:
    """The documentary USE globs the isolation check scans (``verify.json``)."""
    return tuple(data["use_operative_globs"])


def _use_operative_files(data: Mapping[str, Any]) -> tuple[str, ...]:
    """The top-level USE files the isolation check scans (``verify.json``)."""
    return tuple(data["use_operative_files"])


# Citations that pin a specific akmon development artifact, even in plain prose:
#  - a numbered decision record ("ADR 0001", "ADR-12") — the bare word "ADR" as a concept is fine;
#  - a roadmap item or file ("ROADMAP O1", "ROADMAP.md") — the generic word "roadmap" is fine.
_NUMBERED_DR_RE = re.compile(r"\bADR[\s-]?\d{2,4}\b", re.ASCII)
_ROADMAP_CITE_RE = re.compile(r"\bROADMAP(?:\.md|\s+O\d+)", re.ASCII)
# Unambiguous dev-artifact names that leak even in plain prose. Kept deliberately narrow: only
# tokens that can mean nothing *but* a akmon dev file. Generic words a consumer legitimately
# uses ("sync", "verify", "pytest", "design", "decisions") are excluded.
_DEV_NAME_RE = re.compile(r"\bself_ci\b|\bCONCEPT\.md\b", re.ASCII)
# Markdown link target and inline-code span — the two ways a path is written in these docs.
_LEGACY_OWNER_ANCHOR_RE = re.compile(r"\*\*D2\*\*\s+—\s+the owner\s+verifies", re.ASCII)
_LINK_RE = re.compile(r"\]\(([^)]+)\)")
# Charter directories named for a role, not an agent (ADR 0027/D04, ADR 0026/D06), each with the agent
# whose charter it belongs to: the development agent's roles, and the learn role of the learning agent.
# ``release`` is both a role and an agent name, so its directory is the current layout.
_LEGACY_ROLE_CHARTER_DIRS = {
    "architect": "development",
    "engineer": "development",
    "review": "development",
    "learn": "learning",
}
# Warnings that stay visible but never fail ``--strict``: the one-release tolerance of ADR 0027/D04, so
# the CI step ``akmon init`` ships does not go red on a consumer's pin bump. Task C175 removes it.
_STRICT_EXEMPT_CODES = frozenset({"charters.legacy-role-dir"})
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
# A role or agent definition a charter links, as written under the mounted standard tree.
_ROLE_TARGET_RE = re.compile(r"akmon/(roles|agents)/([A-Za-z0-9_.-]+)\.md", re.ASCII)
# Path fragments that only ever point into akmon's own development tree / artifacts. A path
# (link target or inline code) containing any of these is a leak; the same word in free prose
# (e.g. "detail in decisions/ ADRs") is not, because it is not written as a path here.


def _dev_path_tokens(data: Mapping[str, Any]) -> tuple[str, ...]:
    """Path fragments that only ever point into akmon's own development tree (``verify.json``)."""
    return tuple(data["dev_path_tokens"])


def _fence_marker(line: str) -> str | None:
    """The marker of a code-fence line (```` ``` ```` or ``~~~``, at most three leading spaces), else ``None``."""
    body = line.lstrip(" ")
    if len(line) - len(body) > _MAX_FENCE_INDENT:
        return None
    for marker in ("```", "~~~"):
        if body.startswith(marker):
            return marker
    return None


def _inline_code_spans(text: str) -> list[str]:
    """Inline-code spans of a Markdown file, paired per line and never inside a fenced code block.

    A fence's own backticks must not join the pairing (C158): paired over the whole file, a closed
    fence leaves a span boundary in the next prose line, so the inline-code path that follows the
    block is read as prose and passes the check unseen.
    """
    spans: list[str] = []
    open_fence: str | None = None
    for line in text.splitlines():
        marker = _fence_marker(line)
        if open_fence is None:
            if marker is None:
                spans.extend(_INLINE_CODE_RE.findall(line))
            else:
                open_fence = marker
        elif marker == open_fence:
            open_fence = None
    return spans


def _ignore_spellings(relative: str) -> frozenset[str]:
    """Every literal ``.gitignore`` spelling that ignores ``relative`` or one of its parent folders.

    A path and each parent, bare or anchored at the root, with or without the trailing slash; and
    the last name alone (``.local``), which a pattern with no inner slash matches at any depth.
    """
    parts = relative.split("/")
    spellings = {parts[-1], f"{parts[-1]}/"}
    for end in range(1, len(parts) + 1):
        prefix = "/".join(parts[:end])
        spellings.update((prefix, f"{prefix}/", f"/{prefix}", f"/{prefix}/"))
    return frozenset(spellings)


def _root_relative(folder: Path, root: Path) -> str:
    """``folder`` relative to ``root`` in POSIX form, or its full path when it lies outside ``root``."""
    return folder.relative_to(root).as_posix() if folder.is_relative_to(root) else folder.as_posix()


def _gitignore_covers(text: str, relative: str) -> bool:
    """Whether the ``.gitignore`` ``text`` ignores ``relative``, a project-root-relative POSIX path.

    Only literal lines count — no wildcard is expanded — and the last line that names the path
    (or a parent) wins, so a later ``!`` line un-ignores it, as git reads them. This is the text of
    the one ``.gitignore`` ``akmon init`` writes, not ``git check-ignore``: verify must run where
    no work tree exists.
    """
    spellings = _ignore_spellings(relative)
    ignored = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            if line[1:] in spellings:
                ignored = False
        elif line in spellings:
            ignored = True
    return ignored


def _vendor_pointers(data: Mapping[str, Any]) -> dict[str, list]:
    """The generated vendor pointer files and the anchor/import each must carry (``verify.json``)."""
    return data["vendor_pointers"]


def wired_hook_scripts(data: Mapping[str, Any] | None = None) -> tuple[str, ...]:
    """Every hook script the generated wiring names, in every mode (``verify.json``).

    A wired hook whose file is missing fails silently, so `check_hooks` asserts each one — and
    the corpus snapshot, the self-CI and the test fixtures build their trees from this same
    list, so it has one owner. Called on its own, it reads ``verify.json`` itself.
    """
    return tuple((data if data is not None else read_verify_data())["wired_hook_scripts"])


class Verifier:
    """Runs every USE-contract check against one consuming project and collects findings."""

    def __init__(
        self,
        root: Path,
        *,
        codex_hooks_runner: Callable[[Sequence[str], Path, float], str] | None = None,
        aitna_root_env: str | None = None,
    ) -> None:
        self.root = root
        self.findings: list[Finding] = []
        # ``AITNA_ROOT`` as the entry point read it from the environment: akmon ignores it (ADR 0022 D09)
        # and ``check_ignored_environment`` says so while it is set.
        self.aitna_root_env = aitna_root_env
        # The dev-layer root is declared by ``.aitna-root`` (default _aitna); akmon mounts at
        # <aitna>/akmon. Every path below derives from these so a relocated layer still verifies.
        self.aitna = sync_tool.aitna_root_name(root)
        self.akmon = f"{self.aitna}/akmon"
        # The standard tree this project actually operates against: the mount for mounted
        # modes, the embedded tree for package mode (ADR 0009 §4) — may live outside
        # ``self.root`` entirely. Used by ``check_standard_path`` and the checks that
        # validate the standard's own shipped content rather than the consumer's use of it.
        self.standard_root = sync_tool.standard_tree_root(self.root)
        # C70's injectable seam: a carrier passes a fake runner instead of spawning a real
        # `codex app-server` subprocess (common/codex_hooks.py's own docstring explains the
        # protocol the default one speaks).
        self._codex_hooks_runner = codex_hooks_runner or _default_codex_hooks_runner
        # The shared data files, read once per run and passed down (C102): this launcher's
        # tables, the sync plan's (``_planned_files`` and friends run here too), and the
        # finding envelope's vocabulary every recorded finding is validated against.
        self.data = read_verify_data()
        self.sync_data = sync_tool.read_sync_data()
        self.findings_data = read_findings_data()

    def ok(self, code: str, message: str, *, target: str = "", fix: str) -> None:
        """Record a passing finding."""
        self.findings.append(
            Finding("ok", code, line_safe(message), line_safe(target), line_safe(fix), data=self.findings_data)
        )

    def warn(self, code: str, message: str, *, target: str = "", fix: str) -> None:
        """Record a warning finding."""
        self.findings.append(
            Finding("warn", code, line_safe(message), line_safe(target), line_safe(fix), data=self.findings_data)
        )

    def error(self, code: str, message: str, *, target: str = "", fix: str) -> None:
        """Record a failing finding."""
        self.findings.append(
            Finding("error", code, line_safe(message), line_safe(target), line_safe(fix), data=self.findings_data)
        )

    def check_path(self, relative: str, *, kind: str = "file") -> bool:
        """Check that a path in the consumer's own tree exists; record and return the result."""
        path = self.root / relative
        exists = path.is_dir() if kind == "dir" else path.is_file()
        if exists:
            self.ok(
                "layout.consumer-path",
                f"{relative} exists",
                target=relative,
                fix=f"Keep {relative} in place.",
            )
            return True
        self.error(
            "layout.consumer-path",
            f"{relative} is missing",
            target=relative,
            fix=f"Create {relative}.",
        )
        return False

    def _display_path(self, path: Path) -> str:
        """``path`` rendered relative to the consumer root when possible.

        Mounted mode: the standard tree lives under ``self.root``, so this matches
        ``check_path``'s wording exactly — byte-identical output for existing mounted
        consumers. Package mode's embedded tree can live outside ``self.root`` entirely, so
        this falls back to a ``standard tree:``-prefixed path relative to
        ``self.standard_root``.
        """
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return f"standard tree:{path.relative_to(self.standard_root)}"

    def check_standard_path(self, relative: str, *, kind: str = "file") -> bool:
        """Like ``check_path``, resolved against ``self.standard_root`` instead of ``self.root``.

        For content that ships with the standard itself (roles, pipelines, model-routing
        tools, …) rather than being generated into the consumer repo.
        """
        path = self.standard_root / relative
        exists = path.is_dir() if kind == "dir" else path.is_file()
        display = self._display_path(path)
        if exists:
            self.ok(
                "layout.standard-path",
                f"{display} exists",
                target=display,
                fix=f"Keep {display} in the standard tree.",
            )
            return True
        self.error(
            "layout.standard-path",
            f"{display} is missing",
            target=display,
            fix=f"Restore {display} by re-attaching or updating the akmon standard tree.",
        )
        return False

    def check_basic_layout(self) -> None:
        """Check that the consumer's and the standard's required files and directories exist.

        The required paths are the shared ``verify.json`` tables; the consumer-side ones
        carry the run's dev-layer name. The standard running itself keeps its charters at the root
        and has no memory folder, so the two directories a realign scaffolds are not asked of it (C245).
        """
        data = self.data
        for item in data["basic_layout_consumer_paths"]:
            self.check_path(jsondata.fill(item, {"aitna": self.aitna}))
        for relative in data["basic_layout_standard_paths"]:
            self.check_standard_path(relative)
        if sync_tool.is_self_hosted(self.root):
            return
        for relative in (f"{self.aitna}/agents", f"{self.aitna}/memory"):
            self.check_path(relative, kind="dir")

    def check_use_surface_isolation(self) -> None:
        """The operative USE surface must not name akmon's own development artifacts.

        A consumer follows roles/pipelines/guardrails/profiles/skills/tools +
        ARCHETYPES/BOOTSTRAP/MODEL; those must be self-contained, so a deployed agent never
        reads (or even learns of) the inert development tree. Forbidden: a numbered
        decision-record citation, and any link/inline-code path into the dev tree or its
        artifacts. Generic process vocabulary ("file an ADR") stays allowed. README.md and
        CHANGELOG.md are the deliberate bridges and are not in this surface.
        """
        akmon = self.standard_root
        if not akmon.is_dir():
            return
        sources: list[Path] = []
        for pattern in _use_operative_globs(self.data):
            sources.extend(sorted(akmon.glob(pattern)))
        for name in _use_operative_files(self.data):
            candidate = akmon / name
            if candidate.is_file():
                sources.append(candidate)

        violations: list[str] = []
        for source in sorted(set(sources)):
            violations.extend(self._isolation_violations(source))
        if violations:
            self.error(
                "isolation.use-surface",
                "USE surface names akmon development artifacts (keep it self-contained so a "
                f"consumer never reads the dev tree): {'; '.join(violations)}",
                fix="Remove the listed development-tree citations and paths from the USE surface.",
            )
        else:
            self.ok(
                "isolation.use-surface",
                "USE surface names no akmon development artifacts",
                fix="Keep decision-record citations and dev-tree paths out of the USE surface.",
            )

    def _isolation_violations(self, source: Path) -> list[str]:
        text = source.read_text(encoding="utf-8")
        relative = self._display_path(source)
        found: list[str] = []
        for cite_re in (_NUMBERED_DR_RE, _ROADMAP_CITE_RE):
            found.extend(f"{relative} → cites {cite}" for cite in cite_re.findall(text))
        found.extend(f"{relative} → names {name}" for name in _DEV_NAME_RE.findall(text))
        for span in (*_LINK_RE.findall(text), *_inline_code_spans(text)):
            path = span.split()[0].split("#", 1)[0] if span.strip() else ""
            if any(token in path for token in _dev_path_tokens(self.data)):
                found.append(f"{relative} → path {span}")
        return found

    def check_agents_md(self) -> None:
        """Check that AGENTS.md is hand-owned and its akmon block carries every required anchor.

        The standard's own AGENTS.md has no akmon block: it imports the files in place (C245).
        """
        path = self.root / "AGENTS.md"
        if not path.is_file():
            return
        text = path.read_text(encoding="utf-8")
        if sync_tool.generated_marker() in text:
            self.error(
                "agents.generated-source",
                "AGENTS.md must be a hand-reviewed source document, not generated by sync.py",
                target="AGENTS.md",
                fix="Remove the generated banner and hand-own AGENTS.md.",
            )
        if sync_tool.is_self_hosted(self.root):
            return
        # Provisional package-mode contract (ADR 0009 §4-5, pinned by the owner ahead of
        # C37 slice B's verify.py adaptation): no mounted tree to link, so the
        # load-bearing anchor is the materialized guardrails import (the always-on
        # surface `akmon sync` writes to `.akmon/`); `akmon path` is how an agent reaches
        # the rest of the standard (roles, MODEL.md) locally. Revisit this exact wording
        # once the alphavar pilot's findings fold back, before the first PyPI publish
        # (docs/design/packaging/README.md §Open points).
        variant = "package" if sync_tool.is_package_mode(self.root) else "mounted"
        # The per-mode anchor tables are the shared ``verify.json`` data; ``missing`` keeps
        # their stored key order. The block heading is filled from its single owner
        # (``common/always_loaded``), not from a copy in this table.
        required = {
            name: jsondata.fill(
                snippet,
                {"aitna": self.aitna, "akmon": self.akmon, "heading": always_loaded.block_heading()},
            )
            for name, snippet in self.data["agents_anchors"][variant].items()
        }
        missing = [name for name, snippet in required.items() if snippet not in text]
        # C94 migrates the source contract, but consumer AGENTS.md blocks are hand-owned and
        # explicitly outside that cutover. Accept the former exact anchor until consumer
        # migration gets its own task; new blocks emit the ADR wording above.
        legacy_owner_anchor = _LEGACY_OWNER_ANCHOR_RE.search(text)
        if "owner verifies" not in text and legacy_owner_anchor is None:
            missing.append("owner verifies directive")
        if not _DELEGATION_DEFAULT_RE.search(text):
            missing.append("direct delegation-default rule")
        if missing:
            self.error(
                "agents.block-anchors",
                f"AGENTS.md akmon block is missing: {', '.join(missing)}",
                target="AGENTS.md",
                fix="Add the listed anchors to the akmon block in AGENTS.md.",
            )
        else:
            self.ok(
                "agents.block-anchors",
                "AGENTS.md akmon block contains required anchors",
                target="AGENTS.md",
                fix="Keep every required anchor in the AGENTS.md akmon block.",
            )

    def check_profile_imports(self) -> None:
        """Every profile import in AGENTS.md resolves, and each known language has one (C127).

        Both are ``warn``: the import is hand-owned text, and an unresolved ``@``-import fails
        silently in the harness, so this finding is the only place a consumer hears of it. A
        profile import resolves when it names a profile the standard ships under the prefix the
        record's mount reads (``sync.import_prefix``); one that is a file in the project is the
        project's own and is left alone, whatever its name. A language is known from the
        record's ``attached_archetype`` and from the manifests (``sync.language_profiles``) — the
        same mapping ``init`` writes a fresh block from.
        """
        path = self.root / "AGENTS.md"
        if not path.is_file():
            return
        imports = sync_tool.profile_imports(path.read_text(encoding="utf-8"))
        prefix = sync_tool.import_prefix(self.root)
        shipped = sorted(entry.name for entry in (self.standard_root / "profiles").glob("*.md"))
        unresolved = False
        for found in imports:
            if (self.root / found.prefix / "profiles" / found.name).is_file():
                continue  # a file of the project loads, whatever its name (ADR-0014/D02)
            if found.name not in shipped:
                unresolved = True
                self.warn(
                    "agents.profile-import",
                    f"AGENTS.md imports {found.line}, a profile the standard does not ship, so it loads nothing",
                    target="AGENTS.md",
                    fix=f"Remove the line {found.line} from AGENTS.md, or import a profile the standard ships "
                    f"({', '.join(shipped)}).",
                )
            elif f"@{found.prefix}" != prefix:
                unresolved = True
                self.warn(
                    "agents.profile-import",
                    f"AGENTS.md imports {found.line}, which resolves to nothing: a "
                    f"{sync_tool.read_mount_mode(self.root)} attach imports the standard's files from {prefix}",
                    target="AGENTS.md",
                    fix=f"Replace the line {found.line} with {prefix}profiles/{found.name} in AGENTS.md.",
                )
        if not unresolved:
            self.ok(
                "agents.profile-import",
                "every profile import in AGENTS.md resolves",
                target="AGENTS.md",
                fix=f"Keep each profile import under {prefix}profiles/.",
            )
        self._check_language_profiles({found.name for found in imports}, prefix)

    def _check_language_profiles(self, imported: set[str], prefix: str) -> None:
        """A ``warn`` per language profile the record or a manifest calls for and AGENTS.md lacks."""
        record = f"{self.aitna}/.akmon.toml"
        archetype = sync_tool.read_akmon_toml(self.root / record).get("attached_archetype")
        named = [archetype] if isinstance(archetype, str) else []
        missing = [
            found
            for found in sync_tool.language_profiles(self.root, named, self.sync_data)
            if found.profile not in imported
        ]
        for found in missing:
            source = f'{record} attached_archetype "{found.source}"' if found.source in named else found.source
            self.warn(
                "agents.language-profile",
                f"AGENTS.md imports no {found.profile} language profile, though {source} names the project's language",
                target="AGENTS.md",
                fix=f"Add the line {prefix}profiles/{found.profile} to the AGENTS.md akmon block, right after the "
                "_common.md import.",
            )
        if not missing:
            self.ok(
                "agents.language-profile",
                "AGENTS.md imports a profile for every language the record and the manifests name",
                target="AGENTS.md",
                fix="Keep one profile import per project language in AGENTS.md.",
            )

    def check_cross_agent_contract(self) -> None:
        """Validate the source-to-pointer contract without generating AGENTS.md."""
        agents_md = self.root / "AGENTS.md"
        if not agents_md.is_file():
            return
        agents_text = agents_md.read_text(encoding="utf-8")

        self._check_vendor_pointers()

        if ".claude/skills" in agents_text or ".agents/skills" in agents_text:
            self.warn(
                "agents.skill-stub-link",
                "AGENTS.md should not point to generated .claude/skills or .agents/skills stubs; "
                "link source skill roots instead",
                target="AGENTS.md",
                fix="Replace the generated stub path in AGENTS.md with the source skill root.",
            )

        self._check_skill_roots(agents_text)
        self._check_always_loaded(agents_text)

    def _check_always_loaded(self, agents_text: str) -> None:
        """ADR 0012 F18, consumer-total scope: warn over the cap, report the measurement every run.

        The measurement includes the SessionStart hook text, as a ceiling (``hooks=`` in the message), and
        reports the unattended head and a delegate beside the attended head the cap is checked against.

        The consumer owns most of this population, so the finding stays ``warn``; ``--strict``
        turns it into a non-zero exit through the shared exit policy, not by changing severity.
        """
        found = always_loaded.populations(
            agents_text, self.root, hooks=session_start_text.session_start_members(self.root)
        )
        if found is None:
            return  # no marked akmon block: check_agents_md already reports the missing anchor
        population, cap = found[always_loaded.consumer()], always_loaded.caps()[always_loaded.consumer()]
        others = always_loaded.OtherAudiences(
            unattended=session_start_text.session_start_members(self.root, attended=False),
            delegate=session_start_text.subagent_start_members(self.root),
        )
        message = always_loaded.report(population, cap, others)
        if always_loaded.over(population, cap):
            self.warn(
                "caps.always-loaded",
                message,
                target="AGENTS.md",
                fix="Move on-demand material out of AGENTS.md and its imported guardrails, or link it instead",
            )
        else:
            self.ok(
                "caps.always-loaded",
                message,
                target="AGENTS.md",
                fix="Keep AGENTS.md and the guardrails it imports within the always-loaded cap",
            )

    def _check_vendor_pointers(self) -> None:
        """Every vendor pointer file must import its guardrail and link back to AGENTS.md."""
        vendor_pointers = _vendor_pointers(self.data)
        missing_agents_links = []
        present_pointers = 0
        for relative, (agents_anchor, required_import) in vendor_pointers.items():
            path = self.root / relative
            if not path.is_file():
                continue  # check_generated_pointers reports stale/missing generated files.
            present_pointers += 1
            text = path.read_text(encoding="utf-8")
            if agents_anchor not in text:
                missing_agents_links.append(relative)
            if required_import and required_import not in text:
                self.error(
                    "pointers.vendor-import",
                    f"{relative} must import {required_import}; a prose pointer is not enough",
                    target=relative,
                    fix=f"Re-run akmon sync so {relative} imports {required_import}.",
                )
        if missing_agents_links:
            self.error(
                "pointers.vendor-agents-link",
                f"vendor pointer(s) do not point at AGENTS.md: {', '.join(missing_agents_links)}",
                fix="Re-run akmon sync so every vendor pointer points at AGENTS.md.",
            )
        elif present_pointers == len(vendor_pointers):
            self.ok(
                "pointers.vendor-agents-link",
                "vendor pointers point at AGENTS.md",
                fix="Keep every vendor pointer aimed at AGENTS.md.",
            )

    def _check_skill_roots(self, agents_text: str) -> None:
        """When skills exist, AGENTS.md must name their source roots (not a generated stub)."""
        skill_sources, _ = sync_tool._skill_sources(self.root)
        if not skill_sources:
            return
        skill_roots = ("skills/", f"{self.aitna}/skills", f"{self.akmon}/skills")
        if any(root_hint in agents_text for root_hint in skill_roots):
            self.ok(
                "agents.skill-roots",
                "AGENTS.md references source skill roots",
                target="AGENTS.md",
                fix="Keep the source skill roots named in AGENTS.md.",
            )
        else:
            self.warn(
                "agents.skill-roots",
                "skills exist, but AGENTS.md does not mention source skill roots",
                target="AGENTS.md",
                fix="Name the source skill roots in AGENTS.md so agents find the skills.",
            )

    def check_agent_charters(self) -> None:
        """Check that each agent directory has a README.md charter linking a akmon role or agent definition.

        A directory named for a role (``architect``, ``engineer``, ``review``, ``learn``) is the
        pre-ADR-0027 layout: it still verifies, with a warning that names the migration. ``release``
        is the release agent's own directory (ADR 0026/D06), so it carries no such warning.
        """
        agents_dir = self.root / self.aitna / "agents"
        if not agents_dir.is_dir():
            return
        agents = sorted(path for path in agents_dir.iterdir() if path.is_dir())
        if not agents:
            self.warn(
                "charters.present",
                f"{self.aitna}/agents has no agent charters",
                target=f"{self.aitna}/agents",
                fix=f"Add one directory per agent under {self.aitna}/agents, each with a README.md charter.",
            )
            return
        for agent in agents:
            readme = agent / "README.md"
            relative = str(readme.relative_to(self.root))
            if agent.name in _LEGACY_ROLE_CHARTER_DIRS:
                successor = _LEGACY_ROLE_CHARTER_DIRS[agent.name]
                as_section = f" as the {agent.name} section" if successor == "development" else ""
                self.warn(
                    "charters.legacy-role-dir",
                    f"{self.aitna}/agents/{agent.name} is named for a role, not an agent",
                    target=f"{self.aitna}/agents/{agent.name}",
                    fix=(
                        f"Move its content into {self.aitna}/agents/{successor}/README.md{as_section}; "
                        "a charter is one directory per agent (ADR 0027/D04)."
                    ),
                )
            if not readme.is_file():
                self.error(
                    "charters.readme",
                    f"{relative} is missing",
                    target=relative,
                    fix=f"Create {relative} linking the akmon role this agent follows.",
                )
                continue
            text = readme.read_text(encoding="utf-8")
            if any(f"akmon/{folder}" in text or f"{self.akmon}/{folder}" in text for folder in ("roles", "agents")):
                self.ok(
                    "charters.role-link",
                    f"{relative} links a akmon role",
                    target=relative,
                    fix="Keep the akmon role link in this charter.",
                )
                if agent.name not in _LEGACY_ROLE_CHARTER_DIRS:
                    self._check_role_link_targets(text, relative)
            else:
                self.warn(
                    "charters.role-link",
                    f"{relative} does not link a akmon role",
                    target=relative,
                    fix=f"Link the akmon role this agent follows from {relative}.",
                )

    def _check_role_link_targets(self, text: str, relative: str) -> None:
        """Warn for each ``akmon/roles/<x>.md`` or ``akmon/agents/<x>.md`` a charter links that the standard tree lacks.

        Resolved against the standard tree the project operates against (``self.standard_root``: the
        mount, or the embedded tree in package mode); with no such tree nothing is said. A charter
        in a legacy role-named directory is skipped by the caller: its migration warning already
        tells the owner to move it, and its link may point at a definition the same migration
        retired.
        """
        if not self.standard_root.is_dir():
            return
        for folder, name in dict.fromkeys(_ROLE_TARGET_RE.findall(text)):
            if not (self.standard_root / folder / f"{name}.md").is_file():
                self.warn(
                    "charters.role-link-target",
                    f"{relative} links {self.akmon}/{folder}/{name}.md, which is not in the standard tree",
                    target=relative,
                    fix=f"Link a {folder.removesuffix('s')} definition that exists under {self.akmon}/{folder}/.",
                )

    def check_memory(self) -> None:
        """Check that the memory directory has an index and the index lists every memory file."""
        memory_dir = self.root / self.aitna / "memory"
        if not memory_dir.is_dir():
            return
        index = memory_dir / "README.md"
        legacy_index = memory_dir / "MEMORY.md"
        if index.is_file():
            index_text = index.read_text(encoding="utf-8")
            self.ok(
                "memory.index",
                f"{self.aitna}/memory/README.md exists",
                target=f"{self.aitna}/memory/README.md",
                fix="Keep README.md as the memory index.",
            )
        elif legacy_index.is_file():
            index_text = legacy_index.read_text(encoding="utf-8")
            self.warn(
                "memory.index",
                f"{self.aitna}/memory/MEMORY.md exists; README.md is the preferred index",
                target=f"{self.aitna}/memory/MEMORY.md",
                fix=f"Rename {self.aitna}/memory/MEMORY.md to README.md.",
            )
        else:
            self.error(
                "memory.index",
                f"{self.aitna}/memory needs README.md index",
                target=f"{self.aitna}/memory",
                fix=f"Add a README.md index under {self.aitna}/memory.",
            )
            return

        missing_from_index = []
        for memory_file in sorted(memory_dir.glob("*.md")):
            if memory_file.name in {"README.md", "MEMORY.md"}:
                continue
            if memory_file.name not in index_text:
                missing_from_index.append(memory_file.name)
        if missing_from_index:
            self.warn(
                "memory.index-coverage",
                f"memory files not mentioned in index: {', '.join(missing_from_index)}",
                target=f"{self.aitna}/memory",
                fix="List the unmentioned memory files in the memory index.",
            )
        else:
            self.ok(
                "memory.index-coverage",
                "memory index mentions all memory markdown files",
                target=f"{self.aitna}/memory",
                fix="Keep every memory file listed in the index.",
            )

    def _skill_frontmatter(self, source: Path) -> dict[str, str] | None:
        lines = source.read_text(encoding="utf-8").splitlines()
        relative = self._display_path(source)
        if not lines or lines[0].strip() != "---":
            self.error(
                "skills.frontmatter",
                f"{relative} is missing required frontmatter",
                target=relative,
                fix=f"Open {relative} with a --- frontmatter block.",
            )
            return None

        fields: dict[str, str] = {}
        parent: str | None = None
        for line in lines[1:]:
            if line.strip() == "---":
                return fields
            if ":" not in line:
                self.error(
                    "skills.frontmatter-syntax",
                    f"{relative} frontmatter line is not key: value: {line!r}",
                    target=relative,
                    fix="Write each frontmatter line as key: value.",
                )
                continue
            key, value = line.split(":", 1)
            key, value = key.strip(), value.strip()
            # One level of nesting, as `metadata:` needs: an indented line under a key with no
            # value of its own belongs to that key.
            if parent is not None and line[:1] in (" ", "\t"):
                fields[f"{parent}.{key}"] = value
                continue
            fields[key] = value
            parent = None if value else key

        self.error(
            "skills.frontmatter-close",
            f"{relative} frontmatter is not closed with ---",
            target=relative,
            fix=f"Close the {relative} frontmatter block with ---.",
        )
        return None

    def check_skill_contract(self, source: Path) -> None:
        """Check one SKILL.md's frontmatter against the Agent Skills standard and akmon's own fields."""
        relative = self._display_path(source)
        fields = self._skill_frontmatter(source)
        if fields is None:
            return

        self._check_skill_required_fields(relative, fields)
        self._check_skill_name(relative, source, fields)
        self._check_skill_description_length(relative, fields)
        self._check_skill_frontmatter_yaml(relative, fields)

    def _check_skill_required_fields(self, relative: str, fields: dict[str, str]) -> None:
        """Every required frontmatter key must be present and non-empty."""
        missing = [field for field in _skill_required_frontmatter(self.data) if field not in fields]
        empty = [field for field in _skill_required_frontmatter(self.data) if field in fields and not fields[field]]
        if missing:
            self.error(
                "skills.required-fields",
                f"{relative} frontmatter is missing: {', '.join(missing)}",
                target=relative,
                fix="Add the listed frontmatter keys to this skill; owner goes under metadata:.",
            )
        if empty:
            self.error(
                "skills.field-values",
                f"{relative} frontmatter has empty value(s): {', '.join(empty)}",
                target=relative,
                fix="Give every required frontmatter key a value.",
            )

    def _check_skill_name(self, relative: str, source: Path, fields: dict[str, str]) -> None:
        """The frontmatter name must match its directory and the Agent Skills name format."""
        if fields.get("name") and fields["name"] != source.parent.name:
            self.error(
                "skills.name-matches-dir",
                f"{relative} frontmatter name must match its skill directory ({source.parent.name})",
                target=relative,
                fix=f"Set the frontmatter name to {source.parent.name}.",
            )
        name = fields.get("name", "")
        if name and (len(name) > _skill_name_max(self.data) or not _SKILL_NAME_RE.fullmatch(name)):
            self.error(
                "skills.name-format",
                f"{relative} frontmatter name {name!r} is not 1-{_skill_name_max(self.data)} lowercase letters, "
                "digits and single inner hyphens",
                target=relative,
                fix="Rename the skill and its directory to lowercase letters, digits and hyphens.",
            )

    def _check_skill_description_length(self, relative: str, fields: dict[str, str]) -> None:
        """The description must fit in the trigger budget the Agent Skills standard allows."""
        description = fields.get("description", "")
        limit = _skill_description_max(self.data)
        if len(description) > limit:
            self.error(
                "skills.description-length",
                f"{relative} description is {len(description)} characters; the limit is {limit}",
                target=relative,
                fix="Shorten the description to the result and the trigger; move detail into the body.",
            )

    def _check_skill_frontmatter_yaml(self, relative: str, fields: dict[str, str]) -> None:
        """Flag unquoted frontmatter values that YAML and a plain reading disagree about."""
        # The frontmatter is YAML, read here line by line, so the two unquoted shapes a YAML
        # parser reads differently from how they look are flagged (M56, M57).
        for key, value in fields.items():
            if not value or value[0] in "\"'":
                continue
            if " #" in value or value.startswith("#"):
                problem = "an unquoted ' #' starts a YAML comment, and Claude Code and Codex cut the value there"
            elif ": " in value:
                problem = "an unquoted ': ' is not valid YAML, and the Agent Skills validator rejects it"
            else:
                continue
            self.error(
                "skills.frontmatter-yaml",
                f"{relative} frontmatter {key}: {problem}",
                target=relative,
                fix=f"Wrap the {key} value in double quotes.",
            )

    def check_skills(self) -> None:
        """Find the project's skill sources and validate each one's contract."""
        sources, errors = sync_tool._skill_sources(self.root)
        for error in errors:
            self.error(
                "skills.duplicate-name",
                error,
                fix="Rename one of the two skill directories so each skill name is unique.",
            )
        if sources:
            self.ok(
                "skills.present",
                f"found {len(sources)} skill(s)",
                fix="Keep at least one SKILL.md in a skill root.",
            )
            for source in sources:
                self.check_skill_contract(source)
        else:
            self.warn(
                "skills.present",
                "no SKILL.md files found in akmon/local/usage skill roots",
                fix="Add a SKILL.md under a skill root, or ignore this if the project ships no skills.",
            )

    def check_generated_pointers(self) -> None:
        """Check that every generated pointer file matches what sync.py's current plan would write."""
        files, errors = sync_tool._planned_files(self.root, self.sync_data)
        for error in errors:
            self.error(
                "pointers.generated-plan",
                error,
                fix="Resolve the reported planning error, then re-run akmon sync.",
            )
        result = sync_tool._apply(files, write=False, root=self.root, data=self.sync_data)
        if result.changed or result.deleted:
            stale_paths = [*result.changed, *result.deleted]
            stale = ", ".join(str(path.relative_to(self.root)) for path in stale_paths)
            self.error(
                "pointers.generated-freshness",
                f"generated pointers are stale or missing: {stale}; run `akmon sync`",
                fix="Run akmon sync to regenerate the listed files.",
            )
        else:
            self.ok(
                "pointers.generated-freshness",
                "generated pointers match `akmon sync`",
                fix="Re-run akmon sync after every change to a generated file's source.",
            )

    @staticmethod
    def _entry_id(entry: str) -> str:
        """The id heading a backlog entry, for naming it in a finding."""
        head = entry.split(" · ", 1)[0]
        return head.removeprefix("- ").strip().strip("*") or "?"

    @staticmethod
    def _entry_status(entry: str) -> str | None:
        """The status of one backlog entry: the head word of its third ``·`` field, or ``None``.

        Read the *field*, not the line. This check used to search the whole entry for one of the
        four status words, which cannot fail on the defect it names: an entry whose prose happens
        to contain "blocked" passed with any status text at all, and an entry whose prose
        contained "done" was reported as needing archiving. Both directions were wrong, and the
        first is how a backlog drifts into free-form statuses under a green check.

        The head word is what is checked, so the house form ``blocked (after C51)`` — a valid
        status plus a qualifier naming what it waits on — stays valid, as does ``**active**``.
        """
        fields = entry.split(" · ")
        if len(fields) < _MIN_STATUS_FIELDS:
            return None
        status = fields[2].strip().strip("*").strip()
        if not status:
            return None
        return status.split()[0].strip("*:,;").lower() or None

    def check_tasks(self) -> None:
        """Check TASKS.md's length, entry statuses, done-archiving, and freedom from dates."""
        path = self.root / self.aitna / "TASKS.md"
        if not path.is_file():
            return  # basic layout already reports a missing TASKS.md
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > _tasks_max_lines(self.data):
            self.warn(
                "tasks.index-length",
                f"{self.aitna}/TASKS.md is {len(lines)} lines; keep it an index "
                "(pipelines/tasks.md) — detail by reference, not inlined",
                target=f"{self.aitna}/TASKS.md",
                fix="Move inlined task detail out to a referenced document.",
            )
        # Entries are top-level list items. An indented bullet is a note *under* an entry
        # (pipelines/tasks.md), and holding one to the entry grammar reports a defect that is not
        # there — which `lstrip()` here used to do.
        status_join = " | ".join(_task_statuses(self.data))
        entries = [line for line in lines if line.startswith("- ") and " · " in line]
        if entries:
            statuses = [(self._entry_id(line), self._entry_status(line)) for line in entries]
            bad = [entry_id for entry_id, status in statuses if status not in _task_statuses(self.data)]
            if bad:
                self.warn(
                    "tasks.entry-status",
                    f"{len(bad)} TASKS.md entry(ies) carry a status outside {status_join}: {_sample(bad)}",
                    target=f"{self.aitna}/TASKS.md",
                    fix=f"Set each listed entry's status field to one of {status_join}.",
                )
            finished = [entry_id for entry_id, status in statuses if status == "done"]
            if finished:
                self.warn(
                    "tasks.done-archived",
                    f"TASKS.md has 'done' entries; move them to TASKS_ARCHIVE.md: {_sample(finished)}",
                    target=f"{self.aitna}/TASKS.md",
                    fix="Move the listed done entries to TASKS_ARCHIVE.md.",
                )
            if not bad:
                self.ok(
                    "tasks.entry-status",
                    "TASKS.md uses well-formed index entries",
                    target=f"{self.aitna}/TASKS.md",
                    fix=f"Keep every entry's status field within {status_join}.",
                )
        if _DATE_RE.search("\n".join(lines)):
            self.warn(
                "tasks.dates",
                f"{self.aitna}/TASKS.md contains dates; dates are noise — derive them from git history",
                target=f"{self.aitna}/TASKS.md",
                fix="Delete the dates from TASKS.md and read them from git history instead.",
            )

    def check_hooks(self) -> None:
        """The hook scripts must exist in the standard tree this project runs.

        Checked in every mode, package included. It used to short-circuit there on the grounds
        that the generated-pointers check already covered the materialized copies — but since
        C77 there are no copies: the wiring calls ``akmon hook <name>``, which runs these files
        out of the wheel, so their existence in the tree *is* what the wiring rests on. Nothing
        else covers it, and a missing one fails the way every hook failure fails — silently.
        """
        for script in wired_hook_scripts(self.data):
            self.check_standard_path(f"hooks/{script}")

    def check_hook_launcher(self) -> None:
        """Mode ``package``: the console script the generated hook wiring names must be executable.

        The wiring spells ``"<anchor>/.venv/bin/akmon" hook <name>`` (ADR 0009 §4). A hook
        command whose executable is missing or not executable **fails silently** — the harness
        runs it, the shell error stays outside the session, and the session shows no non-zero gate,
        just guardrails that stopped firing. So this is checked here, in the consumer's CI, rather
        than as a ``sync`` plan error: the first attach runs ``sync`` before the dev group is
        installed, and failing there would break the flow that has to work out of the box.

        Mode ``package`` therefore requires the venv **inside the project root**: the wiring is
        a committed shared file, so an absolute path to whatever venv the person who ran
        ``sync`` happened to use is the same silent break for everyone else.
        """
        if not sync_tool.is_package_mode(self.root):
            return
        relative = sync_tool.launcher_relative(self.root, self.sync_data)
        if sync_tool.is_executable_file(self.root / relative):
            self.ok(
                "hooks.launcher",
                f"generated hook wiring calls {relative}, which is executable",
                target=relative,
                fix=f"Keep the akmon dev pin installed into a project-local venv ({relative}).",
            )
            return
        data = self.data
        self.error(
            "hooks.launcher",
            jsondata.fill(data["hook_launcher_error"], {"relative": relative}),
            target=relative,
            fix=data["hook_launcher_error_fix"],
        )

    def check_codex_host_trust(self) -> None:
        """C70 — the live host-trust gap N7 measured (design §7, ADR-0012/D03).

        Generated wiring is structural proof only: a discovered ``hooks/list`` entry can stay
        ``enabled: true`` while its persisted project or per-entry trust is absent or stale, and
        the handler simply never fires — measured silent for both ``SessionStart`` and
        ``PreToolUse``. This asks the authoritative host directly through a bounded
        ``codex app-server`` query rather than reconstruct ``~/.codex/config.toml`` parsing or
        hashing, which N7 also measured to be keyed per *group*, not per command.

        Gated on current wiring before anything is parsed: ``.codex/hooks.json`` must be
        byte-identical to what the current generator writes (``sync._codex_hooks_text``), or this
        check stops. Missing, unreadable, invalid JSON, a non-object, an unknown event and plain
        staleness all end there — no host call, and no parse of the file (TASKS.md C70: "no call
        after missing/invalid/stale wiring"). Each of them is already one aggregate
        ``pointers.generated-freshness`` error from :meth:`check_generated_pointers`, which runs
        earlier in :meth:`run`; this check adds no second finding for it. Only then is the
        expected population derived, from text the generator produced, so its shape is the
        generator's by construction.

        An absent Codex installation is an explicit neutral skip: it is not read as "no problem".
        A resolved installation this bounded query cannot get a clean answer from is a warning and
        a strict failure, never a delivery claim either way. This check neither parses host config
        nor writes anything; remediation is named as `/hooks` only. It has no off switch: akmon's
        own self-CI, whose throwaway fixtures never go through `/hooks`, hides the binary from
        ``PATH`` instead (``meta/self_ci.py::path_without``) and so lands on the same neutral skip
        a consumer without Codex gets.
        """
        try:
            text = (self.root / ".codex" / "hooks.json").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return
        if text != sync_tool._codex_hooks_text(self.root, self.sync_data):
            return
        expected = expected_codex_hooks(json.loads(text))
        if not expected:
            return
        command = codex_hooks_list_command()
        if shutil.which(command[0]) is None:
            self.ok(
                "codex.host-trust",
                f"{command[0]} is not installed; Codex host-trust delivery is not verified",
                target=".codex/hooks.json",
                fix="Install codex to verify hook delivery, or ignore if this project does not run it.",
            )
            return
        try:
            entries = query_hooks_list(command, self.root, runner=self._codex_hooks_runner)
        except CodexProtocolError as exc:
            self.warn(
                "codex.host-trust",
                f"codex app-server hooks/list could not be inspected: {exc}",
                target="codex app-server hooks/list",
                fix="Run `codex app-server` manually to diagnose, then re-run verify.",
            )
            return
        problems = hook_trust_problems(expected, entries)
        if not problems:
            self.ok(
                "codex.host-trust",
                "every generated Codex hook entry is discovered, enabled, and trusted",
                target=".codex/hooks.json",
                fix="Keep hook trust current via `/hooks` after every `akmon sync`.",
            )
            return
        summary = "; ".join(f"{problem} ({len(commands)})" for problem, commands in sorted(problems.items()))
        self.warn(
            "codex.host-trust",
            f"Codex hook delivery is incomplete: {summary}",
            target=".codex/hooks.json",
            fix="Open `/hooks` in Codex and re-approve the affected generated entries.",
        )

    def check_model_routing(self) -> None:
        """The routing registry and tools must ship with akmon and parse cleanly.

        Freshness of the per-user local config is the SessionStart hook's job (it injects
        the re-init instruction); verify only guards the committed contract surface.
        """
        for relative in self.data["routing_shipped_paths"]:
            self.check_standard_path(relative)
        registry_path = self.standard_root / "tools" / "model_routing" / "registry.json"
        registry: object = None
        if registry_path.is_file():
            try:
                registry = sync_tool._read_json(registry_path)
                self.ok(
                    "routing.registry-parse",
                    "model-routing registry parses",
                    target=self._display_path(registry_path),
                    fix="Keep the model-routing registry valid JSON.",
                )
                self._check_model_routing_registry(registry)
            except ValueError as exc:
                self.error(
                    "routing.registry-parse",
                    str(exc),
                    target=self._display_path(registry_path),
                    fix="Repair the model-routing registry so it parses as JSON.",
                )
        overlay = self.root / self.aitna / "model-routing.json"
        if overlay.is_file():
            try:
                overlay_data = sync_tool._read_json(overlay)
                self.ok(
                    "routing.overlay-parse",
                    "model-routing project overlay parses",
                    target=f"{self.aitna}/model-routing.json",
                    fix="Keep the project routing overlay valid JSON.",
                )
            except ValueError as exc:
                self.error(
                    "routing.overlay-parse",
                    str(exc),
                    target=f"{self.aitna}/model-routing.json",
                    fix="Repair the project routing overlay so it parses as JSON.",
                )
            else:
                # Outside the try: a defect in the check below must not be reported as a
                # parse failure of the file it is reading.
                self._check_overlay_second_opinion(overlay_data)
                self._check_overlay_providers(registry, overlay_data)

    def _check_overlay_second_opinion(self, overlay: object) -> None:
        """The overlay must not carry keys ADR 0024 retired: the old ladder and a vendor's `second_opinion` object.

        The overlay is deep-merged *over* the shipped registry, so a stale key does not displace the
        new ladder or the providers table — it rides alongside them, unread. The merged config then
        looks complete while meaning something the runtime no longer honours, which is why this is
        checked at the file rather than inferred from the merged result.
        """
        if not isinstance(overlay, dict):
            return
        retired = self.data["routing_retired_second_opinion_keys"]
        policy = overlay.get("second_opinion_policy")
        if isinstance(policy, dict):
            self._refuse_retired(policy, retired["policy"], "second_opinion_policy")
        for name, spec in overlay.items():
            if isinstance(spec, dict):
                self._refuse_retired(spec, retired["vendor"], name)

    def _refuse_retired(self, block: dict, keys: Sequence[str], name: str) -> None:
        """One error naming the overlay block and each retired key it still carries."""
        found = [key for key in keys if key in block]
        if found:
            self.error(
                "routing.second-opinion",
                f"project overlay {name} carries the retired key(s) {', '.join(found)}",
                target=f"{self.aitna}/model-routing.json#{name}",
                fix="Delete only the listed keys from this hand-owned overlay and leave the rest as it is; "
                "declare a providers row or replace second_opinion_policy.ladder to change the second opinion, "
                "then re-run the routing initializer.",
            )

    def _row_problems(
        self, provider: str, row: object, vocabulary: Sequence[str] | None, *, pinned: bool, shipped: bool = False
    ) -> list[str]:
        """What stops one provider row from running, beyond the shipped required keys (ADR 0024/D01, D12).

        Shared by the shipped table and an overlay's rows: the family key present and, when the
        vocabulary is known, in it (a row's ``model_families`` values too); a declared ``argv`` a
        non-empty list of strings that carries ``{model}`` once the row declares models or the
        ladder pins one; a declared ``write_fence`` a non-empty list of non-empty strings; a known
        ``prompt`` channel and ``repo`` value; and, with no ``argv``, a
        command akmon ships for the carrier (an overlay's rows only: the shipped table is the command
        map's own subject). ``pinned`` says the merged ladder pins a model on it.
        """
        if not isinstance(row, dict):
            return ["the row must be an object"]
        problems = _family_problems(row, vocabulary)
        problems += _alias_problems(row, self.data["routing_catalog_formats"], self.data["routing_default_model_token"])
        problems += _effort_problems(row)
        problems += _write_fence_problems(row)
        problems += _env_table_problems(row, ("env_names", "env_prefixes"))
        if "argv" in row:
            problems += _argv_problems(row, pinned=pinned)
        elif not shipped and provider not in harness_commands():
            problems.append("carries no argv and akmon ships no command for it")
        for key, allowed in (
            ("prompt", self.data["routing_prompt_channels"]),
            ("repo", self.data["routing_repo_values"]),
        ):
            if key in row and row[key] not in allowed:
                problems.append(f"{key} must be one of: {', '.join(allowed)}")
        return problems

    def _check_overlay_providers(self, shipped: object, overlay: object) -> None:
        """The registry the project overlay produces must hold together: its rows, its ladder, its vocabulary.

        Checked on the merged result because the overlay is deep-merged over the shipped registry
        (a ladder is replaced whole, a row or the vocabulary merges by key) and a defect shows only
        there. Only the project overlay is read: the developer-local one is gitignored and absent in
        CI, so verify must not depend on it. Each finding quotes the overlay file.
        """
        if not isinstance(shipped, dict) or not isinstance(overlay, dict):
            return
        file = f"{self.aitna}/model-routing.json"
        merged = _merge_overlay(shipped, overlay)
        own_policy = overlay.get("second_opinion_policy")
        own_policy = own_policy if isinstance(own_policy, dict) else {}
        policy = merged.get("second_opinion_policy")
        policy = policy if isinstance(policy, dict) else {}
        vocabulary = _family_names(policy)
        if "families" in own_policy:
            self._check_vocabulary(vocabulary, f"project overlay {file}", f"{file}#second_opinion_policy")
        if "opinion_env" in overlay:
            self._check_opinion_env(merged, f"project overlay {file}", f"{file}#opinion_env")
        rows = merged.get("providers")
        rows = rows if isinstance(rows, dict) else {}
        ladder = policy.get("ladder")
        entries = ladder if isinstance(ladder, list) else []
        pinned = {split_opinion_entry(str(entry))[0] for entry in entries if ":" in str(entry)}
        own_rows = overlay.get("providers")
        for provider in own_rows if isinstance(own_rows, dict) else {}:
            problems = self._row_problems(provider, rows.get(provider), vocabulary or None, pinned=provider in pinned)
            self._report_row(f"project overlay {file} provider {provider}", f"{file}#providers.{provider}", problems)
        if "ladder" in own_policy:
            unknown = [entry for entry in entries if split_opinion_entry(str(entry))[0] not in rows]
            target = f"{file}#second_opinion_policy"
            if not isinstance(ladder, list) or not ladder or unknown:
                self.error(
                    "routing.second-opinion",
                    f"second_opinion_policy.ladder as merged with {file} must be a non-empty list of declared providers"
                    + (f"; undeclared: {', '.join(map(str, unknown))}" if unknown else ""),
                    target=target,
                    fix="List only carrier or carrier:model entries whose carrier is a row of the providers table, "
                    "shipped or declared in an overlay.",
                )
            else:
                self.ok(
                    "routing.second-opinion",
                    f"second-opinion ladder as merged with {file} names only declared providers",
                    target=target,
                    fix="Keep every ladder entry's carrier declared in the providers table.",
                )

    def _check_vocabulary(self, vocabulary: Sequence[str], subject: str, target: str) -> None:
        """The family vocabulary must be a non-empty object of family names (an overlay extends it by key)."""
        if vocabulary:
            self.ok(
                "routing.second-opinion",
                f"{subject} family vocabulary lists {len(vocabulary)} families",
                target=target,
                fix="Keep second_opinion_policy.families an object keyed by family name.",
            )
        else:
            self.error(
                "routing.second-opinion",
                f"{subject} second_opinion_policy.families must be a non-empty object keyed by family name",
                target=target,
                fix="Declare families as an object (an overlay adds keys; a list would replace the whole vocabulary).",
            )

    def _check_opinion_env(self, registry: Mapping[str, Any], subject: str, target: str) -> None:
        """The common environment table of the second opinion, when the registry declares one; only a break reports."""
        if "opinion_env" not in registry:
            return
        table = registry["opinion_env"]
        problems = (
            _env_table_problems(table, ("names", "prefixes")) if isinstance(table, dict) else ["it must be an object"]
        )
        if problems:
            self.error(
                "routing.second-opinion",
                f"{subject} opinion_env: {'; '.join(problems)}",
                target=target,
                fix="Keep names and prefixes objects of names to true or false.",
            )

    def _report_row(self, subject: str, target: str, problems: Sequence[str]) -> None:
        """One finding for a provider row: the problems joined, or its being configured."""
        if problems:
            self.error(
                "routing.second-opinion",
                f"{subject}: {'; '.join(problems)}",
                target=target,
                fix="Give the row a family key, an argv list (or a shipped carrier's id) and only known values.",
            )
        else:
            self.ok(
                "routing.second-opinion",
                f"{subject} is configured",
                target=target,
                fix="Keep the row's family, argv and channel values valid.",
            )

    def _check_providers(self, registry: dict) -> None:
        """The providers table: every row carries its keys, every ladder id names a row, every vendor's carrier does."""
        target = "tools/model_routing/registry.json#providers"
        rows = registry.get("providers")
        if not isinstance(rows, dict) or not rows:
            self.error(
                "routing.second-opinion",
                "model-routing registry has no providers table",
                target=target,
                fix="Add a providers object with one row per second-opinion carrier.",
            )
            return
        self._check_opinion_env(registry, "model-routing", "tools/model_routing/registry.json#opinion_env")
        policy = registry.get("second_opinion_policy")
        vocabulary = _family_names(policy) if isinstance(policy, dict) else ()
        if not vocabulary:
            self.error(
                "routing.second-opinion",
                "model-routing second_opinion_policy.families must be a non-empty object keyed by family name",
                target="tools/model_routing/registry.json#second_opinion_policy",
                fix="Declare the closed family vocabulary (claude, gpt, qwen, gemini) as an object.",
            )
        ladder_entries = policy.get("ladder") if isinstance(policy, dict) else None
        ladder_entries = ladder_entries if isinstance(ladder_entries, list) else []
        ladder_pins = {split_opinion_entry(str(entry))[0] for entry in ladder_entries if ":" in str(entry)}
        for provider, row in rows.items():
            missing = [
                key for key in self.data["routing_provider_keys"] if not isinstance(row, dict) or not row.get(key)
            ]
            if isinstance(row, dict) and "family" not in row:
                missing.append("family")
            if missing:
                self.error(
                    "routing.second-opinion",
                    f"model-routing provider {provider} missing: {', '.join(missing)}",
                    target=target,
                    fix="Fill in the listed keys for this provider; family is null for a multi-family carrier.",
                )
                continue
            problems = self._row_problems(
                provider, row, vocabulary or None, pinned=provider in ladder_pins, shipped=True
            )
            if problems:
                self.error(
                    "routing.second-opinion",
                    f"model-routing provider {provider}: {'; '.join(problems)}",
                    target=target,
                    fix="Name a family from second_opinion_policy.families, or extend the vocabulary there.",
                )
            else:
                self.ok(
                    "routing.second-opinion",
                    f"model-routing provider {provider} is configured",
                    target=target,
                    fix="Keep operation, model_flag, family and report_dir set for this provider.",
                )
        ladder = policy.get("ladder") if isinstance(policy, dict) else None
        unknown = [entry for entry in ladder or [] if split_opinion_entry(str(entry))[0] not in rows]
        if not ladder or unknown:
            self.error(
                "routing.second-opinion",
                "model-routing second_opinion_policy.ladder must be a non-empty list of declared providers"
                + (f"; undeclared: {', '.join(map(str, unknown))}" if unknown else ""),
                target="tools/model_routing/registry.json#second_opinion_policy",
                fix="List only carrier or carrier:model entries whose carrier is a row of the providers table.",
            )
        else:
            self.ok(
                "routing.second-opinion",
                "model-routing second-opinion ladder names only declared providers",
                target="tools/model_routing/registry.json#second_opinion_policy",
                fix="Keep every ladder entry's carrier declared in the providers table.",
            )

    def _check_model_routing_registry(self, registry: dict) -> None:
        for vendor in self.data["routing_vendors"]:
            spec = registry.get(vendor)
            if not isinstance(spec, dict):
                self.error(
                    "routing.vendor-present",
                    f"model-routing registry is missing vendor {vendor!r}",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix=f"Add the {vendor} object to the model-routing registry.",
                )
                continue
            policy = spec.get("selection_policy")
            if (
                isinstance(policy, dict)
                and policy.get("reasoner") in _reasoner_policy_values(self.data)
                and policy.get("worker") == "lowest"
            ):
                self.ok(
                    "routing.selection-policy",
                    f"model-routing {vendor} semantic selection policy exists",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Keep the semantic selection policy on this vendor.",
                )
            else:
                self.error(
                    "routing.selection-policy",
                    f"model-routing {vendor} needs semantic selection_policy with "
                    f"worker=lowest and reasoner {' or '.join(_reasoner_policy_values(self.data))}",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix=(
                        "Set this vendor's selection_policy to worker=lowest and reasoner "
                        f"{' or '.join(_reasoner_policy_values(self.data))}."
                    ),
                )
            fallback = spec.get("semantic_fallback")
            fallback_keys = self.data["routing_semantic_fallback_keys"]
            if isinstance(fallback, dict) and all(fallback.get(key) for key in fallback_keys):
                self.ok(
                    "routing.semantic-fallback",
                    f"model-routing {vendor} semantic fallback exists",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Keep a model named for every tier in this vendor's semantic_fallback.",
                )
            else:
                self.error(
                    "routing.semantic-fallback",
                    f"model-routing {vendor} semantic_fallback must name worker/mid/reasoner/orchestrator",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Name a model for each of worker, mid, reasoner and orchestrator in semantic_fallback.",
                )
            ladder_problem = _ladder_problem(spec)
            if ladder_problem is not None:
                self.error(
                    "routing.ladder",
                    f"model-routing {vendor} {ladder_problem}",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Make harness_rungs a non-empty list of unique aliases, weakest first, and "
                    "auditor_only_rungs a list of aliases that are not among them.",
                )
            elif spec.get("harness_rungs") is not None or spec.get("auditor_only_rungs") is not None:
                self.ok(
                    "routing.ladder",
                    f"model-routing {vendor} harness ladder is well-formed",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Keep harness_rungs ordered weakest to strongest and auditor_only_rungs disjoint from it.",
                )
            if spec.get("carrier") in (registry.get("providers") or {}):
                self.ok(
                    "routing.second-opinion",
                    f"model-routing {vendor} carrier names a declared provider",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Keep carrier set to this vendor's row in the providers table.",
                )
            else:
                self.error(
                    "routing.second-opinion",
                    f"model-routing {vendor} carrier must name a row of the providers table",
                    target=f"tools/model_routing/registry.json#{vendor}",
                    fix="Set carrier to the id of the provider this vendor's session runs on.",
                )
        self._check_providers(registry)

    def check_gitignore(self) -> None:
        """Check that .gitignore carries the akmon env-secret ignore pattern."""
        path = self.root / ".gitignore"
        if not path.is_file():
            self.warn(
                "gitignore.env-secrets",
                ".gitignore is missing",
                target=".gitignore",
                fix="Add a .gitignore ignoring '*.env' while keeping '!*.env.example'.",
            )
            return
        text = path.read_text(encoding="utf-8")
        patterns = self.data["gitignore_patterns"]
        if patterns["env_secret"] in text and patterns["env_example_keep"] in text:
            self.ok(
                "gitignore.env-secrets",
                ".gitignore has the akmon env secret pattern",
                target=".gitignore",
                fix="Keep the '*.env' and '!*.env.example' patterns in .gitignore.",
            )
        else:
            self.warn(
                "gitignore.env-secrets",
                ".gitignore should include '*.env' and '!*.env.example'",
                target=".gitignore",
                fix="Add '*.env' and '!*.env.example' to .gitignore.",
            )

    def check_local_layer(self) -> None:
        """Warn about the pre-0028 ``local/`` folder, and about a dotted layer folder the ignore list misses.

        Both are silent while the folder is absent, so a project that has none is untouched
        (ADR 0028 D01). akmon never moves ``local/`` itself: the warning names the move.
        """
        folders = {
            "legacy": legacy_local_root(self.root),
            "local": local_root(self.root),
            "ergon": ergon_root(self.root),
        }
        # A linked worktree keeps its ergons in the main checkout, outside this root: that folder is
        # named by its full path and left to the main checkout's own ignore list.
        names = {key: _root_relative(folder, self.root) for key, folder in folders.items()}
        if folders["legacy"].is_dir():
            self.warn(
                "layout.local-legacy",
                jsondata.fill(self.data["local_layer_legacy"], names),
                target=names["legacy"],
                fix=jsondata.fill(self.data["local_layer_legacy_fix"], names),
            )
        gitignore = self.root / ".gitignore"
        text = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
        for key in ("local", "ergon"):
            inside_root = folders[key].is_relative_to(self.root)
            if inside_root and folders[key].is_dir() and not _gitignore_covers(text, names[key]):
                self.warn(
                    "gitignore.local-layer",
                    jsondata.fill(self.data["local_layer_unignored"], {"path": names[key]}),
                    target=".gitignore",
                    fix=jsondata.fill(self.data["local_layer_unignored_fix"], {"path": names[key]}),
                )

    def check_akmon_gitignore(self) -> None:
        """Warn when the akmon submodule has no .gitignore ignoring __pycache__.

        The bin/ and tools/ Python is run in-tree, so without this a release commit cut from
        the submodule sweeps in __pycache__/ noise (surfaced as a manual finding during the
        v0.1.0 cut). A missing akmon .gitignore is a warning, not an error — akmon may
        be vendored read-only — but a present one should ignore the bytecode caches.
        """
        akmon = self.root / self.akmon
        if not akmon.is_dir():
            return
        path = akmon / ".gitignore"
        if not path.is_file():
            self.warn(
                "gitignore.akmon-pycache",
                f"{self.akmon}/.gitignore is missing; add one ignoring __pycache__/",
                target=f"{self.akmon}/.gitignore",
                fix=f"Add {self.akmon}/.gitignore ignoring __pycache__/.",
            )
            return
        if self.data["gitignore_patterns"]["pycache"] in path.read_text(encoding="utf-8"):
            self.ok(
                "gitignore.akmon-pycache",
                "akmon .gitignore ignores __pycache__",
                target=f"{self.akmon}/.gitignore",
                fix="Keep __pycache__/ ignored in the akmon .gitignore.",
            )
        else:
            self.warn(
                "gitignore.akmon-pycache",
                f"{self.akmon}/.gitignore should ignore __pycache__/",
                target=f"{self.akmon}/.gitignore",
                fix=f"Add __pycache__/ to {self.akmon}/.gitignore.",
            )

    def check_vendored_leftovers(self) -> None:
        """Warn about each top-level entry of a ``vendored`` mount that the carrier does not ship.

        A re-run of ``init --mode vendored`` replaces the standard's members and touches nothing
        else, so a member a later carrier dropped — ``meta/`` before C118 — stays in the mount.
        akmon deletes nothing in the consumer's tree; the owner removes it (ADR 0009, C118
        amendment). Only ``vendored`` is a copy: a submodule or subtree mount is the git tree and
        carries ``meta/`` on purpose, and package mode mounts nothing. The members are
        ``verify.json::vendored_tree_members``, pinned equal to ``init.json::tree_members`` (that
        file is not in the mount), plus the files ``init`` itself writes there. A Node record's copy also
        carries ``vendored_node_members`` — the CLI data and the ``package.json`` its CLI reads its version
        from (C129); ``main`` refuses such a record before any check, so this branch serves the
        JavaScript twin's shape for a caller that builds the verifier directly.
        """
        if sync_tool.read_mount_mode(self.root) != "vendored":
            return
        mount = self.root / self.akmon
        if not mount.is_dir():
            return
        shipped = {*self.data["vendored_tree_members"], *self.data["vendored_mount_own_files"]}
        if recorded_ecosystem(self.root) == "node":
            shipped.update(self.data["vendored_node_members"])
        for entry in sorted(path.name for path in mount.iterdir()):
            if entry in shipped:
                continue
            path = f"{self.akmon}/{entry}"
            self.warn(
                "layout.vendored-leftover",
                jsondata.fill(self.data["vendored_leftover"], {"path": path}),
                target=path,
                fix=jsondata.fill(self.data["vendored_leftover_fix"], {"path": path}),
            )

    def check_ci(self) -> None:
        """Check that a GitHub Actions workflow runs akmon's sync and verify commands."""
        workflow_dir = self.root / ".github" / "workflows"
        workflows = sorted(workflow_dir.glob("*.yml")) + sorted(workflow_dir.glob("*.yaml"))
        if not workflows:
            self.warn(
                "ci.akmon-checks",
                "no GitHub Actions workflows found",
                target=".github/workflows",
                fix="Add a workflow running the akmon sync and verify checks.",
            )
            return
        workflow_text = "\n".join(path.read_text(encoding="utf-8") for path in workflows)
        # Pinned package-mode contract: the CLI, not a path into a mount that doesn't
        # exist (ADR 0009 §4). Substring match so `uv run akmon sync --check` etc. pass.
        variant = "package" if sync_tool.is_package_mode(self.root) else "mounted"
        required = tuple(
            jsondata.fill(command, {"akmon": self.akmon}) for command in self.data["ci_required_commands"][variant]
        )
        missing = [command for command in required if command not in workflow_text]
        if missing:
            self.warn(
                "ci.akmon-checks",
                f"CI should run: {', '.join(missing)}",
                target=".github/workflows",
                fix="Add the listed akmon commands to a CI workflow step.",
            )
        elif unreachable := self._ci_unreachable_source(workflows, required):
            workflow, path = unreachable
            self.warn(
                "ci.akmon-checks",
                jsondata.fill(self.data["ci_outside_source"], {"workflow": workflow, "path": path}),
                target=workflow,
                fix=self.data["ci_outside_source_fix"],
            )
        else:
            self.ok(
                "ci.akmon-checks",
                "CI checks akmon generated pointers and verify",
                target=".github/workflows",
                fix="Keep the akmon sync and verify commands in CI.",
            )

    def _ci_unreachable_source(self, workflows: Sequence[Path], commands: Sequence[str]) -> tuple[str, str] | None:
        """The first workflow that runs akmon from a path no checkout has, with that path; else ``None``.

        Package mode only: a mounted record's CI runs the mount. A workflow that names one of
        ``ci_source_overrides`` outside a comment gets akmon another way — uv told to skip the
        local source, or the akmon repository fetched by the job — and is not reported. That is a
        text match: whether the override works is for the CI run itself to show.
        """
        if not sync_tool.is_package_mode(self.root):
            return None
        path = sync_tool.outside_source_path(self.root)
        if path is None:
            return None
        for workflow in workflows:
            lines = workflow.read_text(encoding="utf-8").splitlines()
            text = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
            runs_akmon = any(command in text for command in commands)
            if runs_akmon and not any(override in text for override in self.data["ci_source_overrides"]):
                return workflow.relative_to(self.root).as_posix(), path
        return None

    def check_changelog(self) -> None:
        """Warn when akmon's CHANGELOG.md exists without an `Unreleased` section.

        Keeps the "consumer-visible change ⇒ changelog entry" discipline mechanical rather than
        trust-based (ADR 0001 §9). A missing CHANGELOG.md is not an error here — only a present
        one that has nowhere to record pending changes.
        """
        if sync_tool.is_package_mode(self.root):
            # Standard-internal discipline concern (the standard's own changelog, not this
            # consumer's integration surface) — not meaningful to re-check per consumer.
            self.ok(
                "changelog.package-mode",
                self.data["changelog_package_mode"],
                fix=self.data["changelog_package_mode_fix"],
            )
            return
        path = self.root / self.akmon / "CHANGELOG.md"
        if not path.is_file():
            return
        text = path.read_text(encoding="utf-8")
        if re.search(r"^##\s+Unreleased\b", text, re.MULTILINE | re.IGNORECASE | re.ASCII):
            self.ok(
                "changelog.unreleased",
                "CHANGELOG.md has an Unreleased section",
                target=f"{self.akmon}/CHANGELOG.md",
                fix="Keep an `## Unreleased` heading for pending changes.",
            )
        else:
            self.warn(
                "changelog.unreleased",
                "CHANGELOG.md has no `## Unreleased` section; add one for pending changes",
                target=f"{self.akmon}/CHANGELOG.md",
                fix="Add an `## Unreleased` heading above the latest release.",
            )

    def check_package_pin(self) -> None:
        """In mount mode ``package``, the consumer's manifest must pin akmon in a **dev** group.

        Package mode mounts no tree, so that declaration *is* the pin (ADR 0009 §4): without it
        `uv run akmon ...` cannot resolve and the CI commands this same file checks for cannot
        run at all — the project looks attached and nothing works. The class is locked too: a
        runtime dependency (or an extra, which ships with the distribution) pushes dev tooling
        onto the consumer's own users, so it is an error rather than a warning.

        Only checked when a ``pyproject.toml`` exists: a non-Python consumer has no manifest to
        pin in and stays a design open point (docs/design/packaging/README.md §Open points), not a finding.
        """
        if not sync_tool.is_package_mode(self.root):
            return
        if not (self.root / "pyproject.toml").is_file():
            return
        status = sync_tool.package_pin_status(self.root)
        if status == "runtime":
            self.error(
                "package.dev-pin",
                "pyproject.toml pins akmon as a runtime dependency (or an extra); it is dev "
                "tooling and belongs in a dev group (ADR 0009 §4)",
                target="pyproject.toml",
                fix="Move the akmon requirement into a dev dependency group.",
            )
        elif status == "unreadable":
            self.warn(
                "package.dev-pin",
                "package mode: pyproject.toml is not valid TOML — no akmon pin can be read from it, "
                "and uv cannot resolve `akmon` from it either",
                target="pyproject.toml",
                fix="Fix the TOML syntax in pyproject.toml; akmon stays pinned in a dev dependency group.",
            )
        elif status == "none":
            self.warn(
                "package.dev-pin",
                "package mode: pyproject.toml does not pin akmon in a dev group — "
                "`akmon` cannot resolve here, so the CI checks above cannot run",
                target="pyproject.toml",
                fix="Pin akmon in a dev dependency group so the akmon command resolves.",
            )
        else:
            self.ok(
                "package.dev-pin",
                "pyproject.toml pins akmon in a dev group",
                target="pyproject.toml",
                fix="Keep akmon pinned in a dev dependency group.",
            )

    def check_attach_record(self) -> None:
        """Validate the `_aitna/.akmon.toml` integration record *of a consuming project*.

        It is the "where the project is" anchor that BOOTSTRAP §E diffs against akmon's
        CHANGELOG to compute which Breaking/migration entries a realign still needs to verify.
        The agent writes it on attach/realign (sync.py is stdlib-only and cannot run `git describe`).

        It is a **consumer** artifact, so this check applies when akmon is mounted as a
        submodule (`<dev root>/akmon/` present) *or* the record itself exists (package
        mode has no mount at all, ADR 0009 §4 — `.akmon.toml` is the only trace a
        package-mode consumer leaves) — verify run against the akmon repo itself (no mount,
        no record) skips it. Even on a consumer, a *missing* record is a non-gating note (the
        project may predate this contract; the fix is a realign), so it never fails
        `--strict`; only a *present but malformed* record — missing required top-level keys,
        or carrying a blank/non-string ``akmon_version`` or ``last_realign`` — is an error. A
        record that is *well-formed but behind* is an error too, and for its own reason: see
        :meth:`_check_realign_freshness`.

        The standard running itself (:func:`sync.is_self_hosted`, C207) is no consumer: its record
        declares its own gates (``[test]``, ``[check]``), has attached to nothing and has no pin
        to realign to, so the attach keys are not asked of it (A49).
        """
        if sync_tool.is_self_hosted(self.root):
            return
        name = f"{self.aitna}/.akmon.toml"
        path = self.root / self.aitna / ".akmon.toml"
        if not (self.root / self.akmon).is_dir() and not path.is_file():
            return  # akmon repo itself, or not a akmon consumer — no integration record expected
        if not path.is_file():
            self.ok(
                "attach.record",
                f"{name} not present (optional; a realign writes it so future "
                "bumps can diff the CHANGELOG — BOOTSTRAP §E)",
                target=name,
                fix=f"Run a realign when you next bump akmon so {name} is written.",
            )
            return
        fields = sync_tool.read_akmon_toml(path)
        required = self.data["record_required_keys"]
        missing = [key for key in required if not fields.get(key)]
        if missing:
            self.error(
                "attach.record",
                f"{name} is missing required key(s): {', '.join(missing)}",
                target=name,
                fix=f"Add the listed keys to {name} by re-running a realign.",
            )
        elif invalid_versions := [
            key
            for key in ("akmon_version", "last_realign")
            if not isinstance(fields[key], str) or not fields[key].strip()
        ]:
            self.error(
                "attach.record",
                f"{name} has invalid version key(s): {', '.join(invalid_versions)}; expected non-empty strings",
                target=name,
                fix=f"Repair the listed keys in {name} by re-running a realign.",
            )
        else:
            self.ok(
                "attach.record",
                f"{name} records akmon version {fields['akmon_version']}",
                target=name,
                fix=f"Refresh {name} on every akmon bump.",
            )
            self._check_realign_freshness(name, fields)

    def _check_realign_freshness(self, name: str, fields: dict) -> None:
        """The recorded realign must name the version the record says the project sits on.

        `sync` is not a realign. In mode `package` it stamps `akmon_version` with the installed
        version on every run (`sync.py::_package_mode_akmon_toml`), so that key records the
        *pin* — not evidence that the project was aligned to it. `sync` owns the generated
        pointers, vendor wiring and imported guardrails. `init` runs that sync, reinitializes
        the model-routing binding, and advances `last_realign` only after those stages and the
        package-pin completeness gate succeed. Existing AGENTS.md and CI text remain hand-owned.
        A pin ahead of the last realign is therefore a project running new hooks against an old
        alignment, and until now it was silent — `sync` moved one key past the other and reported
        success.

        This owns one half of the fact. The other half — a pin the project has not even synced
        to — belongs to `sync --check`, which plans this same file and reports the drift
        (`sync.py::_planned_files`); duplicating it here would put two owners on one comparison.

        Both spellings are normalized first (`common/versions.py::split_version`, C54): a
        mounted record carries `git describe` output and a package-mode record carries the
        installed PEP 440 version, so a raw equality would fire on the mounted spelling alone.
        Dropping the `git describe` distance is deliberate — a mount that sits N commits past
        the tag it was realigned against is a different fact with its own notice
        (`cli.py::_skew_notice`), not a missing realign.
        """
        recorded, realigned = fields["akmon_version"], fields["last_realign"]
        if split_version(recorded)[0] == split_version(realigned)[0]:
            self.ok(
                "attach.realign",
                f"{name} was realigned at {realigned}, the version it records",
                target=name,
                fix="Run `akmon init` after every bump so the realign follows the pin.",
            )
            return
        self.error(
            "attach.realign",
            f"{name} records akmon {recorded} but was last realigned at {realigned} — "
            "the pin moved and the project was never realigned to it",
            target=name,
            fix="Run `akmon init` to realign, then `akmon sync` and `akmon verify --strict`.",
        )

    def run(self) -> None:
        """Run every check in order, accumulating findings."""
        self.check_basic_layout()
        self.check_use_surface_isolation()
        self.check_agents_md()
        self.check_profile_imports()
        self.check_cross_agent_contract()
        self.check_agent_charters()
        self.check_memory()
        self.check_tasks()
        self.check_skills()
        self.check_generated_pointers()
        self.check_hooks()
        self.check_hook_launcher()
        self.check_codex_host_trust()
        self.check_model_routing()
        self.check_gitignore()
        self.check_local_layer()
        self.check_akmon_gitignore()
        self.check_vendored_leftovers()
        self.check_ci()
        self.check_changelog()
        self.check_package_pin()
        self.check_attach_record()
        self.check_check_config()
        self.check_ruff_without_python()
        self.check_python_mount_without_python()
        self.check_ignored_environment()

    def check_ignored_environment(self) -> None:
        """Warn while the retired ``AITNA_ROOT`` variable is set: it no longer decides anything (ADR 0022 D09).

        The value comes from the entry point, not from here: nothing below ``main`` reads the environment.
        """
        if self.aitna_root_env is None:
            return
        self.warn(
            "environment.aitna-root-ignored",
            jsondata.fill(self.data["aitna_root_ignored"], {"value": self.aitna_root_env, "aitna": self.aitna}),
            target="AITNA_ROOT",
            fix=self.data["aitna_root_ignored_fix"],
        )

    def check_check_config(self) -> None:
        """The ``[check]`` table of the integration record — validated here, run by ``akmon check``.

        ADR 0014 §4. Only the table, never the checks themselves: running the project's linter is
        ``akmon check``'s job, and keeping it out of ``verify`` is what lets a bump leave CI green
        on code the bump did not touch. A malformed entry is different — it silently stops a check
        from running, and that is integration health.
        """
        try:
            table = read_akmon_toml_strict(sync_tool.aitna_root(self.root) / ".akmon.toml").get("check")
        except RecordError as exc:
            self.error("check.config", str(exc), target=config_target(), fix=repair_record_verify_fix())
            return
        if table is None:
            return
        checks, problems = read_checks(table)
        for problem in problems:
            self.error("check.config", problem, target=config_target(), fix=correct_entry_fix())
        # An empty table is what `init --checks none` records (C123): no finding, as for no table.
        if checks and not problems:
            message, fix = check_table_ok()
            self.ok(
                "check.config",
                jsondata.fill(message, {"count": len(checks)}),
                target=config_target(),
                fix=fix,
            )

    def check_ruff_without_python(self) -> None:
        """Warn when the ``ruff.toml`` ``akmon init`` writes sits in a Node project with no Python.

        C129: an init that found no linter set ruff up even where ``package.json`` is the only
        manifest. The file is matched byte for byte against the template, for either mode's
        rules path, so a ruff configuration the owner has edited or written is never named.
        """
        path = self.root / "ruff.toml"
        if not path.is_file() or not (self.root / "package.json").is_file():
            return
        if sync_tool.has_python(self.root, self.sync_data, self.aitna):
            return
        markers = ", ".join(self.sync_data["python_markers"]["files"])
        template = self.sync_data["ruff_toml_template"]
        written = {
            jsondata.fill(template, {"rules_path": f"{self.aitna}/{mount}/profiles/ruff.toml"}).encode("utf-8")
            for mount in (".akmon", "akmon")
        }
        try:
            content = path.read_bytes()
        except OSError:
            return
        if content in written:
            self.warn(
                "check.ruff-without-python",
                jsondata.fill(self.data["ruff_without_python"], {"markers": markers}),
                target="ruff.toml",
                fix=jsondata.fill(self.data["ruff_without_python_fix"], {"record": f"{self.aitna}/.akmon.toml"}),
            )

    def check_python_mount_without_python(self) -> None:
        """Warn when a mount runs on the Python implementation in a project with no Python (C129).

        ADR 0020 D02 as amended by C129: a mounted record that names ``ecosystem = "node"`` runs the
        JavaScript implementation from the mount and needs no Python. A record that names
        ``python``, or no ecosystem, keeps this implementation — so in a repository whose only
        manifest is ``package.json`` every machine that runs the hooks and checks still needs
        Python. The record decides; this only names the switch. The JavaScript verify serves no
        Python record, so this finding is this file's alone.
        """
        if sync_tool.is_package_mode(self.root) or not (self.root / self.akmon).is_dir():
            return
        if not (self.root / "package.json").is_file() or sync_tool.has_python(self.root, self.sync_data, self.aitna):
            return
        markers = ", ".join(self.sync_data["python_markers"]["files"])
        record = f"{self.aitna}/.akmon.toml"
        self.warn(
            "attach.mount-ecosystem",
            jsondata.fill(
                self.data["python_mount_without_python"],
                {"akmon": self.akmon, "record": record, "markers": markers},
            ),
            target=record,
            fix=jsondata.fill(self.data["python_mount_without_python_fix"], {"command": self._node_switch_command()}),
        )

    def _node_switch_command(self) -> str:
        """The switch to the JavaScript implementation (``init.json``'s twin, ``_init.node_switch_command``).

        The mount's own ``cli.mjs`` for a submodule or a subtree; for a vendored copy, which a Python
        attach made without the data that CLI reads, ``npx`` at the release ``switch_tag`` names: the
        newer of the record's and the installed package's, ``main`` for a version that is not one.
        """
        switch = self.data["python_mount_switch"]
        if sync_tool.read_mount_mode(self.root) != "vendored":
            return jsondata.fill(switch["mounted"], {"akmon": self.akmon})
        recorded = sync_tool.read_akmon_toml(self.root / self.aitna / ".akmon.toml").get("akmon_version")
        tag = switch_tag(recorded if isinstance(recorded, str) else None, sync_tool._installed_akmon_version())
        return jsondata.fill(switch["vendored"], {"tag": tag})


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, run every check against the project, and print findings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, help="Project root. Defaults to cwd or a parent with AGENTS.md.")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures.")
    parser.add_argument("--quiet", action="store_true", help="Only print warnings and errors.")
    args = parser.parse_args(argv)

    root, root_notice = resolve_project_root(args.project_root)
    if root_notice:
        print(root_notice, file=sys.stderr)
    # A record another implementation wrote (C105): this file's checks read the Python carrier
    # (the launcher, the pyproject pin), so a report on it would be wrong rather than partial.
    ecosystem = recorded_ecosystem(root)
    if ecosystem != "python":
        text = read_verify_data()["python_refuses_ecosystem"]
        cli = sync_tool.node_cli(root, sync_tool.read_sync_data())
        print(jsondata.fill(text, {"value": line_safe(ecosystem), "cli": cli}), file=sys.stderr)
        return 2
    verify = Verifier(root, aitna_root_env=os.environ.get("AITNA_ROOT"))
    verify.run()
    print_findings(verify.findings, quiet=args.quiet)
    return exit_code(verify.findings, strict=args.strict, strict_exempt=_STRICT_EXEMPT_CODES)


if __name__ == "__main__":
    raise SystemExit(main())
