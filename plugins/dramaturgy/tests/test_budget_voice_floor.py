"""TIM-016: a lip-sync line runs at least as long as the shortest voice the generator takes."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, lines_made, lip_sync, runner
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.cli import EXIT_FAILED
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from issue_docs import one, paths, skipped
from lipsync_docs import FISHERMAN_SPEAKS, lines_added, lip_sync_shot, spoken
from package_docs import Json
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NO_LIP_SYNC = "no lip-sync line sits in a generated shot of the package, so no voice can be judged"
SHORT_LINE = {
    **FISHERMAN_SPEAKS,
    **lip_sync_shot(1, "line_fisherman"),
    **lines_added(spoken("s02", seconds=1.2)),
}


@pytest.fixture
def floor(make_subject: MakeSubject) -> Run:
    return runner("budget.lipsync_floor", make_subject)


def speech(*lines: dict[str, object]) -> dict[str, object]:
    """Edits that replace the narration of the example with these lines."""
    return {"narration": lines_made(*lines)}


def of_rule(report: Json, rule: str) -> list[tuple[str, str]]:
    return [(each["path"], each["severity"]) for each in report["findings"] if each["rule"] == rule]


class TestWhatIsChecked:
    def test_the_example_has_no_lip_sync_voice_so_the_check_is_skipped_not_passed(
        self, floor: Run
    ) -> None:
        assert skipped(lambda: floor()) == NO_LIP_SYNC

    def test_a_voice_over_line_may_be_as_short_as_it_likes(self, floor: Run) -> None:
        edits = speech({"shot_id": "s02", "delivery_mode": "voice_over", "est_duration_s": 0.4})

        assert skipped(lambda: floor(edits)) == NO_LIP_SYNC

    def test_a_voice_over_line_beside_a_lip_sync_one_is_left_out_of_the_judgement(
        self, floor: Run
    ) -> None:
        edits = speech(
            {"shot_id": "s02", "delivery_mode": "voice_over", "est_duration_s": 0.4},
            lip_sync("s02", 3),
        )

        assert floor(edits) == []

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_sends_no_voice_to_the_generator(
        self, floor: Run, origin: str
    ) -> None:
        edits = {"shots[1].origin": origin, **speech(lip_sync("s02", 0.5))}

        assert skipped(lambda: floor(edits)) == NO_LIP_SYNC

    def test_a_line_of_a_shot_the_package_lacks_is_left_to_the_reference_checks(
        self, floor: Run
    ) -> None:
        assert skipped(lambda: floor(speech(lip_sync("s99", 0.5)))) == NO_LIP_SYNC

    def test_a_line_that_states_no_length_is_left_to_the_checks_of_its_words(
        self, floor: Run
    ) -> None:
        assert floor(speech(lip_sync("s02", None))) == []

    def test_the_check_needs_the_generator_profile_of_the_brief(self, floor: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            floor(base="kitchen")


class TestTheFloor:
    @pytest.mark.parametrize(
        ("length", "faults"),
        [(0.1, 1), (1.2, 1), (1.79, 1), (1.7999, 1), (1.8, 0), (1.8001, 0), (3, 0), (30.2, 0)],
    )
    def test_a_line_may_be_as_short_as_the_floor_and_no_shorter(
        self, floor: Run, length: float, faults: int
    ) -> None:
        assert len(floor(speech(lip_sync("s02", length)))) == faults

    def test_a_short_line_is_named_with_both_lengths_and_what_to_do(self, floor: Run) -> None:
        issue = one(floor(speech(lip_sync("s02", 1.2))))

        assert issue == Issue(
            "narration[0].est_duration_s",
            "The lip-sync line 'narration_1' runs about 1.2 s, under the 1.8 s that "
            "seedance-2.5 takes of a voice.",
            "narration[0].est_duration_s is 1.2 and seedance-2.5@1 has audio_min_s 1.8; the "
            "voice of a lip-sync shot is sent as an audio reference",
            FixKind.CREATIVE,
            "Lengthen the line to 1.8 s or more, join it to the line beside it, or deliver it "
            "as a voice-over.",
        )

    def test_each_short_line_is_a_finding_at_its_place_in_the_list(self, floor: Run) -> None:
        edits = speech(lip_sync("s01", 1), lip_sync("s02", 3), lip_sync("s03", 1.5))

        assert paths(floor(edits)) == [
            "narration[0].est_duration_s",
            "narration[2].est_duration_s",
        ]

    def test_two_short_lines_of_one_shot_are_both_told_though_together_they_are_long_enough(
        self, floor: Run
    ) -> None:
        edits = speech(lip_sync("s02", 1.2), lip_sync("s02", 1.2))

        assert len(floor(edits)) == 2

    def test_the_floor_comes_from_the_profile_not_from_the_code(
        self, floor: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, audio_min_s=3.0)

        issue = one(floor(speech(lip_sync("s02", 2.5)), catalog=catalog))

        assert issue.message.endswith("under the 3 s that seedance-2.5 takes of a voice.")

    def test_a_lower_floor_lets_the_shorter_line_pass(
        self, floor: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, audio_min_s=1.0)

        assert floor(speech(lip_sync("s02", 1.2)), catalog=catalog) == []


class TestTheLengthItReads:
    def test_a_measured_length_wins_over_the_estimate_and_is_named(self, floor: Run) -> None:
        issue = one(floor(speech(lip_sync("s02", 2.3, measured_duration_s=1.567))))

        assert (issue.path, issue.message) == (
            "narration[0].measured_duration_s",
            "The lip-sync line 'narration_1' runs about 1.567 s, under the 1.8 s that "
            "seedance-2.5 takes of a voice.",
        )

    def test_a_line_estimated_short_but_measured_long_enough_passes(self, floor: Run) -> None:
        assert floor(speech(lip_sync("s02", 1.2, measured_duration_s=2.1))) == []

    @pytest.mark.parametrize(("profile", "faults"), [("h3-max@1", 1), ("seedance-2.5@1", 0)])
    def test_the_floor_is_the_one_of_the_generator_the_brief_names(
        self, floor: Run, profile: str, faults: int
    ) -> None:
        edits = {"brief.generator_profile": profile, **speech(lip_sync("s02", 1.9))}

        assert len(floor(edits)) == faults


class TestAtTheStagesOfTheCommand:
    @pytest.mark.parametrize("stage", ["shots", "audio", "package"])
    def test_a_package_that_holds_the_short_line_is_told_it_once_at_each_stage(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        status, report, _ = check_at(write_cut(None, edits=SHORT_LINE), "--stage", stage)

        assert (status, of_rule(report, "TIM-016"), of_rule(report, "PKG-006")) == (
            EXIT_FAILED,
            [("narration[1].est_duration_s", "error")],
            [],
        )

    def test_the_audio_stage_tells_the_line_the_audio_skill_has_written(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("audio", edits=SHORT_LINE), "--stage", "audio")

        assert of_rule(report, "TIM-016") == [("narration[1].est_duration_s", "error")]

    def test_before_the_lines_are_written_the_stage_waits_for_them(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("shots", edits=SHORT_LINE), "--stage", "shots")

        reasons = {each["rule"]: each["reason"] for each in report["skipped"]}
        assert (of_rule(report, "TIM-016"), reasons["TIM-016"]) == (
            [],
            "narration is not written yet: the stage audio (skill drama-audio) writes it",
        )

    def test_the_whole_package_is_told_the_line_by_the_budget_check_and_not_by_the_export(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut(None, edits=SHORT_LINE))

        assert (of_rule(report, "TIM-016"), of_rule(report, "PKG-006")) == (
            [("narration[1].est_duration_s", "error")],
            [],
        )

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_script(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("script"), "--stage", "script")

        due = {entry["rule"] for entry in (*at["ran"], *at["skipped"])}
        assert ("TIM-016" in due, "TIM-016" in earlier["later"]) == (True, True)
