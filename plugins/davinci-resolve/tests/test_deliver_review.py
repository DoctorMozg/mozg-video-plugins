"""The review profile of dvr-deliver: a spec read off the master, so any size and rate goes."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.deliver import (
    VERTICAL_1080X1920_30,
    ColourTags,
    DeliveryError,
    MasterFormatError,
    MediaFacts,
    review_spec,
)
from dvrkit.deliver_run import Deliverer, ReviewDeliverer
from media_files import requires_ffmpeg

SCENE = ColourTags("bt709", "bt709", "bt709", "tv")
WIDE = MediaFacts(
    width=1920,
    height=1080,
    fps=24000 / 1001,
    duration=200.2,
    video_codec="prores",
    audio_codec="pcm_s24le",
    sample_rate=48000,
    channels=2,
    colour=SCENE,
)


class TestReviewSpec:
    def test_the_size_rate_sound_and_colour_are_the_master_s(self) -> None:
        spec = review_spec(replace(WIDE, sample_rate=44100))
        assert (spec.width, spec.height, spec.fps, spec.sample_rate, spec.channels) == (
            1920,
            1080,
            24000 / 1001,
            44100,
            2,
        )
        assert spec.colour == SCENE

    def test_everything_else_is_the_preset_s(self) -> None:
        spec = review_spec(WIDE)
        shaped = replace(
            spec,
            width=1080,
            height=1920,
            fps=30.0,
            colour=VERTICAL_1080X1920_30.colour,
        )
        assert shaped == VERTICAL_1080X1920_30

    @pytest.mark.parametrize(
        ("said", "kept"),
        [
            (ColourTags("", "", "", ""), VERTICAL_1080X1920_30.colour),
            (ColourTags("bt709", "", "bt709", "tv"), VERTICAL_1080X1920_30.colour),
            (
                ColourTags("bt709", "unknown", "bt709", "tv"),
                ColourTags("bt709", "unknown", "bt709", "tv"),
            ),
            (ColourTags("bt709", "bt709", "bt709", ""), SCENE),
            (
                ColourTags("bt709", "bt709", "bt709", "pc"),
                ColourTags("bt709", "bt709", "bt709", "pc"),
            ),
        ],
        ids=["untagged", "half tagged", "unknown word", "no range", "full range"],
    )
    def test_colour_tags(self, said: ColourTags, kept: ColourTags) -> None:
        assert review_spec(replace(WIDE, colour=said)).colour == kept

    @pytest.mark.parametrize(
        ("master", "says"),
        [
            (replace(WIDE, width=1919), r"^master is 1919x1080: the review profile needs an even"),
            (replace(WIDE, height=1081), r"^master is 1920x1081"),
            (replace(WIDE, sample_rate=0), r"^master has no sound"),
            (replace(WIDE, channels=0), r"^master has no sound"),
        ],
    )
    def test_a_master_it_cannot_copy_is_refused(self, master: MediaFacts, says: str) -> None:
        with pytest.raises(MasterFormatError, match=says):
            review_spec(master)

    def test_only_facts_are_taken(self) -> None:
        with pytest.raises(ValueError, match="the master facts must be MediaFacts"):
            review_spec({"width": 1920})  # type: ignore[arg-type]


def make_wide_master(path: Path) -> Path:
    """A 2 s 64x36 master at 23.976 fps in Rec.709 (Scene) tags, the size no preset takes."""
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi"]
    command += ["-i", "testsrc2=s=64x36:r=24000/1001:d=2"]
    command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2"]
    command += ["-af", "pan=stereo|c0=c0|c1=c0", "-shortest"]
    command += ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    command += ["-c:a", "pcm_s24le", str(path)]
    subprocess.run(command, check=True, timeout=60)
    return path


def make_peaky_master(path: Path, transfer: str = "bt709") -> Path:
    """A quiet 12 kHz tone with a 30 ms burst, whose true peak sits between two samples."""
    wave = r"(0.04+0.86*between(t\,0.49\,0.52))*sin(2*PI*12000*t+PI/4)"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi"]
    command += ["-i", "color=c=0x606060:s=64x36:r=30:d=2"]
    command += ["-f", "lavfi", "-i", f"aevalsrc={wave}|{wave}:s=48000:d=2"]
    command += ["-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le"]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", transfer]
    command += ["-c:a", "pcm_s24le", str(path)]
    subprocess.run(command, check=True, timeout=60)
    return path


@requires_ffmpeg
class TestRealReviewDelivery:
    def test_peaks_between_the_samples_stay_under_the_limit_in_the_delivered_file(
        self, tmp_path: Path
    ) -> None:
        master = make_peaky_master(tmp_path / "peaky.mov")

        report = ReviewDeliverer().deliver(master, tmp_path / "peaky.mp4", tmp_path / "peaky.png")

        assert report.problems == []
        assert report.delivered_loudness.true_peak <= VERTICAL_1080X1920_30.max_true_peak

    def test_a_wide_24_fps_master_is_delivered_clean_at_its_own_shape(self, tmp_path: Path) -> None:
        master = make_wide_master(tmp_path / "wide.mov")
        out, cover = tmp_path / "wide.mp4", tmp_path / "wide.png"

        report = ReviewDeliverer().deliver(master, out, cover)

        assert report.problems == []
        delivered = report.delivered
        assert (delivered.width, delivered.height, round(delivered.fps, 3)) == (64, 36, 23.976)
        assert delivered.colour[:3] == SCENE[:3]
        assert cover.is_file()

    def test_the_vertical_preset_still_refuses_the_same_master(self, tmp_path: Path) -> None:
        master = make_wide_master(tmp_path / "wide.mov")
        with pytest.raises(MasterFormatError, match="expected 1080x1920 at 30"):
            Deliverer(VERTICAL_1080X1920_30).deliver(master, tmp_path / "w.mp4", tmp_path / "w.png")

    def test_a_missing_master_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(DeliveryError, match=r"^master not found: "):
            ReviewDeliverer().deliver(tmp_path / "gone.mov", tmp_path / "o.mp4", tmp_path / "o.png")
