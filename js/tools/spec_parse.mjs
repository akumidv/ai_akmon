/**
 * The plan-free layer of the specification check: what a specification parses into and where the files are —
 * the JavaScript twin of `tools/spec_parse.py`.
 *
 * `tools/spec.mjs` (the check, `show` and `land`) and `tools/park/park.mjs` (the hold gate) both read a
 * specification, and the check reads the plans through `park`, so the part that reads no plan lives here, in a
 * leaf that imports neither of them: `park` imports this module, `spec` imports `park` and re-exports this one
 * (modules form no import cycle, `profiles/js.md`). Twin notes are those of `spec.mjs`.
 */

import fs from "node:fs";
import { posix } from "node:path";

import { embeddedTreeRoot } from "../akmon/_tree.mjs";
import { fnmatchCase } from "../common/glob.mjs";
import { fill, read } from "../common/jsondata.mjs";
import { aitnaRoot } from "../common/project_root.mjs";
import { readAkmonTomlStrict } from "../common/record.mjs";
import { isDict, isFile, pyError, pyInt, pyPath, pyRepr, pyStrip, readText } from "../common/pyvalue.mjs";
import { codePointCompare } from "../common/sort.mjs";

/**
 * The keys of `tools/spec.json`.
 * @typedef {object} SpecTexts
 * @property {readonly string[]} stages
 * @property {readonly string[]} default_paths
 * @property {string} measurements_file
 * @property {string} step_unchecked
 * @property {string} step_checked
 * @property {Record<string, any>} errors
 * @property {Record<string, any>} show
 * @property {Record<string, any>} verify
 * @property {Record<string, any>} land
 * @property {Record<string, any>} ready
 * @property {Record<string, any>} pack
 * @property {Record<string, any>} rename
 * @property {string} drift_no_athlos
 * @property {Record<string, {severity: string, message: string, fix: string}>} rules
 */

const RECORD_FILE = ".akmon.toml";
/** `\w` of Python's `re`, as a character-class body. */
export const WORD = "\\p{L}\\p{N}_";
const ATHLOS_ID = String.raw`(?:[A-Z]\p{Nd}+|_T\p{Nd}+)\.\p{Nd}+`;
// `### R<n>[-<name>] — …`: the number, the name as written after its `-` (`undefined` when there is no `-`), the rest
export const REQUIREMENT_HEAD = new RegExp(String.raw`^###\s+R(\p{Nd}+)(?:-(\S*))?(?![${WORD}-])(.*)$`, "su");
// a requirement's short name: 2 to 4 lowercase words joined by `-`, the first starting with a letter (§4.3)
export const NAME_FORM = /^[a-z][a-z0-9]*(?:-[a-z0-9]+){1,3}$/u;
export const REQUIREMENT_BODY = /^ — (.+)$/su;
const SCENARIO_HEAD = /^- \*\*R(\p{Nd}+)\.(\p{Nd}+)(?![\p{L}\p{N}_])/u;
const SCENARIO_TITLE = /^- \*\*R\p{Nd}+\.\p{Nd}+\s*—\s*([^\n]*?)\.?\*\*/u;
export const DESIGN_LINK = /Design:\s*\[[^\]]*\]\(([^)\s]+)\)/u;
const DELTA_NAME = /^([^\n]+)\.((?:[A-Z]\p{Nd}+|_T\p{Nd}+)\.\p{Nd}+)\.delta\.spec\.md$/u;
export const DELTA_SUFFIX = ".delta.spec.md";
const STAGE_LINE = /^>\s*\*\*Stage:\s*([^.*]*?)\s*\.?\*\*/u;
export const TABLE_HEADER = /^\|\s*Athlos\s*\|/u;
const TABLE_ROW = new RegExp(String.raw`^\|\s*(${ATHLOS_ID})(?![${WORD}])[^|]*\|([^|]*)\|`, "su");
const REQUIREMENT_RANGE = /R(\p{Nd}+)(?:\.\p{Nd}+)?(?:\s*[–-]\s*R(\p{Nd}+)(?:\.\p{Nd}+)?)?/gu;
const OPEN_MARKER = /\[OPEN\s+(D-[A-Za-z0-9][\p{L}\p{N}_-]*)/gu;
export const CODE_SPAN = /`[^`]*`/gu;
const ATHLOS_PIECE = new RegExp(String.raw`^(${ATHLOS_ID})(?:\s*[–-]\s*(${ATHLOS_ID}))?$`, "u");
const ATHLOS_SPLIT = /\s*,\s*|\s+and\s+/u;
export const ATHLOS_PARTS = /^((?:[A-Z]\p{Nd}+|_T\p{Nd}+))\.(\p{Nd}+)$/u;
export const MARKER = /^(ADDED|MODIFIED|REMOVED)(?: \((.+)\))?$/su;
const GROUND_PART = /^ground (.+)$/su;
const TEST_TAIL = new RegExp(String.raw`(?<![${WORD}])Tests?:\s*(.*)$`, "su");
const TAIL_TAG = /\s·\s+([^·`]+)$/u;
const BACKTICKED = /`([^`]+)`/gu;
const REFERENCE = /^(unit|twin|conf|live)(?:\s+(.*))?$/su;
const SEPARATOR = " · ";

/** The check cannot run: the record, the root or the paths are unusable. The message is one line. */
export class SpecError extends Error {
  /** @param {string} message */
  constructor(message) {
    super(message);
    this.name = "SpecError";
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
 * @property {string} ground the decision it comes from: an `ADDED (<decision>)` marker's, or the `· ground <decision>`
 *   a landed requirement keeps (D-A89-LAND-GROUND); `ground` is no marker
 * @property {string} name the short name written after `R<n>-` (`""` when none is)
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
 * What the record says the check needs: the specification globs, the `[test] root`, the ground rule, the test
 * runner (`[test].runner`, `""` when the record names none) and the default branch.
 * @typedef {{readonly paths: readonly string[], readonly testRoot: string, readonly requireGround: boolean, readonly defaultBranch?: string, readonly runner: string}} SpecConfig
 */

/**
 * The components of a path, as `pathlib` reads them: empty and `.` ones dropped.
 * @param {string} path
 * @returns {string[]}
 */
export function pathParts(path) {
  return path.split("/").filter((part) => part !== "" && part !== ".");
}

/**
 * `path.relative_to(root).as_posix()`, or `null` when `path` is not under `root` (a lexical test).
 * @param {string} path
 * @param {string} root
 * @returns {string | null}
 */
export function relativeTo(path, root) {
  const own = pathParts(path);
  const base = pathParts(root);
  if (base.length > own.length || base.some((part, index) => part !== own[index])) {
    return null;
  }
  return own.slice(base.length).join("/") || ".";
}

/**
 * `path` from the project root, or as it is when it lies outside it (a main checkout's ergon).
 * @param {string} path
 * @param {string} root
 * @returns {string}
 */
export function displayPath(path, root) {
  return relativeTo(path, root) ?? pyPath(path);
}

// --------------------------------------------------------------------------------------
// parsing a specification
// --------------------------------------------------------------------------------------

/**
 * `(line number, line)` pairs outside fenced code blocks.
 * @param {string} text
 * @returns {[number, string][]}
 */
export function visibleLines(text) {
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
export function splitTopLevel(text) {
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
 * The marker and the athlos part of a heading's parts after its title: a lone second part that reads as athloses is
 * the athlos part, any other second part is the marker.
 * @param {readonly string[]} parts the title and what follows it, the grounds left out
 * @returns {{marker: string, athlosText: string}}
 */
function _markerAndAthloses(parts) {
  if (parts.length === 2 && _athlosGroups(parts[1]) !== null) {
    return { marker: "", athlosText: parts[1] };
  }
  return parts.length >= 2
    ? { marker: parts[1], athlosText: parts.slice(2).join(SEPARATOR) }
    : { marker: "", athlosText: "" };
}

/**
 * The `### R<n>[-<name>]` line at `line` (`rest` is what follows its token) as a requirement.
 *
 * A `ground <decision>` part, which landing leaves where `ADDED (<decision>)` stood, is the ground and no marker,
 * wherever it stands among the parts after the title.
 * @param {number} number
 * @param {number} line
 * @param {string} text
 * @param {string} rest
 * @param {string} [name]
 * @returns {Requirement}
 */
export function parseRequirement(number, line, text, rest, name = "") {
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
    ground: "",
    name,
  };
  const body = REQUIREMENT_BODY.exec(rest);
  if (body === null) {
    return { ...base, malformed: true };
  }
  const [title, ...after] = splitTopLevel(body[1]);
  const grounds = after.map((part) => GROUND_PART.exec(part)).filter((found) => found !== null);
  const parts = [title, ...after.filter((part) => !GROUND_PART.test(part))];
  const { marker, athlosText } = _markerAndAthloses(parts);
  const groups = athlosText ? _athlosGroups(athlosText) : [];
  return {
    ...base,
    marker,
    athlosText,
    title,
    groups: groups ?? [],
    athlosError: athlosText !== "" && groups === null,
    ground: markerGround(marker) || (grounds.length > 0 ? grounds[0][1] : ""),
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
  const lines = visibleLines(text);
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
      requirements.push(parseRequirement(pyInt(head[1]), number, line, head[3], head[2]));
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
 * The ground an `ADDED (<ground>)` marker names, or `""` for any other marker.
 * @param {string} marker
 * @returns {string}
 */
export function markerGround(marker) {
  const match = MARKER.exec(marker);
  return match && match[1] === "ADDED" && match[2] ? match[2] : "";
}

/**
 * `R<n>-<name>`, the requirement's token, or `R<n>` while it has no name (§4.3).
 * @param {Requirement} requirement
 * @returns {string}
 */
export function requirementToken(requirement) {
  return requirement.name ? `R${requirement.number}-${requirement.name}` : `R${requirement.number}`;
}

/**
 * The longest known name `written` is, or starts with before a `-`; `""` when none is (§4.3 rule 3).
 *
 * So prose such as `x#R2-keeps-ground-related` resolves to `keeps-ground`, no false failure.
 * @param {string} written
 * @param {Iterable<string>} known
 * @returns {string}
 */
export function resolveName(written, known) {
  let best = "";
  for (const name of known) {
    if (name && (written === name || written.startsWith(`${name}-`)) && name.length > best.length) {
      best = name;
    }
  }
  return best;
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
export function taggedAthloses(spec) {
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
 * `[test].runner` of the record's `[test]` table: the command `verify` runs, `""` when the record names none.
 * @param {Record<string, unknown>} table
 * @param {SpecTexts} texts
 * @returns {string}
 * @throws {SpecError} the value is not a string
 */
function _readRunner(table, texts) {
  const runner = isDict(table) ? _get(/** @type {Record<string, unknown>} */ (table), "runner", "") : "";
  if (typeof runner !== "string") {
    throw new SpecError(fill(texts.errors.runner, { value: pyRepr(runner) }));
  }
  return runner;
}

/**
 * `[spec] paths`, `require_ground`, `[test] root` and `[test].runner`, `[git] default_branch`: strictly.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @returns {SpecConfig}
 * @throws {RecordError} the record does not parse
 * @throws {SpecError} a value has the wrong type
 */
export function readConfig(projectRoot, texts) {
  const record = readAkmonTomlStrict(recordPath(projectRoot));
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
  const runner = _readRunner(/** @type {Record<string, unknown>} */ (testTable), texts);
  const requireGround = _get(/** @type {Record<string, unknown>} */ (specTable), "require_ground", true);
  if (typeof requireGround !== "boolean") {
    throw new SpecError(fill(texts.errors.require_ground, { value: pyRepr(requireGround) }));
  }
  const gitTable = _get(record, "git", {});
  const defaultBranch = isDict(gitTable)
    ? _get(/** @type {Record<string, unknown>} */ (gitTable), "default_branch", "")
    : null;
  if (typeof defaultBranch !== "string") {
    throw new SpecError(fill(texts.errors.default_branch, { value: pyRepr(defaultBranch) }));
  }
  return {
    paths,
    testRoot: testRoot.replace(/^\/+|\/+$/gu, ""),
    requireGround,
    defaultBranch: pyStrip(defaultBranch),
    runner,
  };
}

/**
 * The project's record, `<dev root>/.akmon.toml`, which `readConfig` reads.
 * @param {string} projectRoot
 * @returns {string}
 */
export function recordPath(projectRoot) {
  return pyPath(aitnaRoot(projectRoot), RECORD_FILE);
}

/**
 * The key of `glob_why` naming what is wrong with a `[spec] paths` glob, or `""` when it is usable.
 * @param {string} pattern
 * @returns {string}
 */
function _unusableGlob(pattern) {
  const parts = pathParts(pattern);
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
  const one = pathParts(left);
  const other = pathParts(right);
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
export function specFiles(projectRoot, config, texts) {
  /** @type {Set<string>} */
  const found = new Set();
  for (const pattern of config.paths) {
    const why = _unusableGlob(pattern);
    if (why) {
      throw new SpecError(fill(texts.errors.glob, { pattern: pyRepr(pattern), why: texts.errors.glob_why[why] }));
    }
    /** @type {Set<string>} */
    const matched = new Set();
    _globWalk(pyPath(projectRoot), pathParts(pattern), 0, matched);
    for (const path of matched) {
      if (isFile(path)) {
        found.add(path);
      }
    }
  }
  return [...found].sort(_comparePaths);
}

// --------------------------------------------------------------------------------------
// ready: the specifications an athlos waits for
// --------------------------------------------------------------------------------------

/**
 * One sentence for each specification that tags `athlos` and is neither `accepted` nor `landed`.
 *
 * It reads the specification files only, not the plans, so `park hold` can ask it for the ready rule of an
 * athlos (design section 5, R6.7).
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @returns {string[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's `[spec]` or `[test]` values are unusable
 */
export function unacceptedSpecs(projectRoot, texts, athlos) {
  const config = readConfig(projectRoot, texts);
  /** @type {string[]} */
  const reasons = [];
  for (const path of specFiles(projectRoot, config, texts)) {
    const spec = parseSpec(displayPath(path, projectRoot), readText(path));
    if (taggedAthloses(spec).has(athlos) && spec.stage !== "accepted" && spec.stage !== "landed") {
      reasons.push(fill(texts.ready.unaccepted, { spec: spec.path, stage: spec.stage || "without a stage" }));
    }
  }
  return reasons;
}
