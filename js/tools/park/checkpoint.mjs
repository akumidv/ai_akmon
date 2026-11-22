#!/usr/bin/env node
/**
 * The session checkpoint: write, read and continue — the JavaScript twin of `tools/park/checkpoint.py`
 * (A86.1, ADR 0020 D01, ADR 0034 D14). The Python module is the spec: the same files in the same bytes,
 * the same stdout lines, the same `error:` lines, the same exit codes; its docstring carries the full
 * account of the file, where it lives, the one live file and the move. The texts are the shared
 * `tools/park/checkpoint.json`, read once by `main`.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - the dataclasses are frozen plain objects with camelCase keys (`nextAction`, `openCodes`,
 *   `continuePrompt`, `nextSteps`);
 * - the arguments are parsed by `node:util` `parseArgs` (DV12): a usage error is the one line
 *   `checkpoint.mjs: error: …` on stderr and exit 2.
 */

import fs from "node:fs";
import { posix } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { fill, read } from "../../common/jsondata.mjs";
import { ergonRoot, gitCommonRoot, isRelativeTo, resolveProjectRoot } from "../../common/project_root.mjs";
import { isDir, isFile, pyPath, pyStrip, readText } from "../../common/pyvalue.mjs";
import { ParkError, ergonNames, findErgon, headerValues, parkTexts, splitNote, writeFiles } from "./park.mjs";

/**
 * The keys of `tools/park/checkpoint.json`.
 * @typedef {object} CheckpointTexts
 * @property {string} invocation
 * @property {string} none_marker
 * @property {string} empty_value
 * @property {string} title
 * @property {number} body_cap
 * @property {string[]} header_order
 * @property {string[]} required
 * @property {string[]} states
 * @property {string[]} live_states
 * @property {string} moved_state
 * @property {string} working_state
 * @property {string[]} sections
 * @property {string[]} git_fields
 * @property {string[]} date_fields
 * @property {string[]} date_suffixes
 * @property {{next: string, prompt: string}} continue
 * @property {Record<string, string>} errors
 */

/**
 * The machine header of a checkpoint; an unset optional field is the empty marker `—`.
 * @typedef {object} CheckpointHeader
 * @property {string} session
 * @property {string} harness
 * @property {string} unit
 * @property {string} state
 * @property {string} nextAction
 * @property {string} model
 * @property {string} role
 * @property {string} style
 * @property {string} actor
 * @property {string} parent
 * @property {string} worktree
 * @property {string} branch
 * @property {string} base
 * @property {string} brief
 * @property {string} report
 */

/**
 * The five sections, in their order; an empty list is a section with nothing in it.
 * @typedef {object} CheckpointBody
 * @property {string} goal
 * @property {readonly string[]} decisions
 * @property {readonly string[]} openCodes
 * @property {readonly string[]} nextSteps
 * @property {readonly string[]} continuePrompt
 */

/**
 * @typedef {{readonly header: CheckpointHeader, readonly body: CheckpointBody}} Checkpoint
 */

const PROG = "checkpoint.mjs";
const SESSION_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*$/u;
const UNIT_RE = /^(?:[A-Z][0-9]+|_T[0-9]+)(?:\.[0-9]+)?$/u;
const ERGON_PART_RE = /^((?:[A-Z][0-9]+|_T[0-9]+))/u;
const FENCE = "---";
const SECTION_PREFIX = "## ";
const TITLE_PREFIX = "# ";
const OWN_KEYS = ["model", "role", "style", "actor", "worktree", "branch", "base"];
/** @type {readonly {name: string, positionals: number, required: readonly string[], optional: readonly string[]}[]} */
const COMMANDS = [
  { name: "write", positionals: 0, required: ["writer"], optional: ["file"] },
  { name: "read", positionals: 1, required: [], optional: [] },
  { name: "continue", positionals: 1, required: ["session", "harness"], optional: OWN_KEYS },
];
const USAGE = `usage: ${PROG} write --writer SESSION [--file FILE] [--root DIR]
       ${PROG} read SESSION [--root DIR]
       ${PROG} continue PARENT --session SESSION --harness HARNESS [--model M] [--role R] [--style S]
           [--actor A] [--worktree W] [--branch B] [--base C] [--root DIR]
`;

/** A failure the command line reports as one line on stderr with exit 1. */
export class CheckpointError extends ParkError {
  /**
   * @param {string} message
   */
  constructor(message) {
    super(message);
    this.name = "CheckpointError";
  }
}

/**
 * The tool's texts (`checkpoint.json`), read on the call that needs them.
 * @returns {CheckpointTexts}
 */
export function checkpointTexts() {
  return /** @type {CheckpointTexts} */ (read(pyPath(embeddedTreeRoot(), "tools", "park", "checkpoint.json")));
}

/**
 * @param {CheckpointTexts} texts
 * @param {string} code
 * @param {Record<string, unknown>} [values]
 * @returns {CheckpointError}
 */
function _error(texts, code, values = {}) {
  const strings = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]));
  return new CheckpointError(fill(texts.errors[code], strings));
}

/**
 * Refuse a header field that holds a git fact or a date, naming it (R1.3).
 * @param {readonly string[]} lines
 * @param {string} source
 * @param {CheckpointTexts} texts
 */
function _refuseFactFields(lines, source, texts) {
  for (const line of lines) {
    const key = line.split(":")[0];
    if (texts.git_fields.includes(key)) {
      throw _error(texts, "field_git", { path: source, key });
    }
    if (texts.date_fields.includes(key) || texts.date_suffixes.some((suffix) => key.endsWith(suffix))) {
      throw _error(texts, "field_date", { path: source, key });
    }
  }
}

/**
 * @param {readonly string[]} lines
 * @param {string} source
 * @param {CheckpointTexts} texts
 * @returns {Map<string, string>}
 */
function _headerValues(lines, source, texts) {
  _refuseFactFields(lines, source, texts);
  const spec = { order: texts.header_order, listKeys: [], legacy: [], renamed: [] };
  const values = headerValues(lines, source, parkTexts(), spec);
  /** @type {Map<string, string>} */
  const scalars = new Map();
  for (const [key, value] of values) {
    const text = /** @type {string} */ (value);
    if (text !== pyStrip(text)) {
      throw _error(texts, "bad_value", { path: source, key });
    }
    scalars.set(key, text === "" ? texts.empty_value : text);
  }
  for (const key of texts.required) {
    if (!values.get(key)) {
      throw _error(texts, "missing_field", { path: source, key });
    }
  }
  return scalars;
}

/**
 * @param {CheckpointHeader} header
 * @param {string} source
 * @param {CheckpointTexts} texts
 */
function _checkHeader(header, source, texts) {
  if (!SESSION_RE.test(header.session)) {
    throw _error(texts, "bad_session", { value: header.session });
  }
  if (header.unit !== texts.empty_value && !UNIT_RE.test(header.unit)) {
    throw _error(texts, "bad_unit", { path: source, value: header.unit });
  }
  if (!texts.states.includes(header.state)) {
    throw _error(texts, "bad_state", { path: source, value: header.state, states: texts.states.join(", ") });
  }
  const { parent } = header;
  if (parent !== texts.empty_value && (parent.startsWith("/") || parent.split("/").includes(".."))) {
    throw _error(texts, "bad_parent", { path: source, value: parent });
  }
}

/**
 * @param {readonly string[]} lines
 * @param {string} source
 * @param {CheckpointTexts} texts
 * @returns {CheckpointHeader}
 */
function _parseHeader(lines, source, texts) {
  const values = _headerValues(lines, source, texts);
  const empty = texts.empty_value;
  const get = (/** @type {string} */ key) => values.get(key) ?? empty;
  const header = {
    session: get("session"),
    harness: get("harness"),
    unit: get("unit"),
    state: get("state"),
    nextAction: get("next"),
    model: get("model"),
    role: get("role"),
    style: get("style"),
    actor: get("actor"),
    parent: get("parent"),
    worktree: get("worktree"),
    branch: get("branch"),
    base: get("base"),
    brief: get("brief"),
    report: get("report"),
  };
  _checkHeader(header, source, texts);
  return Object.freeze(header);
}

/**
 * @param {string} rest
 * @param {string} source
 * @param {CheckpointTexts} texts
 * @returns {[string, string[]][]}
 */
function _splitSections(rest, source, texts) {
  /** @type {[string, string[]][]} */
  const sections = [];
  for (const line of rest.split("\n")) {
    if (line.startsWith(SECTION_PREFIX)) {
      sections.push([pyStrip(line.slice(SECTION_PREFIX.length)), []]);
    } else if (sections.length > 0) {
      sections[sections.length - 1][1].push(line.replace(/\s+$/u, ""));
    } else if (pyStrip(line) !== "" && !line.startsWith(TITLE_PREFIX)) {
      throw _error(texts, "body_stray", { path: source, sections: texts.sections.join(", ") });
    }
  }
  return sections;
}

/**
 * The lines of a section without the blank edges; the none marker alone is an empty section.
 * @param {readonly string[]} lines
 * @param {CheckpointTexts} texts
 * @returns {string[]}
 */
function _trimmed(lines, texts) {
  let start = 0;
  let end = lines.length;
  while (start < end && lines[start] === "") {
    start += 1;
  }
  while (end > start && lines[end - 1] === "") {
    end -= 1;
  }
  const kept = lines.slice(start, end);
  return kept.length === 1 && kept[0] === texts.none_marker ? [] : kept;
}

/**
 * Refuse a body over its cap, naming the sections that hold more than an even share of it (R1.4).
 * @param {Map<string, string[]>} contents
 * @param {string} source
 * @param {CheckpointTexts} texts
 */
function _checkCap(contents, source, texts) {
  const counts = [...contents].map(
    ([name, lines]) => /** @type {[string, number]} */ ([name, lines.filter((line) => line !== "").length]),
  );
  const total = counts.reduce((sum, [, count]) => sum + count, 0);
  const cap = texts.body_cap;
  if (total <= cap) {
    return;
  }
  const share = Math.floor(cap / texts.sections.length);
  const over = counts
    .sort((a, b) => b[1] - a[1])
    .filter(([, count]) => count > share)
    .map(([name, count]) => `${name} (${count})`);
  throw _error(texts, "body_cap", { path: source, lines: total, cap, over: over.join(", ") });
}

/**
 * @param {readonly string[]} names
 * @param {string} source
 * @param {CheckpointTexts} texts
 */
function _checkSectionNames(names, source, texts) {
  const expected = texts.sections;
  for (const name of names) {
    if (!expected.includes(name)) {
      throw _error(texts, "body_section", { path: source, name, sections: expected.join(", ") });
    }
  }
  if (names.join("\n") !== expected.join("\n")) {
    throw _error(texts, "body_order", {
      path: source,
      found: names.join(", ") || "none",
      sections: expected.join(", "),
    });
  }
}

/**
 * @param {string} rest
 * @param {string} source
 * @param {CheckpointTexts} texts
 * @returns {CheckpointBody}
 */
function _parseBody(rest, source, texts) {
  const sections = _splitSections(rest, source, texts);
  const expected = texts.sections;
  _checkSectionNames(
    sections.map(([name]) => name),
    source,
    texts,
  );
  const contents = new Map(sections.map(([name, lines]) => [name, _trimmed(lines, texts)]));
  const goal = contents.get(expected[0]) ?? [];
  if (goal.length !== 1 || pyStrip(goal[0]) === "") {
    throw _error(texts, "body_goal", { path: source });
  }
  _checkCap(contents, source, texts);
  return Object.freeze({
    goal: goal[0],
    decisions: contents.get(expected[1]) ?? [],
    openCodes: contents.get(expected[2]) ?? [],
    nextSteps: contents.get(expected[3]) ?? [],
    continuePrompt: contents.get(expected[4]) ?? [],
  });
}

/**
 * The checkpoint a file holds; `source` names it in the error.
 * @param {string} text
 * @param {string} source
 * @param {CheckpointTexts} texts
 * @returns {Checkpoint}
 * @throws {CheckpointError} a refused field, a missing one, a bad value, a body that is not the five
 *   sections or is over its cap
 * @throws {ParkError} the header is malformed in the park note's own terms
 */
export function parseCheckpoint(text, source, texts) {
  const { header, rest } = splitNote(text.replaceAll("\r\n", "\n"), source, parkTexts());
  return Object.freeze({ header: _parseHeader(header, source, texts), body: _parseBody(rest, source, texts) });
}

/**
 * @param {CheckpointHeader} header
 * @param {CheckpointTexts} texts
 * @returns {string[]}
 */
function _headerLines(header, texts) {
  const values = /** @type {Record<string, string>} */ ({ ...header, next: header.nextAction });
  return texts.header_order.map((key) => `${key}: ${values[key]}`);
}

/**
 * The file text of `checkpoint`: the header, then the five sections, each in its order.
 * @param {Checkpoint} checkpoint
 * @param {CheckpointTexts} texts
 * @returns {string}
 */
export function renderCheckpoint(checkpoint, texts) {
  const { body } = checkpoint;
  const contents = [[body.goal], body.decisions, body.openCodes, body.nextSteps, body.continuePrompt];
  const lines = [FENCE, ..._headerLines(checkpoint.header, texts), FENCE, ""];
  lines.push(fill(texts.title, { session: checkpoint.header.session }), "");
  for (const [index, heading] of texts.sections.entries()) {
    const content = contents[index];
    lines.push(`${SECTION_PREFIX}${heading}`, "", ...(content.length > 0 ? content : [texts.none_marker]), "");
  }
  return `${lines.join("\n").replace(/\n+$/u, "")}\n`;
}

/**
 * `path` from the main checkout, so every session names one file the same way.
 * @param {string} path
 * @param {string} root
 * @returns {string}
 */
function _relative(path, root) {
  const main = gitCommonRoot(root) ?? root;
  return isRelativeTo(path, main) ? posix.relative(main, path) : path;
}

/**
 * The file of `session` holding `unit`: beside the unit's ergon, or in the ad-hoc folder.
 * @param {string} root
 * @param {string} unit
 * @param {string} session
 * @param {CheckpointTexts} texts
 * @returns {string}
 */
export function checkpointPath(root, unit, session, texts) {
  let folder = pyPath(ergonRoot(root), "sessions");
  if (unit !== texts.empty_value) {
    const match = ERGON_PART_RE.exec(unit);
    folder = pyPath(findErgon(root, /** @type {RegExpExecArray} */ (match)[1], parkTexts()), "sessions");
  }
  return pyPath(folder, `${session}.md`);
}

/**
 * Every checkpoint file of `session`, in the ad-hoc folder and in each live ergon, in that order.
 * @param {string} root
 * @param {string} session
 * @returns {string[]}
 */
export function sessionFiles(root, session) {
  const ergon = ergonRoot(root);
  const folders = [pyPath(ergon, "sessions"), ...ergonNames(root).map((name) => pyPath(ergon, name, "sessions"))];
  return folders.map((folder) => pyPath(folder, `${session}.md`)).filter((path) => isFile(path));
}

/**
 * @param {string} path
 * @param {string} root
 * @param {CheckpointTexts} texts
 * @returns {Checkpoint}
 */
function _readFile(path, root, texts) {
  try {
    return parseCheckpoint(readText(path), _relative(path, root), texts);
  } catch (exc) {
    if (exc instanceof ParkError) {
      throw _error(texts, "unreadable", { path: _relative(path, root), reason: exc.message });
    }
    throw exc;
  }
}

/**
 * @param {string} session
 * @param {CheckpointTexts} texts
 */
function _checkSession(session, texts) {
  if (!SESSION_RE.test(session)) {
    throw _error(texts, "bad_session", { value: session });
  }
}

/**
 * @param {Checkpoint} old
 * @param {string} targetPath
 * @param {CheckpointTexts} texts
 * @returns {Checkpoint}
 */
function _moved(old, targetPath, texts) {
  return Object.freeze({
    ...old,
    header: Object.freeze({ ...old.header, state: texts.moved_state, nextAction: targetPath }),
  });
}

/**
 * Validate `text` as the checkpoint of session `writer` and place it; the path it landed at.
 *
 * The file is rendered from the parsed types, so what is stored is canonical. A live file of the same
 * session elsewhere is moved when `text`'s `parent:` names it, and refused otherwise.
 * @param {string} text
 * @param {string} writer
 * @param {string} root
 * @param {CheckpointTexts} texts
 * @returns {string}
 * @throws {CheckpointError} the text fails `parseCheckpoint`; `writer` is not its session; a second live file
 */
export function writeCheckpoint(text, writer, root, texts) {
  const checkpoint = parseCheckpoint(text, "<input>", texts);
  const { header } = checkpoint;
  if (header.session !== writer) {
    throw _error(texts, "one_writer", { writer, session: header.session });
  }
  const target = checkpointPath(root, header.unit, header.session, texts);
  const live = sessionFiles(root, header.session)
    .filter((path) => path !== target)
    .map((path) => /** @type {[string, Checkpoint]} */ ([path, _readFile(path, root, texts)]))
    .filter(([, held]) => texts.live_states.includes(held.header.state));
  /** @type {[string, string][]} */
  const writes = [];
  if (live.length > 0 && texts.live_states.includes(header.state)) {
    const paths = live.map(([path]) => _relative(path, root)).join(", ");
    if (live.length > 1 || header.parent !== paths) {
      throw _error(texts, "second_live", { session: header.session, paths });
    }
    const [oldPath, old] = live[0];
    writes.push([oldPath, renderCheckpoint(_moved(old, _relative(target, root), texts), texts)]);
  }
  writes.push([target, renderCheckpoint(checkpoint, texts)]);
  for (const [path] of writes) {
    fs.mkdirSync(posix.dirname(path), { recursive: true });
  }
  writeFiles(writes);
  return target;
}

/**
 * The live checkpoint of `session` (or its only one) and the path it was read from.
 * @param {string} root
 * @param {string} session
 * @param {CheckpointTexts} texts
 * @returns {[string, Checkpoint]}
 * @throws {CheckpointError} the session has none, or several with no single live one
 */
export function readCheckpoint(root, session, texts) {
  _checkSession(session, texts);
  const found = sessionFiles(root, session).map(
    (path) => /** @type {[string, Checkpoint]} */ ([path, _readFile(path, root, texts)]),
  );
  const live = found.filter(([, held]) => texts.live_states.includes(held.header.state));
  if (live.length === 1 || (live.length === 0 && found.length === 1)) {
    return (live.length > 0 ? live : found)[0];
  }
  if (found.length === 0) {
    throw _error(texts, "no_checkpoint", { session, ergon: _relative(ergonRoot(root), root) });
  }
  const paths = found.map(([path]) => _relative(path, root)).join(", ");
  throw _error(texts, "several", { session, live: live.length, paths });
}

/**
 * Write the new session's checkpoint under the parent's unit; the path and the parent's Continue prompt.
 * @param {string} parentSession
 * @param {CheckpointHeader} header the new session's own facts; its unit, parent, state and next are set here
 * @param {string} root
 * @param {CheckpointTexts} texts
 * @returns {[string, string]}
 * @throws {CheckpointError} the new session names itself, or the parent has no Continue prompt
 */
export function continueCheckpoint(parentSession, header, root, texts) {
  if (header.session === parentSession) {
    throw _error(texts, "self_parent", { session: parentSession });
  }
  const [parentPath, parent] = readCheckpoint(root, parentSession, texts);
  const parentText = _relative(parentPath, root);
  if (parent.body.continuePrompt.length === 0) {
    throw _error(texts, "no_continue", { session: parentSession, path: parentText });
  }
  const step = fill(texts.continue.next, { path: parentText });
  const own = Object.freeze({
    ...header,
    unit: parent.header.unit,
    parent: parentText,
    state: texts.working_state,
    nextAction: step,
  });
  const ownPath = _relative(checkpointPath(root, own.unit, own.session, texts), root);
  const prompt = fill(texts.continue.prompt, { session: own.session, path: ownPath, parent: parentText });
  const body = Object.freeze({
    goal: parent.body.goal,
    decisions: [],
    openCodes: [],
    nextSteps: [step],
    continuePrompt: [prompt],
  });
  const path = writeCheckpoint(renderCheckpoint({ header: own, body }, texts), own.session, root, texts);
  return [path, parent.body.continuePrompt.join("\n")];
}

/**
 * @param {string[]} argv
 * @returns {string | {command: string, positional: string, values: Record<string, string | undefined>}}
 */
function _parse(argv) {
  const [command, ...rest] = argv;
  const spec = COMMANDS.find((entry) => entry.name === command);
  if (spec === undefined) {
    return `a command is required: write, read or continue`;
  }
  /** @type {Record<string, {type: "string"}>} */
  const options = { root: { type: "string" }, "project-root": { type: "string" } };
  for (const key of [...spec.required, ...spec.optional]) {
    options[key] = { type: "string" };
  }
  try {
    const { values, positionals } = parseArgs({ args: rest, options, allowPositionals: true, strict: true });
    if (positionals.length !== spec.positionals) {
      return `${command} takes ${spec.positionals} positional argument(s), got ${positionals.length}`;
    }
    const missing = spec.required.find((key) => values[key] === undefined);
    if (missing !== undefined) {
      return `the following arguments are required: --${missing}`;
    }
    const kept = /** @type {Record<string, string | undefined>} */ (values);
    return { command: spec.name, positional: positionals[0] ?? "", values: kept };
  } catch (exc) {
    return /** @type {Error} */ (exc).message;
  }
}

/**
 * @param {string | undefined} file
 * @param {CheckpointTexts} texts
 * @returns {string}
 */
function _inputText(file, texts) {
  if (file !== undefined) {
    return readText(file);
  }
  if (process.stdin.isTTY) {
    throw _error(texts, "no_input");
  }
  return fs.readFileSync(0, "utf8");
}

/**
 * @param {Record<string, string | undefined>} values
 * @param {CheckpointTexts} texts
 * @returns {string}
 */
function _rootOf(values, texts) {
  const explicit = values.root ?? values["project-root"] ?? null;
  const { root, notice } = resolveProjectRoot(explicit);
  if (notice !== null) {
    throw new CheckpointError(notice);
  }
  if (explicit !== null && !isDir(root)) {
    throw _error(texts, "no_project_root_dir", { path: root });
  }
  return root;
}

/**
 * CLI entry point; a failure is one stderr line and exit 1.
 * @param {string[]} [argv]
 * @returns {number}
 */
export function main(argv = process.argv.slice(2)) {
  if (argv.includes("-h") || argv.includes("--help")) {
    process.stdout.write(USAGE);
    return 0;
  }
  const parsed = _parse(argv);
  if (typeof parsed === "string") {
    process.stderr.write(`${USAGE}${PROG}: error: ${parsed}\n`);
    return 2;
  }
  const texts = checkpointTexts();
  const { command, positional, values } = parsed;
  try {
    const root = _rootOf(values, texts);
    if (command === "write") {
      const path = writeCheckpoint(_inputText(values.file, texts), /** @type {string} */ (values.writer), root, texts);
      process.stdout.write(`${_relative(path, root)}\n`);
    } else if (command === "read") {
      const [, checkpoint] = readCheckpoint(root, positional, texts);
      process.stdout.write(renderCheckpoint(checkpoint, texts));
    } else {
      const own = Object.fromEntries(OWN_KEYS.map((key) => [key, values[key] ?? "—"]));
      const header = {
        session: /** @type {string} */ (values.session),
        harness: /** @type {string} */ (values.harness),
        unit: "—",
        state: "working",
        nextAction: "—",
        parent: "—",
        brief: "—",
        report: "—",
        ...own,
      };
      const [, prompt] = continueCheckpoint(positional, /** @type {CheckpointHeader} */ (header), root, texts);
      process.stdout.write(`${prompt}\n`);
    }
    return 0;
  } catch (exc) {
    if (exc instanceof ParkError) {
      process.stderr.write(`error: ${exc.message}\n`);
      return 1;
    }
    throw exc;
  }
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
