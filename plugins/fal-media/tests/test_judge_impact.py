"""The impact pass: the onset of a local break, on tiny frames and on synthetic clips of ffmpeg."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_scan_docs import HIGH, WIDE, at_times, clips, encode, scenes, timed
from falkit.fetch_process import SubprocessRunner
from falkit.judge_impact import Impact, find_impacts
from falkit.judge_raster import Frame, decode_raster
from falkit.judge_scan import scan_frames
from falkit.motion_thresholds import shipped_thresholds

SHIPPED = shipped_thresholds().impact
# A 16 x 12 picture in a grid of 4 x 3 cells of 4 x 4 pixels: at most 3 cells jump in a break.
SMALL = replace(SHIPPED, raster_width=16, raster_height=12, columns=4, rows=3)
BREAK_AT = 30


def backdrop(width: int = 16, height: int = 12) -> bytearray:
    """A still picture whose grey rises to the right and down, so no two cells look alike."""
    return bytearray(
        min(255, 40 + x * 160 // width + y * 40 // height)
        for y in range(height)
        for x in range(width)
    )


def patched(
    picture: bytearray, cells: Sequence[tuple[int, int]], level: int, width: int = 16
) -> bytes:
    """The picture with the cells at (column, row) painted one grey, or a checker when level < 0;
    a cell is 4 x 4 pixels of a picture 16 wide and 20 x 15 of one 160 wide, as the grids cut."""
    across, down = cell_size(width)
    changed = bytearray(picture)
    for column, row in cells:
        for y in range(row * down, (row + 1) * down):
            for x in range(column * across, (column + 1) * across):
                checker = 230 if (x + y + level) % 2 else 20
                changed[y * width + x] = checker if level < 0 else level
    return bytes(changed)


def cell_size(width: int) -> tuple[int, int]:
    return (4, 4) if width == 16 else (WIDE // SHIPPED.columns, HIGH // SHIPPED.rows)


def cell_mean(picture: bytearray, column: int, row: int) -> float:
    """The mean grey of one 4 x 4 cell of a small picture."""
    levels = [
        picture[y * 16 + x]
        for y in range(row * 4, row * 4 + 4)
        for x in range(column * 4, column * 4 + 4)
    ]
    return sum(levels) / len(levels)


def still(length: int) -> list[bytes]:
    return [bytes(backdrop())] * length


def broken(cells: Sequence[tuple[int, int]], level: int = 230, after: int = 20) -> list[bytes]:
    """A still take in which the cells change at once on frame 31 and stay changed."""
    return [*still(BREAK_AT), *[patched(backdrop(), cells, level)] * after]


def bar(step: int) -> bytes:
    """The backdrop with a bright bar two pixels wide, a pixel further right every fourth frame."""
    picture = backdrop()
    for y in range(12):
        picture[y * 16 + step // 4] = picture[y * 16 + step // 4 + 1] = 250
    return bytes(picture)


def onsets(
    pictures: Sequence[bytes], skip: Collection[int] = frozenset(), **changes: float
) -> tuple[Impact, ...]:
    limits = replace(SMALL, **changes) if changes else SMALL  # type: ignore[arg-type]
    return find_impacts(timed(pictures), limits, skip)


def numbers(found: tuple[Impact, ...]) -> list[int]:
    return [each.number for each in found]


class TestABreakIsFound:
    def test_a_cell_that_changes_at_once_is_one_onset_at_its_first_frame(self) -> None:
        found = onsets(broken([(1, 1)]))

        assert numbers(found) == [BREAK_AT + 1]
        assert found[0].seconds == pytest.approx(BREAK_AT / 24, abs=1e-6)
        assert found[0].cells == 1

    def test_the_jump_is_the_change_of_the_cell_in_grey_levels(self) -> None:
        found = onsets(broken([(0, 0)], level=200))

        assert found[0].jump == pytest.approx(200 - cell_mean(backdrop(), 0, 0), abs=0.001)

    def test_a_break_that_goes_on_changing_is_one_onset(self) -> None:
        debris = [patched(backdrop(), [(2, 1)], -1 - step) for step in range(8)]

        found = onsets([*still(BREAK_AT), *debris, *still(10)])

        assert numbers(found) == [BREAK_AT + 1]

    @pytest.mark.parametrize(
        ("later", "expected"),
        [
            pytest.param(6, [31], id="a second break 0.25 s later is the same break going on"),
            pytest.param(11, [31], id="0.46 s later is still inside the gap"),
            pytest.param(12, [31, 43], id="0.50 s later is another"),
            pytest.param(24, [31, 55], id="1 s later is another"),
        ],
    )
    def test_two_breaks_count_twice_only_when_the_gap_lies_between_them(
        self, later: int, expected: list[int]
    ) -> None:
        first = patched(backdrop(), [(0, 0)], 230)
        second = patched(bytearray(first), [(3, 2)], 230)

        found = onsets([*still(BREAK_AT), *[first] * later, *[second] * 20])

        assert numbers(found) == expected

    @pytest.mark.parametrize(
        ("cells", "expected"),
        [
            pytest.param([(1, 1)], [31], id="one cell"),
            pytest.param([(0, 0), (2, 0), (1, 2)], [31], id="three cells, a quarter of twelve"),
            pytest.param([(0, 0), (2, 0), (1, 2), (3, 2)], [], id="four cells are no longer local"),
            pytest.param(
                [(column, row) for column in range(4) for row in range(3)], [], id="every cell"
            ),
        ],
    )
    def test_a_break_is_local(self, cells: list[tuple[int, int]], expected: list[int]) -> None:
        assert numbers(onsets(broken(cells))) == expected

    def test_a_break_beside_a_thing_that_moves_steadily_is_found(self) -> None:
        moving = [bar(step) for step in range(50)]
        pictures = [
            *moving[:BREAK_AT],
            *[patched(bytearray(each), [(3, 2)], 0) for each in moving[BREAK_AT:]],
        ]

        assert numbers(onsets(pictures)) == [BREAK_AT + 1]

    def test_a_cell_exactly_at_the_jump_limit_jumps(self) -> None:
        found = onsets(broken([(0, 0)], level=200), jump_diff=200 - cell_mean(backdrop(), 0, 0))

        assert numbers(found) == [BREAK_AT + 1]


class TestWhatIsNoBreak:
    def test_a_still_take(self) -> None:
        assert onsets(still(48)) == ()

    def test_a_thing_that_moves_steadily_across_the_picture(self) -> None:
        assert onsets([bar(step) for step in range(48)]) == ()

    def test_a_movement_that_speeds_up_bit_by_bit(self) -> None:
        rising = [
            patched(backdrop(), [(1, 1)], min(255, 40 + step * step // 6)) for step in range(48)
        ]

        assert onsets(rising) == ()

    def test_a_change_below_the_jump_limit(self) -> None:
        limit = 200 - cell_mean(backdrop(), 0, 0) + 0.01

        assert onsets(broken([(0, 0)], level=200), jump_diff=limit) == ()

    def test_a_cut_to_another_picture(self) -> None:
        other = bytes(255 - level for level in backdrop())

        assert onsets([*still(BREAK_AT), *[other] * 20]) == ()

    @pytest.mark.parametrize(
        "frame", [pytest.param(1, id="the second frame"), pytest.param(6, id="at 0.25 s")]
    )
    def test_a_change_before_the_baseline_has_run(self, frame: int) -> None:
        pictures = [*still(frame), *[patched(backdrop(), [(1, 1)], 230)] * 20]

        assert onsets(pictures) == ()

    def test_the_first_frame_after_the_baseline_is_looked_at(self) -> None:
        pictures = [*still(7), *[patched(backdrop(), [(1, 1)], 230)] * 20]

        assert numbers(onsets(pictures)) == [8]

    @pytest.mark.parametrize(
        "skip",
        [
            pytest.param({BREAK_AT}, id="the onset frame"),
            pytest.param({BREAK_AT - 1}, id="the frame before"),
        ],
    )
    def test_a_frame_another_event_took(self, skip: set[int]) -> None:
        assert onsets(broken([(1, 1)]), skip) == ()

    def test_a_frame_elsewhere_taken_changes_nothing(self) -> None:
        assert numbers(onsets(broken([(1, 1)]), {3, BREAK_AT + 1})) == [BREAK_AT + 1]

    @pytest.mark.parametrize("length", [1, 2])
    def test_a_take_too_short_to_have_a_baseline(self, length: int) -> None:
        assert onsets(broken([(1, 1)])[BREAK_AT - 1 : BREAK_AT - 1 + length]) == ()

    def test_a_frame_after_a_gap_longer_than_the_baseline(self) -> None:
        pictures = [*still(10), patched(backdrop(), [(1, 1)], 230)]
        seconds = [round(place / 24, 6) for place in range(10)] + [1.0]

        assert find_impacts(at_times(pictures, seconds), SMALL) == ()


class TestRefusing:
    def test_limits_that_are_not_impact_thresholds(self) -> None:
        with pytest.raises(ValueError, match="limits must be ImpactThresholds"):
            find_impacts(timed(still(3)), shipped_thresholds())  # type: ignore[arg-type]

    @pytest.mark.parametrize(("columns", "rows"), [(17, 3), (0, 3), (4, 13), (4, 0)], ids=str)
    def test_a_grid_that_does_not_fit_the_raster(self, columns: int, rows: int) -> None:
        limits = replace(SMALL, columns=columns, rows=rows)

        with pytest.raises(
            ValueError, match=f"a grid of {columns}x{rows} cells must fit the 16x12"
        ):
            find_impacts(timed(still(3)), limits)

    @pytest.mark.parametrize("frames", [[], [b"pixels"], ["frame"]], ids=["none", "bytes", "text"])
    def test_frames_that_are_no_frames(self, frames: list[object]) -> None:
        with pytest.raises(ValueError, match="frames must be a non-empty list of Frame"):
            find_impacts(frames, SMALL)  # type: ignore[arg-type]

    def test_frames_of_another_size(self) -> None:
        with pytest.raises(ValueError, match="must hold the 16x12 pixels of the impact raster"):
            find_impacts(timed([bytes(64)] * 3), SMALL)

    def test_frames_out_of_order(self) -> None:
        frames = [Frame(1, 0.5, bytes(backdrop())), Frame(2, 0.1, bytes(backdrop()))]

        with pytest.raises(ValueError, match="in the order of their times"):
            find_impacts(frames, SMALL)

    @pytest.mark.parametrize("skip", ["30", [1.5], [True], [None]], ids=str)
    def test_skipped_frames_that_are_not_indices(self, skip: object) -> None:
        with pytest.raises(ValueError, match="skip must hold frame indices"):
            find_impacts(timed(still(3)), SMALL, skip)  # type: ignore[arg-type]


def real_broken(cell: tuple[int, int]) -> list[bytes]:
    """A 160 x 90 take with a moving bar, in which one cell of 20 x 15 pixels shatters on frame 31:
    its checker shifts for 4 frames and then rests."""
    moving = [bytearray(each) for each in scenes("across", 48)]
    debris = [min(step, 3) for step in range(48 - BREAK_AT)]
    shattered = [
        patched(each, [cell], -1 - step, WIDE)
        for each, step in zip(moving[BREAK_AT:], debris, strict=True)
    ]
    return [*map(bytes, moving[:BREAK_AT]), *shattered]


@pytest.fixture(scope="module")
def shattered(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return encode(
        tmp_path_factory.mktemp("impact") / "shatter beside a bar.mp4", real_broken((6, 1))
    )


def impacts_in(path: Path) -> tuple[Impact, ...]:
    raster = decode_raster(path, SubprocessRunner(), SHIPPED.raster_width, SHIPPED.raster_height)
    return find_impacts(raster.frames, SHIPPED)


@requires_ffmpeg
class TestSyntheticClips:
    def test_a_cell_that_shatters_is_one_onset_at_its_first_frame(self, shattered: Path) -> None:
        found = impacts_in(shattered)

        assert numbers(found) == [BREAK_AT + 1]
        assert found[0].seconds == pytest.approx(BREAK_AT / 24, abs=0.002)

    def test_the_scan_at_its_own_coarser_size_sees_nothing_there(self, shattered: Path) -> None:
        limits = shipped_thresholds()
        raster = decode_raster(
            shattered, SubprocessRunner(), limits.raster_width, limits.raster_height
        )

        assert scan_frames(raster.frames, limits) == ()

    def test_a_bar_that_moves_steadily_has_no_onset(self) -> None:
        assert impacts_in(clips().calm) == ()

    def test_a_cut_has_no_onset(self) -> None:
        assert impacts_in(clips().cut) == ()
