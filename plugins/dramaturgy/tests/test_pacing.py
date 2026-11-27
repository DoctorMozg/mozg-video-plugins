"""The runtime model: counting spoken words and turning them into seconds, ratios and budgets."""

from __future__ import annotations

import time

import pytest
from dramakit.pacing import (
    LIPSYNC_WINDOW_S,
    audio_tags,
    capacity_words,
    lipsync_words,
    slot_ratio,
    speaking_seconds,
    spoken_words,
    without_audio_tags,
    words_per_minute,
)

# The 14 lines of the benchmark of 2026-10-05 behind the eleven_v3 tempo in rates.
BENCH_LINES = [
    ("[warmly] [softly] This is the last stop, love.", 6),
    ("[groggy] It can't be. [surprised] I live three stops past here.", 9),
    ("[gently] Then I'd better keep driving.", 5),
    (
        "[wistful] My father mapped every coastline in the kingdom, "
        "[softly] but never the way home.",
        13,
    ),
    (
        "[softly] It turned out he had. [short pause] [quiet wonder] "
        "He'd only drawn it from the inside.",
        12,
    ),
    ("[relaxed] Tony's Pizza, what can I get you?", 7),
    ("[crisp, official] This is Lookout Seven. I'm reporting a fire at grid forty-two.", 11),
    ("[politely confused] Ma'am, this is a pizza place.", 6),
    (
        "[flat, dry] Then you're the closest thing I've got. [urgent] Look out your back door.",
        12,
    ),
    ("[stunned, quietly] ...Okay. I see it.", 4),
    ("[calm, firm] Grid forty-two. [short pause] You've got a minute, maybe two.", 8),
    ("[whispers] [tenderly] That one's Hedda. Your grandmother.", 5),
    ("[quietly worried] Grandpa, who'll look after her when they knock it down?", 10),
    ("[softly reassuring] You will. She was never in the building.", 8),
]

NOT_TEXT = [None, 3, 2.5, b"bytes", ["a"]]
BAD_COUNTS = [-1, 2.5, True, "3", None, float("nan")]
BAD_POSITIVE = [0, -1.0, True, "2", None, float("nan"), float("inf")]
BAD_NON_NEGATIVE = [-0.1, True, "2", None, float("nan"), float("inf")]


class TestSpokenWords:
    @pytest.mark.parametrize(("text", "count"), BENCH_LINES)
    def test_the_benchmark_lines_count_as_they_were_measured(self, text: str, count: int) -> None:
        assert spoken_words(text) == count

    def test_the_benchmark_adds_up_to_the_measured_116_words(self) -> None:
        assert sum(spoken_words(text) for text, _ in BENCH_LINES) == 116

    @pytest.mark.parametrize(
        ("text", "count"),
        [
            pytest.param("", 0, id="empty"),
            pytest.param("   \n\t ", 0, id="only blanks"),
            pytest.param("hello", 1, id="one word"),
            pytest.param("  two   words\n", 2, id="blanks are no words"),
            pytest.param("one\ntwo\tthree", 3, id="line breaks and tabs split"),
            pytest.param("[short pause]", 0, id="a tag alone"),
            pytest.param("[a][b]", 0, id="two tags"),
            pytest.param("hello[softly]world", 2, id="a tag splits"),
            pytest.param("[crisp, official] go", 1, id="a tag with a comma"),
            pytest.param("[a\nb] go", 1, id="a tag over two lines"),
            pytest.param("[softly this is", 3, id="a tag never closed stays text"),
            pytest.param("[outer [inner]] go", 2, id="of nested brackets the inner is the tag"),
            pytest.param("[] [ ] [...] go", 1, id="brackets without a letter are punctuation"),
            pytest.param("hello[...]world", 1, id="a bracket without a letter does not split"),
            pytest.param("— -- ... ! ?", 0, id="bare punctuation"),
            pytest.param("wait -- what", 2, id="a dash between words"),
            pytest.param("...Okay.", 1, id="punctuation glued to a word"),
            pytest.param("forty-two", 1, id="a hyphen joins"),
            pytest.param("Call 911 now", 3, id="digits are a word"),
            pytest.param("*really* _now_", 2, id="emphasis marks stay on the word"),
            pytest.param("Привет, мир", 2, id="Cyrillic"),
            pytest.param("日本語", 1, id="no blanks, one word"),
        ],
    )
    def test_words_are_blank_separated_tokens_with_a_letter_or_a_digit(
        self, text: str, count: int
    ) -> None:
        assert spoken_words(text) == count

    @pytest.mark.parametrize("text", NOT_TEXT)
    def test_anything_but_a_string_is_refused(self, text: object) -> None:
        with pytest.raises(ValueError, match="the text to count must be a string"):
            spoken_words(text)  # type: ignore[arg-type]


class TestAudioTags:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("", [], id="empty"),
            pytest.param("No tags here.", [], id="none"),
            pytest.param("[calm] Hello [softly] there", ["[calm]", "[softly]"], id="two"),
            pytest.param("[long pause]", ["[long pause]"], id="a tag of two words"),
            pytest.param("[crisp, official] go", ["[crisp, official]"], id="a comma inside"),
            pytest.param("[a\nb] go", ["[a\nb]"], id="over two lines"),
            pytest.param("[a][b]", ["[a]", "[b]"], id="side by side"),
            pytest.param("[вздыхает]", ["[вздыхает]"], id="any alphabet"),
            pytest.param("[take 2]", ["[take 2]"], id="a digit is enough"),
            pytest.param("[7]", ["[7]"], id="a digit alone"),
            pytest.param("[]", [], id="empty brackets"),
            pytest.param("[ ]", [], id="blank brackets"),
            pytest.param("[...]", [], id="punctuation only"),
            pytest.param("[_]", [], id="an underscore is no letter"),
            pytest.param("[unclosed", [], id="never closed"),
            pytest.param("closed]", [], id="never opened"),
            pytest.param("[outer [inner]]", ["[inner]"], id="the inner pair is the tag"),
            pytest.param("[[a]]", ["[a]"], id="a tag inside empty brackets"),
            pytest.param("[a [...] b]", [], id="a letterless pair splits the outer one"),
            pytest.param("[[[a]]] [b]", ["[a]", "[b]"], id="deep nesting"),
        ],
    )
    def test_a_tag_is_a_bracketed_word_or_more(self, text: str, expected: list[str]) -> None:
        assert audio_tags(text) == expected

    def test_a_long_unclosed_bracket_is_read_in_linear_time(self) -> None:
        text = "[" + "a" * 100_000

        started = time.perf_counter()
        found = audio_tags(text)
        elapsed = time.perf_counter() - started

        assert (found, elapsed < 1.0) == ([], True)

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to look for audio tags in must be a string"):
            audio_tags(value)  # type: ignore[arg-type]


class TestWithoutAudioTags:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("", "", id="empty"),
            pytest.param("No tags here.", "No tags here.", id="none"),
            pytest.param("[calm] Hello", "  Hello", id="a tag becomes a space"),
            pytest.param("hello[softly]world", "hello world", id="the words around stay apart"),
            pytest.param("[outer [inner]]", "[outer  ]", id="only the inner pair of nested ones"),
            pytest.param("[...] go", "[...] go", id="a bracket without a letter stays"),
        ],
    )
    def test_each_tag_is_turned_into_one_space(self, text: str, expected: str) -> None:
        assert without_audio_tags(text) == expected

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to strip audio tags from must be a string"):
            without_audio_tags(value)  # type: ignore[arg-type]


class TestSpeakingSeconds:
    @pytest.mark.parametrize(
        ("words", "tempo", "seconds"),
        [(6, 2.0, 3.0), (0, 2.5, 0.0), (1, 4.0, 0.25), (116, 2.584, 44.89)],
    )
    def test_seconds_are_words_over_tempo(self, words: int, tempo: float, seconds: float) -> None:
        assert speaking_seconds(words, tempo) == pytest.approx(seconds, abs=0.01)

    @pytest.mark.parametrize("words", BAD_COUNTS)
    def test_a_count_that_is_no_whole_number_is_refused(self, words: object) -> None:
        with pytest.raises(ValueError, match="words must be a whole number, 0 or more"):
            speaking_seconds(words, 2.5)  # type: ignore[arg-type]

    @pytest.mark.parametrize("tempo", BAD_POSITIVE)
    def test_a_tempo_that_is_no_positive_number_is_refused(self, tempo: object) -> None:
        with pytest.raises(ValueError, match="tempo must be a positive number"):
            speaking_seconds(3, tempo)  # type: ignore[arg-type]

    def test_the_words_are_checked_before_the_tempo(self) -> None:
        with pytest.raises(ValueError, match="words must be"):
            speaking_seconds(-1, 0)


class TestCapacity:
    @pytest.mark.parametrize(
        ("seconds", "tempo", "words"), [(15, 2.584, 38.76), (0, 2.5, 0.0), (4, 2.0, 8.0)]
    )
    def test_capacity_is_seconds_times_tempo(
        self, seconds: float, tempo: float, words: float
    ) -> None:
        assert capacity_words(seconds, tempo) == pytest.approx(words)

    @pytest.mark.parametrize("seconds", BAD_NON_NEGATIVE)
    def test_a_length_that_is_no_number_of_seconds_is_refused(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a number, 0 or more"):
            capacity_words(seconds, 2.5)  # type: ignore[arg-type]

    @pytest.mark.parametrize("tempo", BAD_POSITIVE)
    def test_a_tempo_that_is_no_positive_number_is_refused(self, tempo: object) -> None:
        with pytest.raises(ValueError, match="tempo must be a positive number"):
            capacity_words(10, tempo)  # type: ignore[arg-type]

    @pytest.mark.parametrize(("words", "tempo"), [(1, 2.5), (38, 2.584), (116, 2.0)])
    def test_the_capacity_of_the_time_a_text_needs_is_the_text(
        self, words: int, tempo: float
    ) -> None:
        assert capacity_words(speaking_seconds(words, tempo), tempo) == pytest.approx(words)


class TestWordsPerMinute:
    @pytest.mark.parametrize(
        ("words", "seconds", "rate"),
        [(36, 30, 72.0), (0, 10, 0.0), (434, 300, 86.8), (1, 60, 1.0), (5, 0.5, 600.0)],
    )
    def test_the_rate_is_words_over_minutes(self, words: int, seconds: float, rate: float) -> None:
        assert words_per_minute(words, seconds) == pytest.approx(rate)

    @pytest.mark.parametrize("words", BAD_COUNTS)
    def test_a_count_that_is_no_whole_number_is_refused(self, words: object) -> None:
        with pytest.raises(ValueError, match="words must be a whole number, 0 or more"):
            words_per_minute(words, 30)  # type: ignore[arg-type]

    @pytest.mark.parametrize("seconds", BAD_POSITIVE)
    def test_a_runtime_that_is_no_positive_number_is_refused(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a positive number"):
            words_per_minute(10, seconds)  # type: ignore[arg-type]


class TestSlotRatio:
    @pytest.mark.parametrize(
        ("words", "slot_s", "tempo", "ratio"),
        [
            (6, 4.0, 2.0, 0.75),
            (8, 4.0, 2.0, 1.0),
            (10, 4.0, 2.0, 1.25),
            (0, 4.0, 2.0, 0.0),
            (3, 0.5, 3.0, 2.0),
        ],
    )
    def test_the_ratio_is_speaking_time_over_the_slot(
        self, words: int, slot_s: float, tempo: float, ratio: float
    ) -> None:
        assert slot_ratio(words, slot_s, tempo) == pytest.approx(ratio)

    @pytest.mark.parametrize("slot_s", BAD_POSITIVE)
    def test_a_slot_that_is_no_positive_number_is_refused(self, slot_s: object) -> None:
        with pytest.raises(ValueError, match="slot_s must be a positive number"):
            slot_ratio(5, slot_s, 2.5)  # type: ignore[arg-type]

    def test_a_tempo_that_is_no_positive_number_is_refused(self) -> None:
        with pytest.raises(ValueError, match="tempo must be a positive number"):
            slot_ratio(5, 4.0, 0)

    def test_a_count_that_is_no_whole_number_is_refused(self) -> None:
        with pytest.raises(ValueError, match="words must be a whole number"):
            slot_ratio(-5, 4.0, 2.5)

    def test_a_ratio_times_the_slot_is_the_speaking_time(self) -> None:
        assert slot_ratio(7, 3.0, 2.2) * 3.0 == pytest.approx(speaking_seconds(7, 2.2))


class TestLipsyncWords:
    def test_a_clip_of_the_window_gets_the_whole_budget(self) -> None:
        assert (LIPSYNC_WINDOW_S, lipsync_words(16, 15)) == (15.0, 16.0)

    @pytest.mark.parametrize(
        ("per_window", "seconds", "words"),
        [
            (16, 7.5, 8.0),
            (20, 15, 20.0),
            (20, 4, 5.333),
            (16, 0, 0.0),
            (0, 10, 0.0),
            (20, 30, 40.0),
        ],
    )
    def test_the_budget_scales_with_the_clip_length(
        self, per_window: float, seconds: float, words: float
    ) -> None:
        assert lipsync_words(per_window, seconds) == pytest.approx(words, abs=0.001)

    @pytest.mark.parametrize("bad", BAD_NON_NEGATIVE)
    def test_a_budget_that_is_no_number_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="per_window must be a number, 0 or more"):
            lipsync_words(bad, 10)  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", BAD_NON_NEGATIVE)
    def test_a_clip_length_that_is_no_number_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a number, 0 or more"):
            lipsync_words(16, bad)  # type: ignore[arg-type]
