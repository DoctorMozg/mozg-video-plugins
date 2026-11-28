"""The bundled price of a model in the unit fal quotes it in. The Seedance frame sizes are UNTESTED:
the model page lists none, so the 16:9 ones that the video tests document stand in.
"""

from __future__ import annotations

import pytest
from fal_live_docs import model_of
from falkit.estimate_core import usd
from falkit.models import PRICINGS, Model, Models
from falkit.price_bundled import ADAPTERS, SEEDANCE_FRAMES, bundled_rate
from falkit.price_units import CHARACTERS, IMAGE, MINUTE, TOKENS, NotComparableError, Rate

SHIPPED = Models.load().models
NOT_SINGLE = ["gpt-image-2", "gpt-image-2-edit"]
# Priced by area, by billed options, or by a tier or length the request does not state.
NOT_COMPARED = [
    "seedream-v5-pro",
    "seedream-v5-pro-edit",
    "hunyuan-3d-v3.1-pro",
    "hunyuan-3d-v3.1-rapid",
    "meshy-t2",
    "meshy-t2.5",
    "meshy-v7.1-multi",
    "meshy-rigging",
    "tripo-p2",
    "tripo-h3.1",
    "trellis-2",
    "sam-3-3d-objects",
    "moge-3",
    "kling-v3-pro-motion-control",
    "kling-v3-standard-motion-control",
    "kling-v2.6-pro-motion-control",
    "kling-v2.6-standard-motion-control",
    "kling-ai-avatar-v2-pro",
    "ltx-2.5-alpha-gen",
    "topaz-upscale-video-precision",
    "bytedance-video-upscaler",
    "elevenlabs-sound-effects-v3",
    "elevenlabs-sound-effects-v2",
    "mirelo-sfx-2.0",
    "sam-audio-separate",
    "demucs",
]
UNCOMPARED_RULES = [
    "image_area",
    "hunyuan_3d",
    "meshy_mesh",
    "meshy_rigging",
    "tripo_mesh",
    "trellis_mesh",
    "per_unit",
    "motion_control",
    "per_input_second",
    "per_output_second",
    "audio_blocks",
    "video_upscaler",
]
SINGLE = [name for name in SHIPPED if name not in NOT_SINGLE + NOT_COMPARED]
EVERY_PRICE = [(name, unit) for name in SINGLE for unit in ADAPTERS[SHIPPED[name].pricing]]
# What the model page states per 1000 tokens, as of 2026-10-24 (llms.txt of Seedance 2.5).
PAGE_TOKEN_USD = {"480p": 0.0214, "720p": 0.0214, "1080p": 0.0234}


def thousand_tokens_per_second(resolution: str) -> float:
    width, height = SEEDANCE_FRAMES[resolution]
    return width * height * 24 / 1024 / 1000


@pytest.fixture(scope="module")
def seedance() -> Model:
    return SHIPPED["seedance-2.5"]


class TestSeedanceByTokens:
    def test_the_default_resolution_is_priced_per_1000_tokens(self, seedance: Model) -> None:
        found = bundled_rate(seedance, TOKENS)

        assert found.rate.per == TOKENS
        assert found.rate.usd == pytest.approx(0.473 / 21.6)
        assert found.fact.id == "seedance-2.5:usd_per_second.720p"

    def test_the_working_is_shown_beside_the_figure(self, seedance: Model) -> None:
        found = bundled_rate(seedance, TOKENS)

        assert found.how == "$0.473 per second at 720p, as 1280x720 frames"

    @pytest.mark.parametrize("resolution", ["480p", "720p", "1080p"])
    def test_the_rows_an_estimate_read_choose_the_resolution(
        self, seedance: Model, resolution: str
    ) -> None:
        row = seedance.facts[f"usd_per_second.{resolution}"]

        found = bundled_rate(seedance, TOKENS, [seedance.facts["default_resolution"], row])

        assert found.fact is row
        assert found.rate.usd == pytest.approx(
            row.number() / thousand_tokens_per_second(resolution)
        )
        assert found.how.startswith(f"{usd(row.number())} per second at {resolution}, ")

    @pytest.mark.parametrize("resolution", ["480p", "720p", "1080p"])
    def test_the_implied_rate_sits_a_little_over_the_one_the_page_states(
        self, seedance: Model, resolution: str
    ) -> None:
        row = seedance.facts[f"usd_per_second.{resolution}"]

        implied = bundled_rate(seedance, TOKENS, [row]).rate.usd

        assert PAGE_TOKEN_USD[resolution] < implied < PAGE_TOKEN_USD[resolution] * 1.03

    def test_rows_that_are_no_rate_do_not_change_the_default(self, seedance: Model) -> None:
        found = bundled_rate(seedance, TOKENS, [seedance.facts["draft_resolution"]])

        assert found.fact.id == "seedance-2.5:usd_per_second.720p"

    def test_a_resolution_with_no_known_frame_cannot_be_compared(self) -> None:
        model = model_of("seedance", {"usd_per_second.2k": 1.0, "default_resolution": "2k"})

        with pytest.raises(NotComparableError, match=r"no frame size is known for .*'2k'"):
            bundled_rate(model, TOKENS)

    def test_a_default_resolution_with_no_rate_cannot_be_compared(self) -> None:
        model = model_of("seedance", {"usd_per_second.720p": 0.5, "default_resolution": "480p"})

        with pytest.raises(NotComparableError, match=r"no frame size is known for .*'480p'"):
            bundled_rate(model, TOKENS)


class TestSeedanceBySecond:
    def test_the_default_resolution_is_priced_per_minute_from_its_ceiling_per_second(
        self, seedance: Model
    ) -> None:
        found = bundled_rate(seedance, MINUTE)

        assert found.rate.per == MINUTE
        assert found.rate.usd == pytest.approx(0.473 * 60)
        assert found.fact.id == "seedance-2.5:usd_per_second.720p"

    def test_the_working_is_the_ceiling_the_data_holds(self, seedance: Model) -> None:
        assert bundled_rate(seedance, MINUTE).how == "$0.473 per second at 720p"

    @pytest.mark.parametrize("resolution", ["480p", "720p", "1080p"])
    def test_the_rows_an_estimate_read_choose_the_resolution(
        self, seedance: Model, resolution: str
    ) -> None:
        row = seedance.facts[f"usd_per_second.{resolution}"]

        found = bundled_rate(seedance, MINUTE, [seedance.facts["default_resolution"], row])

        assert found.fact is row
        assert found.rate.usd == pytest.approx(row.number() * 60)
        assert found.how == f"{usd(row.number())} per second at {resolution}"

    def test_when_several_rates_were_read_the_first_in_the_data_decides(
        self, seedance: Model
    ) -> None:
        rows = [seedance.facts["usd_per_second.1080p"], seedance.facts["usd_per_second.480p"]]

        found = bundled_rate(seedance, MINUTE, rows)

        assert found.fact.id == "seedance-2.5:usd_per_second.480p"

    def test_rows_that_are_no_rate_do_not_change_the_default(self, seedance: Model) -> None:
        found = bundled_rate(seedance, MINUTE, [seedance.facts["draft_resolution"]])

        assert found.fact.id == "seedance-2.5:usd_per_second.720p"

    def test_a_resolution_with_no_known_frame_still_has_a_price_per_second(self) -> None:
        model = model_of("seedance", {"usd_per_second.2k": 1.0, "default_resolution": "2k"})

        assert bundled_rate(model, MINUTE).rate == Rate(MINUTE, 60.0)

    def test_a_default_resolution_with_no_rate_cannot_be_compared(self) -> None:
        model = model_of("seedance", {"usd_per_second.720p": 0.5, "default_resolution": "480p"})

        with pytest.raises(NotComparableError, match=r"no rate is known for .*'480p'"):
            bundled_rate(model, MINUTE)


@pytest.fixture(scope="module")
def h3() -> Model:
    return SHIPPED["h3-max"]


class TestH3BySecond:
    def test_the_default_resolution_is_priced_per_minute_from_its_rate_per_second(
        self, h3: Model
    ) -> None:
        found = bundled_rate(h3, MINUTE)

        assert found.rate.per == MINUTE
        assert found.rate.usd == pytest.approx(0.08 * 60)
        assert found.fact.id == "h3-max:usd_per_second.768P"
        assert found.how == "$0.08 per second at 768P"

    @pytest.mark.parametrize(("resolution", "per_second"), [("480P", 0.05), ("1080P", 0.16)])
    def test_the_rows_an_estimate_read_choose_the_resolution(
        self, h3: Model, resolution: str, per_second: float
    ) -> None:
        row = h3.facts[f"usd_per_second.{resolution}"]

        found = bundled_rate(h3, MINUTE, [h3.facts["default_resolution"], row])

        assert found.fact is row
        assert found.rate.usd == pytest.approx(per_second * 60)

    def test_fal_quoting_by_token_cannot_be_compared(self, h3: Model) -> None:
        with pytest.raises(NotComparableError, match=r"the bundled rule counts per minute"):
            bundled_rate(h3, TOKENS)

    def test_a_default_resolution_with_no_rate_cannot_be_compared(self) -> None:
        model = model_of("h3", {"usd_per_second.768P": 0.08, "default_resolution": "480P"})

        with pytest.raises(NotComparableError, match=r"no rate is known for .*'480P'"):
            bundled_rate(model, MINUTE)


@pytest.fixture(scope="module")
def recast() -> Model:
    return SHIPPED["h3-max-recast"]


class TestRecastBySecond:
    def test_the_default_resolution_is_priced_per_minute_from_its_rate_per_second(
        self, recast: Model
    ) -> None:
        found = bundled_rate(recast, MINUTE)

        assert found.rate.per == MINUTE
        assert found.rate.usd == pytest.approx(0.45 * 60)
        assert found.fact.id == "h3-max-recast:usd_per_second.1080P"
        assert found.how == "$0.45 per second at 1080P"

    def test_the_row_an_estimate_read_chooses_the_resolution(self, recast: Model) -> None:
        row = recast.facts["usd_per_second.768P"]

        found = bundled_rate(recast, MINUTE, [recast.facts["default_resolution"], row])

        assert found.fact is row
        assert found.rate.usd == pytest.approx(0.30 * 60)


class TestTheOtherRules:
    def test_music_is_priced_per_minute(self) -> None:
        found = bundled_rate(SHIPPED["music-v1"], MINUTE)

        assert found.rate == Rate(MINUTE, 0.8)
        assert found.fact.id == "music-v1:usd_per_minute"
        assert found.how == ""

    def test_speech_is_priced_per_1000_characters(self) -> None:
        found = bundled_rate(SHIPPED["eleven-v3"], CHARACTERS)

        assert found.rate == Rate(CHARACTERS, 0.1)
        assert found.fact.id == "eleven-v3:usd_per_1000_chars"

    def test_a_voice_clone_is_priced_per_minute_of_reference_audio(self) -> None:
        found = bundled_rate(SHIPPED["qwen-3-tts-clone-voice"], MINUTE)

        assert found.rate == Rate(MINUTE, 0.0008)
        assert found.fact.id == "qwen-3-tts-clone-voice:usd_per_minute"

    @pytest.mark.parametrize(
        ("name", "price"),
        [("nano-banana-2.1", 0.04), ("nano-banana-2", 0.08), ("nano-banana-pro", 0.15)],
    )
    def test_an_image_is_priced_at_its_default_tier(self, name: str, price: float) -> None:
        found = bundled_rate(SHIPPED[name], IMAGE)

        assert found.rate == Rate(IMAGE, price)
        assert found.fact.id == f"{name}:usd_per_image"
        assert found.how == "the 1K tier"

    def test_a_default_tier_that_has_no_price_cannot_be_compared(self) -> None:
        model = model_of("image_tiers", {"usd_per_image": {"1K": 0.1}, "default_resolution": "8K"})

        with pytest.raises(NotComparableError, match=r"default tier '8K' has no price"):
            bundled_rate(model, IMAGE)

    @pytest.mark.parametrize("name", NOT_SINGLE)
    @pytest.mark.parametrize("unit", [IMAGE, MINUTE, TOKENS])
    def test_a_price_by_size_and_quality_has_no_single_price(self, name: str, unit: str) -> None:
        with pytest.raises(NotComparableError, match=r"image_table price rule has no single price"):
            bundled_rate(SHIPPED[name], unit)


class TestPricesWithNoSingleFigure:
    @pytest.mark.parametrize("name", NOT_COMPARED)
    def test_a_price_by_area_or_option_has_no_single_price(self, name: str) -> None:
        with pytest.raises(NotComparableError, match=r"price rule has no single price"):
            bundled_rate(SHIPPED[name], IMAGE)


class TestAUnitTheRuleDoesNotCount:
    @pytest.mark.parametrize(
        ("name", "unit", "counted"),
        [
            ("seedance-2.5", IMAGE, "1000 tokens or per minute"),
            ("seedance-2.5", CHARACTERS, "1000 tokens or per minute"),
            ("music-v1", CHARACTERS, "minute"),
            ("eleven-v3", MINUTE, "1000 characters"),
            ("nano-banana-2", TOKENS, "image"),
        ],
    )
    def test_the_message_names_the_unit_of_fal_and_every_unit_of_the_rule(
        self, name: str, unit: str, counted: str
    ) -> None:
        message = f"fal quotes per {unit} and the bundled rule counts per {counted}"

        with pytest.raises(NotComparableError) as raised:
            bundled_rate(SHIPPED[name], unit)

        assert str(raised.value) == message


class TestEveryRuleIsDecided:
    def test_a_rule_is_adapted_or_left_out_on_purpose(self) -> None:
        assert set(PRICINGS) == {*ADAPTERS, "image_table", *UNCOMPARED_RULES}

    @pytest.mark.parametrize(("name", "unit"), EVERY_PRICE)
    def test_every_shipped_model_but_the_tables_has_a_price_in_each_of_its_units(
        self, name: str, unit: str
    ) -> None:
        found = bundled_rate(SHIPPED[name], unit)

        assert found.rate.usd > 0
        assert found.fact.id.startswith(f"{name}:")

    @pytest.mark.parametrize(("name", "unit"), EVERY_PRICE)
    def test_a_price_is_filed_under_the_unit_it_is_in(self, name: str, unit: str) -> None:
        assert bundled_rate(SHIPPED[name], unit).rate.per == unit
