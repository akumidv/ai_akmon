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
import { gitCommonRoot, localRoot, resolvePath, resolveProjectRoot } from "../../common/project_root.mjs";
import {
  isDict,
  isDir,
  isFile,
  isOSError,
  isPrintable,
  pyFloat,
  pyPath,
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
import { acquireLease, activeUnit, athlosFolder, parkTexts, readLease, releaseLease } from "../park/park.mjs";
import * as delivery from "./delivery.mjs";
import {
  EvaluationRow,
  appendEvaluation,
  buildCommand,
  buildWriteCommand,
  call,
  evaluationsPath,
  jobWorktree,
  leaseContext,
  newCallId,
} from "./launch.mjs";
import {
  LaunchModeError,
  WRITE_MODE,
  defaultModelToken,
  loadRegistry,
  readModelAliases,
  resolveOpinionModel,
} from "./routing.mjs";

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
 * @property {string} line_remarks
 * @property {string} ack
 * @property {string} ready
 * @property {string} report_name
 * @property {number} max_returns
 * @property {number} native_name_max
 * @property {number} wait_default_s
 * @property {number} wait_max_s
 * @property {number} wait_poll_s
 * @property {number} lock_stale_s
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
   *   adapters: Record<string, delivery.Adapter>, clock: () => number, sleep: (seconds: number) => void}} fields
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
 * @param {Assignment} assignment
 * @param {Context} context
 * @returns {string}
 */
function _line(assignment, context) {
  const { data } = context;
  const line = fill(data.line, {
    brief: assignment.brief,
    report: assignment.report,
    ack: _ack(assignment, context),
    ready: fill(data.ready, { id: assignment.id }),
  });
  const remarks = assignment.returns.at(-1);
  return remarks === undefined ? line : line + fill(data.line_remarks, { remarks });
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
 * @param {string} worktree
 * @param {Context} context
 */
function _checkWrites(worktree, context) {
  try {
    jobWorktree(context.agents, worktree || context.root, leaseContext(context.clock()));
  } catch (exc) {
    if (!(exc instanceof LaunchModeError)) {
      throw exc;
    }
    throw context.refusal("no_worktree", { reason: exc.message });
  }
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
  const endpoint = _endpoint(peer, context);
  const gone = _wrapperGone(peer, endpoint, context);
  const offered = delivery.ladder(endpoint, context.channels);
  const channels = _channels(assignment, offered, context);
  if (context.style === "controlling" && !request.confirmed) {
    const usable = channels.filter((channel) => !Object.hasOwn(gone, channel));
    throw context.refusal("controlling", { peer: peer.name, brief, channel: usable[0] });
  }
  // The record is on disk before anything leaves, so a crash after a send cannot lose the assignment.
  writeAssignment(assignment, context);
  const line = _line(assignment, context);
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
  return _sentOutcome(assignment, { peer, attempts, gaps: offered.gaps }, context);
}

/**
 * @param {Assignment} assignment
 * @param {{peer: Peer, attempts: delivery.Attempt[], gaps: readonly string[]}} delivered
 * @param {Context} context
 * @returns {Outcome}
 */
function _sentOutcome(assignment, { peer, attempts, gaps }, context) {
  const last = /** @type {delivery.Attempt} */ (attempts.at(-1));
  const line = _line(assignment, context);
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
  _locked(context, brief, () => {
    const assignment = readAssignment(assignmentId, context);
    _checkReport(assignment, _reported(assignment, context), context);
    appendEvaluation(_evaluationRow(assignment, context), evaluationsPath(context.mainRoot));
    writeAssignment({ ...assignment, closed: "accepted" }, context);
  });
  return [context.text("accepted", { id: assignmentId })];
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
  const count = assignment.returns.length;
  if (count >= context.data.max_returns) {
    throw context.refusal("too_many", { id: assignment.id, count });
  }
  const { dir, name } = posix.parse(assignment.brief);
  const path = pyPath(dir, `${name}-remarks-${assignment.id}-${count + 1}.md`);
  try {
    writeExclusive(path, text);
  } catch (exc) {
    if (/** @type {NodeJS.ErrnoException} */ (exc).code !== "EEXIST") {
      throw exc;
    }
    throw context.refusal("remarks_taken", { path });
  }
  const returned = {
    ...assignment,
    incarnation: assignment.incarnation + 1,
    returns: [...assignment.returns, path],
  };
  writeAssignment(returned, context);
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
 * lease of the site's root, when it is a job worktree, is held for the launch's duration.
 * @param {HeadlessWork} work
 * @param {any} registry
 * @param {any} stored the resolved model aliases
 * @param {{agents: any, runtime: any, data?: RouteData, launcher?: Launcher}} tables `agents.json` and
 *   `runtime.json` parsed
 * @returns {HeadlessOutcome}
 * @throws {import("../park/park.mjs").ParkError} another session holds the athlos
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
    acquireLease(folder, work.holder, texts, site.lease);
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
