"""The series look check: frames spread across a file, the distance of two looks, and real clips
read by ffmpeg against a reference."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
import verify_docs as vd
from dvrkit.master_frames import FfmpegFrames, FrameReadError, Rgb, Shape
from dvrkit.verify_model import SERIES_LOOK, CheckResult, Footage, Level
from dvrkit.verify_readers import FileMeasures
from dvrkit.verify_series import (
    DELTA_E_LIMIT,
    LEVELS,
    LUMA_SHIFT_LIMIT,
    LookReading,
    SeriesLook,
    look_distance,
    spread,
)
from media_files import requires_ffmpeg

# A colourful picture, so that a saturation grade moves its mean colour.
SOURCE = "gradients=size=320x240:rate=24:duration=1:c0=0xC07040:c1=0x305080:seed=3"
GRADES = {
    "episode.mkv": "null",
    "saturated.mkv": "eq=saturation=1.2",
    "brighter.mkv": "eq=brightness=0.05",
}


def reading(lab: tuple[float, float, float], level: int) -> LookReading:
    shares = np.zeros(LEVELS)
    shares[level] = 1.0
    return LookReading(1, lab, shares)


class TestSpread:
    def test_a_short_file_gives_every_frame(self) -> None:
        assert spread(5) == [0, 1, 2, 3, 4]

    def test_a_long_file_gives_frames_evenly_with_the_first_and_the_last(self) -> None:
        assert spread(100, 5) == [0, 25, 50, 74, 99]

    def test_one_sample_is_the_first_frame(self) -> None:
        assert spread(100, 1) == [0]

    @pytest.mark.parametrize(("count", "samples"), [(0, 24), (10, 0)])
    def test_nothing_to_sample_is_refused(self, count: int, samples: int) -> None:
        with pytest.raises(ValueError, match="need a frame and a sample at least"):
            spread(count, samples)


class TestLookDistance:
    def test_two_equal_readings_are_no_distance_apart(self) -> None:
        one = reading((50.0, 10.0, -5.0), 120)
        distance = look_distance(one, one)
        assert (distance.luma_shift, distance.delta_e) == (0.0, 0.0)

    def test_the_luma_shift_is_how_far_the_histogram_moved_in_code_values(self) -> None:
        distance = look_distance(reading((50.0, 0.0, 0.0), 100), reading((50.0, 0.0, 0.0), 107))
        assert distance.luma_shift == pytest.approx(7.0)


class Frames:
    """Gives one solid picture per file, or the error a broken decode raises."""

    def __init__(self, colours: dict[str, tuple[int, int, int] | Exception]) -> None:
        self.colours = colours

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        colour = self.colours[path.name]
        if isinstance(colour, Exception):
            raise colour
        picture = np.full((shape.height, shape.width, 3), colour, np.uint8)
        yield iter([(number, picture) for number in numbers])


def footage(name: str, **changes: object) -> Footage:
    return Footage(Path(name), vd.measures(**changes))


def levels(result: CheckResult) -> dict[str, str]:
    return {finding.code: finding.level.value for finding in result.findings}


class TestJudging:
    def test_the_same_colour_passes_both_rules(self) -> None:
        look = SeriesLook(Frames({"a.mp4": (90, 120, 160), "b.mp4": (90, 120, 160)}))
        result = look.check(footage("a.mp4"), footage("b.mp4"))
        assert result.id == SERIES_LOOK
        assert levels(result) == {"series_look_luma": "pass", "series_look_colour": "pass"}

    def test_a_far_colour_warns_and_never_fails(self) -> None:
        look = SeriesLook(Frames({"a.mp4": (200, 60, 40), "b.mp4": (40, 60, 200)}))
        result = look.check(footage("a.mp4"), footage("b.mp4"))
        assert levels(result) == {"series_look_luma": "warn", "series_look_colour": "warn"}
        colour = result.findings[1]
        assert colour.wanted == f"up to {DELTA_E_LIMIT:g}"
        assert colour.message.endswith(f"over {DELTA_E_LIMIT:g}")

    def test_a_reference_that_cannot_be_decoded_is_a_warning_with_the_reason(self) -> None:
        broken = FrameReadError("ffmpeg gave no output stream for b.mp4")
        look = SeriesLook(Frames({"a.mp4": (90, 120, 160), "b.mp4": broken}))
        result = look.check(footage("a.mp4"), footage("b.mp4"))
        assert levels(result) == {"series_look_unmeasurable": "warn"}
        assert result.findings[0].message == (
            "the look cannot be compared with the reference: ffmpeg gave no output stream for b.mp4"
        )

    def test_a_file_without_a_picture_is_a_warning(self) -> None:
        look = SeriesLook(Frames({}))
        result = look.check(footage("a.mp4", facts=vd.facts(video=None)), footage("b.mp4"))
        assert levels(result) == {"series_look_unmeasurable": "warn"}
        assert result.findings[0].message.endswith("a.mp4 has no picture to read")

    def test_a_frame_source_without_frames_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the frame source must have frames"):
            SeriesLook(object())  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def graded(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """One second of the same picture under each grade, lossless, and an H.264 copy of it."""
    folder = tmp_path_factory.mktemp("series_look")
    made = {}
    for name, grade in GRADES.items():
        made[name] = folder / name
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", SOURCE, "-vf", grade]
        command += ["-c:v", "ffv1", "-pix_fmt", "yuv444p", str(made[name])]
        subprocess.run(command, check=True, timeout=60)
    made["h264.mp4"] = folder / "h264.mp4"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(made["episode.mkv"])]
    command += ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(made["h264.mp4"])]
    subprocess.run(command, check=True, timeout=60)
    made["copy.mkv"] = folder / "copy.mkv"
    shutil.copyfile(made["episode.mkv"], made["copy.mkv"])
    return made


def real(path: Path) -> Footage:
    return Footage(path, FileMeasures(path))


def distances(result: CheckResult) -> tuple[object, object]:
    luma, colour = result.findings
    return luma.measured, colour.measured


@requires_ffmpeg
class TestRealClips:
    @pytest.fixture(scope="class")
    def look(self) -> SeriesLook:
        return SeriesLook(FfmpegFrames())

    def test_the_same_clip_reads_no_distance(
        self, look: SeriesLook, graded: dict[str, Path]
    ) -> None:
        result = look.check(real(graded["copy.mkv"]), real(graded["episode.mkv"]))
        assert distances(result) == (0.0, 0.0)
        assert result.level is Level.PASS

    @pytest.mark.parametrize(
        ("grey", "level"), [(106, "pass"), (109, "pass"), (112, "warn")], ids=["6", "9", "12"]
    )
    def test_the_luma_limit_lets_a_content_sized_shift_pass(self, grey: int, level: str) -> None:
        look = SeriesLook(Frames({"a.mp4": (100, 100, 100), "b.mp4": (grey, grey, grey)}))
        result = look.check(footage("a.mp4"), footage("b.mp4"))
        assert levels(result)["series_look_luma"] == level

    def test_a_lossy_copy_reads_near_zero(self, look: SeriesLook, graded: dict[str, Path]) -> None:
        result = look.check(real(graded["h264.mp4"]), real(graded["episode.mkv"]))
        luma, colour = distances(result)
        assert isinstance(luma, float)
        assert isinstance(colour, float)
        assert luma < LUMA_SHIFT_LIMIT / 2
        assert colour < DELTA_E_LIMIT / 2
        assert result.level is Level.PASS

    def test_a_saturation_raised_by_a_fifth_reads_over_the_colour_limit(
        self, look: SeriesLook, graded: dict[str, Path]
    ) -> None:
        result = look.check(real(graded["saturated.mkv"]), real(graded["episode.mkv"]))
        assert levels(result) == {"series_look_luma": "pass", "series_look_colour": "warn"}
        colour = distances(result)[1]
        assert isinstance(colour, float)
        assert colour > DELTA_E_LIMIT

    def test_a_brighter_grade_reads_over_the_luma_limit(
        self, look: SeriesLook, graded: dict[str, Path]
    ) -> None:
        result = look.check(real(graded["brighter.mkv"]), real(graded["episode.mkv"]))
        assert levels(result)["series_look_luma"] == "warn"
        luma = distances(result)[0]
        assert isinstance(luma, float)
        assert luma > LUMA_SHIFT_LIMIT

    def test_a_reference_that_is_no_video_is_a_warning(
        self, look: SeriesLook, graded: dict[str, Path], tmp_path: Path
    ) -> None:
        text = tmp_path / "text.mkv"
        text.write_text("this is not media\n", encoding="utf-8")
        result = look.check(real(graded["episode.mkv"]), real(text))
        assert levels(result) == {"series_look_unmeasurable": "warn"}
