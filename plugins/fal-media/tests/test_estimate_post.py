"""The post-production price rules: by input second, output second, sound block and upscale."""

from __future__ import annotations

from typing import ClassVar

import pytest
from fal_price_docs import Measured, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_post import (
    AudioBlocksRule,
    PerInputSecondRule,
    PerOutputSecondRule,
    UpscalerRule,
)
from falkit.models import ModelDataError

VIDEO = "https://v3.fal.media/files/zebra/clip.mp4"
SOUND = "https://v3.fal.media/files/zebra/song.wav"


class TestPerInputSecond:
    FACTS: ClassVar[dict[str, object]] = {
        "input_field": "video_url",
        "usd_per_second.1080p": 0.1,
        "usd_per_second.1440p": 0.25,
        "usd_per_second.2160p": 1.0,
    }

    def rule(self, known: dict[str, object], **changes: object) -> PerInputSecondRule:
        model = toy_model("video", "per_input_second", self.FACTS | changes)
        return PerInputSecondRule(model, Measured(known))

    def test_the_dearest_tier_prices_the_seconds_of_the_input(self) -> None:
        quote = self.rule({VIDEO: 5}).quote({"video_url": VIDEO})

        assert quote.expected_usd == pytest.approx(5.0)
        assert "2160p" in quote.lines[1]

    def test_the_dearest_tier_is_found_whatever_the_order_of_the_rows(self) -> None:
        model = toy_model(
            "video",
            "per_input_second",
            {"input_field": "video_url", "usd_per_second.b": 3, "usd_per_second.a": 1},
        )

        quote = PerInputSecondRule(model, Measured({VIDEO: 2})).quote({"video_url": VIDEO})

        assert quote.expected_usd == pytest.approx(6.0)

    def test_the_field_that_holds_the_input_comes_from_the_data(self) -> None:
        rule = self.rule({SOUND: 4}, input_field="audio_url")

        assert rule.quote({"audio_url": SOUND}).expected_usd == pytest.approx(4.0)
        with pytest.raises(UnpriceableInputError, match=r"no audio_url"):
            rule.quote({"video_url": VIDEO})

    def test_an_input_of_unknown_length_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"not known beforehand"):
            self.rule({}).quote({"video_url": VIDEO})

    @pytest.mark.parametrize("junk", [0, -1, "5", None])
    def test_a_length_that_is_no_positive_number_cannot_be_priced(self, junk: object) -> None:
        with pytest.raises(UnpriceableInputError, match=r"not known beforehand"):
            self.rule({VIDEO: junk}).quote({"video_url": VIDEO})

    def test_a_model_with_no_rate_is_refused_when_the_rule_is_built(self) -> None:
        model = toy_model("video", "per_input_second", {"input_field": "video_url"})

        with pytest.raises(ModelDataError, match=r"no usd_per_second"):
            PerInputSecondRule(model)


class TestPerOutputSecond:
    SOUND_FX: ClassVar[dict[str, object]] = {
        "usd_per_second": 0.002,
        "seconds_field": "duration_seconds",
        "min_seconds": 0.5,
        "max_seconds": 30,
    }
    SAMPLED: ClassVar[dict[str, object]] = {
        "usd_per_second": 0.015,
        "seconds_field": "duration",
        "min_seconds": 1,
        "max_seconds": 600,
        "default_seconds": 10,
        "samples_field": "num_samples",
        "default_samples": 2,
        "max_samples": 4,
    }

    @staticmethod
    def rule(facts: dict[str, object]) -> PerOutputSecondRule:
        return PerOutputSecondRule(toy_model("sound", "per_output_second", facts))

    def test_the_requested_seconds_are_priced(self) -> None:
        assert self.rule(self.SOUND_FX).quote({"duration_seconds": 12}).expected_usd == (
            pytest.approx(0.024)
        )

    def test_a_request_with_no_length_counts_at_the_longest_when_no_default_is_stated(self) -> None:
        assert self.rule(self.SOUND_FX).quote({}).expected_usd == pytest.approx(0.06)
        assert self.rule(self.SOUND_FX).quote({"duration_seconds": None}).expected_usd == (
            pytest.approx(0.06)
        )

    def test_a_request_with_no_length_counts_at_the_default_when_one_is_stated(self) -> None:
        assert self.rule(self.SAMPLED).quote({"num_samples": 1}).expected_usd == pytest.approx(0.15)

    @pytest.mark.parametrize("seconds", [0.49, 30.01])
    def test_a_length_outside_the_window_is_refused(self, seconds: float) -> None:
        with pytest.raises(UnpriceableInputError, match=r"takes 0.5 to 30 s"):
            self.rule(self.SOUND_FX).quote({"duration_seconds": seconds})

    @pytest.mark.parametrize("seconds", [0.5, 30])
    def test_the_ends_of_the_window_are_priced(self, seconds: float) -> None:
        assert self.rule(self.SOUND_FX).quote({"duration_seconds": seconds}).expected_usd > 0

    @pytest.mark.parametrize("junk", ["ten", True, float("inf"), -1])
    def test_a_length_that_is_no_number_is_refused(self, junk: object) -> None:
        with pytest.raises(UnpriceableInputError, match=r"must be a number"):
            self.rule(self.SOUND_FX).quote({"duration_seconds": junk})

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            ({}, 0.30),
            ({"num_samples": 1}, 0.15),
            ({"num_samples": 4, "duration": 600}, 36.0),
            ({"num_samples": "3", "duration": 20}, 0.9),
        ],
    )
    def test_each_sample_is_billed_for_its_seconds(
        self, fields: dict[str, object], expected: float
    ) -> None:
        assert self.rule(self.SAMPLED).quote(fields).expected_usd == pytest.approx(expected)

    def test_more_samples_than_the_endpoint_takes_are_refused(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"num_samples is 5.*at most 4"):
            self.rule(self.SAMPLED).quote({"num_samples": 5})

    def test_a_model_with_samples_needs_its_default_and_its_most(self) -> None:
        facts = {k: v for k, v in self.SAMPLED.items() if k != "max_samples"}

        with pytest.raises(ModelDataError, match=r"default_samples and max_samples"):
            self.rule(facts)

    def test_a_window_that_ends_before_it_starts_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match=r"ends before it starts"):
            self.rule(self.SOUND_FX | {"min_seconds": 40})


class TestAudioBlocks:
    FACTS: ClassVar[dict[str, object]] = {
        "input_field": "audio_url",
        "block_seconds": 30,
        "usd_per_block": 0.05,
        "usd_per_extra_candidate_block": 0.025,
        "candidates_field": "reranking_candidates",
    }

    def rule(self, seconds: object) -> AudioBlocksRule:
        model = toy_model("sound", "audio_blocks", self.FACTS)
        return AudioBlocksRule(model, Measured({SOUND: seconds}))

    @pytest.mark.parametrize(
        ("seconds", "blocks"), [(1, 1), (29.9, 1), (30, 1), (30.01, 2), (60, 2), (61, 3)]
    )
    def test_a_started_block_is_billed_whole(self, seconds: float, blocks: int) -> None:
        quote = self.rule(seconds).quote({"audio_url": SOUND, "prompt": "piano"})

        assert quote.expected_usd == pytest.approx(blocks * 0.05)

    @pytest.mark.parametrize(("candidates", "per_block"), [(None, 0.05), (1, 0.05), (3, 0.10)])
    def test_each_candidate_after_the_first_adds_its_price_to_each_block(
        self, candidates: int | None, per_block: float
    ) -> None:
        quote = self.rule(45).quote({"audio_url": SOUND, "reranking_candidates": candidates})

        assert quote.expected_usd == pytest.approx(2 * per_block)

    def test_a_sound_of_unknown_length_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"not known beforehand"):
            self.rule(None).quote({"audio_url": SOUND})


class TestUpscaler:
    FACTS: ClassVar[dict[str, object]] = {
        "input_field": "video_url",
        "usd_per_second.1080p": 0.01,
        "usd_per_second.2k": 0.02,
        "usd_per_second.4k": 0.04,
        "default_resolution": "1080p",
        "default_fps": 30,
        "fps_factor_above_30": 2,
        "fps_factor_above_60": 4,
        "pro_factor": 10,
        "scale_ratio_resolution": "4k",
    }

    def quote(self, fields: dict[str, object], seconds: float = 10, **changes: object) -> float:
        model = toy_model("video", "video_upscaler", self.FACTS | changes)
        rule = UpscalerRule(model, Measured({VIDEO: seconds}))
        return rule.quote({"video_url": VIDEO, **fields}).expected_usd

    def test_a_request_with_only_a_video_is_priced_at_the_default_size_and_rate_of_30_fps(
        self,
    ) -> None:
        assert self.quote({}) == pytest.approx(0.1)

    @pytest.mark.parametrize(("resolution", "rate"), [("1080p", 0.01), ("2k", 0.02), ("4k", 0.04)])
    def test_the_target_size_sets_the_rate(self, resolution: str, rate: float) -> None:
        assert self.quote({"target_resolution": resolution}) == pytest.approx(10 * rate)

    @pytest.mark.parametrize(
        ("fps", "factor"), [(24, 1), (30, 1), (30.5, 2), (60, 2), (60.5, 4), (120, 4)]
    )
    def test_the_frame_rate_steps_the_price_up_above_30_and_above_60(
        self, fps: float, factor: int
    ) -> None:
        assert self.quote({"target_fps": fps}) == pytest.approx(0.1 * factor)

    def test_the_pro_tier_costs_ten_times_as_much(self) -> None:
        assert self.quote({"enhancement_tier": "pro"}) == pytest.approx(1.0)
        assert self.quote({"enhancement_tier": "fast"}) == pytest.approx(0.1)
        assert self.quote({"enhancement_tier": "pro", "target_fps": 60}) == pytest.approx(2.0)

    def test_a_scale_ratio_counts_at_the_top_size_whatever_the_target_says(self) -> None:
        assert self.quote({"scale_ratio": 2, "target_resolution": "1080p"}) == pytest.approx(0.4)

    def test_a_size_with_no_rate_is_refused(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"'8k' has no price"):
            self.quote({"target_resolution": "8k"})

    def test_the_seconds_of_the_video_are_measured(self) -> None:
        assert self.quote({}, seconds=2.5) == pytest.approx(0.025)
        with pytest.raises(UnpriceableInputError, match=r"not known beforehand"):
            UpscalerRule(toy_model("video", "video_upscaler", self.FACTS)).quote(
                {"video_url": VIDEO}
            )

    def test_a_default_size_with_no_rate_is_refused_when_the_rule_is_built(self) -> None:
        with pytest.raises(ModelDataError, match=r"names '8k', which has no rate"):
            self.quote({}, scale_ratio_resolution="8k")
