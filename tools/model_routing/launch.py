"""The launch layer: build a carrier's command for a target, run it, and keep what the call leaves (ADR 0034/D09).

Every process that starts another carrier — the second opinion, a dispatch, a measurement run —
goes through here, so the target grammar, the alias resolution, the effort check and the argv have
one owner (``routing``) and the run itself has one more (this module): spawn the carrier, capture
what it printed, and hand back its output and exit status. It holds no policy of its own and reads
no configuration; the caller passes in everything it needs. Around the run it keeps four rules:

- **a write-capable launch runs only in a job worktree** under its athlos lease, on a carrier whose
  row declares a write fence, with the actor's access matrix carried to the child (R2);
- **a launch on another carrier than the session's own is disclosed** in one line (R6);
- **every answer returns as a file named by the call's ``call_id``** — the report, or for a read-only
  stage the report and the stage's checkpoint the layer writes from one bounded block (R8);
- **every call appends one evaluation row**, never edited, with no timestamp (R10).

Standard library only. The JavaScript twin is ``js/tools/model_routing/launch.mjs`` (ADR 0020 D01).
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The tree root, so the shared ``common`` package resolves, and the park folder, whose lease reader, ergon
# finder, brief check and checkpoint writer the write fence and the stage block reuse.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "park"))

import brief
import checkpoint
import park
import routing

from common import jsondata
from common.access_matrix import ACTOR_ENV, RUN_BRANCH_ENV, Actor
from common.project_root import local_root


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


def _opinion_run(
    registry: dict,
    stored: Mapping[str, routing.ProviderAliases],
    target: routing.LaunchTarget,
    project_root: Path | None,
    prompt: str | None,
) -> routing.OpinionRun:
    """What a launch sends beside the carrier's own command: the model with an alias replaced by its concrete id."""
    model = routing.resolve_opinion_model(registry, stored, target.carrier, target.model, project_root)
    return routing.OpinionRun(model=model, effort=target.effort, prompt=prompt)


def build_command(
    registry: dict,
    stored: Mapping[str, routing.ProviderAliases],
    target: routing.LaunchTarget,
    project_root: Path | None,
    *,
    prompt: str | None = None,
) -> list[str]:
    """The argv that starts ``target`` read-only: an alias replaced by its concrete id, then the carrier's own command.

    An alias with no concrete id refuses the build (``UnresolvedAliasError``), dry run or not: the
    carrier is never sent a name it rejects (ADR 0024/D16). ``prompt`` rides as the last argument
    unless the row feeds it on stdin.
    """
    run = _opinion_run(registry, stored, target, project_root, prompt)
    return routing.carrier_command(registry, target.carrier, project_root, run)


def build_write_command(
    registry: dict,
    stored: Mapping[str, routing.ProviderAliases],
    target: routing.LaunchTarget,
    project_root: Path | None,
    *,
    prompt: str | None = None,
) -> list[str]:
    """The argv that starts ``target`` where it may write: ``build_command``'s, on the row's write fence.

    A carrier whose row declares no write fence refuses the build (``routing.LaunchModeError``): it is
    offered read-only. Where the launch may run, a job worktree under its lease, is
    ``check_write_launch``'s question, not this function's.
    """
    run = _opinion_run(registry, stored, target, project_root, prompt)
    return routing.carrier_command(registry, target.carrier, project_root, run, routing.WRITE_MODE)


def feeds_prompt_on_stdin(registry: dict, carrier: str, project_root: Path | None) -> bool:
    """Whether the carrier's row takes the prompt on stdin rather than as an argument."""
    return str(routing.provider_row(registry, carrier, project_root).get("prompt", "argv")) == "stdin"


def _enabled(table: object) -> set[str]:
    """The keys an environment table switches on: a JSON object of name to ``true``, so an overlay adds by key."""
    return {key for key, value in table.items() if value is True} if isinstance(table, dict) else set()


def allowed_environment(
    env: Mapping[str, str], registry: dict, carrier: str, project_root: Path | None
) -> dict[str, str]:
    """The variables of ``env`` a second opinion's ``carrier`` may receive; names match case-sensitively.

    Allowed are the registry's ``opinion_env`` table (``names``, ``prefixes``), which every carrier
    gets, and what the carrier's own row adds (``env_names``, ``env_prefixes``). Everything else is
    left out, so a registry with neither passes nothing.
    """
    row = routing.provider_row(registry, carrier, project_root)
    common = registry.get("opinion_env")
    common = common if isinstance(common, dict) else {}
    names = _enabled(common.get("names")) | _enabled(row.get("env_names"))
    prefixes = tuple(_enabled(common.get("prefixes")) | _enabled(row.get("env_prefixes")))
    return {name: value for name, value in env.items() if name in names or name.startswith(prefixes)}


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


# --------------------------------------------------------------------------------------
# a write-capable launch runs only in a job worktree, under its lease (R2)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class JobWorktree:
    """The job worktree a write-capable launch runs in: its folder, and the athlos whose lease it holds."""

    root: Path
    ergon_id: str
    number: int

    @property
    def unit(self) -> str:
        """The athlos id, ``<ergon id>.<number>``."""
        return park.athlos_id_of(self.ergon_id, self.number)


def lease_context(now: float) -> park.LeaseContext:
    """What a lease is judged against: ``now`` (the caller reads the clock), the stale threshold and this machine."""
    return park.LeaseContext(now=now, stale_hours=park._texts()["stale_after_hours"], machine=park._machine_label())


def _holds(root: Path, worktree: str) -> bool:
    """Whether a lease naming ``worktree`` covers ``root``: the same folder, or one inside it."""
    return bool(worktree) and root.resolve().is_relative_to(Path(worktree).resolve())


def job_worktree(root: Path, context: park.LeaseContext) -> JobWorktree:
    """The job worktree ``root`` is, once its athlos lease is live and names it.

    Raises:
        routing.LaunchModeError: ``root`` is not a job worktree (the main checkout is not), or no live
            lease of its athlos names it. Both say what to do: the worktree it needs, or the lease to take.
    """
    texts = routing.launch_error_texts()
    try:
        unit = park.active_unit(root, park._texts())
        if unit is None:
            raise routing.LaunchModeError(jsondata.fill(texts["not_job_worktree"], {"root": root}))
        ergon, ergon_id, number = unit
        folder = park.athlos_folder(ergon, number)
        lease = park.read_lease(folder, park._texts()) if folder is not None else None
    except park.ParkError as exc:
        raise routing.LaunchModeError(str(exc)) from exc
    if lease is None or park.lease_is_stale(lease, context) or not _holds(root, lease.holder.worktree):
        holder = lease.holder.label() if lease is not None else "no lease"
        values = {"root": root, "unit": park.athlos_id_of(ergon_id, number), "holder": holder}
        values |= {"ergon": ergon_id, "number": number}
        raise routing.LaunchModeError(jsondata.fill(texts["lease_not_held"], values))
    return JobWorktree(root, ergon_id, number)


def check_write_launch(registry: dict, carrier: str, root: Path, context: park.LeaseContext) -> JobWorktree:
    """Refuse a write-capable launch of ``carrier`` unless it can be fenced and ``root`` is its job worktree.

    The carrier's fence is asked first: one that declares none is offered read-only wherever it runs,
    so naming a worktree for it would send the caller to a place that cannot help.

    Raises:
        routing.LaunchModeError: the carrier declares no write fence; ``root`` is not a job worktree; or no
            live lease of its athlos names it.
    """
    routing.write_fence(registry, carrier, root)
    return job_worktree(root, context)


def carried_environment(env: Mapping[str, str], actor: Actor, run_branch: str | None) -> dict[str, str]:
    """``env`` with the actor's access matrix carried: the actor, and an autonomous run's own branch.

    A child that inherited another actor's value, or another run's branch, would be judged by the wrong
    matrix row (ADR 0031/D07), so both are set, or the branch removed, rather than left as found.
    """
    carried = dict(env)
    carried[ACTOR_ENV] = actor.value
    if run_branch:
        carried[RUN_BRANCH_ENV] = run_branch
    else:
        carried.pop(RUN_BRANCH_ENV, None)
    return carried


# --------------------------------------------------------------------------------------
# a launch on another carrier than the session's own is disclosed (R6)
# --------------------------------------------------------------------------------------


def substitution_reason(mode: str, dispatch_id: str, target: str) -> str:
    """The reason line of a selection made in ``mode``: the dispatch named, the target named, or the best row."""
    return jsondata.fill(routing.launch_texts()["reasons"][mode], {"id": dispatch_id, "target": target})


def substitution_notice(session_carrier: str | None, carrier: str, model: str | None, reason: str) -> str | None:
    """The one line that discloses a launch on ``carrier``, or ``None`` when it is the session's own.

    ``model`` is the one that served, or that will serve; the carrier's own default, or one it did not
    confirm, reads ``unknown``. A session whose carrier is not known cannot be said to be substituted.
    """
    if session_carrier is None or carrier == session_carrier:
        return None
    texts = routing.launch_texts()
    values = {"carrier": carrier, "model": model or texts["unknown_model"], "session": session_carrier}
    return jsondata.fill(texts["notice"], {**values, "reason": reason})


# --------------------------------------------------------------------------------------
# the evaluation row: one per call, appended, never edited, no timestamp (R10)
# --------------------------------------------------------------------------------------

#: The file of the rows, beside the developer's other local data; the order of its lines is the timeline.
EVALUATIONS_FILE = "dispatch-evaluations.jsonl"


@dataclass(frozen=True)
class EvaluationRow:
    """What one call cost and what served it; no field is a time of day.

    ``tokens`` is ``None`` when the carrier reported none, and ``wall_ms`` is a duration, not a timestamp.
    The outcome of the call is a separate row with the same ``call_id``, appended later (ADR 0034/D08).
    """

    call_id: str
    operation: str
    role: str
    target_kind: str
    carrier: str
    model: str
    effort: str | None
    tokens: int | None
    context_bytes: int
    wall_ms: int


def evaluations_path(project_root: Path) -> Path:
    """Where a checkout's evaluation rows live: ``<dev root>/.local/dispatch-evaluations.jsonl``."""
    return local_root(project_root) / EVALUATIONS_FILE


def render_row(row: EvaluationRow) -> str:
    """One row as one compact JSON line, the fields in their declared order."""
    return json.dumps(dataclasses.asdict(row), ensure_ascii=False, separators=(",", ":"))


def append_evaluation(row: EvaluationRow, path: Path) -> None:
    """Add ``row`` as the file's last line; what is there is never rewritten.

    The line goes out in one write to a file opened for appending. A file whose last line was torn by an
    interrupted write is not continued on that line: the fragment is ended first, so it stays its own
    unreadable line and the new row is whole.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    line = render_row(row).encode("utf-8") + b"\n"
    descriptor = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        size = os.fstat(descriptor).st_size
        if size > 0 and os.pread(descriptor, 1, size - 1) != b"\n":
            line = b"\n" + line
        os.write(descriptor, line)
    finally:
        os.close(descriptor)


def read_evaluations(path: Path) -> list[EvaluationRow]:
    """The call rows of ``path`` in file order; a missing file has none.

    The bytes are read as UTF-8 with an undecodable one as U+FFFD, and split on the newline alone: an
    interrupted write may cut a character in two. A line that is not JSON is skipped: an interrupted
    write leaves at most one fragment, at the end, and the rows before it stay readable. An outcome row
    (it carries an ``outcome``) is another reader's. Any other row must be a whole call row.

    Raises:
        ValueError: a line is valid JSON but neither an outcome row nor a call row with every field.
    """
    if not path.is_file():
        return []
    fields = [field.name for field in dataclasses.fields(EvaluationRow)]
    rows: list[EvaluationRow] = []
    for number, line in enumerate(decoded(path.read_bytes()).split("\n"), start=1):
        try:
            document = json.loads(line)
        except ValueError:
            continue
        if not isinstance(document, dict) or "outcome" in document:
            continue
        if list(document) != fields:
            raise ValueError(f"{path}: line {number} is not an evaluation row: its fields are {list(document)}")
        rows.append(EvaluationRow(**document))
    return rows


# --------------------------------------------------------------------------------------
# the read-only stage's bounded block, and the files a call leaves (R8)
# --------------------------------------------------------------------------------------


class StageBlockError(ValueError):
    """A read-only stage's block is missing or malformed; ``problems`` names each break, ``raw`` keeps the answer.

    ``raw`` is the file the unparsed answer was kept in, and is empty until the call that read the block
    has written it.
    """

    def __init__(self, problems: Sequence[str], call_id: str = "", raw: Path | None = None) -> None:
        self.problems = tuple(problems)
        self.call_id = call_id
        self.raw = raw
        summary = routing.launch_texts()["block_errors"]["summary"]
        joined = "; ".join(self.problems)
        if raw is None:
            super().__init__(joined)
        else:
            values = {"call_id": call_id, "count": len(self.problems), "raw": raw, "problems": joined}
            super().__init__(jsondata.fill(summary, values))


@dataclass(frozen=True)
class StageBlock:
    """The two parts of a stage's block: the report text, and the checkpoint it carries, parsed."""

    report: str
    checkpoint: checkpoint.Checkpoint


def _read_checkpoint_part(text: str) -> checkpoint.Checkpoint:
    """The block's checkpoint part as a checkpoint.

    Raises:
        StageBlockError: a section is missing (each named), or the header or the body breaks the format.
    """
    texts = routing.launch_texts()["block_errors"]
    spec = checkpoint._texts()
    sections = list(spec["sections"])
    present = {line[3:].strip() for line in text.split("\n") if line.startswith("## ")}
    if missing := [name for name in sections if name not in present]:
        values = {"sections": ", ".join(sections)}
        fill = jsondata.fill
        raise StageBlockError([fill(texts["checkpoint_section"], {**values, "name": name}) for name in missing])
    try:
        return checkpoint.parse_checkpoint(text, "<stage block>", spec)
    except park.ParkError as exc:
        raise StageBlockError([jsondata.fill(texts["checkpoint_invalid"], {"reason": exc})]) from exc


def parse_stage_block(output: str) -> StageBlock:
    """The block a read-only stage ended its answer with: the last opening line, to the first closing line after it.

    The report between the opening line and the checkpoint line must follow the report contract
    (``brief.check_report``), and the checkpoint after it must hold the five sections and a valid header.

    Raises:
        StageBlockError: no block, an unclosed one, no checkpoint line, a report that breaks its contract
            (each missing section named), or a checkpoint with a missing section or an invalid header.
    """
    fences = routing.launch_texts()["block"]
    texts = routing.launch_texts()["block_errors"]
    lines = output.replace("\r\n", "\n").split("\n")
    opens = [index for index, line in enumerate(lines) if line.strip() == fences["begin"]]
    if not opens:
        raise StageBlockError([jsondata.fill(texts["no_block"], fences)])
    closes = [index for index in range(opens[-1] + 1, len(lines)) if lines[index].strip() == fences["end"]]
    if not closes:
        raise StageBlockError([jsondata.fill(texts["unterminated"], fences)])
    inner = lines[opens[-1] + 1 : closes[0]]
    split = [index for index, line in enumerate(inner) if line.strip() == fences["checkpoint"]]
    if not split:
        raise StageBlockError([jsondata.fill(texts["no_checkpoint_part"], fences)])
    report = "\n".join(inner[: split[0]]).strip("\n")
    problems: list[str] = []
    try:
        brief.check_report(report, brief._texts())
    except brief.BriefError as exc:
        problems.extend(exc.problems)
    parsed = None
    try:
        parsed = _read_checkpoint_part("\n".join(inner[split[0] + 1 :]).strip("\n"))
    except StageBlockError as exc:
        problems.extend(exc.problems)
    if problems or parsed is None:
        raise StageBlockError(problems)
    return StageBlock(report, parsed)


@dataclass(frozen=True)
class CallRequest:
    """One routed call: what to ask of whom, and what the stage it serves is called.

    ``call_id`` names the call everywhere it leaves a trace: its report, its row, its stage's checkpoint
    session. ``expects_block`` says the answer ends with a stage block the layer writes the report and
    the checkpoint from; ``unit`` and ``parent`` are that checkpoint's athlos and its head's checkpoint
    path (``—`` for none).
    """

    call_id: str
    operation: str
    target: routing.LaunchTarget
    prompt: str
    role: str = ""
    mode: str = routing.READ_ONLY_MODE
    target_kind: str = "headless"
    expects_block: bool = False
    unit: str = "—"
    parent: str = "—"


@dataclass(frozen=True)
class Site:
    """Where and as whom a call runs: the folder it starts in, its environment, and where its files go.

    ``root`` is the project root the carrier starts in (the job worktree for a write-capable call);
    ``report_dir`` is the carrier's ``report_dir`` under it, resolved by the caller; ``evaluations`` is the
    rows file (``evaluations_path``); ``lease`` is the clock a lease is judged by (``lease_context``).
    """

    root: Path
    report_dir: Path
    evaluations: Path
    env: Mapping[str, str]
    lease: park.LeaseContext
    actor: Actor = Actor.DEVELOPER
    run_branch: str | None = None


@dataclass(frozen=True)
class CallResult:
    """What a call left: the exit status, the report file, the stage's checkpoint if there was one, and the row."""

    call_id: str
    returncode: int
    report: Path
    checkpoint: Path | None
    row: EvaluationRow


def new_call_id() -> str:
    """A fresh ``call_id``: ``call-`` and ten hex digits. Not a time and not a count, so no clock or race decides it."""
    return f"call-{os.urandom(5).hex()}"


def _create(path: Path, text: str) -> Path:
    """Create ``path`` with ``text``; a file already there is never replaced (a ``call_id`` is used once)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(text.rstrip("\n") + "\n")
    return path


def _stage_checkpoint(request: CallRequest, block: StageBlock, report: Path, site: Site) -> Path:
    """Write the stage's checkpoint: the block's own, with the facts the layer knows set from the call.

    The session is the call's id and the layer writes it for the stage, so the one writer is that session;
    the harness, the unit, the parent and the report path are the call's, never the stage's word for them.
    """
    texts = checkpoint._texts()
    shown = report.relative_to(site.root).as_posix() if report.is_relative_to(site.root) else str(report)
    header = dataclasses.replace(
        block.checkpoint.header,
        session=request.call_id,
        harness=request.target.carrier,
        unit=request.unit,
        parent=request.parent,
        report=shown,
    )
    text = checkpoint.render_checkpoint(checkpoint.Checkpoint(header, block.checkpoint.body), texts)
    return checkpoint.write_checkpoint(text, request.call_id, site.root, texts)


def _served_model(block: StageBlock | None) -> str | None:
    """The model the stage's own checkpoint names, or ``None`` when it names none or there was no block."""
    if block is None:
        return None
    model = block.checkpoint.header.model
    return None if model == checkpoint._texts()["empty_value"] else model


def evaluation_row(
    request: CallRequest, served_model: str | None, wall_ms: int, tokens: int | None = None
) -> EvaluationRow:
    """The row of one call: the target as asked, the model as confirmed (``unknown`` when it was not), the cost."""
    unknown = routing.launch_texts()["unknown_model"]
    return EvaluationRow(
        call_id=request.call_id,
        operation=request.operation,
        role=request.role,
        target_kind=request.target_kind,
        carrier=request.target.carrier,
        model=served_model or unknown,
        effort=request.target.effort,
        tokens=tokens,
        context_bytes=len(request.prompt.encode("utf-8")),
        wall_ms=wall_ms,
    )


def call(
    request: CallRequest,
    registry: dict,
    stored: Mapping[str, routing.ProviderAliases],
    site: Site,
) -> CallResult:
    """Run one routed call and leave what it owes: the report file, the stage's checkpoint, the evaluation row.

    A write-capable call is checked first (``check_write_launch``) and its child carries the actor's access
    matrix. The answer lands in ``<report_dir>/<call_id>.md``: the carrier's output, or for a stage that
    expects a block the report part of it, with the checkpoint part written as the stage's checkpoint.
    The row is appended once the answer is filed, whatever the exit status; a block that is malformed
    keeps the raw answer in ``<call_id>.raw.md`` beside where the report would be, appends the row, and raises.

    Raises:
        routing.LaunchModeError: the mode is unknown, the carrier has no write fence, or the launch is not in
            its job worktree under a live lease.
        OSError: the carrier could not be started (no file is written), or the call_id already has a file.
        StageBlockError: the stage's block is missing or malformed.
    """
    write = request.mode == routing.WRITE_MODE
    if write:
        check_write_launch(registry, request.target.carrier, site.root, site.lease)
    build = build_write_command if write else build_command
    command = build(registry, stored, request.target, site.root, prompt=request.prompt)
    env = carried_environment(site.env, site.actor, site.run_branch) if write else dict(site.env)
    carrier = request.target.carrier
    stdin_text = request.prompt if feeds_prompt_on_stdin(registry, carrier, site.root) else None
    for taken in (site.report_dir / f"{request.call_id}.md", site.report_dir / f"{request.call_id}.raw.md"):
        if taken.exists():
            raise FileExistsError(f"call {request.call_id} already has {taken}; a call_id is used once")
    started = time.monotonic()
    completed = run(command, site.root, env, stdin_text)
    wall_ms = round((time.monotonic() - started) * 1000)
    block: StageBlock | None = None
    if request.expects_block:
        try:
            block = parse_stage_block(completed.output)
        except StageBlockError as exc:
            raw = _create(site.report_dir / f"{request.call_id}.raw.md", completed.output)
            append_evaluation(evaluation_row(request, None, wall_ms), site.evaluations)
            raise StageBlockError(exc.problems, request.call_id, raw) from exc
    report = _create(site.report_dir / f"{request.call_id}.md", block.report if block else completed.output)
    row = evaluation_row(request, _served_model(block), wall_ms)
    append_evaluation(row, site.evaluations)
    stage = _stage_checkpoint(request, block, report, site) if block else None
    return CallResult(request.call_id, completed.returncode, report, stage, row)
