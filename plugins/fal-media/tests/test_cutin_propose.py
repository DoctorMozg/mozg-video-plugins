"""Where a master could take a cut-in: the moments the scan and the voice mark, and the filter."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_plan_docs import plan_of, request
from falkit.config import CUTIN_LIMITS_PATH
from falkit.cutin_limits import CutinLimits, CutinLimitsError, shipped_cutin_limits
from falkit.cutin_propose import (
    Line,
    Moment,
    action_moments,
    cover_moments,
    held_spans,
    lines_over,
    pace_moments,
    prop_moments,
    reaction_moments,
    worth_an_insert,
)
from falkit.judge_scan import ScanEvent
from falkit.judge_take_scan import TakeScan
from falkit.plan_model import Step
from falkit.qc_record import QcRecord

LIMITS = shipped_cutin_limits()


def scan_of(*events: ScanEvent) -> TakeScan:
    return TakeScan(
        frames=120,
        fps=24,
        duration_s=5,
        times=(),
        events=events,
        thresholds_version="t",
        thresholds_source="test",
        scan_version=2,
    )


def impact(at_s: float) -> ScanEvent:
    frame = round(at_s * 24) + 1
    return ScanEvent("impact", frame, frame, at_s, at_s, 40.0)


def moment(at_s: float, kind: str = "action") -> Moment:
    return Moment(kind, at_s, at_s + 0.5, "why")  # type: ignore[arg-type]


class TestTheMomentsOfAScan:
    def test_an_impact_inside_the_kept_part_is_a_moment_counted_from_its_start(self) -> None:
        found = action_moments(scan_of(impact(1.9)), (0.5, 4.5))

        assert [(each.kind, each.at_s, each.file_s) for each in found] == [("action", 1.4, 1.9)]

    @pytest.mark.parametrize("at_s", [0.4, 4.5, 4.9])
    def test_an_impact_outside_the_kept_part_is_none(self, at_s: float) -> None:
        assert action_moments(scan_of(impact(at_s)), (0.5, 4.5)) == []

    def test_the_first_second_of_the_kept_part_counts(self) -> None:
        assert len(action_moments(scan_of(impact(0.5)), (0.5, 4.5))) == 1

    def test_a_cut_or_a_freeze_is_no_moment(self) -> None:
        cut = ScanEvent("cut", 30, 30, 1.2, 1.2, 80.0)

        assert action_moments(scan_of(cut), (0, 5)) == []


def shown(*names: str) -> Step:
    props = [{"name": name} for name in names]
    return plan_of(request(shows={"props": props})).steps[0]


class TestTheMomentsOfTheVoice:
    LINE = Line("She picks up the scissors and cuts the cord.", 4.4)

    def test_a_prop_the_take_shows_is_a_moment_where_the_line_names_it(self) -> None:
        found = prop_moments(shown("Scissors"), [self.LINE], 0.5)

        assert [(each.kind, each.at_s, each.file_s, each.subject) for each in found] == [
            ("prop", 1.7, 2.2, "Scissors")
        ]
        assert "'scissors'" in found[0].why

    def test_the_article_of_a_name_is_dropped_and_its_last_word_will_do(self) -> None:
        assert len(prop_moments(shown("The scissors"), [self.LINE], 0)) == 1
        assert len(prop_moments(shown("Garden scissors"), [self.LINE], 0)) == 1

    @pytest.mark.parametrize("name", ["Scissor", "Cord scissors box", "Rope"])
    def test_a_name_the_line_does_not_hold_whole_is_none(self, name: str) -> None:
        assert prop_moments(shown(name), [self.LINE], 0) == []

    def test_a_take_that_shows_no_props_has_none(self) -> None:
        assert prop_moments(plan_of(request()).steps[0], [self.LINE], 0) == []

    def test_the_lines_of_a_package_are_those_over_the_shot(self) -> None:
        package = {
            "narration": [
                {"shot_id": "s1", "text": "One.", "est_duration_s": 1.5},
                {"shot_id": "s2", "text": "Two.", "est_duration_s": 2},
                {"shot_id": "s1", "text": "No length."},
            ]
        }

        assert lines_over(package, "s1") == [Line("One.", 1.5)]
        assert lines_over({}, "s1") == []


class TestTheReactionToALine:
    TEXT = "Nobody believed that the old boat would hold"
    LINE = Line(TEXT, 4.4, "fisherman", True, "The clerk")

    def test_the_listener_is_cut_in_on_the_middle_of_the_speech(self) -> None:
        found = reaction_moments([self.LINE], 0.5, LIMITS)

        assert [(each.kind, each.at_s, each.file_s, each.subject) for each in found] == [
            ("reaction", 1.3, 1.8, "The clerk")
        ]
        assert found[0].seconds is None

    @pytest.mark.parametrize("seconds", [3.0, 4.4, 6.0, 9.5])
    def test_it_never_covers_the_first_or_the_last_word(self, seconds: float) -> None:
        letters = seconds / len(self.TEXT)
        line = Line(self.TEXT, seconds, "fisherman", True, "The clerk")

        (found,) = reaction_moments([line], 0, LIMITS)

        assert found.at_s >= len("Nobody") * letters - 1e-6
        assert found.at_s + LIMITS.insert_seconds <= (len(self.TEXT) - len("hold")) * letters + 1e-6

    def test_a_line_too_short_to_hold_the_insert_between_its_edge_words_has_none(self) -> None:
        assert reaction_moments([replace(self.LINE, seconds=2.0)], 0, LIMITS) == []

    def test_a_line_that_holds_the_insert_exactly_between_its_edge_words_gets_it(self) -> None:
        exact = (
            len(self.TEXT) * LIMITS.insert_seconds / (len(self.TEXT) - len("Nobody") - len("hold"))
        )

        (found,) = reaction_moments([replace(self.LINE, seconds=exact)], 0, LIMITS)

        assert found.at_s == pytest.approx(len("Nobody") * exact / len(self.TEXT), abs=1e-3)

    @pytest.mark.parametrize(
        "line",
        [
            replace(LINE, lip_sync=False),
            replace(LINE, listener=None),
            replace(LINE, speaker=None),
            replace(LINE, text=""),
        ],
        ids=["a voice-over", "no listener", "no speaker", "no words"],
    )
    def test_a_line_without_lips_or_a_listener_gets_none(self, line: Line) -> None:
        assert reaction_moments([line], 0, LIMITS) == []

    def test_the_lines_of_a_package_carry_who_speaks_and_who_listens(self) -> None:
        package = {
            "characters": [
                {"id": "fisherman", "name": "The fisherman"},
                {"id": "clerk", "name": "The clerk"},
                {"id": "dog"},
            ],
            "shots": [{"id": "s1", "characters": ["fisherman", "clerk", "dog"]}, {"id": "s2"}],
            "narration": [
                {
                    "shot_id": "s1",
                    "text": self.TEXT,
                    "est_duration_s": 4.4,
                    "speaker_ref": "fisherman",
                    "delivery_mode": "lip_sync",
                },
                {
                    "shot_id": "s2",
                    "text": "No cast.",
                    "est_duration_s": 1,
                    "delivery_mode": "lip_sync",
                },
            ],
        }

        assert lines_over(package, "s1") == [self.LINE]
        assert lines_over(package, "s2") == [Line("No cast.", 1.0, None, True, None)]

    def test_a_listener_with_no_name_is_told_by_the_id(self) -> None:
        package = {
            "shots": [{"id": "s1", "characters": ["dog", "fisherman"]}],
            "narration": [
                {
                    "shot_id": "s1",
                    "text": "One.",
                    "est_duration_s": 1.5,
                    "speaker_ref": "fisherman",
                    "delivery_mode": "lip_sync",
                }
            ],
        }

        assert lines_over(package, "s1")[0].listener == "dog"


def fault(
    from_s: float | None, to_s: float | None, disposition: str = "open", code: str = "pull_out"
) -> QcRecord:
    return QcRecord(
        code,
        "motion",
        "blocker",
        disposition,  # type: ignore[arg-type]
        "judge",
        "none" if disposition == "open" else "user",
        from_s=from_s,
        to_s=to_s,
    )


class TestTheCoversOfFaults:
    KEPT = (0.5, 5.5)

    def test_an_insert_starts_a_margin_before_the_fault_and_hides_it(self) -> None:
        found = cover_moments([fault(1.5, 1.7)], self.KEPT, [], LIMITS)

        assert [(each.kind, each.at_s, each.seconds) for each in found] == [("cover", 0.7, 2)]
        assert found[0].at_s <= 1.0
        assert found[0].at_s + (found[0].seconds or 0) >= 1.2

    def test_its_still_comes_from_before_the_fault(self) -> None:
        found = cover_moments([fault(1.5, 1.7)], self.KEPT, [], LIMITS)

        assert found[0].file_s == 1.0

    def test_a_fault_near_the_end_pulls_the_insert_back_inside_the_master(self) -> None:
        found = cover_moments([fault(4.8, 4.9)], self.KEPT, [], LIMITS)

        assert [(each.at_s, each.seconds) for each in found] == [(3.0, 2)]

    def test_a_fault_longer_than_the_master_cannot_be_hidden(self) -> None:
        assert cover_moments([fault(0.5, 5.5)], self.KEPT, [], LIMITS) == []

    def test_a_long_fault_gets_an_insert_as_long_as_the_fault_and_its_margins(self) -> None:
        found = cover_moments([fault(1.0, 3.0)], self.KEPT, [], LIMITS)

        assert [(each.at_s, each.seconds) for each in found] == [(0.2, 2.6)]

    def test_an_insert_the_plan_holds_over_the_fault_makes_another_needless(self) -> None:
        assert cover_moments([fault(1.5, 1.7)], self.KEPT, [(0.5, 2.5)], LIMITS) == []
        assert len(cover_moments([fault(1.5, 1.7)], self.KEPT, [(0.5, 1.0)], LIMITS)) == 1

    def test_faults_close_together_share_one_insert(self) -> None:
        found = cover_moments([fault(1.5, 1.6), fault(1.9, 2.0)], self.KEPT, [], LIMITS)

        assert len(found) == 1

    def test_a_fault_inside_another_does_not_shorten_the_insert(self) -> None:
        found = cover_moments([fault(1.5, 3.5), fault(1.8, 1.9)], self.KEPT, [], LIMITS)

        assert [(each.at_s, each.seconds) for each in found] == [(0.7, 2.6)]

    def test_an_insert_that_starts_after_the_fault_does_not_hide_it(self) -> None:
        assert len(cover_moments([fault(1.5, 1.7)], self.KEPT, [(1.1, 2.5)], LIMITS)) == 1

    def test_the_still_never_comes_from_before_the_kept_part(self) -> None:
        found = cover_moments([fault(0.7, 0.8)], self.KEPT, [], LIMITS)

        assert found[0].file_s == 0.5

    def test_faults_far_apart_get_one_each(self) -> None:
        assert len(cover_moments([fault(1.0, 1.1), fault(4.5, 4.6)], self.KEPT, [], LIMITS)) == 2

    @pytest.mark.parametrize(
        "record",
        [
            fault(1.5, 1.7, "best_possible"),
            fault(None, None),
            fault(0.2, 0.4),
        ],
        ids=["settled", "untimed", "before the kept part"],
    )
    def test_a_finding_that_needs_no_cover_gets_none(self, record: QcRecord) -> None:
        assert cover_moments([record], self.KEPT, [], LIMITS) == []

    def test_a_fault_awaiting_a_fix_is_covered_too(self) -> None:
        assert len(cover_moments([fault(1.5, 1.7, "will_fix")], self.KEPT, [], LIMITS)) == 1


class TestWhichMomentsAreProposed:
    def test_one_that_fits_inside_the_master_is_kept(self) -> None:
        assert worth_an_insert([moment(1.4)], 4.0, [], LIMITS) == [moment(1.4)]

    @pytest.mark.parametrize(
        ("at_s", "kept"),
        [(2.0, True), (2.0005, True), (2.01, False), (0.0, True), (-0.1, False)],
        ids=[
            "ends on the end",
            "ends a rounding past it",
            "ends past the end",
            "starts at the start",
            "starts before it",
        ],
    )
    def test_an_insert_must_lie_inside_the_master(self, at_s: float, kept: bool) -> None:
        assert bool(worth_an_insert([moment(at_s)], 4.0, [], LIMITS)) is kept

    def test_a_master_shorter_than_the_least_is_left_whole(self) -> None:
        least = LIMITS.min_master_s

        assert worth_an_insert([moment(0.2)], least, [], LIMITS) != []
        assert worth_an_insert([moment(0.2)], least - 0.1, [], LIMITS) == []

    def test_two_moments_closer_than_the_gap_leave_the_first(self) -> None:
        gap = LIMITS.min_gap_s

        near = worth_an_insert([moment(0.2), moment(0.2 + gap - 0.1)], 9.0, [], LIMITS)
        apart = worth_an_insert([moment(0.2), moment(0.2 + gap)], 9.0, [], LIMITS)

        assert [each.at_s for each in near] == [0.2]
        assert len(apart) == 2

    def test_an_insert_the_plan_holds_keeps_its_distance_too(self) -> None:
        gap = LIMITS.min_gap_s

        assert worth_an_insert([moment(2.0)], 9.0, [2.0 + gap - 0.1], LIMITS) == []
        assert worth_an_insert([moment(2.0)], 9.0, [2.0 - gap], LIMITS) != []

    def test_the_inserts_held_count_against_the_most_a_master_takes(self) -> None:
        many = [moment(0.0 + 2 * n) for n in range(6)]

        assert len(worth_an_insert(many, 20.0, [], LIMITS)) == LIMITS.max_per_master
        assert len(worth_an_insert(many, 20.0, [30.0], LIMITS)) == LIMITS.max_per_master - 1
        assert worth_an_insert(many, 20.0, [30.0, 40.0, 50.0], LIMITS) == []

    def test_the_earliest_moments_are_the_ones_kept(self) -> None:
        late_first = [moment(8.0), moment(0.5), moment(4.0), moment(6.0)]

        kept = worth_an_insert(late_first, 20.0, [], replace(LIMITS, max_per_master=2))

        assert [each.at_s for each in kept] == [0.5, 4.0]

    def test_held_inserts_are_those_over_the_shot(self) -> None:
        plan = plan_of(
            request(id="a", links={"shot_id": "s1"}),
            request(id="b", insert={"over": "s1", "at_s": 1.5, "seconds": 2}),
            request(id="c", insert={"over": "s2", "at_s": 3, "seconds": 2}),
        )

        assert held_spans(plan.steps, "s1") == [(1.5, 3.5)]


def paced(master_s: float, *held: tuple[float, float], kept_from_s: float = 0.0) -> list[Moment]:
    return pace_moments(master_s, held, kept_from_s, LIMITS)


class TestThePaceOfAMaster:
    """The shapes only: a master and the spans of the inserts over it, counted from its start."""

    def test_a_master_of_six_seconds_with_no_insert_gets_one_in_the_middle(self) -> None:
        found = paced(6)

        assert [(each.kind, each.at_s, each.seconds) for each in found] == [("pace", 2.0, None)]

    def test_the_insert_it_proposes_leaves_no_stretch_past_the_limit(self) -> None:
        (found,) = paced(6)
        length = LIMITS.insert_seconds

        assert found.at_s <= LIMITS.max_uncut_s
        assert 6 - found.at_s - length <= LIMITS.max_uncut_s

    @pytest.mark.parametrize("master_s", [1, 3, 4, 4.0005, 4.001])
    def test_a_master_no_longer_than_the_limit_gets_none(self, master_s: float) -> None:
        assert paced(master_s) == []

    def test_a_limit_shorter_than_an_insert_leaves_a_stretch_with_no_room_whole(self) -> None:
        tight = replace(LIMITS, max_uncut_s=1.0)

        assert pace_moments(1.5, [], 0.0, tight) == []

    def test_an_insert_longer_than_the_limit_is_no_stretch_of_the_master(self) -> None:
        assert paced(8, (1.0, 7.0)) == []

    def test_an_insert_the_plan_holds_beyond_the_master_changes_nothing(self) -> None:
        assert [each.at_s for each in paced(6, (12.0, 13.0))] == [2.0]

    def test_an_insert_in_the_middle_of_the_master_makes_another_needless(self) -> None:
        assert paced(6, (2.0, 3.5)) == []

    def test_an_insert_near_the_start_leaves_a_stretch_of_exactly_the_limit_and_asks_none(
        self,
    ) -> None:
        assert paced(6, (0.5, 2.0)) == []

    def test_an_insert_that_leaves_a_longer_side_gets_one_in_the_middle_of_that_side(
        self,
    ) -> None:
        found = paced(9, (0.0, 1.0))

        assert [each.at_s for each in found] == [4.0]

    def test_a_long_master_is_split_again_until_every_stretch_is_within_the_limit(self) -> None:
        found = paced(12)

        assert [each.at_s for each in found] == [1.5, 5.0, 8.5]

    def test_the_moments_come_in_play_order(self) -> None:
        found = paced(20)

        assert [each.at_s for each in found] == sorted(each.at_s for each in found)

    def test_the_still_is_taken_where_the_insert_opens(self) -> None:
        (found,) = paced(6, kept_from_s=0.5)

        assert (found.at_s, found.file_s) == (2.0, 2.5)

    def test_it_says_how_long_the_stretch_is_and_the_limit_it_passes(self) -> None:
        (found,) = paced(6)

        assert "6.00 s" in found.why
        assert "4 s" in found.why

    def test_the_inserts_held_do_not_count_against_the_most_a_master_takes(self) -> None:
        held = [(0.0, 1.0), (3.0, 4.0), (5.0, 6.0)]

        assert len(held) >= LIMITS.max_per_master
        assert [each.at_s for each in paced(13, *held)] == [8.5]

    def test_a_master_is_never_proposed_an_insert_that_ends_past_it(self) -> None:
        for master_s in (4.5, 5, 6, 7.3, 11):
            for each in paced(master_s):
                assert each.at_s + LIMITS.insert_seconds <= master_s


class TestTheLimitsFile:
    def test_the_shipped_limits_are_read_with_their_source(self) -> None:
        assert LIMITS.source
        assert LIMITS.max_per_master >= 1

    def test_the_uncut_limit_is_four_seconds_with_the_rule_it_follows(self) -> None:
        assert LIMITS.max_uncut_s == 4
        assert "2026-11-07" in LIMITS.source

    def test_a_value_outside_its_bounds_is_refused_with_its_place(self, tmp_path: Path) -> None:
        text = CUTIN_LIMITS_PATH.read_text(encoding="utf-8")
        path = tmp_path / "limits.json"
        path.write_text(
            text.replace(
                '"value": 3,\n      "unit": "inserts"', '"value": 99,\n      "unit": "inserts"'
            )
        )

        with pytest.raises(CutinLimitsError, match=r"limits/max_per_master/value"):
            CutinLimits.load(path)
