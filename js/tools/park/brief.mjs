#!/usr/bin/env node
/**
 * The brief and the report: check a stage's two records against their contracts — the JavaScript twin of
 * `tools/park/brief.py` (A86.1, ADR 0020 D01, ADR 0034 D14). The Python module is the spec: the same
 * problems in the same order, the same lines, the same exit codes; its docstring carries the contract.
 * The texts are the shared `tools/park/brief.json`; a brief's rules are the `brief` mode of the shared contract check
 * (`js/tools/tasks/task_check.mjs`), the twin of `tools/tasks/task_check.py`.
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
import { check, ContractError, contractTexts, isNone, presentSections, sectionItems } from "../tasks/task_check.mjs";
import { parseSections } from "../tasks/task_model.mjs";
import { ParkError } from "./park.mjs";

/**
 * The keys of `tools/park/brief.json`.
 * @typedef {object} BriefTexts
 * @property {string[]} report_sections
 * @property {Record<string, string>} sections
 * @property {string[]} routes
 * @property {string[]} table_columns
 * @property {Record<string, string>} problems
 * @property {Record<string, string>} errors
 * @property {Record<string, string>} ok
 * @property {import("../tasks/task_check.mjs").ContractTexts} contract the shared contract's texts
 */

const PROG = "brief.mjs";
const SEPARATOR_ROW = /^\|?\s*:?-{3,}/u;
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
 * The tool's texts (`brief.json`) and the shared contract's under `contract`, read on the call that needs them.
 * @returns {BriefTexts}
 */
export function briefTexts() {
  const own = /** @type {object} */ (read(pyPath(embeddedTreeRoot(), "tools", "park", "brief.json")));
  return /** @type {BriefTexts} */ ({ ...own, contract: contractTexts() });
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
 * @param {Map<string, readonly string[]>} present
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
 * Refuse a brief that breaks the contract of design §3.7; `root` resolves its sources' paths. The rules are the
 * shared contract check's (`js/tools/tasks/task_check.mjs`), run in its `brief` mode.
 * @param {string} text
 * @param {string} root
 * @param {BriefTexts} texts
 * @throws {BriefError} one problem for each break
 */
export function checkBrief(text, root, texts) {
  try {
    check(parseSections(text), "brief", { root, spec: null }, texts.contract);
  } catch (exc) {
    if (exc instanceof ContractError) {
      throw new BriefError(exc.problems);
    }
    throw exc;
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
  const present = presentSections(parseSections(text));
  const problems = _missing(present, texts.report_sections, texts);
  const names = texts.sections;
  const criteria = present.get(names.accept_when.toLowerCase());
  if (criteria !== undefined) {
    problems.push(..._tableProblem(criteria, texts));
  }
  const findings = present.get(names.findings.toLowerCase());
  if (findings !== undefined) {
    const items = sectionItems(findings);
    if (!isNone(items, texts.contract)) {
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
