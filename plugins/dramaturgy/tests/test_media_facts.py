"""What ffprobe and ffmpeg measure of a kept file: length, size, rate, sound, alpha and loudness."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from cut_docs import lavfi_clip
from dramakit.media_facts import integrated_loudness, media_facts
from dramakit.media_probe import ProbeUnavailable, UnreadableMedia


def ffmpeg(*arguments: str | Path) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, arguments)]
    subprocess.run(command, check=True, timeout=60)


@pytest.fixture
def tone(tmp_path: Path) -> Path:
    path = tmp_path / "tone.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=2", path)
    return path


@pytest.fixture
def clip_with_sound(tmp_path: Path) -> Path:
    path = tmp_path / "clip.mp4"
    ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=1",
        "-f", "lavfi", "-i", "sine=duration=1",
        "-shortest", "-pix_fmt", "yuv420p", path,
    )  # fmt: skip
    return path


def picture(tmp_path: Path, pixel_format: str, name: str) -> Path:
    path = tmp_path / name
    ffmpeg(
        "-f", "lavfi", "-i", "color=c=red@0.5:size=64x32:rate=1:duration=1",
        "-frames:v", "1", "-pix_fmt", pixel_format, path,
    )  # fmt: skip
    return path


class TestWhatAFileMeasures:
    def test_a_sound_has_a_length_and_no_picture(self, tone: Path) -> None:
        facts = media_facts(tone)

        assert facts.length_s == pytest.approx(2, abs=0.05)
        assert (facts.picture, facts.has_audio) == (None, True)

    def test_a_clip_has_its_size_its_rate_and_its_sound(self, clip_with_sound: Path) -> None:
        facts = media_facts(clip_with_sound)

        assert facts.picture is not None
        assert (facts.picture.width, facts.picture.height, facts.picture.fps) == (160, 120, 25)
        assert facts.has_audio is True
        assert facts.length_s == pytest.approx(1, abs=0.1)

    def test_a_silent_clip_says_it_has_no_sound(self, tmp_path: Path) -> None:
        assert media_facts(lavfi_clip(tmp_path / "plain.mp4")).has_audio is False

    @pytest.mark.parametrize(
        ("pixel_format", "alpha"), [("rgba", True), ("rgb24", False)], ids=["with", "without"]
    )
    def test_a_png_says_whether_it_carries_alpha(
        self, tmp_path: Path, pixel_format: str, alpha: bool
    ) -> None:
        facts = media_facts(picture(tmp_path, pixel_format, "logo.png"))

        assert facts.picture is not None
        assert (facts.picture.width, facts.picture.height, facts.picture.alpha) == (64, 32, alpha)
        assert facts.length_s is None

    def test_a_file_that_is_no_media_is_refused(self, tmp_path: Path) -> None:
        junk = tmp_path / "junk.wav"
        junk.write_bytes(b"not a sound")

        with pytest.raises(UnreadableMedia, match="cannot be read by ffprobe"):
            media_facts(junk)

    def test_a_missing_program_is_unavailable(
        self, tone: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "")

        with pytest.raises(ProbeUnavailable, match="ffprobe is not on the PATH"):
            media_facts(tone)


class TestLoudness:
    def test_a_tone_reads_its_integrated_loudness(self, tone: Path) -> None:
        # A full-scale-minus-18-dB sine reads -21.8 LUFS in this ffmpeg.
        assert integrated_loudness(tone) == pytest.approx(-21.8, abs=0.5)

    def test_a_quieter_copy_reads_lower_by_the_gain(self, tone: Path, tmp_path: Path) -> None:
        quiet = tmp_path / "quiet.wav"
        ffmpeg("-i", tone, "-af", "volume=-10dB", quiet)

        assert integrated_loudness(tone) - integrated_loudness(quiet) == pytest.approx(10, abs=0.3)

    def test_silence_has_no_loudness_to_record(self, tmp_path: Path) -> None:
        silence = tmp_path / "silence.wav"
        ffmpeg("-f", "lavfi", "-i", "anullsrc=duration=2", silence)

        with pytest.raises(UnreadableMedia, match="is silent"):
            integrated_loudness(silence)

    def test_a_picture_has_no_sound_to_measure(self, tmp_path: Path) -> None:
        with pytest.raises(UnreadableMedia):
            integrated_loudness(picture(tmp_path, "rgb24", "still.png"))
