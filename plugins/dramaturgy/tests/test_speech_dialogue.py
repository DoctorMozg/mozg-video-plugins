"""What the characters say in a script: the turns, their speakers and the lines they begin on."""

from __future__ import annotations

import pytest
from dramakit.fountain import DEFAULT_SOURCE, Element, Kind, Script
from dramakit.fountain_parser import parse
from dramakit.speech_dialogue import turns
from speech_docs import counted, screenplay


def heard(text: str) -> list[tuple[str | None, str, int]]:
    return [(turn.speaker, turn.text, turn.line) for turn in turns(parse(text, DEFAULT_SOURCE))]


class TestTurns:
    def test_a_script_without_dialogue_has_no_turns(self) -> None:
        assert heard("INT. PIER - DAWN\n\nMist lies on the water.\n") == []

    def test_a_turn_has_the_name_on_its_cue_the_words_and_the_line_they_begin_on(self) -> None:
        text = "INT. PIER - DAWN\n\nJOE\nHello there.\n"

        assert heard(text) == [("JOE", "Hello there.", 4)]

    def test_the_turns_come_in_script_order(self) -> None:
        text = screenplay(("JOE", "One."), ("MARA", "Two."), ("JOE", "Three."))

        assert [(speaker, said) for speaker, said, _ in heard(text)] == [
            ("JOE", "One."),
            ("MARA", "Two."),
            ("JOE", "Three."),
        ]

    def test_the_rows_of_a_block_are_joined_by_a_space(self) -> None:
        text = screenplay(("NARRATOR", "The harbour wakes\nbefore the town does."))

        assert heard(text) == [("NARRATOR", "The harbour wakes before the town does.", 4)]

    def test_an_extension_is_no_part_of_the_name(self) -> None:
        text = screenplay(("NARRATOR (V.O.)", "Morning."), ("JOSE (O.S.)", "Hola."))

        assert [speaker for speaker, _, _ in heard(text)] == ["NARRATOR", "JOSE"]

    def test_a_parenthetical_is_not_speech(self) -> None:
        text = screenplay(("JOE", "(quietly)\nHello there."))

        assert heard(text) == [("JOE", "Hello there.", 5)]

    def test_lyrics_are_not_speech(self) -> None:
        text = "INT. PIER - DAWN\n\nJOE\n~Sing a song\n"

        assert heard(text) == []

    def test_a_cue_is_not_a_speaker_for_the_action_after_the_block(self) -> None:
        script = Script(
            elements=(
                Element(Kind.CHARACTER, "JOE"),
                Element(Kind.DIALOGUE, "Hi."),
                Element(Kind.ACTION, "Mist lies."),
                Element(Kind.DIALOGUE, "Orphan."),
            )
        )

        assert [(turn.speaker, turn.text) for turn in turns(script)] == [
            ("JOE", "Hi."),
            (None, "Orphan."),
        ]

    def test_a_line_before_any_cue_has_no_speaker(self) -> None:
        script = Script(elements=(Element(Kind.DIALOGUE, "Orphan."),))

        assert [(turn.speaker, turn.text) for turn in turns(script)] == [(None, "Orphan.")]

    def test_blanks_around_the_rows_of_a_block_are_dropped(self) -> None:
        script = Script(
            elements=(
                Element(Kind.CHARACTER, "JOE"),
                Element(Kind.DIALOGUE, "  Hi.  \n  there  "),
            )
        )

        assert [turn.text for turn in turns(script)] == ["Hi. there"]

    def test_a_parenthetical_between_two_lines_keeps_the_speaker(self) -> None:
        script = Script(
            elements=(
                Element(Kind.CHARACTER, "JOE"),
                Element(Kind.DIALOGUE, "Hi."),
                Element(Kind.PARENTHETICAL, "smiling"),
                Element(Kind.DIALOGUE, "Bye."),
            )
        )

        assert [(turn.speaker, turn.text) for turn in turns(script)] == [
            ("JOE", "Hi."),
            ("JOE", "Bye."),
        ]

    def test_a_script_made_by_code_has_line_zero(self) -> None:
        script = Script(elements=(Element(Kind.CHARACTER, "JOE"), Element(Kind.DIALOGUE, "Hi.")))

        assert [turn.line for turn in turns(script)] == [0]

    @pytest.mark.parametrize(("cue", "name"), [("ZOË", "ZOË"), ("JOSÉ (O.S.)", "JOSÉ")])
    def test_a_name_with_accents_is_kept(self, cue: str, name: str) -> None:
        assert [speaker for speaker, _, _ in heard(screenplay((cue, "Hola.")))] == [name]


class TestWords:
    def test_a_turn_counts_the_words_a_voice_says(self) -> None:
        (turn,) = turns(parse(screenplay(("JOE", counted(12))), DEFAULT_SOURCE))

        assert turn.words == 12

    def test_a_tag_in_the_script_is_not_a_word(self) -> None:
        (turn,) = turns(parse(screenplay(("JOE", "[sighs] Go home.")), DEFAULT_SOURCE))

        assert turn.words == 2
