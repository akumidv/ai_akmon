#!/usr/bin/env node
/**
 * The specification check: `akmon tool spec check`, and the way back from a test, `spec show --test` — the JavaScript twin of `tools/spec.py` (A89.1,
 * ADR 0020 D01). The Python module is the spec: the same findings in the same order, the same stdout
 * lines and exit codes; its docstring carries the full account of the rules. The texts are the shared
 * `tools/spec.json`, read once by `main`.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - the arguments are parsed by `node:util` `parseArgs` (ADR 0020 D08, DV12);
 * - Python's `\w`, `\d` and `\b` are Unicode-aware: the patterns here spell them with `\p{L}\p{N}_` and
 *   `\p{Nd}` under the `u` flag, and a Python `(?m)^` as `(?:^|(?<=\n))`;
 * - `Path.glob` is a small matcher here (`*`, `?`, `[…]` per component, `**` for any depth that does not
 *   follow symlinks); a glob that is empty, absolute or holds `..` is refused by both with the one shared text.
 */

import fs from "node:fs";
import { posix } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { embeddedTreeRoot } from "../akmon/_tree.mjs";
import { fnmatchCase } from "../common/glob.mjs";
import { Finding, exitCode, printFindings, readFindingsData } from "../common/findings.mjs";
import { DataFileError, fill, read } from "../common/jsondata.mjs";
import { aitnaRoot, ergonRoot, resolveProjectRoot } from "../common/project_root.mjs";
import { RecordError, readAkmonTomlStrict } from "../common/record.mjs";
import {
  exceptionClassName,
  isDict,
  isDir,
  isFile,
  pyError,
  pyInt,
  pyPath,
  pyRepr,
  pyStrip,
  readText,
} from "../common/pyvalue.mjs";
import { codePointCompare } from "../common/sort.mjs";
import {
  CLOSED_DIR_NAME,
  ParkError,
  athlosFileOf,
  athlosFolder,
  ergonNames,
  parkTexts,
  readAthlosDoc,
  readPlan,
} from "./park/park.mjs";

/**
 * The keys of `tools/spec.json`.
 * @typedef {object} SpecTexts
 * @property {readonly string[]} stages
 * @property {readonly string[]} default_paths
 * @property {string} measurements_file
 * @property {string} step_unchecked
 * @property {string} step_checked
 * @property {Record<string, any>} errors
 * @property {Record<string, {severity: string, message: string, fix: string}>} rules
 * @property {Record<string, string>} show
 */

const PROG = "spec.mjs";
const RECORD_FILE = ".akmon.toml";
const WORD = "\\p{L}\\p{N}_";
const ATHLOS_ID = String.raw`(?:[A-Z]\p{Nd}+|_T\p{Nd}+)\.\p{Nd}+`;
const REQUIREMENT_HEAD = new RegExp(String.raw`^###\s+R(\p{Nd}+)(?![${WORD}])(.*)$`, "su");
const REQUIREMENT_BODY = /^ — (.+)$/su;
const SCENARIO_HEAD = /^- \*\*R(\p{Nd}+)\.(\p{Nd}+)(?![\p{L}\p{N}_])/u;
const SCENARIO_TITLE = /^- \*\*R\p{Nd}+\.\p{Nd}+\s*—\s*([^\n]*?)\.?\*\*/u;
const DESIGN_LINK = /Design:\s*\[[^\]]*\]\(([^)\s]+)\)/u;
const DELTA_NAME = /^([^\n]+)\.((?:[A-Z]\p{Nd}+|_T\p{Nd}+)(?:\.\p{Nd}+)?)\.delta\.spec\.md$/u;
const DELTA_SUFFIX = ".delta.spec.md";
const STAGE_LINE = /^>\s*\*\*Stage:\s*([^.*]*?)\s*\.?\*\*/u;
const TABLE_HEADER = /^\|\s*Athlos\s*\|/u;
const TABLE_ROW = new RegExp(String.raw`^\|\s*(${ATHLOS_ID})(?![${WORD}])[^|]*\|([^|]*)\|`, "su");
const REQUIREMENT_RANGE = /R(\p{Nd}+)(?:\.\p{Nd}+)?(?:\s*[–-]\s*R(\p{Nd}+)(?:\.\p{Nd}+)?)?/gu;
const OPEN_MARKER = /\[OPEN\s+(D-[A-Za-z0-9][\p{L}\p{N}_-]*)/gu;
const CODE_SPAN = /`[^`]*`/gu;
const ATHLOS_PIECE = new RegExp(String.raw`^(${ATHLOS_ID})(?:\s*[–-]\s*(${ATHLOS_ID}))?$`, "u");
const ATHLOS_SPLIT = /\s*,\s*|\s+and\s+/u;
const NO_HINT = "<the path from the project root>";
const ATHLOS_PARTS = /^((?:[A-Z]\p{Nd}+|_T\p{Nd}+))\.(\p{Nd}+)$/u;
const MARKER = /^(ADDED|MODIFIED|REMOVED)(?: \((.+)\))?$/su;
const TEST_TAIL = new RegExp(String.raw`(?<![${WORD}])Tests?:\s*(.*)$`, "su");
const TAIL_TAG = /\s·\s+([^·`]+)$/u;
const BACKTICKED = /`([^`]+)`/gu;
const REFERENCE = /^(unit|twin|conf|live)(?:\s+(.*))?$/su;
const MEASUREMENT_ID = /^M\p{Nd}+$/u;
const STEP = new RegExp(String.raw`^(?:([${WORD}.-]+)#)?(R\p{Nd}+(?:\.\p{Nd}+)?)(?![${WORD}])`, "u");
const OTHER_SPEC = new RegExp(String.raw`([${WORD}./-]+\.spec)(?:\.md)?(?:#|\s+)R(\p{Nd}+)`, "gu");
const PLACEHOLDER_ID = "M<n>";
const RANGE_RUN = 3; // a run of this many consecutive requirements is written as a range
const SEPARATOR = " · ";

/** The check cannot run: the record, the root or the paths are unusable. The message is one line. */
class SpecError extends Error {
  /** @param {string} message */
  constructor(message) {
    super(message);
    this.name = "SpecError";
  }
}

/** A test reference's path breaks the project-root rule; `rule` names the finding, `values` fill it. */
class SpecReferenceError extends Error {
  /**
   * @param {string} rule
   * @param {Record<string, string>} values
   */
  constructor(rule, values) {
    super(rule);
    this.name = "SpecReferenceError";
    this.rule = rule;
    this.values = values;
  }
}

/**
 * The tool's texts (`spec.json`), read on the call that needs them.
 * @returns {SpecTexts}
 */
export function specTexts() {
  return /** @type {SpecTexts} */ (read(pyPath(embeddedTreeRoot(), "tools", "spec.json")));
}

/**
 * One test reference of a scenario: its kind, the text after the kind, and the item as written.
 * @typedef {{readonly kind: string, readonly target: string, readonly raw: string}} Reference
 */

/**
 * A `### R<n>` line: its marker as written (`""` when absent) and its athloses as groups.
 * @typedef {object} Requirement
 * @property {number} number
 * @property {number} line
 * @property {string} text
 * @property {string} marker
 * @property {string} athlosText
 * @property {readonly (readonly string[])[]} groups
 * @property {boolean} malformed the line does not read `### R<n> — <title> ...`
 * @property {string} title the first ` · ` part of the heading body
 * @property {boolean} athlosError the athlos part does not parse
 */

/**
 * A `- **R<n>.<m> — …**` list item, wrapped lines joined; `tag` is its own trailing athlos tag.
 * @typedef {{readonly requirement: number, readonly number: number, readonly line: number, readonly references: readonly Reference[], readonly tag: readonly string[], readonly title: string}} Scenario
 */

/**
 * A row of the `| Athlos | Requirements |` table: its athlos and the requirement numbers it lists.
 * @typedef {{readonly line: number, readonly athlos: string, readonly requirements: ReadonlySet<number>}} TableRow
 */

/**
 * One specification file as parsed. A delta (`<subject>.<id>.delta.spec.md`) parses alike: `delta` is its `<id>`
 * (`""` for a specification), `subject` the file name of the specification it changes; `family` is the stem a
 * step qualifies an id with, the specification's for both. `design` is the header's `Design:` link as written.
 * @typedef {object} Spec
 * @property {string} path
 * @property {string} stem
 * @property {string} stage
 * @property {number} stageLine
 * @property {readonly Requirement[]} requirements
 * @property {readonly Scenario[]} scenarios
 * @property {readonly TableRow[]} table
 * @property {number} tableLine
 * @property {readonly (readonly [number, string])[]} opens
 * @property {string} design
 * @property {string} delta
 * @property {string} subject
 * @property {string} family
 */

/**
 * What the record says the check needs: the specification globs, the `[test] root` and the ground rule.
 * @typedef {{readonly paths: readonly string[], readonly testRoot: string, readonly requireGround: boolean}} SpecConfig
 */

/**
 * One step of an athlos file: its line, its state and, for an `R` step, the id it names.
 * @typedef {{readonly line: number, readonly text: string, readonly checked: boolean, readonly spec: string, readonly scenario: string}} Step
 */

/** @typedef {{readonly athlos: string, readonly file: string, readonly steps: readonly Step[]}} AthlosSteps */

/** @typedef {{readonly declared: ReadonlySet<string>, readonly athloses: readonly AthlosSteps[]}} Plans */

/** The findings of one run; `add` builds one from the stored text of a rule. */
class Report {
  /**
   * @param {SpecTexts} texts
   * @param {string} root
   */
  constructor(texts, root) {
    this.texts = texts;
    this.root = root;
    /** @type {Finding[]} */
    this.findings = [];
    this._data = readFindingsData();
  }

  /**
   * Append the finding of `rule` against `file` (and `line` when known).
   * @param {string} rule
   * @param {string} file
   * @param {number} line
   * @param {Record<string, unknown>} [values]
   */
  add(rule, file, line = 0, values = {}) {
    const stored = this.texts.rules[rule];
    /** @type {Record<string, string>} */
    const filled = {};
    for (const [name, value] of Object.entries(values)) {
      filled[name] = String(value);
    }
    const target = file && line ? `${file}:${line}` : file;
    this.findings.push(
      new Finding({
        severity: stored.severity,
        code: `spec.${rule}`,
        message: fill(stored.message, filled),
        target,
        fix: fill(stored.fix, filled),
        data: this._data,
      }),
    );
  }

  /**
   * `path` from the project root, or as it is when it lies outside it (a main checkout's ergon).
   * @param {string} path
   * @returns {string}
   */
  display(path) {
    return _relativeTo(path, this.root) ?? pyPath(path);
  }
}

/**
 * The components of a path, as `pathlib` reads them: empty and `.` ones dropped.
 * @param {string} path
 * @returns {string[]}
 */
function _parts(path) {
  return path.split("/").filter((part) => part !== "" && part !== ".");
}

/**
 * `path.relative_to(root).as_posix()`, or `null` when `path` is not under `root` (a lexical test).
 * @param {string} path
 * @param {string} root
 * @returns {string | null}
 */
function _relativeTo(path, root) {
  const own = _parts(path);
  const base = _parts(root);
  if (base.length > own.length || base.some((part, index) => part !== own[index])) {
    return null;
  }
  return own.slice(base.length).join("/") || ".";
}

// --------------------------------------------------------------------------------------
// parsing a specification
// --------------------------------------------------------------------------------------

/**
 * `(line number, line)` pairs outside fenced code blocks.
 * @param {string} text
 * @returns {[number, string][]}
 */
function _visibleLines(text) {
  /** @type {[number, string][]} */
  const visible = [];
  let fenced = false;
  for (const [index, line] of text.split("\n").entries()) {
    if (pyStrip(line).startsWith("```")) {
      fenced = !fenced;
    } else if (!fenced) {
      visible.push([index + 1, line]);
    }
  }
  return visible;
}

/**
 * @param {string} start
 * @param {string | undefined} end
 * @returns {string[] | null} `null` when the two ids are not a range
 */
function _expandAthlosRange(start, end) {
  if (end === undefined) {
    return [start];
  }
  const first = ATHLOS_PARTS.exec(start);
  const last = ATHLOS_PARTS.exec(end);
  if (first === null || last === null || first[1] !== last[1] || pyInt(last[2]) < pyInt(first[2])) {
    return null;
  }
  const expanded = [];
  for (let number = pyInt(first[2]); number <= pyInt(last[2]); number++) {
    expanded.push(`${first[1]}.${number}`);
  }
  return expanded;
}

/**
 * The athloses a text names, one group per list element, or `null` when a piece is neither an athlos id nor a range.
 * @param {string} text
 * @returns {string[][] | null}
 */
function _athlosGroups(text) {
  /** @type {string[][]} */
  const groups = [];
  for (const piece of pyStrip(text).split(ATHLOS_SPLIT)) {
    const match = ATHLOS_PIECE.exec(piece);
    const expanded = match === null ? null : _expandAthlosRange(match[1], match[2]);
    if (expanded === null) {
      return null;
    }
    groups.push(expanded);
  }
  return groups;
}

/**
 * The athloses a requirement line or a scenario tag names, one group per list element.
 * @param {string} text
 * @returns {string[][]}
 * @throws {Error} `ValueError`: a piece is neither an athlos id nor a range of them
 */
export function parseAthlosGroups(text) {
  const groups = _athlosGroups(text);
  if (groups === null) {
    const bad = pyStrip(text)
      .split(ATHLOS_SPLIT)
      .find((piece) => {
        const match = ATHLOS_PIECE.exec(piece);
        return match === null || _expandAthlosRange(match[1], match[2]) === null;
      });
    const range = bad === undefined ? null : ATHLOS_PIECE.exec(bad);
    throw pyError(
      "ValueError",
      range === null ? `${pyRepr(bad ?? "")} is not an athlos id or a range` : `${range[1]}–${range[2]} is not a range`,
    );
  }
  return groups;
}

/**
 * @param {string} text
 * @returns {boolean}
 */
function _balanced(text) {
  let depth = 0;
  for (const char of text) {
    depth += (char === "(" ? 1 : 0) - (char === ")" ? 1 : 0);
    if (depth < 0) {
      return false;
    }
  }
  return depth === 0;
}

/**
 * `text` split at ` · ` outside parentheses and backticks, so a marker may hold its own dots.
 * @param {string} text
 * @returns {string[]}
 */
function _splitTopLevel(text) {
  /** @type {string[]} */
  const parts = [];
  let depth = 0;
  let quoted = false;
  let start = 0;
  let index = 0;
  while (index < text.length) {
    const char = text[index];
    if (char === "`") {
      quoted = !quoted;
    } else if (!quoted) {
      depth += (char === "(" ? 1 : 0) - (char === ")" ? 1 : 0);
      if (depth === 0 && text.startsWith(SEPARATOR, index)) {
        parts.push(pyStrip(text.slice(start, index)));
        index += SEPARATOR.length;
        start = index;
        continue;
      }
    }
    index++;
  }
  parts.push(pyStrip(text.slice(start)));
  return parts;
}

/**
 * Whether `marker` is `ADDED`, `ADDED (<ground>)`, `MODIFIED (<statement>)` or `REMOVED (...)`.
 * @param {string} marker
 * @returns {boolean}
 */
export function markerIsValid(marker) {
  const match = MARKER.exec(marker);
  if (match === null) {
    return false;
  }
  if (match[1] !== "ADDED" && match[2] === undefined) {
    return false;
  }
  return match[2] === undefined || _balanced(match[2]);
}

/**
 * @param {number} number
 * @param {number} line
 * @param {string} text
 * @param {string} rest
 * @returns {Requirement}
 */
function _parseRequirement(number, line, text, rest) {
  const base = {
    number,
    line,
    text,
    marker: "",
    athlosText: "",
    title: "",
    groups: [],
    malformed: false,
    athlosError: false,
  };
  const body = REQUIREMENT_BODY.exec(rest);
  if (body === null) {
    return { ...base, malformed: true };
  }
  const parts = _splitTopLevel(body[1]);
  const title = parts[0];
  let marker = "";
  let athlosText = "";
  if (parts.length === 2 && _athlosGroups(parts[1]) !== null) {
    athlosText = parts[1];
  } else if (parts.length >= 2) {
    marker = parts[1];
    athlosText = parts.slice(2).join(SEPARATOR);
  }
  const groups = athlosText ? _athlosGroups(athlosText) : [];
  return {
    ...base,
    marker,
    athlosText,
    title,
    groups: groups ?? [],
    athlosError: athlosText !== "" && groups === null,
  };
}

/**
 * The scenario at `lines[index]` with its indented continuation lines joined by spaces.
 * @param {readonly (readonly [number, string])[]} lines
 * @param {number} index
 * @returns {string}
 */
function _scenarioText(lines, index) {
  let number = lines[index][0];
  const pieces = [pyStrip(lines[index][1])];
  for (const [nextNumber, nextLine] of lines.slice(index + 1)) {
    if (nextNumber !== number + 1 || pyStrip(nextLine) === "" || pyStrip(nextLine[0]) !== "") {
      break;
    }
    pieces.push(pyStrip(nextLine));
    number = nextNumber;
  }
  return pieces.join(" ");
}

/**
 * @param {string} text
 * @returns {Reference[]}
 */
function _parseReferences(text) {
  const tail = TEST_TAIL.exec(text);
  if (tail === null) {
    return [];
  }
  /** @type {Reference[]} */
  const found = [];
  for (const item of tail[1].matchAll(BACKTICKED)) {
    const match = REFERENCE.exec(pyStrip(item[1]));
    if (match !== null) {
      found.push({ kind: match[1], target: pyStrip(match[2] ?? ""), raw: pyStrip(item[1]) });
    }
  }
  return found;
}

/**
 * @param {RegExpExecArray} match
 * @param {number} line
 * @param {string} text
 * @returns {Scenario}
 */
function _parseScenario(match, line, text) {
  const tagMatch = TAIL_TAG.exec(text);
  const groups = tagMatch ? _athlosGroups(tagMatch[1]) : null;
  const tag = groups ? groups.flat() : [];
  const body = tag.length > 0 && tagMatch ? text.slice(0, tagMatch.index) : text;
  const title = SCENARIO_TITLE.exec(text);
  return {
    requirement: pyInt(match[1]),
    number: pyInt(match[2]),
    line,
    references: _parseReferences(body),
    tag,
    title: title ? title[1] : "",
  };
}

/**
 * @param {string} cell
 * @returns {Set<number>}
 */
function _requirementNumbers(cell) {
  /** @type {Set<number>} */
  const numbers = new Set();
  for (const match of cell.matchAll(REQUIREMENT_RANGE)) {
    const first = pyInt(match[1]);
    const last = match[2] === undefined ? first : pyInt(match[2]);
    for (let number = first; number <= last; number++) {
      numbers.add(number);
    }
  }
  return numbers;
}

/**
 * A table line: the header answers its line number, a row is appended to `table`; `known` is the answer otherwise.
 * @param {string} line
 * @param {number} number
 * @param {TableRow[]} table
 * @param {number} known
 * @returns {number}
 */
function _readTableLine(line, number, table, known) {
  if (TABLE_HEADER.test(line)) {
    return number;
  }
  const row = TABLE_ROW.exec(line);
  if (row) {
    table.push({ line: number, athlos: row[1], requirements: _requirementNumbers(row[2]) });
  }
  return known;
}

/**
 * The `Design:` link a line holds, as written, or `""`.
 * @param {string} line
 * @returns {string}
 */
function _designLinkOf(line) {
  const link = DESIGN_LINK.exec(line);
  return link ? link[1] : "";
}

/**
 * What a file name says: its stem and, for a delta, its id, its subject and the family a step qualifies with.
 * @param {string} path
 * @returns {{stem: string, delta: string, subject: string, family: string}}
 */
function _nameFields(path) {
  const name = posix.basename(path);
  const stem = name.replace(/\.md$/u, "");
  const delta = DELTA_NAME.exec(name);
  if (delta === null) {
    return { stem, delta: "", subject: "", family: stem };
  }
  const subject = `${delta[1]}.spec.md`;
  return { stem, delta: delta[2], subject, family: subject.replace(/\.md$/u, "") };
}

/**
 * A specification file as its stage, requirements, scenarios, table and open markers.
 * @param {string} path
 * @param {string} text
 * @returns {Spec}
 */
export function parseSpec(path, text) {
  const lines = _visibleLines(text);
  let stage = "";
  let stageLine = 0;
  let tableLine = 0;
  let design = "";
  /** @type {Requirement[]} */
  const requirements = [];
  /** @type {Scenario[]} */
  const scenarios = [];
  /** @type {TableRow[]} */
  const table = [];
  /** @type {[number, string][]} */
  const opens = [];
  for (const [index, [number, line]] of lines.entries()) {
    const head = REQUIREMENT_HEAD.exec(line);
    const scenario = SCENARIO_HEAD.exec(line);
    let found;
    if (head) {
      requirements.push(_parseRequirement(pyInt(head[1]), number, line, head[2]));
    } else if (scenario) {
      scenarios.push(_parseScenario(scenario, number, _scenarioText(lines, index)));
    } else if (stage === "" && requirements.length === 0 && (found = STAGE_LINE.exec(line))) {
      stage = found[1];
      stageLine = number;
    }
    const link = requirements.length === 0 && design === "" ? _designLinkOf(line) : "";
    if (link) {
      design = link;
    }
    tableLine = _readTableLine(line, number, table, tableLine);
    opens.push(
      ...[...line.replace(CODE_SPAN, "").matchAll(OPEN_MARKER)].map(
        (marker) => /** @type {[number, string]} */ ([number, marker[1]]),
      ),
    );
  }
  return {
    path,
    ..._nameFields(path),
    stage,
    stageLine,
    requirements,
    scenarios,
    table,
    tableLine,
    opens,
    design,
  };
}

/**
 * Whether a file name ends as a delta's does, `.delta.spec.md`, parsed or not.
 * @param {string} name
 * @returns {boolean}
 */
export function isDeltaName(name) {
  return name.endsWith(DELTA_SUFFIX);
}

/**
 * @param {Spec} spec
 * @returns {boolean}
 */
function _isDelta(spec) {
  return isDeltaName(posix.basename(spec.path));
}

/**
 * The ground an `ADDED (<ground>)` marker names, or `""` for any other marker.
 * @param {string} marker
 * @returns {string}
 */
export function markerGround(marker) {
  const match = MARKER.exec(marker);
  return match && match[1] === "ADDED" && match[2] ? match[2] : "";
}

/**
 * `R<n>.<m>`, the scenario's id.
 * @param {Scenario} scenario
 * @returns {string}
 */
export function scenarioId(scenario) {
  return `R${scenario.requirement}.${scenario.number}`;
}

/**
 * The athloses a scenario belongs to: its own tag, else its requirement's first group (D-A89-STEPS).
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @returns {readonly string[]}
 */
export function scenarioAthloses(spec, scenario) {
  if (scenario.tag.length > 0) {
    return scenario.tag;
  }
  for (const requirement of spec.requirements) {
    if (requirement.number === scenario.requirement) {
      return requirement.groups.length > 0 ? requirement.groups[0] : [];
    }
  }
  return [];
}

/**
 * Every athlos the specification names, with the first line that names it.
 * @param {Spec} spec
 * @returns {Map<string, number>}
 */
function _taggedAthloses(spec) {
  /** @type {Map<string, number>} */
  const named = new Map();
  for (const requirement of spec.requirements) {
    for (const athlos of requirement.groups.flat()) {
      if (!named.has(athlos)) {
        named.set(athlos, requirement.line);
      }
    }
  }
  for (const scenario of spec.scenarios) {
    for (const athlos of scenario.tag) {
      if (!named.has(athlos)) {
        named.set(athlos, scenario.line);
      }
    }
  }
  return named;
}

// --------------------------------------------------------------------------------------
// the record, the files and the plans
// --------------------------------------------------------------------------------------

/**
 * @param {Record<string, unknown>} table
 * @param {string} key
 * @param {unknown} fallback
 * @returns {unknown}
 */
function _get(table, key, fallback) {
  return Object.hasOwn(table, key) ? table[key] : fallback;
}

/**
 * `[spec] paths`, `[spec] require_ground` and `[test] root` of the record, read strictly.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @returns {SpecConfig}
 * @throws {RecordError} the record does not parse
 * @throws {SpecError} a value has the wrong type
 */
function readConfig(projectRoot, texts) {
  const record = readAkmonTomlStrict(pyPath(aitnaRoot(projectRoot), RECORD_FILE));
  const specTable = _get(record, "spec", {});
  const paths = isDict(specTable)
    ? _get(/** @type {Record<string, unknown>} */ (specTable), "paths", texts.default_paths)
    : null;
  if (!Array.isArray(paths) || !paths.every((path) => typeof path === "string")) {
    throw new SpecError(fill(texts.errors.paths, { value: pyRepr(paths) }));
  }
  const testTable = _get(record, "test", {});
  const testRoot = isDict(testTable) ? _get(/** @type {Record<string, unknown>} */ (testTable), "root", "") : "";
  if (typeof testRoot !== "string") {
    throw new SpecError(fill(texts.errors.test_root, { value: pyRepr(testRoot) }));
  }
  const requireGround = _get(/** @type {Record<string, unknown>} */ (specTable), "require_ground", true);
  if (typeof requireGround !== "boolean") {
    throw new SpecError(fill(texts.errors.require_ground, { value: pyRepr(requireGround) }));
  }
  return { paths, testRoot: testRoot.replace(/^\/+|\/+$/gu, ""), requireGround };
}

/**
 * The key of `glob_why` naming what is wrong with a `[spec] paths` glob, or `""` when it is usable.
 * @param {string} pattern
 * @returns {string}
 */
function _unusableGlob(pattern) {
  const parts = _parts(pattern);
  if (pattern.startsWith("/")) {
    return "absolute";
  }
  if (parts.length === 0) {
    return "empty";
  }
  return parts.includes("..") ? "parent" : "";
}

/**
 * The entries of a directory, or none when it cannot be read.
 * @param {string} dir
 * @returns {fs.Dirent[]}
 */
function _entries(dir) {
  try {
    return fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return [];
  }
}

/**
 * Collect into `found` what `segments[index:]` match below `dir` (`Path.glob`: `**` is any depth, symlinks not followed).
 * @param {string} dir
 * @param {readonly string[]} segments
 * @param {number} index
 * @param {Set<string>} found
 */
function _globWalk(dir, segments, index, found) {
  if (index === segments.length) {
    found.add(dir);
    return;
  }
  const segment = segments[index];
  if (segment === "**") {
    _globWalk(dir, segments, index + 1, found);
    for (const entry of _entries(dir)) {
      if (index === segments.length - 1) {
        found.add(pyPath(dir, entry.name));
      }
      if (entry.isDirectory()) {
        _globWalk(pyPath(dir, entry.name), segments, index, found);
      }
    }
  } else if (/[*?[]/u.test(segment)) {
    for (const entry of _entries(dir)) {
      if (fnmatchCase(entry.name, segment)) {
        _globWalk(pyPath(dir, entry.name), segments, index + 1, found);
      }
    }
  } else if (fs.existsSync(pyPath(dir, segment))) {
    _globWalk(pyPath(dir, segment), segments, index + 1, found);
  }
}

/**
 * Compare two paths by their components, each by code point, as `Path` orders them.
 * @param {string} left
 * @param {string} right
 * @returns {number}
 */
function _comparePaths(left, right) {
  const one = _parts(left);
  const other = _parts(right);
  for (let index = 0; index < Math.min(one.length, other.length); index++) {
    const order = codePointCompare(one[index], other[index]);
    if (order !== 0) {
      return order;
    }
  }
  return one.length - other.length;
}

/**
 * The specification files the record's globs match from the project root, sorted, each once.
 * @param {string} projectRoot
 * @param {SpecConfig} config
 * @param {SpecTexts} texts
 * @returns {string[]}
 * @throws {SpecError} a glob is unusable
 */
function specFiles(projectRoot, config, texts) {
  /** @type {Set<string>} */
  const found = new Set();
  for (const pattern of config.paths) {
    const why = _unusableGlob(pattern);
    if (why) {
      throw new SpecError(fill(texts.errors.glob, { pattern: pyRepr(pattern), why: texts.errors.glob_why[why] }));
    }
    /** @type {Set<string>} */
    const matched = new Set();
    _globWalk(pyPath(projectRoot), _parts(pattern), 0, matched);
    for (const path of matched) {
      if (isFile(path)) {
        found.add(path);
      }
    }
  }
  return [...found].sort(_comparePaths);
}

/**
 * @param {number} line
 * @param {string} text
 * @param {boolean} checked
 * @returns {Step}
 */
function _stepOf(line, text, checked) {
  const match = STEP.exec(text);
  if (match === null) {
    return { line, text, checked, spec: "", scenario: "" };
  }
  return { line, text, checked, spec: match[1] ?? "", scenario: match[2] };
}

/**
 * @param {string} athlos
 * @param {string} path
 * @param {import("./park/park.mjs").AthlosDoc} doc
 * @param {Report} report
 * @returns {AthlosSteps}
 */
function _athlosSteps(athlos, path, doc, report) {
  const markers = [report.texts.step_unchecked, report.texts.step_checked];
  let stepLines = readText(path)
    .split("\n")
    .flatMap((line, index) => (markers.some((marker) => pyStrip(line).startsWith(marker)) ? [index + 1] : []));
  if (stepLines.length !== doc.steps.length) {
    stepLines = doc.steps.map(() => 0);
  }
  const steps = doc.steps.map(([text, checked], index) => _stepOf(stepLines[index], text, checked));
  return { athlos, file: report.display(path), steps };
}

/**
 * @param {string} ergon
 * @param {import("./park/park.mjs").AthlosLine} line
 * @param {import("./park/park.mjs").ParkData} parkTexts_
 * @param {Report} report
 * @returns {AthlosSteps | null}
 */
function _readAthlosFile(ergon, line, parkTexts_, report) {
  const folder = athlosFolder(ergon, line.number);
  if (folder === null) {
    return null;
  }
  const path = athlosFileOf(folder);
  let doc;
  try {
    doc = readAthlosDoc(path, parkTexts_);
  } catch (exc) {
    if (!(exc instanceof ParkError)) {
      throw exc;
    }
    report.add("plan-unreadable", report.display(path), 0, { reason: exc.message });
    return null;
  }
  return doc === null ? null : _athlosSteps(line.id, path, doc, report);
}

/**
 * The plan of one ergon, or `null` (with a finding) when it cannot be read.
 * @param {string} ergon
 * @param {import("./park/park.mjs").ParkData} parkTexts_
 * @param {Report} report
 * @returns {import("./park/park.mjs").Plan | null}
 */
function _readErgonPlan(ergon, parkTexts_, report) {
  try {
    return readPlan(ergon, parkTexts_);
  } catch (exc) {
    if (!(exc instanceof ParkError)) {
      throw exc;
    }
    report.add("plan-unreadable", report.display(pyPath(ergon, "PLAN.md")), 0, { reason: exc.message });
    return null;
  }
}

/**
 * The plans of the ergons under the shared ergon root, or `null` when the project has no ergon root.
 *
 * Closed ergons only declare athloses (a landed specification names an archived one); the steps
 * of an athlos with no `ATHLOS.md` yet are not read, since none exist to compare.
 * @param {string} projectRoot
 * @param {Report} report
 * @returns {Plans | null}
 */
function readPlans(projectRoot, report) {
  const root = ergonRoot(projectRoot);
  if (!isDir(root)) {
    return null;
  }
  const texts = parkTexts();
  /** @type {Set<string>} */
  const declared = new Set();
  /** @type {AthlosSteps[]} */
  const athloses = [];
  for (const closed of [false, true]) {
    const base = closed ? pyPath(root, CLOSED_DIR_NAME) : root;
    for (const name of ergonNames(projectRoot, { closed })) {
      const plan = _readErgonPlan(pyPath(base, name), texts, report);
      for (const line of plan ? plan.athlos : []) {
        declared.add(line.id);
        const found = closed ? null : _readAthlosFile(pyPath(base, name), line, texts, report);
        if (found !== null) {
          athloses.push(found);
        }
      }
    }
  }
  return { declared, athloses };
}

// --------------------------------------------------------------------------------------
// test references
// --------------------------------------------------------------------------------------

/**
 * The longest tail of an absolute `path` that exists under the project root, as the path to write.
 * @param {string} path
 * @param {string} projectRoot
 * @returns {string}
 */
function _suffixHint(path, projectRoot) {
  const parts = _parts(path);
  for (let start = 0; start < parts.length; start++) {
    if (fs.existsSync(pyPath(projectRoot, ...parts.slice(start)))) {
      return parts.slice(start).join("/");
    }
  }
  return NO_HINT;
}

/**
 * The file a reference's path names, written from the project root (D-A89-TESTREF (a)).
 * @param {string} pathText
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {string}
 * @throws {SpecReferenceError} the path is absolute, or a bare file name where the record names no `[test] root`
 */
function _resolveReference(pathText, projectRoot, testRoot) {
  if (pathText.startsWith("/")) {
    const hint = _relativeTo(pathText, projectRoot) ?? _suffixHint(pathText, projectRoot);
    throw new SpecReferenceError("reference-absolute", { path: pathText, hint });
  }
  if (!pathText.includes("/")) {
    if (!testRoot) {
      throw new SpecReferenceError("reference-bare", { path: pathText });
    }
    return pyPath(projectRoot, testRoot, pathText);
  }
  return pyPath(projectRoot, pathText);
}

/**
 * @param {string} name
 * @returns {string}
 */
function _escape(name) {
  return name.replace(/[.*+?^${}()|[\]\\/]/gu, "\\$&");
}

/**
 * A Python `\b` after `name`: the boundary is a word edge on the name's own last character.
 * @param {string} name
 * @returns {string}
 */
function _wordEnd(name) {
  const last = Array.from(name).at(-1) ?? "";
  return new RegExp(`^[${WORD}]$`, "u").test(last) ? `(?![${WORD}])` : `(?=[${WORD}])`;
}

/**
 * @param {string} text
 * @param {string} name
 * @param {string} suffix
 * @returns {boolean}
 */
function _defines(text, name, suffix) {
  const quoted = _escape(name);
  if (suffix === ".py") {
    return new RegExp(String.raw`(?:^|(?<=\n))\s*(?:(?:async\s+)?def|class)\s+${quoted}${_wordEnd(name)}`, "u").test(
      text,
    );
  }
  return new RegExp(String.raw`(?<![${WORD}$])${quoted}(?![${WORD}$])`, "u").test(text);
}

/**
 * `Path.suffix`: the last dot of the name onward, when the name does not begin or end with it.
 * @param {string} name
 * @returns {string}
 */
function _suffix(name) {
  const dot = name.lastIndexOf(".");
  return dot > 0 && dot < name.length - 1 ? name.slice(dot) : "";
}

/**
 * Why the referenced test does not exist, or `""` when it does.
 * @param {string} path
 * @param {string} name
 * @returns {string}
 */
function _missingReason(path, name) {
  if (!isFile(path)) {
    return "no such file";
  }
  const base = _parts(path).at(-1) ?? "";
  const text = fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n");
  if (name && !_defines(text, name, _suffix(base))) {
    return `${base} does not define ${name}`;
  }
  return "";
}

/**
 * @param {string} measurements
 * @param {string} identifier
 * @returns {boolean}
 */
function _hasMeasurement(measurements, identifier) {
  return new RegExp(String.raw`(?:^|(?<=\n))(?:-\s+|\|\s*)${_escape(identifier)}(?!\p{Nd})`, "u").test(measurements);
}

/**
 * Everything a check reads once at the entry: the root, the record's values, the specs, the plans.
 * @typedef {object} Run
 * @property {string} root
 * @property {SpecConfig} config
 * @property {readonly Spec[]} specs
 * @property {Plans | null} plans
 * @property {string} measurements
 * @property {string} measurementsFile
 * @property {Report} report
 */

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {Reference} reference
 * @param {boolean} enforce
 */
function _checkLive(run, spec, scenario, reference, enforce) {
  const target = reference.target;
  let exists;
  if (MEASUREMENT_ID.test(target)) {
    exists = _hasMeasurement(run.measurements, target);
  } else if (target === "" || target === PLACEHOLDER_ID) {
    exists = false;
  } else {
    run.report.add("reference-format", spec.path, scenario.line, {
      id: scenarioId(scenario),
      reference: reference.raw,
    });
    return;
  }
  if (enforce && !exists) {
    run.report.add("live-row", spec.path, scenario.line, {
      id: scenarioId(scenario),
      reference: reference.raw,
      measurements: run.measurementsFile,
    });
  }
}

/**
 * The file a reference names, or `null` (with a finding) when its path breaks the project-root rule.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {string} pathText
 * @returns {string | null}
 */
function _referencePath(run, spec, scenario, pathText) {
  try {
    return _resolveReference(pathText, run.root, run.config.testRoot);
  } catch (exc) {
    if (!(exc instanceof SpecReferenceError)) {
      throw exc;
    }
    run.report.add(exc.rule, spec.path, scenario.line, { id: scenarioId(scenario), ...exc.values });
    return null;
  }
}

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {Reference} reference
 * @param {boolean} enforce
 */
function _checkReference(run, spec, scenario, reference, enforce) {
  if (reference.kind === "live") {
    _checkLive(run, spec, scenario, reference, enforce);
    return;
  }
  if (reference.kind === "twin" && !reference.target) {
    return; // the node twin; its existence is the pairing gate's
  }
  const ident = scenarioId(scenario);
  const split = reference.target.indexOf("::");
  const pathText = split < 0 ? reference.target : reference.target.slice(0, split);
  const path = pathText ? _referencePath(run, spec, scenario, pathText) : null;
  if (!pathText) {
    run.report.add("reference-format", spec.path, scenario.line, { id: ident, reference: reference.raw });
  }
  const reason = path !== null && enforce ? _missingReason(path, _testName(reference)) : "";
  if (reason) {
    run.report.add("test-missing", spec.path, scenario.line, { id: ident, reference: reference.raw, why: reason });
  }
}

/**
 * The test a reference names: the last `::` part of its target; none for a `conf` file.
 * @param {Reference} reference
 * @returns {string}
 */
function _testName(reference) {
  const split = reference.target.indexOf("::");
  if (reference.kind === "conf" || split < 0) {
    return "";
  }
  return (
    reference.target
      .slice(split + 2)
      .split("::")
      .at(-1) ?? ""
  );
}

// --------------------------------------------------------------------------------------
// the rules that read one specification
// --------------------------------------------------------------------------------------

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkStage(run, spec) {
  if (!spec.stageLine) {
    run.report.add("stage-missing", spec.path);
  } else if (!run.report.texts.stages.includes(spec.stage)) {
    run.report.add("stage-invalid", spec.path, spec.stageLine, { stage: spec.stage });
  }
}

/**
 * The rule a bare `ADDED` answers to where one is due (in a specification, never in a delta), or `""`.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Requirement} requirement
 * @returns {string}
 */
function _groundRule(run, spec, requirement) {
  if (requirement.marker !== "ADDED" || _isDelta(spec)) {
    return "";
  }
  return run.config.requireGround ? "ground-missing" : "ground-waiting";
}

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {Requirement} requirement
 */
function _checkMarker(run, spec, requirement) {
  const values = { number: requirement.number, marker: requirement.marker };
  const landed = spec.stage === "landed" && !_isDelta(spec);
  if (requirement.marker && !markerIsValid(requirement.marker)) {
    run.report.add("marker", spec.path, requirement.line, values);
  } else if (_groundRule(run, spec, requirement) && !landed) {
    run.report.add(_groundRule(run, spec, requirement), spec.path, requirement.line, { number: requirement.number });
  } else if (requirement.marker && landed) {
    run.report.add("landed-marker", spec.path, requirement.line, values);
  } else if (!requirement.marker && !landed) {
    run.report.add("marker", spec.path, requirement.line, { number: requirement.number, marker: "(none)" });
  }
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkRequirements(run, spec) {
  const withScenario = new Set(spec.scenarios.map((scenario) => scenario.requirement));
  for (const requirement of spec.requirements) {
    if (requirement.malformed) {
      run.report.add("requirement-line", spec.path, requirement.line, {
        number: requirement.number,
        text: requirement.text,
      });
      continue;
    }
    _checkMarker(run, spec, requirement);
    if (requirement.athlosError) {
      run.report.add("athlos-tag", spec.path, requirement.line, {
        number: requirement.number,
        text: requirement.athlosText,
      });
    }
    if (!withScenario.has(requirement.number)) {
      run.report.add("requirement-no-scenario", spec.path, requirement.line, { number: requirement.number });
    }
  }
}

/**
 * A `(spec path, scenario id)` pair as one set member.
 * @param {string} path
 * @param {string} ident
 * @returns {string}
 */
function _pairKey(path, ident) {
  return `${path}\u0000${ident}`;
}

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {ReadonlySet<string>} checked
 */
function _checkScenarios(run, spec, checked) {
  const numbers = new Set(spec.requirements.map((requirement) => requirement.number));
  for (const scenario of spec.scenarios) {
    const ident = scenarioId(scenario);
    if (!numbers.has(scenario.requirement)) {
      run.report.add("scenario-orphan", spec.path, scenario.line, { id: ident, number: scenario.requirement });
    } else if (scenarioAthloses(spec, scenario).length === 0) {
      run.report.add("scenario-athlos", spec.path, scenario.line, { id: ident, number: scenario.requirement });
    }
    if (scenario.references.length === 0) {
      run.report.add("scenario-no-test", spec.path, scenario.line, { id: ident });
    }
    const enforce = spec.stage === "landed" || checked.has(_pairKey(spec.path, ident));
    for (const reference of scenario.references) {
      _checkReference(run, spec, scenario, reference, enforce);
    }
  }
}

/**
 * Requirement numbers as `R1, R3` with a run of three or more as a range; `—` for none.
 * @param {Iterable<number>} numbers
 * @returns {string}
 */
function _requirementText(numbers) {
  const ordered = [...new Set(numbers)].sort((left, right) => left - right);
  /** @type {string[]} */
  const pieces = [];
  let index = 0;
  while (index < ordered.length) {
    let end = index;
    while (end + 1 < ordered.length && ordered[end + 1] === ordered[end] + 1) {
      end++;
    }
    if (end - index + 1 >= RANGE_RUN) {
      pieces.push(`R${ordered[index]}–R${ordered[end]}`);
    } else {
      pieces.push(...ordered.slice(index, end + 1).map((number) => `R${number}`));
    }
    index = end + 1;
  }
  return pieces.join(", ") || "—";
}

/**
 * @param {string} left
 * @param {string} right
 * @returns {number}
 */
function _compareAthloses(left, right) {
  const one = ATHLOS_PARTS.exec(left);
  const other = ATHLOS_PARTS.exec(right);
  const keyOne = one ? [one[1], pyInt(one[2])] : [left, 0];
  const keyOther = other ? [other[1], pyInt(other[2])] : [right, 0];
  return codePointCompare(String(keyOne[0]), String(keyOther[0])) || Number(keyOne[1]) - Number(keyOther[1]);
}

/**
 * @param {ReadonlySet<number>} left
 * @param {ReadonlySet<number>} right
 * @returns {boolean}
 */
function _sameNumbers(left, right) {
  return left.size === right.size && [...left].every((number) => right.has(number));
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkTable(run, spec) {
  /** @type {Map<string, Set<number>>} */
  const derived = new Map();
  for (const scenario of spec.scenarios) {
    for (const athlos of scenarioAthloses(spec, scenario)) {
      derived.set(athlos, (derived.get(athlos) ?? new Set()).add(scenario.requirement));
    }
  }
  if (!spec.tableLine) {
    if (derived.size > 0 && !_isDelta(spec)) {
      const first = [...derived.keys()].sort(_compareAthloses)[0];
      run.report.add("table-missing", spec.path, 0, {
        athlos: first,
        derived: _requirementText(derived.get(first) ?? []),
      });
    }
    return;
  }
  const listed = new Map(spec.table.map((row) => [row.athlos, row]));
  const lastLine = Math.max(spec.tableLine, ...spec.table.map((row) => row.line));
  for (const athlos of [...new Set([...derived.keys(), ...listed.keys()])].sort(_compareAthloses)) {
    _checkTableRow(run, spec, { athlos, wanted: derived.get(athlos) ?? new Set(), row: listed.get(athlos) }, lastLine);
  }
}

/**
 * One athlos of the table against what the tags derive; a finding when they differ.
 * @param {Run} run
 * @param {Spec} spec
 * @param {{athlos: string, wanted: ReadonlySet<number>, row: TableRow | undefined}} entry
 * @param {number} lastLine
 */
function _checkTableRow(run, spec, entry, lastLine) {
  const { athlos, wanted, row } = entry;
  if (row === undefined ? wanted.size === 0 : _sameNumbers(row.requirements, wanted)) {
    return;
  }
  run.report.add("table", spec.path, row ? row.line : lastLine, {
    athlos,
    listed: row ? _requirementText(row.requirements) : "no row",
    derived: _requirementText(wanted),
  });
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkOpen(run, spec) {
  const rule = spec.stage === "accepted" || spec.stage === "landed" ? "open-marker" : "open-listed";
  for (const [line, code] of spec.opens) {
    run.report.add(rule, spec.path, line, { code, stage: spec.stage });
  }
}

/**
 * What landing `spec` names in a fix: its path, or `A9.1 for x.spec.md` for a delta.
 *
 * A fix never carries a delta's path: the one-sentence check reads its `.A` as a sentence break.
 * @param {Spec} spec
 * @returns {string}
 */
function _landing(spec) {
  return spec.delta ? `${spec.delta} for ${spec.subject}` : spec.path;
}

/**
 * Where a fix points in `spec`: its path, or `the A9.1 delta of x.spec.md` for a delta.
 * @param {Spec} spec
 * @returns {string}
 */
function _where(spec) {
  return spec.delta ? `the ${spec.delta} delta of ${spec.subject}` : spec.path;
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkModified(run, spec) {
  if (spec.stage === "landed") {
    return;
  }
  const byStem = new Map(run.specs.filter((other) => other !== spec).map((other) => [other.stem, other]));
  for (const requirement of spec.requirements) {
    if (!requirement.marker.startsWith("MODIFIED")) {
      continue;
    }
    for (const match of requirement.marker.matchAll(OTHER_SPEC)) {
      const other = byStem.get(posix.basename(match[1]));
      const number = pyInt(match[2]);
      if (other !== undefined && other.requirements.some((item) => item.number === number)) {
        run.report.add("stale", spec.path, requirement.line, {
          number,
          other: other.path,
          spec: spec.path,
          landing: _landing(spec),
        });
      }
    }
  }
}

/**
 * A file name used by two specifications fails, naming both: the check finds one by its name (R7.3).
 * @param {Run} run
 */
function _checkNames(run) {
  /** @type {Map<string, string>} */
  const first = new Map();
  for (const spec of run.specs) {
    const name = posix.basename(spec.path);
    const known = first.get(name);
    if (known === undefined) {
      first.set(name, spec.path);
    } else {
      run.report.add("name-twice", spec.path, 0, { name, first: known, path: spec.path });
    }
  }
}

/**
 * @param {Spec} spec
 * @returns {Set<number>}
 */
function _addedNumbers(spec) {
  return new Set(
    spec.requirements.filter((requirement) => requirement.marker.startsWith("ADDED")).map((item) => item.number),
  );
}

/**
 * `Path(path).parent` as its components, for a comparison as `pathlib` makes it.
 * @param {string} path
 * @returns {string}
 */
function _parentKey(path) {
  return _parts(path).slice(0, -1).join("/");
}

/**
 * The deltas of `spec`'s subject beside it, `spec` among them.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Spec} base
 * @returns {Spec[]}
 */
function _siblingDeltas(run, spec, base) {
  const parent = _parentKey(spec.path);
  return run.specs.filter(
    (other) =>
      other.delta && other.subject === spec.subject && other.path !== base.path && _parentKey(other.path) === parent,
  );
}

/**
 * The path of the specification or earlier delta that already holds `requirement`'s added number, or `""`,
 * with what it holds (`R4`, or `R4 or a higher number` for the specification).
 * @param {Spec} base
 * @param {readonly Spec[]} earlier
 * @param {Requirement} requirement
 * @returns {{other: string, holds: string}}
 */
function _numberClash(base, earlier, requirement) {
  const number = requirement.number;
  const highest = Math.max(0, ...base.requirements.map((item) => item.number));
  if (number <= highest) {
    return { other: base.path, holds: `R${number} or a higher number` };
  }
  const found = earlier.find((other) => _addedNumbers(other).has(number));
  return { other: found?.path ?? "", holds: `R${number}` };
}

/**
 * Deltas in the order a plan names them: by athlos id, then by path.
 * @param {Spec} left
 * @param {Spec} right
 * @returns {number}
 */
function _compareDeltas(left, right) {
  return _compareAthloses(left.delta, right.delta) || codePointCompare(left.path, right.path);
}

/**
 * The numbers of a delta against its specification and the deltas before it (R8).
 * @param {Run} run
 * @param {Spec} spec
 * @param {Spec} base
 */
function _checkDeltaNumbers(run, spec, base) {
  const deltas = _siblingDeltas(run, spec, base);
  const held = new Set(base.requirements.map((requirement) => requirement.number));
  const highest = Math.max(0, ...held);
  const nextFree = Math.max(highest, ...deltas.flatMap((other) => [..._addedNumbers(other)])) + 1;
  const earlier = deltas.filter((other) => _compareDeltas(other, spec) < 0).sort(_compareDeltas);
  for (const requirement of spec.requirements) {
    const number = requirement.number;
    if (requirement.marker.startsWith("ADDED")) {
      const { other, holds } = _numberClash(base, earlier, requirement);
      if (other) {
        run.report.add("delta-number", spec.path, requirement.line, {
          number,
          other,
          path: spec.path,
          holds,
          next: nextFree,
        });
      }
    } else if (/^(?:MODIFIED|REMOVED)/u.test(requirement.marker) && !held.has(number)) {
      run.report.add("delta-change-unknown", spec.path, requirement.line, { number, spec: base.path });
    }
  }
}

/**
 * The rules of a delta file (R8): its specification beside it and landed, its numbers, its own stage.
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkDelta(run, spec) {
  if (!spec.delta) {
    run.report.add("delta-name", spec.path, 0, { name: posix.basename(spec.path) });
    return;
  }
  if (spec.stage === "landed") {
    run.report.add("delta-landed", spec.path, spec.stageLine);
  }
  const parent = _parentKey(spec.path);
  const basePath = [...(parent ? [parent] : []), spec.subject].join("/");
  const base = run.specs.find((other) => other.path === basePath);
  if (base === undefined) {
    run.report.add("delta-spec-missing", spec.path, 0, { spec: basePath });
    return;
  }
  if (base.stage !== "landed") {
    run.report.add("delta-spec-unlanded", spec.path, 0, { spec: base.path, stage: base.stage || "without a stage" });
  }
  _checkDeltaNumbers(run, spec, base);
}

// --------------------------------------------------------------------------------------
// the rules that read plans
// --------------------------------------------------------------------------------------

/**
 * `(spec path, athlos) -> {scenario id: scenario}` for every scenario by its resolved athloses.
 * @param {Run} run
 * @returns {Map<string, Map<string, Scenario>>}
 */
function _belonging(run) {
  /** @type {Map<string, Map<string, Scenario>>} */
  const found = new Map();
  for (const spec of run.specs) {
    for (const scenario of spec.scenarios) {
      for (const athlos of scenarioAthloses(spec, scenario)) {
        const key = _pairKey(spec.path, athlos);
        found.set(key, (found.get(key) ?? new Map()).set(scenarioId(scenario), scenario));
      }
    }
  }
  return found;
}

/**
 * @param {Spec} spec
 * @param {string} ident
 * @param {boolean} qualified
 * @returns {string}
 */
function _stepText(spec, ident, qualified) {
  return qualified ? `${spec.family}#${ident}` : ident;
}

/**
 * The distinct families of `specs` in their order: a delta and its specification are one.
 * @param {readonly Spec[]} specs
 * @returns {string[]}
 */
function _families(specs) {
  return [...new Set(specs.map((spec) => spec.family))];
}

/**
 * The specifications whose scenarios of `athlos` hold the step's id; within one family, the delta's (R8.1).
 * @param {Step} step
 * @param {string} athlos
 * @param {readonly Spec[]} tagging
 * @param {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @returns {readonly Spec[]}
 */
function _stepMatches(step, athlos, tagging, belonging) {
  const pool = tagging.filter((spec) => !step.spec || spec.family === step.spec);
  const matches = pool.filter((spec) => belonging.get(_pairKey(spec.path, athlos))?.has(step.scenario));
  if (matches.length > 1 && _families(matches).length === 1) {
    const deltas = matches.filter((spec) => spec.delta);
    return deltas.length > 0 ? deltas : matches;
  }
  return matches;
}

/**
 * @param {Run} run
 * @param {AthlosSteps} steps
 * @param {readonly Spec[]} tagging
 * @param {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @param {Set<string>} checked
 */
function _checkOneAthlos(run, steps, tagging, belonging, checked) {
  const athlos = steps.athlos;
  /** @type {Set<string>} */
  const covered = new Set();
  const context = { run, steps, tagging, belonging, covered, checked };
  for (const step of steps.steps) {
    if (step.scenario) {
      // a step without an `R<n>` id is free text (R3.6)
      _checkStepOf(context, step);
    }
  }
  for (const spec of tagging) {
    for (const [ident, scenario] of belonging.get(_pairKey(spec.path, athlos)) ?? []) {
      if (!covered.has(_pairKey(spec.path, ident))) {
        run.report.add("step-missing", spec.path, scenario.line, {
          id: ident,
          athlos,
          athlos_file: steps.file,
          step: _stepText(spec, ident, _families(tagging).length > 1),
        });
      }
    }
  }
}

/**
 * What the check of one athlos's steps works with.
 * @typedef {object} StepContext
 * @property {Run} run
 * @property {AthlosSteps} steps
 * @property {readonly Spec[]} tagging
 * @property {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @property {Set<string>} covered
 * @property {Set<string>} checked
 */

/**
 * One `R` step against the specifications that tag its athlos.
 * @param {StepContext} context
 * @param {Step} step
 */
function _checkStepOf(context, step) {
  const { run, steps, tagging, belonging, covered } = context;
  const athlos = steps.athlos;
  const matches = _stepMatches(step, athlos, tagging, belonging);
  const families = _families(tagging);
  const ambiguous = !step.spec && families.length > 1;
  if (ambiguous) {
    const choices = families.map((family) => `"${family}#${step.scenario}"`).join(" or ");
    run.report.add("step-ambiguous", steps.file, step.line, { step: step.text, athlos, choices });
  } else if (matches.length === 0) {
    run.report.add("step-unknown", steps.file, step.line, { step: step.text, athlos });
  }
  for (const spec of matches) {
    covered.add(_pairKey(spec.path, step.scenario));
  }
  if (step.checked && matches.length === 1 && !ambiguous) {
    _markChecked(context, step, matches[0]);
  }
}

/**
 * A checked step: its scenario's test is now required, and its specification must be accepted.
 * @param {StepContext} context
 * @param {Step} step
 * @param {Spec} spec
 */
function _markChecked(context, step, spec) {
  context.checked.add(_pairKey(spec.path, step.scenario));
  if (spec.stage !== "accepted" && spec.stage !== "landed") {
    context.run.report.add("step-unaccepted", context.steps.file, step.line, {
      step: step.text,
      athlos: context.steps.athlos,
      spec: spec.path,
      where: _where(spec),
      stage: spec.stage || "without a stage",
    });
  }
}

/**
 * Run the rules that read plans; return the `(spec path, scenario id)` pairs whose step is checked.
 * @param {Run} run
 * @returns {Set<string>}
 */
function _checkPlans(run) {
  /** @type {Set<string>} */
  const checked = new Set();
  if (run.plans === null) {
    run.report.add("plans-skipped", "", 0, { root: run.report.display(ergonRoot(run.root)) });
    return checked;
  }
  /** @type {Map<string, Spec[]>} */
  const tagging = new Map();
  for (const spec of run.specs) {
    for (const [athlos, line] of _taggedAthloses(spec)) {
      tagging.set(athlos, [...(tagging.get(athlos) ?? []), spec]);
      if (!run.plans.declared.has(athlos)) {
        run.report.add("athlos-unknown", spec.path, line, { athlos });
      }
    }
  }
  const belonging = _belonging(run);
  for (const steps of run.plans.athloses) {
    _checkOneAthlos(run, steps, tagging.get(steps.athlos) ?? [], belonging, checked);
  }
  return checked;
}

// --------------------------------------------------------------------------------------
// the entry
// --------------------------------------------------------------------------------------

/**
 * Every finding of the specification check of `projectRoot`, in rule order, ending with a summary.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} [options] `plans` replaces the plan reader (a test's)
 * @returns {Finding[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's `[spec]` or `[test]` values are unusable
 */
export function check(projectRoot, texts, { plans = readPlans } = {}) {
  const report = new Report(texts, projectRoot);
  const config = readConfig(projectRoot, texts);
  const specs = specFiles(projectRoot, config, texts).map((path) =>
    parseSpec(report.display(path), fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n")),
  );
  if (specs.length === 0) {
    report.add("no-specs", "", 0, { paths: config.paths.join(", ") });
    return report.findings;
  }
  const measurementsPath = pyPath(aitnaRoot(projectRoot), texts.measurements_file);
  const measurements = isFile(measurementsPath) ? readText(measurementsPath) : "";
  /** @type {Run} */
  const run = {
    root: projectRoot,
    config,
    specs,
    plans: plans(projectRoot, report),
    measurements,
    measurementsFile: report.display(measurementsPath),
    report,
  };
  const checked = _checkPlans(run);
  _checkNames(run);
  for (const spec of specs) {
    _checkStage(run, spec);
    _checkRequirements(run, spec);
    _checkScenarios(run, spec, checked);
    _checkTable(run, spec);
    _checkOpen(run, spec);
    _checkModified(run, spec);
    if (_isDelta(spec)) {
      _checkDelta(run, spec);
    }
  }
  report.add("summary", "", 0, {
    specs: specs.length,
    requirements: specs.reduce((total, spec) => total + spec.requirements.length, 0),
    scenarios: specs.reduce((total, spec) => total + spec.scenarios.length, 0),
  });
  return report.findings;
}

// --------------------------------------------------------------------------------------
// the way back from a test
// --------------------------------------------------------------------------------------

const SHOWN_KINDS = ["unit", "twin", "conf"];

/**
 * `posixpath.normpath`: a trailing slash dropped, `.` and `..` folded.
 * @param {string} path
 * @returns {string}
 */
function _normpath(path) {
  const folded = posix.normalize(path);
  return folded.length > 1 && folded.endsWith("/") ? folded.slice(0, -1) : folded;
}

const PARAMETER_ID = /\[[^\]]*\]$/u;

/**
 * A test reference's file, normalized from the project root, and its `::` chain (`""` for none).
 *
 * A pytest parameter id (`test_a[case-1]`) is dropped: a scenario names the test, not one case of it.
 * @param {string} target
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {[string, string]}
 * @throws {SpecReferenceError} the path breaks the project-root rule
 */
function _testKey(target, projectRoot, testRoot) {
  const split = target.indexOf("::");
  const pathText = split < 0 ? target : target.slice(0, split);
  const rest = split < 0 ? "" : target.slice(split + 2);
  const path = _resolveReference(pathText, projectRoot, testRoot);
  return [_normpath(_relativeTo(path, projectRoot) ?? path), rest.replace(PARAMETER_ID, "")];
}

/**
 * Whether a reference's key names the wanted test: the same file and chain, or its name without a class.
 * @param {[string, string] | null} key
 * @param {[string, string]} wanted
 * @returns {boolean}
 */
function _namesTest(key, wanted) {
  if (key === null || key[0] !== wanted[0]) {
    return false;
  }
  const chain = key[1];
  if (chain === wanted[1]) {
    return true;
  }
  const last = wanted[1].slice(wanted[1].lastIndexOf("::") < 0 ? 0 : wanted[1].lastIndexOf("::") + 2);
  return chain !== "" && !chain.includes("::") && last === chain;
}

/**
 * The key of the test a reference names, or `null` for a kind `show` does not follow or a path that breaks the rule.
 * @param {Reference} reference
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {[string, string] | null}
 */
function _scenarioKey(reference, projectRoot, testRoot) {
  if (!SHOWN_KINDS.includes(reference.kind) || !reference.target) {
    return null;
  }
  try {
    return _testKey(reference.target, projectRoot, testRoot);
  } catch (exc) {
    if (!(exc instanceof SpecReferenceError)) {
      throw exc;
    }
    return null;
  }
}

/**
 * The path of the design a specification's `Design:` link names, from the project root (`""` for none).
 * @param {Spec} spec
 * @returns {string}
 */
function _designPath(spec) {
  if (!spec.design) {
    return "";
  }
  return _normpath(posix.join(posix.dirname(spec.path), spec.design));
}

/**
 * The lines `show --test` prints for one scenario: its id, its requirement, the ground, athloses, design.
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {string} design the design's path from the project root, `""` for none
 * @param {Record<string, string>} texts the `show` texts
 * @returns {string[]}
 */
function _shown(spec, scenario, design, texts) {
  const requirement = spec.requirements.find((item) => item.number === scenario.requirement);
  const none = texts.none;
  /** @type {[string, Record<string, string | number>][]} */
  const lines = [
    ["scenario", { subject: spec.family.replace(/\.spec$/u, ""), id: scenarioId(scenario), title: scenario.title }],
    ["requirement", { number: scenario.requirement, title: requirement ? requirement.title : none }],
    ["ground", { ground: (requirement ? markerGround(requirement.marker) : "") || none }],
    ["athloses", { athloses: (requirement ? requirement.athlosText : "") || none }],
    ["design", { design: design || none }],
    ["specification", { path: spec.path, line: scenario.line }],
  ];
  return lines.map(([key, values]) =>
    fill(texts[key], Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]))),
  );
}

/**
 * The lines of every scenario that names `test` (`<file>::<name>`, or a `conf` file), in file order.
 *
 * An empty list means no scenario names it.
 * @param {string} projectRoot
 * @param {string} test
 * @param {SpecTexts} texts
 * @returns {string[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, or `test` breaks the project-root rule
 */
export function showTest(projectRoot, test, texts) {
  const config = readConfig(projectRoot, texts);
  let wanted;
  try {
    wanted = _testKey(test, projectRoot, config.testRoot);
  } catch (exc) {
    if (!(exc instanceof SpecReferenceError)) {
      throw exc;
    }
    throw new SpecError(_testRefError(test, exc, projectRoot, texts));
  }
  const specs = specFiles(projectRoot, config, texts).map((path) =>
    parseSpec(_relativeTo(path, projectRoot) ?? path, fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n")),
  );
  const byPath = new Map(specs.map((spec) => [spec.path, spec]));
  /** @type {string[]} */
  const lines = [];
  for (const spec of specs) {
    const base = spec.delta ? byPath.get(posix.join(posix.dirname(spec.path), spec.subject)) : undefined;
    const design = _designPath(base !== undefined && !spec.design ? base : spec);
    for (const scenario of spec.scenarios) {
      const keys = scenario.references.map((reference) => _scenarioKey(reference, projectRoot, config.testRoot));
      if (keys.some((key) => _namesTest(key, wanted))) {
        lines.push(..._shown(spec, scenario, design, texts.show));
      }
    }
  }
  return lines;
}

/**
 * The one-line error for a `--test` path that breaks the project-root rule, its hint a whole `--test`.
 * @param {string} test
 * @param {SpecReferenceError} exc
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @returns {string}
 */
function _testRefError(test, exc, projectRoot, texts) {
  const values = { ...exc.values };
  if (exc.rule === "reference-absolute") {
    const split = test.indexOf("::");
    const chain = split < 0 ? "" : test.slice(split + 2);
    if (values.hint === NO_HINT) {
      return fill(texts.errors.test_outside, { test, root: projectRoot });
    }
    values.hint += chain ? `::${chain}` : "";
  }
  const why = fill(texts.rules[exc.rule].fix, values);
  return fill(texts.errors.test_ref, { test, why });
}

/**
 * @typedef {{command: "check" | "show", root: string | null, strict: boolean, test: string, help: boolean}} Options
 */

const USAGE = `usage: ${PROG} [-h] {check,show} ...

Check a project's specifications.

commands:
  check            Check every specification the record names.
  show             Show the scenario a test serves and its intent.

options:
  -h, --help       show this help message and exit
  --root DIR       Project root (also --project-root). Defaults to the nearest parent holding AGENTS.md beside the dev layer.
  --strict         Warnings fail too (check).
  --test FILE::NAME  The test, written from the project root as in a reference (show, required).
`;

/**
 * @param {"check" | "show"} command
 * @param {{root?: string, "project-root"?: string, strict?: boolean, test?: string}} values
 * @returns {Options}
 */
function _optionsOf(command, values) {
  const root = values["project-root"] ?? values.root ?? null;
  return { command, root, strict: values.strict === true, test: values.test ?? "", help: false };
}

/**
 * The usage error the command and its arguments earn, or `null` when they are fine.
 * @param {readonly string[]} positionals
 * @param {{strict?: boolean, test?: string}} values
 * @returns {{error: string, prog: string} | null}
 */
function _usageError(positionals, values) {
  const command = positionals[0];
  if (command === undefined) {
    return { error: "the following arguments are required: command", prog: PROG };
  }
  if (command !== "check" && command !== "show") {
    const error = `argument command: invalid choice: ${pyRepr(command)} (choose from 'check', 'show')`;
    return { error, prog: PROG };
  }
  const stray = _strayArguments(command, positionals, values);
  if (stray.length > 0) {
    return { error: `unrecognized arguments: ${stray.join(" ")}`, prog: PROG };
  }
  if (command === "show" && values.test === undefined) {
    return { error: "the following arguments are required: --test", prog: `${PROG} show` };
  }
  return null;
}

/**
 * What the chosen command does not take: extra positionals and the other command's options.
 * @param {"check" | "show"} command
 * @param {readonly string[]} positionals
 * @param {{strict?: boolean, test?: string}} values
 * @returns {string[]}
 */
function _strayArguments(command, positionals, values) {
  const stray = positionals.slice(1);
  if (command === "check" && values.test !== undefined) {
    stray.push("--test", values.test);
  }
  if (command === "show" && values.strict === true) {
    stray.push("--strict");
  }
  return stray;
}

/**
 * @param {readonly string[]} argv
 * @returns {Options | {error: string, prog: string}} the options, or the one-line usage error and the parser that says it
 */
function _parse(argv) {
  try {
    const { values, positionals } = parseArgs({
      args: [...argv],
      options: {
        root: { type: "string" },
        "project-root": { type: "string" },
        strict: { type: "boolean" },
        test: { type: "string" },
        help: { type: "boolean", short: "h" },
      },
      allowPositionals: true,
      tokens: true,
    });
    if (values.help === true) {
      return { command: "check", root: null, strict: false, test: "", help: true };
    }
    const refusal = _usageError(positionals, values);
    if (refusal !== null) {
      return refusal;
    }
    return _optionsOf(/** @type {"check" | "show"} */ (positionals[0]), values);
  } catch (exc) {
    const code = /** @type {{code?: string}} */ (exc).code;
    if (typeof code !== "string" || !code.startsWith("ERR_PARSE_ARGS_")) {
      throw exc;
    }
    return { error: /** @type {Error} */ (exc).message.split("\n")[0], prog: PROG };
  }
}

/**
 * Print the lines of the scenarios that name the test; none found prints the stored sentence and answers 1.
 * @param {Options} options
 * @param {SpecTexts} texts
 * @returns {number}
 */
function _runShow(options, texts) {
  const { root, notice } = resolveProjectRoot(options.root);
  if (notice) {
    throw new SpecError(fill(texts.errors.root, { notice }));
  }
  const lines = showTest(root, options.test, texts);
  if (lines.length === 0) {
    const paths = readConfig(root, texts).paths.join(", ");
    process.stdout.write(`${fill(texts.show.not_found, { test: options.test, paths })}\n`);
    return 1;
  }
  process.stdout.write(`${lines.join("\n")}\n`);
  return 0;
}

/**
 * CLI entry point: `check` exits by the findings contract, `show` 1 when no scenario names the test.
 *
 * A failure to run exits 2.
 * @param {string[]} [argv] the arguments (default: the process's)
 * @returns {number}
 */
export function main(argv = process.argv.slice(2)) {
  const options = _parse(argv);
  if ("error" in options) {
    process.stderr.write(`${options.prog}: error: ${options.error}\n`);
    return 2;
  }
  if (options.help) {
    process.stdout.write(USAGE);
    return 0;
  }
  const texts = specTexts();
  try {
    if (options.command === "show") {
      return _runShow(options, texts);
    }
    const { root, notice } = resolveProjectRoot(options.root);
    if (notice) {
      throw new SpecError(fill(texts.errors.root, { notice }));
    }
    const found = check(root, texts);
    printFindings(found);
    return exitCode(found, { strict: options.strict });
  } catch (exc) {
    return _refusal(exc, texts);
  }
}

/**
 * Print the one line a failure to run is, and answer its exit code; a crash that is none of the expected ones is rethrown.
 * @param {unknown} exc
 * @param {SpecTexts} texts
 * @returns {number}
 */
function _refusal(exc, texts) {
  const expected = exc instanceof SpecError || exc instanceof RecordError || exc instanceof DataFileError;
  if (!expected && exceptionClassName(exc) !== "ValueError") {
    throw exc;
  }
  const message = /** @type {Error} */ (exc).message;
  process.stdout.write(`${message.startsWith("error:") ? message : fill(texts.errors.record, { exc: message })}\n`);
  return 2;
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
