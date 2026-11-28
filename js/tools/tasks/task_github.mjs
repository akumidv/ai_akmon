/**
 * The GitHub adapter: an issue of the declared repository, read through the REST API into a task record — the
 * JavaScript twin of `tools/tasks/task_github.py` (A94.1, ADR 0020 D01, ADR 0036/D06, specification R4). The
 * Python module is the spec; its docstring carries the contract. The client is the standard `fetch`; the
 * credential is the variable `token_env` names, read by the entry point and handed down in the context.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`): `fetch` is asynchronous, so `GithubAdapter.read` returns a
 * promise, and a transport failure is worded by `fetch`'s own reason where `urllib` words its own.
 */

import { error, makeTask, parseSections, preambleFields, TaskError } from "./task_model.mjs";
import { tokenOf } from "./task_registry.mjs";

const KEY = /^[0-9]+$/u;
const UNAUTHORIZED = [401, 403];
const NOT_FOUND = 404;

/**
 * `fetch(url, headers)` resolves to the parsed JSON the URL answers, or rejects with a `TaskError`.
 * @typedef {(url: string, headers: Readonly<Record<string, string>>) => Promise<unknown>} Fetch
 */

/**
 * The declared repository: where its issues are read and what the declaration says about labels.
 * @typedef {object} Repository
 * @property {string} url
 * @property {string} api
 * @property {string} tokenEnv
 * @property {string} blockedLabel
 * @property {string} deferredLabel
 */

/** The host answered an HTTP error; `status` is its code, so the adapter can say what it means. */
export class HttpFailure extends TaskError {
  /**
   * @param {string} message
   * @param {number} status
   */
  constructor(message, status) {
    super(message);
    this.name = "HttpFailure";
    this.status = status;
  }
}

/**
 * @param {string} url
 * @returns {URL | null}
 */
function _parsedUrl(url) {
  try {
    return new URL(url);
  } catch {
    return null;
  }
}

/**
 * The repository `resource` declares.
 * @param {import("./task_registry.mjs").Resource} resource
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {Repository}
 * @throws {TaskError} the url is not `https://<host>/<owner>/<repository>`
 */
export function repositoryOf(resource, texts) {
  const github = texts.github;
  const parts = _parsedUrl(resource.url);
  const segments = parts === null ? [] : parts.pathname.split("/").filter((segment) => segment !== "");
  if (parts === null || parts.protocol !== "https:" || parts.host === "" || segments.length !== 2) {
    throw error(texts, "bad_github_url", { resource: resource.name, url: resource.url });
  }
  const host = parts.host;
  const base = host === github.default_host ? `https://${github.api_host}` : `https://${host}/api/v3`;
  const owner = segments[0];
  const name = segments[1].replace(/\.git$/u, "");
  return {
    url: `https://${host}/${owner}/${name}`,
    api: `${base}/repos/${owner}/${name}`,
    tokenEnv: resource.token_env,
    blockedLabel: resource.options[github.blocked_label_key] ?? github.blocked_label_default,
    deferredLabel: resource.options[github.deferred_label_key] ?? github.deferred_label_default,
  };
}

/**
 * Read `url` with `fetch` and parse its JSON answer.
 * @param {string} url
 * @param {Readonly<Record<string, string>>} headers
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {Promise<unknown>}
 * @throws {TaskError} the host cannot be reached, or answers an HTTP error; each is one line
 */
export async function fetchJson(url, headers, texts) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), Number(texts.github.timeout_seconds) * 1000);
  try {
    const response = await fetch(url, { headers: { ...headers }, signal: controller.signal });
    if (!response.ok) {
      throw new HttpFailure(
        error(texts, "github_http", { status: response.status, api: url }).message,
        response.status,
      );
    }
    return await response.json();
  } catch (exc) {
    if (exc instanceof TaskError) {
      throw exc;
    }
    const reason = exc instanceof Error ? exc.message : String(exc);
    throw error(texts, "github_unreachable", { api: url, reason });
  } finally {
    clearTimeout(timer);
  }
}

/**
 * @param {Record<string, unknown>} issue
 * @param {Repository} repository
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {string}
 */
function _statusOf(issue, repository, texts) {
  if (issue.state === texts.github.closed_state) {
    return "done";
  }
  const labels = new Set(
    (Array.isArray(issue.labels) ? issue.labels : []).map((label) =>
      typeof label === "object" && label !== null ? label.name : label,
    ),
  );
  if (repository.blockedLabel && labels.has(repository.blockedLabel)) {
    return "blocked";
  }
  if (repository.deferredLabel && labels.has(repository.deferredLabel)) {
    return "deferred";
  }
  return "active";
}

/**
 * The task record of a GitHub issue as the API answered it.
 * @param {unknown} issue
 * @param {string} key
 * @param {Repository} repository
 * @param {import("./task_model.mjs").TaskTexts} texts
 * @returns {import("./task_model.mjs").Task}
 * @throws {TaskError} the answer is not an issue: it has no title or state of the shapes GitHub documents
 */
export function issueTask(issue, key, repository, texts) {
  if (
    typeof issue !== "object" ||
    issue === null ||
    Array.isArray(issue) ||
    typeof (/** @type {Record<string, unknown>} */ (issue).title) !== "string" ||
    typeof (/** @type {Record<string, unknown>} */ (issue).state) !== "string"
  ) {
    throw error(texts, "github_bad_response", { key, problem: texts.github.bad_response_problem });
  }
  const fields = /** @type {Record<string, unknown>} */ (issue);
  const body = typeof fields.body === "string" && fields.body !== "" ? fields.body : "";
  const preamble = preambleFields(body);
  return makeTask({
    id: `github:${key}`,
    title: /** @type {string} */ (fields.title),
    status: _statusOf(fields, repository, texts),
    description: parseSections(body),
    spec: preamble.spec ?? "",
    scale: preamble.scale ?? "",
  });
}

/** Reads an issue of one repository; its descriptions are checked in `portable` mode. */
export class GithubAdapter {
  /**
   * @param {Repository} repository
   * @param {string} token
   * @param {Fetch} fetchIssue
   * @param {import("./task_model.mjs").TaskTexts} texts
   */
  constructor(repository, token, fetchIssue, texts) {
    this.mode = "portable";
    this._repository = repository;
    this._token = token;
    this._fetch = fetchIssue;
    this._texts = texts;
  }

  /**
   * The record of issue `key`.
   * @param {string} key
   * @returns {Promise<import("./task_model.mjs").Task>}
   * @throws {TaskError} the key is not an issue number, the issue does not exist or the token cannot read it, or
   *   the answer is not an issue
   */
  async read(key) {
    const texts = this._texts;
    if (!KEY.test(key)) {
      throw error(texts, "bad_issue_key", { key });
    }
    const headers = {
      Authorization: `Bearer ${this._token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": texts.github.api_version,
      "User-Agent": texts.github.user_agent,
    };
    /** @type {unknown} */
    let issue;
    try {
      issue = await this._fetch(`${this._repository.api}/issues/${key}`, headers);
    } catch (exc) {
      throw exc instanceof HttpFailure ? this._httpError(exc, key) : exc;
    }
    return issueTask(issue, key, this._repository, texts);
  }

  /**
   * The failure as the one line the status calls for: not found, refused, or another status.
   * @param {HttpFailure} failure
   * @param {string} key
   * @returns {TaskError}
   */
  _httpError(failure, key) {
    const values = { key, url: this._repository.url, variable: this._repository.tokenEnv };
    if (failure.status === NOT_FOUND) {
      return error(this._texts, "github_not_found", values);
    }
    if (UNAUTHORIZED.includes(failure.status)) {
      return error(this._texts, "github_refused", { status: failure.status, ...values });
    }
    return error(this._texts, "github_failed", { status: failure.status, ...values });
  }
}

/**
 * The factory the registry holds for kind `github`: the repository from the url, the credential from the context.
 * @param {import("./task_registry.mjs").Resource} resource
 * @param {import("./task_registry.mjs").Context} context
 * @returns {GithubAdapter}
 * @throws {TaskError} the url is malformed, or the variable `token_env` names is not set (naming it)
 */
export function createAdapter(resource, context) {
  const repository = repositoryOf(resource, context.texts);
  const token = tokenOf(resource, context);
  return new GithubAdapter(repository, token, (url, headers) => fetchJson(url, headers, context.texts), context.texts);
}
