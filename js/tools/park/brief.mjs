#!/usr/bin/env node
/**
 * The brief and the report: check a stage's two records against their contracts — the JavaScript twin of
 * `tools/park/brief.py` (A86.1, ADR 0020 D01, ADR 0034 D14). The Python module is the spec: the same
 * problems in the same order, the same lines, the same exit codes; its docstring carries the contract.
 * The texts are the shared `tools/park/brief.json`.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - the arguments are parsed by `node:util` `parseArgs` (DV12): a usage error is the one line
 *   `brief.mjs: error: …` on stderr and exit 2.
 */

import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { fill, read } from "../../common/jsondata.mjs";
import { resolveProjectRoot } from "../../common/project_root.mjs";
import { isDir, pyPath, pyStrip, readText } from "../../common/pyvalue.mjs";
import { ParkError } from "./park.mjs";

/**
 * The keys of `tools/park/brief.json`.
 * @typedef {object} BriefTexts
 * @property {string[]} none_words
 * @property {string[]} brief_sections
 * @property {string[]} report_sections
 * @property {Record<string, string>} sections
 * @property {string[]} source_statuses
 * @property {string[]} routes
 * @property {string[]} table_columns
 * @property {Record<string, string>} problems
 * @property {Record<string, string>} parts
 * @property {Record<string, string>} errors
 * @property {Record<string, string>} ok
 */

/** @typedef {readonly [string, string[]]} Section */

const PROG = "brief.mjs";
const SECTION_PREFIX = "## ";
const BULLET = /^[-*]\s+/u;
const CHECKPOINT_PATH = /checkpoint[^\n]*\.md/iu;
const PIN = /^(.+)@[0-9a-f]{7,40}$/u;
const URL_START = /^https?:\/\//u;
const OPEN_ITEM = /^(D-[A-Za-z0-9][A-Za-z0-9_-]*):\s*(.+)$/su;
const NUMBERED = /^[0-9]+[.)]\s+\S/u;
const ARROW = /(?:→|->)\s*[^\s`]/u;
const SEPARATOR_ROW = /^\|?\s*:?-{3,}/u;
const PART_SEPARATOR = " — ";
const USAGE = `usage: ${PROG} check-brief FILE [--root DIR]
       ${PROG} check-report FILE [--root DIR]
`;

/** A record that breaks its contract; `problems` holds one line for each break. */
export class BriefError extends ParkError {
  /**
   * @param {readonly string[]} problems
   */
  constructor(problems) {
    super(problems.join("; "));
    this.name = "BriefError";
    this.problems = [...problems];
  }
}

/**
 * The tool's texts (`brief.json`), read on the call that needs them.
 * @returns {BriefTexts}
 */
export function briefTexts() {
  return /** @type {BriefTexts} */ (read(pyPath(embeddedTreeRoot(), "tools", "park", "brief.json")));
}

/**
 * @param {BriefTexts} texts
 * @param {string} rule
 * @param {Record<string, unknown>} [values]
 * @returns {string}
 */
function _problem(texts, rule, values = {}) {
  const strings = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]));
  return fill(texts.problems[rule], strings);
}

/**
 * The `## ` sections of `text` in file order, each with its non-blank lines.
 * @param {string} text
 * @returns {[string, string[]][]}
 */
function _sections(text) {
  /** @type {[string, string[]][]} */
  const found = [];
  for (const line of text.replaceAll("\r\n", "\n").split("\n")) {
    if (line.startsWith(SECTION_PREFIX)) {
      found.push([pyStrip(line.slice(SECTION_PREFIX.length)), []]);
    } else if (found.length > 0 && pyStrip(line) !== "") {
      found[found.length - 1][1].push(line.replace(/\s+$/u, ""));
    }
  }
  return found;
}

/**
 * The non-empty sections by lower-cased name; a repeated heading counts once, the first.
 * @param {readonly Section[]} sections
 * @returns {Map<string, string[]>}
 */
function _present(sections) {
  /** @type {Map<string, string[]>} */
  const present = new Map();
  for (const [name, lines] of sections) {
    if (lines.length > 0 && !present.has(name.toLowerCase())) {
      present.set(name.toLowerCase(), lines);
    }
  }
  return present;
}

/**
 * The items of a section: one per line without its bullet; an indented line continues the item above.
 * @param {readonly string[]} lines
 * @returns {string[]}
 */
function _items(lines) {
  /** @type {string[]} */
  const items = [];
  for (const line of lines) {
    if ((line[0] === " " || line[0] === "\t") && items.length > 0) {
      items[items.length - 1] = `${items[items.length - 1]} ${pyStrip(line)}`;
    } else {
      items.push(pyStrip(line).replace(BULLET, ""));
    }
  }
  return items;
}

/**
 * @param {readonly string[]} items
 * @param {BriefTexts} texts
 * @returns {boolean}
 */
function _isNone(items, texts) {
  return items.length === 1 && texts.none_words.includes(items[0].replace(/\.+$/u, "").toLowerCase());
}

/**
 * @param {Map<string, string[]>} present
 * @param {readonly string[]} required
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _missing(present, required, texts) {
  const order = required.join(", ");
  return required
    .filter((name) => !present.has(name.toLowerCase()))
    .map((name) => _problem(texts, "missing_section", { name, order }));
}

/**
 * @param {readonly Section[]} sections
 * @param {readonly string[]} required
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _outOfOrder(sections, required, texts) {
  const ranks = new Map(required.map((name, index) => [name.toLowerCase(), index]));
  const seen = sections
    .filter(([name, lines]) => lines.length > 0 && ranks.has(name.toLowerCase()))
    .map(([name]) => /** @type {number} */ (ranks.get(name.toLowerCase())));
  const ordered = seen.every((rank, index) => index === 0 || seen[index - 1] <= rank);
  return ordered ? [] : [_problem(texts, "section_order", { order: required.join(", ") })];
}

/**
 * @param {string} item
 * @param {string} root
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _sourceProblems(item, root, texts) {
  const spelled = /^`([^`]+)`/u.exec(item);
  const reference = pyStrip(spelled ? spelled[1] : item).split(/\s+/u)[0];
  const pin = PIN.exec(reference);
  const path = pin ? pin[1] : reference;
  const statuses = texts.source_statuses;
  const lowered = item.toLowerCase();
  const stated = statuses.some((word) =>
    new RegExp(String.raw`(?<![\p{L}\p{N}_])${word}(?![\p{L}\p{N}_])`, "u").test(lowered),
  );
  /** @type {string[]} */
  const problems = [];
  if (!pin && !stated) {
    problems.push(_problem(texts, "source_status", { source: reference, statuses: statuses.join(", ") }));
  }
  if (URL_START.test(path)) {
    return problems;
  }
  if (path.startsWith("/")) {
    problems.push(_problem(texts, "source_absolute", { source: reference }));
  } else if (!fs.existsSync(pyPath(root, path))) {
    problems.push(_problem(texts, "source_missing", { source: reference, path }));
  }
  return problems;
}

/**
 * @param {string} item
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _openProblems(item, texts) {
  const match = OPEN_ITEM.exec(item);
  if (match === null) {
    return [_problem(texts, "open_shape", { item })];
  }
  const parts = match[2].split(PART_SEPARATOR).map((part) => pyStrip(part));
  if (parts.length < 2 || !parts[1]) {
    return [_problem(texts, "open_default", { code: match[1], part: texts.parts.who_and_default })];
  }
  if (parts.length < 3 || !parts[2]) {
    return [_problem(texts, "open_default", { code: match[1], part: texts.parts.default })];
  }
  return [];
}

/**
 * @param {string} item
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _gateProblems(item, texts) {
  return !item.startsWith("`") || ARROW.test(item) ? [] : [_problem(texts, "gate_expected", { gate: item })];
}

/**
 * @param {Map<string, string[]>} present
 * @param {string} root
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _briefSectionProblems(present, root, texts) {
  const names = texts.sections;
  /** @type {string[]} */
  const problems = [];
  const scope = present.get(names.scope.toLowerCase());
  if (scope !== undefined && !CHECKPOINT_PATH.test(scope.join("\n"))) {
    problems.push(_problem(texts, "scope_checkpoint"));
  }
  /** @type {[string, (item: string) => string[]][]} */
  const checks = [
    [names.sources, (item) => _sourceProblems(item, root, texts)],
    [names.open, (item) => _openProblems(item, texts)],
    [names.done_when, (item) => _gateProblems(item, texts)],
  ];
  for (const [name, check] of checks) {
    const items = _items(present.get(name.toLowerCase()) ?? []);
    if (!_isNone(items, texts)) {
      problems.push(...items.flatMap((item) => check(item)));
    }
  }
  const steps = present.get(names.do.toLowerCase());
  if (steps !== undefined && !steps.some((line) => NUMBERED.test(pyStrip(line)))) {
    problems.push(_problem(texts, "do_numbered"));
  }
  return problems;
}

/**
 * Refuse a brief that breaks the contract of design §3.7; `root` resolves its sources' paths.
 * @param {string} text
 * @param {string} root
 * @param {BriefTexts} texts
 * @throws {BriefError} one problem for each break
 */
export function checkBrief(text, root, texts) {
  const required = texts.brief_sections;
  const sections = _sections(text);
  const present = _present(sections);
  const problems = [
    ..._missing(present, required, texts),
    ..._outOfOrder(sections, required, texts),
    ..._briefSectionProblems(present, root, texts),
  ];
  if (problems.length > 0) {
    throw new BriefError(problems);
  }
}

/**
 * @param {readonly string[]} lines
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _tableProblem(lines, texts) {
  const rows = lines.map((line) => pyStrip(line)).filter((line) => line.startsWith("|"));
  const separator = rows.findIndex((row) => SEPARATOR_ROW.test(row));
  if (separator > 0 && rows.length > separator + 1) {
    const header = rows[separator - 1].toLowerCase();
    if (texts.table_columns.every((column) => header.includes(column))) {
      return [];
    }
  }
  return [_problem(texts, "report_table")];
}

/**
 * @param {readonly string[]} items
 * @param {BriefTexts} texts
 * @returns {string[]}
 */
function _routeProblems(items, texts) {
  const routes = texts.routes.map((route) => route.replace(/[.*+?^${}()|[\]\\]/gu, String.raw`\$&`)).join("|");
  const pattern = new RegExp(String.raw`(?<![\p{L}\p{N}_])route:\s*(?:${routes})`, "iu");
  return items.filter((item) => !pattern.test(item)).map((item) => _problem(texts, "finding_route", { item }));
}

/**
 * Refuse a report that misses a section, its accept-when table or the route of a finding.
 * @param {string} text
 * @param {BriefTexts} texts
 * @throws {BriefError} one problem for each break
 */
export function checkReport(text, texts) {
  const present = _present(_sections(text));
  const problems = _missing(present, texts.report_sections, texts);
  const names = texts.sections;
  const criteria = present.get(names.accept_when.toLowerCase());
  if (criteria !== undefined) {
    problems.push(..._tableProblem(criteria, texts));
  }
  const findings = present.get(names.findings.toLowerCase());
  if (findings !== undefined) {
    const items = _items(findings);
    if (!_isNone(items, texts)) {
      problems.push(..._routeProblems(items, texts));
    }
  }
  if (problems.length > 0) {
    throw new BriefError(problems);
  }
}

/**
 * @param {string[]} argv
 * @returns {string | {command: string, file: string, root: string | null}}
 */
function _parse(argv) {
  const [command, ...rest] = argv;
  if (command !== "check-brief" && command !== "check-report") {
    return "a command is required: check-brief or check-report";
  }
  try {
    const { values, positionals } = parseArgs({
      args: rest,
      options: { root: { type: "string" }, "project-root": { type: "string" } },
      allowPositionals: true,
      strict: true,
    });
    if (positionals.length !== 1) {
      return `${command} takes one FILE, got ${positionals.length} arguments`;
    }
    return { command, file: positionals[0], root: values.root ?? values["project-root"] ?? null };
  } catch (exc) {
    return /** @type {Error} */ (exc).message;
  }
}

/**
 * CLI entry point; a refused record is one stderr line per problem and exit 1.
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
  const texts = briefTexts();
  try {
    const root = _rootOf(parsed.root, texts);
    const text = _readRecord(parsed.file, texts);
    return _report(parsed.command.replace(/^check-/u, ""), { text, root, file: parsed.file }, texts);
  } catch (exc) {
    if (exc instanceof ParkError) {
      process.stderr.write(`error: ${exc.message}\n`);
      return 1;
    }
    throw exc;
  }
}

/**
 * @param {string | null} explicit
 * @param {BriefTexts} texts
 * @returns {string}
 */
function _rootOf(explicit, texts) {
  const { root, notice } = resolveProjectRoot(explicit);
  if (notice !== null) {
    throw new ParkError(notice);
  }
  if (explicit !== null && !isDir(root)) {
    throw new ParkError(fill(texts.errors.no_project_root_dir, { path: root }));
  }
  return root;
}

/**
 * @param {string} file
 * @param {BriefTexts} texts
 * @returns {string}
 */
function _readRecord(file, texts) {
  try {
    return readText(file);
  } catch (exc) {
    const failure = /** @type {{code?: string, message: string}} */ (exc);
    const reason = failure.code === "ENOENT" ? "No such file or directory" : failure.message;
    throw new ParkError(fill(texts.errors.unreadable, { path: file, reason }));
  }
}

/**
 * Check the record and print the outcome: one `error:` line per problem and exit 1, or one `ok` line.
 * @param {string} kind `brief` or `report`
 * @param {{text: string, root: string, file: string}} record
 * @param {BriefTexts} texts
 * @returns {number}
 */
function _report(kind, record, texts) {
  try {
    if (kind === "brief") {
      checkBrief(record.text, record.root, texts);
    } else {
      checkReport(record.text, texts);
    }
  } catch (exc) {
    if (!(exc instanceof BriefError)) {
      throw exc;
    }
    for (const problem of exc.problems) {
      process.stderr.write(`error: ${fill(texts.errors.refused, { path: record.file, problem })}\n`);
    }
    return 1;
  }
  process.stdout.write(`${fill(texts.ok[kind], { path: record.file })}\n`);
  return 0;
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
