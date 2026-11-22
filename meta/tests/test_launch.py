"""Unit tests for the launch layer (``tools/model_routing/launch.py``) and its consumers' agreement.

The module is the spec of its JavaScript twin (``js/tools/model_routing/launch.mjs``): the same
input gives the same answer on both sides (ADR 0020 D01). No test starts a real carrier.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

_AKMON = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "hooks").is_dir() and (parent / "bin").is_dir()
)
_ROUTING_DIR = _AKMON / "tools" / "model_routing"
if str(_ROUTING_DIR) not in sys.path:
    sys.path.insert(0, str(_ROUTING_DIR))

import dispatch  # noqa: E402
import launch  # noqa: E402
import routing  # noqa: E402
import second_opinion  # noqa: E402

REGISTRY = json.loads((_ROUTING_DIR / "registry.json").read_text(encoding="utf-8"))


def _project(tmp_path: Path) -> Path:
    """A project root whose resolved aliases map the codex alias ``sol`` to a concrete id."""
    root = tmp_path / "project"
    root.mkdir()
    (root / "AGENTS.md").write_text("# project\n", encoding="utf-8")
    aliases = routing.local_aliases_path(root)
    aliases.parent.mkdir(parents=True, exist_ok=True)
    aliases.write_text(
        json.dumps({"codex": {"source": "test", "client": None, "aliases": {"sol": "gpt-6.1-sol"}}}),
        encoding="utf-8",
    )
    return root


@pytest.mark.parametrize(
    "target",
    ["claude:opus@max", "codex:sol@high", "codex:default@high", "pi:default@high", "qwen:default", "claude"],
)
def test_same_argv_for_both_consumers(tmp_path: Path, capsys: pytest.CaptureFixture[str], target: str):
    root = _project(tmp_path)
    assert (
        dispatch.main(
            [
                *["--project-root", str(root), "select", "--operation", "review", "--mode", "explicit"],
                *["--explicit", target, "--dry-run"],
            ]
        )
        == 0
    )
    dispatch_argv = capsys.readouterr().out.splitlines()[-1]
    pack = tmp_path / "pack.md"
    pack.write_text("material", encoding="utf-8")
    argv = ["--project-root", str(root), "--session-provider", "other", "--provider", target, "--dry-run"]
    assert second_opinion.main([*argv, "--gate", "code-verify", "--gate-pack", str(pack)]) == 0
    opinion_argv = capsys.readouterr().out.splitlines()[0]
    row = REGISTRY["providers"][target.partition(":")[0]]
    if row.get("prompt") == "stdin":
        assert opinion_argv == dispatch_argv
    else:
        assert opinion_argv.startswith(dispatch_argv + " ")


#: The ways the ``model@effort`` grammar is split: a second reader of the grammar would use one of them.
_GRAMMAR_SPLITS = re.compile(r"""partition\(\s*["']@["']|\.split\(\s*["']@["']|[iI]ndexOf\(\s*["']@["']""")

#: Files that split on ``@`` for a DIFFERENT grammar, each named with the grammar it parses (never a
#: silent allowlist: a file that starts parsing ``carrier:model@effort`` must leave this list).
_OTHER_GRAMMARS = {
    # the ``packageManager`` field and an npm ``name@version`` spec: the manager name before the ``@``
    "js/akmon/_init.mjs",
    "js/akmon/_update.mjs",
    # a proxy server value ``user:password@host``: the userinfo before the LAST ``@`` of a segment
    "js/tools/browser/proxy.mjs",
}


def _grammar_readers() -> set[str]:
    """The source files, as root-relative POSIX paths, that split a string on ``@``."""
    sources = [
        path
        for directory in ("bin", "common", "tools", "hooks", "src")
        for path in sorted((_AKMON / directory).rglob("*.py"))
    ]
    sources += [
        path
        for path in sorted((_AKMON / "js").rglob("*.mjs"))
        if "node_modules" not in path.parts and not path.name.endswith(".test.mjs")
    ]
    return {
        path.relative_to(_AKMON).as_posix()
        for path in sources
        if _GRAMMAR_SPLITS.search(path.read_text(encoding="utf-8"))
    }


def test_grammar_has_one_owner():
    owners = {"common/model_ref.py", "js/common/model_ref.mjs"}
    assert _grammar_readers() - _OTHER_GRAMMARS == owners
    for name in sorted(_OTHER_GRAMMARS):
        assert (_AKMON / name).is_file(), f"{name} is listed as another grammar but does not exist"
        assert name in _grammar_readers(), f"{name} no longer splits on '@'; drop it from _OTHER_GRAMMARS"
    for name in ("parse_target", "provider_refusal"):
        assert name not in (_ROUTING_DIR / "dispatch.py").read_text(encoding="utf-8")
    for name in ("parseTarget", "providerRefusal"):
        text = (_AKMON / "js" / "tools" / "model_routing" / "dispatch.mjs").read_text(encoding="utf-8")
        assert name not in text
    for importer in ("bin/verify.py", "tools/model_routing/routing.py"):
        assert "model_ref" in (_AKMON / importer).read_text(encoding="utf-8"), importer
    for importer in ("js/bin/verify.mjs", "js/tools/model_routing/routing.mjs"):
        assert "common/model_ref.mjs" in (_AKMON / importer).read_text(encoding="utf-8"), importer


def test_a_write_launch_is_refused_until_a_carrier_declares_a_fence():
    with pytest.raises(routing.LaunchModeError, match="offered read-only"):
        routing.carrier_command(REGISTRY, "claude", None, mode="write-in-worktree")
    with pytest.raises(routing.LaunchModeError, match="unknown launch mode 'sideways'"):
        routing.carrier_command(REGISTRY, "claude", None, mode="sideways")


def test_build_command_replaces_an_alias_and_keeps_the_prompt_last(tmp_path: Path):
    root = _project(tmp_path)
    stored = routing.read_model_aliases(root)
    target = routing.launch_target(REGISTRY, "codex:sol@high", root)
    command = launch.build_command(REGISTRY, stored, target, root, prompt="hello")
    assert command[-1] == "hello"
    assert "gpt-6.1-sol" in command


def test_run_captures_stdout_then_stderr_and_the_exit_status(tmp_path: Path):
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    completed = launch.run([sys.executable, "-c", code], tmp_path, {})
    assert completed == launch.Completed("out\n\n[stderr]\nerr", 3)


def test_run_feeds_stdin_text_and_decodes_bad_bytes(tmp_path: Path):
    code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read() + b'\\xff\\r\\n')"
    completed = launch.run([sys.executable, "-c", code], tmp_path, {}, "hi")
    assert completed.output == "hi�"


def test_run_reports_a_command_that_cannot_start(tmp_path: Path):
    with pytest.raises(OSError):
        launch.run(["no-such-carrier-binary"], tmp_path, {})
