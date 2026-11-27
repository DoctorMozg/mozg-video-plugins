"""CHR-015: a character's voice names a voice_id, in the voice profile that the brief names."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.package_voices import character_voices
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from package_docs import MakeSubject, dropping
from stage_docs import MakeDocument, cut, subject_at

NO_VOICE = "no character has a voice or speaks a narration line"
NARRATOR = "characters[1].voice"
FISHERMAN = "characters[0].voice"


def voice(**fields: str) -> dict[str, object]:
    return {"profile": "eleven_v3@1", "voice_id": "Rachel", **fields}


def without_id(path: str) -> dict[str, object]:
    return {path: {"profile": "eleven_v3@1", "description": "warm"}}


class TestVoicesThatAreWhole:
    def test_the_harbour_example_gives_its_narrator_a_voice_of_the_profile_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        assert character_voices(make_subject()) == []

    def test_a_package_where_nobody_has_a_voice_or_speaks_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: character_voices(make_subject(BARE))) == NO_VOICE

    def test_the_kitchen_example_has_no_cast_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: character_voices(make_subject(base="kitchen"))) == NO_VOICE

    def test_a_character_who_neither_has_a_voice_nor_speaks_is_not_read(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters": lambda old: [*old, {"id": "extra", "name": "Extra"}]})

        assert character_voices(subject) == []

    def test_a_voice_that_names_no_profile_is_taken_for_the_one_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({NARRATOR: {"voice_id": "Rachel"}})

        assert character_voices(subject) == []

    def test_a_brief_that_names_no_voice_profile_leaves_the_profiles_uncompared(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**dropping("brief", "voice_profile"), f"{NARRATOR}.profile": "x@1"})

        assert character_voices(subject) == []


class TestAVoiceWithNoVoiceId:
    def test_the_voice_of_a_speaker_is_a_finding_at_the_voice_id(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(character_voices(make_subject(without_id(NARRATOR))))

        assert (issue.path, issue.message) == (
            f"{NARRATOR}.voice_id",
            "The character 'The narrator' speaks a narration line and has no voice_id.",
        )

    def test_the_voice_of_a_character_who_does_not_speak_is_a_finding_too(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(character_voices(make_subject(without_id(FISHERMAN))))

        assert (issue.path, issue.message) == (
            f"{FISHERMAN}.voice_id",
            "The voice of the character 'The fisherman' names no voice_id.",
        )

    def test_the_quote_and_the_fix_say_where_the_voice_comes_from(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(character_voices(make_subject(without_id(FISHERMAN))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            f"{FISHERMAN}.voice_id is not set; the voice of a line is the voice_id of its speaker",
            FixKind.CREATIVE,
            "Set voice_id to a voice of the voice profile that the brief names. "
            "Voices known for 'eleven_v3@1': 'Rachel' (its default).",
        )

    def test_the_voices_that_other_characters_use_are_listed_after_the_default(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({f"{NARRATOR}.voice_id": "Brian", **without_id(FISHERMAN)})

        issue = one(character_voices(subject))

        assert str(issue.suggested_fix).endswith(
            "Voices known for 'eleven_v3@1': 'Rachel' (its default), 'Brian'."
        )

    def test_a_voice_of_another_profile_is_not_offered_for_this_one(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {NARRATOR: voice(profile="eleven_v2@1", voice_id="Brian"), **without_id(FISHERMAN)}
        )

        issue = next(each for each in character_voices(subject) if each.path.endswith("voice_id"))

        assert "Brian" not in str(issue.suggested_fix)

    def test_a_brief_whose_profile_the_plugin_lacks_gets_the_fix_without_a_list(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "brief.voice_profile": "unknown@1",
                NARRATOR: {"voice_id": "Rachel"},
                FISHERMAN: {"description": "warm"},
            }
        )

        issue = one(character_voices(subject))

        assert issue.suggested_fix == (
            "Set voice_id to a voice of the voice profile that the brief names."
        )

    def test_a_voice_id_of_blanks_is_none(self, make_subject: MakeSubject) -> None:
        subject = make_subject({f"{NARRATOR}.voice_id": "  "})

        assert paths(character_voices(subject)) == [f"{NARRATOR}.voice_id"]

    def test_a_speaker_with_no_voice_at_all_is_a_finding_at_the_same_field(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration[0].speaker_ref": "fisherman"})

        issues = character_voices(subject)

        assert paths(issues) == [f"{FISHERMAN}.voice_id"]
        assert issues[0].message == (
            "The character 'The fisherman' speaks a narration line and has no voice_id."
        )

    def test_a_line_with_no_speaker_makes_no_character_a_speaker(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration[0].speaker_ref": None, NARRATOR: None})

        assert skipped(lambda: character_voices(subject)) == NO_VOICE

    def test_a_speaker_the_cast_does_not_declare_is_for_the_cast_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert character_voices(make_subject({"narration[0].speaker_ref": "stranger"})) == []

    def test_two_speakers_are_told_in_cast_order(self, make_subject: MakeSubject) -> None:
        second = {"id": "n2", "speaker_ref": "fisherman"}
        subject = make_subject(
            {"narration": lambda old: [old[0], {**old[0], **second}], f"{NARRATOR}.voice_id": None}
        )

        assert paths(character_voices(subject)) == [f"{FISHERMAN}.voice_id", f"{NARRATOR}.voice_id"]


class TestAVoiceOfAnotherProfile:
    def test_it_is_a_finding_at_the_profile(self, make_subject: MakeSubject) -> None:
        issue = one(character_voices(make_subject({f"{NARRATOR}.profile": "eleven_v2@1"})))

        assert (issue.path, issue.message) == (
            f"{NARRATOR}.profile",
            "The voice of the character 'The narrator' is a voice of 'eleven_v2@1', "
            "and the brief names 'eleven_v3@1'.",
        )

    def test_the_quote_and_the_fix_name_both_profiles(self, make_subject: MakeSubject) -> None:
        issue = one(character_voices(make_subject({f"{NARRATOR}.profile": "eleven_v2@1"})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            f"{NARRATOR}.profile is 'eleven_v2@1'; brief.voice_profile is 'eleven_v3@1'",
            FixKind.CREATIVE,
            "Set profile to 'eleven_v3@1' and pick a voice_id of that profile.",
        )

    def test_a_revision_of_the_same_profile_is_another_profile(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({f"{NARRATOR}.profile": "eleven_v3@2"})

        assert paths(character_voices(subject)) == [f"{NARRATOR}.profile"]

    def test_the_voice_of_a_character_who_does_not_speak_is_compared_too(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({FISHERMAN: voice(profile="eleven_v2@1")})

        assert paths(character_voices(subject)) == [f"{FISHERMAN}.profile"]

    def test_both_faults_of_one_voice_are_told_the_id_first(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({NARRATOR: {"profile": "eleven_v2@1"}})

        assert paths(character_voices(subject)) == [f"{NARRATOR}.voice_id", f"{NARRATOR}.profile"]


class TestBeforeTheNarrationIsWritten:
    @staticmethod
    def bible(
        make_document: MakeDocument, shipped_catalog: Catalog, edits: dict[str, object]
    ) -> Subject:
        return subject_at(cut(make_document(edits), "bible"), "bible", shipped_catalog)

    def test_a_voice_without_an_id_is_found_from_the_bible_stage_on(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        subject = self.bible(make_document, shipped_catalog, without_id(NARRATOR))

        assert paths(character_voices(subject)) == [f"{NARRATOR}.voice_id"]

    def test_who_will_speak_is_not_known_yet_so_a_character_with_no_voice_is_let_pass(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        subject = self.bible(make_document, shipped_catalog, {})

        assert character_voices(subject) == []

    @pytest.mark.parametrize("stage", ["audio", "package"])
    def test_once_the_lines_are_written_a_speaker_with_no_voice_is_found(
        self, make_document: MakeDocument, shipped_catalog: Catalog, stage: str
    ) -> None:
        edits = {"narration[0].speaker_ref": "fisherman"}
        written = subject_at(cut(make_document(edits), stage), stage, shipped_catalog)

        assert paths(character_voices(written)) == [f"{FISHERMAN}.voice_id"]
