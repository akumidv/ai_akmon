/**
 * The description contract check: one code path, three modes — the JavaScript twin of
 * `tools/tasks/task_check.py` (A94.1, ADR 0020 D01, design task-model §3.2, specification R2). The Python module
 * is the spec: the same problems in the same order, the same lines; its docstring carries the contract. The
 * mode table and every text are the shared `tools/tasks/task_check.json`.
 */

import fs from "node:fs";

import { fill, read } from "../../common/jsondata.mjs";
import { pyPath, pyStrip } from "../../common/pyvalue.mjs";
import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { TaskError } from "./task_model.mjs";

/**
 * The keys of `tools/tasks/task_check.json`.
 * @typedef {object} ContractTexts
 * @property {string[]} none_words
 * @property {string[]} contract_sections
 * @property {Record<string, {required: string[], checkpoint: boolean, numbered_steps: boolean, portable: boolean}>} modes
 * @property {Record<string, string>} sections
 * @property {string[]} source_statuses
 * @property {string[]} unportable_references
 * @property {string} reference_trim
 * @property {string} requirement_id
 * @property {Record<string, string>} problems
 * @property {Record<string, string>} parts
 */

/** @typedef {import("./task_model.mjs").Section} Section */
/** @typedef {import("../spec.mjs").Spec} Spec */

/**
 * What the check reads besides the sections: the project root and the linked specification, if any.
 * @typedef {object} CheckContext
 * @property {string} root
 * @property {Spec | null} spec
 */

const BULLET = /^[-*]\s+/u;
const CHECKPOINT_PATH = /checkpoint[^\n]*\.md/iu;
const PIN = /^(.+)@[0-9a-f]{7,40}$/u;
const URL_START = /^https?:\/\//u;
const OPEN_ITEM = /^(D-[A-Za-z0-9][A-Za-z0-9_-]*):\s*(.+)$/su;
const NUMBERED = /^[0-9]+[.)]\s+\S/u;
const ARROW = /(?:→|->)\s*[^\s`]/u;
const CODE_SPAN = /`[^`]*`/gu;
const REFERENCE_TOKEN = /[^\s`()[\],;]+/gu;
const PART_SEPARATOR = " — ";

/** A description that breaks its contract; `problems` holds one line for each break. */
export class ContractError extends TaskError {
  /**
   * @param {readonly string[]} problems
   */
  constructor(problems) {
    super(problems.join("; "));
    this.name = "ContractError";
    this.problems = [...problems];
  }
}

/**
 * The contract's texts (`task_check.json`), read on the call that needs them: the entry point's own.
 * @returns {ContractTexts}
 */
export function contractTexts() {
  return /** @type {ContractTexts} */ (read(pyPath(embeddedTreeRoot(), "tools", "tasks", "task_check.json")));
}

/**
 * @param {ContractTexts} texts
 * @param {string} rule
 * @param {Record<string, unknown>} [values]
 * @returns {string}
 */
function _problem(texts, rule, values = {}) {
  const strings = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]));
  return fill(texts.problems[rule], strings);
}

/**
 * The non-empty sections by lower-cased name; a repeated heading counts once, the first.
 * @param {readonly Section[]} sections
 * @returns {Map<string, readonly string[]>}
 */
export function presentSections(sections) {
  /** @type {Map<string, readonly string[]>} */
  const present = new Map();
  for (const section of sections) {
    if (section.lines.length > 0 && !present.has(section.name.toLowerCase())) {
      present.set(section.name.toLowerCase(), section.lines);
    }
  }
  return present;
}

/**
 * The items of a section: one per line without its bullet; an indented line continues the item above.
 * @param {readonly string[]} lines
 * @returns {string[]}
 */
export function sectionItems(lines) {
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
 * Whether a section's items say it holds none (`none`).
 * @param {readonly string[]} items
 * @param {{none_words: string[]}} texts
 * @returns {boolean}
 */
export function isNone(items, texts) {
  return items.length === 1 && texts.none_words.includes(items[0].replace(/\.+$/u, "").toLowerCase());
}

/**
 * @param {Map<string, unknown>} present
 * @param {readonly string[]} required
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _missing(present, required, texts) {
  const order = texts.contract_sections.join(", ");
  return required
    .filter((name) => !present.has(name.toLowerCase()))
    .map((name) => _problem(texts, "missing_section", { name, order }));
}

/**
 * @param {readonly Section[]} sections
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _outOfOrder(sections, texts) {
  const known = texts.contract_sections;
  const ranks = new Map(known.map((name, index) => [name.toLowerCase(), index]));
  const seen = sections
    .filter((section) => section.lines.length > 0 && ranks.has(section.name.toLowerCase()))
    .map((section) => /** @type {number} */ (ranks.get(section.name.toLowerCase())));
  const ordered = seen.every((rank, index) => index === 0 || seen[index - 1] <= rank);
  return ordered ? [] : [_problem(texts, "section_order", { order: known.join(", ") })];
}

/**
 * The headings the contract does not know, in file order, each once.
 * @param {readonly Section[]} sections
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _unknown(sections, texts) {
  const known = new Set(texts.contract_sections.map((name) => name.toLowerCase()));
  /** @type {Map<string, string>} */
  const found = new Map();
  for (const section of sections) {
    if (!known.has(section.name.toLowerCase()) && !found.has(section.name.toLowerCase())) {
      found.set(section.name.toLowerCase(), section.name);
    }
  }
  return [...found.values()];
}

/**
 * @param {string} item
 * @param {string} root
 * @param {ContractTexts} texts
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
 * @param {ContractTexts} texts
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
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _gateProblems(item, texts) {
  return !item.startsWith("`") || ARROW.test(item) ? [] : [_problem(texts, "gate_expected", { gate: item })];
}

/**
 * One problem for each requirement id in Done when that the linked specification does not hold.
 * @param {readonly string[]} items
 * @param {Spec} spec
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _requirementProblems(items, spec, texts) {
  const pattern = new RegExp(texts.requirement_id, "gu");
  const requirements = new Set(spec.requirements.map((requirement) => requirement.number));
  const scenarios = new Set(spec.scenarios.map((scenario) => `${scenario.requirement}.${scenario.number}`));
  /** @type {Map<string, boolean>} */
  const named = new Map();
  for (const item of items) {
    for (const match of item.replace(CODE_SPAN, "").matchAll(pattern)) {
      const held =
        match[2] === undefined
          ? requirements.has(Number.parseInt(match[1], 10))
          : scenarios.has(`${Number.parseInt(match[1], 10)}.${Number.parseInt(match[2], 10)}`);
      if (!named.has(match[0])) {
        named.set(match[0], held);
      }
    }
  }
  return [...named]
    .filter(([, held]) => !held)
    .map(([id]) => _problem(texts, "requirement_unresolved", { id, spec: spec.path }));
}

/**
 * @param {Map<string, readonly string[]>} present
 * @param {readonly Section[]} sections
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _portableProblems(present, sections, texts) {
  const patterns = texts.unportable_references.map((pattern) => new RegExp(pattern, "u"));
  /** @type {string[]} */
  const problems = [];
  /** @type {Set<string>} */
  const seen = new Set();
  for (const section of sections) {
    if (!present.has(section.name.toLowerCase())) {
      continue;
    }
    for (const line of section.lines) {
      for (const token of line.match(REFERENCE_TOKEN) ?? []) {
        const reference = _trim(token, texts.reference_trim);
        const key = `${section.name}\u0000${reference}`;
        if (reference && !seen.has(key) && !URL_START.test(reference) && patterns.some((p) => p.test(reference))) {
          seen.add(key);
          problems.push(_problem(texts, "unportable", { section: section.name, reference }));
        }
      }
    }
  }
  return problems;
}

/**
 * `token.strip(chars)` for an explicit character set.
 * @param {string} token
 * @param {string} chars
 * @returns {string}
 */
function _trim(token, chars) {
  let start = 0;
  let end = token.length;
  while (start < end && chars.includes(token[start])) {
    start += 1;
  }
  while (end > start && chars.includes(token[end - 1])) {
    end -= 1;
  }
  return token.slice(start, end);
}

/**
 * The items of the section `name`, none when it is absent or says it holds none.
 * @param {Map<string, readonly string[]>} present
 * @param {string} name
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _itemsOf(present, name, texts) {
  const items = sectionItems(present.get(name.toLowerCase()) ?? []);
  return isNone(items, texts) ? [] : items;
}

/**
 * @param {Map<string, readonly string[]>} present
 * @param {CheckContext} context
 * @param {ContractTexts["modes"][string]} mode
 * @param {ContractTexts} texts
 * @returns {string[]}
 */
function _sectionProblems(present, context, mode, texts) {
  const names = texts.sections;
  /** @type {string[]} */
  const problems = [];
  const scope = present.get(names.scope.toLowerCase());
  if (mode.checkpoint && scope !== undefined && !CHECKPOINT_PATH.test(scope.join("\n"))) {
    problems.push(_problem(texts, "scope_checkpoint"));
  }
  /** @type {[string, (item: string) => string[]][]} */
  const checks = [
    [names.sources, (item) => _sourceProblems(item, context.root, texts)],
    [names.open, (item) => _openProblems(item, texts)],
    [names.done_when, (item) => _gateProblems(item, texts)],
  ];
  for (const [name, checkItem] of checks) {
    problems.push(..._itemsOf(present, name, texts).flatMap((item) => checkItem(item)));
  }
  const steps = present.get(names.do.toLowerCase());
  if (mode.numbered_steps && steps !== undefined && !steps.some((line) => NUMBERED.test(pyStrip(line)))) {
    problems.push(_problem(texts, "do_numbered"));
  }
  if (context.spec !== null) {
    problems.push(..._requirementProblems(_itemsOf(present, names.done_when, texts), context.spec, texts));
  }
  return problems;
}

/**
 * Check a description's sections against the contract in `mode`; return the headings the contract does not know.
 * `context.root` resolves the sources' paths; `context.spec`, when the task links one, resolves the requirement
 * ids in Done when.
 * @param {readonly Section[]} sections
 * @param {string} mode
 * @param {CheckContext} context
 * @param {ContractTexts} texts
 * @returns {string[]}
 * @throws {ContractError} one problem for each break
 */
export function check(sections, mode, context, texts) {
  if (!Object.hasOwn(texts.modes, mode)) {
    throw new ContractError([_problem(texts, "unknown_mode", { mode, modes: Object.keys(texts.modes).join(", ") })]);
  }
  const rules = texts.modes[mode];
  const present = presentSections(sections);
  const problems = [
    ..._missing(present, rules.required, texts),
    ..._outOfOrder(sections, texts),
    ..._sectionProblems(present, context, rules, texts),
  ];
  if (rules.portable) {
    problems.push(..._portableProblems(present, sections, texts));
  }
  if (problems.length > 0) {
    throw new ContractError(problems);
  }
  return _unknown(sections, texts);
}
