"""SHT-023: the cut points of a footage shot lie inside its clip, the in point before the out."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import pytest
from dramakit.findings import FixKind, Issue
from dramakit.footage_ranges import RANGE_SLACK_S, ranges_inside_clips
from dramakit.subject import Subject, Unavailable
from footage_docs import cut, lasting
from issue_docs import one, paths

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

# The kitchen example cuts f01 from A001_C003 (41.2 s) and f02 from A001_C007 (18.5 s).
BEFORE_START = cut(0, -1, 17)
NOT_AFTER = cut(0, 12, 12)
PAST_END = cut(0, 12, 45)
FAULTS = [BEFORE_START, NOT_AFTER, PAST_END]


def found(make_subject: MakeSubject, edits: Mapping[str, object] | None = None) -> list[Issue]:
    return ranges_inside_clips(make_subject(edits, base="kitchen"))


def findings_of_the_rule(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The findings of SHT-023; the kitchen example carries an advisory one of another rule."""
    return [each for each in report["findings"] if each["rule"] == "SHT-023"]


class TestRangesThatHold:
    def test_the_kitchen_example_keeps_its_ranges(self, make_subject: MakeSubject) -> None:
        assert found(make_subject) == []

    def test_the_whole_clip_is_inside_it(self, make_subject: MakeSubject) -> None:
        edits = lasting(0, 41) | cut(0, 0, 41) | {"shots[0].planned_s": 41}

        assert found(make_subject, edits) == []

    def test_an_out_point_within_a_millisecond_of_the_end_is_on_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, lasting(0, 17) | cut(0, 12, 17.0005)) == []

    def test_an_out_point_exactly_one_slack_past_the_end_is_still_on_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = lasting(0, 10) | cut(0, 0, 10 + RANGE_SLACK_S) | {"shots[0].planned_s": 10}

        assert found(make_subject, edits) == []

    def test_a_range_of_one_instant_less_than_a_frame_is_still_a_range(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 12, 12.01)))

        assert issue.message.startswith("The stretch of 'f01' lasts 0.01 s")


class TestTheInPoint:
    def test_an_in_point_before_the_start_of_the_clip_is_a_fault(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, BEFORE_START))

        assert issue.path == "shots[0].in_s"

    def test_the_fault_names_the_shot_and_the_point(self, make_subject: MakeSubject) -> None:
        issue = one(found(make_subject, BEFORE_START))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The in point of 'f01' is -1 s, which is before the start of its clip.",
            "shots[0].in_s is -1; an in point must be 0 or later",
            "Choose an in point of 0 s or later inside the clip.",
        )


class TestTheOutPoint:
    def test_an_out_point_that_equals_the_in_point_is_a_fault(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(found(make_subject, NOT_AFTER)) == ["shots[0].out_s"]

    def test_points_entered_the_wrong_way_round_are_one_fault_that_names_both(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 17, 12)))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[0].out_s",
            "The out point of 'f01' is 12 s, which is not after its in point at 17 s.",
            "shots[0].out_s is 12 and shots[0].in_s is 17; "
            "the in point must come before the out point",
        )

    def test_the_fix_for_points_out_of_order_offers_to_swap_them(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 17, 12)))

        assert issue.suggested_fix == (
            "Choose an out point after the in point, or swap the two points if they were "
            "entered the wrong way round."
        )

    def test_an_out_point_past_the_end_of_the_clip_is_a_fault(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, PAST_END))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[0].out_s",
            "The out point of 'f01' is 45 s, which is past the end of its clip 'A001_C003', "
            "41.2 s long.",
            "shots[0].out_s is 45 and footage[0].duration_s is 41.2; "
            "the out point must not pass the end of the clip",
        )

    def test_the_fix_names_the_last_second_the_clip_has(self, make_subject: MakeSubject) -> None:
        issue = one(found(make_subject, PAST_END))

        assert issue.suggested_fix == (
            "End the shot at 41.2 s or earlier, or cut it from a longer clip."
        )

    def test_a_few_milliseconds_past_the_end_are_past_it(self, make_subject: MakeSubject) -> None:
        assert paths(found(make_subject, cut(0, 12, 41.203))) == ["shots[0].out_s"]


class TestSeveralFaults:
    def test_an_in_point_before_the_start_and_an_out_point_before_it_are_two_faults(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(found(make_subject, cut(0, -2, -3))) == ["shots[0].in_s", "shots[0].out_s"]

    def test_an_out_point_before_the_in_point_and_past_the_end_is_two_faults(
        self, make_subject: MakeSubject
    ) -> None:
        issues = found(make_subject, cut(0, 50, 45))

        assert [issue.message.split(", which is ")[1].split(" ")[0] for issue in issues] == [
            "not",
            "past",
        ]

    def test_every_shot_is_judged_in_the_order_of_the_list(self, make_subject: MakeSubject) -> None:
        issues = found(make_subject, cut(0, 12, 99) | cut(1, -1, 8))

        assert paths(issues) == ["shots[0].out_s", "shots[1].in_s"]


class TestWhichClip:
    def test_a_shot_is_held_to_the_duration_of_its_own_clip(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(1, 3, 19)))

        assert (issue.path, "footage[1].duration_s is 18.5" in issue.quote) == (
            "shots[1].out_s",
            True,
        )

    def test_the_quote_gives_the_place_of_the_clip_and_not_that_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].clip_id": "A001_C007", "shots[0].audio_content": "none"} | cut(0, 3, 19)

        issue = one(found(make_subject, edits))

        assert (issue.path, issue.quote.split("; ")[0]) == (
            "shots[0].out_s",
            "shots[0].out_s is 19 and footage[1].duration_s is 18.5",
        )

    def test_a_clip_that_lasts_less_than_the_cut_is_the_fault(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(found(make_subject, lasting(0, 10))) == ["shots[0].out_s"]

    def test_of_two_clips_with_one_id_the_first_is_the_clip(
        self, make_subject: MakeSubject
    ) -> None:
        twin = {"footage": lambda old: [*old, {**old[0], "duration_s": 1}]}

        assert found(make_subject, twin) == []

    def test_a_clip_that_is_not_in_the_inventory_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, {"shots[0].clip_id": "A999_C001"} | cut(0, 12, 17)) == []

    def test_a_shot_without_a_clip_id_cannot_pass_the_end_of_a_clip(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].clip_id": None, "shots[0].planned_s": 87} | cut(0, 12, 99)

        assert found(make_subject, edits) == []

    def test_a_shot_without_a_clip_is_still_held_to_the_order_of_its_points(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].clip_id": None} | cut(0, 17, 12)

        assert paths(found(make_subject, edits)) == ["shots[0].out_s"]


class TestWhichShots:
    def test_a_shot_that_is_not_footage_is_not_judged(self, make_subject: MakeSubject) -> None:
        assert found(make_subject, cut(2, 9, 1)) == []

    @pytest.mark.parametrize("edits", [cut(0, None, 99), cut(0, -1, None)])
    def test_a_footage_shot_with_one_point_missing_is_left_to_the_schema(
        self, make_subject: MakeSubject, edits: Mapping[str, object]
    ) -> None:
        assert found(make_subject, edits) == []


class TestWhenNothingCanBeJudged:
    def test_a_package_without_footage_shots_is_not_clean_but_unavailable(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package comes from footage"):
            ranges_inside_clips(make_subject())

    def test_footage_shots_without_points_are_unavailable(self, make_subject: MakeSubject) -> None:
        edits = cut(0, None, None) | cut(1, None, None)

        with pytest.raises(Unavailable, match="gives both an in point and an out point"):
            found(make_subject, edits)


class TestTheLengthOfTheStretch:
    def test_a_stretch_shorter_than_the_shot_is_planned_for_is_a_fault(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 12, 15)))

        assert (issue.path, issue.message) == (
            "shots[0].out_s",
            "The stretch of 'f01' lasts 3 s and the shot is planned for 5 s, "
            "so the clip gives less than the shot plays.",
        )

    def test_a_stretch_longer_than_the_shot_is_planned_for_is_a_fault(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 12, 19)))

        assert (issue.path, issue.message) == (
            "shots[0].out_s",
            "The stretch of 'f01' lasts 7 s and the shot is planned for 5 s, "
            "so the cut plays longer.",
        )

    def test_the_quote_gives_both_lengths_and_why_they_must_agree(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 12, 15)))

        assert issue.quote == (
            "shots[0].out_s less shots[0].in_s is 3 and shots[0].planned_s is 5; "
            "the cut plays the whole stretch, so the two lengths must agree"
        )

    def test_the_fix_names_the_out_point_that_would_make_them_agree(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, cut(0, 12, 15)))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "End the stretch at 17 s, or plan the shot for the whole seconds the stretch lasts.",
        )

    @pytest.mark.parametrize("out_s", [16.9995, 17.0005])
    def test_a_stretch_within_a_millisecond_of_the_plan_has_it(
        self, make_subject: MakeSubject, out_s: float
    ) -> None:
        assert found(make_subject, cut(0, 12, out_s)) == []

    @pytest.mark.parametrize("out_s", [16.99, 17.002])
    def test_a_stretch_further_off_than_a_millisecond_does_not(
        self, make_subject: MakeSubject, out_s: float
    ) -> None:
        assert paths(found(make_subject, cut(0, 12, out_s))) == ["shots[0].out_s"]

    def test_the_rounding_of_a_decimal_point_is_not_a_difference(
        self, make_subject: MakeSubject
    ) -> None:
        # 16.4 less 11.4 is 4.999999999999998 in floating point.
        assert found(make_subject, cut(0, 11.4, 16.4)) == []

    @pytest.mark.parametrize(
        ("edits", "path", "said"),
        [
            pytest.param(cut(0, -1, 3), "shots[0].in_s", "before the start", id="an in point < 0"),
            pytest.param(cut(0, 17, 12), "shots[0].out_s", "not after", id="points reversed"),
            pytest.param(cut(0, 40, 45), "shots[0].out_s", "past the end", id="out point too late"),
        ],
    )
    def test_a_stretch_that_is_not_inside_its_clip_is_mended_before_its_length_is_read(
        self, make_subject: MakeSubject, edits: Mapping[str, object], path: str, said: str
    ) -> None:
        issue = one(found(make_subject, {**edits, "shots[0].planned_s": 9}))

        assert (issue.path, said in issue.message) == (path, True)

    def test_each_footage_shot_is_held_to_its_own_plan(self, make_subject: MakeSubject) -> None:
        issues = found(make_subject, cut(0, 12, 15) | cut(1, 3, 12))

        assert paths(issues) == ["shots[0].out_s", "shots[1].out_s"]

    def test_the_clip_of_a_shot_does_not_matter_to_its_length(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].clip_id": None} | cut(0, 12, 15)

        assert paths(found(make_subject, edits)) == ["shots[0].out_s"]


class TestTheSoundOfTheClip:
    def test_a_shot_that_claims_the_sound_of_a_clip_that_has_it_is_fine(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, {"shots[0].audio_content": "ambience"}) == []

    def test_a_shot_that_claims_no_sound_from_a_silent_clip_is_fine(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, {"shots[1].audio_content": "none"}) == []

    def test_a_shot_that_claims_ambience_from_a_silent_clip_is_a_fault(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, {"shots[1].audio_content": "ambience"}))

        assert (issue.path, issue.message) == (
            "shots[1].audio_content",
            "The shot 'f02' claims the sound ambience from its clip 'A001_C007', "
            "which has no audio.",
        )

    def test_the_quote_gives_the_claim_and_the_clip_it_is_held_to(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, {"shots[1].audio_content": "ambience"}))

        assert issue.quote == (
            "shots[1].audio_content is ambience and footage[1].has_audio is false; "
            "a clip without a sound stream gives none"
        )

    def test_the_fix_is_for_a_person_to_choose(self, make_subject: MakeSubject) -> None:
        issue = one(found(make_subject, {"shots[1].audio_content": "ambience"}))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Set audio_content to none, or cut the shot from a clip that has sound.",
        )

    def test_lip_sync_over_a_silent_clip_claims_sound_as_well(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(make_subject, {"shots[1].audio_content": "speech_lipsync"}))

        assert "claims the sound speech_lipsync" in issue.message

    def test_a_clip_that_does_not_say_whether_it_has_sound_is_not_held_to_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"footage[1].has_audio": None, "shots[1].audio_content": "ambience"}

        assert found(make_subject, edits) == []

    def test_a_shot_of_a_clip_that_is_not_in_the_inventory_claims_nothing_wrong(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].clip_id": "A999_C001", "shots[1].audio_content": "ambience"}

        assert found(make_subject, edits) == []

    def test_the_claim_is_read_even_when_the_points_are_wrong(
        self, make_subject: MakeSubject
    ) -> None:
        edits = cut(1, 3, 19) | {"shots[1].audio_content": "ambience"}

        assert paths(found(make_subject, edits)) == ["shots[1].out_s", "shots[1].audio_content"]

    def test_the_length_comes_before_the_claim(self, make_subject: MakeSubject) -> None:
        edits = cut(1, 3, 6) | {"shots[1].audio_content": "ambience"}

        assert paths(found(make_subject, edits)) == ["shots[1].out_s", "shots[1].audio_content"]

    def test_a_shot_that_is_not_footage_claims_nothing_of_a_clip(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, {"shots[2].audio_content": "ambience"}) == []


class TestTheTextOfAMessage:
    def test_an_id_from_the_package_cannot_steer_the_terminal(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].id": "f01\x1b[2J"} | PAST_END

        issue = one(found(make_subject, edits))

        assert issue.message.startswith("The out point of 'f01?[2J' is 45 s")

    def test_a_very_long_id_is_cut_short(self, make_subject: MakeSubject) -> None:
        edits = {"shots[0].id": "f" * 300} | PAST_END

        issue = one(found(make_subject, edits))

        assert ("f" * 300 in issue.message, "...' is 45 s" in issue.message) == (False, True)


class TestEveryFaultComesWithAFix:
    @pytest.mark.parametrize("edits", FAULTS)
    def test_the_fix_is_for_a_person_to_choose(
        self, make_subject: MakeSubject, edits: Mapping[str, object]
    ) -> None:
        issue = one(found(make_subject, edits))

        assert (issue.fix_kind, bool(issue.suggested_fix)) == (FixKind.CREATIVE, True)


class TestInTheCheckRun:
    @pytest.mark.parametrize("edits", FAULTS)
    def test_a_fault_is_a_blocking_error_of_the_rule(
        self, check_package: CheckPackage, edits: Mapping[str, object]
    ) -> None:
        status, report, _ = check_package(edits, base="kitchen")

        assert (status, [each["severity"] for each in findings_of_the_rule(report)]) == (
            1,
            ["error"],
        )

    def test_the_example_passes_the_rule(self, check_package: CheckPackage) -> None:
        status, report, _ = check_package(base="kitchen")

        assert (status, findings_of_the_rule(report)) == (0, [])
        assert [each["rule"] for each in report["ran"]].count("SHT-023") == 1

    def test_the_finding_quotes_the_field_and_the_condition(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(PAST_END, base="kitchen")

        [finding] = findings_of_the_rule(report)
        assert finding["quote"].startswith("shots[0].out_s is 45 and footage[0].duration_s is 41.2")

    def test_a_generated_package_is_not_asked_at_all(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package()

        listed = [each["rule"] for each in report["ran"] + report["skipped"]]
        assert "SHT-023" not in listed
