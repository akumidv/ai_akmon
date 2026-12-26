/**
 * The blind question module: parse a question file, build the independent reader's prompt, read
 * the answer — the JavaScript twin of `tools/model_routing/blind_question.py` (ADR 0020 D01). The
 * Python module is the spec: the same refusals, the same prompt, the same answer protocol. A
 * question for the owner can be given to a second reader that does not see the author's
 * recommendation; this module parses the question file (Markdown with `## Question`, `## Options`
 * and an optional `## Context`), refuses any file whose lines show the recommendation, builds the
 * prompt that states the reader's independence and the two-line answer protocol, and reads the
 * answer back against the question's own material. It calls no model. Every text shown to a person
 * or a model lives in `tools/model_routing/blind_question.json`; the code holds only the format
 * constants of the file and the answer protocol.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - the line breaks, the white space and the case of `pySplitlines`, `pySplit` and `pyLower` are
 *   Python's, not the runtime's (the four differences the brief names; the non-UTF-8 file is the
 *   `second_opinion` level's, DV51);
 * - a dataclass is a frozen class whose constructor takes its fields as one object.
 */

import { join } from "node:path";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { fill, read } from "../../common/jsondata.mjs";
import { pyLower, pySplit, pySplitlines, pyStrip } from "../../common/pyvalue.mjs";

/** The tree the running module belongs to (it holds `tools/model_routing/`). */
const TREE_ROOT = embeddedTreeRoot();

// The file's format constants: the three headings and the answer protocol's tags.
/** @type {Record<string, string>} */
const HEADINGS = { "## Question": "question", "## Options": "options", "## Context": "context" };
// Python's `re` \s class — the set of pyvalue's _PY_SPACE: JavaScript's \s adds U+FEFF and drops
// U+001C–U+001F and U+0085.
const PY_SPACE = "[\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
const OPTION_ITEM = new RegExp(`^-${PY_SPACE}+\\(([a-z])\\)${PY_SPACE}+(.+)$`);
const MINIMUM_OPTIONS = 2;
// Python reads `.` by code point and excludes only \n; JavaScript's `.` splits an astral letter
// into two units and, with /u, also excludes \r, U+2028 and U+2029.
const PARENTHESISED_LETTER = /^\(([^\n])\)$/u;
const NONE = "none";

/**
 * One option of the question, as the file writes it: a lower-case letter and its text.
 */
export class Option {
  /** @param {{letter: string, text: string}} fields */
  constructor({ letter, text }) {
    this.letter = letter;
    this.text = text;
    Object.freeze(this);
  }
}

/**
 * A parsed question file: the question, its options in file order, and its optional context.
 */
export class Question {
  /** @param {{text: string, options: Option[], context: string}} fields */
  constructor({ text, options, context }) {
    this.text = text;
    this.options = options;
    this.context = context;
    Object.freeze(this);
  }
}

/**
 * The reader's answer: the chosen letter (empty when none was chosen) and its supporting quote.
 */
export class Answer {
  /** @param {{letter: string, quote: string}} fields */
  constructor({ letter, quote }) {
    this.letter = letter;
    this.quote = quote;
    Object.freeze(this);
  }
}

/** A question file or an answer that breaks the format; its message says what is wrong and how to fix it. */
export class BlindQuestionError extends Error {
  /** @param {string} message */
  constructor(message) {
    super(message);
    this.name = "BlindQuestionError";
  }
}

/**
 * The module texts (`blind_question.json`), read on the call that needs it.
 * @returns {Record<string, any>}
 */
function _data() {
  return /** @type {Record<string, any>} */ (read(join(TREE_ROOT, "tools", "model_routing", "blind_question.json")));
}

/**
 * Raise `BlindQuestionError` with the stored one-line message, filled with the computed values.
 * @param {string} textKey
 * @param {Record<string, string>} values
 * @returns {never}
 */
function _raise(textKey, values) {
  throw new BlindQuestionError(fill(_data().errors[textKey], values));
}

/**
 * Refuse any line of the whole file that shows the recommendation, naming its line number.
 * @param {string[]} lines
 * @returns {void}
 */
function _refuseRecommendation(lines) {
  const markers = /** @type {string[]} */ (_data().recommendation_markers);
  lines.forEach((line, index) => {
    const lowered = pyLower(line);
    for (const marker of markers) {
      if (lowered.includes(pyLower(marker))) {
        _raise("recommendation_shown", { number: String(index + 1), marker });
      }
    }
  });
}

/**
 * Split the file's lines under the three known headings, keeping each line's number.
 *
 * A heading the module does not know ends the section before it; its lines are dropped. A known
 * heading that appears twice is refused: the file then has no single section to read.
 * @param {string[]} lines
 * @returns {[Record<string, [number, string][]>, Set<string>]}
 */
function _sections(lines) {
  /** @type {Record<string, [number, string][]>} */
  const sections = { question: [], options: [], context: [] };
  /** @type {Set<string>} */
  const seen = new Set();
  /** @type {string | null} */
  let current = null;
  lines.forEach((line, index) => {
    const heading = pyStrip(line);
    if (!heading.startsWith("## ")) {
      if (current !== null) {
        sections[current].push([index + 1, line]);
      }
      return;
    }
    const name = Object.hasOwn(HEADINGS, heading) ? HEADINGS[heading] : null;
    if (name === null) {
      current = null;
    } else if (seen.has(name)) {
      _raise("duplicate_section", { section: heading });
    } else {
      seen.add(name);
      current = name;
    }
  });
  return [sections, seen];
}

/**
 * The section's text: its lines, edge blank lines dropped.
 * @param {[number, string][]} entries
 * @returns {string}
 */
function _sectionBody(entries) {
  const body = [...entries];
  while (body.length > 0 && pyStrip(body[0][1]) === "") {
    body.shift();
  }
  while (body.length > 0 && pyStrip(body[body.length - 1][1]) === "") {
    body.pop();
  }
  return body.map(([, line]) => line).join("\n");
}

/**
 * The `## Options` items, in file order; every line must be one, two or more must exist, no
 * letter may repeat.
 * @param {[number, string][]} entries
 * @returns {Option[]}
 */
function _parseOptions(entries) {
  /** @type {Option[]} */
  const options = [];
  /** @type {Set<string>} */
  const letters = new Set();
  for (const [number, line] of entries) {
    if (pyStrip(line) === "") {
      continue;
    }
    const match = OPTION_ITEM.exec(line);
    if (match === null) {
      _raise("option_item", { number: String(number) });
    }
    const letter = match[1];
    const text = pyStrip(match[2]);
    if (letters.has(letter)) {
      _raise("option_letter_repeated", { letter, number: String(number) });
    }
    letters.add(letter);
    options.push(new Option({ letter, text }));
  }
  if (options.length < MINIMUM_OPTIONS) {
    _raise("options_too_few", { count: String(options.length) });
  }
  return options;
}

/**
 * Parse a question file into a `Question`.
 *
 * The file is Markdown: a non-empty `## Question`, `## Options` items of the form
 * `- (letter) text` (two or more, each with its own lower-case letter) and an optional
 * `## Context`. Raises `BlindQuestionError` for a missing or empty section, fewer than two
 * options, a repeated letter, a line that is not an option item, or any line of the whole file
 * that shows the recommendation (the message gives its line number).
 * @param {string} text
 * @returns {Question}
 */
export function parseQuestion(text) {
  const lines = pySplitlines(text);
  _refuseRecommendation(lines);
  const [sections, seen] = _sections(lines);
  if (!seen.has("question")) {
    _raise("question_missing", {});
  }
  const questionText = _sectionBody(sections.question);
  if (questionText === "") {
    _raise("question_empty", {});
  }
  if (!seen.has("options")) {
    _raise("options_missing", {});
  }
  return new Question({
    text: questionText,
    options: _parseOptions(sections.options),
    context: _sectionBody(sections.context),
  });
}

/**
 * The prompt for the independent reader, from the stored template.
 *
 * It states the reader's independence, the duty to choose exactly one option or say none fits,
 * and the two-line answer protocol; the options go in the file's order.
 * @param {Question} question
 * @returns {string}
 */
export function buildPrompt(question) {
  const data = _data();
  const context = pyStrip(question.context) || data.no_context;
  const options = question.options.map((option) => `- (${option.letter}) ${option.text}`).join("\n");
  return fill(data.prompt, { question: question.text, options, context });
}

/**
 * The value of the last line starting with `tag`, or null when no line carries it.
 * @param {string} text
 * @param {string} tag
 * @returns {string | null}
 */
function _lastTagged(text, tag) {
  /** @type {string | null} */
  let value = null;
  for (const line of pySplitlines(text)) {
    if (line.startsWith(tag)) {
      value = pyStrip(line.slice(tag.length));
    }
  }
  return value;
}

/**
 * One space for every run of white space, edges removed; the only comparison the material gets.
 * @param {string} text
 * @returns {string}
 */
function _collapse(text) {
  return pySplit(text).join(" ");
}

/**
 * The quote's side of the comparison: the collapse, plus one pair of surrounding quotation marks
 * removed.
 * @param {string} text
 * @returns {string}
 */
function _normalizeQuote(text) {
  let collapsed = _collapse(text);
  const chars = Array.from(collapsed);
  if (chars.length > 0 && chars[0] === chars[chars.length - 1] && (chars[0] === '"' || chars[0] === "'")) {
    collapsed = chars.slice(1, -1).join("");
  }
  return pyStrip(collapsed);
}

/**
 * Whether the normalized quote occurs in the collapsed question text, an option's text or the
 * context.
 * @param {string} quote
 * @param {Question} question
 * @returns {boolean}
 */
function _quoteFound(quote, question) {
  const needle = _normalizeQuote(quote);
  const materials = [question.text, ...question.options.map((option) => option.text), question.context];
  return materials.some((material) => _collapse(material).includes(needle));
}

/**
 * The chosen letter: `none` gives the empty letter; a parenthesised letter must be one of the
 * options.
 * @param {string} value
 * @param {Question} question
 * @returns {string}
 */
function _answerLetter(value, question) {
  if (value === NONE) {
    return "";
  }
  const match = PARENTHESISED_LETTER.exec(value);
  if (match === null) {
    _raise("answer_format", { value });
  }
  const letter = match[1];
  if (!question.options.some((option) => option.letter === letter)) {
    const available = question.options.map((option) => option.letter).join(", ");
    _raise("answer_letter_unknown", { letter, available });
  }
  return letter;
}

/**
 * Read the reader's answer: the last `ANSWER:` line and the last `QUOTE:` line.
 *
 * Raises `BlindQuestionError` when there is no ANSWER line, when the letter is not one of the
 * question's options, when a chosen letter carries no quote — empty after normalization counts as
 * none — or when the quote is not found in the question text, an option's text or the context.
 * The comparison collapses runs of white space on both sides and removes one pair of surrounding
 * quotation marks from the quote only; nothing else is forgiven.
 * @param {string} text
 * @param {Question} question
 * @returns {Answer}
 */
export function parseAnswer(text, question) {
  const answerValue = _lastTagged(text, "ANSWER:");
  if (answerValue === null) {
    _raise("answer_missing", {});
  }
  const letter = _answerLetter(answerValue, question);
  const quote = _lastTagged(text, "QUOTE:") ?? "";
  if (letter !== "" && _normalizeQuote(quote) === "") {
    _raise("quote_missing", { letter });
  }
  if (quote !== "" && !_quoteFound(quote, question)) {
    _raise("quote_not_in_material", {});
  }
  return new Answer({ letter, quote });
}
