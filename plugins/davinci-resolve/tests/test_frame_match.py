"""Picking frames by number, as text and on a small clip of exactly known frames."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
import pytest
from dvrkit.frame_match import frame_filter
from testmedia_docs import gray_frames

ffmpeg_required = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg is not installed"
)

# Frame n is one grey level, and no level is next to its neighbours'.
SIZE = (16, 9)
LEVELS = [(37 * n) % 200 + 20 for n in range(24)]


def encode(path: Path, timing: Sequence[str] = ()) -> Path:
    """Writes LEVELS as a lossless grey clip, so what ffmpeg decodes is exactly what went in."""
    width, height = SIZE
    raw = b"".join(bytes([level]) * (width * height) for level in LEVELS)
    command = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray"]
    command += ["-s", f"{width}x{height}", "-r", "30", "-i", "-"]
    command += [*timing, "-c:v", "ffv1", str(path)]
    subprocess.run(command, input=raw, check=True, capture_output=True)
    return path


def picked_levels(clip: Path, indices: list[int]) -> list[int]:
    """The grey level of each frame the filter lets through, in the order ffmpeg writes them."""
    return [int(frame[0, 0]) for frame in gray_frames(clip, indices, SIZE)]


@pytest.fixture(scope="module")
def levels_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return encode(tmp_path_factory.mktemp("clips") / "levels.mov")


@pytest.fixture(scope="module")
def gapped_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # Frames 12 and later are shown ten seconds after the rest, as in a clip with dropped time.
    shift = ["-vf", "setpts='if(gte(N,12),PTS+10/TB,PTS)'", "-fps_mode", "passthrough"]
    return encode(tmp_path_factory.mktemp("clips") / "gapped.mkv", shift)


class TestFrameFilter:
    def test_picks_the_frames_by_number_and_numbers_them_back_to_back(self) -> None:
        assert frame_filter([2, 5]) == r"select='eq(n\,2)+eq(n\,5)',setpts=N/FRAME_RATE/TB"

    def test_lists_each_frame_once_in_order_whatever_the_order_asked_for(self) -> None:
        assert frame_filter(iter([9, 3, 9, 0])) == frame_filter([0, 3, 9])

    def test_frame_zero_is_a_frame(self) -> None:
        assert frame_filter([0]) == r"select='eq(n\,0)',setpts=N/FRAME_RATE/TB"

    def test_a_huge_frame_number_is_written_out_in_full(self) -> None:
        assert f"eq(n\\,{10**30})" in frame_filter([10**30])

    @pytest.mark.parametrize(
        "indices",
        [range(9, 12), (n for n in [11, 9, 10]), np.array([10, 9, 11]), [np.int64(9), 10, 11]],
        ids=["range", "generator", "numpy array", "numpy ints"],
    )
    def test_takes_frame_numbers_from_any_iterable_and_writes_them_as_plain_numbers(
        self, indices: Iterable[int]
    ) -> None:
        assert frame_filter(indices) == frame_filter([9, 10, 11])


class TestFrameNumbersRefused:
    @pytest.mark.parametrize("indices", [[], (), range(0)], ids=["list", "tuple", "range"])
    def test_an_empty_request(self, indices: Sequence[int]) -> None:
        with pytest.raises(ValueError, match="frame numbers must not be empty"):
            frame_filter(indices)

    @pytest.mark.parametrize("indices", [[-1], [-1, 2], [3, 0, -7]])
    def test_a_negative_frame(self, indices: list[int]) -> None:
        with pytest.raises(ValueError, match="frame numbers cannot be negative"):
            frame_filter(indices)

    def test_the_negative_frame_is_named(self) -> None:
        with pytest.raises(ValueError, match=r"negative, got -7$"):
            frame_filter([3, -7])

    @pytest.mark.parametrize("bad", [1.5, 2.0, "3", None, b"4", True])
    def test_a_frame_number_that_is_not_whole_and_shows_it(self, bad: object) -> None:
        message = rf"frame numbers must be whole numbers, got {re.escape(repr(bad))}$"

        with pytest.raises(ValueError, match=message):
            frame_filter([1, bad])  # type: ignore[list-item]

    @pytest.mark.parametrize("indices", [12, None, 2.5])
    def test_a_request_that_is_not_a_list_and_shows_it(self, indices: object) -> None:
        message = rf"frame numbers must be a list of whole numbers, got {re.escape(repr(indices))}$"

        with pytest.raises(ValueError, match=message):
            frame_filter(indices)  # type: ignore[arg-type]


@ffmpeg_required
class TestPickingFromARealClip:
    @pytest.mark.parametrize("number", [0, 1, 11, 22, 23], ids=lambda n: f"frame {n}")
    def test_gives_the_frame_that_was_asked_for_and_no_other(
        self, levels_clip: Path, number: int
    ) -> None:
        assert picked_levels(levels_clip, [number]) == [LEVELS[number]]

    def test_every_frame_of_the_clip_can_be_picked_at_once(self, levels_clip: Path) -> None:
        assert picked_levels(levels_clip, list(range(len(LEVELS)))) == LEVELS

    def test_frames_far_apart_come_back_without_copies_in_the_gap(self, levels_clip: Path) -> None:
        assert picked_levels(levels_clip, [2, 21]) == [LEVELS[2], LEVELS[21]]

    def test_unsorted_and_repeated_numbers_give_each_frame_once_in_ascending_order(
        self, levels_clip: Path
    ) -> None:
        assert picked_levels(levels_clip, [20, 3, 3, 11, 20, 3]) == [
            LEVELS[3],
            LEVELS[11],
            LEVELS[20],
        ]

    def test_counts_frames_as_they_are_decoded_whatever_the_time_stamps_say(
        self, gapped_clip: Path
    ) -> None:
        assert picked_levels(gapped_clip, [11, 12, 23]) == [LEVELS[11], LEVELS[12], LEVELS[23]]

    def test_a_frame_past_the_end_is_left_out_and_not_made_up(self, levels_clip: Path) -> None:
        assert picked_levels(levels_clip, [5, 40]) == [LEVELS[5]]
