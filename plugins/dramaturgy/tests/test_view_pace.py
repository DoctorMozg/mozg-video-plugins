"""The pace of a voice and the limits of a lip-sync clip, as the views read them."""

from __future__ import annotations

import pytest
from dramakit.catalog import Catalog
from dramakit.subject import Unavailable
from dramakit.view_pace import (
    LipSyncLimits,
    Pace,
    limits_of,
    limits_or_reason,
    pace_of,
    pace_or_reason,
    pair,
)
from fixtures_package import MakeSubject

VOICE = Pace("voice-a@1", "tempo.eleven_v3", pooled=2.0, slow=1.0)
LIMITS = LipSyncLimits(
    "gen-a@1", floor_s=1.8, words_per_window=20.0, rate_id="lipsync.words_per_15s"
)


class TestPace:
    def test_a_line_takes_its_words_over_the_pooled_rate_and_over_the_slow_end(self) -> None:
        assert VOICE.seconds(6) == 3.0
        assert VOICE.slow_seconds(6) == 6.0

    def test_the_ratio_is_the_seconds_over_the_window_at_each_rate(self) -> None:
        assert VOICE.ratio(6, 4) == 0.75
        assert VOICE.slow_ratio(6, 4) == 1.5

    def test_a_rate_that_is_no_band_has_no_slow_end(self) -> None:
        single = Pace("voice-a@1", "tempo.eleven_v3", pooled=2.0, slow=None)

        assert single.slow_seconds(6) is None
        assert single.slow_ratio(6, 4) is None
        assert single.sentence() == "Rate tempo.eleven_v3 of voice-a@1: 2 words per second."

    def test_the_sentence_names_the_row_the_voice_and_both_rates(self) -> None:
        assert VOICE.sentence() == (
            "Rate tempo.eleven_v3 of voice-a@1: 2 words per second, 1 at the slow end of its band."
        )

    @pytest.mark.parametrize("window", [0, -1])
    def test_a_window_with_no_length_is_refused(self, window: float) -> None:
        with pytest.raises(ValueError, match="slot_s"):
            VOICE.ratio(6, window)

    def test_the_pace_is_read_from_the_voice_the_brief_names(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        row = shipped_catalog.rates.get("tempo.eleven_v3")

        pace = pace_of(make_subject())

        assert (pace.voice, pace.rate_id) == ("eleven_v3@1", "tempo.eleven_v3")
        assert (pace.pooled, pace.slow) == (row.number, row.low)

    def test_a_brief_that_names_no_voice_has_no_pace(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="voice profile"):
            pace_of(make_subject({"brief.voice_profile": None}))


class TestCells:
    def test_the_seconds_are_shown_at_the_pooled_rate_and_at_the_slow_end(self) -> None:
        assert VOICE.seconds_cell(6) == "3.0 / 6.0"

    def test_the_ratio_is_shown_at_both_rates_to_two_places(self) -> None:
        assert VOICE.ratio_cell(6, 4) == "0.75 / 1.50"

    def test_a_line_with_no_window_has_no_ratio_to_show(self) -> None:
        assert VOICE.ratio_cell(6, None) == ""

    def test_a_rate_that_is_no_band_shows_the_pooled_figure_alone(self) -> None:
        single = Pace("voice-a@1", "tempo.eleven_v3", pooled=2.0, slow=None)

        assert (single.seconds_cell(6), single.ratio_cell(6, 4)) == ("3.0", "0.75")


class TestLipSyncLimits:
    @pytest.mark.parametrize(("window", "words"), [(4, 5), (15, 20), (3, 4), (0.5, 0), (30, 40)])
    def test_the_budget_is_the_top_of_the_band_scaled_to_the_clip_and_rounded_down(
        self, window: float, words: int
    ) -> None:
        assert LIMITS.budget(window) == words

    def test_words_and_seconds_inside_the_limits_fit(self) -> None:
        assert LIMITS.room(5, 1.8, 4) == (
            "5 of 5 words, fits; 1.8 s against the 1.8 s minimum, fits"
        )

    def test_too_many_words_are_over_and_a_short_voice_is_under(self) -> None:
        assert LIMITS.room(6, 1.2, 4) == (
            "6 of 5 words, OVER; 1.2 s against the 1.8 s minimum, UNDER"
        )

    def test_the_sentence_names_the_generator_the_floor_and_the_row(self) -> None:
        assert LIMITS.sentence() == (
            "Lip-sync limits of gen-a@1: a voice of at least 1.8 s and at most 20 words per "
            "15 s (lipsync.words_per_15s)."
        )

    def test_the_limits_are_read_from_the_generator_the_brief_names(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        generator = shipped_catalog.profiles.generator("seedance-2.5", 1)

        limits = limits_of(make_subject())

        assert limits.generator == "seedance-2.5@1"
        assert limits.floor_s == generator.audio_min_s
        assert limits.words_per_window == generator.lipsync_words.band[1]
        assert limits.rate_id == "lipsync.words_per_15s"

    def test_a_brief_that_names_no_generator_has_no_limits(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="generator profile"):
            limits_of(make_subject({"brief.generator_profile": None}))


class TestOrReason:
    def test_a_brief_that_names_a_voice_gives_its_pace(self, make_subject: MakeSubject) -> None:
        subject = make_subject()

        assert pace_or_reason(subject) == pace_of(subject)

    def test_a_brief_that_names_no_voice_gives_the_reason_and_does_not_raise(
        self, make_subject: MakeSubject
    ) -> None:
        reason = pace_or_reason(make_subject({"brief.voice_profile": None}))

        assert isinstance(reason, Unavailable)
        assert str(reason) == "the brief names no voice profile"

    def test_a_brief_that_names_a_generator_gives_its_limits(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert limits_or_reason(subject) == limits_of(subject)

    def test_a_brief_that_names_no_generator_gives_the_reason_and_does_not_raise(
        self, make_subject: MakeSubject
    ) -> None:
        reason = limits_or_reason(make_subject({"brief.generator_profile": None}))

        assert isinstance(reason, Unavailable)
        assert str(reason) == "the brief names no generator profile"


class TestPair:
    @pytest.mark.parametrize(
        ("pooled", "slow", "digits", "shown"),
        [(8.13, 11.6, 1, "8.1 / 11.6"), (0.81, 1.163, 2, "0.81 / 1.16"), (0.8, None, 2, "0.80")],
    )
    def test_the_figure_at_each_rate_is_shown_to_the_digits_asked(
        self, pooled: float, slow: float | None, digits: int, shown: str
    ) -> None:
        assert pair(pooled, slow, digits) == shown
