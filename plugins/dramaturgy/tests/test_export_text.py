"""The pieces of wording the prompts are made of."""

from __future__ import annotations

import pytest
from dramakit.export_frame import Frame, FrameError, frame_of
from dramakit.export_text import (
    capitalised,
    comma_list,
    mid_sentence,
    one_line_text,
    optional_sentence,
    pronoun,
    sentence,
    text_or_none,
    tidy_number,
    tokens_phrase,
)
from export_docs import NO_WORDS


class TestTextOrNone:
    @pytest.mark.parametrize("text", NO_WORDS)
    def test_a_text_with_nothing_in_it_says_nothing(self, text: str | None) -> None:
        assert text_or_none(text) is None

    @pytest.mark.parametrize(
        ("text", "line"), [("rope", "rope"), ("  rope \n scrapes\t", "rope scrapes")]
    )
    def test_a_text_with_words_is_folded_to_one_line(self, text: str, line: str) -> None:
        assert text_or_none(text) == line


class TestOptionalSentence:
    @pytest.mark.parametrize(
        ("text", "label", "lines"),
        [
            ("The rope is coiled", None, ["The rope is coiled."]),
            ("the rope is coiled", "Ending state", ["Ending state: the rope is coiled."]),
            ("  folded \n up ", "Mood", ["Mood: folded up."]),
            ("Already closed.", "Note", ["Note: Already closed."]),
        ],
    )
    def test_a_text_with_words_is_one_sentence_led_by_its_label(
        self, text: str, label: str | None, lines: list[str]
    ) -> None:
        assert optional_sentence(text, label) == lines

    @pytest.mark.parametrize("label", [None, "Ending state"])
    @pytest.mark.parametrize("text", NO_WORDS)
    def test_a_text_with_no_words_is_no_sentence_whatever_its_label(
        self, text: str | None, label: str | None
    ) -> None:
        assert optional_sentence(text, label) == []


class TestSentence:
    @pytest.mark.parametrize(
        ("text", "closed"),
        [
            ("The sun clears the mist", "The sun clears the mist."),
            ("Already closed.", "Already closed."),
            ("Is it closed?", "Is it closed?"),
            ("Stop!", "Stop!"),
            ("Trailing off\N{HORIZONTAL ELLIPSIS}", "Trailing off\N{HORIZONTAL ELLIPSIS}"),
            ("  two   lines\n of text ", "two lines of text."),
        ],
    )
    def test_a_text_becomes_one_closed_line(self, text: str, closed: str) -> None:
        assert sentence(text) == closed

    def test_a_text_on_many_lines_is_folded_to_one(self) -> None:
        assert one_line_text("a\n\tb   c") == "a b c"


class TestListsAndNames:
    @pytest.mark.parametrize(
        ("parts", "joined"),
        [
            (["male", "late 50s", "grey hair"], "male, late 50s, grey hair"),
            (["male", None, "", "  ", "grey  hair"], "male, grey hair"),
            ([], ""),
        ],
    )
    def test_the_parts_that_say_something_are_joined_by_commas(
        self, parts: list[str | None], joined: str
    ) -> None:
        assert comma_list(parts) == joined

    @pytest.mark.parametrize(
        ("tokens", "phrase", "word"),
        [
            (["@Image1"], "@Image1", "it"),
            (["@Image1", "@Image2"], "@Image1 and @Image2", "them"),
            (["@Image1", "@Image2", "@Image3"], "@Image1, @Image2 and @Image3", "them"),
        ],
    )
    def test_tokens_are_named_in_a_phrase_and_pointed_back_to_by_a_pronoun(
        self, tokens: list[str], phrase: str, word: str
    ) -> None:
        assert tokens_phrase(tokens) == phrase
        assert pronoun(len(tokens)) == word

    @pytest.mark.parametrize(
        ("name", "after_a_dot", "inside"),
        [
            ("The fisherman", "The fisherman", "the fisherman"),
            ("the narrator", "The narrator", "the narrator"),
            ("Small blue boat", "Small blue boat", "Small blue boat"),
            ("Theo", "Theo", "Theo"),
        ],
    )
    def test_a_name_is_set_at_the_start_of_a_sentence_and_inside_one(
        self, name: str, after_a_dot: str, inside: str
    ) -> None:
        assert capitalised(name) == after_a_dot
        assert mid_sentence(name) == inside


class TestNumbers:
    @pytest.mark.parametrize(
        ("value", "tidy"), [(16.0, 16), (3, 3), (0.5, 0.5), (24.0, 24), (23.976, 23.976)]
    )
    def test_a_whole_number_is_written_without_a_fraction(self, value: float, tidy: float) -> None:
        assert tidy_number(value) == tidy
        assert type(tidy_number(value)) is type(tidy)


class TestFrame:
    @pytest.mark.parametrize(
        ("resolution", "ratio", "frame", "tier"),
        [
            ("720p", "9:16", Frame(720, 1280), "720p"),
            ("720p", "16:9", Frame(1280, 720), "720p"),
            ("720p", "1:1", Frame(720, 720), "720p"),
            ("720p", "3:4", Frame(720, 960), "720p"),
            ("480p", "4:3", Frame(640, 480), "480p"),
            ("1080p", "21:9", Frame(2520, 1080), "1080p"),
            ("1080x1920", "9:16", Frame(1080, 1920), "1080p"),
            ("1920x1080", "16:9", Frame(1920, 1080), "1080p"),
        ],
    )
    def test_the_frame_of_a_brief(
        self, resolution: str, ratio: str, frame: Frame, tier: str
    ) -> None:
        found = frame_of(resolution, ratio)
        assert found == frame
        assert found.tier == tier

    def test_the_long_side_is_rounded_to_an_even_number(self) -> None:
        assert frame_of("500p", "9:16") == Frame(500, 888)

    @pytest.mark.parametrize(
        ("resolution", "ratio"),
        [("HD", "9:16"), ("720", "9:16"), ("0p", "9:16"), ("1080 x 1920", "9:16")],
    )
    def test_a_resolution_that_is_no_tier_and_no_size_is_refused(
        self, resolution: str, ratio: str
    ) -> None:
        with pytest.raises(FrameError, match="neither a size") as caught:
            frame_of(resolution, ratio)
        assert caught.value.field == "resolution"

    @pytest.mark.parametrize("ratio", ["wide", "0:5", "05:3", "9/16", ""])
    def test_a_tier_with_no_aspect_ratio_to_go_with_it_blames_the_ratio(self, ratio: str) -> None:
        with pytest.raises(FrameError, match="not two whole numbers") as caught:
            frame_of("720p", ratio)
        assert caught.value.field == "aspect_ratio"

    def test_a_size_needs_no_aspect_ratio(self) -> None:
        assert frame_of("1080x1920", "wide") == Frame(1080, 1920)
