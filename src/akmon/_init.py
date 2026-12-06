"""``akmon init`` — attach the standard to a project (C37, design ``docs/design/packaging/``).

This is the mechanized half of ``BOOTSTRAP.md`` §A: mount the standard in one of the four
modes (ADR 0009 §3-4), create the ``<dev root>/`` local layout, write the integration
record, run ``sync`` and the model-routing initializer, and print the steps it deliberately
did **not** do. The judgment steps stay with the agent/owner — archetype classification and
the guardrail/profile map (``ARCHETYPES.md``), and the ``[test].runner`` pin — so ``init``
scaffolds their slots and names them as next steps rather than guessing.

Two properties the rest of the tooling already promises and this command must not break:

- **Idempotent.** A re-run realigns: it never rewrites project text it did not author. An
  existing ``AGENTS.md`` akmon block, ``TASKS.md``, memory index, or agent charter is left
  exactly as it is; ``.gitignore`` gains only the lines it lacks; ``.akmon.toml`` keys are
  upserted one by one (``sync.py::_upsert_toml_key``), preserving comments and every
  hand-written field. Changing the *mount mode* is not a realign but a migration — it moves
  every path the hand-owned block names — so it is refused unless ``--switch-mode`` says so,
  and then the edits `init` must not make are printed rather than skipped silently.
- **Never commits, and stages only what git staged for it.** ``init`` creates no commit. The
  single index write is git's own: ``git submodule add`` writes ``.gitmodules`` and the gitlink
  because that is how git implements a submodule, and `init` corrects *that* entry to the ref it
  actually checked out instead of leaving git's initial value behind. It happens only on the run
  that creates the submodule; moving an **existing** pin with ``--ref`` is a pin bump, which is
  the owner's to stage and commit (D5), so that case is left unstaged and printed as a step.
  Mode ``subtree`` is refused outright while the subtree is absent, because ``git subtree add``
  *commits*; `init` prints the command for the owner to run. Changing mount mode is refused
  while the previous mount is still on disk — removing it is a deletion `init` must not make.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from akmon import __version__, _tree, cli

MODES = ("submodule", "vendored", "subtree", "package")
ECOSYSTEMS = ("python", "node")


def _jsondata() -> ModuleType:
    """The embedded tree's ``common.jsondata`` — the one reader of the shared init data."""
    return cli._embedded_common_module(_tree.embedded_tree_root(), "jsondata")


def _data() -> Any:
    """The shared init text and tables (``init.json``, beside this module), read on the call.

    Never at import time, with no module-level cache and no swallowed ``DataFileError``: a
    data file the standard ships is a dependency, not an optional input (C102).
    """
    return _jsondata().read(Path(__file__).parent / "init.json")


def akmon_repo() -> str:
    """The standard's canonical repository URL (``init.json``)."""
    return _data()["akmon_repo"]


# ``git ls-remote`` prints one "<sha> <ref>" pair per line — a stray line with any other
# field count is not a ref listing and is skipped rather than misparsed.
_LS_REMOTE_FIELD_COUNT = 2

# The top-level members that *are* the standard tree (``init.json``, ``tree_members``)
# mirror the wheel's members in ``pyproject.toml`` (the ``force-include`` table plus the
# ``only-include`` members mapped under ``akmon/_tree/``): mode ``vendored`` copies exactly what
# mode ``package`` would ship, so a vendored mount is not a poorer flavor of the standard. None
# of them is ``meta/`` — akmon's development record ships in no build (ADR 0009, C118 amendment).
# The embedded tree resolves to the akmon repo root in a source checkout, which carries
# development-only members (``src/``, ``meta/``, ``.git/``, ``AGENTS.md``, …) that the wheel does
# not ship — an allowlist keeps both carriers producing the same mount.
# ``meta/tests/test_init.py`` asserts the data file and the pyproject member lists stay equal.


def tree_members() -> list[str]:
    """The standard tree's top-level members (``init.json``); mode ``vendored`` copies exactly these."""
    return _data()["tree_members"]


# What never enters the mount. The caches are noise; ``*.test.mjs`` is the one entry here that is
# not about noise: a mounted file sits *inside the consumer's own project root*, and both JS
# tools scan that root by default — measured, a consumer running ``node --test`` over a vendored
# mount discovered 49 tests and failed 4 of them (akmon's own suites, resolving paths against a
# tree they do not live in), and ``eslint`` reported 58 problems for files the project did not
# write. The same content under ``node_modules/akmon/js`` — mode ``package`` — reports 1 test and
# 0 problems, because both tools skip that directory (M116). Tests are dev-only material, which is
# the rule the member allowlist already applies to ``src/`` and ``tests/``; the JS tree simply
# carried its tests past it. The patterns are ``init.json``'s ``copy_ignore``, the JavaScript
# init's vendored copy reads the same list.
def _copy_ignore() -> Callable[[str, list[str]], set[str]]:
    """The ``copytree`` filter of a vendored copy (``init.json``, ``copy_ignore``)."""
    return shutil.ignore_patterns(*_data()["copy_ignore"])


def _mount_text(key: str, values: Mapping[str, str] | None = None) -> str:
    """One mount-mode message (``init.json``, ``mount_text``), filled — the JavaScript init reads the same."""
    return _jsondata().fill(_data()["mount_text"][key], values or {})


def _mount_gitignore() -> str:
    """The mounted tree's own ``.gitignore`` text (``init.json``)."""
    return _data()["mount_gitignore"]


def _tree_markers() -> tuple[str, ...]:
    """The markers a directory must carry before `init` will treat it as *this* standard's tree.

    `bin/sync.py` alone is not an identity: a vendored realign deletes and re-copies whole
    top-level members, so mistaking someone's directory for akmon destroys their work. Four
    markers spread across three top-level members is a threshold no unrelated tree crosses
    by accident, while every akmon version that has ever shipped a mount clears it.
    """
    return tuple(_data()["tree_markers"])


def _is_akmon_tree(path: Path) -> bool:
    return all((path / marker).is_file() for marker in _tree_markers())


# --------------------------------------------------------------------------------------
# small process / git helpers
# --------------------------------------------------------------------------------------


def _run(
    cmd: list[str], *, cwd: Path | None = None, capture: bool = False, timeout: int | None = None
) -> subprocess.CompletedProcess[str]:
    """Run ``cmd``; never inherit a credential prompt (an attach must not hang on one)."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        capture_output=capture,
        text=True,
        timeout=timeout,
        env=env,
        check=False,
    )


def _git_output(args: list[str], *, cwd: Path) -> str | None:
    """``git <args>`` stdout, stripped — ``None`` when git fails or is absent."""
    try:
        completed = _run(["git", *args], cwd=cwd, capture=True)
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _is_submodule(root: Path, relative: str) -> bool:
    """Whether **git** records ``relative`` as a submodule of ``root``.

    The question "is this mount a submodule?" has exactly one authority, and it is not the file
    system: a vendored copy and a subtree carry the same ``bin/sync.py`` a submodule does, so
    "the tree is there" answered it wrong in both directions — a vendored → submodule switch
    finished without ever creating a ``.gitmodules`` or a gitlink, and a submodule → vendored
    switch overwrote files *inside* the submodule. Both spellings count: the staged/committed
    gitlink (mode ``160000``) and a ``.gitmodules`` entry, since a fresh `git submodule add`
    writes both and a half-removed one may leave either.
    """
    entry = _git_output(["ls-files", "--stage", "--", relative], cwd=root)
    if entry and entry.split(maxsplit=1)[0] == "160000":
        return True
    listing = _git_output(["config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"], cwd=root)
    return any(line.split(maxsplit=1)[-1].strip() == relative for line in (listing or "").splitlines() if line.strip())


def _is_git_repo(root: Path) -> bool:
    return _git_output(["rev-parse", "--is-inside-work-tree"], cwd=root) == "true"


def _remote_reachable(repo: str, root: Path) -> bool:
    """Whether ``repo`` answers a ref listing — the capability a submodule/subtree needs."""
    try:
        completed = _run(["git", "ls-remote", "--exit-code", "--heads", repo], cwd=root, capture=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


def _version_key(tag: str) -> tuple:
    """Sort key for a ``vX.Y.Z`` tag; non-numeric parts sort last but stay ordered."""
    parts = tag.lstrip("v").split(".")
    key = [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in parts]
    return tuple(key)


def _newest_release(tags: Iterable[str]) -> str | None:
    """The newest final release tag (``vX.Y.Z``) among ``tags``; ``None`` when there is none.

    One rule for "latest" wherever ``init`` or ``update`` picks a pin: a pre-release or any other
    non-final tag never counts, because it is not the reviewed state a release tag stands for.
    """
    versions = cli._embedded_common_module(_tree.embedded_tree_root(), "versions")
    releases = [tag for tag in tags if tag.startswith("v") and versions.is_final(tag)]
    return max(releases, key=_version_key) if releases else None


def _latest_tag(repo_dir: Path) -> str | None:
    """Newest local release tag, or ``None`` when ``repo_dir`` carries none."""
    listing = _git_output(["tag", "--list", "v*"], cwd=repo_dir)
    return _newest_release(line.strip() for line in (listing or "").splitlines())


def _package_default_ref(repo: str, root: Path) -> str:
    """Newest release tag advertised by ``repo``, never one synthesized from a version.

    Read with ``git ls-remote``, so it needs git and network access to ``repo``; the failure says
    so and names ``--ref`` as the way around it.
    """
    unreachable = _mount_text("ref_unreachable", {"repo": repr(repo)})
    try:
        completed = _run(
            ["git", "ls-remote", "--tags", "--refs", repo, "refs/tags/v*"],
            cwd=root,
            capture=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise _InitError(unreachable) from exc
    if completed.returncode != 0:
        raise _InitError(unreachable)
    tags = []
    for line in completed.stdout.splitlines():
        fields = line.split()
        if len(fields) == _LS_REMOTE_FIELD_COUNT and fields[1].startswith("refs/tags/v"):
            tags.append(fields[1].removeprefix("refs/tags/"))
    newest = _newest_release(tags)
    if newest is None:
        raise _InitError(_mount_text("ref_no_release", {"repo": repr(repo)}))
    return newest


def _describe(repo_dir: Path) -> str | None:
    """``git describe --tags`` — the recorded pin spelling for a mounted mode (BOOTSTRAP §C)."""
    return _git_output(["describe", "--tags"], cwd=repo_dir)


# --------------------------------------------------------------------------------------
# paths / mode resolution
# --------------------------------------------------------------------------------------


def _effective_aitna_root(flag: str | None, root: Path) -> str:
    """The dev-layer root this run will use — ``--aitna-root``, else the one ``root`` already declares.

    Validated whichever way it arrived, by the one validator (``common/project_root.py``). A flag
    that is empty or blank states nothing, and the declaration (``.aitna-root``, else ``_aitna``)
    stands. The environment is not read: the declaration is the project's, not the shell's (ADR 0022 D09).
    """
    resolver = cli._project_root_lib()
    try:
        if flag is not None and flag.strip():
            return resolver.validated_dev_root_name(flag, root, "--aitna-root")
        return resolver.aitna_root_name(root)
    except ValueError as exc:
        raise _InitError(str(exc)) from exc


def _write_dev_root_pointer(root: Path, aitna: str) -> None:
    """Declare ``aitna`` as the dev layer in ``<root>/.aitna-root``, only when it is not the default.

    The default is declared by the file's absence (ADR 0022 D09), so a project that moves back to
    ``_aitna`` loses a pointer that named another root. Written before the mount and the sync and
    routing steps run, because every one of them reads the root through that file.
    """
    resolver = cli._project_root_lib()
    pointer = root / resolver.DEV_ROOT_FILE
    declared = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else None
    if aitna == resolver.AITNA_ROOT_DEFAULT:
        if declared not in (None, aitna):
            pointer.unlink()
            _log(f"removed {pointer.name} (the dev layer is the default, {aitna}/)")
    elif declared != aitna:
        pointer.write_text(aitna + "\n", encoding="utf-8")
        _log(f"wrote {pointer.name} ({aitna})")


def _dev_root_pointer_text(root: Path) -> str | None:
    """The text of ``<root>/.aitna-root``, or ``None`` when the project has no such file.

    Kept raw (not stripped) so that ``_restore_dev_root_pointer`` can put back exactly what was there.
    """
    pointer = root / cli._project_root_lib().DEV_ROOT_FILE
    return pointer.read_text(encoding="utf-8") if pointer.is_file() else None


def _restore_dev_root_pointer(root: Path, previous: str | None) -> None:
    """Put ``<root>/.aitna-root`` back to ``previous`` (``_dev_root_pointer_text``'s value), when it differs.

    A run that declines or refuses before it applies anything must leave the declaration it wrote early
    (``_write_dev_root_pointer``) as it found it: deleted when it was absent, its old text when it existed,
    re-created when the run removed it.
    """
    pointer = root / cli._project_root_lib().DEV_ROOT_FILE
    if _dev_root_pointer_text(root) == previous:
        return
    if previous is None:
        pointer.unlink()
    else:
        pointer.write_text(previous, encoding="utf-8")
    _log(f"left {pointer.name} as it was (nothing was applied)")


def _recorded_mount(root: Path, aitna: str) -> str | None:
    """The mount mode a previous attach recorded, or ``None`` for a first attach.

    Read by the embedded tree's ``common/record.py``, the one reader (C75). The path is built
    here rather than asked for because ``aitna`` is the dev-layer name this attach resolved.
    """
    value = _record_fields(root, aitna).get("mount")
    return value if isinstance(value, str) and value else None


def _record_fields(root: Path, aitna: str) -> dict:
    """The integration record under ``aitna`` as a dict; ``{}`` when there is none.

    Read by the embedded tree's ``common/record.py``, the one reader (C75); ``update`` asks here
    rather than naming the record's path a second time.
    """
    record = cli._embedded_common_module(_tree.embedded_tree_root(), "record")
    return record.read_akmon_toml(root / aitna / ".akmon.toml")


def _old_mount_removal(previous: str, relative: str) -> str:
    """The commands that retire a ``previous``-mode mount — printed, never run.

    Every one of them deletes tracked files (and the submodule form rewrites git's own
    bookkeeping), so they are the owner's to run and to commit (D5).
    """
    removals = _data()["old_mount_removal"]
    return _jsondata().fill(removals.get(previous, removals["vendored"]), {"relative": relative})


def _mode_switch_steps(previous: str, mode: str, aitna: str) -> list[str]:
    """What a human must do after a mount-mode migration — the parts `init` will not do.

    Switching modes moves every path the standard is reached by, and those paths live in the
    one file `init` must not rewrite: the hand-owned `AGENTS.md` akmon block. Listing the exact
    edits is the honest half of the deal; the other half is refusing to perform the switch
    silently (see `main`).
    """
    jsondata = _jsondata()
    data = _data()
    base = f"{aitna}/.akmon" if mode == "package" else f"{aitna}/akmon"
    resolution = (
        data["mode_switch_link_resolution_package"]
        if mode == "package"
        else jsondata.fill(data["mode_switch_link_resolution_mounted"], {"aitna": aitna})
    )
    steps = [
        jsondata.fill(
            data["mode_switch_step"],
            {"previous": previous, "mode": mode, "base": base, "link_resolution": resolution},
        )
    ]
    if mode == "package":
        steps.append(jsondata.fill(data["mode_switch_remove_mount"], {"aitna": aitna}))
    return steps


def _default_mode(root: Path, repo: str) -> tuple[str, str]:
    """The mode to use when the caller named none, plus the reason — printed, never silent.

    (ADR 0009 §3): ``submodule`` for a git repository that can reach the akmon repo, else
    ``vendored``, which needs neither git nor a network.
    """
    if not _is_git_repo(root):
        return "vendored", "the project is not a git repository"
    if not _remote_reachable(repo, root):
        return "vendored", f"{repo} is not reachable from here"
    return "submodule", "a git repository that can reach the akmon repository"


def _tag_for_version(version: str) -> str:
    """The GitHub ref a consumer's human-facing links should point at: the release tag for a released version.

    ``main`` for a development one (no tag exists for it yet).

    "Released" is asked of ``common/versions.py``, the sole owner of that rule (C54), rather than
    answered again here: the substring heuristic this replaced missed ``.postN`` entirely and
    would have pointed a consumer at a tag that does not exist.
    """
    versions = cli._embedded_common_module(_tree.embedded_tree_root(), "versions")
    if not versions.is_final(version):
        return "main"
    return f"v{versions.split_version(version)[0]}"


# --------------------------------------------------------------------------------------
# mount modes
# --------------------------------------------------------------------------------------


@dataclass
class _Attach:
    """One ``init`` run: the project, its dev layer, the mount mode, and the steps left to a person.

    ``previous`` is the mount mode the integration record held before this run; ``next_steps``
    collects what the run reports at its end instead of doing itself.
    """

    root: Path
    aitna: str
    mode: str
    previous: str | None
    next_steps: list[str] = field(default_factory=list)

    @property
    def package_mode(self) -> bool:
        """Mode ``package`` mounts no tree: the installed package is the standard."""
        return self.mode == "package"

    @property
    def switching(self) -> bool:
        """The run changes a recorded mount mode — a migration, not a realign."""
        return bool(self.previous) and self.previous != self.mode

    @property
    def mount(self) -> Path:
        """Where a mounted mode puts the standard tree."""
        return self.root / self.aitna / "akmon"

    @property
    def rules_path(self) -> str:
        """The project-root-relative path an ``extend`` of akmon's ruff rules names."""
        return (
            f"{self.aitna}/.akmon/profiles/ruff.toml" if self.package_mode else f"{self.aitna}/akmon/profiles/ruff.toml"
        )


def _mount_submodule(attach: _Attach, repo: str, ref: str | None, log: Callable[[str], None]) -> str | None:
    """``git submodule add`` + checkout of the pinned ref. Returns the recorded version.

    "Already mounted" is decided by **git** (``_is_submodule``), not by the tree being on disk:
    a vendored copy or a subtree carries the same files, and reading either as an existing
    submodule is how a mode switch used to finish green with no ``.gitmodules`` and no gitlink.
    """
    root, mount = attach.root, attach.mount
    relative = mount.relative_to(root).as_posix()
    if not _is_git_repo(root):
        raise _InitError(_mount_text("submodule_not_git", {"root": str(root)}))
    fresh = not _is_submodule(root, relative)
    if fresh:
        if mount.exists() and any(mount.iterdir()):
            what = _mount_text("submodule_what_mounted" if _is_akmon_tree(mount) else "submodule_what_foreign")
            raise _InitError(
                _mount_text(
                    "submodule_not_recorded",
                    {"relative": relative, "what": what, "removal": _old_mount_removal("vendored", relative)},
                )
            )
        log(_mount_text("submodule_add", {"repo": repo, "relative": relative}))
        completed = _run(["git", "submodule", "add", "--name", relative, repo, relative], cwd=root)
        if completed.returncode != 0:
            raise _InitError(_mount_text("submodule_add_failed", {"code": str(completed.returncode)}))
        _run(["git", "submodule", "update", "--init", "--recursive", relative], cwd=root)
    else:
        log(_mount_text("submodule_realigning", {"relative": relative}))

    # A re-run realigns; it does not bump. Moving an existing mount to whatever tag is newest
    # would be a pin bump nobody asked for (that is `akmon update`, A23), so the
    # checkout happens only on a fresh mount or when the caller named a ref explicitly.
    pin = ref if ref else (_latest_tag(mount) if fresh else None)
    if pin:
        completed = _run(["git", "checkout", "--quiet", pin], cwd=mount)
        if completed.returncode != 0:
            raise _InitError(_mount_text("submodule_checkout_failed", {"pin": repr(pin), "relative": relative}))
        if fresh:
            # `git submodule add` just staged the gitlink at the commit it happened to clone (the
            # remote's default branch). After checking out the pin, that staged entry names a
            # *different* commit than the mount actually holds — a wrong pin sitting in the index,
            # one `git commit` away from landing, and `git status` showing the mount as `AM`.
            # Restaging corrects the entry git itself created on this very run; no path enters the
            # index that git did not put there, and the commit stays the owner's (D5).
            _run(["git", "add", "--", relative], cwd=root)
            log(_mount_text("submodule_pinned", {"relative": relative, "pin": pin}))
        else:
            # Moving an existing pin is a **bump**: a change to the consumer's committed state
            # that a human reviews. `init` checks it out so the tree matches what it records, and
            # leaves the index alone — staging it here would hand the owner a pre-made commit.
            log(_mount_text("submodule_moved", {"relative": relative, "pin": pin}))
            attach.next_steps.append(_mount_text("submodule_bump_step", {"relative": relative}))
    elif fresh:
        log(_mount_text("submodule_no_release", {"relative": relative}))
    else:
        log(_mount_text("submodule_left", {"relative": relative}))
    return _describe(mount) or pin


def _mount_subtree(attach: _Attach, repo: str, ref: str | None, log: Callable[[str], None]) -> str | None:
    """Mode ``subtree``: attach onto a subtree the **owner** added, never one ``init`` adds.

    ``git subtree add`` is the one mount command that *commits* — it writes a squash commit
    plus a merge commit into the consumer's history. Commits are the owner's (D5,
    BOOTSTRAP §A10 "does NOT commit"), so `init` refuses to run it and prints the exact
    command instead; a re-run then finds the subtree in place and does everything else.
    ``--ref`` is required in this mode because a subtree leaves no git metadata of its own:
    once merged, nothing on disk can tell `init` which ref the owner took, and the
    integration record must not invent one.
    """
    root, mount = attach.root, attach.mount
    relative = mount.relative_to(root).as_posix()
    if not _is_git_repo(root):
        raise _InitError(_mount_text("subtree_not_git", {"root": str(root)}))
    if _is_submodule(root, relative):
        raise _InitError(
            _mount_text(
                "subtree_is_submodule", {"relative": relative, "removal": _old_mount_removal("submodule", relative)}
            )
        )
    if _is_akmon_tree(mount):
        if not ref:
            raise _InitError(_mount_text("subtree_needs_ref", {"relative": relative}))
        log(_mount_text("subtree_realigning", {"relative": relative, "ref": ref}))
        return ref
    pin = ref
    if pin is None:
        listing = _git_output(["ls-remote", "--tags", "--refs", repo], cwd=root)
        tags = [line.split("refs/tags/")[-1] for line in (listing or "").splitlines() if "refs/tags/v" in line]
        pin = _newest_release(tags) or "main"
    raise _InitError(_mount_text("subtree_refusal", {"relative": relative, "repo": repo, "pin": pin, "cli": "akmon"}))


def _mount_vendored(attach: _Attach, ref: str | None, log: Callable[[str], None]) -> str:
    """Copy the embedded tree into the mount, replacing it member by member.

    The pin is the installed package's version by construction — the embedded tree *is* that
    version — so ``--ref`` is refused rather than silently ignored: honouring it would mean
    fetching a different tree over the network, which is the whole point mode ``vendored``
    exists to avoid.

    Each directory member is **replaced**, not merged: a plain ``copytree(dirs_exist_ok=True)``
    leaves behind every file a later akmon version deleted, so a realigned mount would keep
    accumulating dead hooks and tools forever. Only the members this function owns are
    touched; anything else under the mount (the ``.gitignore`` below) is left alone.
    """
    if ref:
        raise _InitError(_mount_text("vendored_ref", {"version": __version__, "ref": ref}))
    root, mount = attach.root, attach.mount
    source = _tree.embedded_tree_root()
    relative = mount.relative_to(root).as_posix()
    if _is_git_repo(root) and _is_submodule(root, relative):
        # Copying into a submodule's working tree writes files into *another repository* that
        # the consumer's index still points at by gitlink — the mount would be neither mode.
        raise _InitError(
            _mount_text(
                "vendored_into_submodule", {"relative": relative, "removal": _old_mount_removal("submodule", relative)}
            )
        )
    if mount.exists() and any(mount.iterdir()) and not _is_akmon_tree(mount):
        raise _InitError(_mount_text("vendored_foreign", {"relative": relative}))
    mount.mkdir(parents=True, exist_ok=True)
    copied = 0
    for name in tree_members():
        origin = source / name
        target = mount / name
        if not origin.exists():
            continue
        if origin.is_dir():
            if target.is_dir():
                shutil.rmtree(target)
            shutil.copytree(origin, target, ignore=_copy_ignore())
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, target)
        copied += 1
    # The wheel ships no .gitignore (it is not part of the standard's content), but a mounted
    # tree whose bin/ and tools/ run in-tree needs one or every consumer commit sweeps in
    # __pycache__ — the same finding verify.py::check_akmon_gitignore reports.
    gitignore = mount / ".gitignore"
    if not gitignore.is_file():
        gitignore.write_text(_mount_gitignore(), encoding="utf-8")
    log(_mount_text("vendored", {"count": str(copied), "relative": relative, "version": __version__}))
    return __version__


def _package_pin_status(root: Path) -> str:
    """Where the consumer's manifest pins akmon: ``"dev"``, ``"runtime"``, ``"none"``, or ``"unreadable"``.

    When ``pyproject.toml`` is not valid TOML.

    Delegates to ``bin/sync.py::package_pin_status``, which is also what ``verify.py`` gates on:
    `init` reporting one definition of "pinned" while the contract check enforced another is the
    second-owner defect, and here the two would sit one command apart in the same session. `init`
    still never edits the manifest (it cannot know every dialect) — it reports, and mode
    ``package`` exits non-zero while the answer is not ``dev`` (ADR 0009 §4).
    """
    sync_mod = cli._load_embedded_sync(_tree.embedded_tree_root())
    return sync_mod.package_pin_status(root)


# --------------------------------------------------------------------------------------
# local layout + hand-owned documents
# --------------------------------------------------------------------------------------


def _tasks_skeleton(aitna: str) -> str:
    """The consumer's backlog skeleton — in the standard's own entry grammar.

    One task is **one line**, `- <id> · <title> · <status> · <goal> · [detail](link)`, with a
    **typed** id whose letter derives the owning role (`A` architect, `C` engineer, …) — see
    the standard's `pipelines/tasks.md`. The two seed entries are the judgement steps `init`
    could not take, written in exactly that grammar: this file is the first backlog every
    consumer copies from, so a malformed seed would teach the wrong format to every project.
    Legacy `T#` ids are grandfathered history and must not be minted here.
    """
    return _jsondata().fill(_data()["tasks_skeleton"], {"aitna": aitna})


def _memory_index() -> str:
    """The dev layer's memory index seed (``init.json``)."""
    return _data()["memory_index"]


@dataclass(frozen=True)
class _Charter:
    """One default agent charter: the agent's focus, its roles in write order, and where the roles are defined.

    ``role_files`` is true when each role is a file under ``roles/`` and false when the roles are
    defined inside the agent's own definition (``agents/<agent>.md``).
    """

    focus: str
    roles: Mapping[str, str]
    role_files: bool


def _agent_definitions() -> Mapping[str, Any]:
    """The agent → roles table (``agents/agents.json`` of the embedded tree), the one owner of it.

    The session-start hook reads the same file; this init writes one charter per agent from it.
    """
    return _jsondata().read(_tree.embedded_tree_root() / "agents" / "agents.json")


def _charters() -> dict[str, _Charter]:
    """The default agent charters by agent, in write order (``agents.json``), typed where the files are read.

    The agent's and each role's focus text is ``init.json``'s; which roles an agent works in is not.
    """
    data = _data()
    return {
        agent: _Charter(
            focus=data["charters"][agent],
            roles={role: data["charter_role_focus"][role] for role in spec["roles"]},
            role_files=spec["role_files"],
        )
        for agent, spec in _agent_definitions().items()
    }


def _charter(agent: str, spec: _Charter, aitna: str, *, package_mode: bool) -> str:
    """One agent charter (``init.json``): the agent's header, its definition link and one section per role.

    ``spec`` is the agent's entry; each locate line is picked by mount mode, and a role's record is
    ``roles/<role>.md`` or, when the agent defines its roles itself, ``agents/<agent>.md``.
    """
    jsondata = _jsondata()
    data = _data()
    locate_key = "charter_locate_package" if package_mode else "charter_locate_mounted"

    def locate(path: str) -> str:
        return jsondata.fill(data[locate_key], {"aitna": aitna, "path": path})

    sections = []
    for role, focus in spec.roles.items():
        path = f"roles/{role}.md" if spec.role_files else f"agents/{agent}.md"
        sections.append(
            jsondata.fill(data["charter_role"], {"role": role, "focus": focus, "path": path, "locate": locate(path)})
        )
    return jsondata.fill(
        data["charter"],
        {
            "agent": agent,
            "focus": spec.focus,
            "locate": locate(f"agents/{agent}.md"),
            "sections": "\n".join(sections),
        },
    )


def _gitignore_lines(aitna: str) -> list[str]:
    """The ``.gitignore`` entries a consumer gains (``init.json``), in append order."""
    jsondata = _jsondata()
    return [jsondata.fill(line, {"aitna": aitna}) for line in _data()["gitignore_lines"]]


def _merge_gitignore(existing: str, wanted: list[str]) -> str:
    """``existing`` plus every wanted line it does not already carry, appended verbatim.

    Never reorders or rewrites what is there: a ``.gitignore`` is project text.
    """
    present = {line.strip() for line in existing.splitlines() if line.strip()}
    missing = [line for line in wanted if not line.strip() or line.strip() not in present]
    # Drop leading/trailing blanks and collapse a run of them left by already-present lines.
    trimmed: list[str] = []
    for line in missing:
        if not line.strip() and (not trimmed or not trimmed[-1].strip()):
            continue
        trimmed.append(line)
    while trimmed and not trimmed[-1].strip():
        trimmed.pop()
    if not [line for line in trimmed if line.strip()]:
        return existing
    prefix = existing if existing.endswith("\n") or not existing else existing + "\n"
    separator = "\n" if prefix and not prefix.endswith("\n\n") else ""
    return prefix + separator + "\n".join(trimmed) + "\n"


def _ci_workflow(aitna: str, *, package_mode: bool) -> str:
    """The contract-check workflow (``init.json``), its steps picked by mount mode."""
    jsondata = _jsondata()
    data = _data()
    steps_key = "ci_workflow_steps_package" if package_mode else "ci_workflow_steps_mounted"
    steps = jsondata.fill(data[steps_key], {"aitna": aitna})
    return jsondata.fill(data["ci_workflow"], {"steps": steps})


# --------------------------------------------------------------------------------------
# the AGENTS.md akmon block (hand-owned source text, written only when absent)
# --------------------------------------------------------------------------------------


def block_heading() -> str:
    """The block heading of a project's ``AGENTS.md`` akmon section.

    The standard tree's ``common/always_loaded.json`` is the single owner of that text (C102):
    resolved through the embedded tree so both carriers — the installed wheel's ``_tree`` and
    a source checkout — read the same data file.
    """
    tree_root = _tree.embedded_tree_root()
    return _jsondata().read(tree_root / "common" / "always_loaded.json")["block_heading"]


def _doc_link(name: str, aitna: str, ref: str, *, package_mode: bool) -> str:
    """A link to a standard document: relative to the mount when one exists.

    A GitHub link at the pinned ref in package mode (there is no tree in the repo to point at —
    ADR 0009 §4).
    """
    if package_mode:
        return f"{akmon_repo()}/blob/{ref}/{name}"
    return f"{aitna}/akmon/{name}"


@dataclass(frozen=True)
class _Classification:
    """What a fresh block says of the project: archetype and language as given, profiles found.

    ``profiles`` are the language profiles the block imports (``python.md``), one line each
    right after the imports region, under the attach's prefix.
    """

    archetype: str = "<archetype>"
    language: str = "<language>"
    profiles: tuple[str, ...] = ()


def _agents_block(aitna: str, ref: str, classification: _Classification, *, package_mode: bool) -> str:
    """The AGENTS.md akmon block (``init.json``); links and fragments computed here.

    The mode-conditional fragments (``roles_hint``, ``shared_layer``) and every link value are
    computed in code; the stored template carries only their placeholders.
    """
    jsondata = _jsondata()
    data = _data()

    def link(name: str) -> str:
        return _doc_link(name, aitna, ref, package_mode=package_mode)

    base = f"{aitna}/.akmon" if package_mode else f"{aitna}/akmon"
    profiles_dir = f"{base}/profiles"
    sync_mod = cli._load_embedded_sync(_tree.embedded_tree_root())
    region = "\n".join(sync_mod.imports_region(base))
    fragment = "package" if package_mode else "mounted"
    roles_hint = jsondata.fill(
        data[f"agents_roles_hint_{fragment}"], {"roles_link": link("roles/README.md"), "aitna": aitna}
    )
    shared_layer = jsondata.fill(data[f"agents_shared_layer_{fragment}"], {"aitna": aitna})
    return jsondata.fill(
        data["agents_block"],
        {
            "heading": block_heading(),
            "model": link("MODEL.md"),
            "bootstrap": link("BOOTSTRAP.md"),
            "readme": link("README.md"),
            "archetypes": link("ARCHETYPES.md"),
            "archetype": classification.archetype,
            "language": classification.language,
            "aitna": aitna,
            "shared_layer": shared_layer,
            "roles_hint": roles_hint,
            "imports_region": region,
            "profiles_dir": profiles_dir,
            "standard_base": base,
            "profile_imports": "".join(f"\n@{profiles_dir}/{profile}" for profile in classification.profiles),
            "pre_commit": link("pipelines/pre-commit.md"),
            "review_flow": link("pipelines/review-flow.md"),
            "design_flow": link("pipelines/design-flow.md"),
            "code_flow": link("pipelines/code-flow.md"),
            "tasks_link": link("pipelines/tasks.md"),
            "memory_distill": link("pipelines/memory-distill.md"),
            "learning": link("pipelines/learning.md"),
        },
    )


def _agents_header() -> str:
    """The ``# AGENTS.md`` header a fresh AGENTS.md gains the block under (``init.json``)."""
    return _data()["agents_header"]


def _language_profiles(root: Path, archetype: str | None, language: str | None) -> tuple[str, ...]:
    """The language profiles a fresh block imports: the ones the flags and manifests call for.

    The mapping is the standard tree's (``bin/sync.json``, read through the embedded sync), so
    ``init`` writes exactly the imports ``verify`` later expects.
    """
    sync_mod = cli._load_embedded_sync(_tree.embedded_tree_root())
    named = [value for value in (archetype, language) if value]
    return tuple(found.profile for found in sync_mod.language_profiles(root, named))


# --------------------------------------------------------------------------------------
# the command
# --------------------------------------------------------------------------------------


class _InitError(Exception):
    """A precondition the caller has to fix; reported as one line, no traceback."""


def _confirm(question: str) -> bool:
    if not sys.stdin.isatty():
        return True  # non-interactive by design: agents and CI are first-class callers
    try:
        answer = input(f"{question} [Y/n] ").strip().lower()
    except EOFError:
        print()
        return False  # end of input on a terminal is "not confirmed", as in the JS twin
    return answer in ("", "y", "yes")


def _write_if_absent(path: Path, text: str, log: Callable[[str], None], label: str) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    log(f"wrote {label}")
    return True


def _write_akmon_toml(root: Path, aitna: str, *, mode: str, version: str | None, archetype: str) -> Path:
    """Create or prepare ``<dev root>/.akmon.toml`` for an attach/realign.

    A fresh record is written whole. An existing one is *upserted key by key*
    (``sync.py::_upsert_toml_key``) rather than regenerated, so a hand-written
    ``[test].runner``, comments, and every field this command does not own survive the
    realign — and an ``attached_archetype`` a human already resolved is never overwritten
    with the placeholder. This step records the attempted pin and mount but deliberately
    leaves ``last_realign`` unchanged; :func:`_mark_realign_complete` advances that completion
    marker only after sync, routing initialization, and the package-pin gate all succeed.
    """
    path = root / aitna / ".akmon.toml"
    if not path.is_file():
        jsondata = _jsondata()
        data = _data()
        recorded = jsondata.fill(data["record_version_line"], {"version": version}) if version else ""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            jsondata.fill(data["record_fresh"], {"mode": mode, "recorded": recorded, "archetype": archetype}),
            encoding="utf-8",
        )
        return path
    sync_mod = cli._load_embedded_sync(_tree.embedded_tree_root())
    text = path.read_text(encoding="utf-8")
    fields = sync_mod.read_akmon_toml(path)
    text = sync_mod._upsert_toml_key(text, "mount", mode)
    if version:
        text = sync_mod._upsert_toml_key(text, "akmon_version", version)
    if not fields.get("attached_archetype"):
        text = sync_mod._upsert_toml_key(text, "attached_archetype", archetype)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- what `akmon check` runs (ADR 0014 §4) ---------------------------------------------
# The linters and type checkers a project can already be configured for, how each announces its
# configuration, and the command `akmon check` runs for it. `{files}` becomes the files a run
# covers. Detection only reads the project's files.
_TOOLS = (
    # name, config files, pyproject [tool.<key>], setup.cfg/tox.ini section, command
    ("ruff", ("ruff.toml", ".ruff.toml"), "ruff", None, "ruff check {files}"),
    ("flake8", (".flake8",), None, "flake8", "flake8 {files}"),
    ("pylint", (".pylintrc", "pylintrc"), "pylint", None, "pylint {files}"),
    ("mypy", ("mypy.ini", ".mypy.ini"), "mypy", "mypy", "mypy {files}"),
)
CHECK_CHOICES = ("own", "akmon", "none")


def _cfg_sections(root: Path) -> set[str]:
    sections: set[str] = set()
    for name in ("setup.cfg", "tox.ini"):
        path = root / name
        try:
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
        except (OSError, UnicodeDecodeError):
            continue
        sections.update(re.findall(r"^\[([\w.:-]+)\]", text, re.MULTILINE))
    return sections


def _detect_tools(root: Path, sync_mod: ModuleType) -> list[tuple[str, str]]:
    """``(name, command)`` for every linter or type checker the project is configured for."""
    manifest = sync_mod._read_manifest(root) or {}
    tool_tables = manifest.get("tool") if isinstance(manifest.get("tool"), dict) else {}
    sections = _cfg_sections(root)
    return [
        (name, command)
        for name, files, table, section, command in _TOOLS
        if any((root / file).is_file() for file in files)
        or (table is not None and table in tool_tables)
        or (section is not None and section in sections)
    ]


def _run_prefix(root: Path) -> str:
    """How the project runs its tools: through its environment manager when it has one (``init.json``)."""
    for lockfile, prefix in _data()["run_prefix"].items():
        if (root / lockfile).is_file():
            return prefix
    return ""


def _extend_with_akmon_rules(
    root: Path, rules_path: str, sync_mod: ModuleType, log: Callable[[str], None]
) -> str | None:
    """Point the project's ruff configuration at akmon's rules — the standard ``extend``.

    And return a next step when that cannot be done without overriding the owner's own choice.
    """
    extends = sync_mod.ruff_extends(root)
    if any(value == rules_path for _, value in extends):
        return None
    if extends:
        config, value = extends[0]
        return (
            f"{config} already extends `{value}` and ruff takes one `extend`: to run akmon's Python rules, "
            f"point it at `{rules_path}`"
        )
    line = f'extend = "{rules_path}"'
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8")
        header = re.search(r"^\[tool\.ruff\][ \t]*$", text, re.MULTILINE)
        if header:
            text = f"{text[: header.end()]}\n{line}{text[header.end() :]}"
        else:
            text = f"{text.rstrip()}\n\n[tool.ruff]\n{line}\n"
        pyproject.write_text(text, encoding="utf-8")
        log(f"pyproject.toml: [tool.ruff] extends akmon's Python rules ({rules_path})")
        return None
    for name in ("ruff.toml", ".ruff.toml"):
        path = root / name
        if path.is_file():
            path.write_text(f"{line}\n{path.read_text(encoding='utf-8')}", encoding="utf-8")
            log(f"{name}: extends akmon's Python rules ({rules_path})")
            return None
    template = sync_mod.read_sync_data()["ruff_toml_template"]
    (root / "ruff.toml").write_text(_jsondata().fill(template, {"rules_path": rules_path}), encoding="utf-8")
    log(f"wrote ruff.toml extending akmon's Python rules ({rules_path})")
    return None


def _ruff_step(root: Path) -> str | None:
    """The next step that makes ruff runnable, when the project does not declare it yet (``init.json``)."""
    pyproject = root / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8") if pyproject.is_file() else ""
    if re.search(r"[\"']ruff\b", text):
        return None
    ruff_step = _data()["ruff_step"]
    if (root / "uv.lock").is_file():
        return ruff_step["uv"]
    if (root / "poetry.lock").is_file():
        return ruff_step["poetry"]
    return ruff_step["none"]


def _node_without_python(root: Path, aitna: str, sync_mod: ModuleType) -> bool:
    """Whether the project has ``package.json`` and no Python (``sync.has_python``, the one answer)."""
    return (root / "package.json").is_file() and not sync_mod.has_python(root, sync_mod.read_sync_data(), aitna)


def _switch_ref(root: Path, aitna: str) -> str:
    """The ref a printed vendored switch names: ``common/versions.py::switch_tag``, the one rule (C129).

    The newer of the release the record names and this implementation's.
    """
    versions = cli._embedded_common_module(_tree.embedded_tree_root(), "versions")
    recorded = _record_fields(root, aitna).get("akmon_version")
    return versions.switch_tag(recorded if isinstance(recorded, str) else None, __version__)


def node_switch_command(aitna: str, mode: str, ref: str) -> str:
    """The command that moves a Python-mounted record to ``ecosystem = "node"`` (C129).

    The mount's own ``cli.mjs`` for a submodule or a subtree, which are whole checkouts; ``npx``
    from the repository at ``ref`` (``_switch_ref``) for a vendored copy, which a Python attach made
    without the data the JavaScript CLI reads (``_node_command``). The JavaScript refusal of a
    Python record and ``verify``'s ``attach.mount-ecosystem`` spell it the same way.
    """
    if mode == "vendored":
        base = ["npx", npx_spec(akmon_repo(), ref)]
    else:
        base = _jsondata().fill(_data()["node_mounted_cli"], {"aitna": aitna}).split()
    return " ".join(shell_word(part) for part in [*base, "init", "--ecosystem", "node"])


def _node_no_ruff_step(attach: _Attach, record: Path) -> str:
    """The next step of a Node repository that got no ruff: where its checks go, and, mounted, the switch."""
    steps = _data()["closing_steps"]
    if attach.package_mode:
        return _jsondata().fill(steps["node_no_ruff"], {"record": record.name})
    first_attach = ["npx", npx_spec(akmon_repo(), _tag_for_version(__version__)), "init", "--mode", attach.mode]
    return _jsondata().fill(
        steps["node_no_ruff_mounted"],
        {
            "record": record.name,
            "switch": node_switch_command(attach.aitna, attach.mode, _switch_ref(attach.root, attach.aitna)),
            "detect": f"{_jsondata().fill(_data()['node_mounted_cli'], {'aitna': attach.aitna})} init --checks own",
            "attach": " ".join(shell_word(part) for part in first_attach),
        },
    )


def _setup_checks(attach: _Attach, record: Path, choice: str | None, *, ask: bool, log: Callable[[str], None]) -> None:
    """Decide once what ``akmon check`` runs and record it as ``[check]``.

    The project's own linters when it has any; ruff with akmon's Python rules when it has none;
    or nothing — the owner's answer at the prompt, ``--checks``, or those defaults when nobody
    is asked. A Node project with no Python files and no tool found defaults to nothing,
    without a prompt: ruff would have nothing to lint there (C129); ``--checks akmon`` still
    sets it up. Nothing — ``none``, or ``own`` when no tool is found — is recorded as an empty
    ``[check]`` table, so it is a choice like the others. A record that already has a
    ``[check]`` table is left alone: a realign never changes that choice. A record written
    before an empty table meant nothing has no table and is decided again.
    """
    root, next_steps = attach.root, attach.next_steps
    sync_mod = cli._load_embedded_sync(_tree.embedded_tree_root())
    _clear_empty_checks(record, choice, log)
    if re.search(r"^\[check\]", record.read_text(encoding="utf-8"), re.MULTILINE):
        log("[check] already names this project's checks — left untouched")
        _offer_spec_check_step(attach, record)
        return
    tools = _detect_tools(root, sync_mod)
    names = ", ".join(name for name, _ in tools)
    if choice is None and not tools and _node_without_python(root, attach.aitna, sync_mod):
        _record_checks({}, record)
        log("akmon check: no checks recorded — no Python files, so no ruff")
        next_steps.append(_node_no_ruff_step(attach, record))
        return
    if choice is None and tools:
        choice = "own"
        if ask and not _confirm(f"akmon init: `akmon check` runs the project's own {names}?"):
            choice = "akmon" if _confirm("akmon init: set up ruff with akmon's Python rules instead?") else "none"
    elif choice is None:
        choice = "akmon"
        if ask and not _confirm("akmon init: no linter configured — set up ruff with akmon's Python rules?"):
            choice = "none"
    prefix = _run_prefix(root)
    if choice == "none":
        _record_checks({}, record)
        log("akmon check: no checks recorded")
        next_steps.append(f"name the project's checks under `[check]` in {record.name} when it has any")
        return
    if choice == "own" and not tools:
        _record_checks({}, record)
        next_steps.append(
            f"no linter configuration was found: name the project's checks under `[check]` in {record.name}"
        )
        return
    if choice == "own":
        commands = {name: prefix + command for name, command in tools}
    else:
        step = _extend_with_akmon_rules(root, attach.rules_path, sync_mod, log)
        commands = {"ruff": f"{prefix}ruff check {{files}}"}
        next_steps.extend(item for item in (step, _ruff_step(root)) if item)
    commands = _record_with_spec_check(commands, attach, prefix, record)
    log(f"akmon check will run: {', '.join(commands)} (recorded as [check])")


def _clear_empty_checks(record: Path, choice: str | None, log: Callable[[str], None]) -> None:
    """Cut a ``[check]`` table that records nothing when ``--checks`` was given, so it is decided again.

    The owner asks again (C129 audit F4); with no flag a realign keeps the table (C123).
    """
    if choice is None:
        return
    cleared = _without_empty_checks(record.read_text(encoding="utf-8"))
    if cleared is not None:
        record.write_text(cleared, encoding="utf-8")
        log(_data()["checks_redecided_empty"])


def _without_empty_checks(text: str) -> str | None:
    """``text``, the record, with its ``[check]`` table cut out when the table records nothing, else ``None``.

    Nothing is comment lines only, blank lines aside — what ``--checks none``, or ``own`` with
    nothing found, writes, and any other table with no key. A sub-table or a second ``[check]``
    table is the owner's (C123) and stays. The JavaScript twin is ``withoutEmptyChecks``.
    """
    lines = text.split("\n")
    headers = [line for line in lines if re.match(r"\s*\[\[?\s*check\s*[.\]]", line)]
    starts = [index for index, line in enumerate(lines) if line.rstrip() == "[check]"]
    if not starts or len(headers) != 1:
        return None
    start = starts[0]
    end = next((index for index in range(start + 1, len(lines)) if re.match(r"\s*\[", lines[index])), len(lines))
    body = [line.rstrip() for line in lines[start + 1 : end] if line.rstrip()]
    if not all(line.startswith("#") for line in body):
        return None
    return "\n".join(lines[:start] + lines[end:])


def _record_with_spec_check(commands: Mapping[str, str], attach: _Attach, prefix: str, record: Path) -> dict[str, str]:
    """Record ``commands`` as ``[check]``, adding the specification check when the project has specifications.

    The check runs as ``akmon tool spec check`` in package mode and by path in a mounted tree, where
    no ``akmon`` command is installed. Returns the commands as recorded, so the caller can say what
    ``akmon check`` will run.
    """
    spec_paths = _spec_paths_in(attach.root)
    recorded = dict(commands)
    if spec_paths:
        recorded["spec"] = _spec_check_command(attach, prefix)
    _record_checks(recorded, record, spec_paths)
    return recorded


def _spec_check_command(attach: _Attach, prefix: str) -> str:
    """The command that runs the specification check: the tool verb in package mode, the file's path in a mount."""
    if attach.package_mode:
        return f"{prefix}akmon tool spec check"
    return f"python3 {attach.aitna}/akmon/tools/spec.py check"


def _offer_spec_check_step(attach: _Attach, record: Path) -> None:
    """Say how to add the specification check to a ``[check]`` the owner already has, which init never rewrites.

    Nothing is said when the project has no specification or its ``[check]`` already names a ``spec`` command.
    """
    reader = cli._embedded_common_module(_tree.embedded_tree_root(), "record")  # the one record reader
    try:
        checks = reader.read_akmon_toml_strict(record).get("check", {})
    except reader.RecordError:
        return
    if not _spec_paths_in(attach.root) or (isinstance(checks, dict) and "spec" in checks):
        return
    command = _spec_check_command(attach, _run_prefix(attach.root))
    attach.next_steps.append(
        f'the project has specifications: add `spec = "{command}"` under `[check]` in {record.name}'
        " so `akmon check` reads them"
    )


def _spec_paths_in(root: Path) -> list[str]:
    """The specification check's default ``[spec] paths`` when ``root`` holds a file they match, else ``[]``.

    The default is the tool's own (``tools/spec.json``), so it is stated once. A project with no
    specification is offered nothing: the check would have nothing to read (R6.8).
    """
    paths = list(_jsondata().read(_tree.embedded_tree_root() / "tools" / "spec.json")["default_paths"])
    return paths if any(next(root.glob(pattern), None) for pattern in paths) else []


def _record_checks(commands: Mapping[str, str], record: Path, spec_paths: Sequence[str] = ()) -> None:
    """Append the ``[check]`` table naming ``commands`` to the record — empty when there are none.

    ``spec_paths`` also writes the ``[spec]`` table with its ``paths``, unless the record has one:
    a realign never changes the owner's choice.
    """
    lines = [
        "",
        "[check]",
        "# What `akmon check` runs: the project's own commands, `{files}` becoming the files a run covers.",
        *(f'{name} = "{command}"' for name, command in commands.items()),
    ]
    text = record.read_text(encoding="utf-8")
    if spec_paths and not re.search(r"^\[spec\]", text, re.MULTILINE):
        paths = ", ".join(f'"{path}"' for path in spec_paths)
        comment = "# Where the specifications are; `akmon tool spec check` reads them."
        lines += ["", "[spec]", comment, f"paths = [{paths}]"]
    record.write_text(f"{text.rstrip()}\n" + "\n".join(lines) + "\n", encoding="utf-8")


def _mark_realign_complete(path: Path, version: str | None) -> None:
    """Advance the completion marker after every generated stage has succeeded.

    The other record fields describe the attach being attempted and are useful even when a
    fresh attach stops part-way through.  ``last_realign`` is different: it asserts that both
    sync and model-routing init completed for that version, so an existing value must survive
    either failure and a fresh failed attach must not gain one.
    """
    if not version:
        return
    sync_mod = cli._load_embedded_sync(_tree.embedded_tree_root())
    text = path.read_text(encoding="utf-8")
    path.write_text(sync_mod._upsert_toml_key(text, "last_realign", version), encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="akmon init",
        description="Attach the akmon standard to a project (the mechanical half of BOOTSTRAP §A).",
    )
    parser.add_argument("--mode", choices=MODES, help="Mount mode. Default: submodule when possible, else vendored.")
    parser.add_argument("--aitna-root", help="Dev-layer root, project-root-relative (default: _aitna).")
    parser.add_argument("--project-root", type=Path, help="Project to attach to. Defaults to the current directory.")
    repo = akmon_repo()
    parser.add_argument("--repo", default=repo, help=f"akmon repository URL (default: {repo}).")
    parser.add_argument("--ref", help="Ref to pin (default: the latest release tag).")
    parser.add_argument("--archetype", help="Archetype id per ARCHETYPES.md (default: left unclassified).")
    parser.add_argument("--language", help="Primary language per ARCHETYPES.md (default: left unclassified).")
    parser.add_argument("--no-ci", action="store_true", help="Do not write a CI workflow running sync/verify.")
    parser.add_argument(
        "--ecosystem",
        choices=ECOSYSTEMS,
        help="The implementation that serves the project. Default on a first attach: node for a mounted mode in "
        "a repository with package.json and no Python files, else python; a recorded attach keeps its own. "
        "node is served by the JavaScript implementation, which this command hands over to.",
    )
    parser.add_argument(
        "--checks",
        choices=CHECK_CHOICES,
        help="What `akmon check` runs: the project's own linters (default when it has any), ruff with "
        "akmon's Python rules (default when it has none), or nothing.",
    )
    parser.add_argument(
        "--switch-mode",
        action="store_true",
        help="Allow changing the recorded mount mode (a migration: it needs manual AGENTS.md edits).",
    )
    parser.add_argument("--yes", action="store_true", help="Do not ask for confirmation.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = (args.project_root or Path.cwd()).resolve()
    if not root.is_dir():
        print(f"akmon init: {root} is not a directory", file=sys.stderr)
        return 2

    # `_plan` writes the dev-root declaration before the owner is asked; a refusal or a "no" gives it back.
    declared_before = _dev_root_pointer_text(root)
    try:
        try:
            attach, reason = _plan(args, root)
        except _InitError:
            _restore_dev_root_pointer(root, declared_before)
            raise
        _log(f"attaching to {root}")
        _log(f"mount mode: {attach.mode} ({reason}) · dev layer: {attach.aitna}/")
        if attach.switching:
            _log(f"migrating the mount mode: {attach.previous} → {attach.mode}")
        if not args.yes and not _confirm(f"akmon init: attach akmon to {root}?"):
            _restore_dev_root_pointer(root, declared_before)
            print("akmon init: aborted", file=sys.stderr)
            return 1
        version, pin_status = _mount(attach, repo=args.repo, ref=args.ref)
        ref = _pin_ref(attach, version, ref=args.ref, repo=args.repo)
    except _InitError as exc:
        print(f"akmon init: {exc}", file=sys.stderr)
        return 2

    archetype = "/".join(part for part in (args.archetype, args.language) if part) or "unclassified"
    profiles = _language_profiles(root, args.archetype, args.language)
    # --- local layout (LOCAL layer) --------------------------------------------------
    _write_local_layout(attach)

    # --- hand-owned documents: written when absent, never rewritten ------------------
    classification = _Classification(args.archetype or "<archetype>", args.language or "<language>", profiles)
    block = _agents_block(attach.aitna, ref, classification, package_mode=attach.package_mode)
    _write_agents_block(attach, block)
    if attach.switching:
        attach.next_steps.extend(_mode_switch_steps(attach.previous, attach.mode, attach.aitna))
    _write_gitignore(attach)
    _write_ci(attach, no_ci=args.no_ci)

    record = _write_akmon_toml(root, attach.aitna, mode=attach.mode, version=version, archetype=archetype)
    _log(f"recorded {record.relative_to(root)} (mount={attach.mode}, akmon_version={version or 'unknown'})")
    _setup_checks(attach, record, args.checks, ask=not args.yes, log=_log)

    # --- generated surface: sync, then model routing ---------------------------------
    code = _generate(root)
    if code != 0:
        return code

    # --- the judgment steps init deliberately did not do -----------------------------
    _add_closing_steps(attach, archetype=archetype, profiles=profiles, pin_status=pin_status, ref=ref)
    return _report(attach, pin_status, record, version)


def _log(message: str) -> None:
    # flush: the sync and model-routing steps run as subprocesses writing straight to the
    # terminal, so a block-buffered parent would narrate the run in the wrong order.
    print(f"akmon init: {message}", flush=True)


def _plan(args: argparse.Namespace, root: Path) -> tuple[_Attach, str]:
    """The run's dev layer and mount mode, and why that mode; refuses a migration not asked for."""
    # Every path in the tooling derives from the project's dev-root declaration (sync, verify and the
    # hooks read `.aitna-root`), so the root is resolved once here — from the flag or from the
    # declaration, validated either way — and declared before anything reads it
    # (`_write_dev_root_pointer`), which makes the whole run, including the sync and routing steps,
    # agree on one dev-layer root that is inside the project. The declaration is the one file this run
    # writes before it asks to proceed: the reads below go through it.
    aitna = _effective_aitna_root(args.aitna_root, root)
    _write_dev_root_pointer(root, aitna)

    # A record another implementation wrote (C105): the run would re-spell its wiring for the Python
    # launcher through `sync`, which refuses it; `init` says so before touching anything. It goes
    # before the unready-switch refusal: the re-run that one advises would land here anyway.
    ecosystem = _record_fields(root, aitna).get("ecosystem")
    if isinstance(ecosystem, str) and ecosystem and ecosystem != "python":
        refusal = {"value": ecosystem, "aitna": aitna, "cli": node_cli(root, aitna)}
        raise _InitError(_jsondata().fill(_data()["python_refuses_ecosystem"], refusal))
    previous = _recorded_mount(root, aitna)
    if args.mode:
        mode, reason = args.mode, "requested"
    elif previous in MODES:
        mode, reason = previous, "recorded"
    else:
        mode, reason = _default_mode(root, args.repo)
    _refuse_node_attach(args, root, aitna, mode)
    attach = _Attach(root, aitna, mode, previous)
    _refuse_unready_switch(attach, switch_mode=args.switch_mode)
    return attach, reason


def node_cli(root: Path, aitna: str) -> str:
    """How the JavaScript implementation is run for the project's record (``init.json``).

    ``npx akmon`` in mode ``package``, the mount's own ``cli.mjs`` in a mounted mode (the C129
    amendment of ADR 0020 D02): the command a refusal of a Node record names. ``update`` names it too.
    """
    data = _data()
    if _recorded_mount(root, aitna) == "package":
        return data["node_package_cli"]
    return _jsondata().fill(data["node_mounted_cli"], {"aitna": aitna})


def _first_attach_ecosystem(root: Path, flag: str | None, mode: str, aitna: str) -> tuple[str, str | None]:
    """The ecosystem a first attach serves, and the ``python_hands_over_why`` key that says why it is node.

    ``--ecosystem`` when given. Otherwise mode ``package`` is the carrier's own — this wheel serves
    Python — and a mounted mode follows the files: ``package.json`` with no Python files is a Node
    repository, anything else stays Python (the C129 amendment of ADR 0020 D02).
    """
    if flag:
        return flag, "flag"
    if mode != "package" and _node_without_python(root, aitna, cli._load_embedded_sync(_tree.embedded_tree_root())):
        return "node", "inferred"
    return "python", None


def npx_spec(repo: str, ref: str) -> str:
    """How ``npx`` names the akmon repository at ``ref``: ``github:<owner>/<name>#<ref>`` for a GitHub URL.

    Anything else is a git URL npm resolves as written (``git+<repo>#<ref>``); a local path becomes a
    ``file://`` one. The JavaScript init and update spell it the same way.
    """
    match = re.fullmatch(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?", repo)
    if match:
        return f"github:{match.group(1)}/{match.group(2)}#{ref}"
    return f"git+{'file://' + repo if repo.startswith('/') else repo}#{ref}"


def _node_command(args: argparse.Namespace, root: Path, aitna: str, mode: str) -> str:
    """The JavaScript init command a Node attach hands over to, with the flags this run was given.

    The mount's own CLI when one is on disk, else ``npx`` from the repository at the run's ref (no
    Python needed); mode ``package`` installs the package from the registry, so ``npx akmon``. A
    vendored mount is never the CLI: a Python-vendored copy carries ``tree_members`` only, not the
    data the JavaScript CLI reads (``tree_members_node``), and the ``npx`` init re-vendors it whole.
    """
    if mode == "package":
        command = ["npx", "akmon", "init"]
    elif mode != "vendored" and (root / aitna / "akmon" / "js" / "akmon" / "cli.mjs").is_file():
        command = [*_jsondata().fill(_data()["node_mounted_cli"], {"aitna": aitna}).split(), "init"]
    else:
        # a vendored switch names the release that has it (``_switch_ref``); a first attach has no
        # record, so that is this implementation's own
        command = ["npx", npx_spec(akmon_repo(), args.ref or _switch_ref(root, aitna)), "init"]
    command += ["--mode", mode]
    if args.ecosystem == "node":
        command += ["--ecosystem", "node"]
    for flag, value in (("--ref", args.ref), ("--aitna-root", args.aitna_root)):
        if value:
            command += [flag, value]
    if args.repo != akmon_repo():
        command += ["--repo", args.repo]
    return " ".join(shell_word(part) for part in command)


def shell_word(text: str) -> str:
    """``text`` as one shell word: as written when it holds only safe characters, else ``shlex.quote``d.

    ``shlex.join`` quotes a ``#`` too, which in mid-word is no comment, and the printed ``npx
    github:<owner>/<name>#<ref>`` reads as the npm documentation spells it. The JavaScript twin
    applies the same rule.
    """
    return text if re.fullmatch(r"[A-Za-z0-9_@%+=:,./#-]+", text) else shlex.quote(text)


def _refuse_node_attach(args: argparse.Namespace, root: Path, aitna: str, mode: str) -> None:
    """Hand a Node attach over to the JavaScript implementation, before anything is touched.

    The record decides once it exists (a Node record is refused earlier, ``python_refuses_ecosystem``); a
    first attach decides by ``--ecosystem`` or the manifests. The Python implementation does not set up a
    Python-run mount in a Node repository, and it does not run the JavaScript one either: the run stops
    with the exact command, the way a mounted launcher defers to the tree the pin names (ADR 0009 §5).
    """
    data = _data()
    jsondata = _jsondata()
    if (root / aitna / ".akmon.toml").is_file():
        if args.ecosystem == "node":
            raise _InitError(
                jsondata.fill(
                    data["python_switch_hands_over"],
                    {"aitna": aitna, "command": _node_command(args, root, aitna, mode)},
                )
            )
        return
    ecosystem, why = _first_attach_ecosystem(root, args.ecosystem, mode, aitna)
    if ecosystem == "node" and why is not None:
        raise _InitError(
            jsondata.fill(
                data["python_hands_over_node"],
                {"why": data["python_hands_over_why"][why], "command": _node_command(args, root, aitna, mode)},
            )
        )


def _refuse_unready_switch(attach: _Attach, *, switch_mode: bool) -> None:
    """Refuse a mount-mode change without ``--switch-mode``, or with the old mount still on disk."""
    if not attach.switching:
        return
    previous, mode, mount = attach.previous, attach.mode, attach.mount
    if switch_mode and not attach.package_mode and mount.exists() and any(mount.iterdir()):
        # Between two *mounted* modes the mount itself has to change shape — a submodule's
        # gitlink and `.git`, a subtree's tracked files, a vendored copy's plain files are
        # mutually exclusive states of one path. Retiring the old one deletes tracked files
        # and rewrites git bookkeeping, which is the owner's commit (D5), so `init` refuses
        # rather than half-migrating: the previous shape used to survive underneath the new
        # record, leaving a project that claimed one mode and carried another.
        relative = mount.relative_to(attach.root).as_posix()
        raise _InitError(
            _mount_text(
                "switch_old_mount",
                {
                    "previous": repr(previous),
                    "mode": repr(mode),
                    "relative": relative,
                    "removal": _old_mount_removal(previous, relative),
                    "cli": "akmon",
                    "target": mode,
                },
            )
        )
    if not switch_mode:
        raise _InitError(
            _mount_text("switch_needs_flag", {"previous": repr(previous), "mode": repr(mode), "cli": "akmon"})
        )


def _mount(attach: _Attach, *, repo: str, ref: str | None) -> tuple[str | None, str]:
    """Mount the standard in ``attach.mode``: the version to record, and the manifest pin's status.

    Only mode ``package`` pins akmon in the consumer's own manifest; a mounted tree reports ``dev``.
    """
    if attach.mode == "submodule":
        return _mount_submodule(attach, repo, ref, _log), "dev"
    if attach.mode == "subtree":
        return _mount_subtree(attach, repo, ref, _log), "dev"
    if attach.mode == "vendored":
        return _mount_vendored(attach, ref, _log), "dev"
    return __version__, _package_pin_status(attach.root)


def _pin_ref(attach: _Attach, version: str | None, *, ref: str | None, repo: str) -> str:
    """The release the package-mode links and the pin instruction name.

    Package-mode links and pin instructions name a remote release. Mounted modes derive their
    recorded ref from the mounted tree instead. Only a *first* package attach asks the remote for
    its latest release tag: on a realign the ref feeds nothing but the AGENTS.md block `init`
    preserves and the pin instruction, and the installed version already names it — while a
    network round-trip there would make the first step of every bump fail offline, with exit 2,
    for a value the run does not use.
    """
    first_attach = not (attach.root / attach.aitna / ".akmon.toml").is_file()
    return ref or (
        _package_default_ref(repo, attach.root)
        if attach.package_mode and first_attach
        else _tag_for_version(version or __version__)
    )


def _write_local_layout(attach: _Attach) -> None:
    """The dev layer's directories, task list, memory index and agent charters, each when absent."""
    root, aitna = attach.root, attach.aitna
    for name in ("agents", "skills", "tools", "memory"):
        (root / aitna / name).mkdir(parents=True, exist_ok=True)
    _write_if_absent(root / aitna / "TASKS.md", _tasks_skeleton(aitna), _log, f"{aitna}/TASKS.md")
    _write_if_absent(root / aitna / "memory" / "README.md", _memory_index(), _log, f"{aitna}/memory/README.md")
    for agent, spec in _charters().items():
        _write_if_absent(
            root / aitna / "agents" / agent / "README.md",
            _charter(agent, spec, aitna, package_mode=attach.package_mode),
            _log,
            f"{aitna}/agents/{agent}/README.md",
        )


def _write_agents_block(attach: _Attach, block: str) -> None:
    """Write AGENTS.md with the akmon block, or append the block; one already there stays untouched."""
    agents_md = attach.root / "AGENTS.md"
    if not agents_md.is_file():
        agents_md.write_text(_agents_header() + block, encoding="utf-8")
        _log("wrote AGENTS.md with the akmon block")
    elif block_heading() in agents_md.read_text(encoding="utf-8"):
        _log("AGENTS.md already carries an akmon block — left untouched")
        if not attach.switching:
            attach.next_steps.append("`akmon verify --strict` checks the existing AGENTS.md block against the contract")
    else:
        text = agents_md.read_text(encoding="utf-8")
        separator = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
        agents_md.write_text(text + separator + block, encoding="utf-8")
        _log("appended the akmon block to AGENTS.md (existing content preserved)")


def _write_gitignore(attach: _Attach) -> None:
    """Add the akmon entries the project's ``.gitignore`` lacks."""
    gitignore = attach.root / ".gitignore"
    existing = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
    merged = _merge_gitignore(existing, _gitignore_lines(attach.aitna))
    if merged != existing:
        gitignore.write_text(merged, encoding="utf-8")
        _log(".gitignore: added the akmon entries (secrets, dev-layer venv, routing artifacts)")


def _write_ci(attach: _Attach, *, no_ci: bool) -> None:
    """Write the contract-check workflow, or name the step when the project's CI is its own."""
    aitna = attach.aitna
    workflows = attach.root / ".github" / "workflows"
    existing_workflows = sorted(workflows.glob("*.yml")) + sorted(workflows.glob("*.yaml"))
    data = _data()
    variant = "package" if attach.package_mode else "mounted"
    check_cmds = tuple(_jsondata().fill(command, {"aitna": aitna}) for command in data["write_ci_commands"][variant])
    if no_ci:
        attach.next_steps.append(f"add the contract checks to CI: `{check_cmds[0]}` and `{check_cmds[1]}`")
    elif existing_workflows:
        verb = "update the akmon commands in" if attach.switching else "add the contract checks to"
        attach.next_steps.append(f"{verb} your existing workflow(s): `{check_cmds[0]}` and `{check_cmds[1]}`")
    else:
        _write_if_absent(
            workflows / "akmon.yml",
            _ci_workflow(aitna, package_mode=attach.package_mode),
            _log,
            ".github/workflows/akmon.yml",
        )


def _generate(root: Path) -> int:
    """Run sync, then the model-routing initializer; the first failing exit code, else 0."""
    _log("running sync (generated pointers, hook wiring, imported guardrails)")
    code = cli._dispatch("sync", ["--project-root", str(root)], cwd=root)
    if code != 0:
        print(f"akmon init: sync failed ({code}); the attach is incomplete", file=sys.stderr)
        return code

    standard_root = cli._mounted_akmon_root(root) or _tree.embedded_tree_root()
    routing_init = standard_root / "tools" / "model_routing" / "init.py"
    _log("running model-routing init (subagent definitions + local routing config)")
    completed = _run([sys.executable, str(routing_init), "--project-root", str(root)], cwd=root)
    if completed.returncode != 0:
        print(f"akmon init: model-routing init failed ({completed.returncode})", file=sys.stderr)
        return completed.returncode
    return 0


def _add_closing_steps(attach: _Attach, *, archetype: str, profiles: Sequence[str], pin_status: str, ref: str) -> None:
    """The judgment steps ``init`` deliberately did not take, a missing pin first (``init.json``).

    Classifying stays a step while the archetype is unclassified or no language profile was
    detected — the block then imports none, and only a person can say which one it needs. With a
    profile already imported the step asks for the archetype alone (C127).
    """
    aitna = attach.aitna
    jsondata = _jsondata()
    steps = _data()["closing_steps"]
    if archetype == "unclassified" or not profiles:
        classify = steps["classify_archetype"] if profiles else steps["classify"]
        attach.next_steps.insert(0, jsondata.fill(classify, {"aitna": aitna}))
    attach.next_steps.append(jsondata.fill(steps["pin_test"], {"aitna": aitna}))
    pin_step = _pin_step(pin_status, ref) if attach.package_mode else None
    if pin_step:
        attach.next_steps.insert(0, pin_step)
    attach.next_steps.append(steps["verify"])


def _pin_step(pin_status: str, ref: str) -> str | None:
    """The step a package attach needs for its manifest pin status (``init.json``).

    ``None`` when the status (``dev``) names no step.
    """
    template = _data()["pin_step"].get(pin_status)
    if template is None:
        return None
    return _jsondata().fill(template, {"repo": akmon_repo(), "ref": ref})


def _report(attach: _Attach, pin_status: str, record: Path, version: str | None) -> int:
    """Print the steps left; exit 1 while a package attach has no pin it can run from."""
    # Mode `package` mounts no tree, so the manifest pin *is* the mount: an attach that ends
    # without one has produced a project that looks attached and cannot run a single akmon
    # command. `init` cannot write the pin (it cannot know every manifest dialect), so it says so
    # in the exit code rather than reporting success over an unusable project — the CI job this
    # very run wrote would be the next thing to discover it.
    incomplete = attach.package_mode and pin_status != "dev"
    jsondata = _jsondata()
    report = _data()["report"]
    print()
    _log(report["incomplete"] if incomplete else report["complete"])
    for index, step in enumerate(attach.next_steps, start=1):
        print(jsondata.fill(report["step"], {"index": index, "step": step}), flush=True)
    if incomplete:
        key = "unreadable" if pin_status == "unreadable" else "absent"
        print()
        _log(jsondata.fill(report["exit"], {"missing": report["missing"][key], "remedy": report["remedy"][key]}))
        return 1
    _mark_realign_complete(record, version)
    return 0
