"""The one opposition words alone prove between two state texts: the same words, one negated."""

from __future__ import annotations

import pytest
from dramakit.ledger_text import Opposition, holds_run, opposition, words_of


class TestWordsOf:
    @pytest.mark.parametrize(
        ("text", "words"),
        [
            ("The Door is CLOSED.", ["the", "door", "is", "closed"]),
            ("  spaces\tand\nlines ", ["spaces", "and", "lines"]),
            ("a, b; c!", ["a", "b", "c"]),
            ("under_score", ["under", "score"]),
            ("level 2 of 10", ["level", "2", "of", "10"]),
            ("it isn't open", ["it", "isn't", "open"]),
            ("it isn\N{RIGHT SINGLE QUOTATION MARK}t open", ["it", "isn't", "open"]),
            ("the boat's rope", ["the", "boat's", "rope"]),
            ("mid-30s", ["mid", "30s"]),
            ("", []),
            ("...", []),
        ],
    )
    def test_the_words_come_in_lower_case_without_punctuation(
        self, text: str, words: list[str]
    ) -> None:
        assert words_of(text) == words


class TestHoldsRun:
    @pytest.mark.parametrize(
        ("text", "run"),
        [
            pytest.param("a b c d", ["b", "c"], id="in the middle"),
            pytest.param("a b c d", ["a", "b"], id="at the start"),
            pytest.param("a b c d", ["c", "d"], id="at the end"),
            pytest.param("a b c d", ["a", "b", "c", "d"], id="the whole text"),
            pytest.param("a b c d", ["c"], id="one word"),
            pytest.param("a b a b c", ["a", "b", "c"], id="after a false start"),
            pytest.param("a a a b", ["a", "a", "b"], id="a repeated word"),
        ],
    )
    def test_a_run_that_stands_in_the_text_is_held(self, text: str, run: list[str]) -> None:
        assert holds_run(text.split(), run)

    @pytest.mark.parametrize(
        ("text", "run"),
        [
            pytest.param("a b c d", ["a", "c"], id="a gap"),
            pytest.param("a b c d", ["c", "b"], id="another order"),
            pytest.param("a b c", ["a", "b", "c", "d"], id="longer than the text"),
            pytest.param("a b c", ["x"], id="a word the text lacks"),
            pytest.param("", ["a"], id="no text"),
            pytest.param("a b", ["B"], id="another case"),
        ],
    )
    def test_a_run_that_does_not_stand_in_the_text_is_not_held(
        self, text: str, run: list[str]
    ) -> None:
        assert not holds_run(text.split(), run)

    @pytest.mark.parametrize("text", [["a"], []])
    def test_a_run_of_no_word_stands_in_every_text(self, text: list[str]) -> None:
        assert holds_run(text, [])

    @pytest.mark.parametrize(
        ("text", "run"),
        [(("a", "b", "c"), ["b", "c"]), (["a", "b", "c"], ("b", "c"))],
    )
    def test_a_tuple_and_a_list_are_the_same_words(
        self, text: tuple[str, ...] | list[str], run: tuple[str, ...] | list[str]
    ) -> None:
        assert holds_run(text, run)


class TestOpposition:
    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param("The door is closed.", "The door is not closed.", id="not"),
            pytest.param("The door isn't closed.", "The door is closed.", id="a contraction"),
            pytest.param(
                "The door isn\N{RIGHT SINGLE QUOTATION MARK}t closed.",
                "The door is closed.",
                id="a typographic apostrophe",
            ),
            pytest.param(
                "Smoke rises from the chimney.", "No smoke rises from the chimney.", id="no"
            ),
            pytest.param("The pier is empty.", "The pier is never empty.", id="never"),
            pytest.param("THE DOOR IS CLOSED", "the door is not closed!", id="case and marks"),
            pytest.param("A door is closed.", "The door is not closed.", id="articles"),
            pytest.param("The doors are closed.", "The doors were not closed.", id="forms of be"),
            pytest.param("The doors do close.", "The doors did not close.", id="forms of do"),
            pytest.param(
                "The boat is at level 2.", "The boat is not at level 2.", id="a number is a word"
            ),
        ],
    )
    def test_texts_that_read_the_same_but_for_a_negation_are_opposed(
        self, first: str, second: str
    ) -> None:
        assert opposition(first, second) is not None
        assert opposition(second, first) is not None

    @pytest.mark.parametrize(
        "word",
        [
            "a",
            "an",
            "the",
            "am",
            "is",
            "are",
            "was",
            "were",
            "be",
            "been",
            "being",
            "do",
            "does",
            "did",
        ],
    )
    def test_an_article_or_a_form_of_be_or_do_is_set_aside(self, word: str) -> None:
        found = opposition("Door closed.", f"Door {word} not closed.")

        assert found is not None
        assert found.words == ("door", "closed")

    @pytest.mark.parametrize(
        ("written", "named"),
        [
            ("no", "no"),
            ("not", "not"),
            ("never", "never"),
            ("isn't", "isn't"),
            ("wasn\N{RIGHT SINGLE QUOTATION MARK}t", "wasn't"),
        ],
    )
    def test_a_plain_negation_is_named_as_it_is_written_with_a_straight_apostrophe(
        self, written: str, named: str
    ) -> None:
        found = opposition("Door closed.", f"Door {written} closed.")

        assert found is not None
        assert found.negation == named

    def test_it_names_the_shared_words_and_the_negation(self) -> None:
        found = opposition("The door is closed.", "The door is not closed.")

        assert found == Opposition(words=("door", "closed"), negation="not", first_is_negated=False)

    def test_it_says_which_of_the_two_is_negated(self) -> None:
        found = opposition("The door is not closed.", "The door is closed.")

        assert found == Opposition(words=("door", "closed"), negation="not", first_is_negated=True)

    def test_the_first_negation_of_the_text_is_named(self) -> None:
        found = opposition("The door is closed.", "The door is never, not, closed.")

        assert found is not None
        assert found.negation == "never"

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param("The door is closed.", "The door is closed.", id="the same text"),
            pytest.param("The door is not closed.", "The door is never closed.", id="both negated"),
            pytest.param("The door is closed.", "The door is shut.", id="neither negated"),
            pytest.param("The door is closed.", "The window is not closed.", id="other words"),
            pytest.param("The door is closed.", "The door is not fully closed.", id="a word more"),
            pytest.param("The cat chases the dog.", "The dog does not chase the cat.", id="swap"),
            pytest.param(
                "The cat is not chasing the dog.", "The dog is chasing the cat.", id="roles swapped"
            ),
            pytest.param(
                "The cup is on the table.", "The cup is not under the table.", id="prepositions"
            ),
            pytest.param("He is here.", "She is not here.", id="persons"),
            pytest.param("He is here.", "Is not here.", id="a pronoun is a word of the state"),
            pytest.param("Nobody is here.", "Is here.", id="nobody is no negation to drop"),
            pytest.param("Nobody is here.", "Somebody is here.", id="a pronoun that negates"),
            pytest.param("Nothing stirs.", "Something stirs.", id="a pronoun that negates too"),
            pytest.param("He leaves with a coat.", "He leaves without a coat.", id="without"),
            pytest.param("Is not.", "Is.", id="no state is left to compare"),
            pytest.param("", "", id="empty texts"),
            pytest.param("The door is closed.", "", id="one empty text"),
            pytest.param("   ", "not", id="spaces and a negation"),
            pytest.param("Дверь закрыта.", "Дверь не закрыта.", id="another language"),
            pytest.param("He can open it.", "He can't open it.", id="a contraction drops its verb"),
        ],
    )
    def test_texts_that_are_not_the_same_but_for_one_negation_are_not_opposed(
        self, first: str, second: str
    ) -> None:
        assert opposition(first, second) is None
