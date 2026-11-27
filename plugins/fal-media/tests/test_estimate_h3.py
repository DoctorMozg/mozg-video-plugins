"""The H3 price rule: requested seconds, resolution, what references add, and what it refuses."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import Measured, fact_ids, h3_facts, h3_plain_facts, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_h3 import H3Rule
from falkit.models import ModelDataError, Models

Payload = dict[str, object]

SQUARE_REFERENCES = ["@ref:a", "@ref:b", "@ref:c", "@ref:d"]
SQUARE_REFERENCES_FIVE = [*SQUARE_REFERENCES, "@ref:e"]
IMAGE_LINE = (
    "each reference image is counted at 1024 tokens, the page's figure for a square image; "
    "none was measured for an unnamed aspect ratio at 768P (UNTESTED)"
)
BELOW_SQUARE = {"1:1/480P": 900}
BELOW_SQUARE_TOKENS = {"1:1/480P": 400}
WIDE = {"aspect_ratio": "16:9", "resolution": "1080P"}
FRAME_LINE = (
    "each frame image is counted at 1008 tokens, "
    "the 16:9 768P figure; the model page states no other output size"
)


def build_rule(
    facts: dict[str, object] | None = None, known: dict[str, object] | None = None
) -> H3Rule:
    model = toy_model("video", "h3", h3_facts() if facts is None else facts)
    return H3Rule(model, None if known is None else Measured(known))


def facts_with(**changes: object) -> dict[str, object]:
    return h3_facts() | changes


def facts_without(name: str) -> dict[str, object]:
    facts = h3_facts()
    del facts[name]
    return facts


@pytest.fixture
def rule() -> H3Rule:
    """No shape was measured, so every reference image counts at the page's square figure."""
    return build_rule(facts_with(reference_image_tokens_by_shape=BELOW_SQUARE))


@pytest.fixture
def shaped_rule() -> H3Rule:
    return build_rule()


class TestPrice:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.40),
            ({"duration": 5}, 0.40),
            ({"duration": 5.0}, 0.40),
            ({"duration": 10}, 0.80),
            ({"duration": 2.5}, 0.20),
            ({"duration": 0.92}, 0.0736),
            ({"duration": 15}, 1.20),
            ({"duration": 10, "resolution": "480P"}, 0.50),
            ({"duration": 10, "resolution": "768P"}, 0.80),
            ({"duration": 10, "resolution": "1080P"}, 1.60),
            ({"duration": 15, "resolution": "1080P"}, 2.40),
            ({"duration": None}, 0.40),
            ({"resolution": None}, 0.40),
            ({"duration": 5, "resolution": None}, 0.40),
            (
                {
                    "prompt": "x",
                    "seed": 7,
                    "aspect_ratio": "9:16",
                    "prompt_expansion_mode": "quality",
                    "enable_safety_checker": True,
                    "sync_mode": True,
                },
                0.40,
            ),
        ],
        ids=[
            "nothing given",
            "five seconds",
            "five as a float",
            "ten seconds",
            "a fraction of a second count",
            "the shortest clip",
            "the longest clip",
            "480P",
            "768P",
            "1080P",
            "longest clip at 1080P",
            "null duration",
            "null resolution",
            "both null",
            "fields without a price",
        ],
    )
    def test_the_price_is_the_requested_seconds_times_the_rate_of_the_resolution(
        self, rule: H3Rule, payload: Payload, expected: float
    ) -> None:
        assert rule.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        "payload",
        [
            {"image_url": "@ref:a"},
            {"image_url": "@ref:a", "end_image_url": "@ref:b"},
            {"image_url": "@ref:a", "middle_image_url": "@ref:b", "end_image_url": "@ref:c"},
            {"image_url": None, "end_image_url": None},
        ],
        ids=["first frame", "first and last", "all three frames", "null frames"],
    )
    def test_frames_alone_stay_inside_the_included_tokens(
        self, rule: H3Rule, payload: Payload
    ) -> None:
        assert rule.quote(payload).expected_usd == pytest.approx(0.40)

    @pytest.mark.parametrize(
        "soundtrack",
        ["@file:song.mp3", "@slice:song.mp3:1:4", "@part:clip:1:4", "https://v3.fal.media/a/b.wav"],
        ids=["file", "slice", "part", "address"],
    )
    def test_a_song_for_the_soundtrack_adds_nothing(self, rule: H3Rule, soundtrack: str) -> None:
        quote = rule.quote({"target_audio_url": soundtrack})

        assert quote.expected_usd == pytest.approx(0.40)

    def test_the_payload_is_not_changed(self, rule: H3Rule) -> None:
        payload: Payload = {"duration": 4, "reference_image_urls": ["a"], "image_url": "b"}

        rule.quote(payload)

        assert payload == {"duration": 4, "reference_image_urls": ["a"], "image_url": "b"}

    def test_the_same_request_gives_the_same_quote(self, rule: H3Rule) -> None:
        payload: Payload = {"duration": 9, "resolution": "1080P", "reference_image_urls": ["a"]}

        assert rule.quote(payload) == rule.quote(payload)


class TestWorking:
    def test_a_plain_request_shows_both_defaults_in_reading_order(self, rule: H3Rule) -> None:
        assert rule.quote({}).lines == (
            "resolution 768P (not given)",
            "duration 5 s (not given)",
            "5 s x $0.08 per second (768P) = $0.40",
        )

    def test_an_explicit_request_needs_no_remark(self, rule: H3Rule) -> None:
        assert rule.quote({"duration": 10, "resolution": "1080P"}).lines == (
            "10 s x $0.16 per second (1080P) = $1.60",
        )

    def test_a_fraction_of_a_second_is_shown_as_it_was_given(self, rule: H3Rule) -> None:
        assert rule.quote({"duration": 2.5, "resolution": "480P"}).lines == (
            "2.5 s x $0.05 per second (480P) = $0.125",
        )

    def test_the_numbers_of_the_working_come_from_the_data(self) -> None:
        rule = build_rule(facts_with(default_duration_seconds=8, **{"usd_per_second.768P": 0.1}))

        assert rule.quote({}).lines[-2:] == (
            "duration 8 s (not given)",
            "8 s x $0.10 per second (768P) = $0.80",
        )

    def test_a_song_for_the_soundtrack_says_that_nothing_is_counted_for_it(
        self, rule: H3Rule
    ) -> None:
        assert rule.quote(
            {"duration": 5, "resolution": "768P", "target_audio_url": "@file:song.mp3"}
        ).lines == (
            "5 s x $0.08 per second (768P) = $0.40",
            "target_audio_url: the model page states no charge for it, so none is counted",
        )

    def test_a_part_of_a_sound_for_the_soundtrack_says_that_nothing_is_counted_for_it(
        self, rule: H3Rule
    ) -> None:
        assert rule.quote(
            {"duration": 5, "resolution": "768P", "target_audio_url": "@part:clip:1:4"}
        ).lines == (
            "5 s x $0.08 per second (768P) = $0.40",
            "target_audio_url: the model page states no charge for it, so none is counted",
        )

    @pytest.mark.parametrize("blank", ["", "  ", None])
    def test_a_blank_song_is_no_song(self, rule: H3Rule, blank: str | None) -> None:
        quote = rule.quote({"duration": 5, "resolution": "768P", "target_audio_url": blank})

        assert quote.lines == ("5 s x $0.08 per second (768P) = $0.40",)

    def test_a_resolution_can_be_added_by_data_alone(self) -> None:
        rule = build_rule(facts_with(**{"usd_per_second.360P": 0.03}))

        assert rule.quote({"duration": 10, "resolution": "360P"}).expected_usd == pytest.approx(
            0.30
        )


class TestResolution:
    @pytest.mark.parametrize("resolution", ["4K", "768p", "720P", "", "auto", " 768P", "768P "])
    def test_a_resolution_without_a_rate_cannot_be_priced(
        self, rule: H3Rule, resolution: str
    ) -> None:
        with pytest.raises(
            UnpriceableInputError, match="has no price; the priced ones are 480P, 768P, 1080P"
        ) as caught:
            rule.quote({"duration": 5, "resolution": resolution})

        assert str(caught.value).startswith(f"resolution {resolution!r} has no price")

    def test_a_resolution_without_a_rate_is_logged_as_a_warning(
        self, rule: H3Rule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_h3")

        with pytest.raises(UnpriceableInputError):
            rule.quote({"resolution": "4K"})

        assert [record.getMessage() for record in caplog.records] == [
            "no H3 rate for the resolution '4K'"
        ]

    def test_a_resolution_that_is_no_text_cannot_be_priced(self, rule: H3Rule) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^resolution must be a text, got 768$"):
            rule.quote({"resolution": 768})

    def test_the_default_resolution_is_the_one_the_data_names(self) -> None:
        rule = build_rule(facts_with(default_resolution="1080P"))

        assert rule.quote({"duration": 2}).expected_usd == pytest.approx(0.32)


class TestDuration:
    @pytest.mark.parametrize("duration", [0.92, 1, 5, 14.99, 15])
    def test_every_duration_of_the_window_is_priced_with_both_ends(
        self, rule: H3Rule, duration: float
    ) -> None:
        assert rule.quote({"duration": duration}).expected_usd == pytest.approx(duration * 0.08)

    @pytest.mark.parametrize(
        "duration",
        [
            0,
            0.91,
            15.01,
            16,
            -5,
            "5",
            "",
            "auto",
            True,
            False,
            [5],
            {"s": 5},
            float("nan"),
            float("inf"),
        ],
    )
    def test_a_duration_outside_the_window_or_no_number_cannot_be_priced(
        self, rule: H3Rule, duration: object
    ) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match=r"^duration must be a number of seconds from 0\.92 to 15, got ",
        ):
            rule.quote({"duration": duration})

    def test_a_duration_outside_the_window_is_logged_as_a_warning(
        self, rule: H3Rule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_h3")

        with pytest.raises(UnpriceableInputError):
            rule.quote({"duration": 20})

        assert [record.getMessage() for record in caplog.records] == [
            "no H3 price for the duration 20"
        ]

    def test_the_window_is_the_one_the_data_names(self) -> None:
        rule = build_rule(facts_with(duration_max_seconds=8))

        assert rule.quote({"duration": 8}).expected_usd == pytest.approx(0.64)
        with pytest.raises(UnpriceableInputError, match=r"from 0\.92 to 8, got 9"):
            rule.quote({"duration": 9})


class TestReferenceImages:
    def test_four_square_references_stay_inside_the_included_tokens(self, rule: H3Rule) -> None:
        quote = rule.quote(
            {"duration": 5, "resolution": "768P", "reference_image_urls": SQUARE_REFERENCES}
        )

        assert quote.expected_usd == pytest.approx(0.40)
        assert quote.lines == (
            "5 s x $0.08 per second (768P) = $0.40",
            IMAGE_LINE,
            "reference tokens: 4096, 4096 included, 0 over = $0.00",
        )

    def test_the_fifth_reference_is_charged_by_the_token_beyond_the_included_ones(
        self, rule: H3Rule
    ) -> None:
        quote = rule.quote(
            {"duration": 5, "resolution": "768P", "reference_image_urls": SQUARE_REFERENCES_FIVE}
        )

        assert quote.expected_usd == pytest.approx(0.42048)
        assert quote.lines == (
            "5 s x $0.08 per second (768P) = $0.40",
            IMAGE_LINE,
            "reference tokens: 5120, 4096 included, 1024 over = $0.02048",
            "clip $0.40 + reference tokens $0.02048 = $0.42048",
        )

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"reference_image_urls": SQUARE_REFERENCES, "image_url": "@ref:f"}, 0.42016),
            (
                {
                    "reference_image_urls": SQUARE_REFERENCES,
                    "image_url": "@ref:f",
                    "middle_image_url": "@ref:g",
                    "end_image_url": "@ref:h",
                },
                0.46048,
            ),
            ({"reference_image_urls": SQUARE_REFERENCES[:3], "image_url": "a"}, 0.40),
            (
                {
                    "reference_image_urls": SQUARE_REFERENCES[:3],
                    "image_url": "a",
                    "end_image_url": "b",
                },
                0.41984,
            ),
            (
                {
                    "duration": 10,
                    "resolution": "1080P",
                    "reference_image_urls": SQUARE_REFERENCES_FIVE,
                },
                1.62048,
            ),
            ({"reference_image_urls": SQUARE_REFERENCES, "image_url": "  "}, 0.40),
            ({"reference_image_urls": SQUARE_REFERENCES, "image_url": None}, 0.40),
        ],
        ids=[
            "four references and a first frame",
            "four references and three frames",
            "three references and a first frame stay inside",
            "three references and two frames",
            "the longest clip at 1080P with five references",
            "a blank frame is no frame",
            "a null frame is no frame",
        ],
    )
    def test_frames_count_with_the_references_toward_the_included_tokens(
        self, rule: H3Rule, payload: Payload, expected: float
    ) -> None:
        assert rule.quote(payload).expected_usd == pytest.approx(expected)

    def test_frames_that_push_past_the_included_tokens_say_how_they_were_counted(
        self, rule: H3Rule
    ) -> None:
        quote = rule.quote(
            {
                "duration": 5,
                "resolution": "768P",
                "reference_image_urls": SQUARE_REFERENCES,
                "image_url": "@ref:f",
            }
        )

        assert quote.lines[1:] == (
            IMAGE_LINE,
            FRAME_LINE,
            "reference tokens: 5104, 4096 included, 1008 over = $0.02016",
            "clip $0.40 + reference tokens $0.02016 = $0.42016",
        )

    def test_frames_alone_are_charged_where_the_data_includes_fewer_tokens_than_they_hold(
        self,
    ) -> None:
        rule = build_rule(facts_with(reference_tokens_included=1000))

        quote = rule.quote({"duration": 5, "resolution": "768P", "image_url": "@ref:f"})

        assert quote.expected_usd == pytest.approx(0.40 + 8 * 0.02 / 1000)
        assert quote.lines[1:] == (
            FRAME_LINE,
            "reference tokens: 1008, 1000 included, 8 over = $0.00016",
            "clip $0.40 + reference tokens $0.00016 = $0.40016",
        )

    @pytest.mark.parametrize("references", [None, []])
    def test_no_references_add_no_working(self, rule: H3Rule, references: object) -> None:
        quote = rule.quote({"reference_image_urls": references})

        assert quote.lines[-1] == "5 s x $0.08 per second (768P) = $0.40"
        assert len(quote.lines) == 3

    def test_references_that_are_no_list_cannot_be_priced(self, rule: H3Rule) -> None:
        with pytest.raises(
            UnpriceableInputError, match=r"^reference_image_urls must be a list, got 'a'$"
        ):
            rule.quote({"reference_image_urls": "a"})

    @pytest.mark.parametrize("field", ["image_url", "middle_image_url", "end_image_url"])
    def test_a_frame_that_is_no_text_cannot_be_priced(self, rule: H3Rule, field: str) -> None:
        with pytest.raises(UnpriceableInputError, match=rf"^{field} must be a text, got "):
            rule.quote({field: ["a"]})

    def test_the_token_numbers_come_from_the_data(self) -> None:
        rule = build_rule(
            facts_with(
                reference_tokens_included=1000,
                reference_image_tokens=500,
                reference_image_tokens_by_shape=BELOW_SQUARE_TOKENS,
                usd_per_1000_reference_tokens=0.1,
            )
        )

        quote = rule.quote({"duration": 5, "reference_image_urls": ["a", "b", "c"]})

        assert quote.expected_usd == pytest.approx(0.40 + 0.05)
        assert quote.lines[-2:] == (
            "reference tokens: 1500, 1000 included, 500 over = $0.05",
            "clip $0.40 + reference tokens $0.05 = $0.45",
        )


class TestReferencesWithoutAPrice:
    @pytest.mark.parametrize(
        "payload",
        [
            {"reference_video_urls": ["@ref:v"]},
            {"reference_conditions": [{"type": "image", "url": "@ref:a"}]},
            {"reference_image_urls": ["@ref:a"], "reference_video_urls": ["@ref:v"]},
            {"reference_audio_urls": ["@ref:a"], "reference_video_urls": ["@ref:v"]},
        ],
        ids=["video", "ordered conditions", "images beside a video", "audio beside a video"],
    )
    def test_a_request_with_a_reference_the_page_gives_no_price_for_cannot_be_priced(
        self, rule: H3Rule, payload: Payload
    ) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match="can be read from the model page, so the request cannot be priced",
        ):
            rule.quote(payload)

    @pytest.mark.parametrize(
        ("name", "what"),
        [
            ("reference_video_urls", "reference videos"),
            ("reference_conditions", "reference_conditions"),
        ],
    )
    def test_the_message_names_the_field_that_made_it_unpriceable(
        self, rule: H3Rule, name: str, what: str
    ) -> None:
        with pytest.raises(UnpriceableInputError) as caught:
            rule.quote({name: ["x"]})

        assert str(caught.value).startswith(f"{name} is set, but no price for {what} can be read")

    def test_the_refusal_is_logged_as_a_warning(
        self, rule: H3Rule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_h3")

        with pytest.raises(UnpriceableInputError):
            rule.quote({"reference_video_urls": ["a"]})

        assert [record.getMessage() for record in caplog.records] == [
            "no H3 price for a request that holds reference_video_urls"
        ]

    @pytest.mark.parametrize(
        "name", ["reference_video_urls", "reference_audio_urls", "reference_conditions"]
    )
    @pytest.mark.parametrize("empty", [None, []])
    def test_an_empty_list_of_them_is_priced_as_if_it_were_left_out(
        self, rule: H3Rule, name: str, empty: object
    ) -> None:
        assert rule.quote({name: empty}).expected_usd == pytest.approx(0.40)

    def test_a_reference_that_is_no_list_cannot_be_priced(self, rule: H3Rule) -> None:
        with pytest.raises(
            UnpriceableInputError, match=r"^reference_video_urls must be a list, got 'a'$"
        ):
            rule.quote({"reference_video_urls": "a"})


class TestTokensByShape:
    def test_a_wide_picture_at_1080p_counts_the_measured_tokens(self, shaped_rule: H3Rule) -> None:
        payload = {"duration": 5, **WIDE, "reference_image_urls": SQUARE_REFERENCES[:3]}

        quote = shaped_rule.quote(payload)

        assert quote.expected_usd == pytest.approx(5 * 0.16 + (3 * 1824 - 4096) * 0.02 / 1000)
        assert quote.lines[1] == (
            "each reference image is counted at 1824 tokens, the figure measured for 16:9 at 1080P"
        )

    @pytest.mark.parametrize(("count", "over"), [(2, 0), (3, 1376), (5, 5024)])
    def test_the_measured_tokens_set_the_surcharge(
        self, shaped_rule: H3Rule, count: int, over: int
    ) -> None:
        payload = {"duration": 3, **WIDE, "reference_image_urls": SQUARE_REFERENCES_FIVE[:count]}

        quote = shaped_rule.quote(payload)

        assert quote.expected_usd == pytest.approx(3 * 0.16 + over * 0.02 / 1000)

    @pytest.mark.parametrize(
        ("shape", "named"),
        [
            ({"aspect_ratio": "16:9", "resolution": "768P"}, "16:9 at 768P"),
            ({"aspect_ratio": "9:16", "resolution": "1080P"}, "9:16 at 1080P"),
            ({"aspect_ratio": "1:1", "resolution": "1080P"}, "1:1 at 1080P"),
            ({"resolution": "1080P"}, "an unnamed aspect ratio at 1080P"),
        ],
    )
    def test_any_other_shape_counts_the_largest_measured_figure_and_says_so(
        self, shaped_rule: H3Rule, shape: Payload, named: str
    ) -> None:
        payload = {"duration": 5, **shape, "reference_image_urls": SQUARE_REFERENCES_FIVE}

        quote = shaped_rule.quote(payload)

        assert quote.lines[1] == (
            "each reference image is counted at 1824 tokens, the largest figure measured for "
            f"any shape; none for {named} (UNTESTED)"
        )

    def test_the_largest_figure_of_several_is_the_bound(self) -> None:
        table = {"16:9/1080P": 1500, "9:16/768P": 2000, "1:1/480P": 1200}
        rule = build_rule(facts_with(reference_image_tokens_by_shape=table))

        quote = rule.quote({"duration": 5, "reference_image_urls": SQUARE_REFERENCES_FIVE})

        assert quote.expected_usd == pytest.approx(0.40 + (5 * 2000 - 4096) * 0.02 / 1000)

    def test_a_table_below_the_square_figure_leaves_the_page_figure(self) -> None:
        rule = build_rule(facts_with(reference_image_tokens_by_shape=BELOW_SQUARE))

        quote = rule.quote({"duration": 5, "reference_image_urls": SQUARE_REFERENCES_FIVE})

        assert IMAGE_LINE in quote.lines

    def test_the_measured_row_is_listed_in_place_of_the_square_one(
        self, shaped_rule: H3Rule
    ) -> None:
        quote = shaped_rule.quote({"duration": 5, **WIDE, "reference_image_urls": ["@ref:a"]})

        assert "toy:reference_image_tokens_by_shape" in fact_ids(quote)
        assert "toy:reference_image_tokens" not in fact_ids(quote)

    def test_a_table_that_is_no_table_of_numbers_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match="must hold a table of numbers"):
            build_rule(facts_with(reference_image_tokens_by_shape=1824))


CLIP = "https://v3.fal.media/files/zebra/line.wav"
OTHER = "https://v3.fal.media/files/zebra/other.wav"
AUDIO_LIMIT = (
    "reference audio: 15 s (its length is not known beforehand, so the combined limit is "
    "counted) x about 80 tokens per second = 1200 tokens"
)


def with_audio(clips: list[object], **fields: object) -> Payload:
    return {"duration": 5, "reference_audio_urls": clips, **fields}


class TestReferenceAudio:
    def test_ten_seconds_of_audio_add_800_tokens(self) -> None:
        quote = build_rule(known={CLIP: 10}).quote(with_audio([CLIP]))

        assert quote.lines[-2:] == (
            "reference audio: 10 s (measured at upload) x about 80 tokens per second = 800 tokens",
            "reference tokens: 800, 4096 included, 0 over = $0.00",
        )
        assert quote.expected_usd == pytest.approx(0.40)

    def test_audio_past_the_included_tokens_is_paid_for(self) -> None:
        payload = with_audio([CLIP], reference_image_urls=SQUARE_REFERENCES)

        rule = build_rule(facts_with(reference_image_tokens_by_shape=BELOW_SQUARE), {CLIP: 10})

        quote = rule.quote(payload)

        assert quote.lines[-2] == "reference tokens: 4896, 4096 included, 800 over = $0.016"
        assert quote.expected_usd == pytest.approx(0.40 + 0.016)

    def test_the_clips_are_added_together(self) -> None:
        quote = build_rule(known={CLIP: 4, OTHER: 6.5}).quote(with_audio([CLIP, OTHER]))

        assert "reference audio: 10.5 s (measured at upload)" in quote.lines[-2]
        assert quote.lines[-1] == "reference tokens: 840, 4096 included, 0 over = $0.00"

    def test_audio_of_unknown_length_counts_the_combined_limit(self) -> None:
        payload = with_audio([CLIP], reference_image_urls=SQUARE_REFERENCES)

        quote = build_rule(facts_with(reference_image_tokens_by_shape=BELOW_SQUARE)).quote(payload)

        assert AUDIO_LIMIT in quote.lines
        assert quote.expected_usd == pytest.approx(0.40 + 1.2 * 0.02)

    def test_one_clip_of_unknown_length_counts_the_limit_for_all(self) -> None:
        quote = build_rule(known={CLIP: 2}).quote(with_audio([CLIP, OTHER]))

        assert AUDIO_LIMIT in quote.lines

    @pytest.mark.parametrize("junk", [0, -4, "10", float("nan"), True])
    def test_a_length_that_is_no_positive_number_counts_the_limit(self, junk: object) -> None:
        quote = build_rule(known={CLIP: junk}).quote(with_audio([CLIP]))

        assert AUDIO_LIMIT in quote.lines

    def test_a_clip_that_is_no_text_counts_the_limit(self) -> None:
        quote = build_rule(known={CLIP: 3}).quote(with_audio([{"url": CLIP}]))

        assert AUDIO_LIMIT in quote.lines

    def test_the_lengths_are_looked_up_by_the_addresses_of_the_clips(self) -> None:
        lengths = Measured({CLIP: 3, OTHER: 3})

        H3Rule(toy_model("video", "h3", h3_facts()), lengths).quote(with_audio([CLIP, OTHER]))

        assert lengths.asked == [CLIP, OTHER]

    def test_measured_audio_reads_the_rate_but_not_the_limit(self) -> None:
        rows = fact_ids(build_rule(known={CLIP: 10}).quote(with_audio([CLIP])))

        assert "toy:reference_audio_tokens_per_second" in rows
        assert "toy:reference_audio_max_seconds" not in rows

    def test_audio_of_unknown_length_reads_the_limit(self) -> None:
        rows = fact_ids(build_rule().quote(with_audio([CLIP])))

        assert {"toy:reference_audio_max_seconds", "toy:reference_audio_tokens_per_second"} <= set(
            rows
        )

    def test_the_rate_comes_from_the_data(self) -> None:
        rule = build_rule(
            facts_with(
                reference_audio_tokens_per_second=200,
                reference_image_tokens_by_shape=BELOW_SQUARE,
            ),
            {CLIP: 10},
        )

        quote = rule.quote(with_audio([CLIP], reference_image_urls=SQUARE_REFERENCES))

        assert quote.expected_usd == pytest.approx(0.40 + 2 * 0.02)

    def test_the_limit_comes_from_the_data(self) -> None:
        quote = build_rule(facts_with(reference_audio_max_seconds=5)).quote(with_audio([CLIP]))

        assert "= 400 tokens" in quote.lines[-2]

    def test_plain_h3_still_refuses_reference_audio(self) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match=r"^reference_audio_urls is set, but no price for reference audio can be read",
        ):
            plain_rule().quote({"reference_audio_urls": [CLIP]})

    def test_the_shipped_rate_is_the_page_s(self, shipped_rule: H3Rule) -> None:
        quote = shipped_rule.quote(with_audio([CLIP], reference_image_urls=SQUARE_REFERENCES))

        # Four images at the largest measured 1,824 and the 15 s limit as 1,200 audio tokens.
        assert quote.expected_usd == pytest.approx(0.40 + (4 * 1824 + 1200 - 4096) * 0.02 / 1000)


class TestRowsRead:
    @pytest.mark.parametrize(
        ("payload", "rows"),
        [
            (
                {"duration": 5, "resolution": "480P"},
                [
                    "toy:duration_max_seconds",
                    "toy:duration_min_seconds",
                    "toy:usd_per_second.480P",
                ],
            ),
            (
                {},
                [
                    "toy:default_duration_seconds",
                    "toy:default_resolution",
                    "toy:usd_per_second.768P",
                ],
            ),
            (
                {"duration": 5, "resolution": "768P", "image_url": "a"},
                [
                    "toy:duration_max_seconds",
                    "toy:duration_min_seconds",
                    "toy:usd_per_second.768P",
                ],
            ),
            (
                {"duration": 5, "resolution": "768P", "reference_image_urls": ["a"]},
                [
                    "toy:duration_max_seconds",
                    "toy:duration_min_seconds",
                    "toy:frame_tokens",
                    "toy:reference_image_tokens",
                    "toy:reference_tokens_included",
                    "toy:usd_per_1000_reference_tokens",
                    "toy:usd_per_second.768P",
                ],
            ),
        ],
        ids=[
            "a named resolution and a duration",
            "both defaults",
            "a first frame inside the included tokens reads no token row",
            "a reference reads the token rows",
        ],
    )
    def test_only_the_rows_that_decided_the_price_are_listed(
        self, rule: H3Rule, payload: Payload, rows: list[str]
    ) -> None:
        assert fact_ids(rule.quote(payload)) == rows


class TestBuildingFromData:
    @pytest.mark.parametrize(
        "name",
        [
            "default_resolution",
            "default_duration_seconds",
            "duration_min_seconds",
            "duration_max_seconds",
            "usd_per_1000_reference_tokens",
            "reference_image_tokens",
            "frame_tokens",
            "reference_audio_tokens_per_second",
            "reference_audio_max_seconds",
        ],
    )
    def test_each_single_fact_is_needed(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"the model toy has no fact '{name}'"):
            build_rule(facts_without(name))

    @pytest.mark.parametrize(
        "facts",
        [facts_without("reference_tokens_included"), h3_facts() | h3_plain_facts()],
        ids=["neither", "both"],
    )
    def test_references_are_priced_one_way_only(self, facts: dict[str, object]) -> None:
        with pytest.raises(
            ModelDataError,
            match="the model toy must price its references one way, by the fact "
            "reference_tokens_included or by the fact reference_images_free",
        ):
            build_rule(facts)

    def test_a_default_resolution_without_a_rate_is_refused(self) -> None:
        with pytest.raises(
            ModelDataError, match="toy:default_resolution names '240P', which has no rate"
        ):
            build_rule(facts_with(default_resolution="240P"))

    def test_a_model_without_any_rate_is_refused(self) -> None:
        facts = {name: value for name, value in h3_facts().items() if "usd_per_second" not in name}

        with pytest.raises(ModelDataError, match="names '768P', which has no rate"):
            build_rule(facts)

    @pytest.mark.parametrize("duration", [0.92, 15])
    def test_a_default_duration_on_an_edge_of_the_window_is_accepted(self, duration: float) -> None:
        rule = build_rule(facts_with(default_duration_seconds=duration))

        assert rule.quote({}).expected_usd == pytest.approx(duration * 0.08)

    @pytest.mark.parametrize("duration", [0.5, 16])
    def test_a_default_duration_outside_the_window_is_refused(self, duration: float) -> None:
        with pytest.raises(
            ModelDataError,
            match="the default duration of toy lies outside "
            "toy:duration_min_seconds to toy:duration_max_seconds",
        ):
            build_rule(facts_with(default_duration_seconds=duration))

    @pytest.mark.parametrize(
        ("name", "value", "wanted"),
        [
            ("usd_per_second.768P", "dear", "a number"),
            ("usd_per_second.768P", {"a": 1}, "a number"),
            ("default_duration_seconds", "five", "a number"),
            ("duration_min_seconds", "short", "a number"),
            ("duration_max_seconds", "long", "a number"),
            ("reference_tokens_included", "many", "a number"),
            ("usd_per_1000_reference_tokens", "dear", "a number"),
            ("reference_image_tokens", "some", "a number"),
            ("frame_tokens", "some", "a number"),
            ("reference_audio_tokens_per_second", "about 80", "a number"),
            ("reference_audio_max_seconds", "short", "a number"),
            ("default_resolution", 768, "a text"),
        ],
    )
    def test_a_fact_of_the_wrong_shape_is_refused(
        self, name: str, value: object, wanted: str
    ) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold {wanted}"):
            build_rule(facts_with(**{name: value}))


def plain_rule(**changes: object) -> H3Rule:
    return H3Rule(toy_model("video", "h3", h3_plain_facts() | changes))


FIVE = [f"@ref:p{n}" for n in range(5)]


class TestPlainH3References:
    @pytest.mark.parametrize("count", [1, 3, 5])
    def test_up_to_five_reference_images_are_free(self, count: int) -> None:
        quote = plain_rule().quote({"duration": 5, "reference_image_urls": FIVE[:count]})

        assert quote.expected_usd == pytest.approx(5 * 0.13)
        assert quote.lines[-1] == f"reference images: {count}, 5 free, 0 over x $0.08 = $0.00"

    @pytest.mark.parametrize(("count", "extra"), [(6, 0.08), (8, 0.24), (12, 0.56)])
    def test_each_image_past_the_free_ones_costs_the_flat_price(
        self, count: int, extra: float
    ) -> None:
        images = [f"@ref:p{n}" for n in range(count)]

        quote = plain_rule().quote(
            {"duration": 5, "resolution": "768P", "reference_image_urls": images}
        )

        assert quote.expected_usd == pytest.approx(5 * 0.06 + extra)
        assert quote.lines[-1] == f"clip $0.30 + reference images ${extra:g} = ${0.30 + extra:g}"

    @pytest.mark.parametrize("frame", ["image_url", "middle_image_url", "end_image_url"])
    def test_a_frame_image_costs_nothing_and_says_nothing(self, frame: str) -> None:
        quote = plain_rule().quote({"duration": 5, frame: "@ref:a"})

        assert quote.expected_usd == pytest.approx(0.65)
        assert quote.lines == ("resolution 2K (not given)", "5 s x $0.13 per second (2K) = $0.65")

    def test_a_request_without_images_reads_no_image_row(self) -> None:
        assert fact_ids(plain_rule().quote({"duration": 5, "resolution": "4K"})) == [
            "toy:duration_max_seconds",
            "toy:duration_min_seconds",
            "toy:usd_per_second.4K",
        ]

    def test_a_request_with_images_reads_both_image_rows(self) -> None:
        quote = plain_rule().quote({"duration": 5, "reference_image_urls": ["@ref:a"]})

        assert {"toy:reference_images_free", "toy:usd_per_extra_reference_image"} <= set(
            fact_ids(quote)
        )

    def test_a_reference_video_is_refused_as_on_h3_max(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^reference_video_urls is set, but"):
            plain_rule().quote({"reference_video_urls": ["@ref:v"]})

    @pytest.mark.parametrize("name", ["reference_images_free", "usd_per_extra_reference_image"])
    def test_an_image_price_that_is_no_number_is_refused(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold a number"):
            plain_rule(**{name: "some"})

    def test_the_extra_image_price_is_needed(self) -> None:
        facts = h3_plain_facts()
        del facts["usd_per_extra_reference_image"]

        with pytest.raises(ModelDataError, match="has no fact 'usd_per_extra_reference_image'"):
            H3Rule(toy_model("video", "h3", facts))


@pytest.fixture(scope="module")
def shipped_rule() -> H3Rule:
    return H3Rule(Models.load().models["h3-max"])


class TestShippedPrices:
    @pytest.mark.parametrize(
        ("resolution", "per_second"), [("480P", 0.05), ("768P", 0.08), ("1080P", 0.16)]
    )
    def test_a_second_costs_the_list_rate_of_the_model_page(
        self, shipped_rule: H3Rule, resolution: str, per_second: float
    ) -> None:
        quote = shipped_rule.quote({"duration": 1, "resolution": resolution})

        assert quote.expected_usd == pytest.approx(per_second)

    @pytest.mark.parametrize(
        ("resolution", "october", "november"),
        [("480P", 0.0325, 0.035), ("768P", 0.052, 0.056), ("1080P", 0.104, 0.112)],
    )
    def test_the_rate_is_never_below_the_promotions_of_the_page(
        self, shipped_rule: H3Rule, resolution: str, october: float, november: float
    ) -> None:
        quote = shipped_rule.quote({"duration": 1, "resolution": resolution})

        assert quote.expected_usd > max(october, november)

    @pytest.mark.parametrize(("count", "over"), [(4, 3200), (5, 5024)])
    def test_references_of_an_unnamed_shape_cost_the_largest_measured_tokens(
        self, shipped_rule: H3Rule, count: int, over: int
    ) -> None:
        payload = {"duration": 5, "reference_image_urls": SQUARE_REFERENCES_FIVE[:count]}

        assert shipped_rule.quote(payload).expected_usd == pytest.approx(0.40 + over * 0.02 / 1000)

    def test_the_defaults_are_those_of_the_model_page(self, shipped_rule: H3Rule) -> None:
        assert shipped_rule.quote({}).expected_usd == pytest.approx(5 * 0.08)

    def test_a_wide_take_at_1080p_costs_what_its_measured_tokens_bill(
        self, shipped_rule: H3Rule
    ) -> None:
        payload = {"duration": 3, **WIDE, "reference_image_urls": SQUARE_REFERENCES_FIVE}

        assert shipped_rule.quote(payload).expected_usd == pytest.approx(0.58048)

    def test_the_window_is_the_one_of_the_model_page(self, shipped_rule: H3Rule) -> None:
        assert shipped_rule.quote({"duration": 0.92}).expected_usd == pytest.approx(0.92 * 0.08)
        with pytest.raises(UnpriceableInputError):
            shipped_rule.quote({"duration": 0.9})
        with pytest.raises(UnpriceableInputError):
            shipped_rule.quote({"duration": 15.5})


@pytest.fixture(scope="module")
def shipped_plain() -> H3Rule:
    return H3Rule(Models.load().models["h3"])


class TestShippedPlainPrices:
    @pytest.mark.parametrize(
        ("resolution", "per_second"), [("480P", 0.05), ("768P", 0.06), ("2K", 0.13), ("4K", 0.16)]
    )
    def test_a_second_costs_the_rate_of_the_model_page(
        self, shipped_plain: H3Rule, resolution: str, per_second: float
    ) -> None:
        quote = shipped_plain.quote({"duration": 5, "resolution": resolution})

        assert quote.expected_usd == pytest.approx(5 * per_second)

    def test_the_defaults_are_those_of_the_model_page(self, shipped_plain: H3Rule) -> None:
        assert shipped_plain.quote({}).expected_usd == pytest.approx(5 * 0.13)

    def test_the_sixth_reference_image_costs_the_page_price(self, shipped_plain: H3Rule) -> None:
        images = [f"@ref:p{n}" for n in range(6)]

        quote = shipped_plain.quote({"duration": 5, "reference_image_urls": images})

        assert quote.expected_usd == pytest.approx(5 * 0.13 + 0.08)

    def test_the_window_runs_from_five_to_fifteen_seconds(self, shipped_plain: H3Rule) -> None:
        assert shipped_plain.quote({"duration": 15}).expected_usd == pytest.approx(15 * 0.13)
        for outside in (4, 16):
            with pytest.raises(UnpriceableInputError):
                shipped_plain.quote({"duration": outside})
