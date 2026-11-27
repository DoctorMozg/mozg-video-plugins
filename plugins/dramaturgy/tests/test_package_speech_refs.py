"""SHT-032: a lip-sync shot names its own line, and no other shot names one."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_speech_refs import speech_refs
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject

NOTHING = "the package lists no shot"


def lip_sync(shot: int, line: str | None = None) -> dict[str, object]:
    """The edit that makes a shot of the harbour example a lip-sync shot, naming a line."""
    return {f"shots[{shot}].audio_content": "speech_lipsync", f"shots[{shot}].speech_ref": line}


class TestShotsThatNameTheirLines:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_have_no_lip_sync_shot_and_no_line_named(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert speech_refs(make_subject(base=base)) == []

    def test_a_package_with_no_shot_is_skipped_not_passed(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: speech_refs(make_subject(BARE))) == NOTHING

    def test_a_lip_sync_shot_that_names_a_line_passes(self, make_subject: MakeSubject) -> None:
        assert speech_refs(make_subject(lip_sync(1, "line_fisherman"))) == []

    def test_two_lip_sync_shots_with_a_line_each_pass(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**lip_sync(1, "line_a"), **lip_sync(2, "line_b")})

        assert speech_refs(subject) == []

    def test_a_line_the_package_does_not_have_is_left_to_the_package_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert speech_refs(make_subject(lip_sync(1, "line_missing"))) == []

    @pytest.mark.parametrize("content", ["none", "ambience"])
    def test_a_voice_over_or_silent_shot_that_names_no_line_passes(
        self, make_subject: MakeSubject, content: str
    ) -> None:
        assert speech_refs(make_subject({"shots[1].audio_content": content})) == []


class TestALipSyncShotWithNoLine:
    def test_it_is_a_finding_at_the_speech_ref(self, make_subject: MakeSubject) -> None:
        issue = one(speech_refs(make_subject(lip_sync(1))))

        assert (issue.path, issue.message) == (
            "shots[1].speech_ref",
            "Shot 's02' is a lip-sync shot and names no narration line.",
        )

    def test_the_quote_and_the_fix_say_where_the_voice_comes_from(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(speech_refs(make_subject(lip_sync(1))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].speech_ref is not set and the audio_content of the shot is speech_lipsync; "
            "the voice of a lip-sync shot is the line it names",
            FixKind.CREATIVE,
            "Set speech_ref to the id of the line that the speaker of the shot says.",
        )

    def test_every_such_shot_is_a_finding_in_list_order(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**lip_sync(3), **lip_sync(1)})

        assert paths(speech_refs(subject)) == ["shots[1].speech_ref", "shots[3].speech_ref"]


class TestAShotThatIsNotLipSyncAndNamesALine:
    @pytest.mark.parametrize(
        ("shot", "content"),
        [pytest.param(1, "ambience", id="ambience"), pytest.param(2, "none", id="none")],
    )
    def test_it_is_a_finding_at_the_speech_ref(
        self, make_subject: MakeSubject, shot: int, content: str
    ) -> None:
        issue = one(speech_refs(make_subject({f"shots[{shot}].speech_ref": "narration_s01"})))

        assert (issue.path, issue.quote) == (
            f"shots[{shot}].speech_ref",
            f"shots[{shot}].speech_ref is 'narration_s01' and the audio_content of the shot is "
            f"{content}; only a speech_lipsync shot names a line, and a voice-over line is "
            "placed by its own shot_id",
        )

    def test_the_message_and_the_fix_name_the_way_out(self, make_subject: MakeSubject) -> None:
        issue = one(speech_refs(make_subject({"shots[1].speech_ref": "narration_s01"})))

        assert (issue.message, issue.fix_kind, issue.suggested_fix) == (
            "Shot 's02' names the line 'narration_s01' and is not a lip-sync shot.",
            FixKind.CREATIVE,
            "Take speech_ref out of the shot, or make the shot a lip-sync shot.",
        )

    def test_a_line_over_a_voice_over_shot_is_placed_by_the_line_not_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].speech_ref": "narration_s01"})

        assert paths(speech_refs(subject)) == ["shots[0].speech_ref"]


class TestALineNamedByTwoShots:
    def test_the_second_shot_is_the_finding(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**lip_sync(1, "line_a"), **lip_sync(2, "line_a")})

        issue = one(speech_refs(subject))

        assert (issue.path, issue.message) == (
            "shots[2].speech_ref",
            "Shot 's03' names the line 'line_a', which shot 's02' names already.",
        )

    def test_the_quote_and_the_fix_say_that_each_shot_has_its_own_line(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**lip_sync(1, "line_a"), **lip_sync(2, "line_a")})

        issue = one(speech_refs(subject))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[2].speech_ref is 'line_a', as shots[1].speech_ref is; "
            "each lip-sync shot has a line of its own",
            FixKind.CREATIVE,
            "Write a line for shot 's03', or merge the two shots.",
        )

    def test_a_third_shot_is_reported_against_the_first(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {**lip_sync(0, "line_a"), **lip_sync(1, "line_a"), **lip_sync(2, "line_a")}
        )

        assert [issue.message for issue in speech_refs(subject)] == [
            "Shot 's02' names the line 'line_a', which shot 's01' names already.",
            "Shot 's03' names the line 'line_a', which shot 's01' names already.",
        ]

    def test_a_voice_over_shot_that_takes_a_line_a_lip_sync_shot_has_is_two_faults(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**lip_sync(1, "line_a"), "shots[2].speech_ref": "line_a"})

        assert [issue.path for issue in speech_refs(subject)] == ["shots[2].speech_ref"] * 2

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({**lip_sync(1, "line_a"), **lip_sync(2, "line_b")}, id="two lines"),
            pytest.param(lip_sync(1, "line_a"), id="one line"),
        ],
    )
    def test_lines_that_differ_are_not_shared(self, make_subject: MakeSubject, edits: Json) -> None:
        assert speech_refs(make_subject(edits)) == []
