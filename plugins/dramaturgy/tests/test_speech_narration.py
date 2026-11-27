"""SND-012 to SND-014: the narration voices the script, names its speakers and keeps its words."""

from __future__ import annotations

from dataclasses import replace

import pytest
from dramakit.cli import EXIT_OK
from dramakit.findings import FixKind
from dramakit.speech_narration import narration_in_script, script_voiced, voice_over_speaker
from dramakit.subject import unread_script
from issue_docs import one, paths, skipped
from report_docs import due, findings_of, reasons
from speech_docs import Json, MakeSubject, line, narration, screenplay
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NO_NARRATION: Json = {"narration": []}
WORDLESS_PIECE = "the brief orders a wordless piece, so the script owes no narration"
NOTHING_SPOKEN = "the script has no spoken word, so it leaves nothing to voice"
NO_VOICE_OVER = "the package has no voice-over line"
NO_CAST = "the package declares no character, so no line can be given a voice"
NO_TEXT = "the package has no narration line, so no narration text can be judged"
WORDLESS_HELD = "the brief orders a wordless piece, so DLG-013 holds its narration"
SPEECH = "I'm coming at six. Keep one warm for me."
SCRIPT = screenplay(("NELL", SPEECH), ("BAKER", "Fine."))
# The harbour example speaks one block of seven words, and the kitchen example one of six.
HARBOUR_SPEECH = "7 spoken words in 1 dialogue block"
NARRATION_RULES = pytest.mark.parametrize("rule", ["SND-012", "SND-013", "SND-014"])


class TestAScriptThatIsVoiced:
    def test_the_example_voices_its_one_spoken_line(self, make_subject: MakeSubject) -> None:
        assert script_voiced(make_subject()) == []

    def test_a_narration_that_voices_only_part_of_the_script_is_not_told_here(
        self, make_subject: MakeSubject
    ) -> None:
        script = screenplay(("JOE", "One two."), ("MARA", "Three four."))

        assert script_voiced(make_subject(narration(line("One two.")), script=script)) == []


class TestAScriptThatSpeaksAndIsVoicedByNobody:
    def test_it_is_a_finding_on_the_narration_that_counts_what_is_spoken(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(script_voiced(make_subject(NO_NARRATION)))

        assert (issue.path, issue.message) == (
            "narration",
            f"The script has {HARBOUR_SPEECH}, and the package has no narration line, "
            "so nothing is voiced.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(script_voiced(make_subject(NO_NARRATION)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            f"narration lists no line while the script holds {HARBOUR_SPEECH}; a spoken line of "
            "the script is a narration line of the shot that carries it",
            FixKind.CREATIVE,
            "Write a narration line for each spoken line of the script, voice-over or lip-sync, "
            "on the shot that carries it, or take the speech out of the script if the piece is "
            "to be silent.",
        )

    @pytest.mark.parametrize(
        ("turns", "held"),
        [
            pytest.param([("JOE", "One.")], "1 spoken word in 1 dialogue block", id="the least"),
            pytest.param(
                [("JOE", "One two."), ("MARA", "Three.")],
                "3 spoken words in 2 dialogue blocks",
                id="two blocks",
            ),
            pytest.param(
                [("JOE", "One two."), ("MARA", "[sighs] ...")],
                "2 spoken words in 1 dialogue block",
                id="a block of directions alone is not counted",
            ),
        ],
    )
    def test_words_and_blocks_are_counted_in_the_message(
        self, make_subject: MakeSubject, turns: list[tuple[str, str]], held: str
    ) -> None:
        issue = one(script_voiced(make_subject(NO_NARRATION, script=screenplay(*turns))))

        assert issue.message == (
            f"The script has {held}, and the package has no narration line, so nothing is voiced."
        )

    def test_a_footage_piece_is_told_as_well(self, make_subject: MakeSubject) -> None:
        issue = one(script_voiced(make_subject(NO_NARRATION, base="kitchen")))

        assert issue.message.startswith("The script has 6 spoken words in 1 dialogue block,")


class TestWhatIsLeftToOtherRules:
    def test_a_wordless_piece_is_held_to_silence_by_another_rule(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**NO_NARRATION, "brief.wordless": True})

        assert skipped(lambda: script_voiced(subject)) == WORDLESS_PIECE

    @pytest.mark.parametrize(
        "script",
        [
            pytest.param(screenplay(), id="no dialogue"),
            pytest.param(screenplay(("JOE", "[sighs] ...")), id="directions alone"),
        ],
    )
    def test_a_script_that_says_nothing_leaves_nothing_to_voice(
        self, make_subject: MakeSubject, script: str
    ) -> None:
        subject = make_subject(NO_NARRATION, script=script)

        assert skipped(lambda: script_voiced(subject)) == NOTHING_SPOKEN


class TestAVoiceOverThatNamesItsSpeaker:
    def test_the_example_names_its_narrator(self, make_subject: MakeSubject) -> None:
        assert voice_over_speaker(make_subject()) == []

    def test_a_lip_sync_line_with_no_speaker_is_left_to_the_rule_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            line("Dawn.", ident="over", speaker="narrator"),
            line("Door.", ident="sync", shot="s02", mode="lip_sync"),
        )

        assert voice_over_speaker(make_subject(edits)) == []


class TestAVoiceOverThatNamesNobody:
    def test_it_is_a_finding_at_the_speaker_of_the_line(self, make_subject: MakeSubject) -> None:
        issue = one(voice_over_speaker(make_subject(narration(line("Dawn.")))))

        assert (issue.path, issue.message) == (
            "narration[0].speaker_ref",
            "The voice-over line 'narration_s01' names no speaker, so it takes the default "
            "voice of the voice profile and not the voice of a character.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(voice_over_speaker(make_subject(narration(line("Dawn.")))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "narration[0].speaker_ref is not set while the package declares characters; the "
            "voice of a line is the voice of its speaker",
            FixKind.CREATIVE,
            "Set speaker_ref to the character who speaks the line, the narrator included. "
            "If the default voice is meant, waive this with that reason.",
        )

    def test_each_line_with_no_speaker_is_told_at_its_own_place_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            line("One.", ident="a", speaker="narrator"),
            line("Two.", ident="b", shot="s02"),
            line("Three.", ident="c", shot="s03"),
        )

        assert paths(voice_over_speaker(make_subject(edits))) == [
            "narration[1].speaker_ref",
            "narration[2].speaker_ref",
        ]

    def test_a_very_long_id_is_cut_in_the_message(self, make_subject: MakeSubject) -> None:
        issue = one(voice_over_speaker(make_subject(narration(line("Dawn.", ident="x" * 75)))))

        assert f"'{'x' * 57}...'" in issue.message


class TestWhenThereIsNothingToJudge:
    def test_a_package_with_no_narration_has_no_voice_over(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: voice_over_speaker(make_subject(NO_NARRATION))) == NO_VOICE_OVER

    def test_lip_sync_lines_alone_are_no_voice_over(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Door.", shot="s02", mode="lip_sync"))

        assert skipped(lambda: voice_over_speaker(make_subject(edits))) == NO_VOICE_OVER

    def test_a_package_with_no_cast_leaves_the_default_voice_to_the_user(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: voice_over_speaker(subject)) == NO_CAST


class TestANarrationThatKeepsTheScript:
    def test_the_example_says_the_one_line_of_its_script(self, make_subject: MakeSubject) -> None:
        assert narration_in_script(make_subject()) == []

    def test_a_footage_piece_that_voices_its_line_is_not_told(
        self, make_subject: MakeSubject
    ) -> None:
        assert narration_in_script(make_subject(base="kitchen")) == []

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("I\u2019m coming at six. Keep one warm for me.", id="a curly apostrophe"),
            pytest.param("i'm COMING at six. keep one warm for me.", id="other case"),
            pytest.param("I'm  coming at six.\n Keep one warm for me.", id="other spacing"),
        ],
    )
    def test_spellings_of_the_same_words_are_the_same_line(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        subject = make_subject(narration(line(text)), script=SCRIPT)

        assert narration_in_script(subject) == []

    def test_a_line_that_the_script_wraps_over_two_rows_is_one_line(
        self, make_subject: MakeSubject
    ) -> None:
        script = screenplay(("NELL", "I'm coming at six.\nKeep one warm for me."))

        assert narration_in_script(make_subject(narration(line(SPEECH)), script=script)) == []

    def test_the_tags_of_the_voice_text_are_not_part_of_the_comparison(
        self, make_subject: MakeSubject
    ) -> None:
        voiced = {**line(SPEECH), "tts_text": "[calm] I'm coming at six... [short pause] keep one"}

        assert narration_in_script(make_subject(narration(voiced), script=SCRIPT)) == []

    def test_lines_may_come_in_any_order_and_a_script_line_may_be_said_twice(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            line("Fine.", ident="b", shot="s02", speaker="baker"),
            line(SPEECH, ident="a", speaker="nell"),
            line(SPEECH, ident="c", shot="s03", speaker="nell"),
        )

        assert narration_in_script(make_subject(edits, script=SCRIPT)) == []

    def test_a_lip_sync_line_is_read_like_a_voice_over(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Fine.", shot="s02", mode="lip_sync"))

        assert narration_in_script(make_subject(edits, script=SCRIPT)) == []


class TestANarrationThatLeavesTheScript:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("I'm coming at six. Keep one warm.", id="a word left out"),
            pytest.param("I'm coming at six. Keep one cold for me.", id="a word changed"),
            pytest.param("Well, I'm coming at six. Keep one warm for me.", id="a word added"),
            pytest.param("I'm coming at six, keep one warm for me.", id="a stop turned to a comma"),
            pytest.param("I'm coming at six. Keep one warm for me", id="the last stop left out"),
            pytest.param("I'm coming at six.", id="a part of the block"),
            pytest.param("I'm coming at six. Keep one warm for me. Fine.", id="two blocks joined"),
            pytest.param("[calm] I'm coming at six. Keep one warm for me.", id="a tag in the text"),
        ],
    )
    def test_a_text_that_is_no_line_of_the_script_is_a_finding_at_the_text(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        issue = one(narration_in_script(make_subject(narration(line(text)), script=SCRIPT)))

        assert issue.path == "narration[0].text"

    def test_the_message_names_the_line(self, make_subject: MakeSubject) -> None:
        issue = one(narration_in_script(make_subject(narration(line("Dawn.")), script=SCRIPT)))

        assert issue.message == (
            "The text of the narration line 'narration_s01' is not a line that the script "
            "speaks, so the voice would say words the script does not hold."
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(narration_in_script(make_subject(narration(line("Dawn.")), script=SCRIPT)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "narration[0].text is 'Dawn.'; no dialogue block of the script reads the same, case, "
            "spacing and apostrophes aside",
            FixKind.CREATIVE,
            "Copy the spoken line from the script into text and keep the tags and pause marks in "
            "tts_text. If the words are meant to change, change the script first and then the "
            "line.",
        )

    def test_each_stray_is_told_at_its_own_place_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            line("One.", ident="a"),
            line("Fine.", ident="b", shot="s02"),
            line("Two.", ident="c", shot="s03"),
        )

        assert paths(narration_in_script(make_subject(edits, script=SCRIPT))) == [
            "narration[0].text",
            "narration[2].text",
        ]

    def test_a_long_text_is_cut_in_the_quote(self, make_subject: MakeSubject) -> None:
        issue = one(narration_in_script(make_subject(narration(line("w" * 80)), script=SCRIPT)))

        assert f"narration[0].text is '{'w' * 57}...';" in issue.quote

    def test_the_marks_of_emphasis_in_the_script_belong_to_its_line(
        self, make_subject: MakeSubject
    ) -> None:
        script = screenplay(("NELL", "I said *six*."))
        plain = make_subject(narration(line("I said six.")), script=script)
        marked = make_subject(narration(line("I said *six*.")), script=script)

        assert (len(narration_in_script(plain)), narration_in_script(marked)) == (1, [])

    def test_a_script_that_speaks_nothing_leaves_every_line_astray(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(narration(line("Dawn.")), script=screenplay())

        assert paths(narration_in_script(subject)) == ["narration[0].text"]


class TestWhenThereIsNoNarrationTextToJudge:
    def test_a_wordless_piece_is_held_to_silence_by_another_rule(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"brief.wordless": True})

        assert skipped(lambda: narration_in_script(subject)) == WORDLESS_HELD

    def test_a_package_with_no_narration_has_no_text_to_compare(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: narration_in_script(make_subject(NO_NARRATION))) == NO_TEXT

    def test_a_run_that_stops_before_the_script_has_nothing_to_compare_with(
        self, make_subject: MakeSubject
    ) -> None:
        staged = replace(make_subject(), fountain=None)

        assert skipped(lambda: narration_in_script(staged)) == unread_script()


class TestAtTheStagesOfTheCommand:
    def test_the_audio_stage_warns_about_a_script_nobody_voices_and_does_not_block(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("audio", edits=NO_NARRATION)

        status, report, _ = check_at(package, "--stage", "audio")

        assert (status, findings_of(report, "SND-012")) == (EXIT_OK, [("narration", "warning")])

    def test_the_whole_package_is_told_the_same_once(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut(None, edits=NO_NARRATION))

        assert findings_of(report, "SND-012") == [("narration", "warning")]

    @NARRATION_RULES
    def test_a_package_that_voices_its_script_passes_the_stage_and_the_rule_ran(
        self, write_cut: WriteCut, rule: str
    ) -> None:
        _, report, _ = check_at(write_cut("audio"), "--stage", "audio")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (findings_of(report, rule), rule in ran) == ([], True)

    def test_a_line_with_no_speaker_warns_at_the_audio_stage_and_does_not_block(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("audio", edits=narration(line("Dawn.")))

        status, report, _ = check_at(package, "--stage", "audio")

        assert (status, findings_of(report, "SND-013")) == (
            EXIT_OK,
            [("narration[0].speaker_ref", "warning")],
        )

    def test_a_footage_piece_with_no_narrator_is_not_asked_for_a_speaker(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("audio", base="kitchen"), "--stage", "audio")

        assert (findings_of(report, "SND-013"), reasons(report)["SND-013"]) == ([], NO_CAST)

    @NARRATION_RULES
    def test_the_rule_is_due_at_the_audio_stage_and_still_to_come_at_the_shots(
        self, write_cut: WriteCut, rule: str
    ) -> None:
        _, at, _ = check_at(write_cut("audio"), "--stage", "audio")
        _, earlier, _ = check_at(write_cut("shots"), "--stage", "shots")

        assert (rule in due(at), rule in earlier["later"]) == (True, True)

    def test_a_line_that_leaves_the_script_warns_at_the_audio_stage_and_does_not_block(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("audio", edits=narration(line("Dawn.", speaker="narrator")))

        status, report, _ = check_at(package, "--stage", "audio")

        assert (status, findings_of(report, "SND-014")) == (
            EXIT_OK,
            [("narration[0].text", "warning")],
        )

    def test_the_whole_package_tells_a_text_that_leaves_the_script_once(
        self, write_cut: WriteCut
    ) -> None:
        edits = narration(line("Dawn.", speaker="narrator"))

        _, report, _ = check_at(write_cut(None, edits=edits))

        assert findings_of(report, "SND-014") == [("narration[0].text", "warning")]

    def test_a_footage_piece_that_keeps_its_script_passes_and_the_rule_ran(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("audio", base="kitchen"), "--stage", "audio")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (findings_of(report, "SND-014"), "SND-014" in ran) == ([], True)
