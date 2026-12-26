/**
 * Mask secrets and e-mail addresses in a text that is about to leave the machine — the JavaScript
 * twin of `common/masking.py` (ADR 0020 D01): the same text and environment give the same masked
 * text and count, so every pattern spells its classes in ASCII, with no `\w`, `\b` or `\s`.
 */

import fs from "node:fs";

import { codePointCompare } from "./sort.mjs";

const SECRET = "***";
const EMAIL = "***email***";
const MIN_VALUE = 8;

const SECRET_NAME = /KEY|TOKEN|SECRET|PASSWORD/i;
const NUMBER = /^[+-]?[0-9]+(?:\.[0-9]+)?$/;

const PRIVATE_KEY = new RegExp(
  "-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----" +
    "(?:(?:(?!-----BEGIN )[\\s\\S])*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----" +
    "|(?:\\r?\\n[A-Za-z0-9+/=]{16,})+)",
  "g",
);
const AUTHORIZATION = /(Authorization["']?[ \t]*[:=][ \t]*["']?(?:Bearer|Basic)[ \t]+)[A-Za-z0-9._~+/=-]{8,}/gi;
const TOKEN = new RegExp(
  "(?<![A-Za-z0-9_-])(?:" +
    "gh[pousr]_[A-Za-z0-9]{20,}" +
    "|github_pat_[A-Za-z0-9_]{20,}" +
    "|gl(?:pat|oas|dt|rt|ptt|cbt|ft|soat)-[A-Za-z0-9_-]{20,}" +
    "|(?:xox[abposr]|xapp)-[A-Za-z0-9-]{10,}" +
    "|(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])" +
    "|sk-(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{20,}" +
    "|eyJ[A-Za-z0-9_-]{5,}\\.eyJ[A-Za-z0-9_-]{5,}\\.[A-Za-z0-9_-]+" +
    ")",
  "g",
);
const URL_CREDENTIALS = /([A-Za-z][A-Za-z0-9+.-]*:\/\/)([^ \t\r\n"'/?#:@]*):([^ \t\r\n"'/?#]+)@/g;
const ASSIGNMENT =
  /(?<![A-Za-z0-9_])([A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Za-z0-9_]*=)(?:"([^"\r\n]+)"|'([^'\r\n]+)'|([^ \t\r\n"'`,;&|=>][^ \t\r\n"'`,;&|]*))/gi;
const EMAIL_ADDRESS = /(?<![A-Za-z0-9._%+-])(?<!:\/\/)[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;
const TOP_LABEL = /^[A-Za-z]{2,}$/;
const SCP_PATH = /:[^ \t\r\n]/y;
const REFERENCE = /^[A-Za-z_]+(?:\.[A-Za-z_]+)*$/;
const CODE_WORDS = new Set(["none", "null", "nil", "true", "false", "undefined", "lambda"]);

/**
 * Whether `value` stands for a secret rather than being one: `$VAR`, `{var}`, `<...>` or `***`.
 * @param {string} value
 * @returns {boolean}
 */
function placeholder(value) {
  return value.startsWith("$") || value.startsWith("{") || value.startsWith("<") || value.startsWith(SECRET);
}

/**
 * The secret values of `environ` worth hiding, longest first, then by code point.
 * @param {Record<string, string | undefined>} environ
 * @returns {string[]}
 */
function environmentValues(environ) {
  /** @type {Set<string>} */
  const values = new Set();
  for (const [name, value] of Object.entries(environ)) {
    if (
      value !== undefined &&
      SECRET_NAME.test(name) &&
      Array.from(value).length >= MIN_VALUE &&
      !NUMBER.test(value) &&
      !fs.existsSync(value)
    ) {
      values.add(value);
    }
  }
  return [...values].sort((a, b) => Array.from(b).length - Array.from(a).length || codePointCompare(a, b));
}

/**
 * @param {string} whole
 * @param {string} scheme
 * @param {string} _user
 * @param {string} password
 * @returns {string}
 */
function url(whole, scheme, _user, password) {
  return placeholder(password) ? whole : `${scheme}${SECRET}@`;
}

/**
 * Whether the unquoted `value` after `name` is left alone: nothing, a placeholder, or code. A call,
 * keyword or number is code (`max_tokens=4096`), and so is a bare name passed to a parameter not
 * written env-style (`key=len`, `token=args.token`): `PASSWORD=swordfish` still counts.
 * @param {string} name the name and its `=`
 * @param {string} value
 * @returns {boolean}
 */
function isCode(name, value) {
  if (!value || placeholder(value) || value.includes("(") || NUMBER.test(value)) {
    return true;
  }
  return CODE_WORDS.has(value.toLowerCase()) || (name !== name.toUpperCase() && REFERENCE.test(value));
}

/**
 * @param {string} whole
 * @param {string} name the name and its `=`
 * @param {string | undefined} double the value in double quotes
 * @param {string | undefined} single the value in single quotes
 * @param {string | undefined} bare the unquoted value
 * @returns {string}
 */
function assignment(whole, name, double, single, bare) {
  if (bare === undefined) {
    const [value, quote] = double !== undefined ? [double, '"'] : [String(single), "'"];
    return placeholder(value) ? whole : `${name}${quote}${SECRET}${quote}`;
  }
  const value = bare.replace(/[)\]}.]+$/, "");
  return isCode(name, value) ? whole : `${name}${SECRET}${bare.slice(value.length)}`;
}

/**
 * @param {string} found the address
 * @param {number} offset where it starts
 * @param {string} text the text it was found in
 * @returns {string}
 */
function email(found, offset, text) {
  SCP_PATH.lastIndex = offset + found.length;
  return !TOP_LABEL.test(found.slice(found.lastIndexOf(".") + 1)) || SCP_PATH.test(text) ? found : EMAIL;
}

/**
 * `text` with its secrets as `***` and e-mails as `***email***`, and how many were replaced.
 *
 * Secrets are the values of `environ` whose name says so, `NAME=value` assignments with such a
 * name, private-key blocks, `Authorization` values, well-known token shapes and the credentials of
 * a URL. Placeholders and scp-style `git@host:path` stay.
 * @param {string} text
 * @param {Record<string, string | undefined>} environ
 * @returns {[string, number]}
 */
export function mask(text, environ) {
  let count = 0;
  let masked = text;
  for (const value of environmentValues(environ)) {
    const parts = masked.split(value);
    count += parts.length - 1;
    masked = parts.join(SECRET);
  }

  /**
   * @param {RegExp} pattern
   * @param {(...groups: any[]) => string} replacement
   */
  const hide = (pattern, replacement) => {
    masked = masked.replace(pattern, (...groups) => {
      const result = replacement(...groups);
      count += result === groups[0] ? 0 : 1;
      return result;
    });
  };

  hide(PRIVATE_KEY, () => SECRET);
  hide(AUTHORIZATION, (_whole, head) => `${head}${SECRET}`);
  hide(TOKEN, () => SECRET);
  hide(URL_CREDENTIALS, url);
  hide(ASSIGNMENT, assignment);
  hide(EMAIL_ADDRESS, email);
  return [masked, count];
}
