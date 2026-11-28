/**
 * The task record: one value type read from any tracker, its id, and the description's sections — the
 * JavaScript twin of `tools/tasks/task_model.py` (A94.1, ADR 0020 D01, ADR 0036/D01). The Python module is the
 * spec: the same parsing, the same errors. A description is the contract's `## ` sections; the optional lines
 * `Spec: <path>` and `Scale: <word>` ahead of the first section link the result specification and say which
 * stages the task takes. The texts are the shared `tools/task.json`, read once by `main`.
 */

import { fill, read } from "../../common/jsondata.mjs";
import { pyPath, pyStrip } from "../../common/pyvalue.mjs";
import { embeddedTreeRoot } from "../../akmon/_tree.mjs";

const ID = /^([A-Za-z][A-Za-z0-9_-]*):(\S+)$/u;
const SECTION_PREFIX = "## ";
const FIELD = /^([A-Za-z]+):\s*(\S.*)$/u;

/**
 * The keys of `tools/task.json` the modules of the tool read.
 * @typedef {object} TaskTexts
 * @property {string[]} statuses
 * @property {Record<string, string>} tracker_problems
 * @property {string} record_file
 * @property {string} backlog_file
 * @property {string} plan_file
 * @property {string} adapter_factory
 * @property {Record<string, string>} github
 * @property {Record<string, string>} errors
 * @property {Record<string, string>} output
 */

/** A task cannot be located, read or checked; the message is one line saying what failed and what fixes it. */
export class TaskError extends Error {
  /**
   * @param {string} message
   */
  constructor(message) {
    super(message);
    this.name = "TaskError";
  }
}

/**
 * A task id parsed into the resource it names and its key within that resource.
 * @typedef {object} TaskId
 * @property {string} resource
 * @property {string} key
 */

/**
 * One `## ` section of a description: its heading and its non-blank lines.
 * @typedef {object} Section
 * @property {string} name
 * @property {readonly string[]} lines
 */

/**
 * The task record (design §3.1); `events` and `decisions` are given their value types by A94.2 and A94.4.
 * @typedef {object} Task
 * @property {string} id
 * @property {string} title
 * @property {string} status
 * @property {readonly Section[]} description
 * @property {string} spec
 * @property {string} scale
 * @property {readonly unknown[]} events
 * @property {readonly unknown[]} decisions
 */

/**
 * A task record, its optional fields defaulted.
 * @param {{id: string, title: string, status: string, description: readonly Section[], spec?: string, scale?: string}} fields
 * @returns {Task}
 */
export function makeTask(fields) {
  return Object.freeze({ spec: "", scale: "", events: [], decisions: [], ...fields });
}

/**
 * The tool's texts (`task.json`), read on the call that needs them: the entry point's own.
 * @returns {TaskTexts}
 */
export function taskTexts() {
  return /** @type {TaskTexts} */ (read(pyPath(embeddedTreeRoot(), "tools", "task.json")));
}

/**
 * A `TaskError` from the stored message `errors.<code>`, its placeholders filled.
 * @param {TaskTexts} texts
 * @param {string} code
 * @param {Record<string, unknown>} [values]
 * @returns {TaskError}
 */
export function error(texts, code, values = {}) {
  const strings = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]));
  return new TaskError(fill(texts.errors[code], strings));
}

/**
 * `<resource>:<key>` as its two parts.
 * @param {string} text
 * @param {TaskTexts} texts
 * @returns {TaskId}
 * @throws {TaskError} the text is not of that shape
 */
export function parseId(text, texts) {
  const match = ID.exec(text);
  if (match === null) {
    throw error(texts, "bad_id", { id: text });
  }
  return { resource: match[1], key: match[2] };
}

/**
 * A task id written back as `<resource>:<key>`.
 * @param {TaskId} taskId
 * @returns {string}
 */
export function idText(taskId) {
  return `${taskId.resource}:${taskId.key}`;
}

/**
 * The `## ` sections of `text` in file order, each with its non-blank lines.
 * @param {string} text
 * @returns {Section[]}
 */
export function parseSections(text) {
  /** @type {{name: string, lines: string[]}[]} */
  const found = [];
  for (const line of text.replaceAll("\r\n", "\n").split("\n")) {
    if (line.startsWith(SECTION_PREFIX)) {
      found.push({ name: pyStrip(line.slice(SECTION_PREFIX.length)), lines: [] });
    } else if (found.length > 0 && pyStrip(line) !== "") {
      found[found.length - 1].lines.push(line.replace(/\s+$/u, ""));
    }
  }
  return found;
}

/**
 * The `Key: value` lines ahead of the first section, keys lower-cased; the first of a repeated key wins.
 * @param {string} text
 * @returns {Record<string, string>}
 */
export function preambleFields(text) {
  /** @type {Record<string, string>} */
  const fields = {};
  for (const line of text.replaceAll("\r\n", "\n").split("\n")) {
    if (line.startsWith(SECTION_PREFIX)) {
      break;
    }
    const match = FIELD.exec(pyStrip(line));
    if (match !== null && !Object.hasOwn(fields, match[1].toLowerCase())) {
      fields[match[1].toLowerCase()] = pyStrip(match[2]);
    }
  }
  return fields;
}
