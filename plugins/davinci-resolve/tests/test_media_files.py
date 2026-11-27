"""The tiny-media builder gives the clips the specs ask for, so tests built on it can trust it."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from media_files import ClipSpec, make_clip, requires_ffmpeg


def read_streams(path: Path, kind: str) -> list[dict[str, str]]:
    fields = "codec_name,width,height,r_frame_rate,nb_read_frames,pix_fmt,color_primaries"
    fields += ",color_transfer,color_space,sample_rate,channels,duration"
    command = ["ffprobe", "-v", "error", "-count_frames", "-select_streams", kind]
    command += ["-show_entries", f"stream={fields}", "-of", "json", str(path)]
    answer = subprocess.run(command, capture_output=True, text=True, check=True)
    found: list[dict[str, object]] = json.loads(answer.stdout)["streams"]
    return [{key: str(value) for key, value in stream.items()} for stream in found]


def keyframe_times(path: Path) -> list[float]:
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey"]
    command += ["-show_entries", "frame=pts_time", "-of", "default=nw=1:nk=1", str(path)]
    answer = subprocess.run(command, capture_output=True, text=True, check=True)
    return [float(line) for line in answer.stdout.split()]


@requires_ffmpeg
class TestPicture:
    def test_the_defaults_make_one_second_of_24_fps_without_sound(self, tmp_path: Path) -> None:
        path = make_clip(tmp_path)

        (video,) = read_streams(path, "v")
        assert (video["codec_name"], video["width"], video["height"]) == ("h264", "64", "36")
        assert (video["r_frame_rate"], video["nb_read_frames"]) == ("24/1", "24")
        assert read_streams(path, "a") == []

    def test_a_clip_can_have_one_frame_over_whole_seconds_like_a_generator_makes(
        self, tmp_path: Path
    ) -> None:
        path = make_clip(tmp_path, ClipSpec(frames=25))

        assert read_streams(path, "v")[0]["nb_read_frames"] == "25"

    def test_a_fractional_rate_is_kept_exactly(self, tmp_path: Path) -> None:
        path = make_clip(tmp_path, ClipSpec(rate="30000/1001", frames=30))

        assert read_streams(path, "v")[0]["r_frame_rate"] == "30000/1001"

    def test_the_size_is_the_one_asked_for_even_when_it_is_not_a_standard_one(
        self, tmp_path: Path
    ) -> None:
        path = make_clip(tmp_path, ClipSpec(size=(70, 38)))

        video = read_streams(path, "v")[0]
        assert (video["width"], video["height"]) == ("70", "38")

    def test_a_master_codec_and_pixel_format_come_through(self, tmp_path: Path) -> None:
        spec = ClipSpec(name="master.mov", video_codec="prores_ks", pix_fmt="yuv422p10le")

        video = read_streams(make_clip(tmp_path, spec), "v")[0]

        assert (video["codec_name"], video["pix_fmt"]) == ("prores", "yuv422p10le")

    def test_colour_tags_are_written_when_asked_for(self, tmp_path: Path) -> None:
        spec = ClipSpec(colour=("bt709", "bt709", "bt709"))

        video = read_streams(make_clip(tmp_path, spec), "v")[0]

        tags = (video["color_primaries"], video["color_transfer"], video["color_space"])
        assert tags == ("bt709", "bt709", "bt709")

    def test_a_clip_without_colour_tags_carries_none(self, tmp_path: Path) -> None:
        video = read_streams(make_clip(tmp_path), "v")[0]

        assert not {"color_primaries", "color_transfer", "color_space"} & video.keys()

    def test_extra_output_arguments_reach_ffmpeg(self, tmp_path: Path) -> None:
        spec = ClipSpec(frames=48, output_args=("-movflags", "+faststart"))

        data = make_clip(tmp_path, spec).read_bytes()

        assert 0 <= data.index(b"moov") < data.index(b"mdat")


@requires_ffmpeg
class TestSound:
    @pytest.mark.parametrize(
        ("name", "codec", "rate", "channels"),
        [
            ("clip.mp4", "aac", 48000, 2),
            ("clip.mp4", "aac", 32000, 1),
            ("clip.mov", "pcm_s24le", 44100, 2),
            ("clip.mp4", "flac", 48000, 1),
        ],
    )
    def test_the_sound_has_the_codec_rate_and_channels_asked_for(
        self, tmp_path: Path, name: str, codec: str, rate: int, channels: int
    ) -> None:
        spec = ClipSpec(name=name, audio_codec=codec, audio_rate=rate, audio_channels=channels)

        audio = read_streams(make_clip(tmp_path, spec), "a")[0]

        found = (audio["codec_name"], audio["sample_rate"], audio["channels"])
        assert found == (codec, str(rate), str(channels))

    def test_the_sound_is_as_long_as_the_picture(self, tmp_path: Path) -> None:
        spec = ClipSpec(frames=48, audio_codec="aac")

        audio = read_streams(make_clip(tmp_path, spec), "a")[0]

        assert float(audio["duration"]) == pytest.approx(2.0, abs=0.1)


@requires_ffmpeg
class TestKeyframes:
    def test_the_gop_sets_the_distance_between_keyframes(self, tmp_path: Path) -> None:
        path = make_clip(tmp_path, ClipSpec(frames=48, gop=12))

        assert keyframe_times(path) == [0.0, 0.5, 1.0, 1.5]


@requires_ffmpeg
class TestRefusals:
    def test_an_existing_file_is_not_overwritten(self, tmp_path: Path) -> None:
        first = make_clip(tmp_path)
        before = first.read_bytes()

        with pytest.raises(FileExistsError, match=r"clip\.mp4"):
            make_clip(tmp_path, ClipSpec(frames=48))

        assert first.read_bytes() == before

    def test_ffmpegs_own_complaint_is_in_the_error(self, tmp_path: Path) -> None:
        with pytest.raises(RuntimeError, match=r"(?i)unknown encoder|not found|invalid"):
            make_clip(tmp_path, ClipSpec(video_codec="no_such_encoder"))


class TestSpecChecks:
    @pytest.mark.parametrize("frames", [0, -1])
    def test_a_clip_needs_a_frame(self, tmp_path: Path, frames: int) -> None:
        with pytest.raises(ValueError, match="at least one frame"):
            make_clip(tmp_path, ClipSpec(frames=frames))

    @pytest.mark.parametrize("name", ["", "sub/clip.mp4", "/abs.mp4"])
    def test_the_name_is_a_plain_file_name(self, tmp_path: Path, name: str) -> None:
        with pytest.raises(ValueError, match="plain file name"):
            make_clip(tmp_path, ClipSpec(name=name))
