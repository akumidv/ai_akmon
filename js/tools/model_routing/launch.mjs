/**
 * The launch layer: build a carrier's command for a target, run it, and keep what the call leaves
 * (ADR 0034/D09) — the JavaScript twin of `tools/model_routing/launch.py` (ADR 0020 D01). The Python
 * module is the spec: the same input gives the same argv, the same output, the same files and the
 * same exit status; its docstring carries the four rules this module keeps around the run — a
 * write-capable launch only in a job worktree under its lease, a substitution disclosed in one line,
 * every answer a file named by the call's `call_id`, one evaluation row per call.
 *
 * Every process that starts another carrier — the second opinion, a dispatch, a measurement run —
 * goes through here, so the target grammar, the alias resolution, the effort check and the argv
 * have one owner (`routing.mjs`) and the run itself has one more (this module). It holds no policy
 * of its own and reads no configuration; the caller passes in everything it needs.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - Python raises `OSError` when a command cannot be started; here `run` throws `LaunchStartError`
 *   whose message is the reason spelled as Python's `OSError` is for the common causes;
 * - a signal-killed child is a negative return code, as in Python;
 * - `spawnSync` takes the options as one object, and `buildCommand` and `buildWriteCommand` take their
 *   target, project root and prompt as one request object where the Python takes them as separate
 *   parameters;
 * - the data a function reads (`agents.json`, `runtime.json`) is passed in as its first parameters,
 *   where the Python reads it on the call; `call` takes its request and its site as one object;
 * - a dataclass becomes a frozen class whose constructor takes its fields as one object; an
 *   evaluation row is written with the snake_case keys the Python writes, byte for byte;
 * - a call that finds its `call_id` already used throws `LaunchStartError`, where the Python raises
 *   `FileExistsError` (an `OSError`).
 */

import { randomBytes } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import { dirname } from "node:path";
import { spawnSync } from "node:child_process";

import { ACTOR_ENV, ACTORS, RUN_BRANCH_ENV } from "../../common/access_matrix.mjs";
import { fill } from "../../common/jsondata.mjs";
import { isRelativeTo, localRoot, resolvePath } from "../../common/project_root.mjs";
import { dictGet, isDict, isFile, pyPath, pyStr, pyStrip, universalNewlines } from "../../common/pyvalue.mjs";
import { briefTexts, checkReport, BriefError } from "../park/brief.mjs";
import { checkpointTexts, parseCheckpoint, renderCheckpoint, writeCheckpoint } from "../park/checkpoint.mjs";
import {
  ParkError,
  activeUnit,
  athlosFolder,
  athlosIdOf,
  holderLabel,
  leaseIsStale,
  parkTexts,
  readLease,
} from "../park/park.mjs";
import {
  LaunchModeError,
  READ_ONLY_MODE,
  WRITE_MODE,
  carrierCommand,
  providerRow,
  resolveOpinionModel,
  writeFence,
} from "./routing.mjs";

/** @typedef {import("./routing.mjs").AgentsData} AgentsData */
/** @typedef {import("./routing.mjs").LaunchTarget} LaunchTarget */
/** @typedef {import("./routing.mjs").ProviderAliases} ProviderAliases */
/** @typedef {import("../../common/pyvalue.mjs").Json} Json */

/** What one run produced: the carrier's output (its stderr after a `[stderr]` marker) and its exit status. */
export class Completed {
  /**
   * @param {string} output
   * @param {number} returncode
   */
  constructor(output, returncode) {
    this.output = output;
    this.returncode = returncode;
    Object.freeze(this);
  }
}

/** A command could not be started; the message is the reason, spelled as Python's `OSError` spells it. */
export class LaunchStartError extends Error {
  /** @param {string} message */
  constructor(message) {
    super(message);
    this.name = "LaunchStartError";
  }
}

/**
 * The reason `spawnSync` could not start a command, spelled as Python's `OSError` is for the common causes.
 * @param {Error & {code?: string}} error
 * @param {string} command
 * @returns {string}
 */
function _startReason(error, command) {
  if (error.code === "ENOENT") {
    return `[Errno 2] No such file or directory: '${command}'`;
  }
  if (error.code === "EACCES") {
    return `[Errno 13] Permission denied: '${command}'`;
  }
  return error.message;
}

/**
 * What a launch sends beside the carrier's own command: the model with an alias replaced by its concrete id.
 * @param {AgentsData} data
 * @param {Json} registry
 * @param {Record<string, ProviderAliases>} stored
 * @param {{target: LaunchTarget, projectRoot: string | null, prompt: string | null}} request
 * @returns {{model: string | null, effort: string | null, prompt: string | null}}
 */
function _opinionRun(data, registry, stored, { target, projectRoot, prompt }) {
  const model = resolveOpinionModel(data, registry, stored, target.carrier, target.model, projectRoot);
  return { model, effort: target.effort, prompt };
}

/**
 * The argv that starts `target` read-only: an alias replaced by its concrete id, then the carrier's own command.
 *
 * An alias with no concrete id refuses the build (`UnresolvedAliasError`), dry run or not: the
 * carrier is never sent a name it rejects (ADR 0024/D16). `prompt` rides as the last argument
 * unless the row feeds it on stdin.
 * @param {AgentsData} data the parsed `tools/model_routing/agents.json`
 * @param {import("../../common/runtime.mjs").RuntimeData} runtimeData the parsed `common/runtime.json`
 * @param {Json} registry
 * @param {Record<string, ProviderAliases>} stored
 * @param {{target: LaunchTarget, projectRoot: string | null, prompt?: string | null}} request
 * @returns {string[]}
 */
export function buildCommand(data, runtimeData, registry, stored, { target, projectRoot, prompt = null }) {
  const run = _opinionRun(data, registry, stored, { target, projectRoot, prompt });
  return carrierCommand(data, runtimeData, registry, target.carrier, projectRoot, run);
}

/**
 * The argv that starts `target` where it may write: `buildCommand`'s, on the row's write fence.
 *
 * A carrier whose row declares no write fence refuses the build (`LaunchModeError`): it is offered
 * read-only. Where the launch may run, a job worktree under its lease, is `checkWriteLaunch`'s
 * question, not this function's.
 * @param {AgentsData} data
 * @param {import("../../common/runtime.mjs").RuntimeData} runtimeData
 * @param {Json} registry
 * @param {Record<string, ProviderAliases>} stored
 * @param {{target: LaunchTarget, projectRoot: string | null, prompt?: string | null}} request
 * @returns {string[]}
 */
export function buildWriteCommand(data, runtimeData, registry, stored, { target, projectRoot, prompt = null }) {
  const run = _opinionRun(data, registry, stored, { target, projectRoot, prompt });
  return carrierCommand(data, runtimeData, registry, target.carrier, projectRoot, { ...run, mode: WRITE_MODE });
}

/**
 * Whether the carrier's row takes the prompt on stdin rather than as an argument.
 * @param {AgentsData} data
 * @param {Json} registry
 * @param {string} carrier
 * @param {string | null} projectRoot
 * @returns {boolean}
 */
export function feedsPromptOnStdin(data, registry, carrier, projectRoot) {
  return pyStr(dictGet(providerRow(data, registry, carrier, projectRoot), "prompt", "argv")) === "stdin";
}

/**
 * The keys an environment table switches on: a JSON object of name to `true`, so an overlay adds by key.
 * @param {Json} table
 * @returns {string[]}
 */
function _enabled(table) {
  return isDict(table) ? Object.keys(table).filter((key) => dictGet(table, key) === true) : [];
}

/**
 * The variables of `env` a second opinion's `carrier` may receive; names match case-sensitively.
 *
 * Allowed are the registry's `opinion_env` table (`names`, `prefixes`), which every carrier gets,
 * and what the carrier's own row adds (`env_names`, `env_prefixes`). Everything else is left out,
 * so a registry with neither passes nothing.
 * @param {AgentsData} data the parsed `tools/model_routing/agents.json`
 * @param {Record<string, string | undefined>} env
 * @param {Json} registry
 * @param {string} carrier
 * @param {string | null} projectRoot
 * @returns {Record<string, string>}
 */
export function allowedEnvironment(data, env, registry, carrier, projectRoot) {
  const row = providerRow(data, registry, carrier, projectRoot);
  const table = dictGet(registry, "opinion_env");
  const common = isDict(table) ? table : {};
  const names = new Set([..._enabled(dictGet(common, "names")), ..._enabled(dictGet(row, "env_names"))]);
  const prefixes = [..._enabled(dictGet(common, "prefixes")), ..._enabled(dictGet(row, "env_prefixes"))];
  /** @type {Array<[string, string]>} */
  const kept = [];
  for (const [name, value] of Object.entries(env)) {
    if (value !== undefined && (names.has(name) || prefixes.some((prefix) => name.startsWith(prefix)))) {
      kept.push([name, value]);
    }
  }
  return Object.fromEntries(kept);
}

/**
 * Start `command` in `cwd` and wait for it; `LaunchStartError` says it could not be started.
 *
 * `stdinText` is fed to a carrier that reads its prompt there. Otherwise stdin is the null device,
 * which is EOF: a prompt that travels as an argument leaves the carrier no use for stdin, and an
 * inherited open pipe can hold one forever (`opencode run` does).
 * @param {string[]} command
 * @param {string} cwd
 * @param {Record<string, string | undefined>} env
 * @param {string | null} [stdinText]
 * @returns {Completed}
 */
export function run(command, cwd, env, stdinText = null) {
  const onStdin = stdinText !== null;
  const completed = spawnSync(command[0], command.slice(1), {
    cwd,
    env,
    encoding: "utf8",
    maxBuffer: Infinity,
    ...(onStdin ? { input: stdinText, stdio: ["pipe", "pipe", "pipe"] } : { stdio: ["ignore", "pipe", "pipe"] }),
  });
  // A child that exits without reading its stdin is not a failure to start (Python's `communicate`
  // swallows the broken pipe the same way).
  if (completed.error && !(onStdin && /** @type {{code?: string}} */ (completed.error).code === "EPIPE")) {
    throw new LaunchStartError(_startReason(completed.error, command[0]));
  }
  // A signal-killed child is a negative return code in Python.
  const returncode =
    completed.status ?? -(/** @type {Record<string, number>} */ (os.constants.signals)[completed.signal ?? ""] ?? 0);
  // Both twins read the pipes as UTF-8 with an undecodable byte as U+FFFD (`encoding: "utf8"`,
  // C120), then with universal newlines: `\r\n` and a lone `\r` arrive as `\n` (C115).
  const stdout = universalNewlines(completed.stdout);
  const stderr = universalNewlines(completed.stderr);
  let output = pyStrip(stdout);
  if (pyStrip(stderr) !== "") {
    output = pyStrip(`${output}\n\n[stderr]\n${pyStrip(stderr)}`);
  }
  return new Completed(output, returncode);
}

// --------------------------------------------------------------------------------------
// a write-capable launch runs only in a job worktree, under its lease (R2)
// --------------------------------------------------------------------------------------

/**
 * The job worktree a write-capable launch runs in: its folder, and the athlos whose lease it holds.
 */
export class JobWorktree {
  /**
   * @param {string} root
   * @param {string} ergonId
   * @param {number} number
   */
  constructor(root, ergonId, number) {
    this.root = root;
    this.ergonId = ergonId;
    this.number = number;
    Object.freeze(this);
  }

  /** The athlos id, `<ergon id>.<number>`. */
  get unit() {
    return athlosIdOf(this.ergonId, this.number);
  }
}

/**
 * What a lease is judged against: `now` (the caller reads the clock, in epoch seconds), the stale
 * threshold and this machine.
 * @param {number} now
 * @returns {import("../park/park.mjs").LeaseContext}
 */
export function leaseContext(now) {
  return { now, staleHours: parkTexts().stale_after_hours, machine: os.hostname() };
}

/**
 * Whether a lease naming `worktree` covers `root`: the same folder, or one inside it.
 * @param {string} root
 * @param {string} worktree
 * @returns {boolean}
 */
function _holds(root, worktree) {
  return worktree !== "" && isRelativeTo(resolvePath(root), resolvePath(worktree));
}

/**
 * The unit a job worktree is, and the lease of its athlos (`null` when none is held).
 * @param {AgentsData} data
 * @param {string} root
 * @param {import("../park/park.mjs").ParkData} parked
 * @returns {{unit: NonNullable<ReturnType<typeof activeUnit>>, lease: import("../park/park.mjs").Lease | null}}
 * @throws {LaunchModeError} `root` is not a job worktree, or a park record cannot be read
 */
function _unitAndLease(data, root, parked) {
  try {
    const unit = activeUnit(root, parked);
    if (unit === null) {
      throw new LaunchModeError(fill(data.launch_errors.not_job_worktree, { root }));
    }
    const folder = athlosFolder(unit.ergon, unit.number);
    return { unit, lease: folder === null ? null : readLease(folder, parked) };
  } catch (exc) {
    if (exc instanceof ParkError) {
      const refused = new LaunchModeError(exc.message);
      refused.cause = exc;
      throw refused;
    }
    throw exc;
  }
}

/**
 * The job worktree `root` is, once its athlos lease is live and names it.
 * @param {AgentsData} data
 * @param {string} root
 * @param {import("../park/park.mjs").LeaseContext} context
 * @returns {JobWorktree}
 * @throws {LaunchModeError} `root` is not a job worktree (the main checkout is not), or no live lease
 *   of its athlos names it; both say what to do: the worktree it needs, or the lease to take
 */
export function jobWorktree(data, root, context) {
  const texts = data.launch_errors;
  const parked = parkTexts();
  const { unit, lease } = _unitAndLease(data, root, parked);
  if (lease === null || leaseIsStale(lease, context) || !_holds(root, lease.holder.worktree)) {
    throw new LaunchModeError(
      fill(texts.lease_not_held, {
        root,
        unit: athlosIdOf(unit.ergonId, unit.number),
        holder: lease === null ? "no lease" : holderLabel(lease.holder),
        ergon: unit.ergonId,
        number: String(unit.number),
      }),
    );
  }
  const found = unit;
  return new JobWorktree(root, found.ergonId, found.number);
}

/**
 * Refuse a write-capable launch of `carrier` unless it can be fenced and `root` is its job worktree.
 *
 * The carrier's fence is asked first: one that declares none is offered read-only wherever it runs,
 * so naming a worktree for it would send the caller to a place that cannot help.
 * @param {AgentsData} data
 * @param {Json} registry
 * @param {string} carrier
 * @param {string} root
 * @param {import("../park/park.mjs").LeaseContext} context
 * @returns {JobWorktree}
 * @throws {LaunchModeError} the carrier declares no write fence; `root` is not a job worktree; or no
 *   live lease of its athlos names it
 */
export function checkWriteLaunch(data, registry, carrier, root, context) {
  writeFence(data, registry, carrier, root);
  return jobWorktree(data, root, context);
}

/**
 * `env` with the actor's access matrix carried: the actor, and an autonomous run's own branch.
 *
 * A child that inherited another actor's value, or another run's branch, would be judged by the
 * wrong matrix row (ADR 0031/D07), so both are set, or the branch removed, rather than left as found.
 * @param {Record<string, string | undefined>} env
 * @param {string} actor
 * @param {string | null} runBranch
 * @returns {Record<string, string | undefined>}
 */
export function carriedEnvironment(env, actor, runBranch) {
  const carried = { ...env };
  carried[ACTOR_ENV] = actor;
  if (runBranch) {
    carried[RUN_BRANCH_ENV] = runBranch;
  } else {
    delete carried[RUN_BRANCH_ENV];
  }
  return carried;
}

// --------------------------------------------------------------------------------------
// a launch on another carrier than the session's own is disclosed (R6)
// --------------------------------------------------------------------------------------

/**
 * The reason line of a selection made in `mode`: the dispatch named, the target named, or the best row.
 * @param {AgentsData} data
 * @param {string} mode
 * @param {string} dispatchId
 * @param {string} target
 * @returns {string}
 */
export function substitutionReason(data, mode, dispatchId, target) {
  return fill(data.launch.reasons[mode], { id: dispatchId, target });
}

/**
 * The one line that discloses a launch on `carrier`, or `null` when it is the session's own.
 *
 * `model` is the one that served, or that will serve; the carrier's own default, or one it did not
 * confirm, reads `unknown`. A session whose carrier is not known cannot be said to be substituted.
 * @param {AgentsData} data
 * @param {string | null} sessionCarrier
 * @param {string} carrier
 * @param {string | null} model
 * @param {string} reason
 * @returns {string | null}
 */
export function substitutionNotice(data, sessionCarrier, carrier, model, reason) {
  if (sessionCarrier === null || carrier === sessionCarrier) {
    return null;
  }
  const texts = data.launch;
  return fill(texts.notice, {
    carrier,
    model: model || texts.unknown_model,
    session: sessionCarrier,
    reason,
  });
}

// --------------------------------------------------------------------------------------
// the evaluation row: one per call, appended, never edited, no timestamp (R10)
// --------------------------------------------------------------------------------------

/** The file of the rows, beside the developer's other local data; the order of its lines is the timeline. */
export const EVALUATIONS_FILE = "dispatch-evaluations.jsonl";

/** The fields of a row as the file spells them, in their declared order. */
const ROW_FIELDS = [
  "call_id",
  "operation",
  "role",
  "target_kind",
  "carrier",
  "model",
  "effort",
  "tokens",
  "context_bytes",
  "wall_ms",
];

/**
 * What one call cost and what served it; no field is a time of day. `tokens` is `null` when the
 * carrier reported none, and `wallMs` is a duration, not a timestamp.
 */
export class EvaluationRow {
  /**
   * @param {{callId: string, operation: string, role: string, targetKind: string, carrier: string,
   *   model: string, effort: string | null, tokens: number | null, contextBytes: number, wallMs: number}} fields
   */
  constructor(fields) {
    this.callId = fields.callId;
    this.operation = fields.operation;
    this.role = fields.role;
    this.targetKind = fields.targetKind;
    this.carrier = fields.carrier;
    this.model = fields.model;
    this.effort = fields.effort;
    this.tokens = fields.tokens;
    this.contextBytes = fields.contextBytes;
    this.wallMs = fields.wallMs;
    Object.freeze(this);
  }
}

/**
 * Where a checkout's evaluation rows live: `<dev root>/.local/dispatch-evaluations.jsonl`.
 * @param {string} projectRoot
 * @returns {string}
 */
export function evaluationsPath(projectRoot) {
  return pyPath(localRoot(projectRoot), EVALUATIONS_FILE);
}

/**
 * One row as one compact JSON line, the fields in their declared order.
 * @param {EvaluationRow} row
 * @returns {string}
 */
export function renderRow(row) {
  return JSON.stringify({
    call_id: row.callId,
    operation: row.operation,
    role: row.role,
    target_kind: row.targetKind,
    carrier: row.carrier,
    model: row.model,
    effort: row.effort,
    tokens: row.tokens,
    context_bytes: row.contextBytes,
    wall_ms: row.wallMs,
  });
}

/**
 * Add `row` as the file's last line; what is there is never rewritten.
 *
 * The line goes out in one write to a file opened for appending. A file whose last line was torn by
 * an interrupted write is not continued on that line: the fragment is ended first, so it stays its
 * own unreadable line and the new row is whole.
 * @param {EvaluationRow} row
 * @param {string} path
 */
export function appendEvaluation(row, path) {
  fs.mkdirSync(dirname(path), { recursive: true });
  let line = Buffer.from(`${renderRow(row)}\n`, "utf8");
  const { O_RDWR, O_APPEND, O_CREAT } = fs.constants;
  const descriptor = fs.openSync(path, O_RDWR | O_APPEND | O_CREAT, 0o644);
  try {
    const size = fs.fstatSync(descriptor).size;
    const last = Buffer.alloc(1);
    if (size > 0 && (fs.readSync(descriptor, last, 0, 1, size - 1), last[0] !== 0x0a)) {
      line = Buffer.concat([Buffer.from("\n"), line]);
    }
    fs.writeSync(descriptor, line);
  } finally {
    fs.closeSync(descriptor);
  }
}

/**
 * The call rows of `path` in file order; a missing file has none.
 *
 * The bytes are read as UTF-8 with an undecodable one as U+FFFD, and split on the newline alone: an
 * interrupted write may cut a character in two. A line that is not JSON is skipped: an interrupted
 * write leaves at most one fragment, at the end, and the rows before it stay readable. An outcome row
 * (it carries an `outcome`) is another reader's. Any other row must be a whole call row.
 * @param {string} path
 * @returns {EvaluationRow[]}
 * @throws {Error} a line is valid JSON but neither an outcome row nor a call row with every field
 */
export function readEvaluations(path) {
  if (!isFile(path)) {
    return [];
  }
  /** @type {EvaluationRow[]} */
  const rows = [];
  const lines = universalNewlines(fs.readFileSync(path, "utf8")).split("\n");
  for (const [index, line] of lines.entries()) {
    /** @type {unknown} */
    let document;
    try {
      document = JSON.parse(line);
    } catch {
      continue;
    }
    if (document === null || typeof document !== "object" || Array.isArray(document) || "outcome" in document) {
      continue;
    }
    const keys = Object.keys(document);
    if (keys.join("\u0000") !== ROW_FIELDS.join("\u0000")) {
      throw new Error(`${path}: line ${index + 1} is not an evaluation row: its fields are [${keys.join(", ")}]`);
    }
    const found = /** @type {Record<string, any>} */ (document);
    rows.push(
      new EvaluationRow({
        callId: found.call_id,
        operation: found.operation,
        role: found.role,
        targetKind: found.target_kind,
        carrier: found.carrier,
        model: found.model,
        effort: found.effort,
        tokens: found.tokens,
        contextBytes: found.context_bytes,
        wallMs: found.wall_ms,
      }),
    );
  }
  return rows;
}

// --------------------------------------------------------------------------------------
// the read-only stage's bounded block, and the files a call leaves (R8)
// --------------------------------------------------------------------------------------

/**
 * A read-only stage's block is missing or malformed; `problems` names each break, `raw` keeps the
 * answer. `raw` is the file the unparsed answer was kept in, and is `null` until the call that read
 * the block has written it.
 */
export class StageBlockError extends Error {
  /**
   * @param {AgentsData} data
   * @param {readonly string[]} problems
   * @param {string} [callId]
   * @param {string | null} [raw]
   */
  constructor(data, problems, callId = "", raw = null) {
    const joined = problems.join("; ");
    super(
      raw === null
        ? joined
        : fill(data.launch.block_errors.summary, {
            call_id: callId,
            count: String(problems.length),
            raw,
            problems: joined,
          }),
    );
    this.name = "StageBlockError";
    this.problems = [...problems];
    this.callId = callId;
    this.raw = raw;
  }
}

/**
 * The two parts of a stage's block: the report text, and the checkpoint it carries, parsed.
 * @typedef {{readonly report: string, readonly checkpoint: import("../park/checkpoint.mjs").Checkpoint}} StageBlock
 */

/**
 * The block's checkpoint part as a checkpoint.
 * @param {AgentsData} data
 * @param {string} text
 * @returns {import("../park/checkpoint.mjs").Checkpoint}
 * @throws {StageBlockError} a section is missing (each named), or the header or the body breaks the format
 */
function _readCheckpointPart(data, text) {
  const texts = data.launch.block_errors;
  const spec = checkpointTexts();
  const sections = [...spec.sections];
  const present = new Set(
    text
      .split("\n")
      .filter((line) => line.startsWith("## "))
      .map((line) => line.slice(3).trim()),
  );
  const missing = sections.filter((name) => !present.has(name));
  if (missing.length > 0) {
    throw new StageBlockError(
      data,
      missing.map((name) => fill(texts.checkpoint_section, { sections: sections.join(", "), name })),
    );
  }
  try {
    return parseCheckpoint(text, "<stage block>", spec);
  } catch (exc) {
    if (exc instanceof ParkError) {
      throw new StageBlockError(data, [fill(texts.checkpoint_invalid, { reason: exc.message })], "", null);
    }
    throw exc;
  }
}

/**
 * The block a read-only stage ended its answer with: the last opening line, to the first closing line
 * after it.
 *
 * The report between the opening line and the checkpoint line must follow the report contract
 * (`checkReport`), and the checkpoint after it must hold the five sections and a valid header.
 * @param {AgentsData} data
 * @param {string} output
 * @returns {StageBlock}
 * @throws {StageBlockError} no block, an unclosed one, no checkpoint line, a report that breaks its
 *   contract (each missing section named), or a checkpoint with a missing section or an invalid header
 */
export function parseStageBlock(data, output) {
  const fences = data.launch.block;
  const texts = data.launch.block_errors;
  const lines = output.replaceAll("\r\n", "\n").split("\n");
  const opens = lines.flatMap((line, index) => (line.trim() === fences.begin ? [index] : []));
  if (opens.length === 0) {
    throw new StageBlockError(data, [fill(texts.no_block, fences)]);
  }
  const from = /** @type {number} */ (opens.at(-1));
  const closes = lines.flatMap((line, index) => (index > from && line.trim() === fences.end ? [index] : []));
  if (closes.length === 0) {
    throw new StageBlockError(data, [fill(texts.unterminated, fences)]);
  }
  const inner = lines.slice(from + 1, closes[0]);
  const split = inner.flatMap((line, index) => (line.trim() === fences.checkpoint ? [index] : []));
  if (split.length === 0) {
    throw new StageBlockError(data, [fill(texts.no_checkpoint_part, fences)]);
  }
  const report = inner
    .slice(0, split[0])
    .join("\n")
    .replace(/^\n+|\n+$/gu, "");
  /** @type {string[]} */
  const problems = [];
  try {
    checkReport(report, briefTexts());
  } catch (exc) {
    if (!(exc instanceof BriefError)) {
      throw exc;
    }
    problems.push(...exc.problems);
  }
  /** @type {import("../park/checkpoint.mjs").Checkpoint | null} */
  let parsed = null;
  try {
    parsed = _readCheckpointPart(
      data,
      inner
        .slice(split[0] + 1)
        .join("\n")
        .replace(/^\n+|\n+$/gu, ""),
    );
  } catch (exc) {
    if (!(exc instanceof StageBlockError)) {
      throw exc;
    }
    problems.push(...exc.problems);
  }
  if (problems.length > 0 || parsed === null) {
    throw new StageBlockError(data, problems);
  }
  return { report, checkpoint: parsed };
}

/**
 * One routed call: what to ask of whom, and what the stage it serves is called.
 *
 * `callId` names the call everywhere it leaves a trace: its report, its row, its stage's checkpoint
 * session. `expectsBlock` says the answer ends with a stage block the layer writes the report and the
 * checkpoint from; `unit` and `parent` are that checkpoint's athlos and its head's checkpoint path
 * (`—` for none).
 */
export class CallRequest {
  /**
   * @param {{callId: string, operation: string, target: LaunchTarget, prompt: string, role?: string,
   *   mode?: string, targetKind?: string, expectsBlock?: boolean, unit?: string, parent?: string}} fields
   */
  constructor(fields) {
    this.callId = fields.callId;
    this.operation = fields.operation;
    this.target = fields.target;
    this.prompt = fields.prompt;
    this.role = fields.role ?? "";
    this.mode = fields.mode ?? READ_ONLY_MODE;
    this.targetKind = fields.targetKind ?? "headless";
    this.expectsBlock = fields.expectsBlock ?? false;
    this.unit = fields.unit ?? "—";
    this.parent = fields.parent ?? "—";
    Object.freeze(this);
  }
}

/**
 * Where and as whom a call runs: the folder it starts in, its environment, and where its files go.
 * `root` is the project root the carrier starts in (the job worktree for a write-capable call);
 * `reportDir` is the carrier's `report_dir` under it, resolved by the caller; `evaluations` is the
 * rows file (`evaluationsPath`); `lease` is the clock a lease is judged by (`leaseContext`).
 */
export class Site {
  /**
   * @param {{root: string, reportDir: string, evaluations: string, env: Record<string, string | undefined>,
   *   lease: import("../park/park.mjs").LeaseContext, actor?: string, runBranch?: string | null}} fields
   */
  constructor(fields) {
    this.root = fields.root;
    this.reportDir = fields.reportDir;
    this.evaluations = fields.evaluations;
    this.env = fields.env;
    this.lease = fields.lease;
    this.actor = fields.actor ?? ACTORS.DEVELOPER;
    this.runBranch = fields.runBranch ?? null;
    Object.freeze(this);
  }
}

/** What a call left: the exit status, the report file, the stage's checkpoint if there was one, and the row. */
export class CallResult {
  /**
   * @param {string} callId
   * @param {number} returncode
   * @param {string} report
   * @param {string | null} checkpoint
   * @param {EvaluationRow} row
   */
  constructor(callId, returncode, report, checkpoint, row) {
    this.callId = callId;
    this.returncode = returncode;
    this.report = report;
    this.checkpoint = checkpoint;
    this.row = row;
    Object.freeze(this);
  }
}

/**
 * A fresh `call_id`: `call-` and ten hex digits. Not a time and not a count, so no clock or race decides it.
 * @returns {string}
 */
export function newCallId() {
  return `call-${randomBytes(5).toString("hex")}`;
}

/**
 * Create `path` with `text`; a file already there is never replaced (a `call_id` is used once).
 * @param {string} path
 * @param {string} text
 * @returns {string}
 */
function _create(path, text) {
  fs.mkdirSync(dirname(path), { recursive: true });
  fs.writeFileSync(path, `${text.replace(/\n+$/u, "")}\n`, { flag: "wx", encoding: "utf8" });
  return path;
}

/**
 * Write the stage's checkpoint: the block's own, with the facts the layer knows set from the call.
 *
 * The session is the call's id and the layer writes it for the stage, so the one writer is that
 * session; the harness, the unit, the parent and the report path are the call's, never the stage's
 * word for them.
 * @param {CallRequest} request
 * @param {StageBlock} block
 * @param {string} report
 * @param {Site} site
 * @returns {string}
 */
function _stageCheckpoint(request, block, report, site) {
  const texts = checkpointTexts();
  const shown = isRelativeTo(report, site.root) ? report.slice(site.root.length).replace(/^\/+/u, "") : report;
  const header = {
    ...block.checkpoint.header,
    session: request.callId,
    harness: request.target.carrier,
    unit: request.unit,
    parent: request.parent,
    report: shown,
  };
  const text = renderCheckpoint(Object.freeze({ header, body: block.checkpoint.body }), texts);
  return writeCheckpoint(text, request.callId, site.root, texts);
}

/**
 * The model the stage's own checkpoint names, or `null` when it names none or there was no block.
 * @param {StageBlock | null} block
 * @returns {string | null}
 */
function _servedModel(block) {
  if (block === null) {
    return null;
  }
  const { model } = block.checkpoint.header;
  return model === checkpointTexts().empty_value ? null : model;
}

/**
 * The row of one call: the target as asked, the model as confirmed (`unknown` when it was not), the cost.
 * @param {AgentsData} data
 * @param {CallRequest} request
 * @param {string | null} servedModel
 * @param {number} wallMs
 * @param {number | null} [tokens]
 * @returns {EvaluationRow}
 */
export function evaluationRow(data, request, servedModel, wallMs, tokens = null) {
  return new EvaluationRow({
    callId: request.callId,
    operation: request.operation,
    role: request.role,
    targetKind: request.targetKind,
    carrier: request.target.carrier,
    model: servedModel || data.launch.unknown_model,
    effort: request.target.effort,
    tokens,
    contextBytes: Buffer.byteLength(request.prompt, "utf8"),
    wallMs,
  });
}

/**
 * The stage block of an answer that expects one, or `null` for an answer that is its own report.
 * A malformed block keeps the raw answer at `rawPath`, appends the row, and throws.
 * @param {AgentsData} data
 * @param {CallRequest} request
 * @param {string} output
 * @param {{rawPath: string, site: Site, wallMs: number}} where
 * @returns {StageBlock | null}
 * @throws {StageBlockError} the block is missing or malformed
 */
function _readAnswer(data, request, output, { rawPath, site, wallMs }) {
  if (!request.expectsBlock) {
    return null;
  }
  try {
    return parseStageBlock(data, output);
  } catch (exc) {
    if (!(exc instanceof StageBlockError)) {
      throw exc;
    }
    const raw = _create(rawPath, output);
    appendEvaluation(evaluationRow(data, request, null, wallMs), site.evaluations);
    throw new StageBlockError(data, exc.problems, request.callId, raw);
  }
}

/**
 * Run one routed call and leave what it owes: the report file, the stage's checkpoint, the evaluation row.
 *
 * A write-capable call is checked first (`checkWriteLaunch`) and its child carries the actor's access
 * matrix. The answer lands in `<reportDir>/<callId>.md`: the carrier's output, or for a stage that
 * expects a block the report part of it, with the checkpoint part written as the stage's checkpoint.
 * The row is appended once the answer is filed, whatever the exit status; a block that is malformed
 * keeps the raw answer in `<callId>.raw.md` beside where the report would be, appends the row, and
 * throws.
 * @param {AgentsData} data
 * @param {import("../../common/runtime.mjs").RuntimeData} runtimeData
 * @param {Json} registry
 * @param {Record<string, ProviderAliases>} stored
 * @param {{request: CallRequest, site: Site}} call
 * @returns {CallResult}
 * @throws {LaunchModeError} the mode is unknown, the carrier has no write fence, or the launch is not in
 *   its job worktree under a live lease
 * @throws {LaunchStartError} the carrier could not be started (no file is written), or the callId
 *   already has a file
 * @throws {StageBlockError} the stage's block is missing or malformed
 */
export function call(data, runtimeData, registry, stored, { request, site }) {
  const write = request.mode === WRITE_MODE;
  const carrier = request.target.carrier;
  if (write) {
    checkWriteLaunch(data, registry, carrier, site.root, site.lease);
  }
  const build = write ? buildWriteCommand : buildCommand;
  const command = build(data, runtimeData, registry, stored, {
    target: request.target,
    projectRoot: site.root,
    prompt: request.prompt,
  });
  const env = write ? carriedEnvironment(site.env, site.actor, site.runBranch) : { ...site.env };
  const stdinText = feedsPromptOnStdin(data, registry, carrier, site.root) ? request.prompt : null;
  const reportPath = pyPath(site.reportDir, `${request.callId}.md`);
  const rawPath = pyPath(site.reportDir, `${request.callId}.raw.md`);
  for (const taken of [reportPath, rawPath]) {
    if (fs.existsSync(taken)) {
      throw new LaunchStartError(`call ${request.callId} already has ${taken}; a call_id is used once`);
    }
  }
  const started = performance.now();
  const completed = run(command, site.root, env, stdinText);
  const wallMs = Math.round(performance.now() - started);
  const block = _readAnswer(data, request, completed.output, { rawPath, site, wallMs });
  const report = _create(reportPath, block === null ? completed.output : block.report);
  const row = evaluationRow(data, request, _servedModel(block), wallMs);
  appendEvaluation(row, site.evaluations);
  const stage = block === null ? null : _stageCheckpoint(request, block, report, site);
  return new CallResult(request.callId, completed.returncode, report, stage, row);
}
