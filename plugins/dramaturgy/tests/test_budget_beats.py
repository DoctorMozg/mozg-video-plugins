"""The beat checks: anchors found in the script in beat order, and beats that tile the runtime."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from budget_docs import MakeSubject, Run, runner
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import one, paths

LEFT_QUOTE, RIGHT_QUOTE, EM_DASH, EN_DASH = chr(0x2018), chr(0x2019), chr(0x2014), chr(0x2013)
LEFT_DOUBLE, RIGHT_DOUBLE = chr(0x201C), chr(0x201D)
MODIFIER_APOSTROPHE = chr(0x02BC)

FIRST = "script.beats[0].anchor"
SECOND = "script.beats[1].anchor"
BOAT = "He steps into a small blue boat"
MIST = "Mist lies on flat water"


def script_of(first: str, last: str = BOAT) -> str:
    """A small Fountain script whose second beat anchors on `last`, after the `first` paragraph."""
    return f"EXT. A PIER - DAWN\n\n{first}\n\nEXT. THE WATER - DAWN\n\n{last}.\n"


def beats_anchored(
    *anchors: str | None,
) -> Callable[[list[dict[str, object]]], list[dict[str, object]]]:
    """An edit that makes one beat per anchor out of the second beat of the example."""

    def build(beats: list[dict[str, object]]) -> list[dict[str, object]]:
        return [
            {**beats[1], "id": f"b{n}", "anchor": anchor} for n, anchor in enumerate(anchors, 1)
        ]

    return build


@pytest.fixture
def covered(make_subject: MakeSubject) -> Run:
    return runner("budget.beats_covered", make_subject)


@pytest.fixture
def tiled(make_subject: MakeSubject) -> Run:
    return runner("budget.beats_cover_runtime", make_subject)


class TestAnchorsAreFound:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_example_anchors_are_where_the_beats_begin(self, covered: Run, base: str) -> None:
        assert covered(base=base) == []

    @pytest.mark.parametrize(
        ("paragraph", "anchor"),
        [
            ("*Mist* lies on\nflat water.", "mist lies on flat water"),
            ("A _quiet_ room waits.", "a quiet room"),
            (f"He says {LEFT_QUOTE}go{RIGHT_QUOTE} and leaves.", "he says 'go' and leaves"),
            (f"It{RIGHT_QUOTE}s open.", "it's open"),
            (f"It{MODIFIER_APOSTROPHE}s open.", "it's open"),
            (f"He says {LEFT_DOUBLE}go{RIGHT_DOUBLE}.", 'he says "go"'),
            (f"Wait{EM_DASH}now.", "Wait-now"),
            (f"Pages 1{EN_DASH}2.", "pages 1-2"),
            ("NARRATOR (V.O.)\nThe harbour wakes.", "NARRATOR (V.O.) The harbour wakes"),
            ("A gull.\n\nEXT. THE QUAY - DAWN", "ext. the quay - dawn"),
            ("A gull.", "EXT. A PIER - DAWN"),
            (f"Wait{chr(0x2026)} what?", "wait... what"),
            (MIST + ".", MIST + "."),
        ],
        ids=[
            "emphasis and line break",
            "underline",
            "curly quotes",
            "curly apostrophe",
            "modifier letter apostrophe",
            "curly double quotes",
            "em dash",
            "en dash",
            "character cue with its extension",
            "scene heading",
            "first words of the script",
            "ellipsis",
            "closing period",
        ],
    )
    def test_an_anchor_matches_the_script_whatever_the_case_spacing_or_markup(
        self, covered: Run, paragraph: str, anchor: str
    ) -> None:
        assert covered({FIRST: anchor}, script=script_of(paragraph)) == []

    def test_an_anchor_is_found_after_the_end_of_the_one_before_even_when_the_words_repeat(
        self, covered: Run
    ) -> None:
        script = script_of("Gulls cry.\n\nThen the boat leaves.\n\nGulls cry.", "Gulls cry")

        assert covered({FIRST: "then the boat leaves", SECOND: "gulls cry"}, script=script) == []

    def test_two_anchors_may_touch_but_not_overlap(self, covered: Run) -> None:
        script = script_of(MIST + ".")

        assert covered({FIRST: "mist lies on", SECOND: "flat water"}, script=script) == []

    def test_a_script_without_beats_is_skipped_not_passed(self, covered: Run) -> None:
        with pytest.raises(Unavailable, match="the script map has no beat to find in the script"):
            covered({"script.beats": []})


class TestAnchorsFail:
    def test_an_anchor_that_is_not_in_the_script_is_named_with_the_file(self, covered: Run) -> None:
        issue = one(covered({SECOND: "He climbs into a tall red ship"}))

        assert issue == Issue(
            SECOND,
            "The anchor of beat b2, 'He climbs into a tall red ship', is not in the script",
            "script.beats[1].anchor is 'He climbs into a tall red ship', which is not found in "
            "harbour-morning.fountain",
            FixKind.CREATIVE,
            "Copy the words where b2 begins from the script into its anchor.",
        )

    @pytest.mark.parametrize("anchor", [None, "***", "_"], ids=["missing", "marks", "underscore"])
    def test_a_beat_without_words_in_its_anchor_has_none(self, covered: Run, anchor: str) -> None:
        issue = one(covered({FIRST: anchor}))

        assert issue == Issue(
            FIRST,
            "Beat b1 has no anchor words, so nothing ties it to a place in the script",
            "script.beats[0].anchor has no words; each beat has an anchor found in "
            "harbour-morning.fountain",
            FixKind.CREATIVE,
            "Set the anchor of b1 to the first words of the script where the beat begins.",
        )

    def test_anchors_in_the_wrong_order_name_the_beat_they_should_follow(
        self, covered: Run
    ) -> None:
        issue = one(covered({FIRST: BOAT, SECOND: MIST}))

        assert issue == Issue(
            SECOND,
            "The anchor of beat b2, 'Mist lies on flat water', is not further on in the script "
            "than the anchor of beat b1",
            "script.beats[1].anchor is 'Mist lies on flat water', found in "
            "harbour-morning.fountain only at or before the anchor of b1; the anchors follow "
            "the beat order",
            FixKind.CREATIVE,
            "Move b2 after b1, or anchor it on the words where it really begins.",
        )

    def test_a_beat_out_of_order_is_held_against_the_last_beat_that_was_placed(
        self, covered: Run
    ) -> None:
        issues = covered({"script.beats": beats_anchored(BOAT, None, MIST)})

        assert paths(issues) == ["script.beats[1].anchor", "script.beats[2].anchor"]
        assert issues[1].message.endswith("than the anchor of beat b1")

    def test_two_beats_cannot_share_one_place_in_the_script(self, covered: Run) -> None:
        assert paths(covered({SECOND: MIST})) == [SECOND]

    def test_overlapping_anchors_count_as_one_place(self, covered: Run) -> None:
        script = script_of(MIST + ".")

        issues = covered({FIRST: "mist lies on flat", SECOND: "flat water"}, script=script)

        assert paths(issues) == [SECOND]

    @pytest.mark.parametrize(
        "hidden",
        [
            f"He waits. [[{MIST}]]",
            f"He waits.\n\n/* {MIST} */",
            f"He waits.\n\n= {MIST}",
            f"He waits.\n\n# {MIST}",
        ],
        ids=["note", "boneyard", "synopsis", "section"],
    )
    def test_words_the_script_does_not_print_are_not_found(self, covered: Run, hidden: str) -> None:
        issues = covered({FIRST: MIST}, script=script_of(hidden))

        assert paths(issues) == [FIRST]

    def test_each_fault_is_reported_at_its_own_beat_in_the_order_of_the_beats(
        self, covered: Run
    ) -> None:
        issues = covered({FIRST: None, SECOND: "no such words"})

        assert paths(issues) == [FIRST, SECOND]

    def test_a_beat_after_a_fault_is_still_placed_from_the_last_good_anchor(
        self, covered: Run
    ) -> None:
        issues = covered({"script.beats": beats_anchored(MIST, "no such words", BOAT)})

        assert paths(issues) == ["script.beats[1].anchor"]

    def test_a_long_anchor_is_cut_in_the_message(self, covered: Run) -> None:
        anchor = " ".join(["word"] * 30)

        issue = one(covered({FIRST: anchor}))

        shown = anchor[:57] + "..."
        assert issue.message == f"The anchor of beat b1, {shown!r}, is not in the script"


class TestBeatsTileTheRuntime:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_example_beats_run_from_zero_to_the_runtime(self, tiled: Run, base: str) -> None:
        assert tiled(base=base) == []

    def test_seconds_that_differ_by_float_noise_still_meet(self, tiled: Run) -> None:
        edits = {"script.beats[0].end_s": 0.1 + 0.2, "script.beats[1].start_s": 0.3}

        assert tiled(edits) == []

    def test_a_gap_between_two_beats_is_named_with_the_seconds_on_both_sides(
        self, tiled: Run
    ) -> None:
        issue = one(tiled({"script.beats[1].start_s": 9}))

        assert issue == Issue(
            "script.beats[1].start_s",
            "Beat b2 starts at 9 s, a gap of 1 s after beat b1, which ends at 8 s",
            "script.beats[1].start_s is 9 but script.beats[0].end_s is 8; a beat starts where "
            "the one before it ends",
            FixKind.CREATIVE,
            "Make b2 start where b1 ends, at 8 s, or move the end of b1.",
        )

    def test_an_overlap_of_two_beats_is_named_the_same_way(self, tiled: Run) -> None:
        issue = one(tiled({"script.beats[1].start_s": 6.5}))

        assert issue.message == (
            "Beat b2 starts at 6.5 s, 1.5 s before the end of beat b1, which ends at 8 s"
        )

    def test_a_first_beat_that_starts_late_is_a_gap_at_the_opening(self, tiled: Run) -> None:
        issue = one(tiled({"script.beats[0].start_s": 1}))

        assert issue == Issue(
            "script.beats[0].start_s",
            "The first beat b1 starts at 1 s, not at 0",
            "script.beats[0].start_s is 1; the beats begin at 0",
            FixKind.CREATIVE,
            "Start b1 at 0, or add a beat for the seconds before it.",
        )

    def test_beats_that_end_before_the_runtime_leave_the_closing_seconds_open(
        self, tiled: Run
    ) -> None:
        issue = one(tiled({"script.beats[1].end_s": 15}))

        assert issue == Issue(
            "script.beats[1].end_s",
            "The last beat b2 ends at 15 s, 1 s before the runtime of 16 s",
            "script.beats[1].end_s is 15; the beats end at brief.runtime_s, 16",
            FixKind.CREATIVE,
            "End b2 at 16 s, or change the runtime of the brief.",
        )

    def test_beats_that_end_after_the_runtime_run_over_it(self, tiled: Run) -> None:
        issue = one(tiled({"script.beats[1].end_s": 17.5}))

        assert issue.message == "The last beat b2 ends at 17.5 s, 1.5 s after the runtime of 16 s"

    def test_a_beat_that_ends_where_it_starts_has_no_length(self, tiled: Run) -> None:
        edits = {
            "script.beats": lambda old: [
                old[0],
                {**old[1], "id": "b2", "start_s": 8, "end_s": 8},
                {**old[1], "id": "b3", "start_s": 8},
            ]
        }

        issue = one(tiled(edits))

        assert issue == Issue(
            "script.beats[1].end_s",
            "Beat b2 ends at 8 s, which is not after its start at 8 s",
            "script.beats[1].end_s is 8 and script.beats[1].start_s is 8; a beat ends after it "
            "starts",
            FixKind.CREATIVE,
            "Give b2 an end after its start, or remove the beat.",
        )

    def test_a_beat_shorter_than_the_tolerance_for_seconds_has_no_length(self, tiled: Run) -> None:
        edits = {"script.beats[0].end_s": EPSILON, "script.beats[1].start_s": EPSILON}

        assert paths(tiled(edits)) == ["script.beats[0].end_s"]

    def test_a_beat_that_ends_before_it_starts_is_one_fault_not_two(self, tiled: Run) -> None:
        edits = {
            "script.beats": lambda old: [
                old[0],
                {**old[1], "id": "b2", "start_s": 8, "end_s": 5},
                {**old[1], "id": "b3", "start_s": 5},
            ]
        }

        assert paths(tiled(edits)) == ["script.beats[1].end_s"]

    def test_a_list_without_beats_covers_nothing(self, tiled: Run) -> None:
        issue = one(tiled({"script.beats": []}))

        assert issue == Issue(
            "script.beats",
            "The script map lists no beats, so nothing covers the runtime of 16 s",
            "script.beats is empty; the beats run from 0 to brief.runtime_s, 16",
            FixKind.CREATIVE,
            "List the beats of the piece, from the first second to the last.",
        )

    def test_every_break_is_reported_in_the_order_of_the_beats(self, tiled: Run) -> None:
        edits = {
            "script.beats[0].start_s": 1,
            "script.beats[1].start_s": 9,
            "script.beats[1].end_s": 20,
        }

        assert paths(tiled(edits)) == [
            "script.beats[0].start_s",
            "script.beats[1].start_s",
            "script.beats[1].end_s",
        ]

    def test_a_runtime_of_zero_is_a_runtime_the_beats_overrun_not_a_crash(self, tiled: Run) -> None:
        issue = one(tiled({"brief.runtime_s": 0}))

        assert issue.message == "The last beat b2 ends at 16 s, 16 s after the runtime of 0 s"
