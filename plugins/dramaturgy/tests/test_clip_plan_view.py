"""The clip plan as text: the numbers it was made with, then the clips of each scene."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from catalog_edits import with_generator
from clip_docs import PlanOf, beat, counted_scene, layout, scene
from dramakit.catalog import Catalog
from dramakit.clip_plan_view import TITLE_LIMIT, plan_text

TextOf = Callable[..., str]

HEADLINE = (
    "plan.json: clip plan for seedance-2.5@1 (clips of 4 to 30 s, 4 s a beat, scenes up to 60 s)"
)
CUT_NOTE = (
    "lasts 61 s, past the 60 s a scene may last; planned as 2 scenes joined by continuous "
    "transitions, cut between beats"
)


@pytest.fixture
def text_of(plan_of: PlanOf) -> TextOf:
    """The text of the plan of the example package with edits, as `plan_of` takes them."""

    def text(*args: object, **kwargs: object) -> str:
        return plan_text(plan_of(*args, **kwargs), "plan.json")

    return text


def lines_of(text: str) -> list[str]:
    return text.split("\n")


class TestExample:
    def test_the_example_as_text(self, text_of: TextOf) -> None:
        assert lines_of(text_of()) == [
            HEADLINE,
            "",
            "sc1  The pier at dawn",
            "  8 s, 1 beat: 1 clip: 8 s (1 beat)",
            "",
            "sc2  The boat leaves",
            "  8 s, 1 beat: 1 clip: 8 s (1 beat)",
            "",
            "2 clips for 16 s, against a runtime of 16 s; 0 notes",
        ]

    def test_the_text_does_not_end_with_a_line_break(self, text_of: TextOf) -> None:
        assert not text_of().endswith("\n")

    def test_the_headline_gives_the_numbers_the_plan_was_laid_out_with(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, beat_price_s=2.5, scene_limit_s=45.5)

        headline = lines_of(plan_text(plan_of(catalog=catalog), "plan.json"))[0]

        assert headline == (
            "plan.json: clip plan for seedance-2.5@1 (clips of 4 to 30 s, 2.5 s a beat, scenes "
            "up to 45.5 s)"
        )


class TestScenes:
    def test_the_clips_of_a_scene_are_listed_with_their_beats(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 9, 40)))

        assert "  40 s, 9 beats: 2 clips: 20 s (5 beats) + 20 s (4 beats)" in lines_of(text)

    def test_a_scene_cut_in_parts_lists_each_part(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 0, 61)))

        assert lines_of(text)[2:7] == [
            "a",
            "  61 s, 0 beats, in 2 scenes:",
            "    part 1 of 2: 31 s, 0 beats: 2 clips: 16 s (0 beats) + 15 s (0 beats)",
            "    part 2 of 2: 30 s, 0 beats: 1 clip: 30 s (0 beats)",
            f"  ! {CUT_NOTE}",
        ]

    def test_a_scene_with_a_fractional_duration_says_what_the_package_gave(
        self, text_of: TextOf
    ) -> None:
        text = text_of(layout(counted_scene("a", 3, 41.4)))

        assert "  41 s (duration_s 41.4), 3 beats: 2 clips: 21 s (2 beats) + 20 s (1 beat)" in (
            lines_of(text)
        )

    def test_a_scene_with_a_whole_duration_says_nothing_of_where_it_came_from(
        self, text_of: TextOf
    ) -> None:
        assert "duration_s" not in text_of(layout(counted_scene("a", 3, 41)))

    def test_a_scene_timed_by_its_beats_says_so(self, text_of: TextOf) -> None:
        edits = layout(scene("a", ("b1", "b2")), beats=[beat("b1", 3, 8), beat("b2", 8, 14.5)])

        assert "  12 s (from the times of its beats, 11.5 s), 2 beats: 1 clip: 12 s (2 beats)" in (
            lines_of(text_of(edits))
        )

    def test_a_scene_short_of_seconds_says_how_many(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 5, 12)))

        assert lines_of(text)[2:5] == [
            "a",
            "  12 s, 5 beats: 1 clip: 20 s (5 beats)",
            "  ! lasts 12 s, 8 s short of the 20 s needed for 5 beats at 4 s a beat in clips of "
            "4 to 30 s",
        ]

    def test_a_scene_left_out_has_its_title_and_why_but_no_clips(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 2, None)))

        assert lines_of(text)[2:4] == [
            "a",
            "  ! has no duration_s and no beat with a time, so there are no seconds to lay clips "
            "over",
        ]

    def test_a_scene_with_a_title_has_it_after_its_id(self, text_of: TextOf) -> None:
        text = text_of(layout(scene("a", (), 10, "Dawn")))

        assert "a  Dawn" in lines_of(text)

    def test_a_scene_with_no_title_has_just_its_id(self, text_of: TextOf) -> None:
        assert "a" in lines_of(text_of(layout(scene("a", (), 10))))

    def test_a_long_title_is_cut_short(self, text_of: TextOf) -> None:
        text = text_of(layout(scene("a", (), 10, "T" * 100)))

        assert f"a  {'T' * (TITLE_LIMIT - 3)}..." in lines_of(text)


class TestTotals:
    def test_the_last_line_adds_up_clips_seconds_and_notes(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 0, 10), counted_scene("b", 5, 12)))

        assert lines_of(text)[-1] == (
            "2 clips for 30 s (the scenes give 22 s), against a runtime of 16 s; 1 note"
        )

    def test_one_clip_and_one_note_are_in_the_singular(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 0, 3)))

        assert lines_of(text)[-1] == (
            "1 clip for 4 s (the scenes give 3 s), against a runtime of 16 s; 1 note"
        )

    def test_scenes_cut_on_bars_give_their_own_sum_beside_the_whole_seconds_of_the_clips(
        self, text_of: TextOf
    ) -> None:
        # At 120 bpm a bar is 2 s; scenes of 3.75 and 4.25 bars round to 8 s and 9 s of clips.
        text = text_of(layout(counted_scene("a", 1, 7.5), counted_scene("b", 1, 8.5)))

        assert lines_of(text)[-1] == (
            "2 clips for 17 s (the scenes give 16 s), against a runtime of 16 s; 0 notes"
        )

    def test_scenes_of_whole_seconds_give_no_second_sum(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 1, 8), counted_scene("b", 1, 8)))

        assert lines_of(text)[-1] == "2 clips for 16 s, against a runtime of 16 s; 0 notes"

    def test_a_scene_left_out_adds_its_note_but_no_clip(self, text_of: TextOf) -> None:
        text = text_of(layout(counted_scene("a", 2, None)))

        assert lines_of(text)[-1] == "0 clips for 0 s, against a runtime of 16 s; 1 note"


class TestFootage:
    def test_a_footage_plan_is_a_headline_and_why_there_is_nothing(self, text_of: TextOf) -> None:
        assert lines_of(text_of(base="kitchen")) == [
            "plan.json: no clips planned for a footage brief",
            "! the brief is in footage mode: its shots are cuts from the footage, so there are no "
            "generated clips to plan",
        ]


class TestInput:
    @pytest.mark.parametrize("source", ["", "   ", 3, None])
    def test_a_source_that_is_not_text_is_refused(self, plan_of: PlanOf, source: object) -> None:
        with pytest.raises(ValueError, match="source must be a non-empty text"):
            plan_text(plan_of(), source)  # type: ignore[arg-type]
