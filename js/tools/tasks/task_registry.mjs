/**
 * Tracker resources and the registry of their adapters — the JavaScript twin of `tools/tasks/task_registry.py`
 * (A94.1, ADR 0020 D01, ADR 0036/D02, D06). The Python module is the spec; its docstring carries the contract.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - an adapter is read asynchronously: `adapter.read(key)` and `Registry.adapterFor` return promises, because
 *   the standard `fetch` and a dynamic `import()` are asynchronous;
 * - a declaration names an outside adapter by a module specifier, not a Python dotted name: a path starting
 *   with `.` or `/` is resolved from the project root, anything else is imported as a package name. The module
 *   exposes the same factory, `create_adapter(resource, context)`.
 */

import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

import { error, idText } from "./task_model.mjs";

export const LOCAL = "local";

/**
 * One declared tracker: its name in a task id, its kind, and what the kind's adapter reads.
 * @typedef {object} Resource
 * @property {string} name
 * @property {string} kind
 * @property {string} url
 * @property {string} token_env
 * @property {string} adapter
 * @property {Readonly<Record<string, string>>} options
 */

/**
 * What an adapter is built from: the project root, the environment and the texts, all read by the entry point.
 * @typedef {object} Context
 * @property {string} root
 * @property {Readonly<Record<string, string | undefined>>} environment
 * @property {import("./task_model.mjs").TaskTexts} texts
 */

/**
 * What the task logic asks of a tracker: the contract mode of its descriptions and the read of one task.
 * @typedef {object} Adapter
 * @property {string} mode
 * @property {(key: string) => Promise<import("./task_model.mjs").Task>} read
 */

/** @typedef {(resource: Resource, context: Context) => Adapter} Factory */

/**
 * A resource, its optional fields defaulted.
 * @param {{name: string, kind: string, url?: string, token_env?: string, adapter?: string, options?: Record<string, string>}} fields
 * @returns {Resource}
 */
export function makeResource(fields) {
  return Object.freeze({ url: "", token_env: "", adapter: "", options: {}, ...fields });
}

/**
 * @param {unknown} table
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {string}
 */
function _tableProblem(table, texts) {
  if (typeof table !== "object" || table === null || Array.isArray(table)) {
    return texts.tracker_problems.not_table;
  }
  const entries = /** @type {Record<string, unknown>} */ (table);
  if (typeof entries.kind !== "string" || entries.kind === "") {
    return texts.tracker_problems.no_kind;
  }
  if (Object.values(entries).some((value) => typeof value !== "string")) {
    return texts.tracker_problems.not_strings;
  }
  return "";
}

/**
 * The resources the record's `[trackers.<name>]` sections declare, by name.
 * @param {Record<string, unknown>} record
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {Map<string, Resource>}
 * @throws {import("./task_model.mjs").TaskError} a section is not a table of strings with a `kind`
 */
export function resourcesOf(record, texts) {
  const declared = record.trackers;
  /** @type {Map<string, Resource>} */
  const resources = new Map();
  if (typeof declared !== "object" || declared === null || Array.isArray(declared)) {
    return resources;
  }
  const known = new Set(["kind", "url", "token_env", "adapter"]);
  for (const [name, table] of Object.entries(declared)) {
    const problem = _tableProblem(table, texts);
    if (problem) {
      throw error(texts, "bad_tracker", { resource: name, record: texts.record_file, problem });
    }
    const entries = /** @type {Record<string, string>} */ (table);
    const options = Object.fromEntries(Object.entries(entries).filter(([key]) => !known.has(key)));
    resources.set(
      name,
      makeResource({
        name,
        kind: entries.kind,
        url: entries.url ?? "",
        token_env: entries.token_env ?? "",
        adapter: entries.adapter ?? "",
        options,
      }),
    );
  }
  return resources;
}

/**
 * The resource `taskId` names; `local` needs no declaration.
 * @param {import("./task_model.mjs").TaskId} taskId
 * @param {ReadonlyMap<string, Resource>} resources
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {Resource}
 * @throws {import("./task_model.mjs").TaskError} the resource is not declared, naming the section to add
 */
export function resourceOf(taskId, resources, texts) {
  const declared = resources.get(taskId.resource);
  if (declared !== undefined) {
    return declared;
  }
  if (taskId.resource === LOCAL) {
    return makeResource({ name: LOCAL, kind: LOCAL });
  }
  throw error(texts, "undeclared_resource", {
    id: idText(taskId),
    resource: taskId.resource,
    record: texts.record_file,
  });
}

/**
 * The credential the resource's `token_env` names, read from the context's environment.
 * @param {Resource} resource
 * @param {Context} context
 * @returns {string}
 * @throws {import("./task_model.mjs").TaskError} the declaration names no variable, or the variable is not set (one line naming it)
 */
export function tokenOf(resource, context) {
  if (!resource.token_env) {
    throw error(context.texts, "no_token_env", { resource: resource.name });
  }
  const token = context.environment[resource.token_env] ?? "";
  if (!token) {
    throw error(context.texts, "missing_token", { variable: resource.token_env, url: resource.url || resource.name });
  }
  return token;
}

/**
 * @param {Resource} resource
 * @param {Context} context
 * @returns {Promise<Factory>}
 */
async function _outsideFactory(resource, context) {
  const specifier = /^[./]/u.test(resource.adapter)
    ? pathToFileURL(resolve(context.root, resource.adapter)).href
    : resource.adapter;
  /** @type {Record<string, unknown>} */
  let module;
  try {
    module = await import(specifier);
  } catch (exc) {
    const reason = exc instanceof Error ? exc.message : String(exc);
    throw error(context.texts, "adapter_import", { resource: resource.name, module: resource.adapter, reason });
  }
  const factory = module[context.texts.adapter_factory];
  if (typeof factory !== "function") {
    throw error(context.texts, "adapter_factory", { resource: resource.name, module: resource.adapter });
  }
  return /** @type {Factory} */ (factory);
}

/** The adapters known by kind; the entry point fills it, an outside kind joins it from its declaration. */
export class Registry {
  constructor() {
    /** @type {Map<string, Factory>} */
    this._factories = new Map();
  }

  /**
   * Make `factory` the builder of the adapters of `kind`, replacing an earlier one.
   * @param {string} kind
   * @param {Factory} factory
   */
  register(kind, factory) {
    this._factories.set(kind, factory);
  }

  /**
   * The registered kinds, sorted.
   * @returns {string[]}
   */
  kinds() {
    return [...this._factories.keys()].sort();
  }

  /**
   * The adapter of `resource`, found by its kind. A kind akmon does not register is registered here from the
   * module the declaration names.
   * @param {Resource} resource
   * @param {Context} context
   * @returns {Promise<Adapter>}
   * @throws {import("./task_model.mjs").TaskError} the kind is unknown and the declaration names no module (naming the registered kinds
   *   and how to register one); the module cannot be imported or exposes no factory
   */
  async adapterFor(resource, context) {
    if (!this._factories.has(resource.kind)) {
      if (!resource.adapter) {
        throw error(context.texts, "unknown_kind", {
          resource: resource.name,
          kind: resource.kind,
          kinds: this.kinds().join(", "),
        });
      }
      this.register(resource.kind, await _outsideFactory(resource, context));
    }
    return /** @type {Factory} */ (this._factories.get(resource.kind))(resource, context);
  }
}

/**
 * The adapter that reads `taskId`: its resource resolved from the declarations, then its kind's adapter.
 * @param {import("./task_model.mjs").TaskId} taskId
 * @param {ReadonlyMap<string, Resource>} resources
 * @param {Registry} registry
 * @param {Context} context
 * @returns {Promise<Adapter>}
 */
export async function locate(taskId, resources, registry, context) {
  return registry.adapterFor(resourceOf(taskId, resources, context.texts), context);
}
