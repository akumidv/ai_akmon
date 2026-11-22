"""The launch layer: build a carrier's command for a target, and run it (ADR 0034/D09).

Every process that starts another carrier — the second opinion, a dispatch, a measurement run —
goes through here, so the target grammar, the alias resolution, the effort check and the argv have
one owner (``routing``) and the run itself has one more (this module): spawn the carrier, capture
what it printed, and hand back its output and exit status. It holds no policy of its own and reads
no configuration; the caller passes in everything it needs.

Standard library only. The JavaScript twin is ``js/tools/model_routing/launch.mjs`` (ADR 0020 D01).
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import routing


@dataclass(frozen=True)
class Completed:
    """What one run produced: the carrier's output (its stderr after a ``[stderr]`` marker) and its exit status."""

    output: str
    returncode: int


def decoded(data: bytes) -> str:
    r"""A carrier pipe as text: UTF-8 with an undecodable byte as U+FFFD, universal newlines.

    A carrier's bytes are its own; a byte that is not UTF-8 must not cost the run its report (C120).
    ``\r\n`` and a lone ``\r`` arrive as ``\n``, as a text-mode pipe reads them (C115).
    """
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def build_command(
    registry: dict,
    stored: Mapping[str, routing.ProviderAliases],
    target: routing.LaunchTarget,
    project_root: Path | None,
    *,
    prompt: str | None = None,
) -> list[str]:
    """The argv that starts ``target``: an alias replaced by its concrete id, then the carrier's own command.

    An alias with no concrete id refuses the build (``UnresolvedAliasError``), dry run or not: the
    carrier is never sent a name it rejects (ADR 0024/D16). ``prompt`` rides as the last argument
    unless the row feeds it on stdin. The argv is the read-only one: a write-capable launch asks
    ``routing.carrier_command`` for its mode itself, once a carrier declares a write fence.
    """
    model = routing.resolve_opinion_model(registry, stored, target.carrier, target.model, project_root)
    run = routing.OpinionRun(model=model, effort=target.effort, prompt=prompt)
    return routing.carrier_command(registry, target.carrier, project_root, run)


def feeds_prompt_on_stdin(registry: dict, carrier: str, project_root: Path | None) -> bool:
    """Whether the carrier's row takes the prompt on stdin rather than as an argument."""
    return str(routing.provider_row(registry, carrier, project_root).get("prompt", "argv")) == "stdin"


def run(
    command: list[str],
    cwd: Path,
    env: Mapping[str, str],
    stdin_text: str | None = None,
) -> Completed:
    """Start ``command`` in ``cwd`` and wait for it; ``OSError`` says it could not be started.

    ``stdin_text`` is fed to a carrier that reads its prompt there. Otherwise stdin is the null
    device, which is EOF: a prompt that travels as an argument leaves the carrier no use for stdin,
    and an inherited open pipe can hold one forever (``opencode run`` does).
    """
    feed = {"input": stdin_text.encode("utf-8")} if stdin_text is not None else {"stdin": subprocess.DEVNULL}
    completed = subprocess.run(command, cwd=cwd, env=dict(env), capture_output=True, check=False, **feed)
    output = decoded(completed.stdout).strip()
    if stderr := decoded(completed.stderr).strip():
        output = f"{output}\n\n[stderr]\n{stderr}".strip()
    return Completed(output, completed.returncode)
