"""The audio price rules: speech by the character, music by the minute, a sound by the call."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import chars_facts, fact_ids, minute_facts, request_facts, toy_model
from falkit.estimate_audio import (
    PerCharacterRule,
    PerMinuteRule,
    PerRequestRule,
    ReferenceMinuteRule,
)
from falkit.estimate_core import KnownLengths, UnpriceableInputError
from falkit.models import ModelDataError, Models

Payload = dict[str, object]
Facts = dict[str, object]

# Every character counts once, however it is drawn: two letters, and a letter with its accent.
CYRILLIC_WORD = "\N{CYRILLIC SMALL LETTER DE}\N{CYRILLIC SMALL LETTER A}"
LETTER_AND_ACCENT = "e\N{COMBINING ACUTE ACCENT}"


def speech_rule(facts: Facts | None = None) -> PerCharacterRule:
    return PerCharacterRule(
        toy_model("speech", "per_1000_chars", chars_facts() if facts is None else facts)
    )


def music_rule(facts: Facts | None = None) -> PerMinuteRule:
    return PerMinuteRule(
        toy_model("music", "per_minute", minute_facts() if facts is None else facts)
    )


def sound_rule(facts: Facts | None = None) -> PerRequestRule:
    return PerRequestRule(
        toy_model("music", "per_request", request_facts() if facts is None else facts)
    )


def pieces(*lengths: object, key: str = "duration_ms") -> list[object]:
    return [{key: length} for length in lengths]


@pytest.fixture
def speech() -> PerCharacterRule:
    return speech_rule()


@pytest.fixture
def music() -> PerMinuteRule:
    return music_rule()


@pytest.fixture
def sound() -> PerRequestRule:
    return sound_rule()


class TestSpeechPrice:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"text": "x" * 1000}, 0.1),
            ({"text": "x" * 500}, 0.05),
            ({"text": "Hello"}, 0.0005),
            ({"text": ""}, 0.0),
            ({"text": CYRILLIC_WORD}, 0.0002),
            ({"text": LETTER_AND_ACCENT}, 0.0002),
            ({"text": "  ab \n"}, 0.0006),
            ({"text": "x" * 5000}, 0.5),
            ({"inputs": [{"text": "x" * 500}, {"text": "y" * 500}]}, 0.1),
            ({"inputs": [{"text": "bb", "voice": "Rachel"}, {"text": "ccc"}]}, 0.0005),
            ({"text": "a", "inputs": [{"text": "bb"}, {"text": "ccc"}]}, 0.0006),
            ({"text": "a", "inputs": []}, 0.0001),
            ({"text": None, "inputs": [{"text": "abcd"}]}, 0.0004),
            ({"text": "Hello", "voice": "Rachel", "language_code": "en", "stability": 0.5}, 0.0005),
        ],
        ids=[
            "a thousand characters",
            "half of that",
            "short",
            "empty text",
            "letters outside ASCII",
            "a letter and an accent are two characters",
            "blanks are characters too",
            "the longest call",
            "dialogue blocks",
            "blocks with other fields",
            "text and blocks together",
            "text and an empty block list",
            "null text with blocks",
            "fields without a price",
        ],
    )
    def test_the_price_is_the_characters_over_a_thousand_times_the_rate(
        self, speech: PerCharacterRule, payload: Payload, expected: float
    ) -> None:
        assert speech.quote(payload).expected_usd == pytest.approx(expected)

    def test_a_model_with_no_limit_takes_any_length(self) -> None:
        rule = speech_rule({"usd_per_1000_chars": 0.05})

        assert rule.quote({"text": "x" * 40000}).expected_usd == pytest.approx(2.0)

    def test_the_payload_is_not_changed(self, speech: PerCharacterRule) -> None:
        payload: Payload = {"text": "a", "inputs": [{"text": "bb"}]}

        speech.quote(payload)

        assert payload == {"text": "a", "inputs": [{"text": "bb"}]}


class TestSpeechWorking:
    def test_the_working_shows_the_characters_the_rate_and_the_sum(
        self, speech: PerCharacterRule
    ) -> None:
        assert speech.quote({"text": "x" * 1000}).lines == (
            "1000 characters x $0.10 per 1,000 = $0.10",
        )

    def test_a_small_sum_keeps_its_digits_below_a_cent(self, speech: PerCharacterRule) -> None:
        assert speech.quote({"text": "x" * 39}).lines == (
            "39 characters x $0.10 per 1,000 = $0.0039",
        )

    def test_the_rows_read_are_the_rate_and_the_limit(self, speech: PerCharacterRule) -> None:
        assert fact_ids(speech.quote({"text": "a"})) == ["toy:max_chars", "toy:usd_per_1000_chars"]

    def test_a_model_without_a_limit_reads_only_the_rate(self) -> None:
        rule = speech_rule({"usd_per_1000_chars": 0.05})

        assert fact_ids(rule.quote({"text": "a"})) == ["toy:usd_per_1000_chars"]

    def test_a_speech_request_asks_nothing(self, speech: PerCharacterRule) -> None:
        assert speech.quote({"text": "a"}).asks == ()


class TestSpeechLimit:
    @pytest.mark.parametrize(
        "payload",
        [
            {"text": "x" * 5001},
            {"inputs": [{"text": "x" * 3000}, {"text": "y" * 2001}]},
            {"text": "x" * 2500, "inputs": [{"text": "y" * 2501}]},
        ],
        ids=["text", "blocks", "text and blocks together"],
    )
    def test_more_characters_than_one_call_takes_cannot_be_priced(
        self, speech: PerCharacterRule, payload: Payload
    ) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match=r"^the request has 5001 characters, more than the 5000 this endpoint takes",
        ):
            speech.quote(payload)

    def test_the_limit_is_logged_as_a_warning(
        self, speech: PerCharacterRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_audio")

        with pytest.raises(UnpriceableInputError):
            speech.quote({"text": "x" * 5001})

        assert [record.getMessage() for record in caplog.records] == [
            "5001 characters are over the limit of 5000 for one call"
        ]

    def test_a_limit_comes_from_the_data(self) -> None:
        rule = speech_rule({"usd_per_1000_chars": 0.1, "max_chars": 10})

        assert rule.quote({"text": "x" * 10}).expected_usd == pytest.approx(0.001)
        with pytest.raises(UnpriceableInputError, match="more than the 10 this endpoint takes"):
            rule.quote({"text": "x" * 11})


class TestSpeechRefusals:
    @pytest.mark.parametrize(
        "payload",
        [{}, {"text": None}, {"inputs": []}, {"text": None, "inputs": None}, {"voice": "Rachel"}],
        ids=["empty", "null text", "empty blocks", "nothing", "voice only"],
    )
    def test_a_request_with_nothing_to_count_cannot_be_priced(
        self, speech: PerCharacterRule, payload: Payload
    ) -> None:
        with pytest.raises(
            UnpriceableInputError, match=r"^the request has neither text nor inputs"
        ):
            speech.quote(payload)

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ({"text": 5}, r"^text must be a text, got 5$"),
            ({"text": ["a"]}, r"^text must be a text, got \['a'\]$"),
            ({"inputs": "abc"}, r"^inputs must be a list, got 'abc'$"),
            ({"inputs": {"text": "a"}}, r"^inputs must be a list"),
            ({"inputs": [5]}, r"^inputs\[0\] must be an object with a text, got 5$"),
            ({"inputs": [{"voice": "x"}]}, r"^inputs\[0\] must be an object with a text"),
            ({"inputs": [{"text": 5}]}, r"^inputs\[0\] must be an object with a text"),
            ({"inputs": [{"text": None}]}, r"^inputs\[0\] must be an object with a text"),
            (
                {"inputs": [{"text": "a"}, "b"]},
                r"^inputs\[1\] must be an object with a text, got 'b'$",
            ),
            ({"inputs": [["a"]]}, r"^inputs\[0\] must be an object with a text"),
        ],
    )
    def test_a_field_of_the_wrong_shape_cannot_be_priced(
        self, speech: PerCharacterRule, payload: Payload, message: str
    ) -> None:
        with pytest.raises(UnpriceableInputError, match=message):
            speech.quote(payload)


class TestSpeechBuildingFromData:
    def test_a_needed_fact_must_be_there(self) -> None:
        with pytest.raises(ModelDataError, match="the model toy has no fact 'usd_per_1000_chars'"):
            speech_rule({"max_chars": 5000})

    @pytest.mark.parametrize(
        ("name", "value"),
        [("usd_per_1000_chars", "dear"), ("max_chars", "many"), ("max_chars", {"a": 1})],
    )
    def test_a_fact_of_the_wrong_shape_is_refused(self, name: str, value: object) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold a number"):
            speech_rule(chars_facts() | {name: value})


def reference_facts() -> Facts:
    return {"usd_per_minute": 0.5, "max_seconds": 300}


def voice_rule(counted: str = "text,prompt", **extra: object) -> PerCharacterRule:
    return speech_rule({"usd_per_1000_chars": 0.1, "counted_fields": counted} | extra)


class TestCountedFields:
    def test_the_named_fields_are_counted_together(self) -> None:
        quote = voice_rule().quote({"text": "x" * 600, "prompt": "y" * 400})

        assert quote.expected_usd == pytest.approx(0.1)
        assert quote.lines == ("1000 characters (text 600, prompt 400) x $0.10 per 1,000 = $0.10",)

    def test_a_field_that_is_not_there_counts_nothing(self) -> None:
        quote = voice_rule().quote({"text": "x" * 500})

        assert quote.expected_usd == pytest.approx(0.05)

    def test_a_field_that_is_not_named_is_not_counted(self) -> None:
        quote = voice_rule().quote({"text": "x" * 100, "prompt": "", "voice": "y" * 900})

        assert quote.expected_usd == pytest.approx(0.01)

    def test_the_text_of_dialogue_blocks_is_not_read_when_fields_are_named(self) -> None:
        with pytest.raises(UnpriceableInputError, match="neither text nor prompt"):
            voice_rule().quote({"inputs": [{"text": "x"}]})

    def test_a_request_with_none_of_the_fields_counts_the_longest_call_when_there_is_a_limit(
        self,
    ) -> None:
        quote = voice_rule(max_chars=10).quote({"language": "English"})

        assert quote.expected_usd == pytest.approx(0.001)
        assert quote.lines[0] == "no text or prompt: counted as the longest, 10 characters"

    def test_a_request_with_none_of_the_fields_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match="neither text nor prompt to count"):
            voice_rule().quote({"language": "English"})

    def test_a_named_field_of_the_wrong_type_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^prompt must be a text, got 5$"):
            voice_rule().quote({"text": "a", "prompt": 5})

    def test_the_limit_is_held_against_the_sum_of_the_fields(self) -> None:
        rule = voice_rule(max_chars=10)

        assert rule.quote({"text": "x" * 6, "prompt": "y" * 4}).expected_usd == pytest.approx(0.001)
        with pytest.raises(UnpriceableInputError, match="more than the 10 this endpoint takes"):
            rule.quote({"text": "x" * 6, "prompt": "y" * 5})

    def test_the_row_naming_the_fields_is_one_of_the_rows_read(self) -> None:
        quote = voice_rule().quote({"text": "a"})

        assert "toy:counted_fields" in fact_ids(quote)

    @pytest.mark.parametrize("value", ["text,,prompt", " , ", 5, {"a": "text"}])
    def test_a_list_of_fields_that_is_no_list_of_names_is_refused(self, value: object) -> None:
        with pytest.raises(ModelDataError, match="toy:counted_fields"):
            voice_rule(value)  # type: ignore[arg-type]


class TestFlatFee:
    @pytest.fixture
    def rule(self) -> PerCharacterRule:
        return voice_rule("preview_text", usd_per_call=3.0, max_chars=500)

    def test_the_fee_is_added_to_the_characters(self, rule: PerCharacterRule) -> None:
        quote = rule.quote({"preview_text": "x" * 200})

        assert quote.expected_usd == pytest.approx(3.02)
        assert quote.lines == (
            "200 characters (preview_text 200) x $0.10 per 1,000 = $0.02",
            "plus $3.00 for the call = $3.02",
        )

    def test_no_text_counts_the_longest_the_endpoint_takes(self, rule: PerCharacterRule) -> None:
        quote = rule.quote({"prompt": "a calm voice"})

        assert quote.expected_usd == pytest.approx(3.05)
        assert "no preview_text: counted as the longest, 500 characters" in quote.lines[0]

    def test_the_fee_row_is_one_of_the_rows_read(self, rule: PerCharacterRule) -> None:
        assert "toy:usd_per_call" in fact_ids(rule.quote({"preview_text": "a"}))

    def test_text_past_the_limit_is_refused(self, rule: PerCharacterRule) -> None:
        with pytest.raises(UnpriceableInputError, match="more than the 500 this endpoint takes"):
            rule.quote({"preview_text": "x" * 501})

    def test_a_fee_of_the_wrong_shape_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match="toy:usd_per_call must hold a number"):
            voice_rule("preview_text", usd_per_call="three")

    def test_without_a_limit_a_missing_field_cannot_be_priced(self) -> None:
        rule = voice_rule("preview_text", usd_per_call=3.0)

        with pytest.raises(UnpriceableInputError, match="the request has no preview_text to count"):
            rule.quote({})


class TestReferenceMinutePrice:
    URL = "https://v3.fal.media/files/zebra/me.wav"

    def rule(self, known: dict[str, float] | None = None) -> ReferenceMinuteRule:
        model = toy_model("speech", "per_reference_minute", reference_facts())
        return ReferenceMinuteRule(model, KnownLengths(known or {}))

    def test_an_unmeasured_reference_is_held_at_the_longest_the_endpoint_takes(self) -> None:
        quote = self.rule().quote({"audio_url": self.URL})

        assert quote.expected_usd == pytest.approx(2.5)
        assert quote.lines == (
            "the length of the reference audio is not known beforehand: counted as the longest, "
            "300 s",
            "300 s = 5 minutes x $0.50 = $2.50",
        )

    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [(0.5, 0.5), (12.0, 0.5), (60.0, 0.5), (60.01, 1.0), (299.0, 2.5), (300.0, 2.5)],
    )
    def test_a_measured_reference_counts_the_started_minutes(
        self, seconds: float, expected: float
    ) -> None:
        quote = self.rule({self.URL: seconds}).quote({"audio_url": self.URL})

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_working_names_the_started_minutes(self) -> None:
        quote = self.rule({self.URL: 12.0}).quote({"audio_url": self.URL})

        assert quote.lines == ("12 s = 1 minute x $0.50 = $0.50",)

    def test_a_measured_reference_over_the_longest_is_refused(self) -> None:
        with pytest.raises(UnpriceableInputError, match="320 s, more than the 300 s"):
            self.rule({self.URL: 320.0}).quote({"audio_url": self.URL})

    @pytest.mark.parametrize("junk", [0, -5, "long", float("nan")])
    def test_a_length_that_is_no_length_is_not_trusted(self, junk: object) -> None:
        quote = self.rule({self.URL: junk}).quote({"audio_url": self.URL})  # type: ignore[dict-item]

        assert quote.expected_usd == pytest.approx(2.5)

    @pytest.mark.parametrize("payload", [{}, {"audio_url": None}])
    def test_a_request_without_audio_cannot_be_priced(self, payload: Payload) -> None:
        with pytest.raises(UnpriceableInputError, match="has no audio_url"):
            self.rule().quote(payload)

    def test_an_audio_url_that_is_no_text_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match="audio_url must be a text, got 5"):
            self.rule().quote({"audio_url": 5})

    def test_the_rows_read_are_the_rate_and_the_longest(self) -> None:
        quote = self.rule().quote({"audio_url": self.URL})

        assert fact_ids(quote) == ["toy:max_seconds", "toy:usd_per_minute"]

    @pytest.mark.parametrize("name", ["usd_per_minute", "max_seconds"])
    def test_a_missing_fact_is_refused_when_the_rule_is_built(self, name: str) -> None:
        facts = {key: value for key, value in reference_facts().items() if key != name}

        with pytest.raises(ModelDataError, match=f"no fact '{name}'"):
            ReferenceMinuteRule(toy_model("speech", "per_reference_minute", facts))

    @pytest.mark.parametrize("name", ["usd_per_minute", "max_seconds"])
    def test_a_fact_of_the_wrong_shape_is_refused(self, name: str) -> None:
        facts = reference_facts() | {name: "much"}

        with pytest.raises(ModelDataError, match=f"toy:{name} must hold a number"):
            ReferenceMinuteRule(toy_model("speech", "per_reference_minute", facts))


class TestMusicPrice:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"music_length_ms": 1}, 0.8),
            ({"music_length_ms": 3000}, 0.8),
            ({"music_length_ms": 16000}, 0.8),
            ({"music_length_ms": 28000}, 0.8),
            ({"music_length_ms": "30000"}, 0.8),
            ({"music_length_ms": 59999}, 0.8),
            ({"music_length_ms": 60000}, 0.8),
            ({"music_length_ms": 60001}, 1.6),
            ({"music_length_ms": 120000}, 1.6),
            ({"music_length_ms": 120001}, 2.4),
            ({"music_length_ms": 600000}, 8.0),
            ({"music_length_ms": 900000}, 12.0),
            ({"music_length_ms": 16000, "prompt": "slow", "force_instrumental": True}, 0.8),
        ],
        ids=[
            "one millisecond",
            "the shortest piece",
            "sixteen seconds",
            "twenty-eight seconds",
            "digits",
            "a hair under a minute",
            "exactly a minute",
            "a hair over a minute",
            "exactly two minutes",
            "a hair over two minutes",
            "the longest piece",
            "above the longest piece",
            "fields without a price",
        ],
    )
    def test_the_length_is_rounded_up_to_a_whole_minute_and_paid_by_the_minute(
        self, music: PerMinuteRule, payload: Payload, expected: float
    ) -> None:
        assert music.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("plan", "expected"),
        [
            ({"sections": pieces(30000, 45000)}, 1.6),
            ({"chunks": pieces(30000, 45000)}, 1.6),
            ({"sections": pieces(30000, 30000)}, 0.8),
            ({"sections": pieces(30000, 30001)}, 1.6),
            ({"sections": pieces("30000", 20000)}, 0.8),
            ({"sections": pieces(30000), "chunks": pieces(100000)}, 1.6),
            ({"sections": pieces(100000), "chunks": pieces(30000)}, 1.6),
            ({"sections": [], "chunks": pieces(10000)}, 0.8),
            ({"sections": [], "chunks": []}, 8.0),
            ({}, 8.0),
            ({"positive_global_styles": ["calm"]}, 8.0),
        ],
        ids=[
            "sections",
            "chunks",
            "exactly a minute together",
            "a millisecond over a minute",
            "digits in a piece",
            "longer chunks beside sections",
            "longer sections beside chunks",
            "empty sections fall back to chunks",
            "no pieces at all",
            "an empty plan",
            "a plan without lengths",
        ],
    )
    def test_a_composition_plan_adds_up_its_pieces(
        self, music: PerMinuteRule, plan: Payload, expected: float
    ) -> None:
        assert music.quote({"composition_plan": plan}).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("asked", "planned", "expected"),
        [(10000, 200000, 3.2), (200000, 10000, 3.2), (60000, 60000, 0.8)],
        ids=["the plan is longer", "the length is longer", "both a minute"],
    )
    def test_a_length_beside_a_plan_counts_the_longer_of_the_two(
        self, music: PerMinuteRule, asked: int, planned: int, expected: float
    ) -> None:
        payload: Payload = {
            "music_length_ms": asked,
            "composition_plan": {"chunks": pieces(planned)},
        }

        assert music.quote(payload).expected_usd == pytest.approx(expected)

    def test_a_broken_plan_is_refused_even_beside_a_length(self, music: PerMinuteRule) -> None:
        payload: Payload = {"music_length_ms": 10000, "composition_plan": "calm"}

        with pytest.raises(UnpriceableInputError, match=r"^composition_plan must be an object"):
            music.quote(payload)

    @pytest.mark.parametrize("payload", [{}, {"music_length_ms": None}, {"composition_plan": None}])
    def test_no_length_at_all_counts_the_longest_piece(
        self, music: PerMinuteRule, payload: Payload
    ) -> None:
        assert music.quote(payload).expected_usd == pytest.approx(8.0)

    def test_a_rate_and_a_longest_piece_come_from_the_data(self) -> None:
        rule = music_rule({"usd_per_minute": 0.5, "max_length_ms": 180000})

        assert rule.quote({}).expected_usd == pytest.approx(1.5)
        assert rule.quote({"music_length_ms": 61000}).expected_usd == pytest.approx(1.0)


class TestMusicWorking:
    def test_a_length_shows_the_rounding(self, music: PerMinuteRule) -> None:
        assert music.quote({"music_length_ms": 16000}).lines == (
            "16 s rounds up to 1 minute x $0.80 = $0.80",
        )

    def test_several_minutes_are_plural(self, music: PerMinuteRule) -> None:
        assert music.quote({"music_length_ms": 75000}).lines == (
            "75 s rounds up to 2 minutes x $0.80 = $1.60",
        )

    def test_a_fraction_of_a_second_is_kept(self, music: PerMinuteRule) -> None:
        assert music.quote({"music_length_ms": 16500}).lines[-1].startswith("16.5 s rounds up")

    def test_a_plan_says_where_the_length_came_from(self, music: PerMinuteRule) -> None:
        quote = music.quote({"composition_plan": {"sections": pieces(30000, 45000)}})

        assert quote.lines == (
            "no music_length_ms; the composition plan adds up to 75000 ms",
            "75 s rounds up to 2 minutes x $0.80 = $1.60",
        )

    def test_a_length_beside_a_plan_says_that_the_longer_is_counted(
        self, music: PerMinuteRule
    ) -> None:
        quote = music.quote(
            {"music_length_ms": 10000, "composition_plan": {"chunks": pieces(200000)}}
        )

        assert quote.lines == (
            "music_length_ms 10000 ms and a composition plan of 200000 ms: the longer is counted",
            "200 s rounds up to 4 minutes x $0.80 = $3.20",
        )

    def test_a_plan_with_sections_and_chunks_says_that_the_longer_is_counted(
        self, music: PerMinuteRule
    ) -> None:
        quote = music.quote(
            {"composition_plan": {"sections": pieces(30000), "chunks": pieces(100000)}}
        )

        assert quote.lines == (
            "the composition plan has 30000 ms of sections and 100000 ms of chunks: "
            "the longer is counted",
            "no music_length_ms; the composition plan adds up to 100000 ms",
            "100 s rounds up to 2 minutes x $0.80 = $1.60",
        )

    def test_a_missing_length_says_that_the_longest_piece_is_counted(
        self, music: PerMinuteRule
    ) -> None:
        assert music.quote({}).lines == (
            "no length given: counted as the longest piece, 600000 ms",
            "600 s rounds up to 10 minutes x $0.80 = $8.00",
        )

    def test_a_missing_length_is_logged_as_a_guess(
        self, music: PerMinuteRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_audio")

        music.quote({})

        assert [record.getMessage() for record in caplog.records] == [
            "no music length given; counted as the longest piece, 600000 ms"
        ]

    def test_a_length_given_is_not_logged(
        self, music: PerMinuteRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_audio")

        music.quote({"music_length_ms": 5000})
        music.quote({"composition_plan": {"sections": pieces(5000)}})

        assert caplog.records == []

    @pytest.mark.parametrize(
        ("payload", "rows"),
        [
            ({"music_length_ms": 1000}, ["toy:usd_per_minute"]),
            ({"composition_plan": {"sections": pieces(1000)}}, ["toy:usd_per_minute"]),
            ({}, ["toy:max_length_ms", "toy:usd_per_minute"]),
            ({"composition_plan": {}}, ["toy:max_length_ms", "toy:usd_per_minute"]),
        ],
        ids=["a length", "a plan", "nothing", "an empty plan"],
    )
    def test_the_longest_piece_row_is_listed_only_when_it_was_used(
        self, music: PerMinuteRule, payload: Payload, rows: list[str]
    ) -> None:
        assert fact_ids(music.quote(payload)) == rows

    def test_a_music_request_asks_nothing(self, music: PerMinuteRule) -> None:
        assert music.quote({}).asks == ()


class TestMusicRefusals:
    @pytest.mark.parametrize(
        "length", [0, -1, "x", 2.5, True, "", [3000], "3000.5", {"ms": 1}], ids=repr
    )
    def test_a_length_that_is_no_whole_number_of_milliseconds_cannot_be_priced(
        self, music: PerMinuteRule, length: object
    ) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match=r"^music_length_ms must be a whole number from 1 to 1000000",
        ):
            music.quote({"music_length_ms": length})

    @pytest.mark.parametrize(
        ("plan", "message"),
        [
            ("calm", r"^composition_plan must be an object, got 'calm'$"),
            (["a"], r"^composition_plan must be an object"),
            (5, r"^composition_plan must be an object, got 5$"),
            ({"sections": "x"}, r"^sections must be a list, got 'x'$"),
            ({"chunks": {"a": 1}}, r"^chunks must be a list"),
            ({"sections": [5]}, r"^composition_plan sections\[0\] must be an object, got 5$"),
            (
                {"sections": [{"duration_ms": 1000}, "x"]},
                r"^composition_plan sections\[1\] must be an object",
            ),
            ({"chunks": [{"duration_ms": 1000}, 7]}, r"^composition_plan chunks\[1\] must be an "),
            ({"sections": [{}]}, r"^composition_plan sections\[0\] has no duration_ms$"),
            (
                {"chunks": [{"duration_ms": 1000}, {}]},
                r"^composition_plan chunks\[1\] has no duration_ms$",
            ),
            (
                {"sections": [{"duration_ms": None}]},
                r"^composition_plan sections\[0\] has no duration_ms$",
            ),
            ({"sections": pieces(1000), "chunks": "x"}, r"^chunks must be a list, got 'x'$"),
            ({"sections": [{"duration_ms": 0}]}, r"^duration_ms must be a whole number from 1 to"),
            ({"sections": [{"duration_ms": "long"}]}, r"^duration_ms must be a whole number"),
            ({"chunks": [{"duration_ms": 2.5}]}, r"^duration_ms must be a whole number"),
        ],
    )
    def test_a_plan_of_the_wrong_shape_cannot_be_priced(
        self, music: PerMinuteRule, plan: object, message: str
    ) -> None:
        with pytest.raises(UnpriceableInputError, match=message):
            music.quote({"composition_plan": plan})


class TestMusicBuildingFromData:
    @pytest.mark.parametrize("name", ["usd_per_minute", "max_length_ms"])
    def test_a_needed_fact_must_be_there(self, name: str) -> None:
        facts = {key: value for key, value in minute_facts().items() if key != name}

        with pytest.raises(ModelDataError, match=f"the model toy has no fact '{name}'"):
            music_rule(facts)

    @pytest.mark.parametrize("name", ["usd_per_minute", "max_length_ms"])
    def test_a_fact_of_the_wrong_shape_is_refused(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold a number"):
            music_rule(minute_facts() | {name: "much"})


class TestSoundPrice:
    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"seconds_total": 1},
            {"seconds_total": 30},
            {"seconds_total": "30"},
            {"seconds_total": 190},
            {"seconds_total": None},
            {"prompt": "x" * 5000, "seconds_total": 30, "num_inference_steps": 8},
        ],
        ids=repr,
    )
    def test_every_call_costs_the_rate_whatever_its_length(
        self, sound: PerRequestRule, payload: Payload
    ) -> None:
        assert sound.quote(payload).expected_usd == pytest.approx(0.2)

    def test_the_rate_and_the_longest_sound_come_from_the_data(self) -> None:
        rule = sound_rule({"usd_per_request": 0.35, "max_seconds_total": 10})

        assert rule.quote({"seconds_total": 10}).expected_usd == pytest.approx(0.35)
        with pytest.raises(UnpriceableInputError, match="more than the 10 s this endpoint makes"):
            rule.quote({"seconds_total": 11})


class TestSoundWorking:
    def test_the_working_names_the_flat_rate(self, sound: PerRequestRule) -> None:
        lines = sound.quote({"seconds_total": 30}).lines

        assert lines == ("one call at $0.20, whatever its length",)

    def test_a_length_reads_the_rate_and_the_longest_sound(self, sound: PerRequestRule) -> None:
        assert fact_ids(sound.quote({"seconds_total": 30})) == [
            "toy:max_seconds_total",
            "toy:usd_per_request",
        ]

    def test_no_length_reads_only_the_rate(self, sound: PerRequestRule) -> None:
        assert fact_ids(sound.quote({})) == ["toy:usd_per_request"]

    def test_a_sound_request_asks_nothing(self, sound: PerRequestRule) -> None:
        assert sound.quote({"seconds_total": 30}).asks == ()


class TestSoundRefusals:
    @pytest.mark.parametrize("seconds", [191, 600, "191"], ids=repr)
    def test_a_sound_longer_than_one_call_makes_cannot_be_priced(
        self, sound: PerRequestRule, seconds: object
    ) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match=rf"^seconds_total asks for {int(str(seconds))} s, more than the 190 s "
            "this endpoint makes in one call$",
        ):
            sound.quote({"seconds_total": seconds})

    def test_the_longest_sound_is_logged_as_a_warning(
        self, sound: PerRequestRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_audio")

        with pytest.raises(UnpriceableInputError):
            sound.quote({"seconds_total": 191})

        assert [record.getMessage() for record in caplog.records] == [
            "191 s is over the longest sound of 190 s a call"
        ]

    @pytest.mark.parametrize("seconds", [0, -1, 2.5, True, "x", "", [30]], ids=repr)
    def test_a_length_that_is_no_whole_number_of_seconds_cannot_be_priced(
        self, sound: PerRequestRule, seconds: object
    ) -> None:
        with pytest.raises(
            UnpriceableInputError, match=r"^seconds_total must be a whole number from 1 to"
        ):
            sound.quote({"seconds_total": seconds})


class TestSoundBuildingFromData:
    @pytest.mark.parametrize("name", ["usd_per_request", "max_seconds_total"])
    def test_a_needed_fact_must_be_there(self, name: str) -> None:
        facts = {key: value for key, value in request_facts().items() if key != name}

        with pytest.raises(ModelDataError, match=f"the model toy has no fact '{name}'"):
            sound_rule(facts)

    @pytest.mark.parametrize("name", ["usd_per_request", "max_seconds_total"])
    def test_a_fact_of_the_wrong_shape_is_refused(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold a number"):
            sound_rule(request_facts() | {name: "much"})


SPEECH_ENDPOINTS = [
    pytest.param("eleven-v4", 0.08, 5000, id="eleven-v4"),
    pytest.param("eleven-v3", 0.10, 5000, id="eleven-v3"),
    pytest.param("multilingual-v2", 0.10, 10000, id="multilingual-v2"),
    pytest.param("turbo-v2.5", 0.05, None, id="turbo-v2.5"),
    pytest.param("dialogue-v3", 0.10, 5000, id="dialogue-v3"),
]


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


class TestShippedAudioPrices:
    @pytest.mark.parametrize(("model", "rate", "limit"), SPEECH_ENDPOINTS)
    def test_a_thousand_characters_cost_the_rate_of_the_page(
        self, shipped: Models, model: str, rate: float, limit: int | None
    ) -> None:
        rule = PerCharacterRule(shipped.models[model])

        assert rule.quote({"text": "x" * 1000}).expected_usd == pytest.approx(rate)

    @pytest.mark.parametrize(
        ("model", "rate", "limit"), [p for p in SPEECH_ENDPOINTS if p.values[2]]
    )
    def test_the_longest_call_is_priced_and_one_character_more_is_refused(
        self, shipped: Models, model: str, rate: float, limit: int
    ) -> None:
        rule = PerCharacterRule(shipped.models[model])

        assert rule.quote({"text": "x" * limit}).expected_usd == pytest.approx(limit / 1000 * rate)
        with pytest.raises(UnpriceableInputError, match="this endpoint takes in one call"):
            rule.quote({"text": "x" * (limit + 1)})

    def test_turbo_has_no_limit_on_its_page(self, shipped: Models) -> None:
        rule = PerCharacterRule(shipped.models["turbo-v2.5"])

        assert rule.quote({"text": "x" * 40000}).expected_usd == pytest.approx(2.0)

    def test_qwen_speech_counts_the_text_only(self, shipped: Models) -> None:
        rule = PerCharacterRule(shipped.models["qwen-3-tts"])

        quote = rule.quote({"text": "x" * 1000, "prompt": "y" * 1000})

        assert quote.expected_usd == pytest.approx(0.09)

    def test_qwen_voice_design_counts_the_text_and_the_description_of_the_voice(
        self, shipped: Models
    ) -> None:
        rule = PerCharacterRule(shipped.models["qwen-3-tts-voice-design"])

        quote = rule.quote({"text": "x" * 600, "prompt": "y" * 400})

        assert quote.expected_usd == pytest.approx(0.09)

    def test_minimax_voice_design_is_the_fee_and_the_preview_characters(
        self, shipped: Models
    ) -> None:
        rule = PerCharacterRule(shipped.models["minimax-voice-design"])

        assert rule.quote({"prompt": "calm", "preview_text": "x" * 500}).expected_usd == (
            pytest.approx(3.015)
        )
        assert rule.quote({"prompt": "calm", "preview_text": "x"}).expected_usd == (
            pytest.approx(3.00003)
        )
        assert rule.quote({"prompt": "calm"}).expected_usd == pytest.approx(3.015)
        with pytest.raises(UnpriceableInputError, match="more than the 500"):
            rule.quote({"prompt": "calm", "preview_text": "x" * 501})

    def test_a_voice_clone_is_held_at_five_minutes_of_reference_audio(
        self, shipped: Models
    ) -> None:
        rule = ReferenceMinuteRule(shipped.models["qwen-3-tts-clone-voice"], KnownLengths({}))

        assert rule.quote({"audio_url": "https://v3.fal.media/me.wav"}).expected_usd == (
            pytest.approx(0.004)
        )

    @pytest.mark.parametrize("model", ["music-v1", "music-v2.5"])
    def test_a_minute_of_music_costs_the_ceiling_of_the_design(
        self, shipped: Models, model: str
    ) -> None:
        rule = PerMinuteRule(shipped.models[model])

        assert rule.quote({"music_length_ms": 16000}).expected_usd == pytest.approx(0.8)
        assert rule.quote({"music_length_ms": 60001}).expected_usd == pytest.approx(1.6)
        assert rule.quote({}).expected_usd == pytest.approx(8.0)
