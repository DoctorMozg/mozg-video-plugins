"""Timestamps of a voice line: reading them, finding the words, and cutting them at a word."""

from __future__ import annotations

import pytest
from falkit.speech_split import SplitError, plan_split, read_alignment, words_of


def chunk(text: str, start: float = 0.0, step: float = 0.1) -> dict[str, object]:
    """One chunk where every character lasts `step` seconds, back to back."""
    begins = [round(start + index * step, 4) for index in range(len(text))]
    return {
        "characters": list(text),
        "character_start_times_seconds": begins,
        "character_end_times_seconds": [round(value + step, 4) for value in begins],
    }


class TestReading:
    def test_chunks_are_flattened_and_an_empty_chunk_is_allowed(self) -> None:
        empty: dict[str, object] = {
            "characters": [],
            "character_start_times_seconds": [],
            "character_end_times_seconds": [],
        }

        found = read_alignment([chunk("ab "), empty, chunk("cd", 0.3)])

        assert "".join(found.characters) == "ab cd"
        assert found.starts[3] == 0.3

    def test_a_single_chunk_object_is_read_like_a_list_of_one(self) -> None:
        assert read_alignment(chunk("ab")) == read_alignment([chunk("ab")])

    @pytest.mark.parametrize(
        "broken",
        [
            {"characters": ["a"], "character_start_times_seconds": [0.0]},
            {
                "characters": ["a", "b"],
                "character_start_times_seconds": [0.0],
                "character_end_times_seconds": [0.1, 0.2],
            },
            {
                "characters": ["a"],
                "character_start_times_seconds": [-0.1],
                "character_end_times_seconds": [0.1],
            },
            {
                "characters": ["a"],
                "character_start_times_seconds": [0.5],
                "character_end_times_seconds": [0.1],
            },
            {
                "characters": [1],
                "character_start_times_seconds": [0.0],
                "character_end_times_seconds": [0.1],
            },
        ],
        ids=["missing list", "unequal lengths", "negative", "end before start", "not text"],
    )
    def test_a_damaged_chunk_is_refused(self, broken: dict[str, object]) -> None:
        with pytest.raises(SplitError):
            read_alignment([broken])

    @pytest.mark.parametrize("document", [[], "text", 3, [3]])
    def test_a_document_that_is_no_chunk_is_refused(self, document: object) -> None:
        with pytest.raises(SplitError):
            read_alignment(document)


class TestWords:
    def test_words_carry_their_character_span_and_times(self) -> None:
        words = words_of(read_alignment(chunk("ab cd")))

        assert [(w.text, w.first, w.last) for w in words] == [("ab", 0, 1), ("cd", 3, 4)]
        assert (words[1].start, words[1].end) == (0.3, 0.5)

    def test_runs_of_spaces_and_edges_make_no_empty_words(self) -> None:
        words = words_of(read_alignment(chunk("  a   b ")))

        assert [w.text for w in words] == ["a", "b"]


class TestPlan:
    def test_the_cut_is_the_middle_of_the_pause_before_the_word(self) -> None:
        alignment = read_alignment(
            [
                {
                    "characters": list("ab cd"),
                    "character_start_times_seconds": [0.0, 0.1, 0.2, 0.5, 0.6],
                    "character_end_times_seconds": [0.1, 0.2, 0.5, 0.6, 0.7],
                }
            ]
        )

        plan = plan_split(alignment, 2)

        assert plan.cut == 0.35
        assert plan.gap == 0.3
        assert "".join(plan.first.characters) == "ab"
        assert "".join(plan.second.characters) == "cd"

    def test_the_second_part_is_shifted_and_the_first_is_capped_at_the_cut(self) -> None:
        plan = plan_split(read_alignment(chunk("ab cd")), 2)

        assert plan.cut == 0.25
        assert plan.first.ends == (0.1, 0.2)
        assert plan.second.starts == (0.05, 0.15)
        assert plan.second.ends == (0.15, 0.25)

    def test_a_character_that_starts_before_the_cut_is_clipped_at_zero(self) -> None:
        alignment = read_alignment(
            [
                {
                    "characters": list("a b"),
                    "character_start_times_seconds": [0.0, 0.1, 0.1],
                    "character_end_times_seconds": [0.3, 0.2, 0.4],
                }
            ]
        )

        plan = plan_split(alignment, 2)

        assert min(plan.second.starts) == 0.0
        assert plan.gap < 0

    def test_trailing_spaces_of_the_first_part_are_dropped(self) -> None:
        plan = plan_split(read_alignment(chunk("ab   cd")), 2)

        assert "".join(plan.first.characters) == "ab"

    def test_the_parts_are_written_as_a_single_chunk_list(self) -> None:
        document = plan_split(read_alignment(chunk("ab cd")), 2).second.document()

        assert document == [
            {
                "characters": ["c", "d"],
                "character_start_times_seconds": [0.05, 0.15],
                "character_end_times_seconds": [0.15, 0.25],
            }
        ]

    @pytest.mark.parametrize("word", [1, 0, 4, -1])
    def test_a_word_outside_two_to_the_count_is_refused(self, word: int) -> None:
        with pytest.raises(ValueError, match="at_word"):
            plan_split(read_alignment(chunk("a b c")), word)

    def test_a_line_of_one_word_cannot_be_split(self) -> None:
        with pytest.raises(SplitError, match="cannot be split"):
            plan_split(read_alignment(chunk("alone")), 2)
