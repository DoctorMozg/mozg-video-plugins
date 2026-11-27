"""A video reference on a judge sheet: drawn as one strip of frames, never listed as not found."""

from __future__ import annotations

import struct
import subprocess
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_plan_docs import MakeFile
from falkit.fetch_process import SubprocessRunner
from falkit.judge_contact import CELL_WIDTH
from falkit.judge_files import ReferenceFile
from falkit.judge_reference_video import video_strips
from falkit.judge_render import _reference_lines


def a_clip(path: Path, seconds: int) -> Path:
    command = [
        *["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi"],
        *["-i", f"testsrc=size=640x360:rate=10:duration={seconds}", "-pix_fmt", "yuv420p"],
        str(path),
    ]
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    return path


def size_of(png: Path) -> tuple[int, int]:
    width, height = struct.unpack(">II", png.read_bytes()[16:24])
    return width, height


@requires_ffmpeg
class TestAVideoReference:
    @pytest.mark.parametrize("seconds", [1, 5])
    def test_it_is_one_strip_of_bounded_size(self, tmp_path: Path, seconds: int) -> None:
        clip = a_clip(tmp_path / "dance.mp4", seconds)
        folder = tmp_path / "pictures"
        folder.mkdir()
        listed = ReferenceFile("R2", "@file:dance.mp4", None, clip, "is not a picture", video=clip)

        [shown] = video_strips([listed], folder, SubprocessRunner())

        assert shown.problem is None
        assert shown.path == folder / "reference-R2-strip.png"
        width, height = size_of(shown.path)
        assert width <= 4 * (CELL_WIDTH + 3) + 3
        assert height <= 2 * (CELL_WIDTH + 3) + 3
        assert shown.frames is not None
        assert "8 frames" in shown.frames
        assert f"of {seconds:.2f} s" in shown.frames

    def test_the_sheet_lists_the_strip_and_no_fault(self, tmp_path: Path) -> None:
        clip = a_clip(tmp_path / "dance.mp4", 2)
        folder = tmp_path / "pictures"
        folder.mkdir()
        listed = ReferenceFile("R2", "@file:dance.mp4", None, clip, "is not a picture", video=clip)

        lines = _reference_lines(video_strips([listed], folder, SubprocessRunner()))

        assert "NOT FOUND" not in "\n".join(lines)
        assert "video: 8 frames" in lines[-1]

    def test_a_file_that_is_no_video_keeps_its_reason(self, tmp_path: Path) -> None:
        broken = tmp_path / "dance.mp4"
        broken.write_bytes(b"not a video")
        folder = tmp_path / "pictures"
        folder.mkdir()
        listed = ReferenceFile(
            "R2", "@file:dance.mp4", None, broken, "is not a picture", video=broken
        )

        [shown] = video_strips([listed], folder, SubprocessRunner())

        assert shown.problem is not None
        assert shown.path == broken


def test_a_reference_that_is_a_picture_is_left_alone(tmp_path: Path, make_file: MakeFile) -> None:
    photo = make_file("refs/mara.png", b"mara")
    listed = ReferenceFile("R1", "@file:mara.png", None, photo)

    assert video_strips([listed], tmp_path, SubprocessRunner()) == [listed]
