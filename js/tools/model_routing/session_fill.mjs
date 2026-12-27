/**
 * The fill of a peer's context, read from that peer's harness record (C256, ADR 0034/D23) — the
 * JavaScript twin of `tools/model_routing/session_fill.py` (ADR 0020 D01). The Python module is the
 * spec: the same answers, the same names, the same ordering.
 *
 * This module finds the record and reads the fill; it knows nothing of assignments' states or
 * advice — `route.care` owns those. The record is the peer's session file of the project whose own
 * tool call holds the assignment's acknowledgement (the head's own record holds it too, so the
 * calling session is never a candidate); the fill is the newest of the session's last model call
 * and its last compaction, a compaction's number marked as an estimate. A line that is not JSON,
 * is torn or is not UTF-8 is passed over; a file that vanishes or cannot be read is not a
 * candidate. Nothing here raises to the user because a harness wrote something odd.
 */

import fs from "node:fs";

import { JSONDecodeError, jsonLoads } from "../../common/pyjson.mjs";
import { claudeSessions, codexSessions, qwenSessions } from "../../common/transcripts.mjs";
import { decodeUtf8, dictGet, isDict, isOSError } from "../../common/pyvalue.mjs";
import { contextFill } from "./routing.mjs";

/** The unknown-fill reasons; each has its own text in `route.json`. `NO_ASSIGNMENT` is the one `route` raises itself. */
export const NO_READER = "no_reader";
export const NO_ASSIGNMENT = "no_assignment";
export const NO_RECORD = "no_record";
export const MANY_RECORDS = "many_records";
export const NO_FILL = "no_fill";

// How a record is laid out; which harness writes which is data (`record_layouts` in `route.json`).
const MESSAGES = "messages";
const ROLLOUT = "rollout";
const CHATS = "chats";
const TOOL_CALL_PAYLOADS = ["function_call", "custom_tool_call"];

/** What the record says: the fill and window (null when unknown), whether an estimate, and the unknown's code. */
export class Fill {
  /**
   * @param {number | null} tokens
   * @param {number | null} window
   * @param {boolean} estimated
   * @param {string} unknown `""` when the fill is known, else the code
   */
  constructor(tokens, window, estimated, unknown) {
    this.tokens = tokens;
    this.window = window;
    this.estimated = estimated;
    this.unknown = unknown;
    Object.freeze(this);
  }
}

/** What `peerFill` is asked: the layout of the peer's record, the project, the record's bound and the ways home. */
export class FillRequest {
  /**
   * @param {{layout: string, root: string, since: Date | null, acks: string[], sessionId: string,
   *   claudeHome?: string | null, codexHome?: string | null, qwenHome?: string | null}} fields
   */
  constructor(fields) {
    this.layout = fields.layout;
    this.root = fields.root;
    this.since = fields.since;
    this.acks = fields.acks;
    this.sessionId = fields.sessionId;
    this.claudeHome = fields.claudeHome ?? null;
    this.codexHome = fields.codexHome ?? null;
    this.qwenHome = fields.qwenHome ?? null;
    Object.freeze(this);
  }
}

/**
 * The fill of one peer's context, or the code of why it is unknown.
 *
 * The candidates are the peer's harness's main-thread session files of the project, changed since
 * `request.since`; the record is the one whose model wrote the acknowledgement, and neither no
 * match nor more than one match is a fill. A layout without a reader is unknown too.
 * @param {FillRequest} request
 * @returns {Fill}
 */
export function peerFill(request) {
  const sessions = READERS.get(request.layout);
  if (sessions === undefined) {
    return new Fill(null, null, false, NO_READER);
  }
  /** @type {Record<string, any>[][]} */
  const matches = [];
  for (const item of sessions(request)) {
    if (item.sessionId === request.sessionId) {
      continue;
    }
    /** @type {Record<string, any>[]} */
    let records;
    try {
      records = _readRecords(item.path);
    } catch (error) {
      if (isOSError(error)) {
        continue;
      }
      throw error;
    }
    if (_holdsAck(records, request.layout, request.acks)) {
      matches.push(records);
    }
  }
  if (matches.length === 0) {
    return new Fill(null, null, false, NO_RECORD);
  }
  if (matches.length > 1) {
    return new Fill(null, null, false, MANY_RECORDS);
  }
  return _readFill(matches[0], request.layout);
}

// --------------------------------------------------------------------------------------
// which record it is
// --------------------------------------------------------------------------------------

/**
 * @param {FillRequest} request
 * @returns {import("../../common/transcripts.mjs").SessionFile[]}
 */
function _claudeSessions(request) {
  return claudeSessions(request.root, request.claudeHome, request.since);
}

/**
 * @param {FillRequest} request
 * @returns {import("../../common/transcripts.mjs").SessionFile[]}
 */
function _codexSessions(request) {
  return codexSessions(request.root, request.codexHome, request.since);
}

/**
 * @param {FillRequest} request
 * @returns {import("../../common/transcripts.mjs").SessionFile[]}
 */
function _qwenSessions(request) {
  return qwenSessions(request.root, request.qwenHome, request.since);
}

/** @type {Map<string, (request: FillRequest) => import("../../common/transcripts.mjs").SessionFile[]>} */
const READERS = new Map([
  [MESSAGES, _claudeSessions],
  [ROLLOUT, _codexSessions],
  [CHATS, _qwenSessions],
]);

/**
 * The JSON records of one session file; a line that is not JSON, is torn or is not UTF-8 is passed
 * over.
 * @param {string} filePath
 * @returns {Record<string, any>[]}
 * @throws {import("../../common/pyvalue.mjs").PyOSError} the file is gone or cannot be read — the
 *   caller leaves it out, it is not a candidate.
 */
function _readRecords(filePath) {
  /** @type {Record<string, any>[]} */
  const records = [];
  for (const line of _lines(fs.readFileSync(filePath))) {
    /** @type {any} */
    let record;
    try {
      record = jsonLoads(decodeUtf8(line));
    } catch (error) {
      const name = /** @type {Error} */ (error).name;
      // JSONDecodeError and UnicodeDecodeError; a digit run past the limit (ValueError) and a
      // nesting past the recursion limit (RecursionError) throw as the interpreter's own errors.
      if (
        error instanceof JSONDecodeError ||
        name === "UnicodeDecodeError" ||
        name === "ValueError" ||
        name === "RecursionError"
      ) {
        continue;
      }
      throw error;
    }
    if (isDict(record)) {
      records.push(record);
    }
  }
  return records;
}

/**
 * `data` split on `\n` bytes, as the Python's `bytes.split(b"\n")`.
 * @param {Buffer} data
 * @returns {Buffer[]}
 */
function _lines(data) {
  /** @type {Buffer[]} */
  const lines = [];
  let start = 0;
  for (;;) {
    const newline = data.indexOf(0x0a, start);
    if (newline < 0) {
      lines.push(data.subarray(start));
      return lines;
    }
    lines.push(data.subarray(start, newline));
    start = newline + 1;
  }
}

/**
 * Whether a tool call of the model's own holds the acknowledgement, in any of its argument strings.
 * @param {Record<string, any>[]} records
 * @param {string} layout
 * @param {string[]} acks
 * @returns {boolean}
 */
function _holdsAck(records, layout, acks) {
  return records.some((record) => _recordHoldsAck(record, layout, acks));
}

/**
 * @param {Record<string, any>} record
 * @param {string} layout
 * @param {string[]} acks
 * @returns {boolean}
 */
function _recordHoldsAck(record, layout, acks) {
  if (layout === ROLLOUT) {
    return _codexCallHoldsAck(record, acks);
  }
  if (dictGet(record, "type") !== "assistant") {
    return false;
  }
  const message = dictGet(record, "message");
  if (!isDict(message)) {
    return false;
  }
  if (layout === MESSAGES && !dictGet(record, "isSidechain")) {
    const content = dictGet(message, "content");
    if (!Array.isArray(content)) {
      return false;
    }
    return content.some(
      (block) => isDict(block) && dictGet(block, "type") === "tool_use" && _holdsText(dictGet(block, "input"), acks),
    );
  }
  if (layout === CHATS) {
    const parts = dictGet(message, "parts");
    if (!Array.isArray(parts)) {
      return false;
    }
    return parts.some((block) => {
      const call = isDict(block) ? dictGet(block, "functionCall") : null;
      return isDict(call) && _holdsText(dictGet(call, "args"), acks);
    });
  }
  return false;
}

/**
 * A Codex tool call: a `function_call`'s `arguments` or a `custom_tool_call`'s `input`, as raw text.
 * @param {Record<string, any>} record
 * @param {string[]} acks
 * @returns {boolean}
 */
function _codexCallHoldsAck(record, acks) {
  const payload = dictGet(record, "payload");
  if (!isDict(payload) || !TOOL_CALL_PAYLOADS.includes(/** @type {string} */ (dictGet(payload, "type")))) {
    return false;
  }
  return ["arguments", "input"].some((key) => {
    const value = dictGet(payload, key);
    return typeof value === "string" && acks.some((ack) => value.includes(ack));
  });
}

/**
 * Whether any string of a JSON value holds an acknowledgement; the walk is iterative, arguments
 * can be deep.
 * @param {unknown} value
 * @param {string[]} acks
 * @returns {boolean}
 */
function _holdsText(value, acks) {
  /** @type {unknown[]} */
  const stack = [value];
  while (stack.length > 0) {
    const item = stack.pop();
    if (typeof item === "string") {
      if (acks.some((ack) => item.includes(ack))) {
        return true;
      }
    } else if (isDict(item)) {
      stack.push(...Object.values(/** @type {Record<string, unknown>} */ (item)));
    } else if (Array.isArray(item)) {
      stack.push(...item);
    }
  }
  return false;
}

// --------------------------------------------------------------------------------------
// the fill, from the newest of the model call and the compaction
// --------------------------------------------------------------------------------------

/** One record the fill can be read from: its position, its number (null when it names none), its window. */
class _Source {
  /**
   * @param {number} position
   * @param {number | null} tokens
   * @param {number | null} window
   * @param {boolean} estimated
   */
  constructor(position, tokens, window, estimated) {
    this.position = position;
    this.tokens = tokens;
    this.window = window;
    this.estimated = estimated;
    Object.freeze(this);
  }
}

/**
 * The fill of one matching record: the newest of its last model call and its last compaction.
 * @param {Record<string, any>[]} records
 * @param {string} layout
 * @returns {Fill}
 */
function _readFill(records, layout) {
  /** @type {_Source | null} */
  let model = null;
  /** @type {_Source | null} */
  let compact = null;
  for (const [position, record] of records.entries()) {
    const [kind, source] = _fillOf(record, layout, position, model);
    if (kind === "model") {
      model = source;
    } else if (kind === "compact") {
      compact = source;
    }
  }
  if (layout === ROLLOUT) {
    // A codex compaction names no number: with no model call after it, the fill is unknown.
    if (model === null || (compact !== null && compact.position > model.position)) {
      return new Fill(null, null, false, NO_FILL);
    }
    return new Fill(model.tokens, model.window, false, "");
  }
  const best = _newest(model, compact);
  if (best === null) {
    return new Fill(null, null, false, NO_FILL);
  }
  return new Fill(best.tokens, best.window, best.estimated, "");
}

/**
 * The newest of the two sources that names a number.
 * @param {_Source | null} model
 * @param {_Source | null} compact
 * @returns {_Source | null}
 */
function _newest(model, compact) {
  /** @type {_Source | null} */
  let best = null;
  for (const source of [model, compact]) {
    if (source !== null && source.tokens !== null && (best === null || source.position > best.position)) {
      best = source;
    }
  }
  return best;
}

/**
 * What one record is for the fill: `["model"|"compact", source]`, or `["", null]` when it is
 * neither.
 * @param {Record<string, any>} record
 * @param {string} layout
 * @param {number} position
 * @param {_Source | null} model
 * @returns {["model" | "compact" | "", _Source | null]}
 */
function _fillOf(record, layout, position, model) {
  if (layout === ROLLOUT) {
    return _codexFillOf(record, position);
  }
  if (dictGet(record, "type") === "system") {
    return _sessionCompactionOf(record, layout, position, model);
  }
  if (dictGet(record, "type") !== "assistant" || (layout === MESSAGES && dictGet(record, "isSidechain"))) {
    return ["", null];
  }
  return layout === MESSAGES ? _claudeCallOf(record, position) : _qwenCallOf(record, position);
}

/**
 * A Claude main-chain assistant turn: the fill is `context_fill` of `message.usage`, no window.
 * @param {Record<string, any>} record
 * @param {number} position
 * @returns {["model" | "compact" | "", _Source | null]}
 */
function _claudeCallOf(record, position) {
  const message = dictGet(record, "message");
  if (!isDict(message)) {
    return ["", null];
  }
  // A synthetic record — the API-error entry whose `message.model` is `"<synthetic>"` — is not a
  // model call, read as `routing.lastMainTurn` reads it.
  const model = dictGet(message, "model");
  if (typeof model !== "string" || model === "" || model.startsWith("<")) {
    return ["", null];
  }
  const tokens = contextFill(dictGet(message, "usage"));
  if (tokens === null) {
    return ["", null];
  }
  return ["model", new _Source(position, tokens, null, false)];
}

/**
 * A Qwen assistant turn: `usageMetadata.promptTokenCount`, the window `contextWindowSize` beside it.
 * @param {Record<string, any>} record
 * @param {number} position
 * @returns {["model" | "compact" | "", _Source | null]}
 */
function _qwenCallOf(record, position) {
  const metadata = dictGet(record, "usageMetadata");
  const tokens = _count(isDict(metadata) ? dictGet(metadata, "promptTokenCount") : null);
  if (tokens === null) {
    return ["", null];
  }
  return ["model", new _Source(position, tokens, _window(dictGet(record, "contextWindowSize")), false)];
}

/**
 * A Codex `token_count` gives the fill and the window; a `context_compacted` gives the position only.
 * @param {Record<string, any>} record
 * @param {number} position
 * @returns {["model" | "compact" | "", _Source | null]}
 */
function _codexFillOf(record, position) {
  const payload = dictGet(record, "payload");
  if (!isDict(payload)) {
    return ["", null];
  }
  const kind = dictGet(payload, "type");
  if (kind === "context_compacted") {
    return ["compact", new _Source(position, null, null, true)];
  }
  if (kind !== "token_count") {
    return ["", null];
  }
  const info = isDict(dictGet(payload, "info")) ? dictGet(payload, "info") : {};
  const usage = dictGet(info, "last_token_usage");
  const tokens = _count(isDict(usage) ? dictGet(usage, "input_tokens") : null);
  if (tokens === null) {
    return ["", null];
  }
  return ["model", new _Source(position, tokens, _window(dictGet(info, "model_context_window")), false)];
}

/**
 * The compaction record of a Claude or a Qwen session; a malformed number makes it no compaction.
 * @param {Record<string, any>} record
 * @param {string} layout
 * @param {number} position
 * @param {_Source | null} model
 * @returns {["model" | "compact" | "", _Source | null]}
 */
function _sessionCompactionOf(record, layout, position, model) {
  const subtype = dictGet(record, "subtype");
  if (layout === MESSAGES && subtype === "compact_boundary") {
    const metadata = dictGet(record, "compactMetadata");
    const tokens = _count(isDict(metadata) ? dictGet(metadata, "postTokens") : null);
    if (tokens === null) {
      return ["", null];
    }
    return ["compact", new _Source(position, tokens, null, true)];
  }
  if (layout === CHATS && subtype === "chat_compression") {
    return _qwenCompactionOf(record, position, model);
  }
  return ["", null];
}

/**
 * A Qwen `chat_compression`: `systemPayload.info.newTokenCount`; the window is that of the last
 * model call before the compaction, with none before it, absent.
 * @param {Record<string, any>} record
 * @param {number} position
 * @param {_Source | null} model
 * @returns {["model" | "compact" | "", _Source | null]}
 */
function _qwenCompactionOf(record, position, model) {
  const payload = dictGet(record, "systemPayload");
  const info = isDict(payload) ? dictGet(payload, "info") : null;
  const tokens = _count(isDict(info) ? dictGet(info, "newTokenCount") : null);
  if (tokens === null) {
    return ["", null];
  }
  return ["compact", new _Source(position, tokens, model !== null ? model.window : null, true)];
}

/** The last integer a double spells exactly; a number past it is malformed, however it is written. */
const SAFE_INT_MAX = 9007199254740991;

/**
 * A number with no fractional part, from 0 to the safe bound, however it is written; a bool is not
 * a number.
 * @param {unknown} value
 * @returns {number | null}
 */
function _count(value) {
  if (typeof value === "boolean" || typeof value !== "number" || !Number.isFinite(value)) {
    return null;
  }
  if (!Number.isInteger(value) || value < 0 || value > SAFE_INT_MAX) {
    return null;
  }
  return value;
}

/**
 * The window: a count from 1 up; 0 is a malformed window, an absent one.
 * @param {unknown} value
 * @returns {number | null}
 */
function _window(value) {
  const count = _count(value);
  return count !== null && count >= 1 ? count : null;
}
