"""The prefilter's measures: the ffmpeg calls, warm pixels, and values read from test clips."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from falkit.fetch_process import ProcessResult, SubprocessRunner
from falkit.frame_hash import distance
from falkit.prefilter_measure import (
    RASTER_HEIGHT,
    RASTER_WIDTH,
    PrefilterError,
    PrefilterValues,
    frame_stats,
    grey_of,
    is_warm,
    measure_prefilter,
    warm_share,
)

FRAME_LINE = "[Parsed_metadata_5 @ 0x1] frame:{n}    pts:0       pts_time:{n}"


def logged(*frames: dict[str, str]) -> str:
    lines = []
    for number, values in enumerate(frames):
        lines.append(FRAME_LINE.format(n=number))
        lines += [f"[Parsed_metadata_5 @ 0x1] lavfi.{key}={value}" for key, value in values.items()]
    return "\n".join(lines) + "\n"


def frame(blur: str = "4.5") -> dict[str, str]:
    return {
        "signalstats.YLOW": "40",
        "signalstats.YAVG": "120.5",
        "signalstats.YHIGH": "210",
        "signalstats.SATAVG": "60",
        "blur": blur,
    }


class Logs:
    def __init__(self, stderr: str, returncode: int = 0) -> None:
        self._result = ProcessResult(returncode, "", stderr)
        self.asked: list[list[str]] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.asked.append(list(args))
        return self._result


@pytest.fixture
def take(tmp_path: Path) -> Path:
    found = tmp_path / "take.mp4"
    found.write_bytes(b"not read: the runner is a fake")
    return found


class TestTheStats:
    def test_each_frame_keeps_its_luma_in_full_range_and_its_blur(self, take: Path) -> None:
        runner = Logs(logged(frame(), frame("nan")))

        found = frame_stats(take, runner)

        assert found == [
            {"YLOW": 40.0, "YAVG": 120.5, "YHIGH": 210.0, "blur": 4.5},
            {"YLOW": 40.0, "YAVG": 120.5, "YHIGH": 210.0, "blur": None},
        ]
        chain = runner.asked[0][runner.asked[0].index("-vf") + 1]
        assert "out_range=full,format=gray,signalstats,blurdetect" in chain
        assert chain.startswith("select=")

    def test_a_frame_that_misses_a_value_is_no_measure(self, take: Path) -> None:
        partial = {key: value for key, value in frame().items() if key != "blur"}

        with pytest.raises(PrefilterError, match="no whole frame"):
            frame_stats(take, Logs(logged(frame(), partial)))

    def test_a_value_that_is_no_number_is_named(self, take: Path) -> None:
        with pytest.raises(PrefilterError, match="gave YAVG as 'inf'"):
            frame_stats(take, Logs(logged(frame() | {"signalstats.YAVG": "inf"})))

    def test_a_failed_decode_keeps_ffmpeg_s_words(self, take: Path) -> None:
        runner = Logs("Invalid data found when processing input\n", returncode=1)

        with pytest.raises(PrefilterError, match=r"could not measure 'take\.mp4': Invalid data"):
            frame_stats(take, runner)


class TestWarmPixels:
    @pytest.mark.parametrize(
        ("rgb", "warm"),
        [
            ((224, 112, 32), True),
            ((200, 200, 40), True),
            ((128, 128, 128), False),
            ((40, 20, 10), False),
            ((200, 60, 120), False),
            ((32, 80, 192), False),
            ((150, 120, 110), False),
        ],
        ids=["orange", "yellow", "grey", "too dark", "magenta side", "blue", "too pale"],
    )
    def test_red_first_green_over_blue_and_enough_colour(
        self, rgb: tuple[int, int, int], warm: bool
    ) -> None:
        assert is_warm(*rgb) is warm

    def test_the_share_counts_every_pixel_of_every_raster(self) -> None:
        orange, blue = bytes((224, 112, 32)), bytes((32, 80, 192))

        assert warm_share([orange * 3 + blue, blue * 4]) == 3 / 8

    def test_grey_is_the_bt601_luma(self) -> None:
        assert grey_of(bytes((255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255))) == bytes(
            (76, 150, 29, 255)
        )


def _ffmpeg(*args: str) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", *args]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)


@requires_ffmpeg
class TestTestClips:
    @pytest.fixture(scope="class")
    def clips(self, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
        folder = tmp_path_factory.mktemp("clips")
        made = {
            "black": "color=black:size=320x180:rate=24:duration=1",
            "orange": "color=0xE07020:size=320x180:rate=24:duration=1",
            "pattern": "testsrc2=size=320x180:rate=24:duration=2",
        }
        # Black for its first 1.5 s, then the pattern: only the last sampled frame is bright.
        made["fade"] = f"{made['pattern']},drawbox=c=black:t=fill:enable='lt(t,1.5)'"
        for name, source in made.items():
            _ffmpeg("-f", "lavfi", "-i", source, "-y", str(folder / f"{name}.mp4"))
        _ffmpeg("-i", str(folder / "pattern.mp4"), "-vf", "boxblur=6", str(folder / "blurred.mp4"))
        _ffmpeg(
            "-f",
            "lavfi",
            "-i",
            "color=white:size=64x48",
            "-frames:v",
            "1",
            str(folder / "white.png"),
        )
        shutil.copy(folder / "pattern.mp4", folder / "copy.mp4")
        return {path.stem: path for path in folder.iterdir()}

    def measured(self, clips: dict[str, Path], name: str) -> PrefilterValues:
        return measure_prefilter(clips[name], SubprocessRunner())

    def test_black_and_white_are_the_ends_of_the_exposure(self, clips: dict[str, Path]) -> None:
        black, white = self.measured(clips, "black"), self.measured(clips, "white")

        assert (black.exposure, black.brightest, black.widest_spread, black.frames) == (0, 0, 0, 2)
        assert (white.exposure, white.brightest, white.widest_spread, white.frames) == (1, 1, 0, 1)

    def test_the_brightest_frame_and_the_widest_spread_are_of_one_frame_each(
        self, clips: dict[str, Path]
    ) -> None:
        found = self.measured(clips, "fade")

        assert found.frames == 4
        assert found.exposure < 0.2 < 0.4 < found.brightest
        assert found.widest_spread > 0.5

    def test_a_blurred_copy_reads_far_blurrier_and_keeps_its_light(
        self, clips: dict[str, Path]
    ) -> None:
        sharp, blurred = self.measured(clips, "pattern"), self.measured(clips, "blurred")

        assert sharp.blur < 10 < 30 < blurred.blur
        assert blurred.exposure == pytest.approx(sharp.exposure, abs=0.01)

    def test_an_orange_clip_is_warm_all_over_and_black_not_at_all(
        self, clips: dict[str, Path]
    ) -> None:
        assert self.measured(clips, "orange").warm_share == 1.0
        assert self.measured(clips, "black").warm_share == 0.0

    def test_a_copy_hashes_alike_and_another_picture_does_not(self, clips: dict[str, Path]) -> None:
        pattern, copy = self.measured(clips, "pattern"), self.measured(clips, "copy")

        assert distance(pattern.hash, copy.hash) == 0
        assert pattern == copy
        assert distance(pattern.hash, self.measured(clips, "black").hash) > 0

    def test_the_kept_fields_are_the_ledger_s(self, clips: dict[str, Path]) -> None:
        found = self.measured(clips, "pattern").as_document()

        assert set(found) == {"exposure", "blur", "warm_share", "hash"}
        assert (RASTER_WIDTH, RASTER_HEIGHT) == (64, 36)
