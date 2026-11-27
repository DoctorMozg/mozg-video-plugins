"""The Seedance price rule: seconds, resolution, video inputs, and what it asks about."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import fact_ids, seedance_facts, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_video import SeedanceRule
from falkit.models import Model, ModelDataError, Models

Payload = dict[str, object]


def build_rule(facts: dict[str, object] | None = None) -> SeedanceRule:
    return SeedanceRule(
        toy_model("video", "seedance", seedance_facts() if facts is None else facts)
    )


def facts_with(**changes: object) -> dict[str, object]:
    return seedance_facts() | changes


def facts_without(name: str) -> dict[str, object]:
    facts = seedance_facts()
    del facts[name]
    return facts


@pytest.fixture
def rule() -> SeedanceRule:
    return build_rule()


class TestPrice:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"duration": "4"}, 2.0),
            ({"duration": 4}, 2.0),
            ({"duration": "04"}, 2.0),
            ({"duration": "4", "resolution": "480p"}, 0.8),
            ({"duration": "4", "resolution": "720p"}, 2.0),
            ({"duration": "4", "resolution": "1080p"}, 4.0),
            ({"duration": "30"}, 15.0),
            ({"duration": "4", "video_urls": ["a"]}, 8.5),
            ({"duration": "4", "video_urls": ["a", "b", "c"]}, 8.5),
            ({"duration": "auto", "video_urls": ["a"]}, 15.0),
            ({"duration": "4", "video_urls": []}, 2.0),
            ({"duration": "4", "video_urls": None}, 2.0),
            ({"duration": "4", "draft": True}, 0.8),
            ({"duration": "4", "draft": True, "resolution": "1080p"}, 0.8),
            ({"duration": "4", "draft": False, "resolution": "1080p"}, 4.0),
            ({"duration": "4", "draft": True, "video_urls": ["a"]}, 3.4),
            ({"duration": "4", "bitrate_mode": "standard"}, 2.0),
            ({"duration": "4", "bitrate_mode": "high"}, 2.0),
            ({"duration": "4", "generate_audio": True}, 2.0),
            ({"duration": "4", "generate_audio": False}, 2.0),
            ({"duration": "4", "prompt": "x", "aspect_ratio": "9:16", "seed": 7}, 2.0),
        ],
        ids=[
            "text seconds",
            "number seconds",
            "zero-padded seconds",
            "480p",
            "720p",
            "1080p",
            "longest clip",
            "video input",
            "three video inputs cost no more than one",
            "auto with a video input",
            "empty video list",
            "null video list",
            "draft",
            "draft beats the resolution",
            "draft off",
            "draft with a video input",
            "standard bitrate",
            "high bitrate keeps the rate",
            "audio on",
            "audio off",
            "fields without a price",
        ],
    )
    def test_the_price_is_the_billed_seconds_times_the_rate_times_the_video_factor(
        self, rule: SeedanceRule, payload: Payload, expected: float
    ) -> None:
        assert rule.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize("payload", [{}, {"duration": "auto"}, {"duration": None}])
    def test_a_missing_or_auto_duration_counts_the_longest_clip(
        self, rule: SeedanceRule, payload: Payload
    ) -> None:
        assert rule.quote(payload).expected_usd == pytest.approx(15.0)

    def test_a_null_resolution_is_the_default_one(self, rule: SeedanceRule) -> None:
        quote = rule.quote({"duration": "4", "resolution": None})

        assert quote.expected_usd == pytest.approx(2.0)

    def test_the_payload_is_not_changed(self, rule: SeedanceRule) -> None:
        payload: Payload = {"duration": "4", "video_urls": ["a"], "draft": True}

        rule.quote(payload)

        assert payload == {"duration": "4", "video_urls": ["a"], "draft": True}

    def test_the_same_request_gives_the_same_quote(self, rule: SeedanceRule) -> None:
        payload: Payload = {"duration": "9", "resolution": "1080p", "video_urls": ["a"]}

        assert rule.quote(payload) == rule.quote(payload)


class TestWorking:
    def test_a_plain_request_shows_the_default_resolution_and_the_sum(
        self, rule: SeedanceRule
    ) -> None:
        assert rule.quote({"duration": "4"}).lines == (
            "resolution 720p (not given)",
            "4 s x $0.50 per second (720p) = $2.00",
        )

    def test_an_explicit_resolution_needs_no_remark(self, rule: SeedanceRule) -> None:
        assert rule.quote({"duration": "10", "resolution": "480p"}).lines == (
            "10 s x $0.20 per second (480p) = $2.00",
        )

    def test_an_auto_duration_says_what_it_counts(self, rule: SeedanceRule) -> None:
        assert rule.quote({"resolution": "720p"}).lines == (
            "duration auto or not given: counted as 30 s, the longest clip",
            "30 s x $0.50 per second (720p) = $15.00",
        )

    def test_a_request_with_nothing_given_shows_both_defaults_in_reading_order(
        self, rule: SeedanceRule
    ) -> None:
        assert rule.quote({}).lines == (
            "resolution 720p (not given)",
            "duration auto or not given: counted as 30 s, the longest clip",
            "30 s x $0.50 per second (720p) = $15.00",
        )

    def test_the_numbers_of_the_working_come_from_the_data(self) -> None:
        rule = build_rule(
            facts_with(
                auto_duration_seconds=20, video_reference_seconds=25, video_reference_factor=0.25
            )
        )

        assert rule.quote({}).lines[-2:] == (
            "duration auto or not given: counted as 20 s, the longest clip",
            "20 s x $0.50 per second (720p) = $10.00",
        )
        assert rule.quote({"duration": "5", "video_urls": ["a"]}).lines[-2:] == (
            "video inputs: 25 s added for them (their length is not known beforehand, "
            "so the limit is counted), price x 0.25",
            "30 s x $0.50 per second (720p) x 0.25 = $3.75",
        )

    def test_video_inputs_show_the_added_seconds_and_the_factor(self, rule: SeedanceRule) -> None:
        assert rule.quote({"duration": "4", "resolution": "720p", "video_urls": ["a"]}).lines == (
            "video inputs: 30 s added for them (their length is not known beforehand, "
            "so the limit is counted), price x 0.5",
            "34 s x $0.50 per second (720p) x 0.5 = $8.50",
        )

    def test_a_draft_says_that_it_is_counted_at_the_draft_rate(self, rule: SeedanceRule) -> None:
        assert rule.quote({"duration": "4", "draft": True}).lines == (
            "draft preview: counted at the 480p rate",
            "4 s x $0.20 per second (480p) = $0.80",
        )


class TestResolution:
    @pytest.mark.parametrize("resolution", ["4K", "720P", "", "auto", " 720p", "720p ", "480"])
    def test_a_resolution_without_a_rate_cannot_be_priced(
        self, rule: SeedanceRule, resolution: str
    ) -> None:
        with pytest.raises(
            UnpriceableInputError, match="has no price; the priced ones are 480p, 720p, 1080p"
        ) as caught:
            rule.quote({"duration": "4", "resolution": resolution})

        assert str(caught.value).startswith(f"resolution {resolution!r} has no price")

    def test_a_resolution_without_a_rate_is_logged_as_a_warning(
        self, rule: SeedanceRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_video")

        with pytest.raises(UnpriceableInputError):
            rule.quote({"duration": "4", "resolution": "4K"})

        assert [record.getMessage() for record in caplog.records] == [
            "no Seedance rate for the resolution '4K'"
        ]

    def test_a_resolution_that_is_no_text_cannot_be_priced(self, rule: SeedanceRule) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^resolution must be a text, got 720$"):
            rule.quote({"duration": "4", "resolution": 720})

    def test_a_draft_does_not_look_at_the_resolution_it_overrides(self, rule: SeedanceRule) -> None:
        assert rule.quote({"duration": "4", "draft": True, "resolution": "8K"}).expected_usd == (
            pytest.approx(0.8)
        )

    def test_the_default_resolution_is_the_one_the_data_names(self) -> None:
        rule = build_rule(facts_with(default_resolution="1080p"))

        assert rule.quote({"duration": "2"}).expected_usd == pytest.approx(2.0)


class TestDuration:
    @pytest.mark.parametrize(
        "duration",
        [0, "0", -4, "-4", 4.5, "4.5", 4.0, True, "four", "", " 4", [4], {"s": 4}, "AUTO"],
    )
    def test_a_duration_that_is_no_whole_number_of_seconds_cannot_be_priced(
        self, rule: SeedanceRule, duration: object
    ) -> None:
        with pytest.raises(
            UnpriceableInputError, match=r"^duration must be a whole number from 1 to 1000000"
        ):
            rule.quote({"duration": duration})

    def test_a_duration_beyond_the_vendor_range_is_priced_as_asked(
        self, rule: SeedanceRule
    ) -> None:
        assert rule.quote({"duration": "60"}).expected_usd == pytest.approx(30.0)


class TestDraft:
    def test_a_draft_asks_first_and_says_why(self, rule: SeedanceRule) -> None:
        assert rule.quote({"duration": "4", "draft": True}).asks == (
            "draft preview: the vendor states no price for it, so it is counted at the 480p rate",
        )

    @pytest.mark.parametrize("payload", [{"duration": "4"}, {"duration": "4", "draft": False}])
    def test_a_request_without_a_draft_asks_nothing(
        self, rule: SeedanceRule, payload: Payload
    ) -> None:
        assert rule.quote(payload).asks == ()

    @pytest.mark.parametrize("draft", ["yes", "true", 1, 0, [], {}])
    def test_a_draft_that_is_no_flag_cannot_be_priced(
        self, rule: SeedanceRule, draft: object
    ) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^draft must be true or false, got "):
            rule.quote({"duration": "4", "draft": draft})


class TestVideoInputs:
    @pytest.mark.parametrize("video_urls", ["a", 5, {"a": 1}, True])
    def test_video_inputs_that_are_no_list_cannot_be_priced(
        self, rule: SeedanceRule, video_urls: object
    ) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^video_urls must be a list, got "):
            rule.quote({"duration": "4", "video_urls": video_urls})

    def test_what_the_entries_are_does_not_matter_only_that_there_are_some(
        self, rule: SeedanceRule
    ) -> None:
        quote = rule.quote({"duration": "4", "video_urls": ["@ref:g04"]})

        assert quote.expected_usd == pytest.approx(8.5)


class TestBitrate:
    @pytest.mark.parametrize(
        "payload",
        [
            {"duration": "4"},
            {"duration": "4", "bitrate_mode": None},
            {"duration": "4", "bitrate_mode": "standard"},
        ],
        ids=["absent", "null", "standard"],
    )
    def test_the_standard_bitrate_asks_nothing(self, rule: SeedanceRule, payload: Payload) -> None:
        assert rule.quote(payload).asks == ()

    @pytest.mark.parametrize("mode", ["high", "ultra", "", "Standard", "HIGH"])
    def test_any_other_bitrate_asks_and_is_counted_at_the_standard_rate(
        self, rule: SeedanceRule, mode: str
    ) -> None:
        quote = rule.quote({"duration": "4", "bitrate_mode": mode})

        assert quote.asks == (
            f"bitrate_mode {mode!r}: the vendor states no price for it, "
            "so it is counted at the standard rate",
        )
        assert quote.expected_usd == pytest.approx(2.0)

    def test_a_bitrate_that_is_no_text_cannot_be_priced(self, rule: SeedanceRule) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^bitrate_mode must be a text, got 5$"):
            rule.quote({"duration": "4", "bitrate_mode": 5})

    def test_a_draft_and_a_high_bitrate_ask_twice(self, rule: SeedanceRule) -> None:
        quote = rule.quote({"duration": "4", "draft": True, "bitrate_mode": "high"})

        assert len(quote.asks) == 2


class TestRowsRead:
    @pytest.mark.parametrize(
        ("payload", "rows"),
        [
            ({"duration": "4", "resolution": "480p"}, ["toy:usd_per_second.480p"]),
            ({"duration": "4"}, ["toy:default_resolution", "toy:usd_per_second.720p"]),
            (
                {"resolution": "1080p"},
                ["toy:auto_duration_seconds", "toy:usd_per_second.1080p"],
            ),
            (
                {"duration": "auto", "resolution": "720p"},
                ["toy:auto_duration_seconds", "toy:usd_per_second.720p"],
            ),
            (
                {"duration": "4", "resolution": "720p", "video_urls": ["a"]},
                [
                    "toy:usd_per_second.720p",
                    "toy:video_reference_factor",
                    "toy:video_reference_seconds",
                ],
            ),
            ({"duration": "4", "draft": True}, ["toy:draft_resolution", "toy:usd_per_second.480p"]),
        ],
        ids=[
            "only the rate of a named resolution",
            "the default resolution too",
            "the auto duration too",
            "auto duration spelled out",
            "the video input rows",
            "the draft row",
        ],
    )
    def test_only_the_rows_that_decided_the_price_are_listed(
        self, rule: SeedanceRule, payload: Payload, rows: list[str]
    ) -> None:
        assert fact_ids(rule.quote(payload)) == rows


class TestBuildingFromData:
    def test_a_model_without_a_needed_fact_is_refused(self) -> None:
        with pytest.raises(
            ModelDataError, match="the model toy has no fact 'video_reference_factor'"
        ):
            build_rule(facts_without("video_reference_factor"))

    @pytest.mark.parametrize(
        "name",
        [
            "default_resolution",
            "draft_resolution",
            "video_reference_seconds",
            "auto_duration_seconds",
        ],
    )
    def test_each_single_fact_is_needed(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"the model toy has no fact '{name}'"):
            build_rule(facts_without(name))

    @pytest.mark.parametrize("name", ["default_resolution", "draft_resolution"])
    def test_a_resolution_without_a_rate_is_refused(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} names '240p', which has no rate"):
            build_rule(facts_with(**{name: "240p"}))

    def test_a_model_without_any_rate_is_refused(self) -> None:
        facts = {
            name: value for name, value in seedance_facts().items() if "usd_per_second" not in name
        }

        with pytest.raises(ModelDataError, match="names '720p', which has no rate"):
            build_rule(facts)

    @pytest.mark.parametrize(
        ("name", "value", "wanted"),
        [
            ("usd_per_second.720p", "dear", "a number"),
            ("usd_per_second.720p", {"a": 1}, "a number"),
            ("video_reference_factor", "half", "a number"),
            ("video_reference_seconds", "thirty", "a number"),
            ("auto_duration_seconds", "auto", "a number"),
            ("default_resolution", 720, "a text"),
            ("draft_resolution", 480, "a text"),
        ],
    )
    def test_a_fact_of_the_wrong_shape_is_refused(
        self, name: str, value: object, wanted: str
    ) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold {wanted}"):
            build_rule(facts_with(**{name: value}))

    def test_a_resolution_can_be_added_by_data_alone(self) -> None:
        rule = build_rule(facts_with(**{"usd_per_second.360p": 0.1}))

        assert rule.quote({"duration": "10", "resolution": "360p"}).expected_usd == pytest.approx(
            1.0
        )


# What fal documents, as of 2026-10-24: the token formula and its rate for each resolution.
TOKEN_USD_PER_1000 = {"480p": 0.0214, "720p": 0.0214, "1080p": 0.0234}
FRAME_SIZES = {
    "480p": [(992, 432), (864, 496), (752, 560), (640, 640), (560, 752), (496, 864)],
    "720p": [(1470, 630), (1280, 720), (1112, 834), (960, 960), (834, 1112), (720, 1280)],
    "1080p": [(1920, 1080)],
}
FRAME_CASES = [
    pytest.param(resolution, width, height, id=f"{resolution} {width}x{height}")
    for resolution, sizes in FRAME_SIZES.items()
    for width, height in sizes
]


def formula_usd(resolution: str, width: int, height: int, seconds: float) -> float:
    """(height x width x seconds x 24 / 1024) tokens at the page's rate per 1,000 tokens."""
    return height * width * seconds * 24 / 1024 / 1000 * TOKEN_USD_PER_1000[resolution]


@pytest.fixture(scope="module")
def shipped_rule() -> SeedanceRule:
    model: Model = Models.load().models["seedance-2.5"]
    return SeedanceRule(model)


class TestShippedCeilings:
    @pytest.mark.parametrize(
        ("resolution", "ceiling"), [("480p", 0.2205), ("720p", 0.473), ("1080p", 1.164)]
    )
    def test_a_second_costs_the_ceiling_of_the_design(
        self, shipped_rule: SeedanceRule, resolution: str, ceiling: float
    ) -> None:
        quote = shipped_rule.quote({"duration": 1, "resolution": resolution})

        assert quote.expected_usd == pytest.approx(ceiling)

    @pytest.mark.parametrize(("resolution", "width", "height"), FRAME_CASES)
    def test_the_ceiling_is_never_below_the_token_formula_for_a_documented_frame_size(
        self, shipped_rule: SeedanceRule, resolution: str, width: int, height: int
    ) -> None:
        quote = shipped_rule.quote({"duration": 1, "resolution": resolution})

        assert quote.expected_usd >= formula_usd(resolution, width, height, 1)

    @pytest.mark.parametrize(
        ("duration", "resolution", "page_example_usd"),
        [(5, "720p", 2.31), (30, "720p", 13.87), (10, "480p", 2.15)],
        ids=["5 s at 720p", "30 s at 720p", "10 s at 480p"],
    )
    def test_the_ceiling_covers_the_worked_examples_of_the_model_page(
        self, shipped_rule: SeedanceRule, duration: int, resolution: str, page_example_usd: float
    ) -> None:
        quote = shipped_rule.quote({"duration": duration, "resolution": resolution})

        assert quote.expected_usd >= page_example_usd

    def test_the_defaults_and_limits_are_those_of_the_design(
        self, shipped_rule: SeedanceRule
    ) -> None:
        plain = shipped_rule.quote({"duration": 1})
        auto = shipped_rule.quote({})
        with_video = shipped_rule.quote({"duration": 1, "video_urls": ["a"]})

        assert plain.expected_usd == pytest.approx(0.473)
        assert auto.expected_usd == pytest.approx(30 * 0.473)
        assert with_video.expected_usd == pytest.approx((1 + 30.2) * 0.473 * 0.6)

    def test_with_video_inputs_a_720p_second_costs_what_the_page_states(
        self, shipped_rule: SeedanceRule
    ) -> None:
        quote = shipped_rule.quote({"duration": 1, "video_urls": ["a"]})

        assert quote.expected_usd / (1 + 30.2) == pytest.approx(0.2838)
