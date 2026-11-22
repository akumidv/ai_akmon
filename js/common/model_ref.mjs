/**
 * The one owner of the `carrier:model@effort` target grammar (A85, D-A85-VERIFY-SPLIT), twin of
 * `common/model_ref.py`.
 *
 * A target is spelled `carrier[:model[@effort]]`. This module holds only the string grammar, as two
 * pure splits; resolving what a part means (an alias, the `default` token, whether a row takes the
 * effort) stays in `tools/model_routing/routing.mjs`. It lives in `common/` so that both the launch
 * layer and `bin/verify.mjs` import it: verify imports no routing module, because it checks what
 * routing loads and a broken routing must give a finding, not a crash.
 */

/**
 * A `carrier[:model]` entry as `[provider, model]`, split on the FIRST colon only.
 *
 * A model id may itself hold `/` and `:` (`anthropic/claude-sonnet-4`, `qwen3:8b`), so the
 * carrier is whatever precedes the first colon and everything after it is the model.
 * @param {string} entry
 * @returns {[string, string | null]}
 */
export function splitOpinionEntry(entry) {
  const colon = entry.indexOf(":");
  if (colon < 0) {
    return [entry, null];
  }
  return [entry.slice(0, colon), entry.slice(colon + 1) || null];
}

/**
 * A `model[@effort]` text as `[model, effort]`, split at its LAST `@` (ADR-0024/D17).
 *
 * A model id that itself encodes the level (`acme/qwen3.8-27b-max`) stays one id, because akmon
 * never parses a model name; no `@` means no effort. An empty side is `null` for the model and kept
 * as `""` for the effort, which no row lists, so `m@` is refused rather than ignored.
 * @param {string | null} text
 * @returns {[string | null, string | null]}
 */
export function splitModelEffort(text) {
  if (text === null) {
    return [null, null];
  }
  const at = text.lastIndexOf("@");
  if (at < 0) {
    return [text || null, null];
  }
  return [text.slice(0, at) || null, text.slice(at + 1)];
}
