"""Spans of voice from synthetic level envelopes and from synthetic sound."""

from __future__ import annotations

import numpy as np
import pytest
from dvrkit.vocal_activity import (
    BELOW_LOUD_DB,
    FLOOR_DBFS,
    LOCAL_BELOW_DB,
    LOCAL_REACH_S,
    MERGE_GAP_S,
    MIN_SPAN_S,
    WINDOW_S,
    VoiceActivity,
    VoiceSpan,
    levels_db,
    vocal_activity,
    vocal_map,
)

QUIET = -90.0
LOUD = -10.0


def envelope(*parts: tuple[float, float]) -> np.ndarray:
    """Levels in windows of 0.05 s: each part is (seconds, level in dB)."""
    return np.concatenate([np.full(round(seconds / WINDOW_S), level) for seconds, level in parts])


def spans_of(*parts: tuple[float, float]) -> list[tuple[float, float]]:
    levels = envelope(*parts)
    found = vocal_map(levels, WINDOW_S, len(levels) * WINDOW_S)
    return [(span.from_s, span.to_s) for span in found.spans]


class TestTheRule:
    def test_the_values_are_the_stated_ones(self) -> None:
        stated = (BELOW_LOUD_DB, FLOOR_DBFS, LOCAL_BELOW_DB, LOCAL_REACH_S, MERGE_GAP_S)
        assert (*stated, MIN_SPAN_S, WINDOW_S) == (26.0, -50.0, 12.0, 5.0, 0.5, 0.8, 0.05)

    def test_a_pause_merges_a_long_gap_splits_and_a_blip_is_dropped(self) -> None:
        spans = spans_of(
            (1, QUIET), (2, LOUD), (0.5, QUIET), (1, LOUD), (3, QUIET), (0.5, LOUD), (2, QUIET)
        )

        assert spans == [(1.0, 4.5)]

    def test_far_from_louder_singing_the_threshold_sits_26_db_under_the_loud_voice(self) -> None:
        # The soft phrase is more than LOCAL_REACH_S from the loud one, so only the song's own
        # threshold judges it.
        levels = envelope((1, QUIET), (2, LOUD), (6, QUIET), (1, LOUD - 25.0), (1, LOUD - 27.0))

        found = vocal_map(levels, WINDOW_S, len(levels) * WINDOW_S)

        assert (found.loud_db, found.threshold_db) == (LOUD, LOUD - 26.0)
        assert found.spans == (VoiceSpan(1.0, 3.0), VoiceSpan(9.0, 10.0))

    @pytest.mark.parametrize(
        ("below", "expected"),
        [(11.0, [(1.0, 5.0)]), (13.0, [(1.0, 3.0)])],
        ids=["within-12-db-sings", "past-12-db-rests"],
    )
    def test_near_louder_singing_a_window_12_db_under_it_rests(
        self, below: float, expected: list[tuple[float, float]]
    ) -> None:
        assert spans_of((1, QUIET), (2, LOUD), (2, LOUD - below), (4, QUIET)) == expected

    def test_pauses_a_song_wide_threshold_misses_part_the_singing(self) -> None:
        # A sung stem whose pauses hold bleed 18 and 20 dB under the voice: above the song's
        # threshold of 26 dB under, so that rule alone would make it one span.
        sung = envelope(
            (3, LOUD), (1.2, LOUD - 18.0), (3, LOUD), (2.0, LOUD - 20.0), (3, LOUD), (1, QUIET)
        )

        found = vocal_map(sung, WINDOW_S, len(sung) * WINDOW_S)

        assert found.threshold_db < LOUD - 20.0
        assert found.spans == (VoiceSpan(0.0, 3.0), VoiceSpan(4.2, 7.2), VoiceSpan(9.2, 12.2))

    def test_a_quiet_stem_meets_the_floor_and_has_no_voice(self) -> None:
        found = vocal_map(envelope((2, QUIET), (3, -60.0), (2, QUIET)), WINDOW_S, 7.0)

        assert (found.threshold_db, found.spans) == (FLOOR_DBFS, ())

    @pytest.mark.parametrize(
        ("gap", "expected"),
        [(0.5, [(0.0, 3.5)]), (0.55, [(0.0, 1.5), (2.05, 3.55)])],
        ids=["up-to-the-gap-merges", "past-it-splits"],
    )
    def test_the_merge_takes_pauses_up_to_half_a_second(
        self, gap: float, expected: list[tuple[float, float]]
    ) -> None:
        assert spans_of((1.5, LOUD), (gap, QUIET), (1.5, LOUD), (6, QUIET)) == expected

    @pytest.mark.parametrize(
        ("length", "expected"),
        [(0.8, [(2.0, 2.8)]), (0.75, [])],
        ids=["kept", "dropped"],
    )
    def test_a_span_under_eight_tenths_of_a_second_is_dropped(
        self, length: float, expected: list[tuple[float, float]]
    ) -> None:
        assert spans_of((2, QUIET), (length, LOUD), (6, QUIET)) == expected

    def test_blips_close_together_merge_before_the_short_ones_are_dropped(self) -> None:
        assert spans_of((1, QUIET), (0.5, LOUD), (0.5, QUIET), (0.5, LOUD), (8, QUIET)) == [
            (1.0, 2.5)
        ]

    def test_a_span_that_runs_to_the_end_ends_with_the_stem(self) -> None:
        levels = envelope((1, QUIET), (2, LOUD))

        found = vocal_map(levels, WINDOW_S, 2.98)

        assert found.spans == (VoiceSpan(1.0, 2.98),)

    def test_a_stem_that_sings_throughout_is_one_span(self) -> None:
        assert spans_of((4, LOUD)) == [(0.0, 4.0)]

    @pytest.mark.parametrize(
        "levels", [np.array([]), np.array([LOUD, np.nan]), np.array([LOUD, -np.inf])]
    )
    def test_levels_that_are_empty_or_not_finite_are_refused(self, levels: np.ndarray) -> None:
        with pytest.raises(ValueError, match="finite and not empty"):
            vocal_map(levels, WINDOW_S, 1.0)


class TestLevels:
    def test_a_full_scale_square_is_zero_db_and_a_sine_three_under(self) -> None:
        square = np.tile([1.0, -1.0], 50)
        sine = np.sin(np.linspace(0, 2 * np.pi * 10, 1000, endpoint=False))

        assert levels_db(square, 100).tolist() == pytest.approx([0.0], abs=1e-9)
        assert levels_db(sine, 1000).tolist() == pytest.approx([-3.0103], abs=1e-4)

    def test_digital_silence_is_finite(self) -> None:
        assert levels_db(np.zeros(10), 5).tolist() == [-120.0, -120.0]

    def test_channels_are_averaged_and_a_short_last_window_counts_its_own_frames(self) -> None:
        stereo = np.array([[1.0, 0.0]] * 4 + [[0.5, 0.5]] * 2)

        levels = levels_db(stereo, 4)

        assert levels.tolist() == pytest.approx([10 * np.log10(0.5), 10 * np.log10(0.25)])

    @pytest.mark.parametrize("samples", [np.zeros(0), np.zeros((2, 2, 2))], ids=["empty", "3d"])
    def test_samples_of_no_sound_or_the_wrong_shape_are_refused(self, samples: np.ndarray) -> None:
        with pytest.raises(ValueError, match=r"samples must be \(frames,\)"):
            levels_db(samples, 4)


class TestFromSound:
    def test_two_sung_phrases_with_a_long_pause_are_two_spans(self) -> None:
        rate = 8000
        phrase = 0.5 * np.sin(2 * np.pi * 220 * np.arange(2 * rate) / rate)
        rest = np.zeros(3 * rate)
        sound = np.concatenate([rest[:rate], phrase, rest, phrase, rest[:rate]])

        found = vocal_activity(sound, rate)

        assert found == VoiceActivity(
            (VoiceSpan(1.0, 3.0), VoiceSpan(6.0, 8.0)),
            pytest.approx(10 * np.log10(0.125)),  # type: ignore[arg-type]
            pytest.approx(10 * np.log10(0.125) - 26.0),  # type: ignore[arg-type]
        )

    def test_a_rate_that_does_not_divide_into_windows_keeps_seconds_true(self) -> None:
        rate = 22050
        sound = np.concatenate([np.zeros(rate), np.full(2 * rate, 0.5), np.zeros(rate)])

        (span,) = vocal_activity(sound, rate).spans

        # 1102 frames to a window: the edges land within one window of the truth.
        assert span.from_s == pytest.approx(1.0, abs=WINDOW_S)
        assert span.to_s == pytest.approx(3.0, abs=WINDOW_S)

    def test_a_rate_of_zero_is_refused(self) -> None:
        with pytest.raises(ValueError, match="rate"):
            vocal_activity(np.zeros(10), 0)
