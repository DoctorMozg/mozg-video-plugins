"""The sound either side of a cut: the noise floor and spectral centroid, and a floor that jumps."""

from __future__ import annotations

import math

import numpy as np
import pytest
from dvrkit.audio_measure import Audio
from dvrkit.cut_sound import CutSound, Side, side_of

RATE = 48000
# Odd on purpose, so the stretches either side of a cut fall across blocks.
BLOCK = 7001


def noise(seconds: float, db: float, seed: int = 0) -> Audio:
    """Stereo white noise whose RMS is `db` dBFS."""
    count = round(seconds * RATE)
    raw = np.random.default_rng(seed).standard_normal((count, 2))
    return raw * (10 ** (db / 20) / math.sqrt(float(np.mean(raw * raw))))


def tone(seconds: float, hertz: float) -> Audio:
    times = np.arange(round(seconds * RATE)) / RATE
    wave = 0.1 * np.sin(2 * math.pi * hertz * times)
    return np.column_stack([wave, wave])


def heard(cuts: list[float], *parts: Audio) -> CutSound:
    """A cut sink handed the parts back to back, in blocks of BLOCK samples."""
    sink = CutSound(cuts, RATE)
    master = np.concatenate(parts)
    for start in range(0, len(master), BLOCK):
        sink.feed(master[start : start + BLOCK], start)
    return sink


class TestFloorJump:
    def test_an_8_db_step_at_a_cut_is_reported(self) -> None:
        (found,) = heard([2.0], noise(2, -48), noise(2, -40, seed=1)).findings()

        assert (found.level, found.code) == ("warn", "sound_floor_jump")
        assert found.message.startswith("the noise floor jumps +8.0 dB at the cut at 2.000 s (")
        assert found.message.endswith("the 6 dB limit is measured on one film, UNTESTED beyond it")

    def test_a_4_db_step_is_not(self) -> None:
        assert heard([2.0], noise(2, -48), noise(2, -44, seed=1)).findings() == []

    def test_a_drop_counts_as_much_as_a_rise(self) -> None:
        (found,) = heard([2.0], noise(2, -40), noise(2, -48, seed=1)).findings()

        assert "jumps -8.0 dB" in found.message

    def test_a_cut_to_digital_silence_says_so(self) -> None:
        (found,) = heard([1.0], noise(1, -50), np.zeros((RATE, 2))).findings()

        assert " to silence dBFS, spectral centroid " in found.message
        assert " to 0 Hz); " in found.message

    def test_only_the_cut_with_the_step_is_named(self) -> None:
        sink = heard([1.0, 2.0], noise(1, -48), noise(1, -48, seed=1), noise(1, -38, seed=2))

        (found,) = sink.findings()
        assert "at the cut at 2.000 s" in found.message


class TestSides:
    def test_a_side_ends_at_the_next_cut(self) -> None:
        # The loud stretch from 1.0 s to 1.2 s is all the first cut's after side holds.
        sink = heard([1.0, 1.2], noise(1, -50), noise(0.2, -30, seed=1), noise(1, -50, seed=2))

        first, second = sink.readings()
        assert first.after is not None
        assert second.before is not None
        assert first.after.floor_db == pytest.approx(second.before.floor_db)
        assert first.after.floor_db > -34

    def test_a_side_the_master_holds_too_little_of_is_not_judged(self) -> None:
        sink = heard([2.0], noise(2, -48), noise(0.05, -20, seed=1))

        (reading,) = sink.readings()
        assert (reading.before is not None, reading.after) == (True, None)
        assert sink.findings() == []

    def test_the_centroid_of_a_tone_is_its_pitch(self) -> None:
        found = side_of(tone(1, 1000), RATE)

        assert found is not None
        assert found.centroid_hz == pytest.approx(1000, abs=25)

    def test_silence_has_no_floor_above_the_silence_mark_and_no_centroid(self) -> None:
        assert side_of(np.zeros((RATE, 2)), RATE) == Side(-200.0, 0.0)

    def test_fewer_than_five_frames_make_no_side(self) -> None:
        assert side_of(np.ones((4 * 960, 2)), RATE) is None

    def test_sound_out_of_phase_between_the_channels_keeps_its_floor(self) -> None:
        found = side_of(noise(1, -40) * np.array([1.0, -1.0]), RATE)

        assert found is not None
        assert found.floor_db == pytest.approx(-40, abs=1.5)


class TestCuts:
    @pytest.mark.parametrize("cuts", [[0.0], [2.0, 1.0], [1.0, 1.0], [math.nan]])
    def test_cuts_are_seconds_after_0_rising(self, cuts: list[float]) -> None:
        with pytest.raises(ValueError, match="cuts must be seconds after 0, rising"):
            CutSound(cuts, RATE)
