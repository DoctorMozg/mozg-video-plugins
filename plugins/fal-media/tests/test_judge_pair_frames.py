"""The frames of a pair sheet: which frames each side shows, and how ffmpeg is asked for them."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_motion_docs import scan_at, scan_of
from fal_scan_docs import HIGH, WIDE, Clips, clips
from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.fetch_process import ProcessResult, SubprocessRunner
from falkit.judge_pair_frames import (
    PairFrame,
    PairFrames,
    PairFramesError,
    pair_frames,
    render_pair_frames,
)

CALM = scan_of(72)


class DrawingRunner:
    """Draws every picture ffmpeg is asked for, so the calls can be read; `skip` leaves one out."""

    def __init__(self, returncode: int = 0, stderr: str = "", skip: str | None = None) -> None:
        self.calls: list[tuple[tuple[str, ...], float]] = []
        self._result = ProcessResult(returncode, "", stderr)
        self._skip = skip

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((tuple(args), timeout))
        for each in args:
            if each.endswith(".png") and (self._skip is None or self._skip not in each):
                Path(each).write_bytes(b"png")
        return self._result

    def graph(self, call: int) -> str:
        args = self.calls[call][0]
        return args[args.index("-filter_complex") + 1]


@pytest.fixture
def takes(tmp_path: Path) -> tuple[Path, Path]:
    earlier, later = tmp_path / "a.mp4", tmp_path / "b.mp4"
    earlier.write_bytes(b"video")
    later.write_bytes(b"video")
    return earlier, later


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "pair"
    path.mkdir()
    return path


def refs(frames: PairFrames) -> list[tuple[str, int, float]]:
    return [(each.ref, each.frame, each.asked_s) for each in frames.all]


class TestTheFrames:
    def test_each_side_shows_its_point_and_half_a_second_away_from_the_joint(self) -> None:
        frames = pair_frames(CALM, 1.5, CALM, 0.0)

        assert frames.earlier == (
            PairFrame("A1", "earlier", 25, 1.0, 1.0),
            PairFrame("A2", "earlier", 37, 1.5, 1.5),
        )
        assert frames.later == (
            PairFrame("B1", "later", 1, 0.0, 0.0),
            PairFrame("B2", "later", 13, 0.5, 0.5),
        )

    def test_a_point_between_two_frames_takes_the_nearest(self) -> None:
        uneven = scan_at((0.0, 0.4, 1.0, 1.1))

        assert refs(pair_frames(uneven, 1.06, uneven, 0.3)) == [
            ("A1", 2, 0.56),
            ("A2", 4, 1.06),
            ("B1", 2, 0.3),
            ("B2", 3, 0.8),
        ]

    def test_half_a_second_off_that_falls_on_the_point_leaves_the_point_alone(self) -> None:
        short = scan_of(6)

        assert refs(pair_frames(short, 0.0, short, 6 / 24)) == [("A1", 1, 0.0), ("B1", 6, 0.25)]

    def test_a_point_past_the_end_shows_the_last_frame_and_says_so(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="falkit.judge_pair_frames"):
            frames = pair_frames(CALM, 9.0, CALM, 0.0)

        assert frames.earlier[-1].frame == 72
        assert "the earlier take's point at 9.00 s lies past its end" in caplog.text

    def test_a_ref_finds_its_frame_and_another_finds_none(self) -> None:
        frames = pair_frames(CALM, 1.5, CALM, 0.0)

        assert frames.locate("B2") == frames.later[1]
        assert frames.locate("A3") is None

    @pytest.mark.parametrize(
        ("earlier", "out_s", "why"),
        [
            (CALM, -0.5, "the earlier point must be seconds, 0 or more, got -0.5"),
            (CALM, "1.5", "the earlier point must be seconds, 0 or more, got '1.5'"),
            ("scan", 1.5, "earlier must be the scan of a take with frames, got 'scan'"),
        ],
    )
    def test_what_is_no_scan_or_no_point_is_refused(
        self, earlier: object, out_s: object, why: str
    ) -> None:
        with pytest.raises(ValueError, match=why):
            pair_frames(earlier, out_s, CALM, 0.0)  # type: ignore[arg-type]


class TestDrawingThem:
    def test_each_take_is_decoded_once_for_its_frames_picked_by_number(
        self, takes: tuple[Path, Path], folder: Path
    ) -> None:
        runner = DrawingRunner()

        drawn = render_pair_frames(*takes, pair_frames(CALM, 1.5, CALM, 0.0), folder, runner)

        assert [call[0][call[0].index("-i") + 1] for call in runner.calls] == [
            str(takes[0]),
            str(takes[1]),
        ]
        assert "select=eq(n\\,24)" in runner.graph(0)
        assert "select=eq(n\\,36)" in runner.graph(0)
        assert "select=eq(n\\,0)" in runner.graph(1)
        assert {call[1] for call in runner.calls} == {SCAN_TIMEOUT_SECONDS}
        assert [path.name for path in drawn] == [
            "pair-A1-f025.png",
            "pair-A2-f037.png",
            "pair-B1-f001.png",
            "pair-B2-f013.png",
        ]
        assert all(path.parent == folder and path.is_file() for path in drawn)

    def test_a_failed_ffmpeg_is_refused_with_its_own_words(
        self, takes: tuple[Path, Path], folder: Path
    ) -> None:
        runner = DrawingRunner(returncode=1, stderr="Invalid data found")

        with pytest.raises(PairFramesError, match=r"no frame of 'a\.mp4': Invalid data found"):
            render_pair_frames(*takes, pair_frames(CALM, 1.5, CALM, 0.0), folder, runner)

    def test_a_frame_left_undrawn_is_named(self, takes: tuple[Path, Path], folder: Path) -> None:
        runner = DrawingRunner(skip="pair-B2")

        with pytest.raises(PairFramesError, match=r"left no picture at pair-B2-f013\.png"):
            render_pair_frames(*takes, pair_frames(CALM, 1.5, CALM, 0.0), folder, runner)

    def test_a_take_that_is_not_there_is_refused_before_ffmpeg_runs(
        self, takes: tuple[Path, Path], folder: Path
    ) -> None:
        runner = DrawingRunner()
        frames = pair_frames(CALM, 1.5, CALM, 0.0)

        with pytest.raises(ValueError, match="the later take must be a file"):
            render_pair_frames(takes[0], folder / "gone.mp4", frames, folder, runner)
        assert runner.calls == []


def grey_at(path: Path, x: int, y: int) -> int:
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert len(done.stdout) == WIDE * HIGH, "a frame is drawn at the take's own size"
    return done.stdout[y * WIDE + x]


def kind_of(path: Path) -> str:
    """`across` for the shot ramping left to right, `down` for the one ramping top to bottom."""
    middle = HIGH // 2
    edge = abs(grey_at(path, 150, middle) - grey_at(path, 120, middle))
    return "across" if edge > 20 else "down"


@pytest.fixture(scope="module")
def real() -> Clips:
    return clips()


@requires_ffmpeg
class TestWithTheRealFfmpeg:
    def test_the_frames_before_a_cut_show_one_shot_and_those_after_it_the_other(
        self, real: Clips, folder: Path
    ) -> None:
        # The clip holds 30 frames of one shot, then 30 of another: the cut falls at 30/24 s.
        frames = pair_frames(scan_of(60), 29 / 24, scan_of(60), 30 / 24)

        drawn = render_pair_frames(real.cut, real.cut, frames, folder, SubprocessRunner())

        assert [kind_of(path) for path in drawn] == ["across", "across", "down", "down"]
