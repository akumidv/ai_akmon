/**
 * The session digest: what a recorded session spent in attention, wall time and tokens — the
 * JavaScript twin of `common/session_digest.py` (A91.2, ADR 0020 D01). The Python module is the
 * spec: the same counts, the same names, the same row text.
 *
 * It reads one recorded session — a Claude Code transcript with its subagent transcripts, or a
 * Codex rollout — and counts compactions, owner interrupts, owner messages (and, by a heuristic
 * classifier, those that relay a prompt or ask for status), test runs with their wall time, `git
 * stash` and revert commands, and delegate calls with model, duration, nested waits, tokens, the
 * cost at the tier's price and the delegate's starting context. {@link measurementRows} turns a
 * set of digests into `meta/MEASUREMENTS.md` rows that carry the command and the roots that
 * reproduce them.
 *
 * The patterns, the classifier's substrings, the price table and the row texts are
 * `common/session_digest.json`'s. Counting takes already-read lines; only {@link digestSession}
 * touches the filesystem. Twin notes: a Python `str.splitlines()` splits on more than `\n`, and
 * {@link splitLines} is that split; a text's length counts code points, as Python's does; the
 * integer rounding is spelled as the Python spells it.
 */

import fs from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { fill, read } from "./jsondata.mjs";
import { codePointCompare } from "./sort.mjs";
import { CLAUDE, CODEX } from "./transcripts.mjs";

const _TOKENS_PER_MILLION = 1_000_000;
const _MILLIS_PER_SECOND = 1000;
const _CENTS = 100;
const _ID_TAG = /<tool-use-id>([^<]*)<\/tool-use-id>/;
const _TOKENS_TAG = /<subagent_tokens>([0-9]+)<\/subagent_tokens>/;
const _DURATION_TAG = /<duration_ms>([0-9]+)<\/duration_ms>/;
const _CODEX_COMMAND = /cmd\s*:\s*("(?:[^"\\]|\\.)*")/g;
const _DIGITS = /[0-9]+/g;
// oxlint-disable-next-line no-control-regex -- the control characters are the line breaks Python's splitlines() knows
const _LINE_BREAK = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;
const _NOTIFICATION = "<task-notification>";
const _CACHE_SPLIT = ["ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens"];

/**
 * The price of one model, in USD per million tokens. `cache_write` is the 5-minute cache write,
 * `cache_write_1h` the 1-hour one; `long_prompt` is the tier of a request whose prompt (input, cache
 * read and cache write tokens) exceeds `long_prompt_above` tokens, absent for a model with one price at
 * every length.
 * @typedef {object} Price
 * @property {number} input
 * @property {number} output
 * @property {number} cache_read
 * @property {number} cache_write
 * @property {number} cache_write_1h
 * @property {number} [long_prompt_above]
 * @property {Price} [long_prompt]
 */

/**
 * Everything the counting reads from `session_digest.json`, patterns compiled.
 * @typedef {object} Rules
 * @property {RegExp} segmentSplit
 * @property {RegExp[]} test
 * @property {RegExp[]} stash
 * @property {RegExp[]} revert
 * @property {RegExp[]} waitCommand
 * @property {{skipPrefixes: string[], interruptPrefix: string, relayMarkers: string[], statusMarkers: string[], statusMaxChars: number}} owner
 * @property {{compactionSubtype: string, shellTools: string[], delegateTools: string[], waitTools: string[], notificationRecord: string}} claude
 * @property {{shellFunctions: string[], scriptTools: string[], delegateFunctions: string[], ownerSkipPrefixes: string[], interruptReason: string}} codex
 * @property {Record<string, Price>} prices
 * @property {Record<string, string>} texts
 */

/**
 * One delegate call. A figure the harness did not record, or that was not finished, is `0`;
 * `priced` says the model has a row in the price table and a transcript gave its usage.
 * @typedef {object} DelegateCall
 * @property {string} subagent
 * @property {string} model
 * @property {boolean} finished
 * @property {number} durationMs
 * @property {number} tokens
 * @property {number} nestedWaits
 * @property {number} startContext
 * @property {number} costUsd
 * @property {boolean} priced
 */

/**
 * What one recorded session counted to; `testTimed` is how many test runs had a wall time.
 * @typedef {object} SessionDigest
 * @property {string} kind
 * @property {string} sessionId
 * @property {string} version
 * @property {number} compactions
 * @property {number} interrupts
 * @property {number} ownerMessages
 * @property {number} relayed
 * @property {number} statusAsks
 * @property {number} testRuns
 * @property {number} testTimed
 * @property {number} testWallMs
 * @property {number} testLongestMs
 * @property {number} stashCommands
 * @property {number} revertCommands
 * @property {DelegateCall[]} delegates
 */

/**
 * What lets a reader take the same rows again: the command, the roots it read, and the time bound.
 * @typedef {object} Reproduction
 * @property {string} command
 * @property {string} roots
 * @property {string | null} since
 */

/**
 * @typedef {Record<string, unknown>} JsonObject
 */

/**
 * @param {string[]} texts
 * @returns {RegExp[]}
 */
function _patterns(texts) {
  return texts.map((text) => new RegExp(text));
}

/**
 * The digest's data file beside the Python module, compiled.
 * @returns {Rules}
 */
export function readRules() {
  const here = dirname(fileURLToPath(import.meta.url));
  const data = /** @type {any} */ (read(join(here, "..", "..", "common", "session_digest.json")));
  const { patterns, owner, claude, codex } = data;
  return {
    segmentSplit: new RegExp(data.segment_split),
    test: _patterns(patterns.test),
    stash: _patterns(patterns.stash),
    revert: _patterns(patterns.revert),
    waitCommand: _patterns(patterns.wait_command),
    owner: {
      skipPrefixes: owner.skip_prefixes,
      interruptPrefix: owner.interrupt_prefix,
      relayMarkers: owner.relay_markers,
      statusMarkers: owner.status_markers,
      statusMaxChars: owner.status_max_chars,
    },
    claude: {
      compactionSubtype: claude.compaction_subtype,
      shellTools: claude.shell_tools,
      delegateTools: claude.delegate_tools,
      waitTools: claude.wait_tools,
      notificationRecord: claude.notification_record,
    },
    codex: {
      shellFunctions: codex.shell_functions,
      scriptTools: codex.script_tools,
      delegateFunctions: codex.delegate_functions,
      ownerSkipPrefixes: codex.owner_skip_prefixes,
      interruptReason: codex.interrupt_reason,
    },
    prices: data.prices.models,
    texts: data.rows,
  };
}

/**
 * Python's `str.splitlines()`.
 * @param {string} text
 * @returns {string[]}
 */
export function splitLines(text) {
  const lines = text.split(_LINE_BREAK);
  if (lines.at(-1) === "") {
    lines.pop();
  }
  return lines;
}

/**
 * @param {unknown} value
 * @returns {value is JsonObject}
 */
function _isObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * The lines that are JSON objects; blank, unparseable and non-object lines are passed over.
 * @param {Iterable<string>} lines
 * @returns {Generator<JsonObject>}
 */
function* _jsonRecords(lines) {
  for (const raw of lines) {
    const line = raw.trim();
    if (line === "") {
      continue;
    }
    let record;
    try {
      record = JSON.parse(line);
    } catch {
      continue;
    }
    if (_isObject(record)) {
      yield record;
    }
  }
}

/**
 * The epoch milliseconds of an ISO `stamp` the harness wrote, `null` when it is not one.
 * @param {unknown} stamp
 * @returns {number | null}
 */
function _millis(stamp) {
  if (typeof stamp !== "string" || !/(Z|[+-][0-9]{2}:[0-9]{2})$/.test(stamp)) {
    return null;
  }
  const moment = Date.parse(stamp);
  return Number.isNaN(moment) ? null : Math.round(moment);
}

/**
 * The content items of a record's `message` that are objects; a string content has none.
 * @param {JsonObject} record
 * @returns {JsonObject[]}
 */
function _items(record) {
  const message = record.message;
  const content = _isObject(message) ? message.content : null;
  return Array.isArray(content) ? content.filter(_isObject) : [];
}

/**
 * The value as Python's `str()` writes it for the shapes the transcripts hold.
 * @param {unknown} value
 * @returns {string}
 */
function _str(value) {
  return value === null || value === undefined ? "None" : String(value);
}

/**
 * Whether any segment of `command` (split at `&&`, `||`, `;`, `|`, newline) starts as a pattern says.
 * @param {RegExp[]} patterns
 * @param {string} command
 * @param {Rules} rules
 * @returns {boolean}
 */
function _matches(patterns, command, rules) {
  return command
    .split(rules.segmentSplit)
    .map((segment) => segment.trim())
    .some((segment) => patterns.some((pattern) => pattern.test(segment)));
}

/**
 * The price row of the longest declared model prefix of `model`; `null` for a model not declared.
 * @param {string} model
 * @param {Rules} rules
 * @returns {Price | null}
 */
function _priceOf(model, rules) {
  const named = Object.keys(rules.prices).filter((name) => model.startsWith(name));
  if (named.length === 0) {
    return null;
  }
  return rules.prices[named.reduce((best, name) => (name.length > best.length ? name : best))];
}

/**
 * @param {unknown} value
 * @returns {number}
 */
function _tokens(value) {
  return Number.isInteger(value) ? /** @type {number} */ (value) : 0;
}

/**
 * What `usage` (a message's `usage` object) cost at `price`, one request priced on its own. A cache
 * write is priced by the `usage.cache_creation` split into 5-minute and 1-hour tokens; a usage without
 * the split prices `cache_creation_input_tokens` at the 5-minute rate.
 * @param {JsonObject} usage
 * @param {Price} price
 * @returns {number}
 */
function _costUsd(usage, price) {
  const creation = usage.cache_creation;
  let write5m = _tokens(usage.cache_creation_input_tokens);
  let write1h = 0;
  if (_isObject(creation) && _CACHE_SPLIT.some((key) => Number.isInteger(creation[key]))) {
    write5m = _tokens(creation[_CACHE_SPLIT[0]]);
    write1h = _tokens(creation[_CACHE_SPLIT[1]]);
  }
  const prompt = _tokens(usage.input_tokens) + _tokens(usage.cache_read_input_tokens) + write5m + write1h;
  const tier = price.long_prompt && prompt > (price.long_prompt_above ?? 0) ? price.long_prompt : price;
  const scaled =
    _tokens(usage.input_tokens) * tier.input +
    _tokens(usage.output_tokens) * tier.output +
    _tokens(usage.cache_read_input_tokens) * tier.cache_read +
    write5m * tier.cache_write +
    write1h * tier.cache_write_1h;
  return scaled / _TOKENS_PER_MILLION;
}

/**
 * @param {JsonObject | null} usage
 * @returns {number}
 */
function _contextTokens(usage) {
  if (usage === null) {
    return 0;
  }
  return (
    _tokens(usage.input_tokens) + _tokens(usage.cache_read_input_tokens) + _tokens(usage.cache_creation_input_tokens)
  );
}

/**
 * Whether a content item is a tool call that waits: a wait tool, or a shell `sleep`/`until`/`while`.
 * @param {JsonObject} item
 * @param {Rules} rules
 * @returns {boolean}
 */
function _isWait(item, rules) {
  if (item.type !== "tool_use") {
    return false;
  }
  const name = /** @type {string} */ (item.name);
  if (rules.claude.waitTools.includes(name)) {
    return true;
  }
  const command = _isObject(item.input) ? item.input.command : null;
  return (
    rules.claude.shellTools.includes(name) && typeof command === "string" && _matches(rules.waitCommand, command, rules)
  );
}

/**
 * What the assistant records of a subagent transcript hold: the first usage and its model, each message's
 * last usage by message id, and the number of waits.
 * @param {Iterable<string>} lines
 * @param {Rules} rules
 * @returns {{first: JsonObject | null, firstModel: string, usageByMessage: Map<string, [string, JsonObject]>, waits: number}}
 */
function _scanSubagent(lines, rules) {
  /** @type {Map<string, [string, JsonObject]>} */
  const usageByMessage = new Map();
  /** @type {JsonObject | null} */
  let first = null;
  let firstModel = "-";
  let waits = 0;
  for (const record of _jsonRecords(lines)) {
    const message = _isObject(record.message) ? record.message : null;
    if (record.type !== "assistant" || message === null) {
      continue;
    }
    const model = typeof message.model === "string" ? message.model : "-";
    if (_isObject(message.usage)) {
      first ??= message.usage;
      firstModel = first === message.usage ? model : firstModel;
      usageByMessage.set(_str(message.id || record.uuid), [model, message.usage]);
    }
    waits += _items(record).filter((item) => _isWait(item, rules)).length;
  }
  return { first, firstModel, usageByMessage, waits };
}

/**
 * The model, starting context, cost and nested waits of one subagent transcript. The starting
 * context is the first assistant message's input, cache read and cache creation tokens; a message
 * the harness wrote as several records (one per content block) counts once, by its last usage.
 * @param {Iterable<string>} lines
 * @param {Rules} rules
 * @returns {{model: string, startContext: number, costUsd: number, priced: boolean, nestedWaits: number}}
 */
function _subagentFacts(lines, rules) {
  const { first, firstModel, usageByMessage, waits } = _scanSubagent(lines, rules);
  let cost = 0;
  let priced = usageByMessage.size > 0;
  for (const [model, usage] of usageByMessage.values()) {
    const price = _priceOf(model, rules);
    priced = priced && price !== null;
    cost += price === null ? 0 : _costUsd(usage, price);
  }
  return {
    model: firstModel,
    startContext: _contextTokens(first),
    costUsd: priced ? cost : 0,
    priced,
    nestedWaits: waits,
  };
}

/**
 * `[relays a prompt, asks for status]` as 0 or 1 each — a substring heuristic, never a measure of intent.
 * @param {string} text
 * @param {Rules["owner"]} owner
 * @returns {[number, number]}
 */
function _classify(text, owner) {
  const lowered = text.toLowerCase();
  const relays = owner.relayMarkers.some((marker) => lowered.includes(marker));
  const asks =
    !relays &&
    [...text].length <= owner.statusMaxChars &&
    owner.statusMarkers.some((marker) => lowered.includes(marker));
  return [relays ? 1 : 0, asks ? 1 : 0];
}

/**
 * @param {string} text
 * @param {string[]} prefixes
 * @returns {boolean}
 */
function _startsWithAny(text, prefixes) {
  return prefixes.some((prefix) => text.startsWith(prefix));
}

/** A delegate call as the main transcript shows it, completed as its facts arrive. */
class Launch {
  /**
   * @param {string} subagent
   * @param {string} model
   */
  constructor(subagent, model) {
    this.subagent = subagent;
    this.model = model;
    this.agentId = "";
    this.finished = false;
    this.durationMs = 0;
    this.tokens = 0;
  }

  /**
   * Take what a launch's tool result carries: the agent, the resolved model, and — for a foreground
   * call that completed — its duration and tokens.
   * @param {JsonObject} result
   */
  complete(result) {
    this.agentId = result.agentId ? _str(result.agentId) : "";
    this.model = typeof result.resolvedModel === "string" ? result.resolvedModel : this.model;
    const duration = result.totalDurationMs;
    const tokens = result.totalTokens;
    if (result.status === "completed" && Number.isInteger(duration) && Number.isInteger(tokens)) {
      this.finished = true;
      this.durationMs = /** @type {number} */ (duration);
      this.tokens = /** @type {number} */ (tokens);
    }
  }
}

/** One pass over a Claude Code transcript's records. */
class ClaudeScan {
  /**
   * @param {Rules} rules
   * @param {(agentId: string) => string[]} subagentLines an agent's lines, `[]` if it has none
   */
  constructor(rules, subagentLines) {
    this.rules = rules;
    this.subagentLines = subagentLines;
    this.version = "";
    this.compactions = 0;
    this.interrupts = 0;
    this.ownerMessages = 0;
    this.relayed = 0;
    this.statusAsks = 0;
    this.stash = 0;
    this.revert = 0;
    this.testRuns = 0;
    /** @type {number[]} */
    this.testDurations = [];
    /** @type {Map<string, number | null>} */
    this.pendingTests = new Map();
    /** @type {Map<string, Launch>} */
    this.launches = new Map();
  }

  /**
   * Count one record.
   * @param {JsonObject} record
   */
  feed(record) {
    const stamp = _millis(record.timestamp);
    if (!this.version && typeof record.version === "string") {
      this.version = record.version;
    }
    const kind = record.type;
    if (kind === "system" && record.subtype === this.rules.claude.compactionSubtype) {
      this.compactions += 1;
    } else if (kind === this.rules.claude.notificationRecord) {
      this._notification(record.content);
    } else if (kind === "assistant") {
      for (const item of _items(record)) {
        this._toolUse(item, stamp);
      }
    } else if (kind === "user" && !record.isSidechain) {
      this._user(record, stamp);
    }
  }

  /**
   * @param {JsonObject} item
   * @param {number | null} stamp
   */
  _toolUse(item, stamp) {
    if (item.type !== "tool_use") {
      return;
    }
    const name = /** @type {string} */ (item.name);
    const toolInput = _isObject(item.input) ? item.input : {};
    const callId = _str(item.id);
    const command = toolInput.command;
    if (this.rules.claude.shellTools.includes(name) && typeof command === "string") {
      this._command(command, callId, stamp);
    } else if (this.rules.claude.delegateTools.includes(name)) {
      const model = toolInput.model;
      this.launches.set(
        callId,
        new Launch(_str(toolInput.subagent_type || "-"), typeof model === "string" ? model : "-"),
      );
    }
  }

  /**
   * @param {string} command
   * @param {string} callId
   * @param {number | null} stamp
   */
  _command(command, callId, stamp) {
    this.stash += _matches(this.rules.stash, command, this.rules) ? 1 : 0;
    this.revert += _matches(this.rules.revert, command, this.rules) ? 1 : 0;
    if (_matches(this.rules.test, command, this.rules)) {
      this.testRuns += 1;
      this.pendingTests.set(callId, stamp);
    }
  }

  /**
   * @param {JsonObject} record
   * @param {number | null} stamp
   */
  _user(record, stamp) {
    const message = record.message;
    const content = _isObject(message) ? message.content : null;
    if (typeof content === "string") {
      this._ownerText(content, record);
      return;
    }
    const items = _items(record);
    for (const item of items) {
      if (item.type === "tool_result") {
        this._toolResult(item, record.toolUseResult, stamp);
      }
    }
    if (!items.some((item) => item.type === "tool_result")) {
      const texts = items.filter((item) => item.type === "text").map((item) => _str(item.text));
      if (texts.length > 0) {
        this._ownerText(texts.join("\n"), record);
      }
    }
  }

  /**
   * @param {string} text
   * @param {JsonObject} record
   */
  _ownerText(text, record) {
    const owner = this.rules.owner;
    if (text.startsWith(owner.interruptPrefix)) {
      this.interrupts += 1;
    } else if (!record.isMeta && !_startsWithAny(text, owner.skipPrefixes)) {
      this.ownerMessages += 1;
      const [relayed, asked] = _classify(text, owner);
      this.relayed += relayed;
      this.statusAsks += asked;
    }
  }

  /**
   * @param {JsonObject} item
   * @param {unknown} result
   * @param {number | null} stamp
   */
  _toolResult(item, result, stamp) {
    const callId = _str(item.tool_use_id);
    if (this.pendingTests.has(callId)) {
      const started = this.pendingTests.get(callId) ?? null;
      this.pendingTests.delete(callId);
      if (started !== null && stamp !== null && stamp >= started) {
        this.testDurations.push(stamp - started);
      }
    }
    const launch = this.launches.get(callId);
    if (launch !== undefined && _isObject(result)) {
      launch.complete(result);
    }
  }

  /** @param {unknown} content */
  _notification(content) {
    if (typeof content !== "string" || !content.includes(_NOTIFICATION)) {
      return;
    }
    const ids = _ID_TAG.exec(content);
    const tokens = _TOKENS_TAG.exec(content);
    const duration = _DURATION_TAG.exec(content);
    const launch = ids ? this.launches.get(ids[1]) : undefined;
    if (launch !== undefined && tokens && duration) {
      launch.finished = true;
      launch.tokens = Number(tokens[1]);
      launch.durationMs = Number(duration[1]);
    }
  }

  /**
   * The digest of what was fed.
   * @param {string} sessionId
   * @returns {SessionDigest}
   */
  result(sessionId) {
    return {
      kind: CLAUDE,
      sessionId,
      version: this.version,
      compactions: this.compactions,
      interrupts: this.interrupts,
      ownerMessages: this.ownerMessages,
      relayed: this.relayed,
      statusAsks: this.statusAsks,
      testRuns: this.testRuns,
      testTimed: this.testDurations.length,
      testWallMs: this.testDurations.reduce((sum, value) => sum + value, 0),
      testLongestMs: this.testDurations.reduce((best, value) => Math.max(best, value), 0),
      stashCommands: this.stash,
      revertCommands: this.revert,
      delegates: [...this.launches.values()].map((launch) => this._delegate(launch)),
    };
  }

  /**
   * @param {Launch} launch
   * @returns {DelegateCall}
   */
  _delegate(launch) {
    const lines = launch.agentId ? this.subagentLines(launch.agentId) : [];
    const facts = lines.length > 0 ? _subagentFacts(lines, this.rules) : null;
    return {
      subagent: launch.subagent,
      model: launch.model !== "-" || facts === null ? launch.model : facts.model,
      finished: launch.finished,
      durationMs: launch.durationMs,
      tokens: launch.tokens,
      nestedWaits: facts ? facts.nestedWaits : 0,
      startContext: facts ? facts.startContext : 0,
      costUsd: facts ? facts.costUsd : 0,
      priced: facts ? facts.priced : false,
    };
  }
}

/**
 * Count a Claude Code transcript; `subagentLines(agentId)` hands back one subagent's lines (`[]` if none).
 * @param {Iterable<string>} lines
 * @param {Rules} rules
 * @param {(agentId: string) => string[]} subagentLines
 * @param {string} [sessionId]
 * @returns {SessionDigest}
 */
export function digestClaudeLines(lines, rules, subagentLines, sessionId = "") {
  const scan = new ClaudeScan(rules, subagentLines);
  for (const record of _jsonRecords(lines)) {
    scan.feed(record);
  }
  return scan.result(sessionId);
}

/**
 * @param {JsonObject} payload
 * @returns {string}
 */
function _codexText(payload) {
  const parts = Array.isArray(payload.content) ? payload.content : [];
  return parts
    .filter((part) => _isObject(part) && part.type === "input_text")
    .map((part) => _str(part.text))
    .join("\n");
}

/**
 * Parse a JSON text, `undefined` when it is not JSON.
 * @param {string} text
 * @returns {unknown}
 */
function _tryParse(text) {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/**
 * The command of a Codex shell function call: its `cmd` or `command`, an argv joined by spaces.
 * @param {JsonObject} payload
 * @returns {string[]}
 */
function _codexFunctionCommand(payload) {
  const args = _tryParse(_str(payload.arguments));
  let command = _isObject(args) ? (args.cmd ?? args.command) : null;
  if (Array.isArray(command)) {
    command = command.map((part) => _str(part)).join(" ");
  }
  return typeof command === "string" ? [command] : [];
}

/**
 * The `cmd:"…"` literals of a Codex script call.
 * @param {JsonObject} payload
 * @returns {string[]}
 */
function _codexScriptCommands(payload) {
  const literals = [..._str(payload.input).matchAll(_CODEX_COMMAND)].map((match) => _tryParse(match[1]));
  return literals.filter((literal) => typeof literal === "string");
}

/**
 * The shell commands of one Codex call: a function's `cmd`/`command`, or a script's `cmd:"…"` literals.
 * @param {JsonObject} payload
 * @param {Rules} rules
 * @returns {string[]}
 */
function _codexCommands(payload, rules) {
  const name = /** @type {string} */ (payload.name);
  if (payload.type === "function_call" && rules.codex.shellFunctions.includes(name)) {
    return _codexFunctionCommand(payload);
  }
  if (payload.type === "custom_tool_call" && rules.codex.scriptTools.includes(name)) {
    return _codexScriptCommands(payload);
  }
  return [];
}

/**
 * A delegate call as a Codex rollout shows it: the agent type, and nothing measured.
 * @param {JsonObject} payload
 * @returns {DelegateCall}
 */
function _codexDelegate(payload) {
  const args = _tryParse(_str(payload.arguments));
  const agent = _isObject(args) ? args.agent_type : null;
  const subagent = typeof agent === "string" && agent ? agent : "-";
  return {
    subagent,
    model: "-",
    finished: false,
    durationMs: 0,
    tokens: 0,
    nestedWaits: 0,
    startContext: 0,
    costUsd: 0,
    priced: false,
  };
}

/** One pass over a Codex rollout's records. */
class CodexScan {
  /** @param {Rules} rules */
  constructor(rules) {
    this.rules = rules;
    this.version = "";
    this.compactions = 0;
    this.interrupts = 0;
    this.ownerMessages = 0;
    this.relayed = 0;
    this.statusAsks = 0;
    this.testRuns = 0;
    this.stashCommands = 0;
    this.revertCommands = 0;
    /** @type {DelegateCall[]} */
    this.delegates = [];
  }

  /**
   * Count one record.
   * @param {JsonObject} record
   */
  feed(record) {
    const payload = _isObject(record.payload) ? record.payload : {};
    const { codex } = this.rules;
    if (record.type === "session_meta" && typeof payload.cli_version === "string") {
      this.version = payload.cli_version;
    } else if (record.type === "compacted") {
      this.compactions += 1;
    } else if (payload.type === "turn_aborted" && payload.reason === codex.interruptReason) {
      this.interrupts += 1;
    } else if (record.type === "response_item") {
      this._item(payload);
    }
    this._commands(payload);
  }

  /** @param {JsonObject} payload */
  _commands(payload) {
    for (const command of _codexCommands(payload, this.rules)) {
      this.stashCommands += _matches(this.rules.stash, command, this.rules) ? 1 : 0;
      this.revertCommands += _matches(this.rules.revert, command, this.rules) ? 1 : 0;
      this.testRuns += _matches(this.rules.test, command, this.rules) ? 1 : 0;
    }
  }

  /** @param {JsonObject} payload */
  _item(payload) {
    const { codex, owner } = this.rules;
    if (payload.type === "message" && payload.role === "user") {
      const text = _codexText(payload);
      if (text && !_startsWithAny(text, codex.ownerSkipPrefixes)) {
        this.ownerMessages += 1;
        const [relayed, asked] = _classify(text, owner);
        this.relayed += relayed;
        this.statusAsks += asked;
      }
    } else if (
      payload.type === "function_call" &&
      codex.delegateFunctions.includes(/** @type {string} */ (payload.name))
    ) {
      this.delegates.push(_codexDelegate(payload));
    }
  }

  /**
   * The digest of what was fed.
   * @param {string} sessionId
   * @returns {SessionDigest}
   */
  result(sessionId) {
    return {
      kind: CODEX,
      sessionId,
      version: this.version,
      compactions: this.compactions,
      interrupts: this.interrupts,
      ownerMessages: this.ownerMessages,
      relayed: this.relayed,
      statusAsks: this.statusAsks,
      testRuns: this.testRuns,
      testTimed: 0,
      testWallMs: 0,
      testLongestMs: 0,
      stashCommands: this.stashCommands,
      revertCommands: this.revertCommands,
      delegates: this.delegates,
    };
  }
}

/**
 * Count a Codex rollout. It records no wall time per command and no delegate figures: those stay `0`.
 * @param {Iterable<string>} lines
 * @param {Rules} rules
 * @param {string} [sessionId]
 * @returns {SessionDigest}
 */
export function digestCodexLines(lines, rules, sessionId = "") {
  const scan = new CodexScan(rules);
  for (const record of _jsonRecords(lines)) {
    scan.feed(record);
  }
  return scan.result(sessionId);
}

/**
 * The lines of a file; an unreadable one is the caller's to handle.
 * @param {string} path
 * @returns {string[]}
 */
function _readLines(path) {
  return splitLines(fs.readFileSync(path, "utf8"));
}

/**
 * A reader of this session's `<session-id>/subagents/agent-<id>.jsonl` transcripts (`[]` for a missing one).
 * @param {{sessionId: string, path: string}} session
 * @returns {(agentId: string) => string[]}
 */
function _claudeSubagentLines(session) {
  const directory = join(dirname(session.path), session.sessionId, "subagents");
  return (agentId) => {
    try {
      return _readLines(join(directory, `agent-${agentId}.jsonl`));
    } catch (error) {
      if (typeof (/** @type {{errno?: unknown}} */ (error).errno) === "number") {
        return [];
      }
      throw error;
    }
  };
}

/**
 * Read and count one recorded session.
 * @param {{kind: string, sessionId: string, path: string}} session
 * @param {Rules} rules
 * @returns {SessionDigest}
 * @throws {Error} an `errno` error when the session file cannot be read
 */
export function digestSession(session, rules) {
  const lines = _readLines(session.path);
  if (session.kind === CODEX) {
    return digestCodexLines(lines, rules, session.sessionId);
  }
  return digestClaudeLines(lines, rules, _claudeSubagentLines(session), session.sessionId);
}

/**
 * `value` rounded to the nearest integer, halves up — spelled so both twins give the same.
 * @param {number} value
 * @returns {number}
 */
function _halfUp(value) {
  return Math.floor(value + 0.5);
}

/**
 * @param {number} milliseconds
 * @returns {string}
 */
function _seconds(milliseconds) {
  const tenths = _halfUp(milliseconds / 100);
  return `${Math.floor(tenths / 10)}.${tenths % 10}`;
}

/**
 * @param {number} amount
 * @returns {string}
 */
function _dollars(amount) {
  const cents = _halfUp(amount * _CENTS);
  return `${Math.floor(cents / _CENTS)}.${String(cents % _CENTS).padStart(2, "0")}`;
}

/**
 * @param {number[]} values
 * @returns {number}
 */
function _median(values) {
  const ordered = [...values].sort((a, b) => a - b);
  const middle = Math.floor(ordered.length / 2);
  return ordered.length % 2 ? ordered[middle] : Math.floor((ordered[middle - 1] + ordered[middle]) / 2);
}

/**
 * @param {number[]} values
 * @returns {number}
 */
function _sum(values) {
  return values.reduce((total, value) => total + value, 0);
}

/**
 * @param {DelegateCall[]} calls
 * @returns {string}
 */
function _modelsText(calls) {
  /** @type {Map<string, number>} */
  const counts = new Map();
  for (const call of calls) {
    counts.set(call.model, (counts.get(call.model) ?? 0) + 1);
  }
  return [...counts.keys()]
    .sort(codePointCompare)
    .map((model) => `${model} x${counts.get(model)}`)
    .join(", ");
}

/**
 * @param {SessionDigest[]} digests
 * @param {Rules} rules
 * @returns {Record<string, string>}
 */
function _delegateValues(digests, rules) {
  const calls = digests.flatMap((digest) => digest.delegates);
  const finished = calls.filter((call) => call.finished);
  const contexts = calls.map((call) => call.startContext).filter((value) => value > 0);
  const unpriced = calls.filter((call) => !call.priced).length;
  const none = rules.texts.none;
  return {
    total: String(calls.length),
    finished: String(finished.length),
    models: _modelsText(calls) || none,
    duration: _seconds(_sum(finished.map((call) => call.durationMs))),
    waits: String(_sum(calls.map((call) => call.nestedWaits))),
    tokens: String(_sum(finished.map((call) => call.tokens))),
    cost: _dollars(_sum(calls.filter((call) => call.priced).map((call) => call.costUsd))),
    unpriced: unpriced ? `${unpriced} calls unpriced: no transcript usage or no price row` : "all priced",
    context_median: contexts.length ? String(_median(contexts)) : none,
    context_min: contexts.length ? String(Math.min(...contexts)) : none,
    context_max: contexts.length ? String(Math.max(...contexts)) : none,
    context_calls: String(contexts.length),
  };
}

/**
 * The `fact` text of each row, filled from the digests; the order is the order of the rows.
 * @param {SessionDigest[]} digests
 * @param {Rules} rules
 * @returns {string[]}
 */
function _facts(digests, rules) {
  const texts = rules.texts;
  const sessions = String(digests.length);
  /** @param {(digest: SessionDigest) => number} field */
  const count = (field) => ({
    total: String(_sum(digests.map(field))),
    sessions,
    with: String(digests.filter((digest) => field(digest)).length),
  });
  return [
    fill(
      texts.compactions,
      count((digest) => digest.compactions),
    ),
    fill(
      texts.interrupts,
      count((digest) => digest.interrupts),
    ),
    fill(texts.owner_messages, {
      total: String(_sum(digests.map((digest) => digest.ownerMessages))),
      relay: String(_sum(digests.map((digest) => digest.relayed))),
      status: String(_sum(digests.map((digest) => digest.statusAsks))),
    }),
    fill(texts.test_runs, {
      total: String(_sum(digests.map((digest) => digest.testRuns))),
      timed: String(_sum(digests.map((digest) => digest.testTimed))),
      wall: _seconds(_sum(digests.map((digest) => digest.testWallMs))),
      longest: _seconds(digests.reduce((best, digest) => Math.max(best, digest.testLongestMs), 0)),
    }),
    fill(texts.stash_revert, {
      stash: String(_sum(digests.map((digest) => digest.stashCommands))),
      revert: String(_sum(digests.map((digest) => digest.revertCommands))),
    }),
    fill(texts.delegates, _delegateValues(digests, rules)),
  ];
}

/**
 * @param {string} version
 * @returns {number[]}
 */
function _versionKey(version) {
  return (version.match(_DIGITS) ?? []).map(Number);
}

/**
 * Python's tuple order of two integer sequences.
 * @param {number[]} a
 * @param {number[]} b
 * @returns {number}
 */
function _compareKeys(a, b) {
  for (let index = 0; index < Math.min(a.length, b.length); index += 1) {
    if (a[index] !== b[index]) {
      return a[index] - b[index];
    }
  }
  return a.length - b.length;
}

/**
 * The harness versions the sessions ran on, as one range per harness (oldest to newest).
 * @param {SessionDigest[]} digests
 * @param {Rules} rules
 * @returns {string}
 */
function _harness(digests, rules) {
  const found = [];
  for (const [kind, name] of [
    [CLAUDE, "Claude Code"],
    [CODEX, "codex-cli"],
  ]) {
    const versions = [
      ...new Set(digests.filter((digest) => digest.kind === kind && digest.version).map((digest) => digest.version)),
    ].sort((a, b) => _compareKeys(_versionKey(a), _versionKey(b)));
    if (versions.length > 0) {
      const span = versions.length === 1 ? versions[0] : rules.texts.version_span;
      found.push(`${name} ${fill(span, { first: versions[0], last: versions.at(-1) ?? "" })}`);
    }
  }
  return found.length > 0 ? found.join(", ") : rules.texts.unknown_harness;
}

/**
 * One `meta/MEASUREMENTS.md` row per metric over `digests`, `M<n>` left for the owner to number.
 * Every row names the command and the roots that reproduce it and the time bound of the sessions.
 * @param {SessionDigest[]} digests
 * @param {Rules} rules
 * @param {Reproduction} reproduction
 * @param {string} date
 * @returns {string[]}
 */
export function measurementRows(digests, rules, reproduction, date) {
  const texts = rules.texts;
  const sessions = String(digests.length);
  const scope = reproduction.since
    ? fill(texts.scope_since, { sessions, since: reproduction.since })
    : fill(texts.scope_all, { sessions });
  const harness = _harness(digests, rules);
  return _facts(digests, rules).map((factText) =>
    fill(texts.template, {
      fact: factText,
      harness,
      date,
      scope,
      command: reproduction.command,
      roots: reproduction.roots,
    }),
  );
}
