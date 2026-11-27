"""The recipe against the real ffmpeg and ffprobe, on a tiny master made for the test."""

from __future__ import annotations

import contextlib
import json
import struct
import subprocess
from array import array
from dataclasses import replace
from pathlib import Path

import pytest
from deliver_docs import SPEC, folder_names
from dvrkit.deliver import DeliveryError
from dvrkit.deliver_finish import finish_chain
from dvrkit.deliver_run import Deliverer
from media_files import requires_ffmpeg
from test_deliver_review import make_peaky_master

# A burst 7 dB over the rest: bringing the sound to the target pushes it past the ceiling.
BURST_GAIN = 7.0
TINY_SPEC = replace(SPEC, width=64, height=36)
# The sine of ffmpeg's default level at this volume, with the burst, measures -28 LUFS.
FAINT_LEVEL_DB = -12.7
OLD_GAIN_CAP_DB = 12.0


def make_tiny_master(path: Path, level_db: float = -1.3) -> Path:
    """A 2 s ProRes master like Resolve's: Rec.709 gamma 2.2 tags, PCM sound, a timecode track."""
    burst = f"volume='if(between(t,0.49,0.52),{BURST_GAIN},1)':eval=frame"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi"]
    command += ["-i", "color=c=0x606060:s=64x36:r=30:d=2"]
    command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2"]
    command += ["-af", f"volume={level_db}dB,{burst},pan=stereo|c0=c0|c1=c0"]
    command += ["-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le"]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "gamma22"]
    command += ["-c:a", "pcm_s16le", "-timecode", "01:00:00:00", str(path)]
    subprocess.run(command, check=True)
    return path


def stream_kinds(path: Path) -> list[str]:
    command = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0"]
    output = subprocess.run([*command, str(path)], capture_output=True, text=True, check=True)
    return output.stdout.split()


def stream_tags(path: Path) -> dict[str, str]:
    fields = "stream=color_space,color_transfer,color_primaries,color_range"
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", fields]
    command += ["-of", "json", str(path)]
    output = subprocess.run(command, capture_output=True, text=True, check=True)
    tags: dict[str, str] = json.loads(output.stdout)["streams"][0]
    return tags


def png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    width, height = struct.unpack(">II", header[16:24])
    return int(width), int(height)


def click_positions(clicks: list[int], audio_filter: str) -> list[int]:
    """Where one-sample clicks of a one-second signal sit once the filter chain has run over it."""
    source = "aevalsrc=" + "+".join(f"0.5*eq(n\\,{n})" for n in clicks) + ":s=48000:d=1"
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source]
    command += ["-af", audio_filter, "-f", "f32le", "-"]
    samples = array("f")
    samples.frombytes(subprocess.run(command, capture_output=True, check=True).stdout)
    return [index for index, value in enumerate(samples) if abs(value) > 0.1]


@pytest.fixture(scope="module")
def tiny_master(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_tiny_master(tmp_path_factory.mktemp("masters") / "master.mov")


@requires_ffmpeg
class TestRealFfmpeg:
    @pytest.fixture(autouse=True)
    def _in_tmp_path(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A real program given a relative name writes it into the test's own folder."""
        monkeypatch.chdir(tmp_path)

    def test_the_limiter_neither_delays_the_sound_nor_loses_its_end(self) -> None:
        # The first click is the very first sample and the last the very last: a lookahead that is
        # not made up for moves them all.
        clicks = [0, 100, 239, 24000, 47900, 47999]

        assert click_positions(clicks, finish_chain(SPEC, 0.0)) == clicks

    def test_a_peaky_master_is_delivered_clean_by_the_real_programs(
        self, tiny_master: Path, tmp_path: Path
    ) -> None:
        out, cover = tmp_path / "out.mp4", tmp_path / "out_cover.png"

        report = Deliverer(TINY_SPEC).deliver(tiny_master, out, cover)

        pure_gain_peak = report.master_loudness.true_peak + report.finish.gain_db
        assert pure_gain_peak > SPEC.max_true_peak
        assert report.problems == []
        assert report.delivered_loudness.true_peak <= SPEC.max_true_peak
        assert abs(report.delivered_loudness.integrated - SPEC.target_lufs) <= SPEC.lufs_tolerance
        assert stream_tags(out) == {
            "color_space": "bt709",
            "color_transfer": "bt470m",
            "color_primaries": "bt709",
            "color_range": "tv",
        }
        assert stream_kinds(tiny_master) == ["video", "audio", "data"]
        assert stream_kinds(out) == ["video", "audio"]
        assert png_size(cover) == (64, 36)
        assert report.delivered.frames == report.master.frames == 60
        assert folder_names(tmp_path) == ["out.mp4", "out_cover.png"]

    def test_peaks_between_the_samples_stay_under_the_limit_in_the_default_profile(
        self, tmp_path: Path
    ) -> None:
        master = make_peaky_master(tmp_path / "peaky.mov", transfer="gamma22")

        report = Deliverer(TINY_SPEC).deliver(master, tmp_path / "out.mp4", tmp_path / "cover.png")

        assert report.problems == []
        assert report.delivered_loudness.true_peak <= SPEC.max_true_peak

    def test_a_faint_master_is_brought_to_the_target_under_the_peak_limit(
        self, tmp_path: Path
    ) -> None:
        faint = make_tiny_master(tmp_path / "faint.mov", level_db=FAINT_LEVEL_DB)

        report = Deliverer(TINY_SPEC).deliver(faint, tmp_path / "out.mp4", tmp_path / "cover.png")

        assert report.master_loudness.integrated == pytest.approx(-28.0, abs=0.5)
        assert report.finish.gain_db > OLD_GAIN_CAP_DB
        assert report.problems == []
        assert abs(report.delivered_loudness.integrated - SPEC.target_lufs) <= SPEC.lufs_tolerance
        assert report.delivered_loudness.true_peak <= SPEC.max_true_peak

    def test_a_cover_time_past_the_last_frame_never_ends_without_a_picture(
        self, tiny_master: Path, tmp_path: Path
    ) -> None:
        # ffmpeg 6.1.1 exits 0 and writes nothing from 1.9667 s, where the last of 60 frames starts.
        late = tmp_path / "late.png"
        finished: list[bool] = []

        with contextlib.suppress(DeliveryError):
            Deliverer(TINY_SPEC).grab_cover(tiny_master, 1.99, late)
            finished.append(True)

        assert bool(finished) == late.is_file()

    def test_the_last_frame_itself_can_be_the_cover(
        self, tiny_master: Path, tmp_path: Path
    ) -> None:
        Deliverer(TINY_SPEC).grab_cover(tiny_master, 1.96, tmp_path / "last.png")

        assert png_size(tmp_path / "last.png") == (64, 36)

    @pytest.mark.parametrize("name", ["50%Off_cover.png", "a%dB_cover.png", "a%03d_cover.png"])
    def test_a_cover_named_with_a_percent_sign_is_written_under_that_name(
        self, tiny_master: Path, tmp_path: Path, name: str
    ) -> None:
        Deliverer(TINY_SPEC).grab_cover(tiny_master, 0.5, tmp_path / name)

        assert folder_names(tmp_path) == [name]
