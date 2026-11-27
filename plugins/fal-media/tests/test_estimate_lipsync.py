"""The lip-sync price rule: a started minute of the longer of the video and the voice."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import Measured, fact_ids, lipsync_facts, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_lipsync import LipSyncRule
from falkit.models import ModelDataError

TAKE = "https://v3.fal.media/files/zebra/take.mp4"
VOICE = "https://v3.fal.media/files/zebra/line.wav"


def build_rule(
    known: dict[str, object] | None = None, facts: dict[str, object] | None = None
) -> LipSyncRule:
    model = toy_model("video", "lipsync", lipsync_facts() if facts is None else facts)
    return LipSyncRule(model, None if known is None else Measured(known))


def request(
    video: str | None = TAKE, audio: str | None = VOICE, **fields: object
) -> dict[str, object]:
    return {"video_url": video, "audio_url": audio, **fields}


def priced(video_s: object, voice_s: object) -> float:
    return build_rule({TAKE: video_s, VOICE: voice_s}).quote(request()).expected_usd


class TestStartedMinute:
    def test_a_five_second_take_costs_a_whole_minute(self) -> None:
        assert priced(5, 5) == pytest.approx(5.0)

    @pytest.mark.parametrize(
        ("video_s", "voice_s", "expected"),
        [
            (0.04, 0.04, 5.0),
            (59.99, 1, 5.0),
            (60, 60, 5.0),
            (60.01, 3, 10.0),
            (3, 60.01, 10.0),
            (120, 120, 10.0),
            (120.5, 4, 15.0),
        ],
    )
    def test_the_longer_input_is_counted_to_the_end_of_its_minute(
        self, video_s: float, voice_s: float, expected: float
    ) -> None:
        assert priced(video_s, voice_s) == pytest.approx(expected)

    def test_a_voice_longer_than_the_video_sets_the_minutes(self) -> None:
        assert priced(10, 75) == pytest.approx(10.0)

    def test_a_video_longer_than_the_voice_sets_the_minutes(self) -> None:
        assert priced(75, 10) == pytest.approx(10.0)

    def test_the_rate_comes_from_the_data(self) -> None:
        rule = build_rule({TAKE: 61, VOICE: 4}, {"usd_per_minute": 3})

        assert rule.quote(request()).expected_usd == pytest.approx(6.0)

    def test_the_other_fields_do_not_change_the_price(self) -> None:
        rule = build_rule({TAKE: 8, VOICE: 6})

        busy = rule.quote(request(sync_mode="loop", enable_safety_checker=False))

        assert busy.expected_usd == rule.quote(request()).expected_usd

    def test_the_payload_is_not_changed(self) -> None:
        payload = request()

        build_rule({TAKE: 8, VOICE: 6}).quote(payload)

        assert payload == request()


class TestWorking:
    def test_the_line_shows_both_lengths_and_the_minute_counted(self) -> None:
        quote = build_rule({TAKE: 5.04, VOICE: 4.5}).quote(request())

        assert quote.lines == (
            "video 5.04 s, voice 4.5 s: the longer, 5.04 s, counts as 1 started minute x "
            "$5.00 = $5.00",
        )

    def test_several_minutes_are_named_in_the_plural(self) -> None:
        quote = build_rule({TAKE: 61, VOICE: 2}).quote(request())

        assert quote.lines[-1].endswith("counts as 2 started minutes x $5.00 = $10.00")

    def test_the_rate_row_is_the_row_read(self) -> None:
        assert fact_ids(build_rule({TAKE: 5, VOICE: 5}).quote(request())) == ["toy:usd_per_minute"]

    def test_nothing_is_asked(self) -> None:
        assert build_rule({TAKE: 5, VOICE: 5}).quote(request()).asks == ()

    def test_the_lengths_are_looked_up_by_the_addresses_of_the_request(self) -> None:
        lengths = Measured({TAKE: 5, VOICE: 5})

        LipSyncRule(toy_model("video", "lipsync", lipsync_facts()), lengths).quote(request())

        assert lengths.asked == [TAKE, VOICE]


class TestUnknownLength:
    def test_without_any_lengths_the_call_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the video at video_url"):
            build_rule().quote(request())

    def test_a_video_nobody_measured_is_refused(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the length of the video at video_url"):
            build_rule({VOICE: 5}).quote(request())

    def test_a_voice_nobody_measured_is_refused(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the length of the voice at audio_url"):
            build_rule({TAKE: 5}).quote(request())

    def test_the_refusal_says_there_is_no_limit_to_count_instead(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"states no longest voice"):
            build_rule({TAKE: 5}).quote(request())

    @pytest.mark.parametrize("junk", [0, -3, "12", float("nan"), True, [10]])
    def test_a_length_that_is_no_positive_number_is_refused(self, junk: object) -> None:
        with pytest.raises(UnpriceableInputError, match=r"not known beforehand"):
            build_rule({TAKE: 5, VOICE: junk}).quote(request())

    @pytest.mark.parametrize("key", ["video_url", "audio_url"])
    def test_a_request_without_an_input_is_refused(self, key: str) -> None:
        payload = request()
        del payload[key]

        with pytest.raises(UnpriceableInputError, match=rf"the request has no {key}"):
            build_rule({TAKE: 5, VOICE: 5}).quote(payload)

    @pytest.mark.parametrize("key", ["video_url", "audio_url"])
    def test_a_null_input_is_refused(self, key: str) -> None:
        with pytest.raises(UnpriceableInputError, match=rf"the request has no {key}"):
            build_rule({TAKE: 5, VOICE: 5}).quote(request(**{key: None}))

    def test_an_input_that_is_no_text_is_refused(self) -> None:
        payload = request()
        payload["video_url"] = [TAKE]

        with pytest.raises(UnpriceableInputError, match=r"video_url must be a text"):
            build_rule({TAKE: 5, VOICE: 5}).quote(payload)

    def test_an_unknown_length_is_logged_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_lipsync")

        with pytest.raises(UnpriceableInputError):
            build_rule({TAKE: 5}).quote(request())

        assert [record.getMessage() for record in caplog.records] == [
            f"no lip-sync price: the length of the voice {VOICE} is not known"
        ]


class TestData:
    def test_a_model_without_a_rate_per_minute_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match=r"has no fact 'usd_per_minute'"):
            build_rule(facts={"usd_per_second": 1})

    def test_a_rate_that_is_no_number_fails_when_the_rule_is_built(self) -> None:
        with pytest.raises(ModelDataError, match=r"must hold a number"):
            build_rule(facts={"usd_per_minute": "five"})
