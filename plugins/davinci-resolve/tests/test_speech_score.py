"""Scoring a transcript against its scripted line, in English and Russian."""

from __future__ import annotations

import pytest
from dvrkit.speech_score import (
    MIN_JUDGED_WORDS,
    WORD_ACCURACY_MIN,
    SpeechScore,
    folded,
    score,
    spoken_number,
    words,
)


class TestWords:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Don't stop, Mara!", ["don't", "stop", "mara"]),
            ("It\u2019s 9 o'clock.", ["it's", "9", "o'clock"]),
            ("Ещё раз — ЁЛКА?", ["еще", "раз", "елка"]),
            ("snake_case and dash-ed", ["snake", "case", "and", "dash", "ed"]),
            ("...", []),
        ],
        ids=["en", "curly-apostrophe", "ru-yo", "underscore", "only-punctuation"],
    )
    def test_tokens_are_case_folded_words_of_any_script(
        self, text: str, expected: list[str]
    ) -> None:
        assert words(text) == expected

    def test_a_non_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="must be a str"):
            words(None)  # type: ignore[arg-type]


class TestAccuracy:
    @pytest.mark.parametrize(
        ("script", "transcript", "accuracy", "missed"),
        [
            ("We leave at dawn.", "we leave at dawn", 1.0, ()),
            ("We leave at dawn.", "we leave", 0.5, ("at", "dawn")),
            ("Мы уходим на рассвете.", "мы уходим на рассвете", 1.0, ()),
            ("Мы уходим на рассвете.", "мы уходим", 0.5, ("на", "рассвете")),
            ("go go go now", "go now", 1.0, ()),
            ("forty-eight minutes, Mabel!", "48 minutes, Mabel.", 1.0, ()),
            ("It is 48 minutes past.", "it is forty eight minutes past", 1.0, ()),
            ("Room 1993, please.", "room nineteen ninety three please", 0.6667, ("1993",)),
        ],
        ids=[
            "en-all",
            "en-half",
            "ru-all",
            "ru-half",
            "repeats-count-once",
            "digits-heard",
            "digits-scripted",
            "past-999-as-written",
        ],
    )
    def test_accuracy_is_the_share_of_the_scripts_distinct_words_heard(
        self, script: str, transcript: str, accuracy: float, missed: tuple[str, ...]
    ) -> None:
        result = score(script, transcript)

        assert (result.accuracy, result.missed) == (accuracy, missed)

    def test_extra_words_in_the_transcript_cost_nothing(self) -> None:
        assert score("Run.", "uh run run now").accuracy == 1.0

    def test_the_bar_sits_at_nine_in_ten(self) -> None:
        script = " ".join(f"w{n}" for n in range(10))

        assert score(script, " ".join(f"w{n}" for n in range(9))).passed
        assert not score(script, " ".join(f"w{n}" for n in range(8))).passed
        assert WORD_ACCURACY_MIN == 0.9

    def test_a_line_with_no_words_is_refused(self) -> None:
        with pytest.raises(ValueError, match="no words to check"):
            score("[sighs] ...", "sighs")


class TestSpellingVariants:
    @pytest.mark.parametrize(
        ("script", "transcript"),
        [
            ("Precision buzz saw! Sterilising flame!", "Precision Buzzsaw, sterilizing flame"),
            ("The buzzsaw sings", "the buzz saw sings"),
            ("Analyse the colour", "analyze the color"),
            ("Her favourite organisation", "her favorite organization"),
        ],
        ids=["compound and -ise", "compound apart", "-yse and -our", "-ourite and -isation"],
    )
    def test_british_american_and_compound_spellings_count_as_heard(
        self, script: str, transcript: str
    ) -> None:
        result = score(script, transcript)

        assert (result.accuracy, result.missed) == (1.0, ())

    @pytest.mark.parametrize(
        ("script", "transcript", "missed"),
        [
            ("four of our wise men", "for of or wize men", ("four", "our", "wise")),
            ("take the prise home", "take the prize home", ("prise",)),
            ("buzz saw blade", "buzz blade", ("saw",)),
        ],
        ids=["short stems stay apart", "prise and prize", "half a compound"],
    )
    def test_other_words_are_not_read_as_variants(
        self, script: str, transcript: str, missed: tuple[str, ...]
    ) -> None:
        assert score(script, transcript).missed == missed


class TestAudioTags:
    def test_a_tag_is_a_direction_and_not_a_word_to_hear(self) -> None:
        result = score("[whispers] Keep down.", "keep down")

        assert result == SpeechScore(1.0, (), (), (), 2)
        assert result.passed

    def test_a_tag_read_aloud_is_flagged(self) -> None:
        result = score("[whispers] Keep down.", "whispers keep down")

        assert result.spoken_tags == ("whispers",)
        assert not result.passed

    def test_a_tag_word_the_line_itself_says_is_not_flagged(self) -> None:
        assert score("[laughs] He laughs at me.", "he laughs at me").spoken_tags == ()

    def test_a_russian_tag_read_aloud_is_flagged(self) -> None:
        assert score("[шёпотом] Тише.", "шепотом тише").spoken_tags == ("шёпотом",)

    def test_a_tag_of_several_words_counts_only_in_order(self) -> None:
        assert score("[clears throat] Well.", "throat clears well").spoken_tags == ()
        assert score("[clears throat] Well.", "clears throat well").spoken_tags == (
            "clears throat",
        )


class TestPunctuationRead:
    @pytest.mark.parametrize(
        ("script", "transcript", "read"),
        [
            ("Wait, what?", "wait comma what question mark", ("comma", "question mark")),
            ("Стой, кто?", "стой запятая кто", ("запятая",)),
            ("Full stop.", "full stop", ()),
            ("A period of calm.", "a period of calm", ()),
        ],
        ids=["en", "ru", "the-words-are-the-line", "a-real-word"],
    )
    def test_punctuation_names_the_script_does_not_hold_are_flagged(
        self, script: str, transcript: str, read: tuple[str, ...]
    ) -> None:
        assert score(script, transcript).read_punctuation == read


class TestNumbers:
    @pytest.mark.parametrize(
        ("number", "spoken"),
        [
            (0, ["zero"]),
            (13, ["thirteen"]),
            (40, ["forty"]),
            (48, ["forty", "eight"]),
            (400, ["four", "hundred"]),
            (999, ["nine", "hundred", "ninety", "nine"]),
        ],
    )
    def test_a_number_is_spelled_as_a_script_writes_it(
        self, number: int, spoken: list[str]
    ) -> None:
        assert spoken_number(number) == spoken

    @pytest.mark.parametrize("number", [-1, 1000])
    def test_a_number_outside_0_to_999_is_refused(self, number: int) -> None:
        with pytest.raises(ValueError, match="only 0 to 999"):
            spoken_number(number)

    def test_only_whole_numbers_up_to_999_are_folded(self) -> None:
        assert folded(["at", "9", "o'clock", "1000", "48th"]) == [
            "at",
            "nine",
            "o'clock",
            "1000",
            "48th",
        ]


class TestShortLines:
    @pytest.mark.parametrize(
        ("script", "transcript"),
        [("Bingo!", ""), ("Cookie, officer?", "cookie"), ("No, no, no!", "oh")],
        ids=["one-word-unheard", "two-words-one-heard", "one-distinct-word"],
    )
    def test_a_line_of_fewer_distinct_words_is_not_judged_by_them(
        self, script: str, transcript: str
    ) -> None:
        result = score(script, transcript)

        assert (result.judged, result.words_short, result.passed) == (False, False, True)
        assert result.distinct_words < MIN_JUDGED_WORDS == 3

    def test_three_distinct_words_are_judged(self) -> None:
        result = score("We start now.", "we start")

        assert (result.judged, result.words_short, result.passed) == (True, True, False)

    def test_a_short_line_still_fails_on_a_spoken_tag_or_read_punctuation(self) -> None:
        assert not score("[shouts] Bingo!", "shouts bingo").passed
        assert not score("Bingo!", "bingo exclamation mark").passed
