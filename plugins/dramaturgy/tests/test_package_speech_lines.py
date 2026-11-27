"""SHT-042: the narration line that a lip-sync shot names sits in that shot and is lip-synced."""

from __future__ import annotations

from dataclasses import replace

import pytest
from dramakit.cli import EXIT_FAILED
from dramakit.findings import FixKind
from dramakit.package_speech_lines import speech_lines
from issue_docs import one, paths, skipped
from lipsync_docs import lines_added, lip_sync_shot, spoken
from package_docs import Json, MakeSubject
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NOTHING = "no lip-sync shot names a narration line"
VOICE_OVER_OF_S01 = "narration_s01"
WRONG_LINE = {**lip_sync_shot(1, VOICE_OVER_OF_S01), **lines_added(spoken("s02"))}


def of_rule(report: Json, rule: str) -> list[tuple[str, str]]:
    return [(each["path"], each["severity"]) for each in report["findings"] if each["rule"] == rule]


class TestALineThatSitsInItsShot:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_have_no_lip_sync_shot_so_the_check_is_skipped(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert skipped(lambda: speech_lines(make_subject(base=base))) == NOTHING

    def test_a_lip_sync_shot_that_names_its_own_lip_sync_line_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**lip_sync_shot(1, "line_fisherman"), **lines_added(spoken("s02"))}

        assert speech_lines(make_subject(edits)) == []

    def test_two_lip_sync_shots_with_a_line_each_pass(self, make_subject: MakeSubject) -> None:
        edits = {
            **lip_sync_shot(1, "line_a"),
            **lip_sync_shot(2, "line_b"),
            **lines_added(spoken("s02", "line_a"), spoken("s03", "line_b")),
        }

        assert speech_lines(make_subject(edits)) == []


class TestALineOfAnotherShot:
    @pytest.mark.parametrize(
        ("line", "shot_of_line"),
        [
            pytest.param(VOICE_OVER_OF_S01, "s01", id="the voice-over line of another shot"),
            pytest.param("line_s04", "s04", id="the lip-sync line of another shot"),
        ],
    )
    def test_it_is_a_finding_at_the_speech_ref_of_the_shot(
        self, make_subject: MakeSubject, line: str, shot_of_line: str
    ) -> None:
        elsewhere = spoken("s04", "line_s04")
        edits = {**lip_sync_shot(1, line), **lines_added(spoken("s02"), elsewhere)}

        issue = one(speech_lines(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "shots[1].speech_ref",
            f"Shot 's02' names the line '{line}', which sits in shot '{shot_of_line}'.",
        )

    def test_the_quote_says_which_line_of_the_list_sits_where_and_how_it_is_spoken(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(speech_lines(make_subject(WRONG_LINE)))

        assert issue.quote == (
            "shots[1].speech_ref is 'narration_s01' and narration[0].shot_id is 's01', "
            "with the delivery voice_over; a lip-sync shot speaks a line that sits in it"
        )

    def test_the_fix_is_to_name_the_line_of_the_shot_or_write_one(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(speech_lines(make_subject(WRONG_LINE)))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Set speech_ref to the id of the lip-sync line of shot 's02', "
            "or write that line if the shot has none.",
        )

    def test_a_lip_sync_shot_with_no_line_of_its_own_is_told_all_the_same(
        self, make_subject: MakeSubject
    ) -> None:
        edits = lip_sync_shot(1, VOICE_OVER_OF_S01)

        assert paths(speech_lines(make_subject(edits))) == ["shots[1].speech_ref"]

    def test_every_such_shot_is_a_finding_in_list_order(self, make_subject: MakeSubject) -> None:
        edits = {
            **lip_sync_shot(3, VOICE_OVER_OF_S01),
            **lip_sync_shot(1, VOICE_OVER_OF_S01),
            **lines_added(spoken("s02", "line_a")),
        }

        assert paths(speech_lines(make_subject(edits))) == [
            "shots[1].speech_ref",
            "shots[3].speech_ref",
        ]

    def test_the_place_of_the_line_in_the_list_is_the_place_quoted(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **lip_sync_shot(1, "line_c"),
            **lines_added(spoken("s02"), spoken("s03", "line_c")),
        }

        assert "narration[2].shot_id is 's03'" in one(speech_lines(make_subject(edits))).quote

    def test_the_first_line_with_an_id_is_the_one_the_shot_names(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **lip_sync_shot(1, "line_x"),
            **lines_added(spoken("s03", "line_x"), spoken("s02", "line_x")),
        }

        assert "narration[1].shot_id is 's03'" in one(speech_lines(make_subject(edits))).quote


class TestAnOwnLineThatIsSpokenOver:
    @pytest.fixture
    def edits(self) -> Json:
        return {
            **lip_sync_shot(1, "line_fisherman"),
            **lines_added(spoken("s02", delivery="voice_over")),
        }

    def test_it_is_a_finding_at_the_speech_ref(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        issue = one(speech_lines(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "shots[1].speech_ref",
            "Shot 's02' names the line 'line_fisherman', which sits in the shot as a voice-over, "
            "not as a lip-sync line.",
        )

    def test_the_quote_and_the_fix_name_the_delivery(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        issue = one(speech_lines(make_subject(edits)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].speech_ref is 'line_fisherman' and narration[1].delivery_mode is voice_over; "
            "the voice of a lip-sync shot is a line in lip_sync delivery",
            FixKind.CREATIVE,
            "Make the line a lip_sync line, or take speech_ref out of the shot and let the shot "
            "carry the voice-over.",
        )


class TestWhatIsLeftToTheOtherChecks:
    def test_a_name_that_no_line_has_is_left_to_the_package_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert speech_lines(make_subject(lip_sync_shot(1, "line_missing"))) == []

    def test_a_package_with_no_line_at_all_passes_a_name_it_cannot_look_up(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**lip_sync_shot(1, "line_fisherman"), "narration": []}

        assert speech_lines(make_subject(edits)) == []

    def test_a_lip_sync_shot_that_names_no_line_is_left_to_the_shape_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: speech_lines(make_subject(lip_sync_shot(1)))) == NOTHING

    def test_a_shot_that_is_not_lip_sync_and_names_a_line_is_left_to_the_shape_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].speech_ref": VOICE_OVER_OF_S01}

        assert skipped(lambda: speech_lines(make_subject(edits))) == NOTHING

    def test_a_line_named_twice_is_told_at_the_second_shot_when_no_shape_check_runs(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **lip_sync_shot(1, "line_a"),
            **lip_sync_shot(2, "line_a"),
            **lines_added(spoken("s02", "line_a")),
        }

        assert paths(speech_lines(make_subject(edits))) == ["shots[2].speech_ref"]

    def test_a_line_named_twice_is_left_to_the_shape_check_when_it_runs(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **lip_sync_shot(1, "line_a"),
            **lip_sync_shot(2, "line_a"),
            **lines_added(spoken("s02", "line_a")),
        }
        subject = replace(make_subject(edits), scheduled=frozenset({"package.speech_refs"}))

        assert speech_lines(subject) == []

    def test_the_first_shot_to_name_a_line_that_is_not_its_own_is_told_even_then(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **lip_sync_shot(1, "line_b"),
            **lip_sync_shot(2, "line_b"),
            **lines_added(spoken("s03", "line_b")),
        }
        subject = replace(make_subject(edits), scheduled=frozenset({"package.speech_refs"}))

        assert paths(speech_lines(subject)) == ["shots[1].speech_ref"]


class TestAtTheStagesOfTheCommand:
    def test_before_the_lines_are_written_the_stage_waits_for_them(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", edits=WRONG_LINE)

        _, report, _ = check_at(package, "--stage", "shots")

        skipped_for = {each["rule"]: each["reason"] for each in report["skipped"]}
        assert (of_rule(report, "SHT-042"), skipped_for["SHT-042"]) == (
            [],
            "narration is not written yet: the stage audio (skill drama-audio) writes it",
        )

    @pytest.mark.parametrize("stage", ["shots", "audio", "package"])
    def test_a_package_that_holds_the_lines_is_told_the_wrong_one_at_the_stage(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        package = write_cut(None, edits=WRONG_LINE)

        status, report, _ = check_at(package, "--stage", stage)

        assert (status, of_rule(report, "SHT-042")) == (
            EXIT_FAILED,
            [("shots[1].speech_ref", "error")],
        )

    def test_the_audio_stage_tells_the_wrong_line_the_audio_skill_has_written(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("audio", edits=WRONG_LINE)

        status, report, _ = check_at(package, "--stage", "audio")

        assert (status, of_rule(report, "SHT-042")) == (
            EXIT_FAILED,
            [("shots[1].speech_ref", "error")],
        )

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_script(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("script"), "--stage", "script")

        due = {entry["rule"] for entry in (*at["ran"], *at["skipped"])}
        assert ("SHT-042" in due, "SHT-042" in earlier["later"]) == (True, True)

    def test_the_right_line_passes_the_audio_stage(self, write_cut: WriteCut) -> None:
        edits = {**lip_sync_shot(1, "line_fisherman"), **lines_added(spoken("s02"))}

        _, report, _ = check_at(write_cut("audio", edits=edits), "--stage", "audio")

        ran = [each["rule"] for each in report["ran"]]
        assert (of_rule(report, "SHT-042"), "SHT-042" in ran) == ([], True)
