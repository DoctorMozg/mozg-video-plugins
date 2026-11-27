"""Frames by number from the ffmpeg pipe: a real clip, then stand-ins for the ways it fails."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from dvrkit.master_frames import FfmpegFrames, FrameReadError, Rgb, Shape
from media_files import requires_ffmpeg

WIDTH, HEIGHT = 32, 18
FRAME_BYTES = WIDTH * HEIGHT * 3
AS_DECODED = Shape(WIDTH, HEIGHT)
CLIP = Path("/takes/a.mov")
COUNT = 10
# One flat colour per frame, far enough apart that a frame off by one cannot pass for its neighbour.
COLOURS = [(20 * n + 10, 230 - 20 * n, 60 + 10 * n) for n in range(COUNT)]
# Through 4:4:4 Rec.709 and back, a flat colour comes out within a few levels.
COLOUR_TOLERANCE = 3


def read(
    reader: FfmpegFrames, numbers: Iterable[int], path: Path = CLIP, shape: Shape = AS_DECODED
) -> list[tuple[int, Rgb]]:
    with reader.frames(path, shape, numbers) as frames:
        return list(frames)


def stand_in(program: str, starts: list[list[str]] | None = None) -> Callable[..., Any]:
    """Starts a small Python program where ffmpeg would run, with the same pipes."""

    def spawn(command: list[str], **pipes: Any) -> subprocess.Popen[bytes]:  # noqa: ANN401
        if starts is not None:
            starts.append(command)
        return subprocess.Popen([sys.executable, "-c", program], **pipes)

    return spawn


def writes_at(pixels: int, *frames: int, cut: int = 0) -> str:
    """A program that writes frames of `pixels` pixels, each filled with its number, then `cut`
    bytes of one more."""
    body = "".join(f"o.write(bytes([{n}]) * {pixels * 3}); " for n in frames)
    return f"import sys; o = sys.stdout.buffer; {body}o.write(bytes({cut})); o.flush()"


def writes(*frames: int, cut: int = 0) -> str:
    return writes_at(WIDTH * HEIGHT, *frames, cut=cut)


def make_clip(folder: Path) -> Path:
    """COUNT frames of flat colours, near-lossless in 4:4:4 Rec.709 limited range."""
    raw = b"".join(bytes(colour) * (WIDTH * HEIGHT) for colour in COLOURS)
    path = folder / "colours.mkv"
    source = [
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-r",
        "24",
        "-i",
        "-",
    ]
    convert = ["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-pix_fmt", "yuv444p"]
    command = ["ffmpeg", "-nostdin", "-v", "error", *source, *convert, "-c:v", "ffv1", str(path)]
    subprocess.run(command, input=raw, check=True, timeout=60)
    return path


@requires_ffmpeg
class TestARealClip:
    def test_each_frame_asked_for_comes_back_once_in_file_order(self, tmp_path: Path) -> None:
        clip = make_clip(tmp_path)

        shown = read(FfmpegFrames(), [7, 2, 7, 9], clip)

        assert [number for number, _ in shown] == [2, 7, 9]
        for number, picture in shown:
            assert picture.shape == (HEIGHT, WIDTH, 3)
            assert picture.dtype == np.uint8
            mean = picture.reshape(-1, 3).mean(axis=0)
            assert mean == pytest.approx(COLOURS[number], abs=COLOUR_TOLERANCE)

    def test_a_frame_past_the_end_is_counted(self, tmp_path: Path) -> None:
        clip = make_clip(tmp_path)

        with pytest.raises(FrameReadError, match=r"^colours\.mkv gave 1 of the 2 frames asked"):
            read(FfmpegFrames(), [3, COUNT], clip)

    def test_a_missing_file_gives_ffmpeg_s_reason(self, tmp_path: Path) -> None:
        with pytest.raises(FrameReadError, match="No such file or directory"):
            read(FfmpegFrames(), [0], tmp_path / "gone.mov")

    def test_a_shape_brings_the_picture_to_its_size_after_it_is_rgb(self, tmp_path: Path) -> None:
        clip = make_clip(tmp_path)
        boxed = Shape(16, 16, "scale=16:9:flags=area,pad=16:16:0:(oh-ih)/2:black")

        ((number, picture),) = read(FfmpegFrames(), [4], clip, boxed)

        assert (number, picture.shape) == (4, (16, 16, 3))
        assert picture[:3].max() == 0
        assert picture[6:10].reshape(-1, 3).mean(axis=0) == pytest.approx(
            COLOURS[4], abs=COLOUR_TOLERANCE
        )


class TestStandIns:
    def test_ffmpeg_is_asked_for_exactly_the_wanted_frames_of_the_first_picture(self) -> None:
        starts: list[list[str]] = []

        read(FfmpegFrames(spawn=stand_in(writes(1, 2), starts)), [4, 1])

        assert starts[0][:8] == [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(CLIP),
            "-map",
            "0:v:0",
        ]
        assert starts[0][8] == "-vf"
        assert starts[0][9].startswith("select='eq(n\\,1)+eq(n\\,4)'")
        assert starts[0][9].endswith(",format=rgb24")
        assert starts[0][-3:] == ["-f", "rawvideo", "-"]

    def test_a_shape_s_filters_follow_the_rgb_conversion_and_end_in_rgb(self) -> None:
        starts: list[list[str]] = []
        shape = Shape(4, 2, "scale=4:2")

        ((_, picture),) = read(
            FfmpegFrames(spawn=stand_in(writes_at(4 * 2, 7), starts)), [0], shape=shape
        )

        assert starts[0][9].endswith(",format=rgb24,scale=4:2,format=rgb24")
        assert picture.shape == (2, 4, 3)

    def test_pictures_are_cut_row_by_row_in_file_order(self) -> None:
        shown = read(FfmpegFrames(spawn=stand_in(writes(9, 3))), [5, 2])

        assert [number for number, _ in shown] == [2, 5]
        assert [int(picture.min()) for _, picture in shown] == [9, 3]
        assert [int(picture.max()) for _, picture in shown] == [9, 3]

    def test_a_stream_that_ends_inside_a_frame_gives_the_last_lines_ffmpeg_said(self) -> None:
        program = writes(1, cut=FRAME_BYTES - 1) + (
            "; sys.stderr.write('one\\ntwo\\nthree\\nfour\\n'); sys.exit(1)"
        )

        with pytest.raises(
            FrameReadError,
            match=r"^a\.mov gave 1 of the 2 frames asked for at 32x18: two \| three \| four$",
        ):
            read(FfmpegFrames(spawn=stand_in(program)), [0, 1])

    def test_a_silent_program_is_stopped_at_the_time_limit(self) -> None:
        reader = FfmpegFrames(spawn=stand_in("import time; time.sleep(30)"), frame_timeout_s=0.3)

        with pytest.raises(FrameReadError, match=r"^ffmpeg gave no frame within 0.3 s for a\.mov$"):
            read(reader, [0])

    def test_ffmpeg_is_ended_once_the_last_wanted_frame_is_read(self) -> None:
        started: list[subprocess.Popen[bytes]] = []

        def spawn(command: list[str], **pipes: Any) -> subprocess.Popen[bytes]:  # noqa: ANN401
            hang = writes(1) + "; import time; time.sleep(30)"
            started.append(subprocess.Popen([sys.executable, "-c", hang], **pipes))
            return started[-1]

        read(FfmpegFrames(spawn=spawn), [0])

        assert started[0].wait(timeout=5) != 0

    def test_a_program_that_cannot_start_is_named(self) -> None:
        def missing(command: list[str], **pipes: Any) -> subprocess.Popen[bytes]:  # noqa: ANN401
            raise FileNotFoundError(2, "No such file or directory", "ffmpeg")

        with pytest.raises(FrameReadError, match=r"^cannot start ffmpeg for a\.mov: "):
            read(FfmpegFrames(spawn=missing), [0])


class TestRefusals:
    @pytest.mark.parametrize(
        ("path", "shape", "numbers", "says"),
        [
            ("a.mov", AS_DECODED, [0], "the path must be a Path"),
            (CLIP, (32, 18), [0], "the shape must be a Shape"),
            (CLIP, AS_DECODED, 5, "frame numbers must be a list of whole numbers, got 5"),
            (CLIP, AS_DECODED, [], "frame numbers must not be empty"),
            (CLIP, AS_DECODED, [-1], "frame numbers cannot be negative"),
            (CLIP, AS_DECODED, [1.5], "frame numbers must be whole numbers"),
        ],
        ids=["path", "shape", "no-list", "empty", "negative", "fraction"],
    )
    def test_a_bad_call_is_refused_before_ffmpeg_starts(
        self, path: object, shape: object, numbers: object, says: str
    ) -> None:
        starts: list[list[str]] = []

        with pytest.raises(ValueError, match=says):
            read(FfmpegFrames(spawn=stand_in("", starts)), numbers, path, shape)  # type: ignore[arg-type]

        assert starts == []

    @pytest.mark.parametrize(
        ("size", "filters", "says"),
        [
            ((0, 18), "", "the picture width must be a whole number, 1 or more"),
            ((32, 1.5), "", "the picture height must be a whole number, 1 or more"),
            ((32, 18), "  ", "the shape filters must be a non-empty text"),
        ],
    )
    def test_a_shape_without_a_picture_or_with_blank_filters_is_refused(
        self, size: tuple[int, int], filters: str, says: str
    ) -> None:
        with pytest.raises(ValueError, match=says):
            Shape(*size, filters)

    @pytest.mark.parametrize(
        ("options", "says"),
        [
            ({"spawn": None}, "spawn and timer must be callable"),
            ({"timer": 5}, "spawn and timer must be callable"),
            ({"frame_timeout_s": 0}, "the frame time limit in seconds"),
        ],
    )
    def test_construction_is_checked(self, options: dict[str, object], says: str) -> None:
        with pytest.raises(ValueError, match=says):
            FfmpegFrames(**options)  # type: ignore[arg-type]
