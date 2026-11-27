"""The H3 Max edit price rules: an inserted scene by its generated seconds, an extension whole."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import Measured, extend_facts, fact_ids, insert_facts, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_h3_edit import ExtendRule, InsertRule
from falkit.models import ModelDataError, Models

SOURCE = "https://v3.fal.media/files/zebra/take.mp4"
PHOTO = "https://v3.fal.media/files/zebra/face.png"
CLIP = "https://v3.fal.media/files/zebra/move.mp4"
VOICE = "https://v3.fal.media/files/zebra/line.wav"


def insert_rule(**changes: object) -> InsertRule:
    return InsertRule(toy_model("video", "h3_insert", insert_facts() | changes))


def extend_rule(known: dict[str, object] | None = None, **changes: object) -> ExtendRule:
    model = toy_model("video", "h3_extend", extend_facts() | changes)
    return ExtendRule(model, None if known is None else Measured(known))


def insert(**fields: object) -> dict[str, object]:
    return {"video_url": SOURCE, "start_time": 2, "resume_time": 4, "prompt": "a door", **fields}


def extend(**fields: object) -> dict[str, object]:
    return {"video_url": SOURCE, "prompt": "she walks on", **fields}


def without(facts: dict[str, object], name: str) -> dict[str, object]:
    return {key: value for key, value in facts.items() if key != name}


class TestInsertScene:
    @pytest.mark.parametrize(
        ("seconds", "resolution", "expected"),
        [
            (5, "480p", 0.25),
            (5, "768p", 0.3),
            (10, "768p", 0.6),
            (13, "480p", 0.65),
            (7.5, "768p", 0.45),
        ],
    )
    def test_the_generated_seconds_are_priced_at_the_rate_of_the_resolution(
        self, seconds: float, resolution: str, expected: float
    ) -> None:
        quote = insert_rule().quote(insert(duration=seconds, resolution=resolution))

        assert quote.expected_usd == pytest.approx(expected)

    def test_no_duration_is_the_default_scene(self) -> None:
        assert insert_rule().quote(insert()).expected_usd == pytest.approx(0.3)

    def test_the_default_resolution_comes_from_the_data(self) -> None:
        assert insert_rule(default_resolution="480p").quote(insert()).expected_usd == pytest.approx(
            0.25
        )

    def test_the_source_and_the_times_of_the_cut_do_not_change_the_price(self) -> None:
        short = insert_rule().quote(insert(start_time=1.625, resume_time=2.625)).expected_usd
        long = insert_rule().quote(insert(start_time=30, resume_time=60)).expected_usd

        assert short == long == pytest.approx(0.3)

    @pytest.mark.parametrize("seconds", [4.99, 13.01, 0, -5, "5", True, None])
    def test_a_duration_outside_the_window_is_refused(self, seconds: object) -> None:
        payload = insert(duration=seconds)
        if seconds is None:
            payload["duration"] = "auto"

        with pytest.raises(UnpriceableInputError, match=r"duration must be a number of seconds"):
            insert_rule().quote(payload)

    @pytest.mark.parametrize("resolution", ["1080p", "768P", "2K"])
    def test_a_resolution_without_a_rate_is_refused(self, resolution: str) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the priced ones are 480p, 768p"):
            insert_rule().quote(insert(resolution=resolution))

    def test_the_line_says_the_source_is_not_billed(self) -> None:
        quote = insert_rule().quote(insert(duration=10, resolution="480p"))

        assert quote.lines == (
            "generated scene 10 s x $0.05 per second (480p) = $0.50; "
            "the source around it is not billed",
        )

    def test_the_rows_read_are_the_rate_and_the_window(self) -> None:
        quote = insert_rule().quote(insert(duration=6, resolution="768p"))

        assert fact_ids(quote) == [
            "toy:duration_max_seconds",
            "toy:duration_min_seconds",
            "toy:usd_per_second.768p",
        ]


class TestInsertReferences:
    @pytest.mark.parametrize(
        ("images", "expected"), [(1, 0.3), (4, 0.3), (5, 0.32048), (8, 0.38192)]
    )
    def test_reference_images_past_the_included_tokens_are_added(
        self, images: int, expected: float
    ) -> None:
        quote = insert_rule().quote(insert(reference_image_urls=[PHOTO] * images))

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_line_shows_the_tokens_over(self) -> None:
        quote = insert_rule().quote(insert(reference_image_urls=[PHOTO] * 5))

        assert quote.lines[-2:] == (
            "reference tokens: 5 images x 1024, 4096 included, 1024 over = $0.02048",
            "scene $0.30 + reference tokens $0.02048 = $0.32048",
        )

    def test_the_token_rows_are_read_only_when_there_are_images(self) -> None:
        plain = fact_ids(insert_rule().quote(insert()))
        with_images = fact_ids(insert_rule().quote(insert(reference_image_urls=[PHOTO])))

        assert "toy:reference_image_tokens" not in plain
        assert {
            "toy:reference_image_tokens",
            "toy:reference_tokens_included",
            "toy:usd_per_1000_reference_tokens",
        } <= set(with_images)

    def test_the_token_figures_come_from_the_data(self) -> None:
        rule = insert_rule(reference_image_tokens=2048, usd_per_1000_reference_tokens=0.1)

        assert rule.quote(insert(reference_image_urls=[PHOTO] * 3)).expected_usd == pytest.approx(
            0.3 + 2048 * 0.1 / 1000
        )

    def test_a_reference_video_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"no price for reference videos"):
            insert_rule().quote(insert(reference_video_urls=[CLIP]))

    def test_an_empty_list_of_reference_videos_is_no_reference(self) -> None:
        assert insert_rule().quote(insert(reference_video_urls=[])).expected_usd == pytest.approx(
            0.3
        )


class TestExtendWhole:
    @pytest.mark.parametrize(
        ("source", "added", "resolution", "expected"),
        [
            (10, 5, "768P", 1.2),
            (10, 5, "480P", 0.75),
            (10, 5, "1080P", 2.4),
            (10, 5, "2K", 4.8),
            (1.625, 0.71, "768P", 0.1868),
            (60, 15, "768P", 6.0),
        ],
    )
    def test_the_source_and_the_new_footage_are_priced_together(
        self, source: float, added: float, resolution: str, expected: float
    ) -> None:
        rule = extend_rule({SOURCE: source})

        quote = rule.quote(extend(duration=added, resolution=resolution))

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_output_named_extended_is_the_default(self) -> None:
        rule = extend_rule({SOURCE: 10})

        assert (
            rule.quote(extend()).expected_usd == rule.quote(extend(output="extended")).expected_usd
        )

    def test_the_default_output_comes_from_the_data(self) -> None:
        rule = extend_rule({SOURCE: 10}, default_output="continuation")

        assert rule.quote(extend()).expected_usd == pytest.approx((1.625 + 5) * 0.08)

    def test_a_source_nobody_measured_is_counted_at_the_limit(self) -> None:
        quote = extend_rule().quote(extend(duration=5))

        assert quote.expected_usd == pytest.approx(65 * 0.08)
        assert (
            "the length of the source video is not known beforehand, so the limit of 60 s "
            "is counted"
        ) in quote.lines

    @pytest.mark.parametrize("junk", [0, -3, "12", float("nan"), True])
    def test_a_length_that_is_no_positive_number_counts_the_limit(self, junk: object) -> None:
        assert extend_rule({SOURCE: junk}).quote(extend()).expected_usd == pytest.approx(65 * 0.08)

    @pytest.mark.parametrize("seconds", [1.6, 60.01, 90])
    def test_a_source_outside_the_window_is_refused(self, seconds: float) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the model takes 1\.625 to 60 s"):
            extend_rule({SOURCE: seconds}).quote(extend())

    @pytest.mark.parametrize("seconds", [1.625, 60])
    def test_the_ends_of_the_source_window_are_inside_it(self, seconds: float) -> None:
        quote = extend_rule({SOURCE: seconds}).quote(extend(duration=5))

        assert quote.expected_usd == pytest.approx((seconds + 5) * 0.08)

    def test_the_line_shows_both_parts(self) -> None:
        quote = extend_rule({SOURCE: 10}).quote(extend(duration=5, resolution="768P"))

        assert quote.lines == (
            "output extended: the source and the new footage are counted together",
            "source video: 10 s, measured",
            "10 s kept + 5 s new = 15 s x $0.08 per second (768P) = $1.20",
        )


class TestExtendContinuation:
    @pytest.mark.parametrize(("added", "expected"), [(5, 0.53), (0.71, 0.1868), (15, 1.33)])
    def test_only_the_repeat_and_the_new_footage_are_counted(
        self, added: float, expected: float
    ) -> None:
        rule = extend_rule({SOURCE: 50})

        quote = rule.quote(extend(output="continuation", duration=added))

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_source_length_is_not_asked(self) -> None:
        lengths = Measured({SOURCE: 50})
        rule = ExtendRule(toy_model("video", "h3_extend", extend_facts()), lengths)

        rule.quote(extend(output="continuation"))

        assert lengths.asked == []

    def test_the_repeat_comes_from_the_data(self) -> None:
        rule = extend_rule(continuation_repeat_seconds=2)

        assert rule.quote(extend(output="continuation")).expected_usd == pytest.approx(7 * 0.08)

    def test_an_output_with_no_price_is_refused(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"output 'loop' has no price"):
            extend_rule({SOURCE: 10}).quote(extend(output="loop"))


class TestExtendRefusals:
    @pytest.mark.parametrize("seconds", [0.7, 15.01, "5", None])
    def test_a_duration_outside_the_window_is_refused(self, seconds: object) -> None:
        payload = extend(duration=seconds)
        if seconds is None:
            payload["duration"] = [5]

        with pytest.raises(UnpriceableInputError, match=r"from 0\.71 to 15"):
            extend_rule({SOURCE: 10}).quote(payload)

    def test_a_lowercase_resolution_has_no_rate(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"resolution '768p' has no price"):
            extend_rule({SOURCE: 10}).quote(extend(resolution="768p"))

    def test_reference_audio_cannot_be_priced_yet(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"reference_audio_urls is set"):
            extend_rule({SOURCE: 10}).quote(extend(reference_audio_urls=[VOICE]))

    def test_a_refusal_is_logged_as_a_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_h3_edit")

        with pytest.raises(UnpriceableInputError):
            extend_rule({SOURCE: 90}).quote(extend())

        assert [record.getMessage() for record in caplog.records] == [
            "no H3 Max extend price for a source of 90 s"
        ]


class TestData:
    def test_a_default_resolution_without_a_rate_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match=r"names '1080p', which has no rate"):
            insert_rule(default_resolution="1080p")

    def test_a_default_duration_outside_the_window_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match=r"default duration of toy lies outside"):
            insert_rule(default_duration_seconds=20)

    def test_a_default_output_the_rule_does_not_know_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match=r"must name extended or continuation"):
            extend_rule(default_output="loop")

    @pytest.mark.parametrize(
        "name",
        ["reference_tokens_included", "usd_per_1000_reference_tokens", "reference_image_tokens"],
    )
    def test_an_insert_model_needs_its_token_rows(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=rf"has no fact '{name}'"):
            InsertRule(toy_model("video", "h3_insert", without(insert_facts(), name)))

    @pytest.mark.parametrize(
        "name",
        [
            "default_output",
            "continuation_repeat_seconds",
            "source_min_seconds",
            "source_max_seconds",
        ],
    )
    def test_an_extend_model_needs_its_output_rows(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=rf"has no fact '{name}'"):
            ExtendRule(toy_model("video", "h3_extend", without(extend_facts(), name)))

    def test_a_row_that_is_no_number_fails_when_the_rule_is_built(self) -> None:
        with pytest.raises(ModelDataError, match=r"must hold a number"):
            extend_rule(continuation_repeat_seconds="short")


class TestShippedInsertTokens:
    @pytest.mark.parametrize(("images", "over"), [(2, 0), (3, 1376), (5, 5024)])
    def test_each_reference_image_counts_at_least_the_largest_measured_tokens(
        self, images: int, over: int
    ) -> None:
        rule = InsertRule(Models.load().models["h3-max-insert"])

        quote = rule.quote(insert(reference_image_urls=[PHOTO] * images))

        assert quote.expected_usd >= 5 * 0.06 + over * 0.02 / 1000 - 1e-9
        assert any("(UNTESTED for insert)" in line for line in quote.lines) is (images > 0)
