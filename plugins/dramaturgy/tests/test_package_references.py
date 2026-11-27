"""PKG-002: the shots, scenes and lines that sound names exist, and no sound or clip id repeats."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_references import references
from issue_docs import skipped
from package_docs import Json, MakeSubject, one, paths

NO_RECORD = "the package holds no clip, narration line, cue or overlay, so no id can be checked"

# Each edit makes one record name an id the example does not define: edits, path, message.
DANGLING = [
    pytest.param(
        {"shots[2].speech_ref": "narration_s09"},
        "shots[2].speech_ref",
        "Shot 's03' plays the narration line 'narration_s09', which the package does not have.",
        id="the speech of a shot",
    ),
    pytest.param(
        {"narration[0].shot_id": "s99"},
        "narration[0].shot_id",
        "Narration line 'narration_s01' is spoken over the shot 's99', "
        "which the package does not have.",
        id="the shot of a narration line",
    ),
    pytest.param(
        {"narration[0].scene_id": "sc9"},
        "narration[0].scene_id",
        "Narration line 'narration_s01' belongs to the scene 'sc9', "
        "which the package does not have.",
        id="the scene of a narration line",
    ),
    pytest.param(
        {"audio_cues[0].shot_id": "s99"},
        "audio_cues[0].shot_id",
        "Audio cue 'cue_bed' sits on the shot 's99', which the package does not have.",
        id="the shot of a cue",
    ),
    pytest.param(
        {"overlays[0].shot_id": "s99"},
        "overlays[0].shot_id",
        "Overlay 'line_s01' sits on the shot 's99', which the package does not have.",
        id="the shot of an overlay",
    ),
]


def again(section: str) -> dict[str, object]:
    """The edit that appends a copy of the first record of a list, which defines its id twice."""
    return {section: lambda old: [*old, old[0]]}


# Each edit makes a list define an id twice: edits, the path of the second definition.
REPEATED = [
    pytest.param(again("narration"), "narration[1].id", id="a line"),
    pytest.param(again("audio_cues"), "audio_cues[1].id", id="a cue"),
    pytest.param(again("overlays"), "overlays[1].id", id="an overlay"),
]

# Faults of lists whose ids a check of their own stage holds apart; this check does not read them.
LEFT_TO_THEIR_STAGE = [
    pytest.param(again("script.beats"), id="a beat id used twice"),
    pytest.param({"script.beats[1].pays_off": ["b1", "b9"]}, id="a beat a payoff names"),
    pytest.param({"scenes[0].beat_ids": ["b1", "b9"]}, id="a beat of a scene"),
    pytest.param({"shots[1].scene_id": "sc9"}, id="the scene of a shot"),
    pytest.param({"shots[2].continuity_from": "s99"}, id="the shot a shot continues from"),
    pytest.param({"assets[0].subject_id": "ghost"}, id="the subject of an asset"),
    pytest.param({"assets[1].depends_on": ["ghost"]}, id="an asset another asset depends on"),
    pytest.param(again("characters"), id="a character id used twice"),
    pytest.param(again("assets"), id="an asset id used twice"),
    pytest.param({"shots[3].id": "s02"}, id="a shot id used twice"),
    pytest.param({"scenes[1].id": "sc1"}, id="a scene id used twice"),
    pytest.param({"shots[0].characters": ["stranger"]}, id="a character of a shot"),
]


class TestAPackageWithSoundReferences:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_name_only_ids_they_define(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert references(make_subject(base=base)) == []

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_a_package_with_no_record_to_check_is_skipped_not_passed(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        subject = make_subject(BARE, base=base)

        assert skipped(lambda: references(subject)) == NO_RECORD

    def test_one_clip_is_enough_to_be_checked(self, make_subject: MakeSubject) -> None:
        subject = make_subject(BARE | {"footage": lambda old: old[:1]}, base="kitchen")

        assert references(subject) == []

    def test_a_line_that_a_shot_plays_is_enough_to_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(BARE | {"shots": lambda old: [{**old[0], "speech_ref": "line_x"}]})

        assert paths(references(subject)) == ["shots[0].speech_ref"]

    def test_a_line_that_a_shot_plays_may_be_one_that_plays_over_another_shot(
        self, make_subject: MakeSubject
    ) -> None:
        assert references(make_subject({"shots[1].speech_ref": "narration_s01"})) == []

    @pytest.mark.parametrize("edits", LEFT_TO_THEIR_STAGE)
    def test_what_the_check_of_another_stage_holds_is_not_read_here(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert references(make_subject(edits)) == []


class TestADanglingReference:
    @pytest.mark.parametrize(("edits", "path", "message"), DANGLING)
    def test_it_is_a_finding_at_the_field_that_names_the_id(
        self, make_subject: MakeSubject, edits: Json, path: str, message: str
    ) -> None:
        issue = one(references(make_subject(edits)))

        assert (issue.path, issue.message) == (path, message)

    def test_the_quote_gives_the_field_and_the_ids_that_would_have_been_right(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(references(make_subject({"narration[0].shot_id": "s99"})))

        assert issue.quote == (
            "narration[0].shot_id is 's99'; the ids in shots[].id are 's01', 's02', 's03', 's04'"
        )

    def test_a_list_with_no_ids_says_so_instead_of_listing_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].speech_ref": "line_x", "narration": []}, base="kitchen")

        issue = one(references(subject))

        assert issue.quote == "shots[0].speech_ref is 'line_x'; narration[].id lists no id"

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(references(make_subject({"overlays[0].shot_id": "s99"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Name an id the package has, or add a record with the id 's99'.",
        )

    def test_an_id_named_in_several_places_is_a_finding_in_each(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration[0].shot_id": "s99", "overlays[0].shot_id": "s99"})

        assert paths(references(subject)) == ["narration[0].shot_id", "overlays[0].shot_id"]

    def test_faults_of_different_records_are_all_reported(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"audio_cues[0].shot_id": "s99", "overlays[0].shot_id": "s98"})

        assert set(paths(references(subject))) == {"audio_cues[0].shot_id", "overlays[0].shot_id"}


class TestAnIdDefinedTwice:
    @pytest.mark.parametrize(("edits", "path"), REPEATED)
    def test_the_second_definition_is_the_finding(
        self, make_subject: MakeSubject, edits: Json, path: str
    ) -> None:
        issue = one(references(make_subject(edits)))

        assert issue.path == path

    def test_a_clip_is_one_of_the_lists(self, make_subject: MakeSubject) -> None:
        issue = one(references(make_subject(again("footage"), base="kitchen")))

        assert (issue.path, issue.message) == (
            "footage[2].id",
            "The clip id 'A001_C003' is already the id of footage[0].",
        )

    def test_it_says_where_the_id_was_first_defined(self, make_subject: MakeSubject) -> None:
        issue = one(references(make_subject(again("audio_cues"))))

        assert (issue.message, issue.quote) == (
            "The audio cue id 'cue_bed' is already the id of audio_cues[0].",
            "audio_cues[1].id is 'cue_bed', as audio_cues[0].id is; "
            "an id names one record of its list",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(references(make_subject(again("audio_cues"))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give one of the two audio cues another id, and point what names it at the right one.",
        )

    def test_a_third_definition_is_reported_against_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration": lambda old: [old[0], {**old[0]}, {**old[0]}]})

        assert [issue.message for issue in references(subject)] == [
            "The narration line id 'narration_s01' is already the id of narration[0].",
            "The narration line id 'narration_s01' is already the id of narration[0].",
        ]

    def test_the_same_id_in_two_different_lists_is_not_a_repeat(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"audio_cues[0].id": "line_s01"})

        assert references(subject) == []
