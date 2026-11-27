"""A take whose sound outlasts its picture: the judge's last frame is the last picture frame."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from falkit.fetch_process import ProcessRunner, SubprocessRunner
from falkit.judge_contact import ContactSheets, prepare_folder, render_contact
from falkit.judge_layout import Layout, plan_layout
from falkit.judge_take_scan import TakeScan, scan_take
from falkit.motion_thresholds import shipped_thresholds

PICTURE_FRAMES = 24
RATE = 12
SOUND_SECONDS = 2.6
SIZE = (160, 90)
# Frame 12 of 24 lies a second before the end, where the 0.8.0 grab landed.
A_SECOND_BEFORE_THE_END = PICTURE_FRAMES - RATE - 1
SAME_PICTURE_MEAN_GAP = 2.0
OTHER_PICTURE_MEAN_GAP = 8.0


@dataclass(frozen=True)
class Outlasting:
    """The clip, how its decoded frames look, and the sheets drawn from it."""

    clip: Path
    frames: tuple[bytes, ...]
    times: tuple[float, ...]
    scan: TakeScan
    layout: Layout
    sheets: ContactSheets
    large_last: bytes


def _run(command: list[str]) -> bytes:
    done = subprocess.run(command, capture_output=True, check=True, timeout=120)
    return done.stdout


def _make_clip(path: Path) -> Path:
    """24 frames of a moving test card against 2.6 s of sound, in one container."""
    make = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    picture = f"testsrc2=s={SIZE[0]}x{SIZE[1]}:r={RATE}:d={PICTURE_FRAMES / RATE}"
    sound = f"sine=frequency=440:duration={SOUND_SECONDS}"
    _run(
        [
            *make,
            *["-f", "lavfi", "-i", picture, "-f", "lavfi", "-i", sound],
            *["-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
        ]
    )
    return path


def _decoded_frames(clip: Path) -> tuple[bytes, ...]:
    """Every picture frame as RGB, decoded without any filter that picks or times frames."""
    command = [
        *["ffmpeg", "-nostdin", "-v", "error", "-i", str(clip), "-an", "-fps_mode", "passthrough"],
        *["-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
    ]
    data = _run(command)
    size = SIZE[0] * SIZE[1] * 3
    assert len(data) % size == 0, "the decode is not a whole number of frames"
    return tuple(data[place : place + size] for place in range(0, len(data), size))


def _frame_times(clip: Path) -> tuple[float, ...]:
    command = [
        *["ffprobe", "-v", "error", "-select_streams", "v:0"],
        *[
            "-show_entries",
            "frame=pts_time",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(clip),
        ],
    ]
    return tuple(float(line) for line in _run(command).decode().split() if line.strip())


def _container_seconds(clip: Path) -> float:
    command = [
        *["ffprobe", "-v", "error", "-show_entries", "format=duration"],
        *["-of", "csv=p=0", str(clip)],
    ]
    return float(_run(command).decode().strip())


def _as_rgb(picture: Path) -> bytes:
    command = [
        *["ffmpeg", "-nostdin", "-v", "error", "-i", str(picture)],
        *["-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
    ]
    return _run(command)


def mean_gap(one: bytes, other: bytes) -> float:
    """The mean difference of two pictures of one size, in levels of a colour channel."""
    assert len(one) == len(other), "the pictures differ in size"
    return sum(abs(left - right) for left, right in zip(one, other, strict=True)) / len(one)


@pytest.fixture(scope="module")
def outlasting(tmp_path_factory: pytest.TempPathFactory) -> Outlasting:
    root = tmp_path_factory.mktemp("outlasting")
    clip = _make_clip(root / "take.mp4")
    assert _container_seconds(clip) > PICTURE_FRAMES / RATE + 0.4, "the sound must outlast the film"
    runner: ProcessRunner = SubprocessRunner()
    scan = scan_take(clip, runner, shipped_thresholds())
    layout = plan_layout(scan)
    sheets = render_contact(clip, layout, prepare_folder(root / "pictures"), runner)
    return Outlasting(
        clip,
        _decoded_frames(clip),
        _frame_times(clip),
        scan,
        layout,
        sheets,
        _as_rgb(sheets.last_large),
    )


@requires_ffmpeg
class TestATakeWhoseSoundOutlastsItsPicture:
    def test_the_decode_holds_the_frames_the_picture_has_and_none_for_the_sound(
        self, outlasting: Outlasting
    ) -> None:
        assert len(outlasting.frames) == PICTURE_FRAMES
        assert len(outlasting.times) == PICTURE_FRAMES

    def test_the_layout_counts_the_last_frame_as_the_last_decoded_one(
        self, outlasting: Outlasting
    ) -> None:
        assert outlasting.scan.frames == PICTURE_FRAMES
        assert outlasting.layout.last.frame == PICTURE_FRAMES

    def test_the_last_frame_is_timed_by_the_picture_and_not_by_the_container(
        self, outlasting: Outlasting
    ) -> None:
        assert outlasting.layout.last.seconds == pytest.approx(outlasting.times[-1], abs=1e-3)
        assert outlasting.layout.last.seconds < SOUND_SECONDS - 0.5

    def test_no_cell_lies_past_the_last_frame_of_the_picture(self, outlasting: Outlasting) -> None:
        cells = [cell for picture in outlasting.layout.pictures for cell in picture.cells]

        assert cells
        assert max(cell.seconds for cell in cells) <= outlasting.times[-1] + 1e-3
        assert max(cell.frame for cell in cells) <= PICTURE_FRAMES

    def test_every_cell_is_timed_as_its_frame_is(self, outlasting: Outlasting) -> None:
        cells = [cell for picture in outlasting.layout.pictures for cell in picture.cells]

        assert all(
            cell.seconds == pytest.approx(outlasting.times[cell.frame - 1], abs=1e-3)
            for cell in cells
        )

    def test_the_large_last_frame_is_the_last_decoded_frame(self, outlasting: Outlasting) -> None:
        gap = mean_gap(outlasting.large_last, outlasting.frames[-1])

        assert gap < SAME_PICTURE_MEAN_GAP

    def test_the_large_last_frame_is_not_the_frame_a_second_before_the_end(
        self, outlasting: Outlasting
    ) -> None:
        old_grab = outlasting.frames[A_SECOND_BEFORE_THE_END]

        assert mean_gap(outlasting.large_last, old_grab) > OTHER_PICTURE_MEAN_GAP

    def test_the_last_frame_is_told_apart_from_the_one_before_it(
        self, outlasting: Outlasting
    ) -> None:
        # A grab one frame short would still look close, so the pin needs frames that differ.
        before = outlasting.frames[-2]

        assert mean_gap(outlasting.large_last, outlasting.frames[-1]) < mean_gap(
            outlasting.large_last, before
        )
