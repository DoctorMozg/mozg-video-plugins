"""A view of a place that came back as its base plate, or as its mirror, did not move the camera."""

from __future__ import annotations

import io
import json
import os
import shutil
import struct
import zlib
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.app import build_command_line
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.errors import DramaError
from dramakit.view_similarity import GRID, Verdict, compare

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

# The plates folder of the 0.16.0 live check, two views drawn as edits of the hall plate; it is
# read-only and lives outside the repo, so the test runs only where the variable names it.
LIVE_CHECK = Path(os.environ.get("DRAMAKIT_LIVE_CHECK_PLATES", "/nonexistent"))
needs_live_check = pytest.mark.skipif(
    not LIVE_CHECK.is_dir(), reason="the live-check pictures are not here"
)


def ramp(slope: int) -> bytes:
    """A grid that brightens to the right (slope 1) or to the left (slope -1), with a bar."""
    rows = []
    for y in range(GRID):
        row = [min(255, 8 * x) if slope > 0 else 255 - min(255, 8 * x) for x in range(GRID)]
        if y % 5 == 0:
            row[4] = 255 - row[4]
        rows.append(bytes(row))
    return b"".join(rows)


def sideways() -> bytes:
    return bytes(255 if (x // 4 + y // 4) % 2 else 0 for y in range(GRID) for x in range(GRID))


def reader(pictures: dict[str, bytes]) -> Callable[[Path], bytes]:
    return lambda path: pictures[path.name]


class TestVerdict:
    def test_a_view_drawn_as_the_plate_again_did_not_move(self) -> None:
        got = compare(Path("plate"), Path("view"), reader({"plate": ramp(1), "view": ramp(1)}))

        assert got.verdict is Verdict.UNMOVED

    def test_a_view_drawn_as_the_plate_mirrored_did_not_move_either(self) -> None:
        got = compare(Path("plate"), Path("view"), reader({"plate": ramp(1), "view": ramp(-1)}))

        assert got.verdict is Verdict.MIRRORED
        assert got.mirrored > got.as_is

    def test_a_different_picture_moved(self) -> None:
        got = compare(Path("plate"), Path("view"), reader({"plate": ramp(1), "view": sideways()}))

        assert got.verdict is Verdict.MOVED

    def test_a_flat_picture_is_refused_with_its_name(self) -> None:
        pictures = {"plate": ramp(1), "view": bytes(GRID * GRID)}

        with pytest.raises(DramaError, match="view is one flat grey"):
            compare(Path("plate"), Path("view"), reader(pictures))

    @pytest.mark.parametrize("threshold", [-1.0, 1.5])
    def test_a_threshold_outside_the_range_is_refused(self, threshold: float) -> None:
        with pytest.raises(ValueError, match="threshold"):
            compare(Path("a"), Path("b"), reader({}), threshold)

    def test_a_stricter_threshold_lets_a_near_copy_pass_as_moved(self) -> None:
        near = bytearray(ramp(1))
        near[::7] = bytes(len(near[::7]))
        pictures = {"plate": ramp(1), "view": bytes(near)}

        assert (
            compare(Path("plate"), Path("view"), reader(pictures), 0.5).verdict is Verdict.UNMOVED
        )
        assert (
            compare(Path("plate"), Path("view"), reader(pictures), 0.9999).verdict is Verdict.MOVED
        )


def png(width: int, height: int, pixel: Callable[[int, int], tuple[int, int, int]]) -> bytes:
    raw = b"".join(
        b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(width)) for y in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    body = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


@needs_ffmpeg
class TestOnFiles:
    def run(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        status = build_command_line().run(["plates", "compare", *argv], out, io.StringIO())
        return status, out.getvalue()

    def pictures(self, tmp_path: Path) -> tuple[Path, Path, Path]:
        base = tmp_path / "base.png"
        base.write_bytes(png(60, 90, lambda x, y: (x * 4, 120, y)))
        mirror = tmp_path / "mirror.png"
        mirror.write_bytes(png(60, 90, lambda x, y: ((59 - x) * 4, 120, y)))
        other = tmp_path / "other.png"
        other.write_bytes(png(60, 90, lambda x, y: ((x // 6 + y // 6) % 2 * 255,) * 3))
        return base, mirror, other

    def test_a_copy_of_the_plate_exits_one(self, tmp_path: Path) -> None:
        base, _, _ = self.pictures(tmp_path)

        status, said = self.run(str(base), str(base))

        assert status == EXIT_FAILED
        assert said.startswith("unmoved")

    def test_a_mirror_of_the_plate_exits_one_and_says_so(self, tmp_path: Path) -> None:
        base, mirror, _ = self.pictures(tmp_path)

        status, said = self.run(str(base), str(mirror), "--json")

        assert status == EXIT_FAILED
        assert json.loads(said)["verdict"] == "mirrored"

    def test_another_picture_exits_zero(self, tmp_path: Path) -> None:
        base, _, other = self.pictures(tmp_path)

        assert self.run(str(base), str(other))[0] == EXIT_OK

    def test_a_missing_file_is_a_usage_error_naming_it(self, tmp_path: Path) -> None:
        base, _, _ = self.pictures(tmp_path)

        status, _ = self.run(str(base), str(tmp_path / "none.png"))

        assert status == EXIT_USAGE

    @needs_live_check
    def test_the_two_views_of_the_live_check_did_not_move(self) -> None:
        base = LIVE_CHECK / "hall-plate-t1.png"

        medium = compare(base, LIVE_CHECK / "hall-booth-medium-t2.png")
        wide = compare(base, LIVE_CHECK / "hall-far-wide-t2.png")

        assert medium.verdict is Verdict.UNMOVED
        assert wide.verdict is Verdict.MIRRORED

    @needs_live_check
    def test_a_picture_of_another_subject_moved_against_the_hall_plate(self) -> None:
        got = compare(LIVE_CHECK / "hall-plate-t1.png", LIVE_CHECK / "clerk-ref-t2.png")

        assert got.verdict is Verdict.MOVED
