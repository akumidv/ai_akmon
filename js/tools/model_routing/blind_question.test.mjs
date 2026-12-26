/**
 * node:test for `js/tools/model_routing/blind_question.mjs` — the Python module is the spec: the
 * same refusals, the same prompt, the same answer protocol. Where Python and JavaScript differ by
 * nature the twin does what Python does (`pySplitlines`, `pySplit`, `pyLower`), and each of the
 * four differences has a test here or at the `second_opinion` level (the non-UTF-8 file).
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { BlindQuestionError, buildPrompt, parseAnswer, parseQuestion } from "./blind_question.mjs";

const FILE = "## Question\n\nWhich way?\n\n## Options\n\n- (a) left\n- (b) right\n";

/**
 * `parseQuestion` refuses `text` with a `BlindQuestionError` whose message matches `pattern`.
 * @param {string} text
 * @param {RegExp} pattern
 */
function refuses(text, pattern) {
  assert.throws(
    () => parseQuestion(text),
    (error) => {
      assert.ok(error instanceof BlindQuestionError);
      assert.match(error.message, pattern);
      return true;
    },
  );
}

test("parseQuestion reads the three sections, options in file order, context empty when absent", () => {
  const question = parseQuestion(FILE);
  assert.equal(question.text, "Which way?");
  assert.deepEqual(
    question.options.map((option) => [option.letter, option.text]),
    [
      ["a", "left"],
      ["b", "right"],
    ],
  );
  assert.equal(question.context, "");
  const ordered = parseQuestion("## Question\n\nQ\n\n## Options\n\n- (b) right\n- (a) left\n");
  assert.deepEqual(
    ordered.options.map((option) => option.letter),
    ["b", "a"],
  );
  assert.equal(parseQuestion(`${FILE}\n## Context\n\nctx\n`).context, "ctx");
});

test("parseQuestion refuses a missing or empty section", () => {
  refuses("## Options\n- (a) left\n- (b) right\n", /no '## Question'/);
  refuses("## Question\n\n## Options\n- (a) left\n- (b) right\n", /empty/);
  refuses("## Question\nQ\n", /no '## Options'/);
});

test("parseQuestion refuses fewer than two options, a repeated letter and a line that is not an item", () => {
  refuses("## Question\nQ\n\n## Options\n- (a) only\n", /fewer than the two/);
  refuses("## Question\nQ\n\n## Options\n- (b) one\n- (b) two\n", /\(b\)/);
  refuses("## Question\nQ\n\n## Options\n- (A) upper\n- (b) right\n", /option item/);
});

test("parseQuestion refuses a recommendation line with its line number, in any case", () => {
  refuses("## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\nI recommend (b).\n", /line 8/);
  refuses("## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\nRECOMMENDED: (b)\n", /line 8/);
});

test("lower(): the Cyrillic marker is refused in any case", () => {
  refuses("## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\nРекомендую (b).\n", /line 8/);
  refuses("## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\nРЕКОМЕНДУЮ (b).\n", /line 8/);
});

test("splitlines(): Python's line breaks are the module's lines", () => {
  // \v is a line break for Python's splitlines and not for a plain String.split("\n").
  refuses("## Question\vQ\v\v## Options\v- (a) left\v- (b) right\v\vI recommend (b).\v", /line 8/);
});

test("buildPrompt states independence, the two-line protocol and the option order", () => {
  const question = parseQuestion("## Question\n\nWhich way?\n\n## Options\n\n- (b) right\n- (a) left\n");
  const prompt = buildPrompt(question);
  assert.ok(prompt.includes("independent"));
  assert.ok(prompt.includes("exactly one option"));
  assert.ok(prompt.includes("ANSWER: (<letter>)"));
  assert.ok(prompt.includes("ANSWER: none"));
  assert.ok(prompt.includes("QUOTE:"));
  assert.ok(prompt.indexOf("(b) right") < prompt.indexOf("(a) left"));
  assert.ok(!/recommend/i.test(prompt));
  assert.ok(buildPrompt(parseQuestion(FILE)).includes("(no context given)"));
});

test("buildPrompt drops the white space at the edges of the context, as Python's strip does", () => {
  const prompt = buildPrompt(parseQuestion(`${FILE}\n## Context\n\n\u00a0The road.\u2003\n`));
  assert.ok(prompt.includes("Context:\nThe road.\n"));
});

test("parseAnswer reads the chosen letter and its quote, and accepts none", () => {
  const question = parseQuestion(FILE);
  const answer = parseAnswer("Reasoning.\nANSWER: (b)\nQUOTE: right\n", question);
  assert.equal(answer.letter, "b");
  assert.equal(answer.quote, "right");
  assert.equal(parseAnswer("ANSWER: none\nQUOTE:\n", question).letter, "");
  assert.equal(parseAnswer("ANSWER: none\n", question).quote, "");
});

test("parseAnswer refuses a missing ANSWER line, a bad letter, a missing quote and an unsourced one", () => {
  const question = parseQuestion(FILE);
  assert.throws(() => parseAnswer("I think (a) is better.\n", question), /no 'ANSWER:' line/);
  assert.throws(() => parseAnswer("ANSWER: (z)\nQUOTE: Which way?\n", question), /\(z\)/);
  assert.throws(() => parseAnswer("ANSWER: (a)\nQUOTE:\n", question), /empty/);
  assert.throws(() => parseAnswer("ANSWER: (a)\nQUOTE: nowhere\n", question), /quote/);
  assert.throws(() => parseAnswer('ANSWER: (a)\nQUOTE: ""\n', question), /empty/);
  assert.throws(() => parseAnswer("ANSWER: (a)\nQUOTE: ' '\n", question), /empty/);
});

test("split(): Python's whitespace is what the quote comparison cuts on", () => {
  // \x85 (NEL) is white space for Python's split() and not for a plain String.split(); the
  // collapse must cut on it, so the quote below is found in the material.
  const question = parseQuestion("## Question\n\nAlpha beta\n\n## Options\n\n- (a) left\n- (b) right\n");
  assert.equal(parseAnswer("ANSWER: (a)\nQUOTE: Alpha\x85beta\n", question).letter, "a");
});

test("parseAnswer collapses white space, drops one pair of marks, and forgives nothing else", () => {
  const question = parseQuestion("## Question\n\nWhich  way\nis best?\n\n## Options\n\n- (a) left\n- (b) right\n");
  assert.equal(parseAnswer("ANSWER: (a)\nQUOTE: Which way is best?\n", question).letter, "a");
  const marked = parseAnswer('ANSWER: (a)\nQUOTE: "Which  way is best?"\n', question);
  assert.equal(marked.letter, "a");
  assert.equal(marked.quote, '"Which  way is best?"');
  assert.throws(() => parseAnswer("ANSWER: (a)\nQUOTE: which way is best?\n", question), /quote/);
  assert.throws(() => parseAnswer("ANSWER: (a)\nQUOTE: Which way is best.\n", question), /quote/);
});

test("parseAnswer finds a quote with marks left in the material", () => {
  const question = parseQuestion(
    "## Question\n\nQ\n\n## Options\n\n- (a) left\n- (b) right\n\n## Context\n\n'fast' or 'slow'\n",
  );
  assert.equal(parseAnswer("ANSWER: (a)\nQUOTE: 'fast' or\n", question).letter, "a");
  assert.equal(parseAnswer("ANSWER: (a)\nQUOTE: 'fast' or 'slow'\n", question).letter, "a");
});

test("parseAnswer reads the last ANSWER and QUOTE lines", () => {
  const question = parseQuestion(FILE);
  const answer = parseAnswer("ANSWER: (b)\nANSWER: (a)\nQUOTE: nowhere\nQUOTE: left\n", question);
  assert.equal(answer.letter, "a");
  assert.equal(answer.quote, "left");
});

test("BlindQuestionError is an Error named for the Python class", () => {
  const error = new BlindQuestionError("x");
  assert.ok(error instanceof Error);
  assert.equal(error.name, "BlindQuestionError");
});

test("the option item's white space is Python's set, not JavaScript's", () => {
  // U+FEFF is white space to JavaScript's `\s` and not to Python's; U+001F is the other way.
  refuses("## Question\nQ\n\n## Options\n\n-\uFEFF(a) left\n- (b) right\n", /option item/);
  assert.equal(parseQuestion("## Question\nQ\n\n## Options\n\n-\u001F(a) left\n- (b) right\n").options[0].letter, "a");
  assert.equal(
    parseQuestion("## Question\nQ\n\n## Options\n\n- (a) \uFEFFtext\n- (b) right\n").options[0].text,
    "\uFEFFtext",
  );
});

test("a letter outside the basic plane is read by code point, so it is an unknown letter", () => {
  const question = parseQuestion(FILE);
  assert.throws(
    () => parseAnswer("ANSWER: (\u{1F600})\nQUOTE: Which way?\n", question),
    (error) => {
      assert.ok(error instanceof BlindQuestionError);
      assert.match(error.message, /not one of the question's options/);
      return true;
    },
  );
});
