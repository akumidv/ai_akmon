#!/usr/bin/env node
/**
 * Dispatch: the declared carrier and model for an operation, and the selection over it — the
 * JavaScript twin of `tools/model_routing/dispatch.py` (ADR 0034/D01, ADR 0020 D01). The Python
 * module is the spec: the same input gives the same answer on both sides — the same lines on
 * stdout, the same `dispatch:` line on stderr, the same exit codes.
 *
 * A **dispatch** is one declared entry — operation, role, carrier, model, effort and the
 * constraints under which it may run (ADR 0034/D01). The tool lists the declared dispatches and
 * selects one for an operation in one of four modes (the design §3.2):
 *
 * - `off` — today's behaviour exactly: the session's own carrier serves the operation;
 * - `named` — the session names a dispatch by id;
 * - `explicit` — the session names `carrier:model@effort`;
 * - `auto` — the measured rows rank the eligible dispatches; a missing or stale measurement is a
 *   typed *no-route*, never a silent fallback to another carrier.
 *
 * A target is read and validated by the launch layer (`launchTarget`, ADR 0034/D09), never here:
 * a dispatch can name nothing the second opinion would refuse.
 *
 * The declarations are layered data: the shipped `dispatches.json`, then the project's routing
 * overlay, then the developer's own `<dev root>/.local/dispatches.json`. The strongest layer that
 * declares an operation and a role wins for it.
 *
 * Data (the C102 convention): `main` reads `tools/model_routing/agents.json` once and passes it
 * down; the registry and the declarations are the run's own input and are read where the Python
 * reads them.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - the arguments are parsed by `node:util` `parseArgs` (ADR 0020 D08): a usage error is the one
 *   line `dispatch.mjs: error: …` on stderr and exit 2 (`argparse` prints its usage block with
 *   every error and names the program `dispatch.py`), `-h`/`--help` prints a short usage and
 *   exits 0;
 * - `--project-root` is a top-level option here as it is in the Python: it belongs before the
 *   verb, and a command line that puts it after the verb is refused the way `argparse` refuses
 *   it ("unrecognized arguments: --project-root", exit 2);
 * - a dataclass becomes a frozen class, as it does in `routing.mjs`; a record wider than the
 *   linter's parameter limit takes its fields as one object (the shape `stats.mjs` uses);
 * - `json.loads` accepts the non-JSON literals `NaN`, `Infinity` and `-Infinity`; `JSON.parse`
 *   refuses them, so such a file is "not valid JSON" here;
 * - a score row's `pass_rate` is read as a Python number: a `bool` is an `int` there, so
 *   `true` counts as `1.0`, and it counts as `1` here.
 */

import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { read } from "../../common/jsondata.mjs";
import { aitnaRoot, localRoot, resolveProjectRoot } from "../../common/project_root.mjs";
import {
  dictGet,
  isDict,
  isDir,
  isFile,
  pyPath,
  pySplitlines,
  pyStr,
  pyStrip,
  readText,
  truthy,
} from "../../common/pyvalue.mjs";
import { recordsPackageMode } from "../../common/record.mjs";
import { codePointCompare } from "../../common/sort.mjs";
import {
  buildCommand,
  buildWriteCommand,
  checkWriteLaunch,
  leaseContext,
  substitutionNotice,
  substitutionReason,
} from "./launch.mjs";
import {
  LaunchModeError,
  SessionUnknownError,
  defaultModelToken,
  launchTarget,
  loadRegistry,
  localOverlayPath,
  overlayPath,
  readLocalConfig,
  readModelAliases,
  resolveSession,
} from "./routing.mjs";

/** @typedef {import("./routing.mjs").AgentsData} AgentsData */
/** @typedef {import("../../common/runtime.mjs").RuntimeData} RuntimeData */
/** @typedef {import("../../common/pyvalue.mjs").Json} Json */

/**
 * The fields of one declared dispatch.
 *
 * @typedef {object} DispatchFields
 * @property {string} id
 * @property {string} operation
 * @property {string} role
 * @property {string} carrier
 * @property {string} model
 * @property {string | null} [effort]
 * @property {boolean} [write]
 * @property {string[]} [dataClasses]
 * @property {string[]} [recipientClasses]
 * @property {string} source
 * @property {string} [problem]
 */

/**
 * The fields of a request: the operation, the role, the mode and the constraints.
 *
 * @typedef {object} RequestFields
 * @property {string} operation
 * @property {string} [role]
 * @property {string} [mode]
 * @property {string} [dispatchId]
 * @property {string} [explicit]
 * @property {boolean} [write]
 * @property {string} [dataClass]
 * @property {string} [recipientClass]
 * @property {string} [casesSha]
 */

/**
 * The parsed command line.
 *
 * @typedef {object} Options
 * @property {string} verb
 * @property {string | null} projectRoot
 * @property {boolean} help
 * @property {string} operation
 * @property {string} role
 * @property {string} mode
 * @property {string} dispatchId
 * @property {string} explicit
 * @property {string} casesSha
 * @property {string} scores
 * @property {boolean} dryRun
 * @property {boolean} write
 * @property {string} dataClass
 * @property {string} recipientClass
 * @property {string} sessionProvider
 */

/** The tree the running module belongs to (it holds `tools/model_routing/`). */
const TREE_ROOT = embeddedTreeRoot();

/** The selection modes, in the order of authority; the first is the default. */
export const MODES = ["off", "named", "explicit", "auto"];

/** The file name of the shipped declarations, beside the module that reads them. */
export const DISPATCHES_FILE = "dispatches.json";

const PROG = "dispatch.mjs";

const USAGE = `usage: ${PROG} [-h] [--project-root PROJECT_ROOT] {list,select} ...

List the declared dispatches and select one for an operation.

options:
  -h, --help            show this help message and exit
  --project-root PROJECT_ROOT
                        the project root (default: the nearest)

commands:
  list [--operation OPERATION] [--role ROLE]
  select --operation OPERATION [--role ROLE] [--mode {off,named,explicit,auto}]
         [--id DISPATCH_ID] [--explicit EXPLICIT] [--cases-sha CASES_SHA]
         [--scores SCORES] [--dry-run] [--write] [--data-class DATA_CLASS]
         [--recipient-class RECIPIENT_CLASS] [--session-provider SESSION_PROVIDER]
`;

/** A dispatch declaration is not usable; the message names the file and the entry. */
export class DispatchError extends Error {
  /** @param {string} message */
  constructor(message) {
    super(message);
    this.name = "DispatchError";
  }
}

/** One declared dispatch: the pair that may serve an operation, with its constraints. */
export class Dispatch {
  /**
   * @param {DispatchFields} fields
   */
  constructor(fields) {
    this.id = fields.id;
    this.operation = fields.operation;
    this.role = fields.role;
    this.carrier = fields.carrier;
    this.model = fields.model;
    this.effort = fields.effort ?? null;
    this.write = fields.write ?? false;
    this.dataClasses = [...(fields.dataClasses ?? [])];
    this.recipientClasses = [...(fields.recipientClasses ?? [])];
    this.source = fields.source;
    this.problem = fields.problem ?? "";
    Object.freeze(this);
  }

  /**
   * The pair as a command line spells it: `carrier:model` or `carrier:model@effort`.
   * @returns {string}
   */
  target() {
    return `${this.carrier}:${this.model}` + (this.effort ? `@${this.effort}` : "");
  }
}

/** What the session asks for: the operation, the role, the mode and the constraints. */
export class Request {
  /**
   * @param {RequestFields} fields
   */
  constructor(fields) {
    this.operation = fields.operation;
    this.role = fields.role ?? "";
    this.mode = fields.mode ?? "off";
    this.dispatchId = fields.dispatchId ?? "";
    this.explicit = fields.explicit ?? "";
    this.write = fields.write ?? false;
    this.dataClass = fields.dataClass ?? "";
    this.recipientClass = fields.recipientClass ?? "";
    this.casesSha = fields.casesSha ?? "";
    Object.freeze(this);
  }
}

/**
 * The outcome of a selection: what serves the operation, or why nothing does.
 *
 * `status` is one of `off` (the session's own carrier serves it), `ok` (a dispatch was chosen),
 * `refused` (the request cannot be served as it was asked), `invalid-target` (the launch layer
 * refuses the target the session named) and `no-route` (nothing is eligible, and the check that
 * failed is named).
 */
export class Selection {
  /**
   * @param {string} status
   * @param {Dispatch | null} [dispatch]
   * @param {string} [reason]
   */
  constructor(status, dispatch = null, reason = "") {
    this.status = status;
    this.dispatch = dispatch;
    this.reason = reason;
    Object.freeze(this);
  }
}

/**
 * The shipped declarations: the tree's own `dispatches.json`.
 * @param {string} akmonDir
 * @returns {string}
 */
export function shippedPath(akmonDir) {
  return pyPath(akmonDir, "tools", "model_routing", DISPATCHES_FILE);
}

/**
 * The developer's own declarations, in the checkout's local layer.
 * @param {string} projectRoot
 * @returns {string}
 */
export function localPath(projectRoot) {
  return pyPath(localRoot(projectRoot), DISPATCHES_FILE);
}

/**
 * One JSON object; anything else is an error naming the file.
 * @param {string} path
 * @returns {Record<string, Json>}
 */
function _readJson(path) {
  /** @type {Json} */
  let parsed;
  try {
    parsed = JSON.parse(readText(path));
  } catch (error) {
    if (error instanceof SyntaxError) {
      throw new DispatchError(`${path}: not valid JSON`);
    }
    throw error;
  }
  if (!isDict(parsed)) {
    throw new DispatchError(`${path}: not a JSON object`);
  }
  return parsed;
}

/**
 * The `dispatches` list of a declaration file; a file without one declares nothing.
 * @param {Record<string, Json>} document
 * @returns {Record<string, Json>[]}
 */
function _entries(document) {
  const entries = dictGet(document, "dispatches");
  if (entries === null || entries === undefined) {
    return [];
  }
  if (!Array.isArray(entries)) {
    throw new DispatchError("'dispatches' is not a list");
  }
  return entries.filter((entry) => isDict(entry));
}

/**
 * The id an entry names in an error message — the entry's own, or `?` when it names none.
 * @param {Record<string, Json>} entry
 * @returns {string}
 */
function _entryId(entry) {
  return Object.hasOwn(entry, "id") ? pyStr(entry.id) : "?";
}

/**
 * One required text field of an entry; a missing one is an error naming the entry.
 * @param {Record<string, Json>} entry
 * @param {string} key
 * @param {string} source
 * @returns {string}
 */
function _text(entry, key, source) {
  const value = dictGet(entry, key);
  if (typeof value !== "string" || value === "") {
    throw new DispatchError(`${source}: dispatch '${_entryId(entry)}' needs a '${key}'`);
  }
  return value;
}

/**
 * One optional list of texts; a missing one is an empty list.
 * @param {Record<string, Json>} entry
 * @param {string} key
 * @param {string} source
 * @returns {string[]}
 */
function _texts(entry, key, source) {
  const value = Object.hasOwn(entry, key) ? entry[key] : [];
  if (!Array.isArray(value) || !value.every((item) => typeof item === "string")) {
    throw new DispatchError(`${source}: dispatch '${_entryId(entry)}' needs a list of '${key}'`);
  }
  return /** @type {string[]} */ (value);
}

/**
 * One entry as a dispatch; a field that is missing or of the wrong type is an error.
 * @param {Record<string, Json>} entry
 * @param {string} source
 * @returns {Dispatch}
 */
function _dispatch(entry, source) {
  const effort = dictGet(entry, "effort");
  if (effort !== null && effort !== undefined && typeof effort !== "string") {
    throw new DispatchError(`${source}: dispatch '${_entryId(entry)}' needs a text 'effort'`);
  }
  const write = Object.hasOwn(entry, "write") ? entry.write : false;
  if (typeof write !== "boolean") {
    throw new DispatchError(`${source}: dispatch '${_entryId(entry)}' needs a boolean 'write'`);
  }
  return new Dispatch({
    id: _text(entry, "id", source),
    operation: _text(entry, "operation", source),
    role: _text(entry, "role", source),
    carrier: _text(entry, "carrier", source),
    model: _text(entry, "model", source),
    effort: effort === null || effort === undefined || effort === "" ? null : effort,
    write,
    dataClasses: _texts(entry, "data_classes", source),
    recipientClasses: _texts(entry, "recipient_classes", source),
    source,
  });
}

/**
 * The layers of declarations, weakest first — one layer per file, so that the strongest layer
 * that declares an operation and a role wins for it.
 * @param {AgentsData} agents the parsed `tools/model_routing/agents.json`
 * @param {string} akmonDir
 * @param {string | null} projectRoot
 * @returns {Dispatch[][]}
 */
function _layers(agents, akmonDir, projectRoot) {
  /** @type {Dispatch[][]} */
  const layers = [];
  const shipped = shippedPath(akmonDir);
  if (isFile(shipped)) {
    layers.push(_entries(_readJson(shipped)).map((entry) => _dispatch(entry, shipped)));
  }
  if (projectRoot !== null && projectRoot !== undefined) {
    const overlays = [overlayPath(agents, projectRoot), localOverlayPath(agents, projectRoot), localPath(projectRoot)];
    for (const path of overlays) {
      if (isFile(path)) {
        layers.push(_entries(_readJson(path)).map((entry) => _dispatch(entry, path)));
      }
    }
  }
  return layers;
}

/**
 * The key a dispatch is grouped by: its operation and its role.
 * @param {Dispatch} dispatch
 * @returns {string}
 */
function _key(dispatch) {
  return `${dispatch.operation}\u0000${dispatch.role}`;
}

/**
 * The dispatches of one layer, grouped by their operation and role.
 * @param {Dispatch[]} layer
 * @returns {Map<string, Dispatch[]>}
 */
function _grouped(layer) {
  /** @type {Map<string, Dispatch[]>} */
  const grouped = new Map();
  for (const dispatch of layer) {
    const key = _key(dispatch);
    const group = grouped.get(key);
    if (group === undefined) {
      grouped.set(key, [dispatch]);
    } else {
      group.push(dispatch);
    }
  }
  return grouped;
}

/**
 * The group that wins for every operation and role: the strongest layer that declares it.
 * @param {Dispatch[][]} layers
 * @returns {Map<string, Dispatch[]>}
 */
function _winners(layers) {
  /** @type {Map<string, Dispatch[]>} */
  const winners = new Map();
  for (const layer of layers.slice().reverse()) {
    for (const [key, group] of _grouped(layer)) {
      if (!winners.has(key)) {
        winners.set(key, group);
      }
    }
  }
  return winners;
}

/**
 * The declared dispatches; the strongest layer that declares an operation and a role wins.
 * @param {AgentsData} agents the parsed `tools/model_routing/agents.json`
 * @param {string} akmonDir
 * @param {string | null} [projectRoot]
 * @returns {Dispatch[]}
 */
export function readDispatches(agents, akmonDir, projectRoot = null) {
  const layers = _layers(agents, akmonDir, projectRoot);
  const winners = _winners(layers);
  /** @type {Dispatch[]} */
  const ordered = [];
  /** @type {Set<string>} */
  const seen = new Set();
  for (const layer of layers) {
    for (const dispatch of layer) {
      const key = _key(dispatch);
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      ordered.push(...(winners.get(key) ?? []));
    }
  }
  return ordered;
}

/**
 * Whether `exc` is a refusal of the launch layer: an unknown carrier, a bad effort, an empty target.
 * @param {unknown} exc
 * @returns {exc is Error}
 */
function _isLaunchRefusal(exc) {
  return exc instanceof Error && ["KeyError", "ValueError", "EffortError"].includes(exc.name);
}

/**
 * The dispatches with `problem` set where the launch layer refuses the declared target (R3.3).
 * @param {import("./routing.mjs").AgentsData} agents
 * @param {Dispatch[]} dispatches
 * @param {Json} registry
 * @param {string | null} projectRoot
 * @returns {Dispatch[]}
 */
export function validated(agents, dispatches, registry, projectRoot) {
  return dispatches.map((dispatch) => {
    try {
      launchTarget(agents, registry, dispatch.target(), projectRoot);
      return dispatch;
    } catch (exc) {
      if (!_isLaunchRefusal(exc)) {
        throw exc;
      }
      return new Dispatch({ ...dispatch, problem: exc.message });
    }
  });
}

/**
 * Why the dispatch may not serve the request, or an empty string when it may.
 * @param {Dispatch} dispatch
 * @param {Request} request
 * @returns {string}
 */
export function constraintRefusal(dispatch, request) {
  if (dispatch.problem) {
    return `dispatch '${dispatch.id}' is invalid (${dispatch.source}): ${dispatch.problem}`;
  }
  if (request.write && !dispatch.write) {
    return `dispatch '${dispatch.id}' is read-only and the request may write`;
  }
  if (request.dataClass && !dispatch.dataClasses.includes(request.dataClass)) {
    const allowed = dispatch.dataClasses.join(", ") || "none";
    return `dispatch '${dispatch.id}' may not carry the data class '${request.dataClass}' (it may carry ${allowed})`;
  }
  if (request.recipientClass && !dispatch.recipientClasses.includes(request.recipientClass)) {
    const allowed = dispatch.recipientClasses.join(", ") || "none";
    return (
      `dispatch '${dispatch.id}' may not hand its result to '${request.recipientClass}'` +
      ` (it may hand to ${allowed})`
    );
  }
  return "";
}

/**
 * The score rows of a profile ledger, read as they are; a missing file has none.
 * @param {string} path
 * @returns {Record<string, Json>[]}
 */
export function readScoreRows(path) {
  if (!isFile(path)) {
    return [];
  }
  /** @type {Record<string, Json>[]} */
  const rows = [];
  for (const line of pySplitlines(readText(path))) {
    const text = pyStrip(line);
    if (text === "") {
      continue;
    }
    /** @type {Json} */
    let row;
    try {
      row = JSON.parse(text);
    } catch {
      continue;
    }
    if (isDict(row)) {
      rows.push(row);
    }
  }
  return rows;
}

/**
 * The passing score row of the dispatch's pair on the current case set, or why there is none.
 * @param {Record<string, Json>[]} rows
 * @param {Dispatch} dispatch
 * @param {string} casesSha
 * @returns {[Record<string, Json> | null, string]}
 */
export function passingRow(rows, dispatch, casesSha) {
  if (!casesSha) {
    return [null, "the current case-set hash is unknown"];
  }
  const passing = rows.filter(
    (row) =>
      dictGet(row, "target") === dispatch.carrier &&
      dictGet(row, "model") === dispatch.model &&
      dictGet(row, "cases_sha") === casesSha &&
      truthy(dictGet(row, "sufficient")) &&
      !truthy(dictGet(row, "failed")),
  );
  if (passing.length === 0) {
    return [null, `no passing score row for ${dispatch.target()} on case set ${casesSha}`];
  }
  return [passing[passing.length - 1], ""];
}

/**
 * The pass rate of a score row, or zero when it carries none.
 * @param {Record<string, Json>} row
 * @returns {number}
 */
function _passRate(row) {
  const metrics = dictGet(row, "metrics");
  const value = isDict(metrics) ? dictGet(metrics, "pass_rate") : null;
  if (typeof value === "boolean") {
    return value ? 1 : 0;
  }
  return typeof value === "number" ? value : 0;
}

/**
 * The dispatch the session named, or the refusal that says why it cannot serve.
 * @param {Dispatch[]} dispatches
 * @param {Request} request
 * @returns {Selection}
 */
function _selectNamed(dispatches, request) {
  const fitting = dispatches.filter((dispatch) => dispatch.operation === request.operation);
  const chosen = dispatches.find((dispatch) => dispatch.id === request.dispatchId);
  if (chosen === undefined) {
    const names = fitting.map((dispatch) => dispatch.id).join(", ") || "none";
    return new Selection(
      "refused",
      null,
      `no dispatch '${request.dispatchId}'; the dispatches that fit '${request.operation}' are: ${names}`,
    );
  }
  if (chosen.operation !== request.operation) {
    return new Selection(
      "refused",
      null,
      `dispatch '${chosen.id}' serves the operation '${chosen.operation}', not '${request.operation}'`,
    );
  }
  if (request.role && chosen.role !== request.role) {
    return new Selection(
      "refused",
      null,
      `dispatch '${chosen.id}' serves the role '${chosen.role}', not '${request.role}'`,
    );
  }
  const refusal = constraintRefusal(chosen, request);
  if (refusal) {
    return new Selection("refused", null, refusal);
  }
  return new Selection("ok", chosen);
}

/**
 * The pair the session named outright, or the launch layer's refusal of it.
 * @param {import("./routing.mjs").AgentsData} agents
 * @param {Request} request
 * @param {Json} registry
 * @param {string | null} projectRoot
 * @returns {Selection}
 */
function _selectExplicit(agents, request, registry, projectRoot) {
  let target;
  try {
    target = launchTarget(agents, registry, request.explicit, projectRoot);
  } catch (error) {
    if (!_isLaunchRefusal(error)) {
      throw error;
    }
    return new Selection("invalid-target", null, error.message);
  }
  const model = target.model ?? defaultModelToken(agents);
  const dispatch = new Dispatch({
    id: `explicit:${target.carrier}:${model}`,
    operation: request.operation,
    role: request.role,
    carrier: target.carrier,
    model,
    effort: target.effort,
    source: "explicit",
  });
  return new Selection("ok", dispatch);
}

/**
 * The dispatches that may serve the request at all: its operation, and its role when it names one.
 * @param {Dispatch[]} dispatches
 * @param {Request} request
 * @returns {Dispatch[]}
 */
function _candidates(dispatches, request) {
  return dispatches.filter(
    (dispatch) => dispatch.operation === request.operation && (!request.role || dispatch.role === request.role),
  );
}

/**
 * The eligible dispatch with the best measured row, or the typed no-route that says why not.
 *
 * Automatic selection may only narrow: a dispatch that admission refuses is out, and a dispatch
 * without a fresh passing score row is out. Nothing here falls back to another carrier.
 * @param {Dispatch[]} dispatches
 * @param {Request} request
 * @param {Record<string, Json>[]} rows
 * @returns {Selection}
 */
function _selectAuto(dispatches, request, rows) {
  /** @type {string[]} */
  const reasons = [];
  /** @type {Dispatch[]} */
  const admissible = [];
  for (const dispatch of _candidates(dispatches, request)) {
    const refusal = constraintRefusal(dispatch, request);
    if (refusal) {
      reasons.push(refusal);
    } else {
      admissible.push(dispatch);
    }
  }
  if (admissible.length === 0) {
    return new Selection(
      "no-route",
      null,
      reasons.join("; ") || `no dispatch serves the operation '${request.operation}'`,
    );
  }
  /** @type {[Dispatch, Record<string, Json>][]} */
  const eligible = [];
  for (const dispatch of admissible) {
    const [row, reason] = passingRow(rows, dispatch, request.casesSha);
    if (row === null) {
      reasons.push(reason);
    } else {
      eligible.push([dispatch, row]);
    }
  }
  if (eligible.length === 0) {
    return new Selection("no-route", null, reasons.join("; ") || "no dispatch is eligible");
  }
  eligible.sort((left, right) => {
    const byRate = _passRate(right[1]) - _passRate(left[1]);
    return byRate !== 0 ? byRate : codePointCompare(left[0].id, right[0].id);
  });
  return new Selection("ok", eligible[0][0]);
}

/**
 * The dispatch that serves the request, or the outcome that says why none does.
 *
 * `dispatches` come from `validated`: an entry the launch layer refuses is never selectable.
 * @param {import("./routing.mjs").AgentsData} agents
 * @param {Dispatch[]} dispatches
 * @param {Request} request
 * @param {Json} registry
 * @param {{rows?: Record<string, Json>[], projectRoot?: string | null}} [options]
 * @returns {Selection}
 */
export function select(agents, dispatches, request, registry, { rows = [], projectRoot = null } = {}) {
  if (request.mode === "off") {
    return new Selection("off", null, "the session's own carrier serves the operation");
  }
  if (request.mode === "named") {
    return _selectNamed(dispatches, request);
  }
  if (request.mode === "explicit") {
    return _selectExplicit(agents, request, registry, projectRoot);
  }
  if (request.mode === "auto") {
    return _selectAuto(dispatches, request, rows);
  }
  return new Selection("refused", null, `unknown mode '${request.mode}' (the modes are ${MODES.join(", ")})`);
}

/**
 * One line per declared dispatch: its id, its place and its pair; an invalid one names its layer and why.
 * @param {Dispatch[]} dispatches
 * @param {string} [operation]
 * @param {string} [role]
 * @returns {string[]}
 */
export function listLines(dispatches, operation = "", role = "") {
  /** @type {string[]} */
  const lines = [];
  for (const dispatch of dispatches) {
    if (operation && dispatch.operation !== operation) {
      continue;
    }
    if (role && dispatch.role !== role) {
      continue;
    }
    if (dispatch.problem) {
      lines.push(
        `${dispatch.id} ${dispatch.operation} ${dispatch.role} invalid ${dispatch.source}: ${dispatch.problem}`,
      );
      continue;
    }
    lines.push(
      `${dispatch.id} ${dispatch.operation} ${dispatch.role} ${dispatch.target()}` +
        ` write=${dispatch.write ? "true" : "false"}` +
        ` data=${dispatch.dataClasses.join(",")} recipient=${dispatch.recipientClasses.join(",")}`,
    );
  }
  return lines;
}

/**
 * The tree the shipped declarations are read from: the mount for mounted modes, this tree
 * otherwise.
 * @param {string} projectRoot
 * @returns {string}
 */
function _standardTreeRoot(projectRoot) {
  const mounted = pyPath(aitnaRoot(projectRoot), "akmon");
  if (!recordsPackageMode(projectRoot) && isDir(mounted)) {
    return mounted;
  }
  return TREE_ROOT;
}

/**
 * One option of the command line: its kind and, for a short flag, its letter.
 *
 * @typedef {{type: "string" | "boolean", short?: string}} OptionSpec
 */

/** The options the top level declares. */
/** @type {Record<string, OptionSpec>} */
const TOP_OPTIONS = { "project-root": { type: "string" }, help: { type: "boolean", short: "h" } };

/** The options `list` declares. */
/** @type {Record<string, OptionSpec>} */
const LIST_OPTIONS = { operation: { type: "string" }, role: { type: "string" } };

/** The options `select` declares. */
/** @type {Record<string, OptionSpec>} */
const SELECT_OPTIONS = {
  operation: { type: "string" },
  role: { type: "string" },
  mode: { type: "string" },
  id: { type: "string" },
  explicit: { type: "string" },
  "cases-sha": { type: "string" },
  scores: { type: "string" },
  "dry-run": { type: "boolean" },
  write: { type: "boolean" },
  "data-class": { type: "string" },
  "recipient-class": { type: "string" },
  "session-provider": { type: "string" },
};

/**
 * The flags that take a value, so the scan for the verb knows which token is a value.
 */
const VALUE_FLAGS = new Set([
  "--project-root",
  "--operation",
  "--role",
  "--mode",
  "--id",
  "--explicit",
  "--cases-sha",
  "--scores",
  "--data-class",
  "--recipient-class",
  "--session-provider",
]);

/**
 * The index of the verb: the first token that is neither a flag nor the value of one.
 * @param {string[]} argv
 * @returns {number} the index, or -1 when the command line names no verb
 */
function _verbIndex(argv) {
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token === "--") {
      return index + 1 < argv.length ? index + 1 : -1;
    }
    if (token.startsWith("--")) {
      const name = token.includes("=") ? token.slice(0, token.indexOf("=")) : token;
      if (!token.includes("=") && VALUE_FLAGS.has(name)) {
        index += 1;
      }
      continue;
    }
    if (token.startsWith("-") && token.length > 1) {
      continue;
    }
    return index;
  }
  return -1;
}

/**
 * The tokens the verb does not declare — `argparse`'s "unrecognized arguments".
 *
 * An unknown option consumes no value: the token that follows it is a positional of its own, so
 * both land in the list, as `argparse` puts them there.
 * @param {string[]} argv
 * @param {Record<string, OptionSpec>} options the options the verb declares
 * @returns {string[]}
 */
function _unrecognized(argv, options) {
  /** @type {string[]} */
  const extras = [];
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token === "--") {
      extras.push(...argv.slice(index + 1));
      break;
    }
    if (token.startsWith("--")) {
      const name = token.includes("=") ? token.slice(0, token.indexOf("=")) : token;
      const option = Object.hasOwn(options, name.slice(2)) ? options[name.slice(2)] : undefined;
      if (option === undefined) {
        extras.push(token);
        continue;
      }
      if (!token.includes("=") && option.type === "string") {
        index += 1;
      }
      continue;
    }
    extras.push(token);
  }
  return extras;
}

/**
 * Whether the command line asks for the help: `-h` or `--help`, anywhere a flag may stand.
 * @param {string[]} argv
 * @returns {boolean}
 */
function _wantsHelp(argv) {
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token === "-h" || token === "--help") {
      return true;
    }
    if (token.startsWith("--")) {
      const name = token.includes("=") ? token.slice(0, token.indexOf("=")) : token;
      if (!token.includes("=") && VALUE_FLAGS.has(name)) {
        index += 1;
      }
    }
  }
  return false;
}

/**
 * The one-line usage error `parseArgs` words, in the Python's `argparse` wording.
 * @param {unknown} error
 * @returns {string}
 */
function _usageMessage(error) {
  const code = /** @type {{code?: string}} */ (error).code;
  const message = /** @type {Error} */ (error).message ?? "";
  if (code === "ERR_PARSE_ARGS_UNKNOWN_OPTION") {
    const found = /Unknown option '([^']+)'/.exec(message);
    return `unrecognized arguments: ${found === null ? "" : found[1]}`;
  }
  if (code === "ERR_PARSE_ARGS_UNEXPECTED_POSITIONAL") {
    const found = /Unexpected argument '([^']+)'/.exec(message);
    return `unrecognized arguments: ${found === null ? "" : found[1]}`;
  }
  if (code === "ERR_PARSE_ARGS_INVALID_OPTION_VALUE") {
    const found = /Option '(--[^ ]+)/.exec(message);
    const option = found === null ? "" : found[1];
    return message.includes("does not take an argument")
      ? `argument ${option}: does not take an argument`
      : `argument ${option}: expected one argument`;
  }
  return message.split("\n")[0];
}

/**
 * The parsed options, or the one-line usage error.
 * @param {string[]} args
 * @param {Record<string, OptionSpec>} options
 * @returns {{values: Record<string, unknown>, error: string | null}}
 */
function _parseArgs(args, options) {
  try {
    const parsed = parseArgs({ args, options, allowPositionals: false, strict: true });
    return { values: /** @type {Record<string, unknown>} */ (parsed.values), error: null };
  } catch (error) {
    return { values: {}, error: _usageMessage(error) };
  }
}

/**
 * The problem the verb's own options carry, or `null` when they are sound.
 * @param {string} verb
 * @param {Record<string, unknown>} values
 * @param {string} mode
 * @returns {string | null}
 */
function _verbProblem(verb, values, mode) {
  if (!MODES.includes(mode)) {
    return `argument --mode: invalid choice: '${mode}' (choose from ${MODES.join(", ")})`;
  }
  if (verb === "select" && typeof values.operation !== "string") {
    return "the following arguments are required: --operation";
  }
  return null;
}

/**
 * The options of a command line that asked for the help.
 * @param {string} verb
 * @param {string | null} projectRoot
 * @returns {Options}
 */
function _helpOptions(verb, projectRoot) {
  return {
    verb,
    projectRoot,
    help: true,
    operation: "",
    role: "",
    mode: "off",
    dispatchId: "",
    explicit: "",
    casesSha: "",
    scores: "",
    dryRun: false,
    write: false,
    dataClass: "",
    recipientClass: "",
    sessionProvider: "",
  };
}

/**
 * The options of a sound command line.
 * @param {string} verb
 * @param {string | null} projectRoot
 * @param {Record<string, unknown>} values
 * @param {string} mode
 * @returns {Options}
 */
function _options(verb, projectRoot, values, mode) {
  const text = (/** @type {string} */ key) => (typeof values[key] === "string" ? values[key] : "");
  return {
    verb,
    projectRoot,
    help: false,
    operation: text("operation"),
    role: text("role"),
    mode,
    dispatchId: text("id"),
    explicit: text("explicit"),
    casesSha: text("cases-sha"),
    scores: text("scores"),
    dryRun: values["dry-run"] === true,
    write: values.write === true,
    dataClass: text("data-class"),
    recipientClass: text("recipient-class"),
    sessionProvider: text("session-provider"),
  };
}

/**
 * The values the two halves of the command line carry, or the one-line usage error.
 * @param {string[]} prefix the tokens before the verb
 * @param {string[]} rest the tokens after the verb
 * @param {Record<string, OptionSpec>} verbOptions the options the verb declares
 * @returns {{top: Record<string, unknown>, chosen: Record<string, unknown>, error: string | null}}
 */
function _readValues(prefix, rest, verbOptions) {
  const extras = [..._unrecognized(prefix, TOP_OPTIONS), ..._unrecognized(rest, verbOptions)];
  if (extras.length > 0) {
    return { top: {}, chosen: {}, error: `unrecognized arguments: ${extras.join(" ")}` };
  }
  const top = _parseArgs(prefix, TOP_OPTIONS);
  if (top.error !== null) {
    return { top: {}, chosen: {}, error: top.error };
  }
  const chosen = _parseArgs(rest, { ...verbOptions, help: { type: "boolean", short: "h" } });
  if (chosen.error !== null) {
    return { top: {}, chosen: {}, error: chosen.error };
  }
  return { top: top.values, chosen: chosen.values, error: null };
}

/**
 * The options of the verb's half of the command line.
 * @param {string} verb
 * @param {string[]} prefix the tokens before the verb
 * @param {string[]} rest the tokens after the verb
 * @returns {Options | string} the options, or the one-line usage error
 */
function _parseVerb(verb, prefix, rest) {
  const verbOptions = verb === "list" ? LIST_OPTIONS : SELECT_OPTIONS;
  const read = _readValues(prefix, rest, verbOptions);
  if (read.error !== null) {
    return read.error;
  }
  const projectRoot = typeof read.top["project-root"] === "string" ? read.top["project-root"] : null;
  if (read.top.help === true || read.chosen.help === true) {
    return _helpOptions(verb, projectRoot);
  }
  const mode = typeof read.chosen.mode === "string" ? read.chosen.mode : "off";
  const problem = _verbProblem(verb, read.chosen, mode);
  if (problem !== null) {
    return problem;
  }
  return _options(verb, projectRoot, read.chosen, mode);
}

/**
 * The command line, read the way `argparse` reads it: the verb comes first, the options of the
 * verb follow it, and an option the verb does not declare is unrecognized.
 * @param {string[]} argv
 * @returns {Options | string} the options, or the one-line usage error
 */
function _parse(argv) {
  const verbIndex = _verbIndex(argv);
  if (verbIndex === -1) {
    return "the following arguments are required: verb";
  }
  const verb = argv[verbIndex];
  if (verb !== "list" && verb !== "select") {
    return `argument verb: invalid choice: '${verb}' (choose from list, select)`;
  }
  return _parseVerb(verb, argv.slice(0, verbIndex), argv.slice(verbIndex + 1));
}

/**
 * Whether `exc` is a failure the tool reports as one `dispatch:` line and exit 2.
 * @param {unknown} exc
 * @returns {exc is Error}
 */
function _isReportable(exc) {
  if (!(exc instanceof Error)) {
    return false;
  }
  return ["DispatchError", "OverlayError", "ValueError", "KeyError", "SyntaxError"].includes(exc.name);
}

/**
 * The registry and the declarations of this run, or the line that says why they are not there.
 * @param {string} root
 * @returns {{agents: AgentsData | null, registry: Json | null, dispatches: Dispatch[], error: string | null}}
 */
function _load(root) {
  try {
    const agents = /** @type {AgentsData} */ (read(pyPath(TREE_ROOT, "tools", "model_routing", "agents.json")));
    const akmonDir = _standardTreeRoot(root);
    const registry = loadRegistry(agents, akmonDir, root);
    return {
      agents,
      registry,
      dispatches: validated(agents, readDispatches(agents, akmonDir, root), registry, root),
      error: null,
    };
  } catch (exc) {
    if (!_isReportable(exc)) {
      throw exc;
    }
    return { agents: null, registry: null, dispatches: [], error: exc.message };
  }
}

/**
 * Print the declared dispatches.
 * @param {Dispatch[]} dispatches
 * @param {Options} options
 * @returns {number} the exit code
 */
function _list(dispatches, options) {
  for (const line of listLines(dispatches, options.operation, options.role)) {
    process.stdout.write(`${line}\n`);
  }
  return 0;
}

/**
 * Print the argv the launch layer builds for the chosen dispatch (no prompt); 2 when it cannot be built.
 * @param {AgentsData} agents
 * @param {Dispatch} dispatch
 * @param {Json} registry
 * @param {string} root
 * @param {boolean} write whether the launch may write: the argv is then the carrier's write fence
 * @returns {number} the exit code
 */
function _printCommand(agents, dispatch, registry, root, write) {
  try {
    const runtime = /** @type {RuntimeData} */ (read(pyPath(TREE_ROOT, "common", "runtime.json")));
    const target = launchTarget(agents, registry, dispatch.target(), root);
    const build = write ? buildWriteCommand : buildCommand;
    const command = build(agents, runtime, registry, readModelAliases(agents, root), {
      target,
      projectRoot: root,
    });
    process.stdout.write(`${command.join(" ")}\n`);
    return 0;
  } catch (exc) {
    if (
      !(exc instanceof Error) ||
      !["KeyError", "ValueError", "EffortError", "UnresolvedAliasError", "UnpinnableModelError"].includes(exc.name)
    ) {
      throw exc;
    }
    process.stderr.write(`dispatch: ${exc.message}\n`);
    return 2;
  }
}

/**
 * Select the dispatch that serves the operation, and print the outcome.
 * @param {AgentsData} agents
 * @param {Json} registry
 * @param {Dispatch[]} dispatches
 * @param {Options} options
 * @param {string} root
 * @returns {number} the exit code
 */
function _select(agents, registry, dispatches, options, root) {
  const request = new Request({
    operation: options.operation,
    role: options.role,
    mode: options.mode,
    dispatchId: options.dispatchId,
    explicit: options.explicit,
    write: options.write,
    dataClass: options.dataClass,
    recipientClass: options.recipientClass,
    casesSha: options.casesSha,
  });
  const rows = options.scores === "" ? [] : readScoreRows(options.scores);
  const selection = select(agents, dispatches, request, registry, { rows, projectRoot: root });
  return _report(agents, selection, { options, request, registry, root });
}

/**
 * The carrier the session runs on: the flag, else the bound session, else `null` when nothing names it.
 * @param {AgentsData} agents
 * @param {Options} options
 * @param {Json} registry
 * @param {string} root
 * @returns {string | null}
 */
function _sessionCarrier(agents, options, registry, root) {
  if (options.sessionProvider !== "") {
    return options.sessionProvider;
  }
  try {
    return resolveSession(agents, registry, readLocalConfig(agents, root)).provider;
  } catch (exc) {
    if (exc instanceof SessionUnknownError) {
      return null;
    }
    throw exc;
  }
}

/**
 * Why the write-capable launch of the chosen dispatch may not run here, or an empty string when it may (R2).
 * @param {AgentsData} agents
 * @param {Dispatch} chosen
 * @param {Json} registry
 * @param {string} root
 * @returns {string}
 */
function _writeRefusal(agents, chosen, registry, root) {
  try {
    checkWriteLaunch(agents, registry, chosen.carrier, root, leaseContext(Date.now() / 1000));
  } catch (exc) {
    if (exc instanceof LaunchModeError) {
      return exc.message;
    }
    throw exc;
  }
  return "";
}

/**
 * Print a chosen dispatch, with its disclosure and its command, and return the exit code.
 * @param {AgentsData} agents
 * @param {Dispatch} chosen
 * @param {{options: Options, request: Request, registry: Json, root: string}} context
 * @returns {number}
 */
function _reportChosen(agents, chosen, { options, request, registry, root }) {
  const refusal = options.write ? _writeRefusal(agents, chosen, registry, root) : "";
  if (refusal !== "") {
    process.stderr.write(`dispatch: ${refusal}\n`);
    return 2;
  }
  process.stdout.write(`${chosen.id} ${chosen.target()}\n`);
  const reason = substitutionReason(agents, request.mode, chosen.id, chosen.target());
  const model = chosen.model === defaultModelToken(agents) ? null : chosen.model;
  const session = _sessionCarrier(agents, options, registry, root);
  const notice = substitutionNotice(agents, session, chosen.carrier, model, reason);
  if (notice !== null) {
    process.stderr.write(`${notice}\n`);
  }
  return options.dryRun ? _printCommand(agents, chosen, registry, root, options.write) : 0;
}

/**
 * Print the outcome of a selection and return its exit code (the codes are `main`'s).
 * @param {AgentsData} agents
 * @param {Selection} selection
 * @param {{options: Options, request: Request, registry: Json, root: string}} context
 * @returns {number}
 */
function _report(agents, selection, context) {
  if (selection.status === "ok" && selection.dispatch !== null) {
    return _reportChosen(agents, selection.dispatch, context);
  }
  if (selection.status === "off") {
    process.stdout.write("off\n");
    return 0;
  }
  if (selection.status === "no-route") {
    process.stdout.write(`no-route: ${selection.reason}\n`);
    return 3;
  }
  process.stderr.write(`dispatch: ${selection.reason}\n`);
  return selection.status === "invalid-target" ? 2 : 1;
}

/**
 * CLI entry point: list the declared dispatches, or select one for an operation.
 *
 * Exit codes: 0 the selection is made (or the mode is off), 1 the request is refused, 2 a usage
 * error, a target the launch layer refuses, or a write-capable launch that cannot be fenced to a
 * job worktree under its lease, 3 nothing is eligible and the outcome is a typed no-route. A
 * selection that leaves the session's own carrier prints one line of disclosure on stderr.
 * @param {string[]} [argv] the arguments (default: the process's)
 * @returns {number} The process exit code.
 */
export function main(argv = process.argv.slice(2)) {
  if (_wantsHelp(argv)) {
    process.stdout.write(USAGE);
    return 0;
  }
  const options = _parse(argv);
  if (typeof options === "string") {
    process.stderr.write(`${PROG}: error: ${options}\n`);
    return 2;
  }
  if (options.help) {
    process.stdout.write(USAGE);
    return 0;
  }
  const { root, notice } = resolveProjectRoot(options.projectRoot);
  if (notice) {
    process.stderr.write(`${notice}\n`);
  }
  const loaded = _load(root);
  if (loaded.error !== null) {
    process.stderr.write(`dispatch: ${loaded.error}\n`);
    return 2;
  }
  if (options.verb === "list") {
    return _list(loaded.dispatches, options);
  }
  return _select(
    /** @type {AgentsData} */ (loaded.agents),
    /** @type {Json} */ (loaded.registry),
    loaded.dispatches,
    options,
    root,
  );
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
