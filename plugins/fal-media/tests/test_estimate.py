"""The estimator facade: the rule chosen by pricing, the margin, stale rows, refused input."""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Mapping
from datetime import date, timedelta
from types import MappingProxyType

import pytest
from fal_model_docs import document, fact_entry, model_entry
from fal_price_docs import (
    ENDPOINT,
    chars_facts,
    extend_facts,
    insert_facts,
    lipsync_facts,
    minute_facts,
    recast_facts,
    request_facts,
    seedance_facts,
    table_facts,
    tier_facts,
    toy_models,
)
from falkit import estimate as estimate_module
from falkit.clock import Today
from falkit.config import STALE_AFTER_DAYS
from falkit.estimate import RULES, Estimate, Estimator, StaleFact
from falkit.estimate_core import KnownLengths, UnpriceableInputError
from falkit.models import PRICINGS, ModelDataError, Models, UnknownEndpointError, UnpricedError

Payload = dict[str, object]

TODAY = date(2026, 10, 24)
RATE = "usd_per_second.720p"
# A request that reads only the 720p rate: 4 s at 0.5 a second.
PLAIN_CLIP: Payload = {"duration": "4", "resolution": "720p"}


def on(day: date) -> Today:
    return lambda: day


def clip_estimator(verified: Mapping[str, str] | None = None, today: date = TODAY) -> Estimator:
    models = toy_models("video", "seedance", seedance_facts(), verified)
    return Estimator(models, on(today))


def days_after_check(days: int) -> date:
    return TODAY + timedelta(days=days)


def stale_ids(estimate: Estimate) -> list[str]:
    return [stale.fact.id for stale in estimate.stale]


DISPATCH = [
    pytest.param("video", "seedance", seedance_facts(), PLAIN_CLIP, 2.0, id="seedance"),
    pytest.param("image", "image_tiers", tier_facts(), {"resolution": "2K"}, 0.15, id="tiers"),
    pytest.param("image", "image_table", table_facts(), {}, 0.4, id="table"),
    pytest.param("speech", "per_1000_chars", chars_facts(), {"text": "x" * 500}, 0.05, id="chars"),
    pytest.param(
        "music", "per_minute", minute_facts(), {"music_length_ms": 1000}, 0.8, id="minutes"
    ),
    pytest.param("video", "recast", recast_facts(), {"resolution": "768P"}, 9.0, id="recast"),
    pytest.param("music", "per_request", request_facts(), {"seconds_total": 30}, 0.2, id="call"),
    pytest.param("video", "h3_insert", insert_facts(), {"duration": 10}, 0.6, id="insert"),
    pytest.param(
        "video", "h3_extend", extend_facts(), {"output": "continuation"}, 0.53, id="extend"
    ),
]


class TestDispatch:
    def test_every_way_of_pricing_in_the_data_format_has_a_rule(self) -> None:
        assert set(RULES) == set(PRICINGS)

    @pytest.mark.parametrize(("kind", "pricing", "facts", "payload", "expected"), DISPATCH)
    def test_a_model_is_priced_by_the_rule_its_data_names(
        self, kind: str, pricing: str, facts: Payload, payload: Payload, expected: float
    ) -> None:
        estimator = Estimator(toy_models(kind, pricing, facts), on(TODAY))

        assert estimator.estimate(ENDPOINT, payload).expected_usd == pytest.approx(expected)

    def test_the_lengths_given_to_the_estimator_reach_a_rule_that_reads_them(self) -> None:
        models = toy_models("video", "lipsync", lipsync_facts())
        take, voice = (
            "https://v3.fal.media/files/a/take.mp4",
            "https://v3.fal.media/files/a/line.wav",
        )
        payload = {"video_url": take, "audio_url": voice}

        measured = Estimator(models, on(TODAY), KnownLengths({take: 5.0, voice: 4.0}))

        assert measured.estimate(ENDPOINT, payload).expected_usd == pytest.approx(5.0)
        with pytest.raises(UnpriceableInputError, match=r"not known beforehand"):
            Estimator(models, on(TODAY)).estimate(ENDPOINT, payload)

    def test_each_model_of_one_file_keeps_its_own_rule(self) -> None:
        def facts_of(values: Payload) -> Payload:
            return {name: fact_entry(value=value) for name, value in values.items()}

        models = Models.parse(
            document(
                models={
                    "video": model_entry(
                        kind="video",
                        pricing="seedance",
                        endpoints={"v/clip": {"sync_ok": False}},
                        facts=facts_of(seedance_facts()),
                    ),
                    "voice": model_entry(
                        kind="speech",
                        pricing="per_1000_chars",
                        endpoints={"v/voice": {"sync_ok": True}},
                        facts=facts_of(chars_facts()),
                    ),
                }
            )
        )
        estimator = Estimator(models, on(TODAY))

        clip = estimator.estimate("v/clip", PLAIN_CLIP)
        voice = estimator.estimate("v/voice", {"text": "x" * 1000})

        assert (clip.model, voice.model) == ("video", "voice")
        assert clip.expected_usd == pytest.approx(2.0)
        assert voice.expected_usd == pytest.approx(0.1)

    def test_the_data_it_prices_from_can_be_read_back_and_is_the_same_object(self) -> None:
        models = toy_models("speech", "per_1000_chars", chars_facts())

        assert Estimator(models, on(TODAY)).models is models


class TestMargin:
    def test_the_worst_case_is_the_expected_price_with_five_percent_on_top(self) -> None:
        estimate = clip_estimator().estimate(ENDPOINT, PLAIN_CLIP)

        assert estimate.expected_usd == pytest.approx(2.0)
        assert estimate.worst_case_usd == pytest.approx(2.1)

    def test_a_free_request_has_no_reserve(self) -> None:
        models = toy_models("speech", "per_1000_chars", chars_facts())

        estimate = Estimator(models, on(TODAY)).estimate(ENDPOINT, {"text": ""})

        assert (estimate.expected_usd, estimate.worst_case_usd) == (0.0, 0.0)

    def test_float_noise_is_rounded_off_both_prices(self) -> None:
        models = toy_models("speech", "per_1000_chars", chars_facts())

        estimate = Estimator(models, on(TODAY)).estimate(ENDPOINT, {"text": "x" * 39})

        assert estimate.expected_usd == 0.0039
        assert estimate.worst_case_usd == 0.004095

    def test_prices_keep_six_decimals(self) -> None:
        facts = {"usd_per_1000_chars": 0.1234567}
        models = toy_models("speech", "per_1000_chars", facts)

        estimate = Estimator(models, on(TODAY)).estimate(ENDPOINT, {"text": "x" * 1000})

        assert estimate.expected_usd == 0.123457
        assert estimate.worst_case_usd == 0.12963

    def test_the_margin_is_the_one_of_the_configuration(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(estimate_module, "WORST_CASE_MARGIN", 2.0)

        estimate = clip_estimator().estimate(ENDPOINT, PLAIN_CLIP)

        assert estimate.worst_case_usd == pytest.approx(4.0)


class TestWhatIsReported:
    def test_the_endpoint_the_model_and_the_working_of_the_rule(self) -> None:
        estimate = clip_estimator().estimate(ENDPOINT, PLAIN_CLIP)

        assert estimate.endpoint == ENDPOINT
        assert estimate.model == "toy"
        assert estimate.lines == ("4 s x $0.50 per second (720p) = $2.00",)

    def test_the_questions_of_the_rule_are_passed_on(self) -> None:
        estimate = clip_estimator().estimate(ENDPOINT, {"duration": "4", "draft": True})

        assert estimate.asks == (
            "draft preview: the vendor states no price for it, so it is counted at the 480p rate",
        )

    def test_the_data_rows_read_are_passed_on(self) -> None:
        estimate = clip_estimator().estimate(ENDPOINT, PLAIN_CLIP)

        assert [fact.id for fact in estimate.facts] == ["toy:usd_per_second.720p"]

    def test_an_estimate_cannot_be_changed(self) -> None:
        estimate = clip_estimator().estimate(ENDPOINT, PLAIN_CLIP)

        with pytest.raises(dataclasses.FrozenInstanceError):
            estimate.expected_usd = 1.0  # type: ignore[misc]

    def test_a_read_only_payload_is_priced_and_left_alone(self) -> None:
        payload = MappingProxyType(PLAIN_CLIP)

        estimate = clip_estimator().estimate(ENDPOINT, payload)

        assert estimate.expected_usd == pytest.approx(2.0)
        assert PLAIN_CLIP == {"duration": "4", "resolution": "720p"}


class TestStale:
    def test_a_row_exactly_ninety_days_old_is_still_good(self) -> None:
        estimator = clip_estimator(today=days_after_check(STALE_AFTER_DAYS))

        assert estimator.estimate(ENDPOINT, PLAIN_CLIP).stale == ()

    def test_a_row_a_day_older_is_reported_with_its_age(self) -> None:
        estimator = clip_estimator(today=days_after_check(STALE_AFTER_DAYS + 1))

        estimate = estimator.estimate(ENDPOINT, PLAIN_CLIP)

        assert [(stale.fact.id, stale.age_days) for stale in estimate.stale] == [
            ("toy:usd_per_second.720p", STALE_AFTER_DAYS + 1)
        ]

    def test_the_row_comes_with_its_source_for_the_person_who_must_check_it(self) -> None:
        estimator = clip_estimator(today=days_after_check(STALE_AFTER_DAYS + 1))

        stale = estimator.estimate(ENDPOINT, PLAIN_CLIP).stale[0]

        assert isinstance(stale, StaleFact)
        assert stale.fact.source_url == "https://fal.ai/models/vendor/model"
        assert stale.fact.verified_on == TODAY

    def test_an_old_row_that_the_request_did_not_read_is_not_reported(self) -> None:
        estimator = clip_estimator(verified={"usd_per_second.1080p": "2025-01-01"})

        assert estimator.estimate(ENDPOINT, PLAIN_CLIP).stale == ()
        assert stale_ids(estimator.estimate(ENDPOINT, {**PLAIN_CLIP, "resolution": "1080p"})) == [
            "toy:usd_per_second.1080p"
        ]

    def test_rows_are_listed_in_the_order_the_rule_read_them(self) -> None:
        old = {name: "2025-01-01" for name in seedance_facts()}

        estimate = clip_estimator(verified=old).estimate(ENDPOINT, {})

        assert stale_ids(estimate) == [
            "toy:default_resolution",
            "toy:auto_duration_seconds",
            "toy:usd_per_second.720p",
        ]

    def test_a_row_dated_after_today_is_not_old(self) -> None:
        estimator = clip_estimator(verified={RATE: "2999-01-01"})

        assert estimator.estimate(ENDPOINT, PLAIN_CLIP).stale == ()

    def test_the_day_is_asked_again_for_every_estimate(self) -> None:
        days = iter([TODAY, days_after_check(STALE_AFTER_DAYS + 1)])
        models = toy_models("video", "seedance", seedance_facts())
        estimator = Estimator(models, lambda: next(days))

        first = estimator.estimate(ENDPOINT, PLAIN_CLIP)
        second = estimator.estimate(ENDPOINT, PLAIN_CLIP)

        assert (len(first.stale), len(second.stale)) == (0, 1)

    def test_without_a_clock_the_real_day_decides(self) -> None:
        old = toy_models("video", "seedance", seedance_facts(), {RATE: "2000-01-01"})
        future = toy_models("video", "seedance", seedance_facts(), {RATE: "2999-01-01"})

        assert len(Estimator(old).estimate(ENDPOINT, PLAIN_CLIP).stale) == 1
        assert Estimator(future).estimate(ENDPOINT, PLAIN_CLIP).stale == ()

    def test_old_rows_are_logged_as_a_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate")
        estimator = clip_estimator(today=days_after_check(STALE_AFTER_DAYS + 1))

        estimator.estimate(ENDPOINT, PLAIN_CLIP)

        assert [record.getMessage() for record in caplog.records] == [
            "1 of the 1 price rows read for toy/endpoint are older than 90 days"
        ]

    def test_the_warning_counts_the_old_rows_among_the_rows_read(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate")
        estimator = clip_estimator(verified={RATE: "2025-01-01"})

        estimator.estimate(ENDPOINT, {"duration": "4"})

        assert [record.getMessage() for record in caplog.records] == [
            "1 of the 2 price rows read for toy/endpoint are older than 90 days"
        ]

    def test_fresh_rows_are_not_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate")

        clip_estimator().estimate(ENDPOINT, PLAIN_CLIP)

        assert caplog.records == []


class TestRefusals:
    @pytest.mark.parametrize("endpoint", ["", "   ", None, 5, ["a"]])
    def test_an_endpoint_that_is_no_text_is_refused_before_any_lookup(
        self, endpoint: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^endpoint must be a non-empty text, got "):
            clip_estimator().estimate(endpoint, PLAIN_CLIP)  # type: ignore[arg-type]

    @pytest.mark.parametrize("payload", [None, [], ["duration"], "4", 5, True])
    def test_a_payload_that_is_no_object_is_refused(self, payload: object) -> None:
        with pytest.raises(ValueError, match=r"^payload must be an object, got "):
            clip_estimator().estimate(ENDPOINT, payload)  # type: ignore[arg-type]

    def test_an_endpoint_without_a_rule_is_an_unpriced_request(self) -> None:
        with pytest.raises(UnknownEndpointError, match="no price rule for the endpoint") as caught:
            clip_estimator().estimate("someone/else", PLAIN_CLIP)

        assert isinstance(caught.value, UnpricedError)

    def test_an_input_the_rule_cannot_price_passes_through_untouched(self) -> None:
        with pytest.raises(UnpriceableInputError, match="resolution '8K' has no price"):
            clip_estimator().estimate(ENDPOINT, {"resolution": "8K"})

    def test_a_wrong_value_in_the_data_fails_when_the_estimator_is_built(self) -> None:
        facts = seedance_facts() | {"default_resolution": "8K"}

        with pytest.raises(ModelDataError, match="toy:default_resolution names '8K'"):
            Estimator(toy_models("video", "seedance", facts))


TAKE = "https://v3.fal.media/files/zebra/take.mp4"
LINE = "https://v3.fal.media/files/zebra/line.wav"
# The lip-sync and extend samples are priced by the seconds of their inputs.
SAMPLE_LENGTHS = KnownLengths({TAKE: 5.0, LINE: 4.2})

# SAM 3D bills a unit its page leaves undefined, so every request of it asks first.
ASKS_BY_DESIGN = frozenset({"fal-ai/sam-3/3d-objects"})
SAMPLES: dict[str, tuple[Payload, float]] = {
    "bytedance/seedance-2.5/text-to-video": ({"duration": "4"}, 1.892),
    "bytedance/seedance-2.5/image-to-video": ({"duration": "10", "resolution": "1080p"}, 11.64),
    "bytedance/seedance-2.5/reference-to-video": (
        {"duration": "5", "video_urls": ["@ref:clip"]},
        9.98976,
    ),
    "google/nano-banana-2.1": ({}, 0.04),
    "google/nano-banana-2.1/edit": ({"image_urls": ["@ref:a", "@ref:b"]}, 0.044),
    "fal-ai/nano-banana-2": ({}, 0.08),
    "fal-ai/nano-banana-2/edit": ({"resolution": "2K", "image_urls": ["@ref:a"]}, 0.12),
    "fal-ai/nano-banana-pro": ({}, 0.15),
    "fal-ai/nano-banana-pro/edit": ({"resolution": "4K", "image_urls": ["@ref:a"]}, 0.30),
    "openai/gpt-image-2": ({}, 0.145),
    "openai/gpt-image-2/edit": ({"image_urls": ["@ref:a"]}, 0.413),
    "fal-ai/elevenlabs/tts/eleven-v4": ({"text": "x" * 1000}, 0.08),
    "fal-ai/elevenlabs/tts/eleven-v3": ({"text": "x" * 1000}, 0.10),
    "fal-ai/elevenlabs/tts/multilingual-v2": ({"text": "x" * 1000}, 0.10),
    "fal-ai/elevenlabs/tts/turbo-v2.5": ({"text": "x" * 1000}, 0.05),
    "fal-ai/elevenlabs/text-to-dialogue/eleven-v3": (
        {"inputs": [{"text": "x" * 500}, {"text": "y" * 500}]},
        0.10,
    ),
    "fal-ai/qwen-3-tts/text-to-speech/1.7b": ({"text": "x" * 1000, "prompt": "calm"}, 0.09),
    "fal-ai/qwen-3-tts/voice-design/1.7b": ({"text": "x" * 600, "prompt": "y" * 400}, 0.09),
    "fal-ai/qwen-3-tts/clone-voice/1.7b": ({"audio_url": "https://v3.fal.media/me.wav"}, 0.004),
    "fal-ai/minimax/voice-design": ({"prompt": "a calm voice", "preview_text": "x" * 500}, 3.015),
    "fal-ai/elevenlabs/music": ({"music_length_ms": 16000}, 0.80),
    "elevenlabs/music/v2.5": ({"music_length_ms": 90000}, 1.60),
    "fal-ai/stable-audio-25/text-to-audio": ({"prompt": "rain", "seconds_total": 30}, 0.20),
    "minimax/h3-max/text-to-video": ({}, 0.40),
    "minimax/h3-max/image-to-video": ({"duration": 10, "resolution": "1080P"}, 1.60),
    "minimax/h3-max/reference-to-video": ({"reference_image_urls": ["@ref:a"]}, 0.40),
    "minimax/h3-max/recast": ({"resolution": "768P"}, 9.0),
    "minimax/h3-max/insert-video": (
        {"video_url": TAKE, "start_time": 2, "resume_time": 3, "prompt": "a door opens"},
        0.30,
    ),
    "minimax/h3-max/extend-video": ({"video_url": TAKE, "prompt": "she walks on"}, 0.80),
    "fal-ai/sync-lipsync/v2/pro": ({"video_url": TAKE, "audio_url": LINE}, 5.0),
    "minimax/h3/text-to-video": ({}, 0.65),
    "minimax/h3/image-to-video": ({"duration": 10, "resolution": "768P"}, 0.60),
    "minimax/h3/reference-to-video": ({"reference_image_urls": ["@ref:a"] * 7}, 0.81),
    "bytedance/seedream/v5/pro/text-to-image": ({"num_images": 2}, 0.27),
    "bytedance/seedream/v5/pro/edit": ({"image_urls": ["@ref:a", "@ref:b"]}, 0.1395),
    "fal-ai/hunyuan-3d/v3.1/pro/image-to-3d": ({"enable_pbr": True, "face_count": 200000}, 0.675),
    "fal-ai/hunyuan-3d/v3.1/rapid/image-to-3d": ({"enable_pbr": True}, 0.375),
    "meshy/t2/image-to-3d": ({"enable_rigging": True}, 0.80),
    "meshy/t2.5/image-to-3d": ({"should_texture": False}, 0.20),
    "meshy/v7.1/multi-image-to-3d": ({"image_urls": ["@ref:a", "@ref:b"]}, 1.20),
    "tripo3d/p2/image-to-3d": ({"texture_quality": "detailed"}, 1.20),
    "tripo3d/h3.1/image-to-3d": ({"geometry_quality": "detailed", "quad": True}, 0.55),
    "fal-ai/trellis-2": ({"resolution": 1536}, 0.35),
    "fal-ai/sam-3/3d-objects": ({"prompt": "lamp"}, 0.02),
    "fal-ai/moge-3": ({"image_url": "@ref:a"}, 0.075),
    "fal-ai/meshy/rigging": ({"enable_animation": True}, 0.32),
    "fal-ai/kling-video/v3/pro/motion-control": (
        {"video_url": TAKE, "character_orientation": "video"},
        0.84,
    ),
    "fal-ai/kling-video/v3/standard/motion-control": (
        {"video_url": TAKE, "character_orientation": "video"},
        0.63,
    ),
    "fal-ai/kling-video/v2.6/pro/motion-control": (
        {"video_url": TAKE, "character_orientation": "video"},
        0.56,
    ),
    "fal-ai/kling-video/v2.6/standard/motion-control": (
        {"video_url": TAKE, "character_orientation": "video"},
        0.35,
    ),
    "fal-ai/kling-video/ai-avatar/v2/pro": (
        {"image_url": "@ref:a", "audio_url": LINE},
        0.483,
    ),
    "lightricks/ltx-2.5/alpha-gen": ({"video_url": TAKE}, 5.0),
    "topaz/upscale/video/precision": ({"video_url": TAKE}, 0.30),
    "fal-ai/bytedance-upscaler/upscale/video": (
        {"video_url": TAKE, "target_resolution": "4k"},
        0.144,
    ),
    "elevenlabs/sound-effects/v3": ({"text": "rain", "duration_seconds": 10}, 0.02),
    "fal-ai/elevenlabs/sound-effects/v2": ({"text": "rain"}, 0.044),
    "mirelo-ai/sfx2.0/video-to-audio": ({"video_url": TAKE}, 0.30),
    "fal-ai/sam-audio/separate": ({"audio_url": LINE, "prompt": "piano"}, 0.05),
    "fal-ai/demucs": ({"audio_url": LINE}, 0.00294),
}


def check_days(shipped: Models, endpoint: str) -> list[date]:
    """The days the rows of the endpoint's model were checked: each row ages from its own day."""
    return [fact.verified_on for fact in shipped.model_for(endpoint).facts.values()]


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


@pytest.fixture(scope="module")
def shipped_estimator(shipped: Models) -> Estimator:
    return Estimator(shipped, on(TODAY), SAMPLE_LENGTHS)


class TestShippedData:
    def test_every_endpoint_of_the_file_has_a_sample_and_no_sample_is_extra(
        self, shipped: Models
    ) -> None:
        assert set(SAMPLES) == set(shipped.endpoints())

    @pytest.mark.parametrize("endpoint", sorted(SAMPLES))
    def test_each_endpoint_is_priced_by_its_own_model(
        self, shipped: Models, shipped_estimator: Estimator, endpoint: str
    ) -> None:
        payload, expected = SAMPLES[endpoint]

        estimate = shipped_estimator.estimate(endpoint, payload)

        assert estimate.model == shipped.model_for(endpoint).id
        assert estimate.expected_usd == pytest.approx(expected)
        assert estimate.worst_case_usd == pytest.approx(round(expected * 1.05, 6))

    @pytest.mark.parametrize("endpoint", sorted(set(SAMPLES) - ASKS_BY_DESIGN))
    def test_a_priced_sample_shows_its_working_and_asks_nothing(
        self, shipped_estimator: Estimator, endpoint: str
    ) -> None:
        estimate = shipped_estimator.estimate(endpoint, SAMPLES[endpoint][0])

        assert estimate.lines != ()
        assert estimate.facts != ()
        assert estimate.asks == ()

    @pytest.mark.parametrize("endpoint", sorted(ASKS_BY_DESIGN))
    def test_an_endpoint_whose_unit_is_unstated_shows_its_working_and_asks(
        self, shipped_estimator: Estimator, endpoint: str
    ) -> None:
        estimate = shipped_estimator.estimate(endpoint, SAMPLES[endpoint][0])

        assert estimate.lines != ()
        assert len(estimate.asks) == 1

    @pytest.mark.parametrize("endpoint", sorted(SAMPLES))
    def test_every_row_is_good_on_the_day_it_was_checked_and_for_ninety_days(
        self, shipped: Models, endpoint: str
    ) -> None:
        last_good_day = min(check_days(shipped, endpoint)) + timedelta(days=STALE_AFTER_DAYS)

        estimator = Estimator(shipped, on(last_good_day), SAMPLE_LENGTHS)

        estimate = estimator.estimate(endpoint, SAMPLES[endpoint][0])

        assert estimate.stale == ()

    @pytest.mark.parametrize("endpoint", sorted(SAMPLES))
    def test_every_row_read_is_old_a_day_later(self, shipped: Models, endpoint: str) -> None:
        first_old_day = max(check_days(shipped, endpoint)) + timedelta(days=STALE_AFTER_DAYS + 1)

        estimator = Estimator(shipped, on(first_old_day), SAMPLE_LENGTHS)

        estimate = estimator.estimate(endpoint, SAMPLES[endpoint][0])

        assert stale_ids(estimate) == [fact.id for fact in estimate.facts]
