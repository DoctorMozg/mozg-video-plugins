"""The usable stretches of a take: between scan events, clear of judged faults, or chosen."""

from __future__ import annotations

import pytest
from fal_motion_docs import event, scan_of
from falkit.journal_fields import JournalRowError
from falkit.journal_rows import Head, Row
from falkit.usable_spans import (
    PlacedFault,
    UsableSpan,
    judge_spans,
    parse_span,
    scan_spans,
    user_spans,
)

FRAME = 1 / 24
LENGTH = 2.5
SHA = "a" * 64
HEAD = Head("toolu_1", "fal-ai/some-video")


def stretches(spans: tuple[UsableSpan, ...]) -> list[tuple[float, float]]:
    return [(round(span.from_s, 4), round(span.to_s, 4)) for span in spans]


def verdict(t: float, by: str = "user", sha: str = SHA, **fields: object) -> Row:
    body = {"by": by, "verdict": "pass", "file_sha256": sha} | fields
    return Row("verdict", t, HEAD, body)


class TestByTheScan:
    def test_a_calm_take_is_usable_from_its_first_frame_to_its_end(self) -> None:
        assert scan_spans(scan_of(60)) == (UsableSpan(0.0, LENGTH, "scan"),)

    def test_a_cut_splits_the_take_where_the_second_shot_starts(self) -> None:
        spans = scan_spans(scan_of(60, event("cut", 30, 31)))

        assert stretches(spans) == [(0.0, 1.25), (1.25, LENGTH)]

    @pytest.mark.parametrize(
        ("spoiled", "left"),
        [
            (event("flash", 33), [(0.0, round(32 * FRAME, 4)), (round(33 * FRAME, 4), LENGTH)]),
            (
                event("freeze", 40, 50),
                [(0.0, round(39 * FRAME, 4)), (round(50 * FRAME, 4), LENGTH)],
            ),
            (event("black", 59, 60), [(0.0, round(58 * FRAME, 4))]),
            (event("bad_start", 1, 8), [(round(8 * FRAME, 4), LENGTH)]),
        ],
        ids=["flash", "freeze", "black at the end", "bad start"],
    )
    def test_the_frames_an_event_covers_are_left_out_whole(
        self, spoiled: object, left: list[tuple[float, float]]
    ) -> None:
        assert stretches(scan_spans(scan_of(60, spoiled))) == left  # type: ignore[arg-type]

    def test_a_take_pinned_to_a_voice_keeps_its_first_frames(self) -> None:
        # The voice starts at 0 s, so cutting the settling frames would cut the first word.
        scan = scan_of(60, event("bad_start", 1, 8), event("flash", 33))

        spans = scan_spans(scan, voice_pinned=True)

        assert stretches(spans) == [(0.0, round(32 * FRAME, 4)), (round(33 * FRAME, 4), LENGTH)]

    def test_an_impact_onset_spoils_nothing(self) -> None:
        assert scan_spans(scan_of(60, event("impact", 20))) == scan_spans(scan_of(60))

    def test_events_that_overlap_leave_one_gap(self) -> None:
        spans = scan_spans(scan_of(60, event("freeze", 20, 30), event("flash", 25)))

        assert stretches(spans) == [(0.0, round(19 * FRAME, 4)), (round(30 * FRAME, 4), LENGTH)]

    def test_a_take_spoiled_from_end_to_end_has_no_usable_stretch(self) -> None:
        assert scan_spans(scan_of(60, event("freeze", 1, 60))) == ()


class TestByTheJudge:
    def test_a_fault_seen_from_one_cell_to_another_is_left_out_with_the_cells_either_side(
        self,
    ) -> None:
        spans = judge_spans(scan_of(60), [PlacedFault(1.0, 1.5)], 0.25)

        assert stretches(spans) == [(0.0, 0.75), (1.75, LENGTH)]
        assert {span.source for span in spans} == {"judge"}

    def test_a_fault_seen_in_one_cell_is_a_moment_with_its_neighbours(self) -> None:
        assert stretches(judge_spans(scan_of(60), [PlacedFault(1.0)], 0.25)) == [
            (0.0, 0.75),
            (1.25, LENGTH),
        ]

    def test_a_fault_at_an_end_stops_at_that_end(self) -> None:
        spans = judge_spans(scan_of(60), [PlacedFault(0.0), PlacedFault(LENGTH)], 0.25)

        assert stretches(spans) == [(0.25, 2.25)]

    def test_a_fault_the_judge_could_not_place_leaves_nothing_usable(self) -> None:
        assert judge_spans(scan_of(60), [PlacedFault(1.0), PlacedFault(None)], 0.25) == ()

    def test_a_take_with_no_fault_is_usable_whole(self) -> None:
        assert judge_spans(scan_of(60), [], 0.25) == (UsableSpan(0.0, LENGTH, "judge"),)

    @pytest.mark.parametrize("margin", [-0.1, True, "0.25"])
    def test_a_margin_that_is_no_seconds_is_refused(self, margin: object) -> None:
        with pytest.raises(ValueError, match="margin_s must be seconds"):
            judge_spans(scan_of(60), [], margin)  # type: ignore[arg-type]


class TestTheSpan:
    def test_its_document_rounds_to_the_millisecond(self) -> None:
        assert UsableSpan(1 / 3, 2 / 3, "scan").as_document() == {
            "from_s": 0.333,
            "to_s": 0.667,
            "source": "scan",
        }

    @pytest.mark.parametrize(
        ("start", "end", "problem"),
        [
            (2.0, 1.0, "ends after it starts"),
            (1.0, 1.0, "ends after it starts"),
            (-0.5, 1.0, "starts at 0 s or later"),
            ("0", 1.0, "two numbers of seconds"),
            (0.0, float("inf"), "two numbers of seconds"),
        ],
    )
    def test_one_that_is_no_stretch_is_refused(
        self, start: object, end: object, problem: str
    ) -> None:
        with pytest.raises(ValueError, match=problem):
            UsableSpan(start, end, "user")  # type: ignore[arg-type]

    def test_a_measured_window_is_a_source_of_its_own(self) -> None:
        assert UsableSpan(0.5, 2.0, "measure").as_document()["source"] == "measure"

    def test_an_unknown_source_is_refused(self) -> None:
        with pytest.raises(
            ValueError, match="source must be one of scan, judge, measure, kept, agent, user"
        ):
            UsableSpan(0.0, 1.0, "editor")  # type: ignore[arg-type]


class TestTheUsersWord:
    @pytest.mark.parametrize(("text", "span"), [("2.5-4", (2.5, 4.0)), (" 0-1 ", (0.0, 1.0))])
    def test_from_to_is_read_in_seconds(self, text: str, span: tuple[float, float]) -> None:
        assert parse_span(text) == span

    @pytest.mark.parametrize("text", ["2.5", "a-b", "-1-2", "2-", "1-2-3"])
    def test_what_is_not_from_to_says_how_to_write_it(self, text: str) -> None:
        with pytest.raises(ValueError, match=r"FROM-TO in seconds of the file, such as 2\.5-4"):
            parse_span(text)

    def test_a_stretch_that_ends_before_it_starts_is_refused(self) -> None:
        with pytest.raises(ValueError, match="ends after it starts"):
            parse_span("4-2.5")

    def test_the_latest_verdict_of_the_user_on_these_bytes_chooses(self) -> None:
        rows = [
            verdict(1.0, usable=[{"from_s": 0.0, "to_s": 1.0}]),
            verdict(2.0, usable=[{"from_s": 1.5, "to_s": 2.5}, {"from_s": 0.0, "to_s": 0.5}]),
            verdict(3.0, by="agent"),
            verdict(4.0, sha="b" * 64, usable=[{"from_s": 0.0, "to_s": 0.2}]),
        ]

        assert user_spans(rows, SHA) == (
            UsableSpan(1.5, 2.5, "user"),
            UsableSpan(0.0, 0.5, "user"),
        )

    def test_a_later_verdict_of_the_user_without_a_stretch_drops_it(self) -> None:
        rows = [verdict(1.0, usable=[{"from_s": 0.0, "to_s": 1.0}]), verdict(2.0)]

        assert user_spans(rows, SHA) is None

    def test_no_verdict_of_the_user_chooses_nothing(self) -> None:
        assert user_spans([verdict(1.0, by="agent")], SHA) is None

    @pytest.mark.parametrize("source", ["measure", "kept"])
    def test_a_stretch_the_user_did_not_type_keeps_the_source_the_verdict_names(
        self, source: str
    ) -> None:
        rows = [verdict(1.0, usable=[{"from_s": 0.0, "to_s": 3.0}], usable_source=source)]

        assert user_spans(rows, SHA) == (UsableSpan(0.0, 3.0, source),)  # type: ignore[arg-type]


class TestTheJournalField:
    def test_a_verdict_row_keeps_the_stretches(self) -> None:
        row = verdict(1.0, usable=[{"from_s": 0.5, "to_s": 1}])

        assert row.fields["usable"] == [{"from_s": 0.5, "to_s": 1}]

    @pytest.mark.parametrize(
        "usable",
        [
            [{"from_s": 1.0}],
            [{"from_s": 1.0, "to_s": 0.5}],
            [{"from_s": -1, "to_s": 0.5}],
            [{"from_s": 0, "to_s": 1, "source": "user"}],
            [[0, 1]],
            {"from_s": 0, "to_s": 1},
        ],
        ids=["no end", "backwards", "negative", "an extra field", "a pair", "not a list"],
    )
    def test_a_row_with_a_stretch_that_is_not_one_is_refused(self, usable: object) -> None:
        with pytest.raises(JournalRowError, match="usable"):
            verdict(1.0, usable=usable)
