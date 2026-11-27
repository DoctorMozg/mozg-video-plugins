"""DLG-003: what the script says again word for word, and what it is allowed to say twice."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.speech_repeats import repeated_ngrams
from issue_docs import skipped
from speech_docs import MakeSubject, counted, screenplay

SCRIPT = "harbour-morning.fountain"
NO_SENTENCE = "the script has no spoken sentence to look for repeats in"
CONDITION_OF_A_PHRASE = "a phrase of 5 words or more said in two sentences is flagged"
CONDITION_OF_A_LINE = "a line of 2 to 4 words said 3 times is flagged"
GET_OUT = "We have to get out of here now."


def at(*blocks: int) -> str:
    """The places of the dialogue blocks of a `screenplay`: line 4 and every 3rd line after."""
    return ", ".join(f"{SCRIPT}:{4 + 3 * block}" for block in blocks)


def said(*speeches: str) -> str:
    """A screenplay in which ANNA and BORIS take turns to say the speeches."""
    return screenplay(
        *[("ANNA" if number % 2 == 0 else "BORIS", text) for number, text in enumerate(speeches)]
    )


class TestRepeatedPhrases:
    def test_the_example_repeats_nothing(self, make_subject: MakeSubject) -> None:
        assert repeated_ngrams(make_subject()) == []

    def test_a_sentence_said_twice_is_flagged_where_it_is_said_the_second_time(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(GET_OUT, GET_OUT)))

        assert (issue.path, issue.message, issue.quote) == (
            f"{SCRIPT}:7",
            'The phrase "We have to get out of here now" is said 2 times word for word',
            f'"We have to get out of here now" at {at(0, 1)}; {CONDITION_OF_A_PHRASE}',
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Keep the first saying and change each repeat so that it adds something new, or cut it."
        )

    def test_case_and_punctuation_do_not_tell_two_sayings_apart(
        self, make_subject: MakeSubject
    ) -> None:
        script = said("We have to get out of here now!", "we HAVE to get out -- of here, now...")

        assert len(repeated_ngrams(make_subject(script=script))) == 1

    def test_a_curly_apostrophe_and_an_audio_tag_do_not_tell_two_sayings_apart(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "[calm] We don't have to get out of here.",
            "We don\N{RIGHT SINGLE QUOTATION MARK}t have to get out of here.",
        )

        (issue,) = repeated_ngrams(make_subject(script=script))

        assert issue.message == (
            'The phrase "We don\'t have to get out of here" is said 2 times word for word'
        )

    @pytest.mark.parametrize(
        ("first", "second", "flagged"),
        [
            pytest.param(
                "I will never forgive you.", "I will never forgive him.", False, id="4 shared"
            ),
            pytest.param(
                "I will never forgive you.", "I will never forgive you!", True, id="5 shared"
            ),
            pytest.param(
                "Now I will never forgive him for this.",
                "Know that I will never forgive you again.",
                False,
                id="4 shared inside longer sentences",
            ),
            pytest.param(
                "Now I will never forgive you for this.",
                "Know that I will never forgive you again.",
                True,
                id="5 shared inside longer sentences",
            ),
        ],
    )
    def test_a_phrase_counts_from_five_words(
        self, make_subject: MakeSubject, first: str, second: str, flagged: bool
    ) -> None:
        assert bool(repeated_ngrams(make_subject(script=said(first, second)))) is flagged

    def test_the_phrase_is_the_words_both_sentences_share_as_the_later_one_wrote_them(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Now I will never forgive you for this.", "Know that I will never forgive you again."
        )

        (issue,) = repeated_ngrams(make_subject(script=script))

        assert (
            issue.message == 'The phrase "I will never forgive you" is said 2 times word for word'
        )
        assert issue.path == f"{SCRIPT}:7"

    def test_the_phrase_runs_to_the_whole_length_that_the_sentences_share(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Listen to me and listen very carefully now.",
            "Please listen to me and listen very carefully.",
        )

        (issue,) = repeated_ngrams(make_subject(script=script))

        assert issue.message == (
            'The phrase "listen to me and listen very carefully" is said 2 times word for word'
        )

    def test_a_phrase_said_three_times_is_one_finding_that_names_every_place(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(GET_OUT, "Nothing.", GET_OUT, GET_OUT)))

        assert issue.path == f"{SCRIPT}:10"
        assert issue.message.endswith("is said 3 times word for word")
        assert f"at {at(0, 2, 3)};" in issue.quote

    def test_only_the_first_places_are_named_and_the_rest_are_counted(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(*[GET_OUT] * 6)))

        assert issue.message.endswith("is said 6 times word for word")
        assert f"at {at(0, 1, 2, 3)} and 2 more;" in issue.quote

    def test_a_sentence_said_twice_in_one_block_is_flagged_at_the_block(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(f"{GET_OUT} Then it stops. {GET_OUT}")))

        assert issue.path == f"{SCRIPT}:4"
        assert f"at {at(0, 0)};" in issue.quote

    def test_words_that_come_again_inside_one_sentence_are_no_repeat(
        self, make_subject: MakeSubject
    ) -> None:
        assert repeated_ngrams(make_subject(script=said("Go go go go go go go go go."))) == []

    def test_two_speakers_who_say_the_same_thing_repeat_it(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ANNA", GET_OUT), ("BORIS", GET_OUT))

        assert len(repeated_ngrams(make_subject(script=script))) == 1

    def test_a_repeat_is_found_in_any_alphabet(self, make_subject: MakeSubject) -> None:
        phrase = "Мы должны уйти отсюда сейчас"

        (issue,) = repeated_ngrams(make_subject(script=said(phrase, phrase.lower())))

        assert issue.message == f'The phrase "{phrase.lower()}" is said 2 times word for word'

    def test_a_third_saying_of_a_part_of_the_phrase_is_a_finding_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Stay close to me and keep quiet.",
            "Stay close to me and keep quiet.",
            "Keep close to me and keep quiet.",
        )

        first, second = repeated_ngrams(make_subject(script=script))

        assert first.quote.startswith(f'"Stay close to me and keep quiet" at {at(0, 1)};')
        assert second.quote.startswith(f'"close to me and keep quiet" at {at(0, 2)};')

    def test_words_taken_from_two_earlier_sentences_are_two_phrases_not_one(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Stay close to me now.", "Close to me now please.", "Stay close to me now please."
        )

        first, second = repeated_ngrams(make_subject(script=script))

        assert first.quote.startswith(f'"Stay close to me now" at {at(0, 2)};')
        assert second.quote.startswith(f'"close to me now please" at {at(1, 2)};')

    def test_a_phrase_is_traced_to_the_earlier_sentence_that_holds_all_of_it(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Stay close to me now.", "Stay close to me now please.", "Stay close to me now please."
        )

        _, longer = repeated_ngrams(make_subject(script=script))

        assert longer.quote.startswith(f'"Stay close to me now please" at {at(1, 2)};')

    def test_a_phrase_is_traced_to_the_earliest_of_the_sentences_that_hold_it(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Stay close to me now please.",
            "Stay close to me now please.",
            "Stay close to me now, yes.",
        )

        _, shorter = repeated_ngrams(make_subject(script=script))

        assert shorter.quote.startswith(f'"Stay close to me now" at {at(0, 2)};')

    def test_two_phrases_that_differ_in_their_last_word_are_two_findings(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(
            "Stay close to me and keep quiet.",
            "Stay close to me and keep calm.",
            "Stay close to me and keep quiet.",
            "Stay close to me and keep calm.",
        )

        _, quiet, calm = repeated_ngrams(make_subject(script=script))

        assert quiet.quote.startswith(f'"Stay close to me and keep quiet" at {at(0, 2)};')
        assert calm.quote.startswith(f'"Stay close to me and keep calm" at {at(1, 3)};')

    def test_exactly_four_places_are_all_named(self, make_subject: MakeSubject) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(*[GET_OUT] * 4)))

        assert f"at {at(0, 1, 2, 3)};" in issue.quote

    def test_a_long_phrase_is_cut_in_the_message(self, make_subject: MakeSubject) -> None:
        long_line = f"{counted(30)}."

        (issue,) = repeated_ngrams(make_subject(script=said(long_line, long_line)))

        shown = counted(30)[:57] + "..."
        assert issue.message == f'The phrase "{shown}" is said 2 times word for word'

    def test_a_parenthetical_and_a_lyric_are_not_dialogue(self, make_subject: MakeSubject) -> None:
        script = (
            "INT. PIER - DAWN\n\n"
            f"ANNA\n({GET_OUT[:-1]})\nHello there.\n\n"
            f"BORIS\n{GET_OUT}\n\n"
            f"~{GET_OUT[:-1]}\n"
        )

        assert repeated_ngrams(make_subject(script=script)) == []

    def test_a_script_without_dialogue_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(script="INT. PIER - DAWN\n\nThe boats rock.\n")

        assert skipped(lambda: repeated_ngrams(subject)) == NO_SENTENCE


class TestRepeatedLines:
    @pytest.mark.parametrize(
        ("words", "sayings", "flagged"),
        [
            pytest.param(1, 6, False, id="a call by name can come again and again"),
            pytest.param(2, 2, False, id="two words twice"),
            pytest.param(2, 3, True, id="two words three times"),
            pytest.param(4, 2, False, id="four words twice"),
            pytest.param(4, 3, True, id="four words three times"),
        ],
    )
    def test_a_short_line_is_flagged_from_the_third_saying(
        self, make_subject: MakeSubject, words: int, sayings: int, flagged: bool
    ) -> None:
        script = said(*[f"{counted(words)}."] * sayings)

        found = repeated_ngrams(make_subject(script=script))

        assert bool(found) is flagged

    def test_the_finding_names_the_line_the_count_and_the_condition(
        self, make_subject: MakeSubject
    ) -> None:
        script = said("Oh dear.", "Not now.", "OH DEAR!", "oh dear?")

        (issue,) = repeated_ngrams(make_subject(script=script))

        assert (issue.path, issue.message, issue.quote) == (
            f"{SCRIPT}:10",
            'The line "Oh dear" is said 3 times word for word',
            f'"Oh dear" at {at(0, 2, 3)}; {CONDITION_OF_A_LINE}',
        )
        assert issue.fix_kind is FixKind.CREATIVE

    def test_a_line_of_five_words_said_twice_is_a_phrase_not_a_short_line(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(f"{counted(5)}.", f"{counted(5)}.")))

        assert issue.message.startswith("The phrase ")

    def test_a_line_of_five_words_said_three_times_is_one_finding(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said(*[f"{counted(5)}."] * 3)))

        assert issue.message.endswith("is said 3 times word for word")

    def test_the_same_short_line_in_one_block_counts_each_saying(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = repeated_ngrams(make_subject(script=said("Oh dear. Oh dear. Oh dear.")))

        assert issue.path == f"{SCRIPT}:4"
        assert issue.message.endswith("is said 3 times word for word")

    def test_a_line_that_is_part_of_a_longer_sentence_does_not_count(
        self, make_subject: MakeSubject
    ) -> None:
        script = said("Oh dear me.", "Oh dear, what now.", "Oh dear, who knows.")

        assert repeated_ngrams(make_subject(script=script)) == []


class TestTheOrderOfTheFindings:
    def test_they_follow_the_second_saying_and_not_the_last(
        self, make_subject: MakeSubject
    ) -> None:
        script = said("Oh dear.", "Oh dear.", GET_OUT, GET_OUT, "Oh dear.")

        kinds = [
            issue.message.split(" ")[1] for issue in repeated_ngrams(make_subject(script=script))
        ]

        assert kinds == ["line", "phrase"]

    def test_they_follow_the_second_saying_whatever_the_kind(
        self, make_subject: MakeSubject
    ) -> None:
        script = said(GET_OUT, "Oh dear.", "Oh dear.", "Oh dear.", GET_OUT)

        kinds = [
            issue.message.split(" ")[1] for issue in repeated_ngrams(make_subject(script=script))
        ]

        assert kinds == ["line", "phrase"]
