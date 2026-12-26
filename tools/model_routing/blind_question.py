"""The blind question module: parse a question file, build the independent reader's prompt, read the answer.

A question for the owner can be given to a second reader that does not see the author's
recommendation. This module parses the question file (Markdown with ``## Question``,
``## Options`` and an optional ``## Context``), refuses any file whose lines show the
recommendation, builds the prompt that states the reader's independence and the two-line
answer protocol, and reads the answer back against the question's own material. It calls no
model. Every text shown to a person or a model lives in ``blind_question.json``; the code
holds only the format constants of the file and the answer protocol.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The tree root, so the shared ``common`` package resolves, as in second_opinion.py: it is
# reachable at the same tree-relative depth from the mounted tree and from the materialized
# ``<dev root>/.akmon/`` copy alike.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import jsondata

# The file's format constants: the three headings and the answer protocol's tags.
_QUESTION_HEADING = "## Question"
_OPTIONS_HEADING = "## Options"
_CONTEXT_HEADING = "## Context"
_HEADINGS = {_QUESTION_HEADING: "question", _OPTIONS_HEADING: "options", _CONTEXT_HEADING: "context"}
_OPTION_ITEM = re.compile(r"^-\s+\(([a-z])\)\s+(.+)$")
_MINIMUM_OPTIONS = 2
_PARENTHESISED_LETTER = re.compile(r"\((.)\)")
_ANSWER_TAG = "ANSWER:"
_QUOTE_TAG = "QUOTE:"
_NONE = "none"


@dataclass(frozen=True)
class Option:
    """One option of the question, as the file writes it: a lower-case letter and its text."""

    letter: str
    text: str


@dataclass(frozen=True)
class Question:
    """A parsed question file: the question, its options in file order, and its optional context."""

    text: str
    options: tuple[Option, ...]
    context: str


@dataclass(frozen=True)
class Answer:
    """The reader's answer: the chosen letter (empty when none was chosen) and its supporting quote."""

    letter: str
    quote: str


class BlindQuestionError(ValueError):
    """A question file or an answer that breaks the format; its message says what is wrong and how to fix it."""


def _data() -> dict:
    """The module texts (``blind_question.json``), read on the call that needs it."""
    return jsondata.read(Path(__file__).parent / "blind_question.json")


def _raise(text_key: str, **values: str | int) -> NoReturn:
    """Raise :class:`BlindQuestionError` with the stored one-line message, filled with the computed values."""
    raise BlindQuestionError(
        jsondata.fill(_data()["errors"][text_key], {key: str(value) for key, value in values.items()})
    )


def _refuse_recommendation(lines: list[str]) -> None:
    """Refuse any line of the whole file that shows the recommendation, naming its line number."""
    markers = _data()["recommendation_markers"]
    for number, line in enumerate(lines, start=1):
        lowered = line.lower()
        for marker in markers:
            if marker.lower() in lowered:
                _raise("recommendation_shown", number=number, marker=marker)


def _sections(lines: list[str]) -> tuple[dict[str, list[tuple[int, str]]], set[str]]:
    """Split the file's lines under the three known headings, keeping each line's number.

    A heading the module does not know ends the section before it; its lines are dropped. A
    known heading that appears twice is refused: the file then has no single section to read.
    """
    sections: dict[str, list[tuple[int, str]]] = {name: [] for name in _HEADINGS.values()}
    seen: set[str] = set()
    current: str | None = None
    for number, line in enumerate(lines, start=1):
        heading = line.strip()
        if not heading.startswith("## "):
            if current is not None:
                sections[current].append((number, line))
            continue
        name = _HEADINGS.get(heading)
        if name is None:
            current = None
        elif name in seen:
            _raise("duplicate_section", section=heading)
        else:
            seen.add(name)
            current = name
    return sections, seen


def _section_body(entries: list[tuple[int, str]]) -> str:
    """The section's text: its lines, edge blank lines dropped."""
    body = list(entries)
    while body and not body[0][1].strip():
        body.pop(0)
    while body and not body[-1][1].strip():
        body.pop()
    return "\n".join(line for _, line in body)


def _parse_options(entries: list[tuple[int, str]]) -> tuple[Option, ...]:
    """The ``## Options`` items, in file order; every line must be one, two or more must exist, no letter may repeat."""
    options: list[Option] = []
    letters: set[str] = set()
    for number, line in entries:
        if not line.strip():
            continue
        match = _OPTION_ITEM.match(line)
        if match is None:
            _raise("option_item", number=number)
        letter, option_text = match.group(1), match.group(2).strip()
        if letter in letters:
            _raise("option_letter_repeated", letter=letter, number=number)
        letters.add(letter)
        options.append(Option(letter, option_text))
    if len(options) < _MINIMUM_OPTIONS:
        _raise("options_too_few", count=len(options))
    return tuple(options)


def parse_question(text: str) -> Question:
    """Parse a question file into a :class:`Question`.

    The file is Markdown: a non-empty ``## Question``, ``## Options`` items of the form
    ``- (letter) text`` (two or more, each with its own lower-case letter) and an optional
    ``## Context``. Raises :class:`BlindQuestionError` for a missing or empty section, fewer
    than two options, a repeated letter, a line that is not an option item, or any line of the
    whole file that shows the recommendation (the message gives its line number).
    """
    lines = text.splitlines()
    _refuse_recommendation(lines)
    sections, seen = _sections(lines)
    if "question" not in seen:
        _raise("question_missing")
    question_text = _section_body(sections["question"])
    if not question_text:
        _raise("question_empty")
    if "options" not in seen:
        _raise("options_missing")
    return Question(question_text, _parse_options(sections["options"]), _section_body(sections["context"]))


def build_prompt(question: Question) -> str:
    """The prompt for the independent reader, from the stored template.

    It states the reader's independence, the duty to choose exactly one option or say none
    fits, and the two-line answer protocol; the options go in the file's order.
    """
    data = _data()
    context = question.context.strip() or data["no_context"]
    options = "\n".join(f"- ({option.letter}) {option.text}" for option in question.options)
    return jsondata.fill(data["prompt"], {"question": question.text, "options": options, "context": context})


def _last_tagged(text: str, tag: str) -> str | None:
    """The value of the last line starting with ``tag``, or None when no line carries it."""
    value: str | None = None
    for line in text.splitlines():
        if line.startswith(tag):
            value = line[len(tag) :].strip()
    return value


def _collapse(text: str) -> str:
    """One space for every run of white space, edges removed; the only comparison the material gets."""
    return " ".join(text.split())


def _normalize_quote(text: str) -> str:
    """The quote's side of the comparison: the collapse, plus one pair of surrounding quotation marks removed."""
    collapsed = _collapse(text)
    if collapsed[:1] and collapsed[:1] == collapsed[-1:] and collapsed[0] in "\"'":
        collapsed = collapsed[1:-1]
    return collapsed.strip()


def _quote_found(quote: str, question: Question) -> bool:
    """Whether the normalized quote occurs in the collapsed question text, an option's text or the context."""
    needle = _normalize_quote(quote)
    materials = [question.text, *(option.text for option in question.options), question.context]
    return any(needle in _collapse(material) for material in materials)


def _answer_letter(value: str, question: Question) -> str:
    """The chosen letter: ``none`` gives the empty letter; a parenthesised letter must be one of the options."""
    if value == _NONE:
        return ""
    match = _PARENTHESISED_LETTER.fullmatch(value)
    if match is None:
        _raise("answer_format", value=value)
    letter = match.group(1)
    available = ", ".join(option.letter for option in question.options)
    if letter not in {option.letter for option in question.options}:
        _raise("answer_letter_unknown", letter=letter, available=available)
    return letter


def parse_answer(text: str, question: Question) -> Answer:
    """Read the reader's answer: the last ``ANSWER:`` line and the last ``QUOTE:`` line.

    Raises :class:`BlindQuestionError` when there is no ANSWER line, when the letter is not one
    of the question's options, when a chosen letter carries no quote — empty after normalization
    counts as none — or when the quote is not found in the question text, an option's text or
    the context. The comparison collapses runs of white space on both sides and removes one pair
    of surrounding quotation marks from the quote only; nothing else is forgiven.
    """
    answer_value = _last_tagged(text, _ANSWER_TAG)
    if answer_value is None:
        _raise("answer_missing")
    letter = _answer_letter(answer_value, question)
    quote = _last_tagged(text, _QUOTE_TAG) or ""
    if letter and not _normalize_quote(quote):
        _raise("quote_missing", letter=letter)
    if quote and not _quote_found(quote, question):
        _raise("quote_not_in_material")
    return Answer(letter, quote)
