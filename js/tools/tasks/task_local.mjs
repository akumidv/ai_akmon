/**
 * The local adapter: a backlog row, its detail file and its ergon plan, read into one task record — the
 * JavaScript twin of `tools/tasks/task_local.py` (A94.1, ADR 0020 D01, design §4, specification R3). The Python
 * module is the spec; its docstring carries the contract. The adapter only reads.
 */

import fs from "node:fs";
import { dirname, relative, resolve } from "node:path";

import { aitnaRoot, ergonRoot } from "../../common/project_root.mjs";
import { isDir, isFile, pyPath, pyStrip, readText } from "../../common/pyvalue.mjs";
import { codePointCompare } from "../../common/sort.mjs";
import { error, makeTask, parseSections, preambleFields } from "./task_model.mjs";
import { LOCAL } from "./task_registry.mjs";

const FIELD_SEPARATOR = "·";
const LINK = /\[[^\]]*\]\(([^)\s]+)\)/gu;
const ID_SUFFIX = /\[[^\]]*\]$/u;
const FENCE = "---";

/**
 * @param {string} path
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {string}
 */
function _read(path, texts) {
  try {
    return readText(path);
  } catch (exc) {
    const failure = /** @type {{code?: string, message: string}} */ (exc);
    throw error(texts, "unreadable", {
      path,
      reason: failure.code === "ENOENT" ? "No such file or directory" : failure.message,
    });
  }
}

/**
 * The `·`-separated fields of the top-level entry whose id is `key`, with the entry's own line first.
 * @param {string} backlog
 * @param {string} key
 * @returns {string[] | null}
 */
function _rowOf(backlog, key) {
  for (const line of backlog.split("\n")) {
    if (!line.startsWith("- ")) {
      continue;
    }
    const fields = line
      .slice(2)
      .split(FIELD_SEPARATOR)
      .map((field) => pyStrip(field));
    if (pyStrip(fields[0].replace(ID_SUFFIX, "")) === key) {
      return [line, ...fields];
    }
  }
  return null;
}

/**
 * The file the row's last relative link points to, resolved from the backlog's folder.
 * @param {string} line
 * @param {string} backlog
 * @returns {string | null}
 */
function _detailPath(line, backlog) {
  const targets = [...line.matchAll(LINK)].map((match) => match[1].split("#", 1)[0]);
  const local = targets.filter((target) => target && !target.includes("://"));
  return local.length > 0 ? resolve(dirname(backlog), local[local.length - 1]) : null;
}

/**
 * The front matter of the ergon plan of task `key` as `key: value` fields, empty when it has none.
 * @param {string} root
 * @param {string} key
 * @returns {Record<string, string>}
 */
function _planFields(root, key) {
  const ergons = ergonRoot(root);
  const names = isDir(ergons) ? fs.readdirSync(ergons).filter((name) => name.startsWith(`${key}-`)) : [];
  const plans = names
    .map((name) => pyPath(ergons, name, "PLAN.md"))
    .filter((path) => isFile(path))
    .sort(codePointCompare);
  if (plans.length === 0) {
    return {};
  }
  const lines = readText(plans[0]).split("\n");
  const close = lines.indexOf(FENCE, 1);
  if (lines[0] !== FENCE || close < 0) {
    return {};
  }
  return preambleFields(lines.slice(1, close).join("\n"));
}

/**
 * The detail file's sections, with the row's goal as Goal unless the file has a Goal of its own.
 * @param {string} detailText
 * @param {string} goal
 * @returns {import("./task_model.mjs").Section[]}
 */
function _description(detailText, goal) {
  const sections = parseSections(detailText);
  if (sections.some((section) => section.name.toLowerCase() === "goal" && section.lines.length > 0)) {
    return sections;
  }
  return goal ? [{ name: "Goal", lines: [goal] }, ...sections] : sections;
}

/** Reads a task from the project's own backlog; its descriptions are checked in `task` mode. */
export class LocalAdapter {
  /**
   * @param {import("./task_registry.mjs").Context} context
   */
  constructor(context) {
    this.mode = "task";
    this._context = context;
  }

  /**
   * The record of backlog task `key`.
   * @param {string} key
   * @returns {Promise<import("./task_model.mjs").Task>}
   * @throws {import("./task_model.mjs").TaskError} there is no backlog file or no row for the id (naming the id and
   *   the file), the row's status is not one of the backlog's words, or a linked detail file cannot be read
   */
  async read(key) {
    const { root, texts } = this._context;
    const backlog = pyPath(aitnaRoot(root), texts.backlog_file);
    const shown = relative(root, backlog).split("\\").join("/");
    if (!isFile(backlog)) {
      throw error(texts, "no_backlog", { path: shown });
    }
    const taskId = `${LOCAL}:${key}`;
    const row = _rowOf(_read(backlog, texts), key);
    if (row === null) {
      throw error(texts, "unknown_id", { id: taskId, path: shown });
    }
    const [line, , title, rawStatus, goal] = [...row, "", "", ""];
    const status = rawStatus.split(" ", 1)[0].toLowerCase();
    if (!texts.statuses.includes(status)) {
      throw error(texts, "bad_status", { id: taskId, status, path: shown, statuses: texts.statuses.join(", ") });
    }
    const detail = _detailPath(line, backlog);
    const detailText = detail === null ? "" : _read(detail, texts);
    const fields = { ..._planFields(root, key), ...preambleFields(detailText) };
    return makeTask({
      id: taskId,
      title,
      status,
      description: _description(detailText, goal),
      spec: fields.spec ?? "",
      scale: fields.scale ?? "",
    });
  }
}

/**
 * The factory the registry holds for kind `local`: the backlog needs no declaration, url or credential.
 * @param {import("./task_registry.mjs").Resource} _resource
 * @param {import("./task_registry.mjs").Context} context
 * @returns {LocalAdapter}
 */
export function createAdapter(_resource, context) {
  return new LocalAdapter(context);
}
