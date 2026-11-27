"""DLG-004: which dialogue blocks are stock lines only, and which words keep a block safe."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.speech_phrases import empty_phrases
from dramakit.speech_stock import STOCK, form_of, kind_of
from issue_docs import skipped
from speech_docs import MakeSubject, screenplay

SCRIPT = "harbour-morning.fountain"
NO_DIALOGUE = "the script has no dialogue block to read for stock lines"
GREETING = "a greeting"
EXPLAIN = "a request to explain"
TALK = "an announcement of a talk"
PICTURE = "a line that works only with the picture"


def kinds_found(make_subject: MakeSubject, speech: str) -> list[str]:
    """The kinds named for a single block that says `speech`, empty when it is not flagged."""
    issues = empty_phrases(make_subject(script=screenplay(("ANNA", speech))))
    return [kind for issue in issues for kind in issue.quote.rsplit("stock: ", 1)[1].split(" and ")]


class TestTheLinesThatAreStock:
    def test_the_example_says_nothing_stock(self, make_subject: MakeSubject) -> None:
        assert empty_phrases(make_subject()) == []

    @pytest.mark.parametrize(
        ("speech", "kind"),
        [
            pytest.param("Hello.", GREETING, id="hello"),
            pytest.param("Hello?", GREETING, id="hello as a question"),
            pytest.param("HELLO!!!", GREETING, id="capitals"),
            pytest.param("Hi there.", GREETING, id="hi there"),
            pytest.param("Hey, Anna.", GREETING, id="hey and a name"),
            pytest.param("Hello again, Anna.", GREETING, id="hello again and a name"),
            pytest.param("Good morning.", GREETING, id="good morning"),
            pytest.param("Good evening, everyone.", GREETING, id="good evening to all"),
            pytest.param("Goodbye.", GREETING, id="goodbye"),
            pytest.param("See you later.", GREETING, id="see you later"),
            pytest.param("How are you?", GREETING, id="how are you"),
            pytest.param("Nice to meet you, Boris.", GREETING, id="nice to meet you"),
            pytest.param("Hiya.", GREETING, id="hiya"),
            pytest.param("Howdy.", GREETING, id="howdy"),
            pytest.param("Greetings.", GREETING, id="greetings"),
            pytest.param("Welcome back.", GREETING, id="welcome back"),
            pytest.param("Hello everybody.", GREETING, id="hello everybody"),
            pytest.param("Hi all.", GREETING, id="hi all"),
            pytest.param("Hey folks.", GREETING, id="hey folks"),
            pytest.param("Hey guys.", GREETING, id="hey guys"),
            pytest.param("Hello friend.", GREETING, id="hello friend"),
            pytest.param("Hello friends.", GREETING, id="hello friends"),
            pytest.param("Hello everyone.", GREETING, id="hello everyone"),
            pytest.param("Hello there, Anna.", GREETING, id="hello there and a name"),
            pytest.param("Hello, Anna Maria.", GREETING, id="hello and two names"),
            pytest.param("Good afternoon.", GREETING, id="good afternoon"),
            pytest.param("Good night.", GREETING, id="good night"),
            pytest.param("Good day.", GREETING, id="good day"),
            pytest.param("Bye.", GREETING, id="bye"),
            pytest.param("Farewell.", GREETING, id="farewell"),
            pytest.param("See you.", GREETING, id="see you"),
            pytest.param("See you soon.", GREETING, id="see you soon"),
            pytest.param("See you tomorrow.", GREETING, id="see you tomorrow"),
            pytest.param("Take care, Anna.", GREETING, id="take care"),
            pytest.param("How are you doing?", GREETING, id="how are you doing"),
            pytest.param("How are you today?", GREETING, id="how are you today"),
            pytest.param("What is happening?", EXPLAIN, id="what is happening"),
            pytest.param("What's going on?", EXPLAIN, id="what is going on"),
            pytest.param(
                "What\N{RIGHT SINGLE QUOTATION MARK}s going on?", EXPLAIN, id="a curly apostrophe"
            ),
            pytest.param("What happened here?", EXPLAIN, id="what happened here"),
            pytest.param("What do you mean?", EXPLAIN, id="what do you mean"),
            pytest.param("I do not understand.", EXPLAIN, id="I do not understand"),
            pytest.param("I don't understand.", EXPLAIN, id="I don't understand"),
            pytest.param("What is going on?", EXPLAIN, id="what is going on, in full"),
            pytest.param("What's happening?", EXPLAIN, id="what is happening, short"),
            pytest.param("What happened?", EXPLAIN, id="what happened"),
            pytest.param("What are you talking about?", EXPLAIN, id="what are you talking about"),
            pytest.param("I don't get it.", EXPLAIN, id="I don't get it"),
            pytest.param("I do not get it.", EXPLAIN, id="I do not get it"),
            pytest.param("Can you explain that?", EXPLAIN, id="can you explain that"),
            pytest.param("Could you explain this?", EXPLAIN, id="could you explain this"),
            pytest.param("Please can you explain it?", EXPLAIN, id="please can you explain it"),
            pytest.param("Explain yourself.", EXPLAIN, id="explain yourself"),
            pytest.param("Explain.", EXPLAIN, id="explain"),
            pytest.param("Explain that.", EXPLAIN, id="explain that"),
            pytest.param("Explain this.", EXPLAIN, id="explain this"),
            pytest.param("Explain it.", EXPLAIN, id="explain it"),
            pytest.param("Tell me what is going on.", EXPLAIN, id="tell me what is going on"),
            pytest.param("Tell me what's happening.", EXPLAIN, id="tell me what is happening"),
            pytest.param("Please explain.", EXPLAIN, id="please explain"),
            pytest.param("We need to talk.", TALK, id="we need to talk"),
            pytest.param("We have to talk about this.", TALK, id="we have to talk about this"),
            pytest.param("We should talk.", TALK, id="we should talk"),
            pytest.param("We must talk tonight.", TALK, id="we must talk tonight"),
            pytest.param("We ought to talk later.", TALK, id="we ought to talk later"),
            pytest.param("We need to talk about us.", TALK, id="we need to talk about us"),
            pytest.param("We need to talk about this.", TALK, id="we need to talk about this"),
            pytest.param("We need to talk about it.", TALK, id="we need to talk about it"),
            pytest.param("We need to talk about that.", TALK, id="we need to talk about that"),
            pytest.param("Can we talk for a moment?", TALK, id="can we talk for a moment"),
            pytest.param("Can we talk for a second?", TALK, id="can we talk for a second"),
            pytest.param("Can we talk?", TALK, id="can we talk"),
            pytest.param("Could we talk for a minute?", TALK, id="could we talk for a minute"),
            pytest.param("I want to speak with you.", TALK, id="I want to speak with you"),
            pytest.param("I would like to talk to you later.", TALK, id="I would like to talk"),
            pytest.param("I have to talk to you.", TALK, id="I have to talk to you"),
            pytest.param("I have something to tell you.", TALK, id="I have something to tell"),
            pytest.param("I have something to say to you.", TALK, id="I have something to say"),
            pytest.param("There's something we must discuss.", TALK, id="something to discuss"),
            pytest.param("There is something I have to say.", TALK, id="something to say"),
            pytest.param("I need to talk to you now.", TALK, id="I need to talk to you"),
            pytest.param("Let me explain.", TALK, id="let me explain"),
            pytest.param("There is something I need to tell you.", TALK, id="something to tell"),
            pytest.param("Not again.", PICTURE, id="not again"),
            pytest.param("Still here.", PICTURE, id="still here"),
            pytest.param("I remember.", PICTURE, id="I remember"),
            pytest.param("Keep moving.", PICTURE, id="keep moving"),
            pytest.param("One more day.", PICTURE, id="one more day"),
            pytest.param("That's it.", PICTURE, id="that is it"),
            pytest.param("The place.", PICTURE, id="the place"),
            pytest.param("His voice.", PICTURE, id="his voice"),
        ],
    )
    def test_a_stock_line_is_flagged_as_its_kind(
        self, make_subject: MakeSubject, speech: str, kind: str
    ) -> None:
        assert kinds_found(make_subject, speech) == [kind]

    @pytest.mark.parametrize(
        "speech",
        [
            pytest.param("Not the wolves. Not again.", id="stock after a line with content"),
            pytest.param("Wrong size. Not his boots.", id="no stock line at all"),
            pytest.param("Hello, I'm calling about the money you owe me.", id="a long greeting"),
            pytest.param("Hello Anna, how are you today.", id="more than a name after hello"),
            pytest.param("We need to talk to the captain.", id="a talk with someone named"),
            pytest.param("Hey, look!", id="a call for attention, not a greeting"),
            pytest.param("Hey, wait.", id="a call to stop, not a greeting"),
            pytest.param("Hello, I'm Anna.", id="an introduction"),
            pytest.param("Hello Anna Maria Lopez.", id="more than two names"),
            pytest.param("What happened to the lighthouse?", id="a question with a subject"),
            pytest.param("Explain the plan.", id="explain something named"),
            pytest.param("I don't understand why he left.", id="a reason asked for"),
            pytest.param("Still here, behind the wall.", id="a stock opening with content"),
            pytest.param("Welcome to the show, we have a special guest tonight.", id="a long one"),
            pytest.param("The place burned down.", id="the place with a fact"),
            pytest.param("...", id="no word at all"),
            pytest.param("[sighs]", id="a tag alone"),
        ],
    )
    def test_a_block_with_something_new_in_it_is_left_alone(
        self, make_subject: MakeSubject, speech: str
    ) -> None:
        assert kinds_found(make_subject, speech) == []

    def test_every_sentence_of_a_block_has_to_be_stock(self, make_subject: MakeSubject) -> None:
        assert kinds_found(make_subject, "Hello. Hello?") == [GREETING]
        assert kinds_found(make_subject, "Hello. The bridge is out.") == []

    def test_a_block_of_two_kinds_names_both_in_order(self, make_subject: MakeSubject) -> None:
        assert kinds_found(make_subject, "Hello. Let me explain. Hi.") == [GREETING, TALK]

    def test_an_audio_tag_does_not_hide_a_stock_line(self, make_subject: MakeSubject) -> None:
        assert kinds_found(make_subject, "[whispers] Not again.") == [PICTURE]


class TestTheFinding:
    def test_it_stands_at_the_block_and_quotes_it(self, make_subject: MakeSubject) -> None:
        script = screenplay(
            ("ANNA", "The bridge is out."), ("BORIS", "We need to talk."), ("ANNA", "Why?")
        )

        (issue,) = empty_phrases(make_subject(script=script))

        assert (issue.path, issue.message, issue.quote) == (
            f"{SCRIPT}:7",
            'The line "We need to talk." is an announcement of a talk and tells the audience '
            "nothing new",
            f'{SCRIPT}:7 says "We need to talk."; every sentence of the line is stock: '
            "an announcement of a talk",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the line, or put into it a name, an object or a fact that the story needs."
        )

    def test_a_voice_over_is_read_like_any_other_dialogue(self, make_subject: MakeSubject) -> None:
        script = screenplay(("NARRATOR (V.O.)", "Welcome."))

        assert len(empty_phrases(make_subject(script=script))) == 1

    def test_the_findings_follow_the_script(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ANNA", "Hello."), ("BORIS", "Plenty to say."), ("ANNA", "Goodbye."))

        paths = [issue.path for issue in empty_phrases(make_subject(script=script))]

        assert paths == [f"{SCRIPT}:4", f"{SCRIPT}:10"]

    def test_a_long_line_is_cut_in_the_message(self, make_subject: MakeSubject) -> None:
        speech = " ".join(["Hello."] * 30)

        (issue,) = empty_phrases(make_subject(script=screenplay(("ANNA", speech))))

        assert f'The line "{speech[:57]}..." is a greeting' in issue.message

    def test_a_script_without_dialogue_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(script="INT. PIER - DAWN\n\nThe boats rock.\n")

        assert skipped(lambda: empty_phrases(subject)) == NO_DIALOGUE


class TestTheStockLists:
    def test_the_lists_name_the_four_kinds_of_the_rule(self) -> None:
        assert list(STOCK) == [GREETING, EXPLAIN, TALK, PICTURE]

    def test_a_list_cannot_be_changed_at_run_time(self) -> None:
        with pytest.raises(TypeError):
            STOCK["a joke"] = ()  # type: ignore[index]

    @pytest.mark.parametrize("sentence", ["", "   ", None, 7])
    def test_a_sentence_that_is_no_text_is_refused(self, sentence: object) -> None:
        with pytest.raises(ValueError, match="the sentence to look up in the stock lines"):
            kind_of(sentence)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("sentence", "form"),
        [
            pytest.param("Hello, Anna.", "hello <name>", id="a capitalised word after the first"),
            pytest.param("Anna, hello.", "anna hello", id="the first word is never a name"),
            pytest.param("Then I remember.", "then i remember", id="I is no name"),
            pytest.param("So I'm Anna.", "so i'm <name>", id="I'm is no name"),
            pytest.param("WHAT IS HAPPENING?", "what is happening", id="capitals are no names"),
            pytest.param("Hello, Anna Maria.", "hello <name> <name>", id="two names"),
            pytest.param("Call 911 now", "call 911 now", id="digits are no names"),
            pytest.param("[calm] Hello", "hello", id="a tag is left out"),
        ],
    )
    def test_a_sentence_is_read_as_lower_case_words_with_names_marked(
        self, sentence: str, form: str
    ) -> None:
        assert form_of(sentence) == form

    def test_a_sentence_is_matched_whole_not_by_a_part(self) -> None:
        assert kind_of("hello") == GREETING
        assert kind_of("say hello to the captain") is None
        assert kind_of("hello to the captain and the crew") is None
