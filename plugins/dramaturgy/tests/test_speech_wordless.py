"""DLG-013: a piece the brief orders wordless has no dialogue, no lip-sync shot and no narration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.fountain import Element, Kind, Script
from dramakit.fountain_parser import parse
from dramakit.speech_wordless import wordless_piece
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from package_docs import dropping
from speech_docs import Json, line, narration, screenplay
from stage_docs import cut, subject_at

MakeSubject = Callable[..., Subject]
MakeDocument = Callable[..., Json]

WORDLESS: Json = {"brief.wordless": True}
LIP_SYNC_SHOT: Json = {"shots[1].audio_content": "speech_lipsync"}
NO_VOICE: Json = {"narration": [], **WORDLESS}


def silent(
    make_subject: MakeSubject,
    edits: Mapping[str, object] | None = None,
    *,
    script: str | None = None,
) -> Subject:
    """The harbour example ordered wordless with its narration taken out, so only `edits` speak."""
    return make_subject({**NO_VOICE, **(edits or {})}, script=script or screenplay())


class TestAPieceThatIsNotWordless:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({}, id="the example"),
            pytest.param({"brief.wordless": False}, id="said false"),
            pytest.param(dropping("brief", "wordless"), id="not said"),
        ],
    )
    def test_the_check_is_skipped_not_passed(self, make_subject: MakeSubject, edits: Json) -> None:
        reason = skipped(lambda: wordless_piece(make_subject(edits)))

        assert reason == "the brief does not order a wordless piece"

    def test_speech_is_welcome_there(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"brief.wordless": False, **LIP_SYNC_SHOT})

        assert skipped(lambda: wordless_piece(subject)).startswith("the brief does not order")


class TestAWordlessPieceWithoutWords:
    def test_a_piece_that_says_nothing_holds(self, make_subject: MakeSubject) -> None:
        assert wordless_piece(silent(make_subject)) == []

    def test_a_dialogue_block_of_directions_alone_has_no_words(
        self, make_subject: MakeSubject
    ) -> None:
        subject = silent(make_subject, script=screenplay(("JOE", "[sighs] ...")))

        assert wordless_piece(subject) == []

    def test_a_narration_line_of_directions_alone_has_no_words(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WORDLESS, **narration(line("[sighs]", mode="voice_over"))}

        assert wordless_piece(make_subject(edits, script=screenplay())) == []

    def test_ambience_and_none_are_the_sound_of_a_wordless_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].audio_content": "none", "shots[1].audio_content": "ambience"}

        assert wordless_piece(silent(make_subject, edits)) == []


class TestDialogueInAWordlessPiece:
    def test_the_example_speaks_through_its_narrator_in_the_script_and_in_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(WORDLESS)
        source = subject.script.source

        assert paths(wordless_piece(subject)) == [f"{source}:6", "narration[0]"]

    def test_each_block_is_flagged_at_the_line_it_begins_on(
        self, make_subject: MakeSubject
    ) -> None:
        script = screenplay(("JOE", "One two."), ("MARA", "Three."), ("JOE", "[sighs]"))
        subject = silent(make_subject, script=script)

        assert paths(wordless_piece(subject)) == [
            f"{subject.script.source}:4",
            f"{subject.script.source}:7",
        ]

    def test_the_finding_names_the_speaker_the_words_and_the_way_out(
        self, make_subject: MakeSubject
    ) -> None:
        subject = silent(make_subject, script=screenplay(("JOE (V.O.)", "One two three.")))

        issue = one(wordless_piece(subject))

        assert (issue.message, issue.quote, issue.fix_kind) == (
            "The brief orders a wordless piece, but JOE says 3 words in the script.",
            f"{subject.script.source}:4 holds a dialogue block of 3 spoken words "
            "while brief.wordless is true",
            FixKind.CREATIVE,
        )
        assert issue.suggested_fix == (
            "Take the speech out of the script and let the picture or the sound say it, "
            "or lift the wordless order in the brief when the user wants speech."
        )

    def test_words_that_no_cue_owns_are_still_speech(self, make_subject: MakeSubject) -> None:
        orphan = Script(elements=(Element(Kind.DIALOGUE, "Nobody owns this."),))
        subject = replace(silent(make_subject), fountain=orphan)

        issue = one(wordless_piece(subject))

        assert issue.message.startswith("The brief orders a wordless piece, but a character says")

    def test_a_very_long_name_is_cut_in_the_message(self, make_subject: MakeSubject) -> None:
        subject = silent(make_subject, script=screenplay(("X" * 75, "Hello there.")))

        issue = one(wordless_piece(subject))

        assert "X" * 57 + "..." in issue.message


class TestLipSyncInAWordlessPiece:
    def test_a_lip_sync_shot_is_flagged_at_its_sound(self, make_subject: MakeSubject) -> None:
        issue = one(wordless_piece(silent(make_subject, LIP_SYNC_SHOT)))

        assert (issue.path, issue.fix_kind) == ("shots[1].audio_content", FixKind.CREATIVE)

    def test_the_finding_names_the_shot_and_what_to_write_instead(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(wordless_piece(silent(make_subject, LIP_SYNC_SHOT)))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The brief orders a wordless piece, but shot s02 is written for lip-synced speech.",
            "shots[1].audio_content is speech_lipsync while brief.wordless is true",
            "Write the shot ambience or none, and take its narration line out, "
            "or lift the wordless order in the brief when the user wants speech.",
        )

    def test_every_lip_sync_shot_is_flagged_in_the_order_of_the_package(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[3].audio_content": "speech_lipsync", **LIP_SYNC_SHOT}

        assert paths(wordless_piece(silent(make_subject, edits))) == [
            "shots[1].audio_content",
            "shots[3].audio_content",
        ]


class TestNarrationInAWordlessPiece:
    @pytest.mark.parametrize("mode", ["voice_over", "lip_sync"])
    def test_a_line_with_words_is_flagged_whichever_way_it_is_delivered(
        self, make_subject: MakeSubject, mode: str
    ) -> None:
        edits = {**WORDLESS, **narration(line("Hello there.", mode=mode, speaker="fisherman"))}

        subject = make_subject(edits, script=screenplay())

        assert paths(wordless_piece(subject)) == ["narration[0]"]

    def test_the_finding_names_the_line_and_its_words(self, make_subject: MakeSubject) -> None:
        issue = one(wordless_piece(make_subject(WORDLESS, script=screenplay())))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The brief orders a wordless piece, but the line narration_s01 gives the voice "
            "7 words.",
            "narration[0] holds 7 spoken words while brief.wordless is true",
            "Take the line out, or lift the wordless order in the brief when the user wants "
            "speech.",
        )

    def test_the_words_are_counted_in_the_text_the_voice_reads(
        self, make_subject: MakeSubject
    ) -> None:
        voiced = {**line("Hello there.", shot="s01"), "tts_text": "[calm] Hello there friend."}
        subject = make_subject({**WORDLESS, **narration(voiced)}, script=screenplay())

        assert "3 words" in one(wordless_piece(subject)).message

    def test_each_line_is_judged_where_it_stands(self, make_subject: MakeSubject) -> None:
        edits = {
            **WORDLESS,
            **narration(
                line("[sighs]", ident="narration_s01"),
                line("Hello.", ident="narration_s02", shot="s02"),
                line("Again.", ident="narration_s03", shot="s03"),
            ),
        }

        subject = make_subject(edits, script=screenplay())

        assert paths(wordless_piece(subject)) == ["narration[1]", "narration[2]"]


class TestEverythingAtOnce:
    def test_the_dialogue_the_shots_and_the_lines_come_in_that_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**WORDLESS, **LIP_SYNC_SHOT})

        assert paths(wordless_piece(subject)) == [
            f"{subject.script.source}:6",
            "shots[1].audio_content",
            "narration[0]",
        ]


class TestPartsThatAreNotWrittenYet:
    def test_before_the_shots_and_the_lines_the_script_alone_is_judged(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        document = cut(make_document({**WORDLESS, **LIP_SYNC_SHOT}), "script")
        read = subject_at(document, "script", shipped_catalog)
        subject = replace(read, fountain=parse(screenplay(("JOE", "Hello.")), "script.fountain"))

        assert paths(wordless_piece(subject)) == ["script.fountain:4"]

    def test_before_the_lines_the_shots_are_judged_and_the_lines_are_not(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        document = cut(make_document({**WORDLESS, **LIP_SYNC_SHOT}), "shots")
        read = subject_at(document, "shots", shipped_catalog)
        subject = replace(read, fountain=parse(screenplay(), "script.fountain"))

        assert paths(wordless_piece(subject)) == ["shots[1].audio_content"]

    def test_a_script_not_read_yet_leaves_the_check_skipped_and_says_so(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        document = cut(make_document(WORDLESS), "shots")

        reason = skipped(lambda: wordless_piece(subject_at(document, "shots", shipped_catalog)))

        assert "the Fountain script is not read yet" in reason
