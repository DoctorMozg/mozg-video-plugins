"""Settlement: what a call costs by the files it made, and when the worst case has to stay."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date

import pytest
from fal_fetch_docs import CLIP_PROBE, SOUND_PROBE, STILL_PROBE, a_probe, log_messages
from fal_model_docs import DAY, Doc, document, fact_entry, model_entry
from fal_price_docs import (
    chars_facts,
    extend_facts,
    h3_facts,
    h3_plain_facts,
    insert_facts,
    lipsync_facts,
    minute_facts,
    recast_facts,
    request_facts,
    seedance_facts,
    table_facts,
)
from falkit.estimate import Estimator
from falkit.fetch_probe import Probe
from falkit.models import PRICINGS, Models
from falkit.settle import (
    ASKED_LENGTH_PRICINGS,
    BUILDERS,
    COUNTED_PRICINGS,
    Settlement,
    Settler,
)

CLIPS = "toy/clips/text-to-video"
STILLS = "toy/clips/image-to-video"
REFERENCES = "toy/clips/reference-to-video"
H3_ENDPOINTS = (
    "toy/reels/text-to-video",
    "toy/reels/image-to-video",
    "toy/reels/reference-to-video",
)
PLAIN_H3 = "toy/plain/text-to-video"
RECAST = "toy/recast"
TIERS = "toy/tiers"
TIERS_EDIT = "toy/tiers/edit"
PRO = "toy/pro"
TABLE = "toy/table"
RECTANGLES = "toy/rectangles"
VOICE = "toy/voice"
TUNE = "toy/tune"
BED = "toy/bed"
LIPS = "toy/lips"
INSERT = "toy/insert"
EXTEND = "toy/extend"


def facts_of(values: Mapping[str, object]) -> Doc:
    return {name: fact_entry(value=value) for name, value in values.items()}


def rectangle_facts() -> dict[str, object]:
    """A table where a wide picture and a tall one of the same size cost different sums."""
    return {
        "usd_per_image": {
            "100x200": {"low": 0.1, "medium": 0.2, "high": 0.3},
            "200x100": {"low": 0.2, "medium": 0.3, "high": 0.5},
        },
        "image_size_presets": {"tall": "100x200", "wide": "200x100"},
        "default_image_size": "tall",
        "default_quality": "high",
    }


def toy_set() -> Models:
    """Toy models with round prices: 0.2, 0.5 and 1.0 a second; tiers of 0.05 to 0.3."""
    tiers = {
        "usd_per_image": {"0.5K": 0.05, "1K": 0.1, "2K": 0.15, "4K": 0.3},
        "default_resolution": "1K",
    }
    pro = {"usd_per_image": {"1K": 0.2, "4K": 0.6}, "default_resolution": "1K"}
    entries: dict[str, tuple[str, str, list[str], Mapping[str, object]]] = {
        "clips": ("video", "seedance", [CLIPS, STILLS, REFERENCES], seedance_facts()),
        "reels": ("video", "h3", list(H3_ENDPOINTS), h3_facts()),
        "plain": ("video", "h3", [PLAIN_H3], h3_plain_facts()),
        "recasts": ("video", "recast", [RECAST], recast_facts()),
        "tiers": ("image", "image_tiers", [TIERS, TIERS_EDIT], tiers),
        "pro": ("image", "image_tiers", [PRO], pro),
        "table": ("image", "image_table", [TABLE], table_facts()),
        "rectangles": ("image", "image_table", [RECTANGLES], rectangle_facts()),
        "voice": ("speech", "per_1000_chars", [VOICE], chars_facts()),
        "tune": ("music", "per_minute", [TUNE], minute_facts()),
        "bed": ("music", "per_request", [BED], request_facts()),
        "lips": ("video", "lipsync", [LIPS], lipsync_facts()),
        "inserts": ("video", "h3_insert", [INSERT], insert_facts()),
        "extends": ("video", "h3_extend", [EXTEND], extend_facts()),
    }
    models = {
        name: model_entry(
            kind=kind,
            pricing=pricing,
            endpoints={endpoint: {"sync_ok": False} for endpoint in endpoints},
            facts=facts_of(facts),
        )
        for name, (kind, pricing, endpoints, facts) in entries.items()
    }
    return Models.parse(document(models=models))


def video_facts(rates: Mapping[str, float]) -> dict[str, object]:
    """Seedance facts for tiers named as given, for example {"720p": 0.5}."""
    first = next(iter(rates))
    return {
        **{f"usd_per_second.{tier}": rate for tier, rate in rates.items()},
        "default_resolution": first,
        "draft_resolution": first,
        "video_reference_factor": 0.5,
        "video_reference_seconds": 30,
        "auto_duration_seconds": 30,
    }


def lone_settler(kind: str, pricing: str, facts: Mapping[str, object]) -> Settler:
    """A settler that knows one model, priced at the endpoint `toy/odd`."""
    odd = document(
        models={
            "odd": model_entry(
                kind=kind,
                pricing=pricing,
                endpoints={"toy/odd": {"sync_ok": False}},
                facts=facts_of(facts),
            )
        }
    )
    return Settler(Models.parse(odd), today=lambda: DAY)


def clip(seconds: float = 5.0, width: int = 1280, height: int = 720) -> Probe:
    return a_probe(CLIP_PROBE, duration_s=seconds, width=width, height=height)


def still(width: int = 1024, height: int = 1024) -> Probe:
    return a_probe(STILL_PROBE, width=width, height=height)


def sound(seconds: float = 30.0) -> Probe:
    return a_probe(SOUND_PROBE, duration_s=seconds)


@pytest.fixture
def settler() -> Settler:
    return Settler(toy_set(), today=lambda: DAY)


def price(settler: Settler, endpoint: str, *probes: Probe, reserved: float = 0.0) -> float | None:
    return settler.settle(endpoint, list(probes), reserved).usd


class TestAVideo:
    @pytest.mark.parametrize(
        ("seconds", "width", "height", "expected"),
        [
            (5.0, 1280, 720, 2.5),
            (5.04, 1280, 720, 2.5),
            (4.96, 1280, 720, 2.5),
            (4.49, 1280, 720, 2.0),
            (4.5, 1280, 720, 2.5),
            (0.3, 1280, 720, 0.5),
            (10.0, 854, 480, 2.0),
            (10.0, 1920, 1080, 10.0),
            (10.0, 720, 1280, 5.0),
            (10.0, 1080, 1920, 10.0),
            (10.0, 960, 960, 5.0),
            (10.0, 1680, 720, 5.0),
            (10.0, 128, 72, 2.0),
            (10.0, 4096, 2160, 10.0),
        ],
    )
    def test_whole_seconds_times_the_rate_of_the_nearest_tier(
        self, settler: Settler, seconds: float, width: int, height: int, expected: float
    ) -> None:
        assert price(settler, CLIPS, clip(seconds, width, height)) == expected

    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [
            (800, 767, 2.0),
            (800, 768, 5.0),
            (800, 769, 5.0),
            (1200, 1151, 5.0),
            (1200, 1152, 10.0),
            (1200, 1153, 10.0),
        ],
    )
    def test_halfway_between_two_tiers_the_larger_one_is_taken(
        self, settler: Settler, width: int, height: int, expected: float
    ) -> None:
        assert price(settler, CLIPS, clip(10.0, width, height)) == expected

    @pytest.mark.parametrize(
        ("lower", "upper", "width"), [(140, 180, 700), (180, 340, 1700), (140, 360, 1400)]
    )
    def test_a_tie_stays_a_tie_where_float_rounding_would_tip_it(
        self, lower: int, upper: int, width: int
    ) -> None:
        odd = lone_settler("video", "seedance", video_facts({f"{lower}p": 0.4, f"{upper}p": 0.5}))

        assert odd.settle("toy/odd", [clip(10.0, width, 64)], 9.0).usd == 5.0

    @pytest.mark.parametrize("endpoint", [CLIPS, STILLS])
    def test_every_endpoint_without_hidden_inputs_is_priced(
        self, settler: Settler, endpoint: str
    ) -> None:
        assert price(settler, endpoint, clip()) == 2.5

    def test_the_working_is_in_the_explanation(self, settler: Settler) -> None:
        settlement = settler.settle(CLIPS, [clip()], 1000.0)

        assert settlement == Settlement(
            2.5, "estimated from the files: 5 s x $0.50 per second (720p) = $2.50"
        )

    def test_the_reservation_does_not_change_a_video_price(self, settler: Settler) -> None:
        assert price(settler, CLIPS, clip(), reserved=0.0) == 2.5
        assert price(settler, CLIPS, clip(), reserved=9999.0) == 2.5

    def test_reference_videos_cannot_be_seen_so_the_worst_case_stays(
        self, settler: Settler
    ) -> None:
        assert settler.settle(REFERENCES, [clip()], 1000.0) == Settlement(
            None,
            "the worst case stays: this endpoint can take reference videos, which change "
            "the price and do not show in the finished file",
        )

    @pytest.mark.parametrize(
        ("probes", "why"),
        [
            ([clip(), clip()], "expected one video file for this call, found 2"),
            ([sound()], "the file shows no picture size"),
            ([a_probe(CLIP_PROBE, duration_s=None)], "the file shows no length"),
            ([a_probe(CLIP_PROBE, duration_s=0.0)], "the file shows no length"),
            ([a_probe(CLIP_PROBE, duration_s=-1.0)], "the file shows no length"),
            ([a_probe(CLIP_PROBE, width=None)], "the file shows no picture size"),
            ([a_probe(CLIP_PROBE, height=None)], "the file shows no picture size"),
            ([a_probe(CLIP_PROBE, width=0)], "the file shows no picture size"),
            ([a_probe(CLIP_PROBE, height=0)], "the file shows no picture size"),
            ([a_probe(CLIP_PROBE, has_video=False)], "the file shows no picture size"),
        ],
    )
    def test_a_file_that_does_not_show_what_is_needed_leaves_the_worst_case(
        self, settler: Settler, probes: list[Probe], why: str
    ) -> None:
        assert settler.settle(CLIPS, probes, 1000.0) == Settlement(
            None, f"the worst case stays: {why}"
        )

    def test_an_estimate_above_the_reservation_is_still_recorded_and_warned_about(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.settle")

        assert price(settler, CLIPS, clip(), reserved=1.0) == 2.5
        assert log_messages(caplog) == [
            "toy/clips/text-to-video: the files price at $2.50, above the reservation of $1.00"
        ]

    def test_an_estimate_equal_to_the_reservation_is_no_warning(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.settle")

        price(settler, CLIPS, clip(), reserved=2.5)

        assert caplog.records == []


class TestAnImage:
    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [
            (1024, 1024, 0.1),
            (1376, 768, 0.1),
            (2048, 2048, 0.15),
            (2752, 1536, 0.15),
            (4096, 4096, 0.3),
            (5504, 3072, 0.3),
            (512, 512, 0.05),
            (688, 384, 0.05),
            (100, 100, 0.05),
            (8192, 8192, 0.3),
        ],
    )
    def test_the_tier_nearest_by_pixel_count_sets_the_price(
        self, settler: Settler, width: int, height: int, expected: float
    ) -> None:
        assert price(settler, TIERS, still(width, height)) == expected

    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [(2048, 1023, 0.1), (2048, 1024, 0.15), (2048, 1025, 0.15)],
    )
    def test_halfway_between_two_tiers_the_larger_one_is_taken(
        self, settler: Settler, width: int, height: int, expected: float
    ) -> None:
        assert price(settler, TIERS, still(width, height)) == expected

    def test_a_model_without_the_middle_tier_rounds_a_tie_up(self, settler: Settler) -> None:
        assert price(settler, PRO, still(2048, 2048)) == 0.6
        assert price(settler, PRO, still(1536, 1536)) == 0.2

    def test_pictures_of_different_tiers_are_added(self, settler: Settler) -> None:
        pictures = [still(1024, 1024), still(1024, 1024), still(2048, 2048)]

        assert price(settler, TIERS, *pictures) == 0.35

    def test_the_order_of_the_files_does_not_change_the_answer(self, settler: Settler) -> None:
        small, large = still(1024, 1024), still(2048, 2048)

        assert settler.settle(TIERS, [small, large], 0.0) == settler.settle(
            TIERS, [large, small], 0.0
        )

    def test_a_long_working_is_cut_to_a_line_that_fits_a_screen(self, settler: Settler) -> None:
        sizes = [(512, 512), (1024, 1024), (2048, 2048), (4096, 4096)]

        explanation = settler.settle(TIERS, [still(w, h) for w, h in sizes], 0.0).explanation

        assert len(explanation) == 240
        assert explanation.endswith("...")
        assert explanation.startswith("estimated from the files: resolution 0.5K: $0.05 per image")

    def test_the_working_names_each_tier(self, settler: Settler) -> None:
        settlement = settler.settle(TIERS, [still(), still(2048, 2048)], 0.0)

        assert settlement.explanation == (
            "estimated from the files: resolution 1K: $0.10 per image; "
            "1 output image x $0.10 = $0.10; resolution 2K: $0.15 per image; "
            "1 output image x $0.15 = $0.15"
        )

    def test_a_reservation_equal_to_the_worst_case_of_the_files_is_settled(
        self, settler: Settler
    ) -> None:
        assert price(settler, TIERS, still(), reserved=0.105) == 0.1

    def test_a_reservation_a_hair_above_it_is_still_the_same_sum(self, settler: Settler) -> None:
        assert price(settler, TIERS, still(), reserved=0.105 + 5e-7) == 0.1

    def test_a_reservation_exactly_a_millionth_above_it_is_still_the_same_sum(
        self, settler: Settler
    ) -> None:
        assert price(settler, TIERS, still(), reserved=0.105 + 1e-6) == 0.1

    def test_a_reservation_clearly_above_it_means_extras_and_the_worst_case_stays(
        self, settler: Settler
    ) -> None:
        assert settler.settle(TIERS_EDIT, [still()], 0.105 + 2e-6) == Settlement(
            None,
            "the worst case stays: the reservation of $0.105002 is more than the $0.105 the "
            "pictures alone can cost, so inputs or options that do not show in the files "
            "may have been paid for",
        )

    def test_a_reservation_below_the_files_still_settles_at_the_files(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.settle")

        assert price(settler, TIERS, still(), reserved=0.05) == 0.1
        assert log_messages(caplog) == [
            "toy/tiers: the files price at $0.10, above the reservation of $0.05"
        ]

    def test_a_sound_file_is_no_picture(self, settler: Settler) -> None:
        assert settler.settle(TIERS, [sound()], 1.0) == Settlement(
            None, "the worst case stays: the file shows no picture size"
        )

    def test_a_picture_without_a_size_is_no_picture(self, settler: Settler) -> None:
        assert settler.settle(TIERS, [a_probe(STILL_PROBE, width=None)], 1.0).usd is None


class TestAnImageByTable:
    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [(100, 100, 0.4), (200, 200, 0.8), (300, 300, 0.8), (150, 90, 0.8)],
    )
    def test_the_size_and_the_default_quality_set_the_price(
        self, settler: Settler, width: int, height: int, expected: float
    ) -> None:
        assert price(settler, TABLE, still(width, height)) == expected

    def test_the_order_of_the_files_does_not_change_the_answer(self, settler: Settler) -> None:
        small, large = still(100, 100), still(200, 200)

        assert settler.settle(TABLE, [small, large], 0.0) == settler.settle(
            TABLE, [large, small], 0.0
        )

    def test_a_wide_picture_and_a_tall_one_are_not_the_same_size(self, settler: Settler) -> None:
        assert price(settler, RECTANGLES, still(100, 200)) == 0.3
        assert price(settler, RECTANGLES, still(200, 100)) == 0.5

    def test_pictures_of_different_sizes_are_added(self, settler: Settler) -> None:
        assert price(settler, TABLE, still(100, 100), still(200, 200)) == 1.2

    def test_pictures_of_one_size_are_counted(self, settler: Settler) -> None:
        assert price(settler, TABLE, still(200, 200), still(200, 200)) == 1.6

    def test_extras_in_the_reservation_keep_the_worst_case_here_too(self, settler: Settler) -> None:
        assert price(settler, TABLE, still(100, 100), reserved=0.42) == 0.4
        assert price(settler, TABLE, still(100, 100), reserved=0.43) is None


class TestSpeechCountedFromTheReservation:
    """Speech is paid by the characters sent, which the reservation already holds, priced."""

    def test_the_reservation_without_its_margin_is_the_charge(self, settler: Settler) -> None:
        assert price(settler, VOICE, sound(), reserved=1.05) == 1.0
        assert price(settler, VOICE, sound(), reserved=0.105) == 0.1

    def test_the_sound_file_does_not_matter(self, settler: Settler) -> None:
        assert price(settler, VOICE, sound(1.0), reserved=0.42) == price(
            settler, VOICE, sound(90.0), reserved=0.42
        )

    def test_the_explanation_says_it_is_counted_and_not_read_off_the_dashboard(
        self, settler: Settler
    ) -> None:
        settlement = settler.settle(VOICE, [sound()], 0.105)

        assert settlement.explanation == (
            "counted from the request, not read off the dashboard: the reservation of $0.105 "
            "is the characters sent x the rate then recorded x 1.05, so $0.10"
        )

    @pytest.mark.parametrize("reserved", [0.0])
    def test_a_reservation_that_holds_no_real_figure_keeps_the_worst_case(
        self, settler: Settler, reserved: float
    ) -> None:
        settlement = settler.settle(VOICE, [sound()], reserved)

        assert settlement.usd is None
        assert settlement.explanation.startswith("the worst case stays: the reservation of ")

    @pytest.mark.parametrize(
        ("endpoint", "payload"),
        [
            ("fal-ai/qwen-3-tts/text-to-speech/1.7b", {"text": "A short line of speech."}),
            (
                "fal-ai/qwen-3-tts/voice-design/1.7b",
                {"text": "A short line.", "prompt": "A warm, low voice of an old man."},
            ),
            (
                "fal-ai/minimax/voice-design",
                {"prompt": "A calm narrator." * 5, "preview_text": "Hello there, traveller."},
            ),
            ("fal-ai/elevenlabs/tts/eleven-v3", {"text": "x" * 1234}),
        ],
        ids=["qwen", "voice-design-text-and-prompt", "minimax-with-call-price", "eleven"],
    )
    def test_what_the_estimator_reserved_settles_at_what_it_expected(
        self, endpoint: str, payload: dict[str, object]
    ) -> None:
        models = Models.load()
        estimate = Estimator(models, today=lambda: DAY).estimate(endpoint, payload)

        settlement = Settler(models, today=lambda: DAY).settle(
            endpoint, [sound()], estimate.worst_case_usd
        )

        assert settlement.usd == estimate.expected_usd
        assert settlement.usd is not None
        assert 0 < settlement.usd < estimate.worst_case_usd

    def test_a_dearer_reservation_than_the_request_would_cost_is_counted_as_it_was_held(
        self, settler: Settler
    ) -> None:
        # The Pre hook raises the worst case to a price fal quoted later; the row is the record.
        assert price(settler, VOICE, sound(), reserved=2.1) == 2.0


class TestSpeechAndMusic:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0.2, 0.8),
            (59.6, 0.8),
            (60.0, 0.8),
            (60.4, 0.8),
            (60.5, 1.6),
            (120.0, 1.6),
            (121.0, 2.4),
        ],
    )
    def test_music_is_paid_by_the_started_minute_of_its_whole_seconds(
        self, settler: Settler, seconds: float, expected: float
    ) -> None:
        assert price(settler, TUNE, sound(seconds)) == expected

    def test_music_working_is_in_the_explanation(self, settler: Settler) -> None:
        assert settler.settle(TUNE, [sound(61.0)], 1000.0).explanation == (
            "estimated from the files: 61 s rounds up to 2 minutes x $0.80 = $1.60"
        )

    @pytest.mark.parametrize(
        ("probes", "why"),
        [
            ([sound(), sound()], "expected one sound file for this call, found 2"),
            ([clip()], "the file is not a sound file"),
            ([a_probe(SOUND_PROBE, has_audio=False)], "the file is not a sound file"),
            ([a_probe(SOUND_PROBE, duration_s=None)], "the file shows no length"),
        ],
    )
    def test_a_file_that_is_not_one_track_of_sound_leaves_the_worst_case(
        self, settler: Settler, probes: list[Probe], why: str
    ) -> None:
        assert settler.settle(TUNE, probes, 1000.0) == Settlement(
            None, f"the worst case stays: {why}"
        )

    @pytest.mark.parametrize("probes", [[sound(30.0)], [sound(190.0)], [clip()]], ids=repr)
    def test_a_sound_paid_by_the_call_costs_the_rate_whatever_the_file(
        self, settler: Settler, probes: list[Probe]
    ) -> None:
        assert settler.settle(BED, probes, 1.0) == Settlement(
            0.2, "estimated from the files: one call at $0.20, whatever its length"
        )


class TestWhatIsNotPriced:
    def test_an_endpoint_with_no_price_rule_keeps_the_worst_case(self, settler: Settler) -> None:
        assert settler.settle("toy/unknown", [clip()], 1.0) == Settlement(
            None, "the worst case stays: no price rule for the endpoint 'toy/unknown'"
        )

    @pytest.mark.parametrize("name", ["hd", "p720", "720", "720px", "7.5p", "-720p", "0p", "00p"])
    def test_a_tier_that_is_not_like_720p_keeps_the_worst_case(self, name: str) -> None:
        odd = lone_settler("video", "seedance", video_facts({name: 0.5}))

        settlement = odd.settle("toy/odd", [clip()], 9.0)

        assert settlement == Settlement(
            None,
            f"the worst case stays: the price table has a video tier '{name}' that is not like "
            "720p",
        )

    @pytest.mark.parametrize(
        "name", ["big", "0K", "K", "1.K", "-1K", "1k", "1e3K", "2 K", "2Kx", "K2", "2K2", ".5K"]
    )
    def test_a_tier_that_is_not_like_2k_keeps_the_worst_case(self, name: str) -> None:
        facts = {"usd_per_image": {name: 0.1}, "default_resolution": name}

        settlement = lone_settler("image", "image_tiers", facts).settle("toy/odd", [still()], 9.0)

        assert settlement.usd is None
        assert "that is not like 2K" in settlement.explanation

    def test_a_length_the_rules_cannot_price_keeps_the_worst_case(self, settler: Settler) -> None:
        settlement = settler.settle(CLIPS, [clip(seconds=2_000_000.0)], 9.0)

        assert settlement.usd is None
        assert settlement.explanation.startswith("the worst case stays: duration must be")


class TestStalePrices:
    def test_old_price_rows_are_named_in_the_explanation(self) -> None:
        old = Settler(toy_set(), today=lambda: date(2027, 2, 1))

        explanation = old.settle(CLIPS, [clip()], 9.0).explanation

        assert explanation.endswith(" (price rows older than 90 days)")

    def test_fresh_rows_are_not(self, settler: Settler) -> None:
        assert "older" not in settler.settle(CLIPS, [clip()], 9.0).explanation


class TestInputs:
    @pytest.mark.parametrize("endpoint", ["", "  ", None, 5])
    def test_an_endpoint_must_be_a_text(self, settler: Settler, endpoint: object) -> None:
        with pytest.raises(ValueError, match="endpoint must be a non-empty text"):
            settler.settle(endpoint, [clip()], 1.0)  # type: ignore[arg-type]

    @pytest.mark.parametrize("probes", [[], (), None, [object()], "clip", [clip(), None]])
    def test_probes_must_be_a_list_of_probes(self, settler: Settler, probes: object) -> None:
        with pytest.raises(ValueError, match="probes must be a non-empty list of Probe"):
            settler.settle(CLIPS, probes, 1.0)  # type: ignore[arg-type]

    @pytest.mark.parametrize("reserved", [-0.01, float("nan"), float("inf"), "1", None, True])
    def test_the_reservation_must_be_a_number_from_zero(
        self, settler: Settler, reserved: object
    ) -> None:
        with pytest.raises(ValueError, match="reserved_usd must be a number"):
            settler.settle(CLIPS, [clip()], reserved)  # type: ignore[arg-type]

    def test_a_reservation_of_zero_is_a_number(self, settler: Settler) -> None:
        assert price(settler, CLIPS, clip(), reserved=0.0) == 2.5

    def test_a_tuple_of_probes_will_do(self, settler: Settler) -> None:
        assert settler.settle(CLIPS, (clip(),), 1000.0).usd == 2.5


class TestLogging:
    def test_a_settlement_is_logged_with_its_amount(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.settle")

        price(settler, CLIPS, clip(), reserved=2.5)

        assert log_messages(caplog) == ["toy/clips/text-to-video settles at $2.50"]

    def test_a_worst_case_that_stays_is_logged_with_the_reason(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.settle")

        settler.settle(LIPS, [clip()], 1.0)

        assert log_messages(caplog) == [f"{LIPS} stays at its reservation: {LIPS_REASON}"]

    def test_a_speech_call_counted_from_its_reservation_is_logged_with_its_amount(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.settle")

        settler.settle(VOICE, [sound()], 1.05)

        assert log_messages(caplog) == ["toy/voice settles at $1.00"]


H3_REASON = (
    "H3 Max bills the requested duration, which the finished file does not show exactly "
    "(the output can run about 0.7 s longer), so only the dashboard figure settles it"
)


class TestAnH3Video:
    @pytest.mark.parametrize("endpoint", H3_ENDPOINTS)
    @pytest.mark.parametrize("seconds", [0.9, 5.0, 5.7, 15.7])
    def test_the_worst_case_stays_whatever_length_the_file_has(
        self, settler: Settler, endpoint: str, seconds: float
    ) -> None:
        assert settler.settle(endpoint, [clip(seconds)], 0.42) == Settlement(
            None, f"the worst case stays: {H3_REASON}"
        )

    def test_the_reason_is_logged_with_the_endpoint(
        self, settler: Settler, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.settle")

        settler.settle(H3_ENDPOINTS[1], [clip()], 0.42)

        assert log_messages(caplog) == [f"{H3_ENDPOINTS[1]} stays at its reservation: {H3_REASON}"]

    def test_a_seedance_clip_of_the_same_length_still_settles(self, settler: Settler) -> None:
        assert price(settler, CLIPS, clip(5.7)) is not None

    def test_plain_h3_is_named_with_what_its_pages_leave_open(self, settler: Settler) -> None:
        assert settler.settle(PLAIN_H3, [clip(5.0)], 0.3) == Settlement(
            None, f"the worst case stays: {PLAIN_H3_REASON}"
        )


PLAIN_H3_REASON = (
    "plain H3 does not state whether it bills the requested or the generated seconds, "
    "and its output length is not measured, so only the dashboard figure settles it"
)


RECAST_REASON = (
    "H3 Max Recast bills the seconds of output video at the resolution asked, which the "
    "finished file does not show for certain, so only the dashboard figure settles it"
)


class TestARecast:
    @pytest.mark.parametrize("seconds", [5.0, 10.04, 30.0])
    def test_the_worst_case_stays_whatever_length_the_file_has(
        self, settler: Settler, seconds: float
    ) -> None:
        assert settler.settle(RECAST, [clip(seconds)], 3.0) == Settlement(
            None, f"the worst case stays: {RECAST_REASON}"
        )


LIPS_REASON = (
    "lip-sync is paid by the minute with no rounding or billed length stated, which the "
    "finished file does not show, so only the dashboard figure settles it"
)


class TestALipSync:
    @pytest.mark.parametrize("seconds", [4.0, 59.9, 61.0])
    def test_the_worst_case_stays_whatever_length_the_file_has(
        self, settler: Settler, seconds: float
    ) -> None:
        assert settler.settle(LIPS, [clip(seconds)], 5.0) == Settlement(
            None, f"the worst case stays: {LIPS_REASON}"
        )


class TestAVoiceClone:
    @pytest.mark.parametrize("probe", [sound(0.1), a_probe(SOUND_PROBE, duration_s=None), clip()])
    def test_the_reservation_stays_whatever_the_result_file_holds(self, probe: Probe) -> None:
        settler = lone_settler(
            "speech", "per_reference_minute", {"usd_per_minute": 0.5, "max_seconds": 300}
        )

        assert settler.settle("toy/odd", [probe], 2.5) == Settlement(
            None,
            "the worst case stays: a voice clone is paid by the minutes of its reference audio, "
            "which the speaker embedding it returns does not show",
        )


class TestAnH3MaxEdit:
    @pytest.mark.parametrize(
        ("endpoint", "reason"),
        [
            (
                INSERT,
                "H3 Max insert bills the generated scene only, which the finished file holds "
                "between the source footage, so only the dashboard figure settles it",
            ),
            (
                EXTEND,
                "H3 Max extend does not state whether the source in the output is billed, so only "
                "the dashboard figure settles it",
            ),
        ],
    )
    def test_the_worst_case_stays(self, settler: Settler, endpoint: str, reason: str) -> None:
        assert settler.settle(endpoint, [clip(12.0)], 2.0) == Settlement(
            None, f"the worst case stays: {reason}"
        )


def per_second_facts(**extra: object) -> dict[str, object]:
    return {
        "usd_per_second": 0.5,
        "seconds_field": "duration_seconds",
        "min_seconds": 0.5,
        "max_seconds": 30,
        **extra,
    }


class TestASoundByTheSecond:
    """Reserved at the asked seconds x 0.5 x 1.05, so 4 s asked is a reservation of 2.1."""

    @pytest.fixture
    def by_second(self) -> Settler:
        return lone_settler("sound", "per_output_second", per_second_facts())

    @pytest.mark.parametrize("made", [4.0, 4.013, 4.045])
    def test_a_file_of_the_asked_length_settles_at_the_asked_seconds(
        self, by_second: Settler, made: float
    ) -> None:
        settled = by_second.settle("toy/odd", [sound(made)], 2.1)

        assert settled.usd == 2.0
        assert "the 4 s the reservation was priced at" in settled.explanation

    @pytest.mark.parametrize("made", [3.9, 4.2, 29.0])
    def test_a_file_of_another_length_keeps_the_worst_case(
        self, by_second: Settler, made: float
    ) -> None:
        settled = by_second.settle("toy/odd", [sound(made)], 2.1)

        assert settled.usd is None
        assert "whether the seconds asked or made are billed" in settled.explanation

    def test_a_call_with_samples_keeps_the_worst_case(self) -> None:
        facts = per_second_facts(samples_field="num_samples", default_samples=2, max_samples=4)
        settler = lone_settler("sound", "per_output_second", facts)

        settled = settler.settle("toy/odd", [sound(4.0)], 2.1)

        assert settled.usd is None
        assert "several samples" in settled.explanation

    def test_two_files_or_a_picture_keep_the_worst_case(self, by_second: Settler) -> None:
        assert by_second.settle("toy/odd", [sound(4.0), sound(4.0)], 2.1).usd is None
        assert by_second.settle("toy/odd", [clip(4.0)], 2.1).usd is None


class TestTheRealPriceData:
    @pytest.fixture(scope="class")
    def real(self) -> Settler:
        return Settler(Models.load(), today=lambda: DAY)

    def test_every_pricing_has_a_builder_or_is_counted_from_the_reservation(self) -> None:
        assert set(BUILDERS) | COUNTED_PRICINGS | ASKED_LENGTH_PRICINGS == set(PRICINGS)
        assert not set(BUILDERS) & (COUNTED_PRICINGS | ASKED_LENGTH_PRICINGS)
        assert not COUNTED_PRICINGS & ASKED_LENGTH_PRICINGS

    def test_every_bundled_endpoint_settles_or_says_why_not(self, real: Settler) -> None:
        models = Models.load()
        by_kind = {
            "video": clip(),
            "image": still(),
            "speech": sound(),
            "music": sound(),
            "sound": sound(),
            "mesh": sound(),
        }

        results = {
            endpoint: real.settle(endpoint, [by_kind[models.model_for(endpoint).kind]], 0.0)
            for endpoint in models.endpoints()
        }

        kept = {endpoint for endpoint, result in results.items() if result.usd is None}
        assert kept == {
            endpoint
            for endpoint in models.endpoints()
            if models.model_for(endpoint).kind in ("speech", "mesh")
            or models.model_for(endpoint).pricing
            in (
                "h3",
                "recast",
                "lipsync",
                "h3_insert",
                "h3_extend",
                "motion_control",
                "per_input_second",
                "per_output_second",
                "audio_blocks",
                "video_upscaler",
            )
            or endpoint.endswith("/reference-to-video")
        }

    @pytest.mark.parametrize(
        ("endpoint", "reason"),
        [
            ("minimax/h3-max/text-to-video", H3_REASON),
            ("minimax/h3/text-to-video", PLAIN_H3_REASON),
            ("minimax/h3/reference-to-video", PLAIN_H3_REASON),
        ],
    )
    def test_each_h3_model_names_itself(self, real: Settler, endpoint: str, reason: str) -> None:
        assert real.settle(endpoint, [clip()], 0.0).explanation == f"the worst case stays: {reason}"

    def test_a_real_sound_effect_of_the_asked_length_settles(self, real: Settler) -> None:
        # One of the ledger's calls: 0.8 s asked, reserved at 0.8 x 0.002 x 1.05, 0.836 s made.
        priced = real.settle("elevenlabs/sound-effects/v3", [sound(0.836)], 0.00168)

        assert priced.usd == 0.0016

    def test_a_real_clip_is_priced_from_the_data(self, real: Settler) -> None:
        models = Models.load()
        rate = models.model_for("bytedance/seedance-2.5/text-to-video").fact("usd_per_second.720p")

        priced = real.settle("bytedance/seedance-2.5/text-to-video", [clip(5.0)], 100.0)

        assert priced.usd == round(5 * rate.number(), 6)
