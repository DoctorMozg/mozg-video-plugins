"""The speech envelope: the ffmpeg call, the RMS of each 10 ms window, and real decodes."""

from __future__ import annotations

import struct
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from falkit.audio_envelope import (
    ENVELOPE_HZ,
    SAMPLE_RATE,
    WINDOW,
    AudioError,
    Envelope,
    envelope_of,
    mono_samples,
    speech_envelope,
)
from falkit.fetch_process import ProcessResult, SubprocessRunner


def pcm(*values: int) -> bytes:
    return struct.pack(f"<{len(values)}h", *values)


class Told:
    """Answers every command with one result, writing `sound` where ffmpeg would."""

    def __init__(self, result: ProcessResult, sound: bytes | None = b"") -> None:
        self._result = result
        self._sound = sound
        self.asked: list[list[str]] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.asked.append(list(args))
        if self._sound is not None:
            Path(args[-1]).write_bytes(self._sound)
        return self._result


@pytest.fixture
def take(tmp_path: Path) -> Path:
    found = tmp_path / "take.mp4"
    found.write_bytes(b"not read: the runner is a fake")
    return found


class TestTheEnvelope:
    def test_each_window_is_its_rms_against_full_scale(self) -> None:
        loud = pcm(*[16384, -16384] * (WINDOW // 2))
        quiet = pcm(*[0] * WINDOW)

        found = envelope_of(loud + quiet)

        assert found == Envelope((0.5, 0.0))
        assert found.seconds == pytest.approx(2 / ENVELOPE_HZ)

    def test_a_last_part_window_is_left_out(self) -> None:
        assert len(envelope_of(pcm(*[100] * (WINDOW + WINDOW // 2))).values) == 1

    def test_an_odd_byte_is_no_16_bit_sound(self) -> None:
        with pytest.raises(AudioError, match="even number of bytes, got 3"):
            envelope_of(b"\x00\x01\x02")


class TestTheCall:
    def test_mono_at_16_khz_from_the_first_sound_stream(self, take: Path) -> None:
        runner = Told(ProcessResult(0, "", ""), pcm(*[0] * WINDOW))

        speech_envelope(take, runner)

        asked = runner.asked[0]
        assert asked[asked.index("-map") + 1] == "0:a:0"
        assert asked[asked.index("-ac") + 1] == "1"
        assert asked[asked.index("-ar") + 1] == str(SAMPLE_RATE)
        assert "-ss" not in asked
        assert "-t" not in asked

    def test_a_part_is_sought_before_the_input_and_cut_after_it(self, take: Path) -> None:
        runner = Told(ProcessResult(0, "", ""))

        speech_envelope(take, runner, start_s=12.5, length_s=4)

        asked = runner.asked[0]
        assert asked.index("-ss") < asked.index("-i") < asked.index("-t")
        assert (asked[asked.index("-ss") + 1], asked[asked.index("-t") + 1]) == ("12.500", "4.000")

    def test_a_file_without_sound_says_so(self, take: Path) -> None:
        said = "Stream map '0:a:0' matches no streams.\n"
        runner = Told(ProcessResult(1, "", said), None)

        with pytest.raises(AudioError, match=r"'take\.mp4' has no sound"):
            speech_envelope(take, runner)

    def test_another_failure_keeps_ffmpeg_s_words(self, take: Path) -> None:
        runner = Told(ProcessResult(1, "", "Invalid data found when processing input\n"), None)

        with pytest.raises(AudioError, match=r"could not decode the sound of 'take\.mp4': Invalid"):
            speech_envelope(take, runner)

    @pytest.mark.parametrize(("name", "value"), [("start_s", -1.0), ("length_s", float("nan"))])
    def test_a_part_out_of_bounds_is_refused_before_ffmpeg_runs(
        self, take: Path, name: str, value: float
    ) -> None:
        runner = Told(ProcessResult(0, "", ""))

        with pytest.raises(ValueError, match=f"{name} must be 0 or more seconds"):
            speech_envelope(take, runner, **{name: value})
        assert runner.asked == []


@requires_ffmpeg
class TestRealDecodes:
    @pytest.fixture(scope="class")
    def tone(self, tmp_path_factory: pytest.TempPathFactory) -> Path:
        """Two seconds of a 440 Hz tone at ffmpeg's default eighth of full scale, the same on both
        sides of a stereo file, so the mono mix keeps its level."""
        path = tmp_path_factory.mktemp("tone") / "tone.wav"
        source = "sine=frequency=440:duration=2:sample_rate=48000"
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source]
        command += ["-af", "pan=stereo|c0=c0|c1=c0", str(path)]
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
        return path

    def test_a_tone_reads_as_its_rms_in_every_window(self, tone: Path) -> None:
        found = speech_envelope(tone, SubprocessRunner())

        assert len(found.values) == 2 * ENVELOPE_HZ
        # A sine's RMS is its peak over the square root of two: 0.125 / 1.414.
        assert all(value == pytest.approx(0.0884, abs=0.002) for value in found.values[1:-1])

    def test_a_part_of_it_is_read_alone(self, tone: Path) -> None:
        found = speech_envelope(tone, SubprocessRunner(), start_s=0.5, length_s=1.0)

        assert len(found.values) == ENVELOPE_HZ

    def test_its_samples_are_16_bit_mono_at_16_khz_and_make_the_same_envelope(
        self, tone: Path
    ) -> None:
        samples = mono_samples(tone, SubprocessRunner(), start_s=0.5, length_s=1.0)

        assert len(samples) == 2 * SAMPLE_RATE
        assert envelope_of(samples) == speech_envelope(tone, SubprocessRunner(), 0.5, 1.0)

    def test_a_picture_has_no_sound(self, tmp_path: Path) -> None:
        picture = tmp_path / "still.png"
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=16x16"]
        command += ["-frames:v", "1", str(picture)]
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)

        with pytest.raises(AudioError, match=r"'still\.png' has no sound"):
            speech_envelope(picture, SubprocessRunner())
