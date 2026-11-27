"""DLG-012: what the speaker check finds in action lines, and what it leaves to the scene."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import FixKind
from dramakit.fountain import DEFAULT_SOURCE, Element, Kind, Script
from dramakit.fountain_parser import parse
from dramakit.fountain_speakers import FIX, speakers_labelled

MakeScript = Callable[..., Script]

LEFT_CURLY = "\N{LEFT DOUBLE QUOTATION MARK}"
RIGHT_CURLY = "\N{RIGHT DOUBLE QUOTATION MARK}"
LEFT_ANGLE = "\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}"
RIGHT_ANGLE = "\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}"

LABEL = "Speech after a name and a colon sits in an action line: "
QUOTED = "Quoted speech sits in an action line with no speaker cue: "
UNQUOTED = "Unquoted speech sits in an action line with no speaker cue: "
GLUED = "A speaker cue has no blank line before it, so the line after it is action: "

SPEECH_VERBS = [
    *("say", "says", "said", "ask", "asks", "asked", "reply", "replies", "replied"),
    *("whisper", "whispers", "whispered", "shout", "shouts", "shouted", "yell", "yells", "yelled"),
    *("murmur", "murmurs", "murmured", "mutter", "mutters", "muttered"),
    *("answer", "answers", "answered", "call", "calls", "called", "cry", "cries", "cried"),
    *("snap", "snaps", "snapped", "bark", "barks", "barked", "add", "adds", "added"),
    *("announce", "announces", "announced", "insist", "insists", "insisted"),
    *("explain", "explains", "explained", "declare", "declares", "declared"),
    *("demand", "demands", "demanded", "suggest", "suggests", "suggested"),
    *("warn", "warns", "warned", "tell", "tells", "told"),
    *("continue", "continues", "continued", "admit", "admits", "admitted"),
]
# Labels before a colon that name a kind of text, and so no one who speaks.
NOT_SPEAKERS = [
    *("SUPER", "TITLE", "CHYRON", "CAPTION", "CAPTIONS", "SUBTITLE", "SUBTITLES", "TEXT", "SIGN"),
    *("CARD", "SFX", "SOUND", "SOUNDS", "MUSIC", "NOTE", "NOTES", "WARNING", "INSERT", "LATER"),
    *("MEANWHILE", "FLASHBACK", "DREAM", "TIME", "DATE", "PLACE", "LOCATION", "SCREEN", "ACT"),
    *("SCENE", "PART", "CHAPTER", "EPISODE", "DAY", "NIGHT", "END", "CREDITS", "LYRICS", "SONG"),
]


def messages(text: str) -> list[str]:
    return [issue.message for issue in speakers_labelled(parse(text))]


def after_a_cue(text: str, name: str = "JOE") -> str:
    """The text after a proper dialogue block, so that the script knows the speaker by name."""
    return f"{name}\nHi.\n\n{text}"


class TestLabelledWithAColon:
    @pytest.mark.parametrize(
        "row",
        [
            "MARA: I can't do this anymore.",
            'MARA: "Hello."',
            "MARA (V.O.): I can't do this anymore.",
            "MRS ADEYEMI: Hello.",
            "OLD MAN JOE: Hello.",
            "JOE'S MUM: Hello.",
            "J.R.: Hello.",
            "MARA-LEE: Hello.",
            "R2D2: Beep.",
            "MRS O'BRIEN: Hello.",
            "MR J.R.: Hello.",
            "ROBOT R2D2: Beep.",
            "OLD MARA-LEE: Hello.",
            "MIDNIGHT: Hello.",
            "SUPERMAN: Hello.",
        ],
    )
    def test_a_name_in_capitals_and_a_colon_is_speech(self, row: str) -> None:
        assert messages(row) == [LABEL + row]

    @pytest.mark.parametrize(
        "row",
        [
            "THE OLD MAN JOE: Hello.",
            "MARA:",
            "MARA:Hello.",
            "Mara waits. MARA: Hello.",
            "DAY 3: Hello.",
            "mara: Hello.",
        ],
    )
    def test_a_label_that_is_not_one_is_left_alone(self, row: str) -> None:
        assert messages(row) == []

    @pytest.mark.parametrize("word", NOT_SPEAKERS)
    def test_a_label_for_a_kind_of_text_is_not_a_speaker(self, word: str) -> None:
        # After an action line, because Title:, Notes: and Date: at the start are the title page.
        assert messages(f"Mara waits.\n{word}: Something happens.") == []

    @pytest.mark.parametrize(
        "row", ["TEXT ON SCREEN: Hello.", "FLASH SOUNDS: Gunshots.", "END CREDITS: Hello."]
    )
    def test_any_word_of_a_label_may_make_it_a_kind_of_text(self, row: str) -> None:
        assert messages(row) == []

    def test_a_label_of_that_kind_is_a_speaker_once_the_script_cues_it(self) -> None:
        text = after_a_cue("SIGN: Open.", name="SIGN")

        assert messages(text) == [LABEL + "SIGN: Open."]

    @pytest.mark.parametrize(
        ("mark_open", "mark_close"),
        [('"', '"'), (LEFT_CURLY, RIGHT_CURLY), (LEFT_ANGLE, RIGHT_ANGLE)],
    )
    def test_a_name_and_a_colon_before_a_quotation_is_speech(
        self, mark_open: str, mark_close: str
    ) -> None:
        row = f"Mara: {mark_open}Hello.{mark_close}"

        assert messages(row) == [LABEL + row]

    @pytest.mark.parametrize(
        "row",
        [
            'Mrs Adeyemi: "Hello."',
            'Narrator: "Once upon a time."',
            'Joe: "Hi" and waits.',
            'Q: "What happened?"',
        ],
    )
    def test_a_name_with_one_or_two_words_may_speak(self, row: str) -> None:
        assert messages(row) == [LABEL + row]

    @pytest.mark.parametrize(
        "row",
        [
            "Mara: Hello.",
            "Note: the door sticks.",
            "Later: Mara arrives.",
            'Old Man Joe: "Hi."',
            'Mara waits. Joe: "Hi."',
            'Mara:"Hello."',
            'mara: "Hello."',
            "An end card reads: New kitchen, six weeks.",
        ],
    )
    def test_a_name_without_a_quotation_is_not_taken_for_speech(self, row: str) -> None:
        assert messages(row) == []

    def test_a_name_without_a_quotation_is_speech_once_the_script_cues_it(self) -> None:
        assert messages(after_a_cue("Joe: Hello.")) == [LABEL + "Joe: Hello."]

    def test_a_known_speaker_is_known_whatever_its_case(self) -> None:
        assert messages(after_a_cue("Joe: Hello.", name="@joe")) == [LABEL + "Joe: Hello."]

    def test_a_note_in_brackets_between_the_name_and_the_colon_does_not_hide_the_label(
        self,
    ) -> None:
        row = "Joe (whispering): Hello."
        quoted = 'Mara (whispering): "Hello."'

        assert messages(after_a_cue(row)) == [LABEL + row]
        assert messages(quoted) == [LABEL + quoted]

    def test_a_name_with_a_note_and_no_quotation_is_left_alone_until_the_script_cues_it(
        self,
    ) -> None:
        assert messages("Mara (whispering): Hello.") == []


class TestQuotedSpeechAfterAVerb:
    @pytest.mark.parametrize("verb", SPEECH_VERBS)
    def test_a_verb_of_speech_before_a_quotation(self, verb: str) -> None:
        row = f'Mara {verb} "Hello."'

        assert messages(row) == [QUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            'Mara says, "Hello."',
            'Mara says: "Hello."',
            'Mara says , : "Hello."',
            'Mara says"Hello."',
            'Mara calls out "Hello."',
            'Mara calls out, "Hello."',
            'Mara Says "Hello."',
            'MARA SAYS "Hello."',
            f"Mara says {LEFT_CURLY}Hello.{RIGHT_CURLY}",
            f"Mara says {LEFT_ANGLE}Hello.{RIGHT_ANGLE}",
            'Mara waits at the door and says "Hello."',
        ],
    )
    def test_punctuation_case_and_quotation_marks_vary(self, row: str) -> None:
        assert messages(row) == [QUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            "Mara says nothing.",
            "She calls the dog.",
            "Mara said it twice.",
            'Mara reads "War and Peace".',
            'A sign reads "CLOSED".',
            'Mara waits at the "Gull" bar.',
            'Mara holds "the" key.',
            'Mara says hello to "Joe" at the gate.',
            'Mara recalls "Hello."',
        ],
    )
    def test_a_quotation_that_nobody_says_is_left_alone(self, row: str) -> None:
        assert messages(row) == []

    def test_text_that_a_sign_says_in_quotes_is_read_as_speech(self) -> None:
        # A sign cannot be told from a person; the message shows the row for the writer to judge.
        row = 'The sign says "CLOSED".'

        assert messages(row) == [QUOTED + row]


class TestQuotedSpeechBeforeAVerb:
    @pytest.mark.parametrize("verb", SPEECH_VERBS)
    def test_a_quotation_before_a_name_and_a_verb_of_speech(self, verb: str) -> None:
        row = f'"Where?" Joe {verb}.'

        assert messages(row) == [QUOTED + row]

    @pytest.mark.parametrize("pronoun", ["she", "he", "they", "it", "She", "HE"])
    def test_a_pronoun_may_stand_for_the_name(self, pronoun: str) -> None:
        row = f'"Where?" {pronoun} asks.'

        assert messages(row) == [QUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            '"Where?", Joe asks.',
            '"Where?"Joe asks.',
            '"Where." Joe asks.',
            f"{LEFT_CURLY}Where?{RIGHT_CURLY} Joe asks.",
            f"{LEFT_ANGLE}Where?{RIGHT_ANGLE} Joe asks.",
            '"Where?" Joe asks, his voice trembling.',
        ],
    )
    def test_punctuation_and_quotation_marks_vary(self, row: str) -> None:
        assert messages(row) == [QUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            '"Closed." The door swings.',
            '"Closed." Joe reads the sign.',
            '"Closed." joe asks.',
            '"Closed." Joe',
            '"Closed." Joe addresses the crew.',
        ],
    )
    def test_a_quotation_followed_by_something_else_is_left_alone(self, row: str) -> None:
        assert messages(f"Mara waits. {row}") == []


class TestAQuotationAlone:
    @pytest.mark.parametrize(
        "row",
        [
            '"You don\'t understand how hard this is."',
            '"Wait up."',
            '"Wait for me"',
            '"Wait for me!"',
            '"Wait for me?"',
            '"Wait for me".',
            '"Wait for me"!',
            '"Wait for me"?',
            f"{LEFT_CURLY}Wait for me.{RIGHT_CURLY}",
            f"{LEFT_ANGLE}Wait for me.{RIGHT_ANGLE}",
        ],
    )
    def test_a_row_that_is_a_spoken_line_of_two_words_or_more(self, row: str) -> None:
        assert messages(f"Mara waits.\n{row}") == [QUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            '"Hello."',
            '"Hello"',
            '"don\'t"',
            '"Hello" "there"',
            '"Hello" there',
            'Mara reads the "Gull".',
        ],
    )
    def test_a_single_word_or_a_row_with_more_in_it_is_left_alone(self, row: str) -> None:
        assert messages(f"Mara waits.\n{row}") == []

    def test_the_row_is_placed_by_its_line(self) -> None:
        script = parse('Mara waits.\n"Wait for me."\nShe sits.')

        assert [issue.path for issue in speakers_labelled(script)] == [f"{DEFAULT_SOURCE}:2"]


class TestUnquotedSpeech:
    @pytest.mark.parametrize(
        "row",
        [
            "I can't do this anymore.",
            "I'm coming at six.",
            "I\N{RIGHT SINGLE QUOTATION MARK}ll be there.",
            "You're late.",
            "Keep your voice down.",
            "Give it to me.",
            "My coffee is cold.",
            "Do it yourself.",
            "The keys are yours.",
            "Mara says you can go.",
            "He reads his phone: It's your sister.",
            "Mara waits. I can't.",
        ],
    )
    def test_i_or_you_outside_quotation_marks_is_speech(self, row: str) -> None:
        assert messages(row) == [UNQUOTED + row]

    @pytest.mark.parametrize(
        "row",
        ["Where were you?", "Is Dad's peel still on that wall?", "Mara waits. Is it over?"],
    )
    def test_a_question_outside_quotation_marks_is_speech(self, row: str) -> None:
        assert messages(row) == [UNQUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            "\N{EM DASH} Six weeks, no regrets.",
            "\N{EM DASH}Six weeks, no regrets.",
            "\N{EN DASH} Six weeks, no regrets.",
            "- Six weeks, no regrets.",
        ],
    )
    def test_a_row_that_opens_with_a_dash_is_speech(self, row: str) -> None:
        assert messages(f"Mara waits.\n{row}") == [UNQUOTED + row]

    @pytest.mark.parametrize(
        "row",
        [
            "Mara tells Joe she is leaving.",
            "She says she'll come.",
            "We see the harbour wake.",
            "The old mine shaft collapses.",
            "Mara checks the I.D. badge.",
            "It's late and Joe waits.",
            "-3 degrees on the dial.",
            "\N{EM DASH}",
            "- - -",
            "An end card reads: New kitchen, six weeks.",
        ],
    )
    def test_third_person_action_is_left_alone(self, row: str) -> None:
        assert messages(f"Mara waits.\n{row}") == []

    @pytest.mark.parametrize(
        "row",
        [
            'A sign reads "ARE YOU OPEN?"',
            'Mara reads "Is it you?" on the card.',
            'Mara frowns. "You can\'t."',
            'The card says "I was here" in pencil.',
        ],
    )
    def test_words_in_quotation_marks_are_not_counted_as_unquoted(self, row: str) -> None:
        assert UNQUOTED not in "".join(messages(row))

    def test_a_row_with_two_faults_is_one_issue_for_the_first(self) -> None:
        row = 'Joe says "Hi." I wait.'

        assert messages(row) == [QUOTED + row]

    def test_a_name_and_a_colon_with_nothing_quoted_is_unquoted_speech_when_it_says_i(
        self,
    ) -> None:
        row = "Mara: I can't."

        assert messages(row) == [UNQUOTED + row]

    def test_the_row_is_placed_by_its_line(self) -> None:
        script = parse("Mara waits.\nI can't.\nShe sits.")

        assert [(i.path, i.message) for i in speakers_labelled(script)] == [
            (f"{DEFAULT_SOURCE}:2", UNQUOTED + "I can't.")
        ]


class TestACueWithoutABlankLine:
    def test_a_known_speaker_in_the_middle_of_an_action_is_a_cue_that_lost_its_blank_line(
        self,
    ) -> None:
        text = after_a_cue("Mara waits.\nJOE\nIt's late.\nShe nods.")

        script = parse(text)

        assert [(i.path, i.message) for i in speakers_labelled(script)] == [
            (f"{DEFAULT_SOURCE}:5", GLUED + "JOE")
        ]

    def test_the_lines_around_the_cue_are_not_taken_for_speech(self) -> None:
        text = after_a_cue("Mara waits.\nJOE\nIt's late.\nShe nods.")

        assert [m for m in messages(text) if not m.endswith("JOE")] == []

    @pytest.mark.parametrize("row", ["JOE (V.O.)", "ANYONE (CONT'D)", "JOE (O.S.)"])
    def test_an_extension_makes_a_cue_without_help_from_the_script(self, row: str) -> None:
        text = f"Mara waits.\n{row}\nIt's late.\nShe nods."

        assert messages(text) == [GLUED + row]

    @pytest.mark.parametrize("row", ["JOE", "ANYONE", "SUDDENLY"])
    def test_a_name_in_capitals_that_the_script_never_cues_is_left_alone(self, row: str) -> None:
        assert messages(f"Mara waits.\n{row}\nIt's late.\nShe nods.") == []

    def test_a_known_speaker_is_known_whatever_its_case(self) -> None:
        text = after_a_cue("Mara waits.\nJOE\nIt's late.\nShe nods.", name="@Joe")

        assert messages(text) == [GLUED + "JOE"]

    def test_a_cue_with_one_line_after_it_is_found(self) -> None:
        assert messages(after_a_cue("Mara waits.\nJOE\nIt's late.")) == [GLUED + "JOE"]

    def test_the_first_row_of_an_action_has_a_blank_line_before_it(
        self, make_script: MakeScript
    ) -> None:
        script = make_script(
            elements=(Element(Kind.CHARACTER, "JOE"), Element(Kind.ACTION, "JOE (V.O.)\nLate.")),
        )

        assert speakers_labelled(script) == []

    def test_a_cue_that_ends_its_paragraph_has_nothing_after_it_to_lose(self) -> None:
        assert messages(after_a_cue("Mara waits.\nJOE")) == []

    def test_a_proper_cue_is_not_action_and_so_not_looked_at(self) -> None:
        assert messages(after_a_cue("Mara waits.\n\nJOE\nIt's late.")) == []

    def test_a_cue_that_is_long_or_not_in_capitals_is_not_a_cue(self) -> None:
        text = after_a_cue(f"Mara waits.\nJoe\n{'JOE ' * 30}\nShe nods.")

        assert messages(text) == []


class TestWhatIsLeftAlone:
    def test_dialogue_is_not_action(self) -> None:
        text = 'MARA\n"Hello," she says.\n(softly)\nBye.\n\nJOE\nMARA: Hi.'

        assert messages(text) == []

    def test_a_heading_a_transition_and_a_centered_line_are_not_action(self) -> None:
        text = 'INT. KITCHEN: DAY\n\nCUT TO:\n\n> MARA: "Hello." <\n\n~MARA: "la la"'

        assert messages(text) == []

    def test_a_plain_scene_has_nothing_to_report(self) -> None:
        text = "Mist lies on flat water. Mara coils a wet rope on the pier.\nJoe waits."

        assert messages(text) == []


class TestIssues:
    def test_an_issue_places_the_row_and_gives_the_fix(self) -> None:
        script = parse("Mara waits.\n\nMARA: Hello.", "pier.fountain")

        [issue] = speakers_labelled(script)

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            "pier.fountain:3",
            LABEL + "MARA: Hello.",
            "pier.fountain: every spoken line sits under a speaker cue",
            FixKind.CREATIVE,
            FIX,
        )

    def test_each_row_of_a_paragraph_is_its_own_issue(self) -> None:
        text = 'MARA: Hello.\nMara waits.\nJoe says "Hi."'

        assert [(i.path, i.message) for i in speakers_labelled(parse(text))] == [
            (f"{DEFAULT_SOURCE}:1", LABEL + "MARA: Hello."),
            (f"{DEFAULT_SOURCE}:3", QUOTED + 'Joe says "Hi."'),
        ]

    def test_a_row_that_is_faulty_in_two_ways_is_one_issue_for_the_first(self) -> None:
        row = 'Mara: "Hello," she says.'

        assert messages(row) == [LABEL + row]

    def test_a_row_is_shown_on_one_line(self) -> None:
        assert messages('"Where?"   Joe\tasks.') == [QUOTED + '"Where?" Joe asks.']

    def test_a_long_row_is_shown_in_part(self) -> None:
        row = "MARA: " + "x" * 100

        [message] = messages(row)

        assert (len(message) - len(LABEL), message.endswith("...")) == (50, True)

    def test_emphasis_marks_do_not_hide_the_speech(self) -> None:
        assert messages("*MARA:* Hello.") == [LABEL + "MARA: Hello."]

    def test_a_script_made_by_code_is_placed_by_its_file_alone(
        self, make_script: MakeScript
    ) -> None:
        script = make_script(elements=(Element(Kind.ACTION, "MARA: Hello."),))

        assert [i.path for i in speakers_labelled(script)] == [DEFAULT_SOURCE]

    def test_an_empty_script_has_no_issue(self) -> None:
        assert speakers_labelled(Script()) == []


class TestHostileText:
    @pytest.mark.parametrize(
        "row",
        [
            "says" + " " * 100_000 + "x",
            "says" + "," * 100_000,
            "says " * 50_000,
            '"' + "a" * 100_000,
            '"a ' * 50_000,
            '" ' * 50_000,
            '"x" ' * 30_000 + "says",
            "A " * 50_000 + ":",
            "A: " * 50_000,
            "MARA " * 30_000 + ": x",
            "Mara: " * 30_000,
            "(" * 50_000 + "MARA:",
            f"{LEFT_ANGLE}" * 50_000,
            '"x"' + " " * 100_000 + "Joe",
            "I " * 50_000,
            "I'" * 50_000,
            "you " * 50_000 + "?",
            "? " * 50_000,
            "\N{EM DASH} " * 50_000,
            "- " * 50_000,
            '"you ' * 50_000,
        ],
    )
    def test_a_long_row_is_read_in_reasonable_time(self, row: str) -> None:
        assert all(
            isinstance(i.message, str) for i in speakers_labelled(parse(f"Mara waits. {row}"))
        )

    @pytest.mark.parametrize("seed", range(100))
    def test_scripts_of_odd_lines_never_crash_the_check(
        self, odd_text: Callable[[int], str], seed: int
    ) -> None:
        script = parse(odd_text(seed))

        assert all(i.path.startswith(script.source) for i in speakers_labelled(script))
