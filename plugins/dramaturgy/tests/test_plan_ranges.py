"""TIM-014: the range of a cue or an overlay that names a shot stays inside that shot."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from cue_docs import Edits, adding, cue_doc, only, overlay_doc
from dramakit.audio_timing import PLACEMENT_TOLERANCE_S
from dramakit.export_stems import TOLERANCE_S
from dramakit.findings import FixKind
from dramakit.plan_ranges import ranges_in_shot
from dramakit.subject import Subject
from export_docs import entry, manifest_of
from issue_docs import one, paths, skipped
from speech_docs import span

MakeSubject = Callable[..., Subject]

# Shot s02 of the harbour example plays from 4 s to 8 s of the piece.
INSIDE = [(4, 8), (5, 7), (4, 4.5), (7.5, 8)]
OUTSIDE = [(0.5, 2), (3.9, 5), (6, 9), (20, 22), (8, 12)]
EDGES = [*INSIDE, *OUTSIDE, (3.9995, 8.0005), (4 - 2 * TOLERANCE_S, 8), (4, 8.002)]


def on_text(first: float, last: float) -> Edits:
    return adding("overlays", overlay_doc("note", shot="s02", within=span(first, last)))


def on_cue(first: float, last: float) -> Edits:
    return only("audio_cues", cue_doc("bed", "music", shot="s02", within=span(first, last)))


class TestARangeInsideItsShot:
    @pytest.mark.parametrize(("first", "last"), INSIDE)
    def test_an_overlay_inside_its_shot_holds(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        assert ranges_in_shot(make_subject(on_text(first, last))) == []

    @pytest.mark.parametrize(("first", "last"), INSIDE)
    def test_a_cue_inside_its_shot_holds(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        assert ranges_in_shot(make_subject(on_cue(first, last))) == []

    @pytest.mark.parametrize(
        ("first", "last"),
        [(4 - PLACEMENT_TOLERANCE_S, 8), (4, 8 + PLACEMENT_TOLERANCE_S), (3.9995, 8.0005)],
    )
    def test_the_slack_of_the_export_at_the_edges_is_given(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        assert ranges_in_shot(make_subject(on_text(first, last))) == []

    def test_the_slack_is_the_one_the_export_gives(self) -> None:
        assert PLACEMENT_TOLERANCE_S == TOLERANCE_S


class TestARangeThatLeavesItsShot:
    @pytest.mark.parametrize(("first", "last"), OUTSIDE)
    def test_an_overlay_is_flagged_at_its_range(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        assert paths(ranges_in_shot(make_subject(on_text(first, last)))) == ["overlays[1].range_s"]

    @pytest.mark.parametrize(("first", "last"), OUTSIDE)
    def test_a_cue_is_flagged_at_its_range(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        assert paths(ranges_in_shot(make_subject(on_cue(first, last)))) == ["audio_cues[0].range_s"]

    @pytest.mark.parametrize(
        ("first", "last"),
        [(4 - 2 * PLACEMENT_TOLERANCE_S, 8), (4, 8 + 2 * PLACEMENT_TOLERANCE_S)],
    )
    def test_a_range_a_hair_past_the_slack_leaves_the_shot(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        assert len(ranges_in_shot(make_subject(on_text(first, last)))) == 1

    def test_the_finding_names_the_shot_its_seconds_and_what_the_export_does(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(ranges_in_shot(make_subject(on_text(6, 9))))

        assert (issue.message, issue.quote, issue.fix_kind) == (
            "The overlay note names shot s02, which plays from 4 s to 8 s of the piece, but its "
            "range runs from 6 s to 9 s, so the export drops the link to the shot and places it "
            "by the range alone.",
            "overlays[1].range_s is 6 to 9; shot s02 plays from 4 to 8, and a range counts in "
            "seconds of the whole piece",
            FixKind.CREATIVE,
        )

    def test_a_cue_is_named_by_its_kind(self, make_subject: MakeSubject) -> None:
        issue = one(ranges_in_shot(make_subject(on_cue(6, 9))))

        assert issue.message.startswith("The music cue bed names shot s02, ")

    def test_a_range_counted_from_the_start_of_the_shot_is_told_so(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(ranges_in_shot(make_subject(on_text(0.5, 2))))

        assert issue.suggested_fix == (
            "The range fits the shot when counted from its start: add the 4 s at which the shot "
            "starts, since a range counts from the start of the piece."
        )

    def test_any_other_range_is_asked_for_in_seconds_of_the_piece(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(ranges_in_shot(make_subject(on_text(6, 9))))

        assert issue.suggested_fix == (
            "Write the range in seconds of the whole piece, inside 4 s to 8 s, or leave the shot "
            "out when the sound or the text is meant to run across shots."
        )

    def test_the_first_shot_starts_the_piece_so_its_range_is_never_counted_from_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = adding("overlays", overlay_doc("note", shot="s01", within=span(3, 5)))

        issue = one(ranges_in_shot(make_subject(edits)))

        assert (issue.suggested_fix or "").startswith("Write the range")

    def test_a_range_too_long_for_the_shot_is_not_taken_for_one_counted_from_it(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(ranges_in_shot(make_subject(on_text(1, 6))))

        assert (issue.suggested_fix or "").startswith("Write the range")

    def test_each_range_that_leaves_its_shot_is_reported_in_the_order_of_the_package(
        self, make_subject: MakeSubject
    ) -> None:
        edits = adding(
            "audio_cues", cue_doc("late", "sfx", shot="s01", within=span(9, 10))
        ) | adding(
            "overlays",
            overlay_doc("fine", shot="s03", within=span(8, 9)),
            overlay_doc("early", shot="s04", within=span(1, 2)),
        )

        assert paths(ranges_in_shot(make_subject(edits))) == [
            "audio_cues[1].range_s",
            "overlays[2].range_s",
        ]


class TestWhatIsNotJudged:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_name_no_shot_and_range_together_and_are_skipped(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        reason = skipped(lambda: ranges_in_shot(make_subject(base=base)))

        assert reason == "no audio cue or overlay names both a shot and a range"

    def test_a_shot_that_does_not_exist_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = adding("overlays", overlay_doc("note", shot="s99", within=span(30, 31)))

        assert ranges_in_shot(make_subject(edits)) == []

    def test_a_cue_with_only_a_range_or_only_a_shot_has_no_link_to_lose(
        self, make_subject: MakeSubject
    ) -> None:
        edits = only(
            "audio_cues",
            cue_doc("range", "music", within=span(30, 31)),
            cue_doc("shot", "sfx", shot="s02"),
        )

        assert "names both a shot and a range" in skipped(
            lambda: ranges_in_shot(make_subject(edits))
        )


class TestAgreementWithTheExport:
    """The check holds a range to the window in which the export keeps the link to the shot."""

    @pytest.mark.parametrize(("first", "last"), EDGES)
    def test_an_overlay_keeps_its_shot_in_the_manifest_exactly_when_the_check_passes_it(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        edits = on_text(first, last)
        cue = entry(manifest_of(make_subject, edits), "cues", "cue_id", "note")

        assert ("shot_id" in cue) == (ranges_in_shot(make_subject(edits)) == [])

    @pytest.mark.parametrize(("first", "last"), EDGES)
    def test_a_cue_keeps_its_shot_in_the_manifest_exactly_when_the_check_passes_it(
        self, make_subject: MakeSubject, first: float, last: float
    ) -> None:
        edits = on_cue(first, last)
        stem = entry(manifest_of(make_subject, edits), "stems", "stem_id", "bed")

        assert ("shot_id" in stem) == (ranges_in_shot(make_subject(edits)) == [])
