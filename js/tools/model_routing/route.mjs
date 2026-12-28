#!/usr/bin/env node
/**
 * Control: which peer takes a brief, whether the style permits it, how the assignment stands
 * (ADR 0034/D22) — the JavaScript twin of `tools/model_routing/route.py` (ADR 0020 D01). The Python
 * module is the spec: the same verbs, options, lines, exit codes, record files, lock names and ids,
 * so a record written by one implementation is read by the other.
 *
 * `delivery.mjs` carries the one line that names the brief; this module never names a terminal
 * option. A headless target is routed by `routeHeadless`, which launches through `launch.mjs` alone.
 *
 * Exit codes: 0 done, 1 refused or not ready, 2 usage, 3 handed (the agent or the developer must
 * send the printed line), 4 deferred (the peer is busy; nothing was typed).
 *
 * The clock, the environment and the current folder are read in `main` and passed down; texts and
 * tables are the shared `route.json`'s. A path held by a record is read or shown, never run.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`, DV50):
 * - the arguments are parsed by `node:util` `parseArgs` (DV12): a usage error is the one line
 *   `route.mjs: error: …` on stderr and exit 2;
 * - the text of an operating-system error is Node's own;
 * - a peer, an assignment and an attempt are plain objects with the record's own keys, where the
 *   Python holds dataclasses;
 * - `routeHeadless` takes `agents.json` and `runtime.json` parsed, where the Python reads them on
 *   the call.
 */

import fs from "node:fs";
import { posix } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { ACTORS, actorFromEnvironment } from "../../common/access_matrix.mjs";
import { DataFileError, fill, read } from "../../common/jsondata.mjs";
import {
  ERGON_DIR_NAME,
  gitCommonRoot,
  localRoot,
  resolvePath,
  resolveProjectRoot,
} from "../../common/project_root.mjs";
import {
  isDict,
  isDir,
  isFile,
  isOSError,
  isPrintable,
  pyFloat,
  pyLstrip,
  pyPath,
  pySplitlines,
  pyStr,
  pyStrip,
  readText,
  strRepr,
  unlinkMissingOk,
  writeAtomically,
  writeExclusive,
} from "../../common/pyvalue.mjs";
import { sha256Hex } from "../../common/sha256.mjs";
import { shlexJoin } from "../../common/shlex.mjs";
import { codePointCompare } from "../../common/sort.mjs";
import * as workStyle from "../../common/work_style.mjs";
import { BriefError, briefTexts, checkBrief, checkReport } from "../park/brief.mjs";
import {
  WORKTREES_DIR,
  activeUnit,
  athlosFolder,
  holdUnitInTree,
  holderLabel,
  holderSameAs,
  ParkError,
  parkTexts,
  projectTrees,
  readLease,
  releaseLease,
  treeHoldings,
  treeOf,
  unitName,
  worktreeUnit,
} from "../park/park.mjs";
import * as delivery from "./delivery.mjs";
import {
  EvaluationRow,
  appendEvaluation,
  buildCommand,
  buildWriteCommand,
  call,
  evaluationsPath,
  leaseContext,
  newCallId,
} from "./launch.mjs";
import { WRITE_MODE, defaultModelToken, loadRegistry, readModelAliases, resolveOpinionModel } from "./routing.mjs";
import * as sessionFill from "./session_fill.mjs";

const PROG = "route.mjs";
const _PEER_NAME = /^[A-Za-z0-9_][A-Za-z0-9_-]{0,31}$/u;
const _TERMINAL = /^[A-Za-z0-9_][A-Za-z0-9_./-]{0,63}$/u;
const _MODEL = /^[A-Za-z0-9_][A-Za-z0-9_.:/[\]-]{0,99}$/u;
const _ID = /^call-[0-9a-f]{10}$/u;

const ASSIGNMENT_FIELDS = Object.freeze([
  "id",
  "peer",
  "brief",
  "report",
  "worktree",
  "writes",
  "incarnation",
  "closed",
  "returns",
  "attempts",
]);

/** The fields a peer's row may hold, with the value an absent one takes; `harness` must be there. */
const PEER_DEFAULTS = Object.freeze({
  harness: "",
  native: "",
  terminal: "",
  inbox: false,
  worktree: "",
  identity: null,
});

const USAGE = `usage: ${PROG} [--project-root DIR] [--session-id ID] [--session-provider H] VERB ...

Hand a brief to another live session and take its report.

verbs:
  peers
  enroll NAME --harness H [--native NAME] [--terminal NAME] [--inbox] [--worktree DIR] [--replace]
  open NAME --harness H --worktree DIR [--model M]
  send BRIEF --to PEER [--report FILE] [--worktree DIR] [--writes] [--confirmed] [--json]
  sent ID --channel native|manual
  status [ID] [--json]
  wait ID [--timeout S] [--json]
  accept ID
  return ID --remarks FILE
  release ID
  care PEER [--next BRIEF] [--json]
  compact PEER [--confirmed] [--json]
  clear PEER [--confirmed] [--json]
`;

/**
 * A session the developer enrolled, with the channels it has.
 * @typedef {{name: string, harness: string, native: string, terminal: string, inbox: boolean,
 *   worktree: string, identity: Record<string, any> | null}} Peer
 */

/**
 * One channel's answer as the record holds it.
 * @typedef {{incarnation: number, channel: string, result: string, reason: string, at: string}} AttemptRow
 */

/**
 * One brief handed to one peer. `closed` holds the developer's decisions; the rest of the state is computed.
 * @typedef {{id: string, peer: string, brief: string, report: string, worktree: string, writes: boolean,
 *   incarnation: number, closed: string, returns: string[], attempts: AttemptRow[]}} Assignment
 */

/**
 * What the report file says to this assignment: `none`, `foreign`, `acknowledged` or `ready`.
 * @typedef {{kind: string, found: string, body: string}} Report
 */

/**
 * The keys of `tools/model_routing/route.json`.
 * @typedef {object} RouteData
 * @property {string} invocation
 * @property {string} line
 * @property {string} line_card
 * @property {string} line_remarks
 * @property {string} cards_folder
 * @property {number} card_max_lines
 * @property {string} developer_prefix
 * @property {string} ack
 * @property {string} ready
 * @property {string} report_name
 * @property {number} max_returns
 * @property {number} native_name_max
 * @property {number} wait_default_s
 * @property {number} wait_max_s
 * @property {number} wait_poll_s
 * @property {number} lock_stale_s
 * @property {number} threshold_tokens
 * @property {number} threshold_percent
 * @property {Record<string, string>} record_layouts
 * @property {string} care_folder
 * @property {number} compact_wait_s
 * @property {Record<string, {compact: string, clear: string, measured?: string}>} care_commands
 * @property {{harness: string, marker: string, session_id: string}[]} sessions
 * @property {{done: number, refused: number, usage: number, handed: number, deferred: number}} exit
 * @property {string} operation
 * @property {string} target_kind
 * @property {Record<string, string>} texts
 */

/** A command that may not be carried out; `lines` say why, `code` is the exit status. */
export class RouteRefusedError extends Error {
  /**
   * @param {readonly string[]} lines
   * @param {number} [code]
   */
  constructor(lines, code = 1) {
    super(lines.join("; "));
    this.name = "RouteRefusedError";
    this.lines = [...lines];
    this.code = code;
  }
}

/**
 * The line template, bounds and texts (`route.json`), read on the call.
 * @returns {RouteData}
 */
export function readData() {
  return /** @type {RouteData} */ (read(pyPath(embeddedTreeRoot(), "tools", "model_routing", "route.json")));
}

/** Everything read at the entry point: where, who, which style, what time, and the ways out. */
export class Context {
  /**
   * @param {{root: string, mainRoot: string, cwd: string, env: Record<string, string | undefined>,
   *   actor: string, style: string, sender: string, data: RouteData, agents: any,
   *   channels: delivery.DeliveryData, wrapper: delivery.Wrapper,
   *   adapters: Record<string, delivery.Adapter>, clock: () => number, sleep: (seconds: number) => void,
   *   sessionId?: string}} fields
   */
  constructor(fields) {
    this.root = fields.root;
    this.mainRoot = fields.mainRoot;
    this.cwd = fields.cwd;
    this.env = fields.env;
    this.actor = fields.actor;
    this.style = fields.style;
    this.sender = fields.sender;
    this.data = fields.data;
    this.agents = fields.agents;
    this.channels = fields.channels;
    this.wrapper = fields.wrapper;
    this.adapters = fields.adapters;
    this.clock = fields.clock;
    this.sleep = fields.sleep;
    this.sessionId = fields.sessionId ?? "";
    Object.freeze(this);
  }

  /** `<dev root>/.local/route` of the main checkout, one for every worktree. */
  get stateDir() {
    return pyPath(localRoot(this.mainRoot), "route");
  }

  /**
   * One stored text, filled.
   * @param {string} key
   * @param {Record<string, unknown>} [values]
   * @returns {string}
   */
  text(key, values = {}) {
    const given = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, pyStr(value)]));
    return fill(this.data.texts[key], { invocation: this.data.invocation, ...given });
  }

  /**
   * A refusal saying one stored text, with the usage exit status when `usage` is set.
   * @param {string} key
   * @param {Record<string, unknown>} [values]
   * @param {{usage?: boolean}} [how]
   * @returns {RouteRefusedError}
   */
  refusal(key, values = {}, { usage = false } = {}) {
    const code = usage ? this.data.exit.usage : this.data.exit.refused;
    return new RouteRefusedError([this.text(key, values)], code);
  }
}

// --------------------------------------------------------------------------------------
// files: peers, assignments, the lock
// --------------------------------------------------------------------------------------

/**
 * @param {number} epoch
 * @returns {string} UTC to the second, as Python's `isoformat` spells it
 */
function _stamp(epoch) {
  return `${new Date(Math.floor(epoch) * 1000).toISOString().slice(0, 19)}+00:00`;
}

/**
 * @param {string} stamp
 * @returns {number}
 */
function _epoch(stamp) {
  const moment = Date.parse(stamp);
  if (Number.isNaN(moment)) {
    throw new Error(`Invalid isoformat string: ${strRepr(stamp)}`);
  }
  return moment / 1000;
}

/**
 * @param {unknown} document
 * @param {string} path
 */
function _save(document, path) {
  fs.mkdirSync(posix.dirname(path), { recursive: true });
  writeAtomically(path, `${JSON.stringify(document, null, 2)}\n`);
}

/**
 * Run `body` holding the lock of `key`; a second command on the same key is refused, never queued.
 * @template T
 * @param {Context} context
 * @param {string} key
 * @param {() => T} body
 * @returns {T}
 */
function _locked(context, key, body) {
  const path = pyPath(context.stateDir, "locks", `${sha256Hex(key).slice(0, 16)}.lock`);
  fs.mkdirSync(posix.dirname(path), { recursive: true });
  try {
    writeExclusive(path, `${process.pid}\n`);
  } catch (exc) {
    if (/** @type {NodeJS.ErrnoException} */ (exc).code !== "EEXIST") {
      throw exc;
    }
    throw _lockRefusal(context, path);
  }
  try {
    return body();
  } finally {
    unlinkMissingOk(path);
  }
}

/**
 * @param {Context} context
 * @param {string} path the lock another command holds
 * @returns {RouteRefusedError}
 */
function _lockRefusal(context, path) {
  const stale = context.data.lock_stale_s;
  try {
    if (context.clock() - fs.statSync(path).mtimeMs / 1000 > stale) {
      return context.refusal("locked_stale", { path, seconds: stale });
    }
  } catch (exc) {
    if (!isOSError(exc)) {
      throw exc;
    }
  }
  return context.refusal("locked", { path });
}

/**
 * The JSON of a record, or `null` when it cannot be read or is not JSON.
 * @param {string} path
 * @returns {unknown}
 */
function _readRecord(path) {
  try {
    return JSON.parse(readText(path));
  } catch (exc) {
    const name = /** @type {Error} */ (exc).name;
    if (isOSError(exc) || exc instanceof SyntaxError || name === "ValueError" || name === "UnicodeDecodeError") {
      return null;
    }
    throw exc;
  }
}

/**
 * The peer a row of `peers.json` declares, or `null` when it is not one.
 * @param {string} name
 * @param {unknown} row
 * @returns {Peer | null}
 */
function _peerOf(name, row) {
  if (!isDict(row)) {
    return null;
  }
  const fields = /** @type {Record<string, unknown>} */ (row);
  if (!Object.keys(fields).every((key) => Object.hasOwn(PEER_DEFAULTS, key)) || !Object.hasOwn(fields, "harness")) {
    return null;
  }
  return /** @type {Peer} */ ({ name, ...PEER_DEFAULTS, ...fields });
}

/**
 * The enrolled peers by name; none enrolled is an empty map.
 * @param {Context} context
 * @returns {Map<string, Peer>}
 */
export function readPeers(context) {
  const path = pyPath(context.stateDir, "peers.json");
  /** @type {Map<string, Peer>} */
  const peers = new Map();
  if (!isFile(path)) {
    return peers;
  }
  const document = /** @type {any} */ (_readRecord(path));
  const rows = isDict(document) ? /** @type {any} */ (document).peers : null;
  if (!isDict(rows)) {
    throw context.refusal("broken", { path });
  }
  for (const [name, row] of Object.entries(/** @type {Record<string, unknown>} */ (rows))) {
    const peer = _peerOf(name, row);
    if (peer === null) {
      throw context.refusal("broken", { path });
    }
    peers.set(name, peer);
  }
  return peers;
}

/**
 * Persist the peers atomically.
 * @param {Map<string, Peer>} peers
 * @param {Context} context
 */
export function writePeers(peers, context) {
  const rows = [...peers].map(([name, peer]) => {
    const row = /** @type {Record<string, unknown>} */ (peer);
    return [name, Object.fromEntries(Object.keys(PEER_DEFAULTS).map((key) => [key, row[key]]))];
  });
  _save({ peers: Object.fromEntries(rows) }, pyPath(context.stateDir, "peers.json"));
}

/**
 * @param {string} assignmentId
 * @param {Context} context
 * @returns {string}
 */
function _assignmentPath(assignmentId, context) {
  return pyPath(context.stateDir, "assignments", `${assignmentId}.json`);
}

/**
 * @param {string} path
 * @param {Context} context
 * @returns {Assignment}
 */
function _loadAssignment(path, context) {
  const row = /** @type {any} */ (_readRecord(path));
  const whole =
    isDict(row) &&
    Object.keys(row).length === ASSIGNMENT_FIELDS.length &&
    ASSIGNMENT_FIELDS.every((field) => Object.hasOwn(row, field)) &&
    Array.isArray(row.returns) &&
    Array.isArray(row.attempts);
  if (!whole) {
    throw context.refusal("broken", { path });
  }
  return /** @type {Assignment} */ (Object.fromEntries(ASSIGNMENT_FIELDS.map((field) => [field, row[field]])));
}

/**
 * The record of `assignmentId`; a malformed id or a missing record is refused.
 * @param {string} assignmentId
 * @param {Context} context
 * @returns {Assignment}
 */
export function readAssignment(assignmentId, context) {
  if (!_ID.test(assignmentId)) {
    throw context.refusal("bad_id", { id: assignmentId }, { usage: true });
  }
  const path = _assignmentPath(assignmentId, context);
  if (!isFile(path)) {
    throw context.refusal("unknown_id", { id: assignmentId });
  }
  return _loadAssignment(path, context);
}

/**
 * Every assignment, by id.
 * @param {Context} context
 * @returns {Assignment[]}
 */
export function readAssignments(context) {
  const folder = pyPath(context.stateDir, "assignments");
  if (!isDir(folder)) {
    return [];
  }
  return fs
    .readdirSync(folder)
    .filter((name) => name.startsWith("call-") && name.endsWith(".json"))
    .sort(codePointCompare)
    .map((name) => _loadAssignment(pyPath(folder, name), context));
}

/**
 * Persist one assignment atomically.
 * @param {Assignment} assignment
 * @param {Context} context
 */
export function writeAssignment(assignment, context) {
  _save(assignment, _assignmentPath(assignment.id, context));
}

/**
 * The attempts of the current incarnation.
 * @param {Assignment} assignment
 * @returns {AttemptRow[]}
 */
function _current(assignment) {
  return assignment.attempts.filter((attempt) => attempt.incarnation === assignment.incarnation);
}

// --------------------------------------------------------------------------------------
// the report and the computed state
// --------------------------------------------------------------------------------------

/**
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {string}
 */
function _ack(assignment, context) {
  return fill(context.data.ack, { id: assignment.id, incarnation: String(assignment.incarnation) });
}

/**
 * The report's lines, each right-stripped, without the trailing empty ones; none for an unreadable file.
 * @param {string} path
 * @returns {string[]}
 */
function _reportLines(path) {
  let text;
  try {
    // One leading BOM is dropped and an undecodable byte reads as U+FFFD, as `utf-8-sig` with `replace` does.
    text = new TextDecoder("utf-8").decode(fs.readFileSync(path));
  } catch (exc) {
    if (!isOSError(exc)) {
      throw exc;
    }
    return [];
  }
  // `rstrip()` of Python's whitespace: a guard character keeps the leading end as written.
  const lines = text
    .replaceAll("\r\n", "\n")
    .split("\n")
    .map((line) => pyStrip(`.${line}`).slice(1));
  while (lines.length > 0 && !lines.at(-1)) {
    lines.pop();
  }
  return lines;
}

/**
 * What the report file says: the first line acknowledges, the last non-empty one closes (BOM, CRLF allowed).
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {Report}
 */
export function readReport(assignment, context) {
  const lines = _reportLines(assignment.report);
  if (lines.length === 0 || !lines[0]) {
    return { kind: "none", found: "", body: "" };
  }
  if (lines[0] !== _ack(assignment, context)) {
    return { kind: "foreign", found: lines[0], body: "" };
  }
  const last = /** @type {string} */ (lines.at(-1));
  if (lines.length > 1 && last === fill(context.data.ready, { id: assignment.id })) {
    return { kind: "ready", found: "", body: lines.slice(1, -1).join("\n") };
  }
  const marker = context.data.ready.split("{{id}}")[0];
  return { kind: "acknowledged", found: lines.length > 1 && last.startsWith(marker) ? last : "", body: "" };
}

/**
 * The (character, length) of an opening code fence in a left-stripped line, CommonMark's rule:
 * three or more of one character, and a backtick fence's info string holds no backtick.
 * @param {string} line
 * @returns {[string, number] | null}
 */
function _fenceOpen(line) {
  if (line === "" || (line[0] !== "`" && line[0] !== "~")) {
    return null;
  }
  const char = line[0];
  let size = 0;
  while (size < line.length && line[size] === char) {
    size += 1;
  }
  if (size < 3) {
    return null;
  }
  if (char === "`" && line.slice(size).includes("`")) {
    return null;
  }
  return [char, size];
}

/**
 * Whether a left-and-right-stripped line closes a fence: the same character, at least its length,
 * and nothing after it but white space.
 * @param {string} line
 * @param {[string, number]} fence
 * @returns {boolean}
 */
function _fenceClose(line, fence) {
  const [char, size] = fence;
  return line.length >= size && [...line].every((ch) => ch === char);
}

/**
 * The values of the report's developer lines, outside fenced code blocks; the prefix is data.
 * An unclosed fence runs to the end of the report.
 * @param {Report} report
 * @param {Context} context
 * @returns {string[]}
 */
function _developerValues(report, context) {
  const prefix = context.data.developer_prefix;
  /** @type {string[]} */
  const values = [];
  /** @type {[string, number] | null} */
  let fence = null;
  for (const line of report.body.split("\n")) {
    const stripped = pyLstrip(line);
    if (fence !== null) {
      if (_fenceClose(pyStrip(stripped), fence)) {
        fence = null;
      }
      continue;
    }
    const opened = _fenceOpen(stripped);
    if (opened !== null) {
      fence = opened;
      continue;
    }
    let candidate = stripped;
    for (const marker of ["- ", "* "]) {
      if (candidate.startsWith(marker)) {
        candidate = candidate.slice(marker.length);
        break;
      }
    }
    if (candidate.startsWith(prefix)) {
      values.push(pyStrip(candidate.slice(prefix.length)));
    }
  }
  return values;
}

/**
 * The last attempt of this incarnation that sent the line, if any.
 * @param {Assignment} assignment
 * @returns {AttemptRow | null}
 */
function _delivered(assignment) {
  return _current(assignment).findLast((attempt) => attempt.result === delivery.Result.SENT) ?? null;
}

/**
 * `accepted`, `released`, `reported`, `working`, `unknown`, `sent`, `returned` or `ready`.
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {string}
 */
export function stateOf(assignment, context) {
  if (assignment.closed) {
    return assignment.closed;
  }
  const report = readReport(assignment, context);
  if (report.kind === "ready") {
    return "reported";
  }
  if (report.kind === "acknowledged") {
    return "working";
  }
  const sent = _delivered(assignment);
  if (sent === null) {
    return assignment.returns.length > 0 ? "returned" : "ready";
  }
  const bound = delivery.boundOf(sent.channel, context.channels);
  return context.clock() - _epoch(sent.at) > bound ? "unknown" : "sent";
}

/**
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {string[]}
 */
function _notes(assignment, context) {
  const report = readReport(assignment, context);
  if (!report.found) {
    return [];
  }
  const values = { report: assignment.report, found: report.found, expected: _ack(assignment, context) };
  return [context.text("foreign", values)];
}

/**
 * @param {Assignment} assignment
 * @param {Context} context
 */
function _view(assignment, context) {
  const current = _current(assignment);
  return {
    id: assignment.id,
    state: stateOf(assignment, context),
    peer: assignment.peer,
    incarnation: assignment.incarnation,
    channel: current.at(-1)?.channel ?? "-",
    brief: assignment.brief,
    report: assignment.report,
    notes: _notes(assignment, context),
  };
}

// --------------------------------------------------------------------------------------
// enrolment and opening
// --------------------------------------------------------------------------------------

/** @param {Context} context */
function _refuseAutonomous(context) {
  if (context.actor === ACTORS.AUTONOMOUS) {
    throw context.refusal("autonomous");
  }
}

/**
 * @param {string} name
 * @param {Context} context
 */
function _checkPeerName(name, context) {
  if (!_PEER_NAME.test(name)) {
    throw context.refusal("bad_name", { name }, { usage: true });
  }
}

/**
 * @param {string} value
 * @param {{pattern: RegExp, what: string}} rule
 * @param {Context} context
 */
function _checkValue(value, { pattern, what }, context) {
  if (!pattern.test(value)) {
    throw context.refusal("bad_value", { what, value: strRepr(value) }, { usage: true });
  }
}

/**
 * @param {Peer} peer
 * @returns {string}
 */
function _channelNames(peer) {
  const has = [
    ["native", peer.native],
    ["wrapper", peer.terminal],
    ["inbox", peer.inbox],
  ];
  return [...has.filter(([, value]) => value).map(([name]) => name), "manual"].join(",");
}

/**
 * @param {string} terminal
 * @param {Context} context
 * @returns {Record<string, any>}
 */
function _identity(terminal, context) {
  const { identity, reason } = context.wrapper.identify(terminal);
  if (identity === null) {
    throw context.refusal("no_terminal", { terminal, reason });
  }
  return identity.toRecord();
}

/**
 * Record `peer` as one the developer lets work go to; a terminal is identified now.
 * @param {Peer} peer
 * @param {Context} context
 * @param {{replaceExisting?: boolean}} [how]
 * @returns {string[]}
 */
export function enroll(peer, context, { replaceExisting = false } = {}) {
  _refuseAutonomous(context);
  _checkPeerName(peer.name, context);
  _checkValue(peer.harness, { pattern: _PEER_NAME, what: "harness" }, context);
  if (peer.native && (!isPrintable(peer.native) || [...peer.native].length > context.data.native_name_max)) {
    throw context.refusal("bad_value", { what: "native name", value: strRepr(peer.native) }, { usage: true });
  }
  if (peer.terminal) {
    _checkValue(peer.terminal, { pattern: _TERMINAL, what: "terminal" }, context);
  }
  const enrolled = _locked(context, "peers", () => {
    const peers = readPeers(context);
    if (peers.has(peer.name) && !replaceExisting) {
      throw context.refusal("enrolled_already", { name: peer.name });
    }
    const known = peer.terminal ? { ...peer, identity: _identity(peer.terminal, context) } : peer;
    writePeers(new Map([...peers, [known.name, known]]), context);
    // Enrolling again removes the kept state: it is another session.
    try {
      fs.unlinkSync(_carePath(known.name, context));
    } catch (exc) {
      if (!isOSError(exc)) {
        throw exc;
      }
    }
    return known;
  });
  return [context.text("enrolled", { name: enrolled.name, channels: _channelNames(enrolled) })];
}

/**
 * `model` with an alias of the launch layer's provider table replaced by its concrete id.
 * @param {string} harness
 * @param {string} model
 * @param {Context} context
 * @returns {string}
 */
function _concreteModel(harness, model, context) {
  const registry = /** @type {any} */ (loadRegistry(context.agents, embeddedTreeRoot(), context.root));
  if (!Object.hasOwn(registry.providers ?? {}, harness)) {
    return model;
  }
  const stored = readModelAliases(context.agents, context.root);
  return resolveOpinionModel(context.agents, registry, stored, harness, model, context.root) || model;
}

/**
 * @param {string} harness
 * @param {string | null} model
 * @param {Context} context
 * @returns {string[]}
 */
function _startArgv(harness, model, context) {
  let concrete;
  try {
    concrete = model ? _concreteModel(harness, model, context) : null;
  } catch (exc) {
    const name = /** @type {Error} */ (exc).name;
    if (!["ValueError", "OverlayError", "UnresolvedAliasError"].includes(name)) {
      throw exc;
    }
    throw new RouteRefusedError([/** @type {Error} */ (exc).message]);
  }
  return /** @type {string[]} */ (delivery.startArgv(harness, concrete, context.channels));
}

/**
 * Start a session in a terminal, wait a short bound for it to be idle, and enrol it; nothing is typed.
 * @param {string} name
 * @param {{harness: string, worktree: string, model: string | null}} start
 * @param {Context} context
 * @returns {string[]}
 */
export function openSession(name, { harness, worktree, model }, context) {
  _refuseAutonomous(context);
  _checkPeerName(name, context);
  if (model) {
    _checkValue(model, { pattern: _MODEL, what: "model" }, context);
  }
  if (!isDir(worktree)) {
    throw context.refusal("bad_value", { what: "worktree", value: worktree });
  }
  const declared = context.channels.start;
  if (!Object.hasOwn(declared.harnesses, harness)) {
    const names = Object.keys(declared.harnesses).join(", ");
    throw context.refusal("open_no_harness", { harness, declared: names });
  }
  if (readPeers(context).has(name)) {
    throw context.refusal("enrolled_already", { name });
  }
  const { address: terminal, reason } = context.wrapper.start(name, worktree, _startArgv(harness, model, context));
  if (!terminal) {
    throw context.refusal("open_failed", { reason });
  }
  const deadline = context.clock() + declared.idle_wait_s;
  let idle = false;
  while (!idle && context.clock() < deadline) {
    idle = context.wrapper.state(terminal) === declared.idle_state;
    if (!idle) {
      context.sleep(declared.poll_s);
    }
  }
  enroll({ name, ...PEER_DEFAULTS, harness, terminal, worktree }, context);
  const key = idle ? "open_idle" : "open_attention";
  return [context.text(key, { name, terminal, seconds: declared.idle_wait_s })];
}

// --------------------------------------------------------------------------------------
// sending
// --------------------------------------------------------------------------------------

/**
 * What `send` is asked; `report` and `worktree` are `null` when not named.
 * @typedef {{brief: string, peer: string, report?: string | null, worktree?: string | null,
 *   writes?: boolean, confirmed?: boolean}} SendRequest
 */

/**
 * A command's lines, its JSON document and its exit status.
 * @typedef {{lines: string[], document: unknown, code: number}} Outcome
 */

/**
 * @param {string[]} lines
 * @param {unknown} [document]
 * @param {number} [code]
 * @returns {Outcome}
 */
function _outcome(lines, document = null, code = 0) {
  return { lines, document, code };
}

/**
 * Whether the path can be stat-ed: a missing path, or a file where a directory belongs, answers
 * "no", as Python's `Path.exists` reads them; any other failure raises.
 * @param {string} path
 * @returns {boolean}
 */
function _exists(path) {
  try {
    fs.statSync(path);
    return true;
  } catch (error) {
    const code = /** @type {{code?: string}} */ (error).code;
    if (code !== "ENOENT" && code !== "ENOTDIR") {
      throw error;
    }
    return false;
  }
}

/**
 * The peer's standing card as its absolute path, or null when it holds none.
 * @param {string} peer
 * @param {Context} context
 * @returns {string | null}
 * @throws {RouteRefusedError} the card cannot be read, is not a regular file, or holds more than the bound
 */
function _card(peer, context) {
  const path = pyPath(context.stateDir, context.data.cards_folder, `${peer}.md`);
  try {
    if (!_exists(path)) {
      return null;
    }
    if (!isFile(path)) {
      throw context.refusal("card_unreadable", { path });
    }
    const text = readText(path);
    if (!pyStrip(text)) {
      return null;
    }
    const lines = pySplitlines(text);
    if (lines.length > context.data.card_max_lines) {
      throw context.refusal("card_long", { path, count: lines.length, max: context.data.card_max_lines });
    }
    return path;
  } catch (error) {
    if (error instanceof RouteRefusedError) {
      throw error;
    }
    if (isOSError(error) || /** @type {Error} */ (error).name === "UnicodeDecodeError") {
      throw context.refusal("card_unreadable", { path });
    }
    throw error;
  }
}

/**
 * The sent line, from the card read once before the send; it never re-reads the card.
 * @param {Assignment} assignment
 * @param {Context} context
 * @param {string | null} card
 * @returns {string}
 */
function _line(assignment, context, card) {
  const { data } = context;
  let line = fill(data.line, {
    brief: assignment.brief,
    report: assignment.report,
    ack: _ack(assignment, context),
    ready: fill(data.ready, { id: assignment.id }),
  });
  if (card !== null) {
    line += fill(data.line_card, { card });
  }
  const remarks = assignment.returns.at(-1);
  if (remarks !== undefined) {
    line += fill(data.line_remarks, { remarks });
  }
  return line;
}

/**
 * @param {Peer} peer
 * @param {Context} context
 * @returns {delivery.Endpoint}
 */
function _endpoint(peer, context) {
  const address = pyStr(peer.identity?.address || peer.terminal);
  return new delivery.Endpoint({
    harness: peer.harness,
    sender: context.sender,
    native: peer.native,
    terminal: peer.terminal ? address : "",
    inbox: peer.inbox ? pyPath(context.stateDir, "inbox", peer.name) : "",
  });
}

/**
 * Why the wrapper is out for this send, or refuse the send when the terminal runs another session.
 * @param {Peer} peer
 * @param {delivery.Endpoint} endpoint
 * @param {Context} context
 * @returns {Record<string, string>}
 */
function _wrapperGone(peer, endpoint, context) {
  if (!peer.terminal) {
    return {};
  }
  const { identity, reason } = context.wrapper.identify(endpoint.terminal);
  if (identity === null) {
    return { wrapper: reason };
  }
  if (delivery.Identity.fromRecord(peer.identity ?? {}).differs(identity)) {
    throw context.refusal("changed", { name: peer.name, harness: peer.harness, terminal: peer.terminal });
  }
  return {};
}

/**
 * @param {Assignment} assignment
 * @param {delivery.Ladder} offered
 * @param {Context} context
 * @returns {string[]}
 */
function _channels(assignment, offered, context) {
  /** @type {Record<string, number>} */
  const first = {};
  for (const attempt of _current(assignment)) {
    if (attempt.result !== delivery.Result.UNAVAILABLE && !Object.hasOwn(first, attempt.channel)) {
      first[attempt.channel] = _epoch(attempt.at);
    }
  }
  return delivery.remaining(offered.channels, first, context.clock(), context.channels);
}

/**
 * The assignment of this brief that is not accepted.
 * @param {string} brief
 * @param {Context} context
 * @returns {Assignment | null}
 */
function _find(brief, context) {
  return (
    readAssignments(context).find((assignment) => assignment.brief === brief && assignment.closed !== "accepted") ??
    null
  );
}

/**
 * @param {string} path
 * @param {Context} context
 * @returns {string} the path against the current folder, links followed
 */
function _checkedPath(path, context) {
  const resolved = resolvePath(pyPath(context.cwd, path));
  if (resolved.includes("\n") || resolved.includes("\r")) {
    throw context.refusal("bad_path", { path: strRepr(resolved) });
  }
  return resolved;
}

/**
 * @param {string} path
 * @param {Context} context
 * @returns {string} the text of the file, or the refusal that it is not one
 */
function _readInput(path, context) {
  try {
    return readText(path);
  } catch (exc) {
    const name = /** @type {Error} */ (exc).name;
    if (!isOSError(exc) && name !== "UnicodeDecodeError" && name !== "ValueError") {
      throw exc;
    }
    throw context.refusal("no_file", { path });
  }
}

/**
 * @param {string} path
 * @param {string} root
 * @param {Context} context
 */
function _checkBrief(path, root, context) {
  const text = _readInput(path, context);
  try {
    checkBrief(text, root, briefTexts());
  } catch (exc) {
    if (!(exc instanceof BriefError)) {
      throw exc;
    }
    throw new RouteRefusedError(exc.problems.map((problem) => context.text("brief", { path, problem })));
  }
}

/**
 * The tree of an assignment that writes, and the sender that holds it (R2, places of work).
 * @param {string} worktree
 * @param {Context} context
 */
function _checkWrites(worktree, context) {
  const tree = _writeTree(worktree, context);
  if (context.sender === "" || context.sessionId === "") {
    throw context.refusal("write_no_sender");
  }
  _writeHold(tree, context);
}

/**
 * The tree the assignment writes in: its worktree field, else the root the command was given.
 * @param {string} worktree
 * @param {Context} context
 * @returns {string}
 */
function _writeTree(worktree, context) {
  const folder = worktree || context.root;
  if (!isDir(folder)) {
    throw context.refusal("write_no_folder", { path: folder });
  }
  const tree = treeOf(folder, context.root);
  if (!projectTrees(context.root).includes(tree)) {
    throw context.refusal("write_not_a_tree", { path: tree });
  }
  return tree;
}

/**
 * Refuse the write when the tree is held by another live lease, or by no lease at all.
 * @param {string} tree
 * @param {Context} context
 */
function _writeHold(tree, context) {
  const clock = leaseContext(context.clock());
  const holder = { harness: context.sender, sessionId: context.sessionId, machine: clock.machine, worktree: tree };
  /** @type {Array<[string, import("../park/park.mjs").Lease]>} */
  let holdings;
  try {
    holdings = treeHoldings(context.root, parkTexts(), clock, tree);
  } catch (exc) {
    if (!(exc instanceof ParkError)) {
      throw exc;
    }
    throw context.refusal("write_bad_lease", { reason: /** @type {Error} */ (exc).message });
  }
  const others = holdings.filter(([, lease]) => !holderSameAs(lease.holder, holder));
  if (others.length > 0) {
    const [unit, lease] = others[0];
    throw context.refusal("write_tree_held", {
      tree,
      unit: unitName(unit, context.root),
      holder: holderLabel(lease.holder),
    });
  }
  if (!holdings.some(([, lease]) => holderSameAs(lease.holder, holder))) {
    const [key, values] = _writeTake(tree, context.root);
    throw context.refusal(key, { tree, ...values });
  }
}

/**
 * The stored text naming how to take the tree: the athlos of a job worktree, the tree alone for the
 * main checkout.
 * @param {string} tree
 * @param {string} root
 * @returns {[string, Record<string, unknown>]}
 */
function _writeTake(tree, root) {
  if (tree === projectTrees(root)[0]) {
    return ["write_take_tree", {}];
  }
  const unit = worktreeUnit(tree);
  if (unit !== null && posix.basename(posix.dirname(tree)) === WORKTREES_DIR) {
    return ["write_take_job", { ergon: unit.ergonId, number: unit.number }];
  }
  return ["write_take_other", {}];
}

/**
 * @param {SendRequest} request
 * @param {Peer} peer
 * @param {{brief: string, report: string, worktree: string}} paths
 * @returns {Assignment}
 */
function _newAssignment(request, peer, { brief, report, worktree }) {
  return {
    id: newCallId(),
    peer: peer.name,
    brief,
    report,
    worktree: worktree || peer.worktree,
    writes: request.writes ?? false,
    incarnation: 1,
    closed: "",
    returns: [],
    attempts: [],
  };
}

/**
 * Refuse a send that names another report, worktree or write access than the open assignment has.
 * @param {Assignment} existing
 * @param {{report: string, worktree: string, writes: boolean}} asked
 * @param {Context} context
 */
function _checkUnchanged(existing, asked, context) {
  const { id } = existing;
  for (const field of /** @type {const} */ (["report", "worktree"])) {
    if (asked[field] && asked[field] !== existing[field]) {
      throw context.refusal("changed_field", { id, field, value: existing[field] });
    }
  }
  if (asked.writes && !existing.writes) {
    throw context.refusal("changed_field", { id, field: "writes", value: false });
  }
}

/**
 * Refuse a send that would change an open assignment, or repeat one that is on its way.
 * @param {Assignment} existing
 * @param {{peer: Peer, report: string, worktree: string, writes: boolean}} asked
 * @param {Context} context
 */
function _checkRepeat(existing, asked, context) {
  const { id } = existing;
  if (existing.peer !== asked.peer.name) {
    throw context.refusal("other_peer", { id, peer: existing.peer });
  }
  const state = stateOf(existing, context);
  if (state === "working" || state === "reported") {
    throw context.refusal("started", { id, state, peer: existing.peer });
  }
  _checkUnchanged(existing, asked, context);
  const sent = _delivered(existing);
  if (sent !== null && state === "sent") {
    const until = _stamp(_epoch(sent.at) + delivery.boundOf(sent.channel, context.channels));
    throw context.refusal("waiting", { id, channel: sent.channel, until });
  }
}

/**
 * A released assignment taken by a peer: the same id, the next incarnation.
 * @param {Assignment} existing
 * @param {{peer: Peer, report: string, worktree: string, writes: boolean}} asked
 * @returns {Assignment}
 */
function _reopened(existing, { peer, report, worktree, writes }) {
  return {
    ...existing,
    peer: peer.name,
    report: report || existing.report,
    worktree: worktree || peer.worktree || existing.worktree,
    writes: writes || existing.writes,
    incarnation: existing.incarnation + 1,
    closed: "",
  };
}

/**
 * The assignment this send is for: the brief's open one, repeated, or a new one; nothing is written.
 * @param {SendRequest} request
 * @param {Peer} peer
 * @param {string} brief
 * @param {Context} context
 * @returns {Assignment}
 */
function _prepare(request, peer, brief, context) {
  const existing = _find(brief, context);
  const report = typeof request.report === "string" ? _checkedPath(request.report, context) : "";
  const worktree = typeof request.worktree === "string" ? _checkedPath(request.worktree, context) : "";
  if (existing === null) {
    const beside = report || pyPath(posix.dirname(brief), context.data.report_name);
    return _newAssignment(request, peer, { brief, report: beside, worktree });
  }
  const writes = request.writes ?? false;
  if (existing.closed === "released") {
    return _reopened(existing, { peer, report, worktree, writes });
  }
  _checkRepeat(existing, { peer, report, worktree, writes }, context);
  return existing;
}

/**
 * The checks of an assignment before anything is written or sent.
 * @param {Assignment} assignment
 * @param {Context} context
 */
function _checkAssignment(assignment, context) {
  _checkBrief(assignment.brief, assignment.worktree || context.root, context);
  if (assignment.report === assignment.brief) {
    throw context.refusal("report_is_brief");
  }
  for (const other of readAssignments(context)) {
    if (other.id !== assignment.id && !other.closed && other.report === assignment.report) {
      throw context.refusal("report_taken", { report: other.report, id: other.id });
    }
  }
  if (assignment.writes) {
    _checkWrites(assignment.worktree, context);
  }
}

/**
 * Create the assignment of a brief to a peer, or repeat it, and deliver its one line.
 * @param {SendRequest} request
 * @param {Context} context
 * @returns {Outcome}
 */
export function send(request, context) {
  _refuseAutonomous(context);
  _checkPeerName(request.peer, context);
  const peer = readPeers(context).get(request.peer);
  if (peer === undefined) {
    throw context.refusal("stranger", { name: request.peer });
  }
  const brief = _checkedPath(request.brief, context);
  if (!isFile(brief)) {
    throw context.refusal("no_file", { path: brief });
  }
  return _locked(context, brief, () => _sendLocked(request, peer, brief, context));
}

/**
 * @param {SendRequest} request
 * @param {Peer} peer
 * @param {string} brief
 * @param {Context} context
 * @returns {Outcome}
 */
function _sendLocked(request, peer, brief, context) {
  const assignment = _prepare(request, peer, brief, context);
  _checkAssignment(assignment, context);
  // The card is read once here, before the record is written and before the controlling print;
  // the line is built from it and the delivery, the print and the document all carry that line.
  const card = _card(request.peer, context);
  const endpoint = _endpoint(peer, context);
  const gone = _wrapperGone(peer, endpoint, context);
  const offered = delivery.ladder(endpoint, context.channels);
  const channels = _channels(assignment, offered, context);
  if (context.style === "controlling" && !request.confirmed) {
    const usable = channels.filter((channel) => !Object.hasOwn(gone, channel));
    throw context.refusal("controlling", { peer: peer.name, brief, channel: usable[0] });
  }
  // The record is on disk before anything leaves, so a crash after a send cannot lose the
  // assignment; the peer's lock is held from before the record is written until the attempts are
  // written, so an act on the same peer cannot type between them.
  return _locked(context, peer.name, () => {
    writeAssignment(assignment, context);
    const line = _line(assignment, context, card);
    const out = Object.fromEntries(
      Object.entries(gone).map(([name, reason]) => [name, delivery.unavailable(name, reason)]),
    );
    const adapters = { ...context.adapters, ...out };
    const attempts = delivery.deliver(endpoint, line, { channels, adapters, data: context.channels });
    const at = _stamp(context.clock());
    const rows = attempts.map(({ channel, result, reason }) => ({
      incarnation: assignment.incarnation,
      channel,
      result,
      reason,
      at,
    }));
    writeAssignment({ ...assignment, attempts: [...assignment.attempts, ...rows] }, context);
    return _sentOutcome(assignment, { peer, attempts, gaps: offered.gaps }, line, context);
  });
}

/**
 * @param {Assignment} assignment
 * @param {{peer: Peer, attempts: delivery.Attempt[], gaps: readonly string[]}} delivered
 * @param {string} line the line the send built, carried through to the print and the document
 * @param {Context} context
 * @returns {Outcome}
 */
function _sentOutcome(assignment, { peer, attempts, gaps }, line, context) {
  const last = /** @type {delivery.Attempt} */ (attempts.at(-1));
  const values = { id: assignment.id, peer: peer.name, channel: last.channel, native: peer.native, line };
  let following;
  /** @type {"done" | "handed" | "deferred"} */
  let code;
  if (last.result === delivery.Result.SENT) {
    [following, code] = [context.text("next_sent", values), "done"];
  } else if (last.result === delivery.Result.HANDED) {
    [following, code] = [context.text(`next_${last.channel}`, values), "handed"];
  } else {
    [following, code] = [context.text("next_deferred", { brief: assignment.brief, ...values }), "deferred"];
  }
  const lines = [context.text("assignment", { result: last.result, reason: last.reason, ...values })];
  lines.push(...attempts.slice(0, -1).map((item) => context.text("skipped", { ...item })));
  lines.push(...gaps.map((gap) => context.text("gap", { gap })), following);
  const document = {
    id: assignment.id,
    incarnation: assignment.incarnation,
    channel: last.channel,
    result: last.result,
    reason: last.reason,
    gaps: [...gaps],
    native: last.channel === "native" ? peer.native : "",
    line,
    next: following,
  };
  return _outcome(lines, document, context.data.exit[code]);
}

/**
 * Record that a handed line was really sent.
 * @param {string} assignmentId
 * @param {string} channel
 * @param {Context} context
 * @returns {string[]}
 */
export function recordSent(assignmentId, channel, context) {
  const { brief } = readAssignment(assignmentId, context);
  _locked(context, brief, () => {
    const assignment = readAssignment(assignmentId, context);
    const handed = _current(assignment).findLast(
      (attempt) => attempt.channel === channel && attempt.result === delivery.Result.HANDED,
    );
    if (assignment.closed || handed === undefined) {
      throw context.refusal("not_handed", { id: assignment.id, channel });
    }
    const row = { ...handed, result: delivery.Result.SENT, at: _stamp(context.clock()) };
    writeAssignment({ ...assignment, attempts: [...assignment.attempts, row] }, context);
  });
  return [context.text("recorded", { id: assignmentId, channel })];
}

// --------------------------------------------------------------------------------------
// status, acceptance, return, release
// --------------------------------------------------------------------------------------

/**
 * How one assignment, or every one, stands.
 * @param {string} assignmentId empty for every one
 * @param {Context} context
 * @returns {Outcome}
 */
export function status(assignmentId, context) {
  const found = assignmentId ? [readAssignment(assignmentId, context)] : readAssignments(context);
  const views = found.map((assignment) => _view(assignment, context));
  const lines = views.flatMap(({ notes, ...view }) => [context.text("status", view), ...notes]);
  return _outcome(lines.length > 0 ? lines : [context.text("none")], assignmentId ? views[0] : views);
}

/**
 * The state once it changes, or the one it has when `timeout` seconds have passed.
 * @param {Assignment} assignment
 * @param {number} timeout
 * @param {Context} context
 * @returns {string}
 */
function _settledState(assignment, timeout, context) {
  const first = stateOf(assignment, context);
  const last = _current(assignment).at(-1);
  // A deferred send left nothing on its way, so there is nothing to wait for: it is sent again.
  const onItsWay = last !== undefined && last.result !== delivery.Result.DEFERRED;
  const deadline = context.clock() + (onItsWay || first === "working" ? timeout : 0);
  const settled = ["reported", "accepted", "released"];
  let state = first;
  while (state === first && !settled.includes(state) && context.clock() < deadline) {
    context.sleep(context.data.wait_poll_s);
    state = stateOf(readAssignment(assignment.id, context), context);
  }
  return state;
}

/**
 * Poll the files until the state changes or the bound passes; 0 only for a reported or accepted one.
 * @param {string} assignmentId
 * @param {number} timeout
 * @param {Context} context
 * @returns {Outcome}
 */
export function wait(assignmentId, timeout, context) {
  const max = context.data.wait_max_s;
  if (!(timeout >= 0 && timeout <= max)) {
    throw context.refusal("wait_range", { max }, { usage: true });
  }
  const state = _settledState(readAssignment(assignmentId, context), timeout, context);
  const outcome = status(assignmentId, context);
  return { ...outcome, code: state === "reported" || state === "accepted" ? 0 : 1 };
}

/**
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {Report} the ready report, or the refusal that there is none
 */
function _reported(assignment, context) {
  if (assignment.closed) {
    throw context.refusal("closed", { id: assignment.id, state: assignment.closed });
  }
  const report = readReport(assignment, context);
  if (report.kind !== "ready") {
    const state = stateOf(assignment, context);
    const head = context.text("not_reported", { id: assignment.id, state });
    throw new RouteRefusedError([head, ..._notes(assignment, context)]);
  }
  return report;
}

/**
 * @param {Assignment} assignment
 * @param {Report} report
 * @param {Context} context
 */
function _checkReport(assignment, report, context) {
  try {
    checkReport(report.body, briefTexts());
  } catch (exc) {
    if (!(exc instanceof BriefError)) {
      throw exc;
    }
    const path = assignment.report;
    throw new RouteRefusedError(exc.problems.map((problem) => context.text("report_problem", { path, problem })));
  }
}

/**
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {EvaluationRow} the one row of an accepted assignment
 */
function _evaluationRow(assignment, context) {
  const peers = readPeers(context);
  const sent = assignment.attempts.find((item) => item.result === delivery.Result.SENT);
  const first = sent === undefined ? context.clock() : _epoch(sent.at);
  return new EvaluationRow({
    callId: assignment.id,
    operation: context.data.operation,
    role: "",
    targetKind: context.data.target_kind,
    carrier: peers.get(assignment.peer)?.harness ?? "unknown",
    model: context.agents.launch.unknown_model,
    effort: null,
    tokens: null,
    contextBytes: isFile(assignment.brief) ? fs.statSync(assignment.brief).size : 0,
    wallMs: Math.max(0, Math.round((context.clock() - first) * 1000)),
  });
}

/**
 * Close a ready report that passes its contract, and append the one evaluation row; nothing is committed.
 * @param {string} assignmentId
 * @param {Context} context
 * @returns {string[]}
 */
export function accept(assignmentId, context) {
  _refuseAutonomous(context);
  const { brief } = readAssignment(assignmentId, context);
  let notKept = "";
  const instructions = _locked(context, brief, () => {
    const assignment = readAssignment(assignmentId, context);
    const report = _reported(assignment, context);
    _checkReport(assignment, report, context);
    const values = _developerValues(report, context);
    if (!values.some(Boolean)) {
      throw context.refusal("no_developer_line", { id: assignmentId });
    }
    // The peer's lock is taken before the row is appended, so a refused acceptance leaves no row;
    // the count is kept after the assignment is closed — the wrapper that does not answer, or a
    // peer with no terminal, keeps null, and an acceptance whose count cannot be kept succeeds all
    // the same and says so in one line of its own.
    const peer = readPeers(context).get(assignment.peer);
    notKept = "";
    _locked(context, assignment.peer, () => {
      appendEvaluation(_evaluationRow(assignment, context), evaluationsPath(context.mainRoot));
      writeAssignment({ ...assignment, closed: "accepted" }, context);
      const turn = peer !== undefined && peer.terminal !== "" ? context.wrapper.turns(peer.terminal) : null;
      try {
        _writeCare({ turn, cleared_at: "" }, assignment.peer, context);
      } catch (exc) {
        if (!isOSError(exc)) {
          throw exc;
        }
        notKept = context.text("care_keep_failed", { path: _carePath(assignment.peer, context) });
      }
    });
    return values.filter((value) => value !== "" && value !== "none");
  });
  const lines = [
    context.text("accepted", { id: assignmentId }),
    ...instructions.map((instruction) => context.text("developer_word", { instruction })),
  ];
  if (notKept !== "") {
    lines.push(notKept);
  }
  return lines;
}

/**
 * Open the next incarnation of a reported assignment, its remarks written beside the brief.
 * @param {string} assignmentId
 * @param {string} text the remarks
 * @param {Context} context
 * @returns {{returned: Assignment, path: string}}
 */
function _openRound(assignmentId, text, context) {
  const assignment = readAssignment(assignmentId, context);
  _reported(assignment, context);
  // The card is read before the remarks file is written, so a refused return leaves nothing changed.
  _card(assignment.peer, context);
  const count = assignment.returns.length;
  if (count >= context.data.max_returns) {
    throw context.refusal("too_many", { id: assignment.id, count });
  }
  const { dir, name } = posix.parse(assignment.brief);
  const path = pyPath(dir, `${name}-remarks-${assignment.id}-${count + 1}.md`);
  // The peer's lock is taken before the remarks file is written, so a refused return leaves no
  // file and no record, and the retry is not refused because of one.
  const returned = {
    ...assignment,
    incarnation: assignment.incarnation + 1,
    returns: [...assignment.returns, path],
  };
  _locked(context, assignment.peer, () => {
    try {
      writeExclusive(path, text);
    } catch (exc) {
      if (/** @type {NodeJS.ErrnoException} */ (exc).code !== "EEXIST") {
        throw exc;
      }
      throw context.refusal("remarks_taken", { path });
    }
    writeAssignment(returned, context);
  });
  return { returned, path };
}

/**
 * Write numbered remarks beside the brief, open the next incarnation and send it; two returns at most.
 * @param {string} assignmentId
 * @param {string} remarks the file of the remarks
 * @param {Context} context
 * @returns {Outcome}
 */
export function returnReport(assignmentId, remarks, context) {
  _refuseAutonomous(context);
  const text = _readInput(_checkedPath(remarks, context), context);
  const { brief } = readAssignment(assignmentId, context);
  const { returned, path } = _locked(context, brief, () => _openRound(assignmentId, text, context));
  const head = context.text("returned", { id: returned.id, path });
  let outcome;
  try {
    outcome = send({ brief, peer: returned.peer }, context);
  } catch (exc) {
    if (!(exc instanceof RouteRefusedError)) {
      throw exc;
    }
    throw new RouteRefusedError([head, ...exc.lines], exc.code);
  }
  return { ...outcome, lines: [head, ...outcome.lines] };
}

/**
 * State that the peer has stopped, so another may take the assignment.
 * @param {string} assignmentId
 * @param {Context} context
 * @returns {string[]}
 */
export function release(assignmentId, context) {
  _refuseAutonomous(context);
  const { brief } = readAssignment(assignmentId, context);
  const released = _locked(context, brief, () => {
    const assignment = readAssignment(assignmentId, context);
    if (assignment.closed) {
      throw context.refusal("closed", { id: assignment.id, state: assignment.closed });
    }
    writeAssignment({ ...assignment, closed: "released" }, context);
    return assignment;
  });
  return [context.text("released", { id: released.id, peer: released.peer })];
}

// --------------------------------------------------------------------------------------
// the fill and the advice, between assignments (R17)
// --------------------------------------------------------------------------------------

/**
 * The ergon a brief belongs to: the path part right after `.ergon`; null when the path holds none.
 * @param {string} brief
 * @returns {string | null}
 */
function _ergon(brief) {
  const parts = brief.split("/");
  for (let index = 0; index < parts.length - 1; index += 1) {
    if (parts[index] === ERGON_DIR_NAME) {
      return parts[index + 1];
    }
  }
  return null;
}

/**
 * The peer's last delivered assignment: the newest `at` among the `sent` attempts, over all of them.
 * @param {Assignment[]} assignments
 * @returns {Assignment | null}
 */
function _lastDelivered(assignments) {
  /** @type {[number, Assignment] | null} */
  let best = null;
  for (const assignment of assignments) {
    const sent = assignment.attempts.filter((attempt) => attempt.result === delivery.Result.SENT);
    if (sent.length === 0) {
      continue;
    }
    const newest = Math.max(...sent.map((attempt) => _epoch(attempt.at)));
    if (best === null || newest > best[0]) {
      best = [newest, assignment];
    }
  }
  return best === null ? null : best[1];
}

/** The fill's unknown reason for a session cleared since the last assignment; route's own, not session_fill's. */
const CLEARED = "cleared";

/** The unknown-fill codes and the text each reads with. */
const UNKNOWN_TEXTS = /** @type {Record<string, string>} */ (
  Object.freeze({
    [sessionFill.NO_READER]: "care_unknown_no_reader",
    [sessionFill.NO_ASSIGNMENT]: "care_unknown_no_assignment",
    [sessionFill.NO_RECORD]: "care_unknown_no_record",
    [sessionFill.MANY_RECORDS]: "care_unknown_many_records",
    [sessionFill.NO_FILL]: "care_unknown_no_fill",
    [CLEARED]: "care_unknown_cleared",
  })
);

/**
 * What `<state dir>/care/<peer>.json` keeps: the terminal's turn count and when the session was cleared.
 * @typedef {{turn: number | null, cleared_at: string}} Care
 */

/**
 * @param {string} peer
 * @param {Context} context
 * @returns {string}
 */
function _carePath(peer, context) {
  return pyPath(context.stateDir, context.data.care_folder, `${peer}.json`);
}

/**
 * The kept state of `peer`; an absent file is no kept count and no clear, a broken one is refused.
 * @param {string} peer
 * @param {Context} context
 * @returns {Care}
 */
function _readCare(peer, context) {
  const path = _carePath(peer, context);
  let stat;
  try {
    stat = fs.statSync(path);
  } catch (exc) {
    if (/** @type {NodeJS.ErrnoException} */ (exc).code === "ENOENT") {
      return { turn: null, cleared_at: "" };
    }
    if (!isOSError(exc)) {
      throw exc;
    }
    throw context.refusal("broken", { path });
  }
  if (!stat.isFile()) {
    throw context.refusal("broken", { path });
  }
  const row = _readRecord(path);
  if (!isDict(row)) {
    throw context.refusal("broken", { path });
  }
  const fields = /** @type {Record<string, any>} */ (row);
  if (!_careValid(fields)) {
    throw context.refusal("broken", { path });
  }
  return { turn: fields.turn, cleared_at: fields.cleared_at };
}

/**
 * Whether a read care record holds the two fields, each well-formed: a turn that is null or a
 * number with no fractional part up to the last integer a double spells exactly, and a
 * cleared_at that is empty or exactly the form `_stamp` writes at a real time.
 * @param {Record<string, any>} row
 * @returns {boolean}
 */
function _careValid(row) {
  return (
    Object.keys(row).length === 2 &&
    Object.hasOwn(row, "turn") &&
    Object.hasOwn(row, "cleared_at") &&
    (row.turn === null ||
      (typeof row.turn === "number" && Number.isInteger(row.turn) && row.turn <= Number.MAX_SAFE_INTEGER)) &&
    typeof row.cleared_at === "string" &&
    (row.cleared_at === "" || !_stampBroken(row.cleared_at))
  );
}

/** The form `_stamp` writes and no other; a `cleared_at` outside it is a broken record. */
const _STAMP = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\+00:00$/u;

/**
 * Whether a stamp is not of the written form, or not a real time.
 * @param {string} stamp
 * @returns {boolean}
 */
function _stampBroken(stamp) {
  const match = _STAMP.exec(stamp);
  if (match === null) {
    return true;
  }
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number);
  const moment = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
  return (
    moment.getUTCFullYear() !== year ||
    moment.getUTCMonth() + 1 !== month ||
    moment.getUTCDate() !== day ||
    moment.getUTCHours() !== hour ||
    moment.getUTCMinutes() !== minute ||
    moment.getUTCSeconds() !== second
  );
}

/**
 * Persist the kept state atomically.
 * @param {Care} care
 * @param {string} peer
 * @param {Context} context
 */
function _writeCare(care, peer, context) {
  _save({ turn: care.turn, cleared_at: care.cleared_at }, _carePath(peer, context));
}

/**
 * Keep the terminal's count again when an act is done; the wrapper that does not answer keeps null.
 * @param {Peer} peer
 * @param {Context} context
 * @param {Care} care
 * @param {string} [clearedAt]
 */
function _keepCare(peer, context, care, clearedAt) {
  const turn = peer.terminal ? context.wrapper.turns(peer.terminal) : null;
  _writeCare({ turn, cleared_at: clearedAt === undefined ? care.cleared_at : clearedAt }, peer.name, context);
}

/**
 * Whether the session was cleared at or after the peer's last delivered attempt.
 * @param {Care} care
 * @param {Assignment | null} delivered
 * @returns {boolean}
 */
function _clearedSince(care, delivered) {
  if (care.cleared_at === "" || delivered === null) {
    return false;
  }
  const sent = delivered.attempts
    .filter((attempt) => attempt.result === delivery.Result.SENT)
    .map((attempt) => _epoch(attempt.at));
  return _epoch(care.cleared_at) >= Math.max(...sent);
}

/**
 * The fill of the peer's context, the clear counted in: a session cleared since the last delivered
 * attempt has no readable record, and its fill is unknown with its own reason.
 * @param {Care} care
 * @param {Assignment | null} delivered
 * @param {Peer} peer
 * @param {Context} context
 * @returns {sessionFill.Fill}
 */
function _contextFill(care, delivered, peer, context) {
  if (_clearedSince(care, delivered)) {
    return new sessionFill.Fill(null, null, false, CLEARED);
  }
  return _fill(delivered, peer, context);
}

/**
 * A harness home named by the environment (`_learn._home`'s rule); null takes the reader's default.
 * @param {Record<string, string | undefined>} env
 * @param {string} variable
 * @returns {string | null}
 */
function _home(env, variable) {
  const named = env[variable];
  return named === undefined || named === "" ? null : named;
}

/**
 * The fill of the peer's context, read from the record of its last delivered assignment.
 * @param {Assignment | null} delivered
 * @param {Peer} peer
 * @param {Context} context
 * @returns {sessionFill.Fill}
 */
function _fill(delivered, peer, context) {
  if (delivered === null) {
    return new sessionFill.Fill(null, null, false, sessionFill.NO_ASSIGNMENT);
  }
  const sent = delivered.attempts.filter((attempt) => attempt.result === delivery.Result.SENT);
  const since = new Date(Math.min(...sent.map((attempt) => _epoch(attempt.at))) * 1000);
  /** @type {string[]} */
  const acks = [];
  for (let number = 1; number <= delivered.incarnation; number += 1) {
    acks.push(fill(context.data.ack, { id: delivered.id, incarnation: pyStr(number) }));
  }
  return sessionFill.peerFill(
    new sessionFill.FillRequest({
      layout: Object.hasOwn(context.data.record_layouts, peer.harness) ? context.data.record_layouts[peer.harness] : "",
      root: context.mainRoot,
      since,
      acks,
      sessionId: context.sessionId,
      claudeHome: _home(context.env, "CLAUDE_CONFIG_DIR"),
      codexHome: _home(context.env, "CODEX_HOME"),
    }),
  );
}

/**
 * The cap or the share of the window, whichever is less; without a window the cap. Integer math,
 * no float.
 * @param {sessionFill.Fill} fill
 * @param {Context} context
 * @returns {number}
 */
function _threshold(fill, context) {
  const cap = context.data.threshold_tokens;
  if (fill.window === null) {
    return cap;
  }
  return Math.min(cap, Math.floor((fill.window * context.data.threshold_percent) / 100));
}

/**
 * The text key naming why the ergons do not compare, or `""` when they do.
 * @param {string | null} nextPath
 * @param {string | null} nextErgon
 * @param {string | null} lastErgon
 * @returns {string}
 */
function _clauseKey(nextPath, nextErgon, lastErgon) {
  if (nextPath === null) {
    return "care_no_next";
  }
  if (nextErgon === null) {
    return "care_next_not_ergon";
  }
  if (lastErgon === null) {
    return "care_last_not_ergon";
  }
  return "";
}

/**
 * `[word, reason key, clause key]`: the same ergon reads the fill, another clears, a clause sits
 * before.
 * @param {sessionFill.Fill} fill
 * @param {string | null} nextPath
 * @param {string | null} nextErgon
 * @param {string | null} lastErgon
 * @param {number} threshold
 * @returns {[string, string, string]}
 */
function _advice(fill, nextPath, nextErgon, lastErgon, threshold) {
  const comparable = nextPath !== null && nextErgon !== null && lastErgon !== null;
  if (comparable && nextErgon !== lastErgon) {
    return ["clear", "care_clear", ""];
  }
  const clause = comparable ? "" : _clauseKey(nextPath, nextErgon, lastErgon);
  if (fill.tokens !== null && fill.tokens >= threshold) {
    return ["compact", "care_compact", clause];
  }
  if (fill.tokens === null) {
    return ["go on", "care_go_unknown", clause];
  }
  return ["go on", "care_go_on", clause];
}

/**
 * The fill as the line shows it: the number, an estimate's mark, or `unknown` with its reason.
 * @param {sessionFill.Fill} fill
 * @param {Assignment | null} delivered
 * @param {Peer} peer
 * @param {Context} context
 * @returns {string}
 */
function _fillText(fill, delivered, peer, context) {
  if (fill.tokens !== null) {
    return String(fill.tokens) + (fill.estimated ? context.text("care_estimate") : "");
  }
  /** @type {Record<string, unknown>} */
  let values;
  if (fill.unknown === sessionFill.NO_READER) {
    values = { harness: peer.harness };
  } else if (fill.unknown === sessionFill.NO_ASSIGNMENT || fill.unknown === sessionFill.NO_FILL) {
    values = { peer: peer.name };
  } else {
    values = { peer: peer.name, id: delivered !== null ? delivered.id : "" };
  }
  return context.text("care_unknown_fill", { reason: context.text(UNKNOWN_TEXTS[fill.unknown], values) });
}

/**
 * The share of the window, rounded down; absent without a fill or a window.
 * @param {sessionFill.Fill} fill
 * @param {Context} context
 * @returns {string}
 */
function _percentText(fill, context) {
  if (fill.tokens === null || fill.window === null) {
    return context.text("care_absent");
  }
  return context.text("care_percent", { value: Math.floor((fill.tokens * 100) / fill.window) });
}

/**
 * The `--next` path when given: refused when it is not a file.
 * @param {string | null} nextBrief
 * @param {Context} context
 * @returns {string | null}
 */
function _nextPath(nextBrief, context) {
  if (nextBrief === null) {
    return null;
  }
  const path = _checkedPath(nextBrief, context);
  if (!isFile(path)) {
    throw context.refusal("no_file", { path });
  }
  return path;
}

/**
 * The advice word and its reason: wait while an assignment is open, else the table's — unless the
 * session was cleared since the last assignment, when every next brief goes on.
 * @param {{mine: Assignment[], delivered: Assignment | null, fill: sessionFill.Fill, nextPath: string | null,
 *   nextErgon: string | null, lastErgon: string | null, threshold: number, cleared: boolean}} counsel
 * @param {Context} context
 * @returns {[string, string]}
 */
function _word(counsel, context) {
  const openBlock = counsel.mine.find((assignment) => !assignment.closed) ?? null;
  const blocker = counsel.delivered !== null && !counsel.delivered.closed ? counsel.delivered : openBlock;
  if (blocker !== null) {
    return ["wait", context.text("care_wait", { id: blocker.id })];
  }
  if (counsel.cleared) {
    return ["go on", context.text("care_cleared_advice")];
  }
  const [adviceWord, reasonKey, clauseKey] = _advice(
    counsel.fill,
    counsel.nextPath,
    counsel.nextErgon,
    counsel.lastErgon,
    counsel.threshold,
  );
  const reason = context.text(reasonKey);
  return [adviceWord, clauseKey === "" ? reason : `${context.text(clauseKey)}; ${reason}`];
}

/**
 * How full the peer's context is and what to do with it before the next assignment; changes nothing.
 * @param {string} peerName
 * @param {string | null} nextBrief
 * @param {Context} context
 * @returns {Outcome}
 */
function care(peerName, nextBrief, context) {
  _refuseAutonomous(context);
  _checkPeerName(peerName, context);
  const peer = readPeers(context).get(peerName);
  if (peer === undefined) {
    throw context.refusal("stranger", { name: peerName });
  }
  const nextPath = _nextPath(nextBrief, context);
  const mine = readAssignments(context).filter((assignment) => assignment.peer === peerName);
  const delivered = _lastDelivered(mine);
  const kept = _readCare(peerName, context);
  const cleared = _clearedSince(kept, delivered);
  const fill = _contextFill(kept, delivered, peer, context);
  const threshold = _threshold(fill, context);
  const nextErgon = nextPath !== null ? _ergon(nextPath) : null;
  const lastErgon = delivered !== null ? _ergon(delivered.brief) : null;
  const [word, reason] = _word({ mine, delivered, fill, nextPath, nextErgon, lastErgon, threshold, cleared }, context);
  const lines = [
    context.text("care_line", {
      peer: peerName,
      fill: _fillText(fill, delivered, peer, context),
      window: fill.window !== null ? fill.window : context.text("care_absent"),
      percent: _percentText(fill, context),
      threshold,
    }),
    context.text("care_advice", { word, reason }),
  ];
  const document = {
    peer: peerName,
    fill: fill.tokens,
    window: fill.window,
    estimated: fill.estimated,
    threshold,
    next_ergon: nextErgon,
    last_ergon: lastErgon,
    advice: word,
    reason,
  };
  return _outcome(lines, document);
}

// --------------------------------------------------------------------------------------
// the acts: compact and clear, typed between assignments (R17, R18)
// --------------------------------------------------------------------------------------

/**
 * The checks every care act shares: the style, the name, the enrolment.
 * @param {string} peerName
 * @param {Context} context
 * @returns {[Peer, Assignment[]]}
 */
function _carePeer(peerName, context) {
  _refuseAutonomous(context);
  _checkPeerName(peerName, context);
  const peer = readPeers(context).get(peerName);
  if (peer === undefined) {
    throw context.refusal("stranger", { name: peerName });
  }
  return [peer, readAssignments(context).filter((assignment) => assignment.peer === peerName)];
}

/**
 * The peer's open assignment: one not closed, reported or not accepted alike.
 * @param {Assignment[]} mine
 * @returns {Assignment | null}
 */
function _openBlock(mine) {
  return mine.find((assignment) => !assignment.closed) ?? null;
}

/**
 * Refuse when the terminal cannot be seen or runs another session.
 * @param {Peer} peer
 * @param {Context} context
 */
function _careTerminal(peer, context) {
  const { identity, reason } = context.wrapper.identify(peer.terminal);
  if (identity === null) {
    throw context.refusal("no_terminal", { terminal: peer.terminal, reason });
  }
  if (delivery.Identity.fromRecord(peer.identity ?? {}).differs(identity)) {
    throw context.refusal("changed", { name: peer.name, harness: peer.harness, terminal: peer.terminal });
  }
}

/**
 * The developer acts: one line naming the peer and, when the harness has a row, the command.
 * @param {Peer} peer
 * @param {string} command
 * @param {Context} context
 * @returns {Outcome}
 */
function _handed(peer, command, context) {
  const line =
    command !== ""
      ? context.text("care_handed", { peer: peer.name, command })
      : context.text("care_handed_blank", { peer: peer.name, harness: peer.harness });
  return _outcome(
    [line],
    { peer: peer.name, harness: peer.harness, command, result: "handed" },
    context.data.exit.handed,
  );
}

/**
 * Refuse the act that lacks the developer's word, naming what is missing.
 * @param {string} verb
 * @param {Peer} peer
 * @param {string} command
 * @param {{care: Care, fill: sessionFill.Fill}} kept the kept state and the fill read before typing
 * @param {Context} context
 */
function _careConsent(verb, peer, command, { care, fill }, context) {
  if (verb === "clear") {
    throw context.refusal("care_ask_clear");
  }
  if (context.style === "controlling") {
    throw context.refusal("care_controlling", { peer: peer.name, command });
  }
  const now = context.wrapper.turns(peer.terminal);
  if (now === null || care.turn === null || now !== care.turn) {
    const absent = context.text("care_absent");
    throw context.refusal("care_ask_turns", {
      peer: peer.name,
      now: now === null ? absent : String(now),
      kept: care.turn === null ? absent : String(care.turn),
    });
  }
  if (fill.tokens === null) {
    throw context.refusal("care_ask_fill", { peer: peer.name });
  }
}

/**
 * Poll the record until a compaction newer than `before` shows, or the bound passes.
 * @param {sessionFill.Fill} before
 * @param {Assignment | null} delivered
 * @param {Peer} peer
 * @param {Context} context
 * @returns {sessionFill.Fill | null}
 */
function _watchCompaction(before, delivered, peer, context) {
  const deadline = context.clock() + context.data.compact_wait_s;
  for (;;) {
    const after = _fill(delivered, peer, context);
    if (after.estimated && after.tokens !== before.tokens) {
      return after;
    }
    if (context.clock() >= deadline) {
      return null;
    }
    context.sleep(context.data.wait_poll_s);
  }
}

/**
 * The harness's row for the act's verbs, or undefined when the harness has no row of its own —
 * looked up by own property, so a harness named like an object's member finds none.
 * @param {Peer} peer
 * @param {Context} context
 * @returns {{compact: string, clear: string, measured?: string} | undefined}
 */
function _careRow(peer, context) {
  return Object.hasOwn(context.data.care_commands, peer.harness) ? context.data.care_commands[peer.harness] : undefined;
}

/**
 * The act the wrapper's own answer deferred: its text, exit 4.
 * @param {Peer} peer
 * @param {string} command
 * @param {delivery.Attempt} attempt
 * @param {Context} context
 * @returns {Outcome}
 */
function _careDeferred(peer, command, attempt, context) {
  const document = { peer: peer.name, command, result: "deferred", reason: attempt.reason };
  return _outcome([attempt.reason], document, context.data.exit.deferred);
}

/**
 * After the clear was typed: keep the count and the stamp, and say the fill is known again after
 * the next assignment.
 * @param {Peer} peer
 * @param {string} command
 * @param {Care} care
 * @param {Context} context
 * @returns {Outcome}
 */
function _clearedAct(peer, command, care, context) {
  _keepCare(peer, context, care, _stamp(context.clock()));
  return _outcome([context.text("care_cleared", { command, peer: peer.name })], {
    peer: peer.name,
    command,
    result: "cleared",
  });
}

/**
 * After the compact was typed: keep the count, and say whether the record shows a compaction.
 * @param {Peer} peer
 * @param {string} command
 * @param {Care} care
 * @param {{before: sessionFill.Fill, delivered: Assignment | null}} read the fill read before typing
 * @param {Context} context
 * @returns {Outcome}
 */
function _compacted(peer, command, care, { before, delivered }, context) {
  // A session cleared since the last assignment is not watched: its old record cannot show the
  // new compaction, and a record that already ended in one is never reported as the new one.
  const after = before.unknown === CLEARED ? null : _watchCompaction(before, delivered, peer, context);
  _keepCare(peer, context, care);
  const document = {
    peer: peer.name,
    command,
    result: after !== null ? "compacted" : "no_compaction",
    fill_before: before.tokens,
    fill_after: after !== null ? after.tokens : null,
  };
  if (after === null) {
    return _outcome(
      [context.text("care_no_compaction", { command, peer: peer.name })],
      document,
      context.data.exit.refused,
    );
  }
  return _outcome(
    [
      context.text("care_typed", { command, peer: peer.name }),
      context.text("care_compacted", {
        before: _fillText(before, delivered, peer, context),
        after: String(after.tokens),
      }),
    ],
    document,
  );
}

/**
 * Type the harness's own command into the peer's session between assignments, and say what came of it.
 * @param {string} verb
 * @param {string} peerName
 * @param {boolean} confirmed
 * @param {Context} context
 * @returns {Outcome}
 */
function _careAct(verb, peerName, confirmed, context) {
  return _locked(context, peerName, () => {
    const [peer, mine] = _carePeer(peerName, context);
    const blocker = _openBlock(mine);
    if (blocker !== null) {
      throw context.refusal("care_wait", { id: blocker.id });
    }
    const row = _careRow(peer, context);
    if (row === undefined || !Object.hasOwn(row, "measured") || peer.terminal === "") {
      return _handed(peer, row === undefined ? "" : String(row[/** @type {"compact" | "clear"} */ (verb)]), context);
    }
    const command = String(row[/** @type {"compact" | "clear"} */ (verb)]);
    _careTerminal(peer, context);
    const kept = _readCare(peer.name, context);
    const delivered = _lastDelivered(mine);
    const before = _contextFill(kept, delivered, peer, context);
    if (!confirmed) {
      _careConsent(verb, peer, command, { care: kept, fill: before }, context);
    }
    const endpoint = _endpoint(peer, context);
    const attempts = delivery.deliver(endpoint, command, {
      channels: ["wrapper"],
      adapters: context.adapters,
      data: context.channels,
    });
    const attempt = /** @type {delivery.Attempt} */ (attempts.at(-1));
    if (attempt.result === delivery.Result.DEFERRED) {
      return _careDeferred(peer, command, attempt, context);
    }
    if (attempt.result !== delivery.Result.SENT) {
      throw new RouteRefusedError([attempt.reason]);
    }
    if (verb === "clear") {
      return _clearedAct(peer, command, kept, context);
    }
    return _compacted(peer, command, kept, { before, delivered }, context);
  });
}

// --------------------------------------------------------------------------------------
// a headless target (R7): through the launch layer, under the athlos lease
// --------------------------------------------------------------------------------------

/**
 * A headless route: the launch's result, or the recommendation the developer confirms.
 * @typedef {{lines: string[], record: string | null, result: import("./launch.mjs").CallResult | null}} HeadlessOutcome
 */

/**
 * One headless route: the call, its brief, where it runs, and under which style and holder.
 * @typedef {{request: import("./launch.mjs").CallRequest, brief: string, site: import("./launch.mjs").Site,
 *   style: string, holder: import("../park/park.mjs").Holder, confirmed?: boolean}} HeadlessWork
 */

/**
 * The launch layer's `call`, or a stand-in for it.
 * @typedef {(request: import("./launch.mjs").CallRequest, registry: any, stored: any,
 *   site: import("./launch.mjs").Site) => import("./launch.mjs").CallResult} Launcher
 */

/**
 * The draft round record of a launch the developer has not confirmed.
 * @param {HeadlessWork} work
 * @param {any} registry
 * @param {any} stored
 * @param {{agents: any, runtime: any, data: RouteData}} tables
 * @returns {HeadlessOutcome}
 */
function _draft(work, registry, stored, { agents, runtime, data }) {
  const { request, brief, site } = work;
  const build = request.mode === WRITE_MODE ? buildWriteCommand : buildCommand;
  const command = shlexJoin(
    build(agents, runtime, registry, stored, { target: request.target, projectRoot: site.root }),
  );
  const { carrier, model, effort } = request.target;
  const target = `${carrier}:${model || defaultModelToken(agents)}${effort ? `@${effort}` : ""}`;
  const main = gitCommonRoot(site.root) ?? site.root;
  const record = pyPath(localRoot(main), "route", "rounds", `${request.callId}.json`);
  const row = { call_id: request.callId, target_kind: request.targetKind, target };
  _save({ ...row, brief, command, state: "draft" }, record);
  return { lines: fill(data.texts.draft, { target, brief, command, record }).split("\n"), record, result: null };
}

/**
 * Launch the work's call if the style permits it, else record a draft and recommend it.
 *
 * Controlling and unconfirmed: nothing is launched; the brief and the command are printed and the
 * round record `<dev root>/.local/route/rounds/<call_id>.json` reads `draft`. Otherwise the athlos
 * lease of the site's root, when it is a job worktree, is taken through the tree check — so the
 * launch does not write beside another session — and released after it, only when taken here.
 * @param {HeadlessWork} work
 * @param {any} registry
 * @param {any} stored the resolved model aliases
 * @param {{agents: any, runtime: any, data?: RouteData, launcher?: Launcher}} tables `agents.json` and
 *   `runtime.json` parsed
 * @returns {HeadlessOutcome}
 * @throws {import("../park/park.mjs").ParkError} another session holds the athlos or the tree
 * @throws {Error} the launch layer refuses the launch
 */
export function routeHeadless(work, registry, stored, { agents, runtime, data = readData(), launcher }) {
  const { request, site } = work;
  if (work.style === "controlling" && !work.confirmed) {
    return _draft(work, registry, stored, { agents, runtime, data });
  }
  const launch =
    launcher ??
    ((asked, table, aliases, where) => call(agents, runtime, table, aliases, { request: asked, site: where }));
  const texts = parkTexts();
  const unit = activeUnit(site.root, texts);
  const folder = unit === null ? null : athlosFolder(unit.ergon, unit.number);
  let taken = false;
  if (folder !== null) {
    taken = readLease(folder, texts) === null;
    holdUnitInTree(site.root, folder, texts, site.lease, { holder: work.holder });
  }
  let result;
  try {
    result = launch(request, registry, stored, site);
  } finally {
    if (folder !== null && taken) {
      releaseLease(folder);
    }
  }
  return { lines: [result.report], record: null, result };
}

// --------------------------------------------------------------------------------------
// the command line
// --------------------------------------------------------------------------------------

/** @typedef {Record<string, {type: "string" | "boolean", short?: string}>} Options */

/** @type {Options} */
const COMMON_OPTIONS = {
  "project-root": { type: "string" },
  "session-id": { type: "string" },
  "session-provider": { type: "string" },
  help: { type: "boolean", short: "h" },
};

/** @type {Options} */
const JSON_OPTION = { json: { type: "boolean" } };

/**
 * One verb of the command line: its positional (and whether it may be left out), options and required ones.
 * @typedef {{positional?: string, optional?: boolean, options?: Options, required?: string[]}} Verb
 */

/** @type {Record<string, Verb>} */
const VERBS = {
  peers: {},
  enroll: {
    positional: "name",
    options: {
      harness: { type: "string" },
      native: { type: "string" },
      terminal: { type: "string" },
      inbox: { type: "boolean" },
      worktree: { type: "string" },
      replace: { type: "boolean" },
    },
    required: ["harness"],
  },
  open: {
    positional: "name",
    options: { harness: { type: "string" }, worktree: { type: "string" }, model: { type: "string" } },
    required: ["harness", "worktree"],
  },
  send: {
    positional: "brief",
    options: {
      to: { type: "string" },
      report: { type: "string" },
      worktree: { type: "string" },
      writes: { type: "boolean" },
      confirmed: { type: "boolean" },
      ...JSON_OPTION,
    },
    required: ["to"],
  },
  sent: { positional: "id", options: { channel: { type: "string" } }, required: ["channel"] },
  status: { positional: "id", optional: true, options: JSON_OPTION },
  wait: { positional: "id", options: { timeout: { type: "string" }, ...JSON_OPTION } },
  accept: { positional: "id" },
  return: { positional: "id", options: { remarks: { type: "string" } }, required: ["remarks"] },
  release: { positional: "id" },
  care: { positional: "peer", options: { next: { type: "string" }, ...JSON_OPTION } },
  compact: { positional: "peer", options: { confirmed: { type: "boolean" }, ...JSON_OPTION } },
  clear: { positional: "peer", options: { confirmed: { type: "boolean" }, ...JSON_OPTION } },
};

/** A command line the parser refuses. */
class UsageError extends Error {}

/**
 * @typedef {{verb: string, subject: string, values: Record<string, any>}} Parsed
 */

/**
 * Where the verb stands: the first argument that is neither a common option nor such an option's value.
 * @param {readonly string[]} argv
 * @returns {number}
 */
function _verbIndex(argv) {
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith("-")) {
      return index;
    }
    if (COMMON_OPTIONS[token.slice(2)]?.type === "string") {
      index += 1;
    }
  }
  return -1;
}

/**
 * @param {string[]} args
 * @param {Options} options
 * @param {boolean} allowPositionals
 */
function _parseArgs(args, options, allowPositionals) {
  try {
    return parseArgs({ args, options, allowPositionals, strict: true });
  } catch (exc) {
    throw new UsageError(/** @type {Error} */ (exc).message.split("\n")[0]);
  }
}

/**
 * The required arguments that were not given, as the usage error names them.
 * @param {Verb} verb
 * @param {Record<string, any>} values
 * @param {string[]} positionals
 * @returns {string[]}
 */
function _missing(verb, values, positionals) {
  const needed = verb.positional !== undefined && !verb.optional && positionals.length === 0;
  const options = (verb.required ?? []).filter((option) => values[option] === undefined);
  return [...(needed ? [String(verb.positional)] : []), ...options.map((option) => `--${option}`)];
}

/**
 * @param {string} name the verb
 * @param {Verb} verb
 * @param {{values: Record<string, any>, positionals: string[]}} given
 * @returns {string} the verb's positional, empty when it may be and was left out
 */
function _subject(name, verb, { values, positionals }) {
  const missing = _missing(verb, values, positionals);
  if (missing.length > 0) {
    throw new UsageError(`the following arguments are required: ${missing.join(", ")}`);
  }
  const surplus = positionals.slice(verb.positional === undefined ? 0 : 1);
  if (surplus.length > 0) {
    throw new UsageError(`unrecognized arguments: ${surplus.join(" ")}`);
  }
  if (name === "sent" && values.channel !== "native" && values.channel !== "manual") {
    throw new UsageError(`argument --channel: invalid choice: ${strRepr(values.channel)} (choose from native, manual)`);
  }
  return positionals[0] ?? "";
}

/**
 * @param {string[]} argv
 * @returns {Parsed | "help"}
 * @throws {UsageError} the command line is refused
 */
function _parse(argv) {
  const at = _verbIndex(argv);
  const top = _parseArgs(at === -1 ? argv : argv.slice(0, at), COMMON_OPTIONS, false).values;
  if (top.help === true) {
    return "help";
  }
  if (at === -1) {
    throw new UsageError("the following arguments are required: verb");
  }
  const name = argv[at];
  if (!Object.hasOwn(VERBS, name)) {
    const choices = Object.keys(VERBS).join(", ");
    throw new UsageError(`argument verb: invalid choice: ${strRepr(name)} (choose from ${choices})`);
  }
  const verb = VERBS[name];
  const given = _parseArgs(argv.slice(at + 1), { ...COMMON_OPTIONS, ...verb.options }, true);
  const values = { ...top, ...given.values };
  if (values.help === true) {
    return "help";
  }
  return { verb: name, subject: _subject(name, verb, { values, positionals: given.positionals }), values };
}

/**
 * The style in force: the folder's own session or developer setting, else the main checkout's.
 * @param {string} root
 * @param {string} mainRoot
 * @param {string | null} sessionId
 * @returns {string}
 */
export function styleOf(root, mainRoot, sessionId) {
  const data = workStyle.readData();
  let found = workStyle.resolve(root, sessionId, data);
  if (found.source !== "session" && found.source !== "developer" && mainRoot !== root) {
    found = workStyle.resolve(mainRoot, sessionId, data);
  }
  return found.style;
}

/** @type {Record<string, (args: Parsed, context: Context) => Outcome>} */
const HANDLERS = {
  peers: (_args, context) => {
    const lines = [...readPeers(context)]
      .sort(([left], [right]) => codePointCompare(left, right))
      .map(([name, peer]) => context.text("peer", { name, harness: peer.harness, channels: _channelNames(peer) }));
    return _outcome(lines.length > 0 ? lines : [context.text("no_peers")]);
  },
  enroll: ({ subject, values }, context) => {
    const peer = {
      name: subject,
      harness: values.harness,
      native: values.native ?? "",
      terminal: values.terminal ?? "",
      inbox: values.inbox ?? false,
      worktree: values.worktree === undefined ? "" : _checkedPath(values.worktree, context),
      identity: null,
    };
    return _outcome(enroll(peer, context, { replaceExisting: values.replace ?? false }));
  },
  open: ({ subject, values }, context) => {
    const worktree = _checkedPath(values.worktree, context);
    const start = { harness: values.harness, worktree, model: values.model ?? null };
    return _outcome(openSession(subject, start, context));
  },
  send: ({ subject, values }, context) =>
    send(
      {
        brief: subject,
        peer: values.to,
        report: values.report ?? null,
        worktree: values.worktree ?? null,
        writes: values.writes ?? false,
        confirmed: values.confirmed ?? false,
      },
      context,
    ),
  sent: ({ subject, values }, context) => _outcome(recordSent(subject, values.channel, context)),
  status: ({ subject }, context) => status(subject, context),
  wait: ({ subject, values }, context) => wait(subject, values.timeout, context),
  accept: ({ subject }, context) => _outcome(accept(subject, context)),
  return: ({ subject, values }, context) => returnReport(subject, values.remarks, context),
  release: ({ subject }, context) => _outcome(release(subject, context)),
  care: ({ subject, values }, context) => care(subject, values.next ?? null, context),
  compact: ({ subject, values }, context) => _careAct("compact", subject, values.confirmed ?? false, context),
  clear: ({ subject, values }, context) => _careAct("clear", subject, values.confirmed ?? false, context),
};

/**
 * `json.dumps(value, ensure_ascii=False)`: the default separators, non-ASCII kept.
 * @param {unknown} value
 * @returns {string}
 */
function _dumps(value) {
  if (Array.isArray(value)) {
    return `[${value.map(_dumps).join(", ")}]`;
  }
  if (value !== null && typeof value === "object") {
    const members = Object.entries(value).map(([key, item]) => `${JSON.stringify(key)}: ${_dumps(item)}`);
    return `{${members.join(", ")}}`;
  }
  return JSON.stringify(value);
}

/**
 * @param {number} seconds
 */
function _sleep(seconds) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, seconds * 1000);
}

/**
 * What `main` takes from the outside world; a field left out is the process's own. `adapters`
 * replaces channel adapters by name.
 * @typedef {{environ?: Record<string, string | undefined>, cwd?: string, clock?: () => number,
 *   sleep?: (seconds: number) => void, adapters?: Record<string, delivery.Adapter>}} Ports
 */

/**
 * The sending session's harness and id: the flags, else what its marker variable says.
 * @param {Parsed} args
 * @param {Record<string, string | undefined>} env
 * @param {RouteData} data
 * @returns {{sender: string, sessionId: string}}
 */
function _session(args, env, data) {
  const marked = data.sessions.find((row) => env[row.marker]);
  const found =
    marked === undefined
      ? { harness: "", sessionId: "" }
      : { harness: marked.harness, sessionId: env[marked.session_id] ?? "" };
  return {
    sender: args.values["session-provider"] || found.harness,
    sessionId: args.values["session-id"] || found.sessionId,
  };
}

/**
 * @param {Parsed} args
 * @param {{root: string, cwd: string, data: RouteData}} where
 * @param {Ports} ports
 * @returns {Context}
 */
function _context(args, { root, cwd, data }, ports) {
  const env = ports.environ ?? process.env;
  const mainRoot = gitCommonRoot(root) ?? root;
  const { sender, sessionId } = _session(args, env, data);
  const channels = delivery.readData();
  const wrapper = new delivery.Wrapper(env, channels);
  return new Context({
    root,
    mainRoot,
    cwd,
    env,
    actor: actorFromEnvironment(env),
    style: styleOf(root, mainRoot, sessionId || null),
    sender,
    data,
    agents: read(pyPath(embeddedTreeRoot(), "tools", "model_routing", "agents.json")),
    channels,
    wrapper,
    adapters: { ...delivery.defaultAdapters(wrapper, channels), ...ports.adapters },
    clock: ports.clock ?? (() => Date.now() / 1000),
    sleep: ports.sleep ?? _sleep,
    sessionId,
  });
}

/**
 * The verb carried out: its output printed, its exit status returned.
 * @param {Parsed} args
 * @param {Context} context
 * @returns {number}
 */
function _carryOut(args, context) {
  let outcome;
  try {
    outcome = HANDLERS[args.verb](args, context);
  } catch (exc) {
    if (exc instanceof RouteRefusedError) {
      process.stderr.write(exc.lines.map((line) => `route: ${line}\n`).join(""));
      return exc.code;
    }
    if (isOSError(exc) || exc instanceof DataFileError) {
      process.stderr.write(`route: ${/** @type {Error} */ (exc).message}\n`);
      return context.data.exit.refused;
    }
    throw exc;
  }
  process.stdout.write(`${args.values.json ? _dumps(outcome.document) : outcome.lines.join("\n")}\n`);
  return outcome.code;
}

/**
 * The command line with `--timeout` read as a number.
 * @param {string[]} argv
 * @param {RouteData} data
 * @returns {Parsed | "help"}
 * @throws {UsageError}
 */
function _arguments(argv, data) {
  const args = _parse(argv);
  if (args === "help" || args.verb !== "wait") {
    return args;
  }
  const given = args.values.timeout;
  let timeout = data.wait_default_s;
  if (given !== undefined) {
    try {
      timeout = pyFloat(given);
    } catch {
      throw new UsageError(`argument --timeout: invalid float value: ${strRepr(given)}`);
    }
  }
  return { ...args, values: { ...args.values, timeout } };
}

/**
 * CLI entry point.
 * @param {string[]} [argv]
 * @param {Ports} [ports]
 * @returns {number}
 */
export function main(argv = process.argv.slice(2), ports = {}) {
  const data = readData();
  let args;
  try {
    args = _arguments(argv, data);
  } catch (exc) {
    if (!(exc instanceof UsageError)) {
      throw exc;
    }
    process.stderr.write(`${PROG}: error: ${exc.message}\n`);
    return data.exit.usage;
  }
  if (args === "help") {
    process.stdout.write(USAGE);
    return 0;
  }
  const cwd = ports.cwd ?? process.cwd();
  const { root, notice } = resolveProjectRoot(args.values["project-root"] ?? null, cwd);
  if (notice !== null) {
    process.stderr.write(`${notice}\n`);
    return data.exit.refused;
  }
  return _carryOut(args, _context(args, { root, cwd, data }, ports));
}

/**
 * Whether node was told to execute `invoked` as this very module (see `akmon/cli.mjs`).
 * @param {string} invoked `process.argv[1]`, the path node was given
 * @returns {boolean}
 */
function runAsEntryPoint(invoked) {
  const self = fileURLToPath(import.meta.url);
  try {
    return fs.realpathSync(invoked) === fs.realpathSync(self);
  } catch {
    return invoked === self;
  }
}

if (process.argv[1] !== undefined && runAsEntryPoint(process.argv[1])) {
  process.exitCode = main();
}
