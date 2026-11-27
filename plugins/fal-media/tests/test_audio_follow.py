"""Audio-follow: the correlation, the lag search, and a known lag found in synthetic speech."""

from __future__ import annotations

import random
import struct
import wave
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from falkit.audio_envelope import ENVELOPE_HZ, SAMPLE_RATE, Envelope, speech_envelope
from falkit.audio_follow import (
    AudioFollow,
    audio_follow,
    best_lag,
    correlation,
)
from falkit.fetch_process import SubprocessRunner

LAG_S = 0.3


def syllables(seconds: float, seed: int) -> list[int]:
    """Bursts of noise 80 to 250 ms long with gaps between, like the rhythm of speech."""
    chance = random.Random(seed)
    samples: list[int] = []
    while len(samples) < seconds * SAMPLE_RATE:
        loud = chance.uniform(0.2, 0.9) * 32767
        samples += [round(chance.uniform(-loud, loud)) for _ in range(chance.randint(1280, 4000))]
        samples += [0] * chance.randint(800, 4800)
    return samples[: round(seconds * SAMPLE_RATE)]


def write_wav(path: Path, samples: list[int]) -> Path:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return path


def shifted(values: list[float], steps: int) -> list[float]:
    """The series `steps` later, padded with silence at the start, or earlier when negative."""
    return [0.0] * steps + values if steps >= 0 else values[-steps:]


SPEECH = [abs(value) / 32768 for value in syllables(6.0, seed=7)[::160]]


class TestTheCorrelation:
    def test_a_series_matches_itself_and_its_mirror_opposes_it(self) -> None:
        values = [0.1, 0.5, 0.2, 0.9]

        assert correlation(values, values) == pytest.approx(1.0)
        assert correlation(values, [-value for value in values]) == pytest.approx(-1.0)

    def test_a_flat_series_cannot_be_correlated(self) -> None:
        assert correlation([0.2, 0.2, 0.2], [0.1, 0.5, 0.3]) is None

    def test_series_of_two_lengths_are_refused(self) -> None:
        with pytest.raises(ValueError, match="one length"):
            correlation([0.1, 0.2], [0.1, 0.2, 0.3])


class TestTheLagSearch:
    @pytest.mark.parametrize("steps", [30, -30, 0])
    def test_the_lag_of_a_shifted_copy_is_found(self, steps: int) -> None:
        found = best_lag(SPEECH, shifted(SPEECH, steps), 100, 50)

        assert found is not None
        assert found.lag == steps
        assert found.peak == pytest.approx(1.0)

    def test_a_lag_past_the_search_is_not_found(self) -> None:
        found = best_lag(SPEECH, shifted(SPEECH, 150), 100, 50)

        assert found is not None
        assert found.lag != 150
        assert found.peak < 0.9

    def test_a_tie_goes_to_the_smaller_lag(self) -> None:
        pulses = [1.0, 0.0, 0.0, 0.0] * 10

        found = best_lag(pulses, pulses, 4, 8)

        assert found is not None
        assert found.lag == 0
        assert found.peak == pytest.approx(1.0)

    def test_no_overlap_long_enough_is_none(self) -> None:
        assert best_lag([0.1, 0.4, 0.2], [0.3, 0.1, 0.5], 1, 4) is None


class TestTheReading:
    def test_a_late_sound_reads_as_a_positive_lag_in_seconds(self) -> None:
        late = Envelope(tuple(shifted(SPEECH, round(LAG_S * ENVELOPE_HZ))))

        found = audio_follow(Envelope(tuple(SPEECH)), late)

        assert found == AudioFollow(True, 1.0, LAG_S)
        assert found.as_document() == {"readable": True, "peak": 1.0, "lag_s": LAG_S}

    def test_silence_cannot_tell(self) -> None:
        found = audio_follow(Envelope(tuple(SPEECH)), Envelope((0.0,) * len(SPEECH)))

        assert found == AudioFollow(False)
        assert found.as_document() == {"readable": False}

    def test_a_peak_under_the_floor_cannot_tell(self) -> None:
        ramp = tuple(step / 600 for step in range(600))
        opposite = tuple(1 - value for value in ramp)

        found = audio_follow(Envelope(ramp), Envelope(opposite))

        assert found == AudioFollow(False)


@requires_ffmpeg
class TestSyntheticSpeech:
    def test_a_300_ms_lag_is_recovered_through_ffmpeg(self, tmp_path: Path) -> None:
        speech = syllables(6.0, seed=11)
        given = write_wav(tmp_path / "vocal.wav", speech)
        late = write_wav(tmp_path / "take.wav", [0] * round(LAG_S * SAMPLE_RATE) + speech)
        runner = SubprocessRunner()

        found = audio_follow(speech_envelope(given, runner), speech_envelope(late, runner))

        assert found.readable
        assert found.lag_s == LAG_S
        assert found.peak is not None
        assert found.peak > 0.9

    def test_another_voice_follows_far_less(self, tmp_path: Path) -> None:
        given = write_wav(tmp_path / "vocal.wav", syllables(6.0, seed=11))
        other = write_wav(tmp_path / "take.wav", syllables(6.0, seed=12))
        runner = SubprocessRunner()

        found = audio_follow(speech_envelope(given, runner), speech_envelope(other, runner))

        assert found.peak is None or found.peak < 0.5
