"""Tests for the blind question module (``tools/model_routing/blind_question.py``).

One test per rule of the brief's Decided section: the question file's shape and its refusals
(missing or empty sections, fewer than two options, a repeated letter, a line that is not an
option item, the recommendation markers in both languages with the line number), the prompt's
independence statement and two-line protocol and its option order, and the answer protocol
(the last ANSWER/QUOTE lines, letter membership, quote presence — empty after normalization
refused for a chosen letter — and the quote's source compared with collapsed white space on
both sides and one pair of surrounding quotation marks removed from the quote only).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import blind_question
import pytest
from blind_question import (
    Answer,
    BlindQuestionError,
    Option,
    Question,
    build_prompt,
    parse_answer,
    parse_question,
)

from common import jsondata


def _file(
    question: str = "Which way?", options: tuple[str, ...] = ("- (a) left", "- (b) right"), context: str | None = None
) -> str:
    lines = ["## Question", "", question, "", "## Options", "", *options]
    if context is not None:
        lines += ["", "## Context", "", context]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# the decided shapes: the dataclasses, their frozen-ness and the error type
# --------------------------------------------------------------------------------------


def test_the_dataclasses_carry_the_decided_fields():
    option = Option("a", "left")
    question = Question("q", (option,), "ctx")
    answer = Answer("a", "quote")
    assert (option.letter, option.text) == ("a", "left")
    assert (question.text, question.options, question.context) == ("q", (option,), "ctx")
    assert (answer.letter, answer.quote) == ("a", "quote")


def test_the_dataclasses_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Option("a", "left").letter = "b"


def test_blind_question_error_is_a_value_error():
    assert issubclass(BlindQuestionError, ValueError)


# --------------------------------------------------------------------------------------
# parse_question: the file's shape, the refusals, the recommendation markers
# --------------------------------------------------------------------------------------


def test_parse_question_reads_the_three_sections():
    question = parse_question(_file(question="Which way?", context="ctx"))
    assert question.text == "Which way?"
    assert question.options == (Option("a", "left"), Option("b", "right"))
    assert question.context == "ctx"


def test_parse_question_keeps_the_option_order_and_leaves_context_empty():
    question = parse_question(_file(options=("- (b) right", "- (a) left")))
    assert [option.letter for option in question.options] == ["b", "a"]
    assert question.context == ""


def test_parse_question_refuses_a_missing_question_section():
    with pytest.raises(BlindQuestionError, match="no '## Question'"):
        parse_question("## Options\n- (a) left\n- (b) right\n")


def test_parse_question_refuses_an_empty_question_section():
    with pytest.raises(BlindQuestionError, match="empty"):
        parse_question("## Question\n\n## Options\n- (a) left\n- (b) right\n")


def test_parse_question_refuses_a_missing_options_section():
    with pytest.raises(BlindQuestionError, match="no '## Options'"):
        parse_question("## Question\nWhich way?\n")


def test_parse_question_refuses_fewer_than_two_options():
    with pytest.raises(BlindQuestionError, match="fewer than the two"):
        parse_question("## Question\nQ\n\n## Options\n- (a) only\n")


def test_parse_question_refuses_a_repeated_letter():
    with pytest.raises(BlindQuestionError, match=r"\(b\)"):
        parse_question("## Question\nQ\n\n## Options\n- (b) one\n- (b) two\n")


def test_parse_question_refuses_an_option_line_that_is_not_an_item():
    with pytest.raises(BlindQuestionError, match="option item"):
        parse_question(_file(options=("- (A) upper", "- (b) right")))


def test_parse_question_refuses_a_recommendation_line_with_its_line_number():
    text = "## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\nI recommend (b).\n"
    with pytest.raises(BlindQuestionError, match="line 8"):
        parse_question(text)


def test_parse_question_refuses_the_russian_recommendation_marker():
    russian = "Рекомендую вариант (b)."
    text = "## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\n" + russian + "\n"
    with pytest.raises(BlindQuestionError, match="line 8"):
        parse_question(text)


def test_parse_question_refuses_the_marker_in_any_case():
    text = "## Question\nQ\n\n## Options\n- (a) left\n- (b) right\n\nRECOMMENDED: (b)\n"
    with pytest.raises(BlindQuestionError, match="line 8"):
        parse_question(text)


def test_error_messages_are_one_line():
    with pytest.raises(BlindQuestionError) as excinfo:
        parse_question("## Question\nQ\n")
    assert "\n" not in str(excinfo.value)


# --------------------------------------------------------------------------------------
# build_prompt: independence, the two-line protocol, the option order, the context
# --------------------------------------------------------------------------------------


def test_build_prompt_states_independence_and_the_two_line_protocol():
    prompt = build_prompt(parse_question(_file()))
    assert "independent" in prompt
    assert "exactly one option" in prompt
    assert "ANSWER: (<letter>)" in prompt
    assert "ANSWER: none" in prompt
    assert "QUOTE:" in prompt


def test_build_prompt_lists_the_options_in_file_order():
    prompt = build_prompt(parse_question(_file(options=("- (b) right", "- (a) left"))))
    assert prompt.index("(b) right") < prompt.index("(a) left")


def test_build_prompt_fills_the_context_and_replaces_a_missing_one():
    assert "ctx text" in build_prompt(parse_question(_file(context="ctx text")))
    assert "(no context given)" in build_prompt(parse_question(_file()))


def test_build_prompt_holds_none_of_the_recommendation_markers():
    data = jsondata.read(Path(blind_question.__file__).parent / "blind_question.json")
    prompt = build_prompt(parse_question(_file())).lower()
    assert all(marker.lower() not in prompt for marker in data["recommendation_markers"])


# --------------------------------------------------------------------------------------
# parse_answer: the last two lines, the letter, the quote and its source
# --------------------------------------------------------------------------------------


def test_parse_answer_reads_the_chosen_letter_and_its_quote():
    question = parse_question(_file())
    answer = parse_answer("Reasoning first.\nANSWER: (a)\nQUOTE: Which way?\n", question)
    assert answer == Answer("a", "Which way?")


def test_parse_answer_accepts_none_with_an_empty_or_no_quote():
    question = parse_question(_file())
    assert parse_answer("ANSWER: none\nQUOTE:\n", question) == Answer("", "")
    assert parse_answer("ANSWER: none\n", question) == Answer("", "")


def test_parse_answer_refuses_an_answer_without_an_answer_line():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError, match="no 'ANSWER:' line"):
        parse_answer("I think (a) is better.\n", question)


def test_parse_answer_refuses_a_letter_that_is_not_an_option():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError, match=r"\(z\)"):
        parse_answer("ANSWER: (z)\nQUOTE: Which way?\n", question)


def test_parse_answer_refuses_a_chosen_letter_without_a_quote():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError, match="empty"):
        parse_answer("ANSWER: (a)\nQUOTE:\n", question)


def test_parse_answer_refuses_a_chosen_letter_whose_quote_is_empty_after_normalization():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError, match="empty"):
        parse_answer('ANSWER: (a)\nQUOTE: ""\n', question)
    with pytest.raises(BlindQuestionError, match="empty"):
        parse_answer("ANSWER: (a)\nQUOTE: ' '\n", question)


def test_parse_answer_refuses_a_quote_that_is_not_in_the_material():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError, match="quote"):
        parse_answer("ANSWER: (a)\nQUOTE: nowhere in the file\n", question)


def test_parse_answer_finds_the_quote_in_an_option_or_the_context():
    question = parse_question(_file(context="ctx words here"))
    assert parse_answer("ANSWER: (a)\nQUOTE: left\n", question).letter == "a"
    assert parse_answer("ANSWER: (a)\nQUOTE: ctx words here\n", question).letter == "a"


def test_parse_answer_finds_a_quote_with_marks_left_in_the_material():
    question = parse_question(_file(context="'fast' or 'slow'"))
    assert parse_answer("ANSWER: (a)\nQUOTE: 'fast' or\n", question).letter == "a"
    assert parse_answer("ANSWER: (a)\nQUOTE: 'fast' or 'slow'\n", question).letter == "a"


def test_parse_answer_collapses_runs_of_white_space():
    question = parse_question(_file(question="Which  way\nis best?"))
    assert parse_answer("ANSWER: (a)\nQUOTE: Which way is best?\n", question).letter == "a"


def test_parse_answer_removes_one_pair_of_surrounding_quotation_marks():
    question = parse_question(_file())
    assert parse_answer('ANSWER: (a)\nQUOTE: "Which way?"\n', question).quote == '"Which way?"'
    assert parse_answer("ANSWER: (a)\nQUOTE: 'Which way?'\n", question).quote == "'Which way?'"


def test_parse_answer_forgives_nothing_else():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError):
        parse_answer("ANSWER: (a)\nQUOTE: which way?\n", question)
    with pytest.raises(BlindQuestionError):
        parse_answer("ANSWER: (a)\nQUOTE: Which way.\n", question)


def test_parse_answer_reads_the_last_answer_and_quote_lines():
    question = parse_question(_file())
    text = "ANSWER: (b)\nANSWER: (a)\nQUOTE: nowhere\nQUOTE: left\n"
    assert parse_answer(text, question) == Answer("a", "left")


def test_parse_answer_refuses_an_answer_value_that_is_neither_none_nor_parenthesised():
    question = parse_question(_file())
    with pytest.raises(BlindQuestionError):
        parse_answer("ANSWER: a\nQUOTE: left\n", question)
    with pytest.raises(BlindQuestionError):
        parse_answer("ANSWER:\nQUOTE: left\n", question)
