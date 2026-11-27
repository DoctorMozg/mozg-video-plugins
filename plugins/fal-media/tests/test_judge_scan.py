"""The detectors of the scan, on tiny frames whose differences are known to the grey level."""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise

import pytest
from fal_scan_docs import (
    at_times,
    held,
    inverse,
    limits,
    noise,
    ramp,
    shot,
    solid,
    timed,
)
from falkit.judge_raster import Frame
from falkit.judge_scan import EVENT_KINDS, ScanEvent, scan_frames
from falkit.motion_thresholds import shipped_thresholds

LIMITS = shipped_thresholds()
# The impact pass reads a finer 16 x 12 picture in 4 x 3 cells here, beside the 64-pixel frames.
FINE_LIMITS = replace(
    LIMITS, impact=replace(LIMITS.impact, raster_width=16, raster_height=12, columns=4, rows=3)
)


def kinds(events: tuple[ScanEvent, ...]) -> list[str]:
    return [event.kind for event in events]


def scan(pictures: list[bytes], **changes: float) -> tuple[ScanEvent, ...]:
    return scan_frames(timed(pictures), limits(**changes) if changes else LIMITS)


def level_shot(length: int, base: int) -> list[bytes]:
    """A flat grey that brightens a level a frame: calm, and never a repeat."""
    return shot(length, picture=lambda step: solid(base + step))


def other_shot(length: int) -> list[bytes]:
    return shot(length, picture=inverse)


def fine(length: int, broken_from: int | None = None) -> list[bytes]:
    """Finer pictures of a still shot; from `broken_from` on, one 4 x 4 cell is painted white."""
    still = bytes(40 + x * 10 + y * 3 for y in range(12) for x in range(16))
    cracked = bytearray(still)
    for y in range(4, 8):
        cracked[y * 16 + 4 : y * 16 + 8] = bytes([255]) * 4
    return [
        bytes(cracked) if broken_from is not None and place >= broken_from else still
        for place in range(length)
    ]


def scan_both(pictures: list[bytes], finer: list[bytes]) -> tuple[ScanEvent, ...]:
    return scan_frames(timed(pictures), FINE_LIMITS, timed(finer))


def flickering(length: int, base: int = 0) -> list[bytes]:
    """A steady shot whose light jumps by 15 grey levels every few frames, as a lamp's does."""
    return [ramp(base + 15 * ((step // 3) % 2)) for step in range(length)]


class TestACalmTake:
    def test_a_shot_that_only_drifts_has_no_event(self) -> None:
        assert scan(shot(48)) == ()

    def test_the_kinds_are_the_six_the_scan_knows(self) -> None:
        assert EVENT_KINDS == ("cut", "flash", "black", "freeze", "bad_start", "impact")


class TestCuts:
    def test_another_shot_after_a_calm_one_is_one_cut_between_two_frames(self) -> None:
        found = scan([*shot(30), *other_shot(30)])

        assert kinds(found) == ["cut"]
        event = found[0]
        assert (event.from_frame, event.to_frame) == (30, 31)
        assert event.from_s == pytest.approx(29 / 24, abs=1e-5)
        assert event.to_s == pytest.approx(30 / 24, abs=1e-5)
        assert event.score == pytest.approx(127, abs=3)

    def test_a_jump_of_exactly_the_threshold_is_a_cut(self) -> None:
        found = scan([*level_shot(30, 100), *level_shot(30, 100 + 29 + 30)])

        assert kinds(found) == ["cut"]
        assert found[0].score == pytest.approx(30)

    def test_a_jump_just_under_the_threshold_is_not(self) -> None:
        assert scan([*level_shot(30, 100), *level_shot(30, 100 + 29 + 29)]) == ()

    def test_every_cut_of_a_take_is_found_in_order(self) -> None:
        found = scan([*shot(30), *other_shot(30), *shot(30)])

        assert [(event.from_frame, event.to_frame) for event in found] == [(30, 31), (60, 61)]

    def test_a_cut_after_the_start_window_is_a_cut_and_not_a_bad_start(self) -> None:
        assert kinds(scan([*shot(30), *other_shot(30)])) == ["cut"]

    def test_the_threshold_is_the_one_given(self) -> None:
        pictures = [*shot(30), *other_shot(30)]

        assert kinds(scan(pictures, cut_diff=200)) == []
        assert kinds(scan(pictures, cut_diff=100)) == ["cut"]

    def test_two_frames_of_two_shots_are_a_cut(self) -> None:
        found = scan_frames(timed([ramp(), inverse()]), LIMITS)

        assert kinds(found) == ["cut"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 2)


class TestFlashes:
    @pytest.mark.parametrize("length", [1, 2, 3])
    def test_a_few_bright_frames_inside_a_shot_are_one_flash_and_no_cut(self, length: int) -> None:
        pictures = [*shot(20), *held(solid(255), length), *shot(20, 21 + length)]

        found = scan(pictures)

        assert kinds(found) == ["flash"]
        assert (found[0].from_frame, found[0].to_frame) == (21, 20 + length)

    def test_a_flash_of_one_frame_starts_and_ends_at_the_same_time(self) -> None:
        found = scan([*shot(20), solid(255), *shot(20, 21)])

        assert found[0].from_s == found[0].to_s == pytest.approx(20 / 24, abs=1e-5)

    def test_four_frames_are_another_shot_and_two_cuts(self) -> None:
        pictures = [*shot(20), *held(solid(255), 4), *shot(20, 24)]

        assert kinds(scan(pictures)) == ["cut", "cut"]

    def test_a_flash_whose_two_sides_differ_is_a_change_of_scene_and_not_a_flash(self) -> None:
        pictures = [*shot(20), solid(255), *other_shot(20)]

        assert kinds(scan(pictures)) == ["cut", "cut"]

    def test_the_longest_flash_is_the_one_the_threshold_allows(self) -> None:
        pictures = [*shot(20), *held(solid(255), 4), *shot(20, 24)]

        assert kinds(scan(pictures, flash_max_frames=4)) == ["flash"]

    def test_a_dark_frame_in_a_shot_is_black_and_not_also_a_flash(self) -> None:
        found = scan([*shot(20), solid(0), *shot(20, 21)])

        assert kinds(found) == ["black"]

    def test_a_flash_inside_the_start_window_is_a_flash_and_not_a_bad_start(self) -> None:
        found = scan([*shot(5), solid(255), *shot(40, 6)])

        assert kinds(found) == ["flash"]

    def test_a_flash_at_the_edge_of_the_take_has_nothing_to_return_to(self) -> None:
        assert "flash" not in kinds(scan([*shot(20), solid(255)]))
        assert "flash" not in kinds(scan([solid(255), *shot(20)]))


class TestBlackFrames:
    def test_a_run_of_black_frames_is_one_event_with_its_darkest_grey(self) -> None:
        found = scan([*shot(10), *held(solid(0), 4), *shot(10, 14)])

        assert kinds(found) == ["black"]
        assert (found[0].from_frame, found[0].to_frame) == (11, 14)
        assert found[0].score == 0

    def test_a_change_of_scene_through_black_is_a_cut_over_the_black_frames_and_the_black(
        self,
    ) -> None:
        found = scan([*shot(10), *held(solid(0), 4), *other_shot(10)])

        assert kinds(found) == ["cut", "black"]
        assert (found[0].from_frame, found[0].to_frame) == (10, 15)
        assert (found[1].from_frame, found[1].to_frame) == (11, 14)

    def test_a_dip_to_black_inside_the_start_window_is_black_and_not_a_bad_start(self) -> None:
        assert kinds(scan([*shot(5), *held(solid(0), 3), *shot(30, 8)])) == ["black"]

    def test_the_grey_that_is_not_below_the_threshold_is_not_black(self) -> None:
        low = [solid(6 + step % 2) for step in range(30)]

        assert scan(low) == ()

    def test_a_grey_under_the_threshold_is_black(self) -> None:
        dim = [solid(4 + step % 2) for step in range(30)]

        found = scan(dim)

        assert kinds(found) == ["black"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 30)

    def test_the_threshold_is_the_one_given(self) -> None:
        dim = [solid(20 + step % 2) for step in range(30)]

        assert scan(dim) == ()
        assert kinds(scan(dim, black_luma=30)) == ["black"]


class TestFreezes:
    def test_the_same_picture_for_half_a_second_is_a_freeze(self) -> None:
        found = scan([*shot(10), *held(ramp(10), 13), *shot(10, 11)])

        assert kinds(found) == ["freeze"]
        assert (found[0].from_frame, found[0].to_frame) == (11, 23)
        assert found[0].score == pytest.approx(0.5)

    def test_a_hold_a_little_short_of_half_a_second_is_not(self) -> None:
        assert scan([*shot(10), *held(ramp(10), 12), *shot(10, 11)]) == ()

    def test_a_picture_repeated_twice_is_no_freeze(self) -> None:
        assert scan([*shot(10), *held(ramp(10), 2), *shot(10, 11)]) == ()

    def test_the_length_is_in_seconds_so_a_take_of_uneven_times_is_fair(self) -> None:
        picture = [*shot(5), *held(ramp(5), 13), *shot(5, 6)]
        quick = [round(place * 0.02, 6) for place in range(len(picture))]

        assert scan_frames(at_times(picture, quick), LIMITS) == ()

    def test_four_frames_far_apart_in_time_are_a_freeze(self) -> None:
        picture = [*shot(5), *held(ramp(5), 4), *shot(5, 6)]
        slow = [round(place * 0.2, 6) for place in range(len(picture))]

        found = scan_frames(at_times(picture, slow), LIMITS)

        assert kinds(found) == ["freeze"]
        assert found[0].score == pytest.approx(0.6)

    def test_frames_that_differ_by_a_little_more_than_a_repeat_are_motion(self) -> None:
        wobble = [solid(100 + step % 2) for step in range(40)]

        assert scan(wobble) == ()

    def test_a_black_hold_is_black_and_not_also_a_freeze(self) -> None:
        found = scan([*shot(10), *held(solid(0), 20), *shot(10, 30)])

        assert kinds(found) == ["black"]

    def test_the_threshold_is_the_one_given(self) -> None:
        pictures = [*shot(10), *held(ramp(10), 13), *shot(10, 11)]

        assert kinds(scan(pictures, freeze_min_s=0.6)) == []


class TestABadStart:
    def test_a_dark_start_that_gives_way_to_the_shot_is_one_bad_start(self) -> None:
        found = scan([*held(solid(8), 8), *shot(40)])

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 8)
        assert found[0].from_s == 0

    def test_black_frames_at_the_start_are_a_bad_start_and_not_also_black(self) -> None:
        assert kinds(scan([*held(solid(0), 8), *shot(40)])) == ["bad_start"]

    def test_a_garbled_start_is_a_bad_start_even_though_its_frames_differ_from_each_other(
        self,
    ) -> None:
        found = scan([*(noise(seed) for seed in range(8)), *shot(40)])

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 8)

    @pytest.mark.parametrize("length", [10, 12])
    def test_another_picture_that_gives_way_inside_the_window_is_a_bad_start(
        self, length: int
    ) -> None:
        found = scan([*other_shot(length), *shot(48 - length)])

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, length)

    def test_another_picture_that_gives_way_after_the_window_is_a_cut(self) -> None:
        found = scan([*other_shot(13), *shot(35)])

        assert kinds(found) == ["cut"]

    def test_a_slow_move_over_the_window_is_no_bad_start(self) -> None:
        drift = [ramp(step * 3) for step in range(30)]

        assert scan(drift) == ()

    def test_a_start_that_changes_a_little_is_no_bad_start_and_no_cut(self) -> None:
        shifted = [*shot(8), *shot(40, 8 + 15)]

        assert scan(shifted) == ()

    def test_flicker_after_the_shot_arrives_does_not_hide_the_bad_start(self) -> None:
        # The picture of a real take: garbled frames, a steady shot, then lamp light ticking.
        found = scan([*(noise(seed) for seed in range(3)), *flickering(30)])

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 3)

    def test_the_flicker_of_that_shot_is_between_the_start_and_the_cut_sizes(self) -> None:
        pictures = flickering(30)
        jumps = [
            sum(abs(a - b) for a, b in zip(before, after, strict=True)) / len(before)
            for before, after in pairwise(pictures)
        ]

        flicker = [jump for jump in jumps if jump > 0]
        assert flicker
        assert all(LIMITS.start_jump_diff <= jump < LIMITS.cut_diff for jump in flicker)

    def test_a_real_cut_after_the_window_is_a_cut_beside_that_bad_start(self) -> None:
        pictures = [*(noise(seed) for seed in range(3)), *flickering(30), *other_shot(20)]

        found = scan(pictures)

        assert kinds(found) == ["bad_start", "cut"]
        assert found[1].from_frame == 33

    def test_a_start_with_only_flicker_is_no_bad_start_and_no_cut(self) -> None:
        assert scan(flickering(40)) == ()

    def test_a_cut_sized_jump_alone_in_the_window_after_calm_frames_is_the_start_giving_way(
        self,
    ) -> None:
        found = scan([*shot(4), *flickering(30, base=100)])

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 4)

    def test_flicker_before_the_arrival_still_belongs_to_the_start(self) -> None:
        found = scan([noise(1), solid(40), solid(70), *flickering(30)])

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 3)

    def test_without_a_cut_sized_jump_the_last_start_sized_jump_settles_as_before(self) -> None:
        # Two rises of 20 grey levels: start-sized, never cut-sized, so the last one settles.
        pictures = [*held(solid(40), 2), *held(solid(60), 2), *level_shot(40, 80)]

        found = scan(pictures)

        assert kinds(found) == ["bad_start"]
        assert (found[0].from_frame, found[0].to_frame) == (1, 4)

    def test_a_dark_stretch_that_comes_later_is_not_a_bad_start(self) -> None:
        found = scan([*shot(40), *held(solid(0), 8), *shot(10, 48)])

        assert kinds(found) == ["black"]

    def test_the_window_is_the_one_given(self) -> None:
        pictures = [*held(solid(8), 8), *shot(40)]

        assert kinds(scan(pictures, start_window_s=0.2)) == ["cut"]

    def test_two_frames_cannot_have_a_bad_start(self) -> None:
        assert kinds(scan_frames(timed([solid(8), ramp()]), LIMITS)) == ["cut"]


class TestImpactOnsets:
    def test_a_break_in_the_finer_picture_is_an_impact_at_its_first_frame(self) -> None:
        found = scan_both(shot(48), fine(48, broken_from=30))

        assert found == (ScanEvent("impact", 31, 31, 1.25, 1.25, found[0].score),)
        assert found[0].score > FINE_LIMITS.impact.jump_diff

    def test_the_score_is_the_jump_of_the_cell_in_grey_levels(self) -> None:
        # The cell spans x and y from 4 to 7 of 40 + 10x + 3y: a mean grey of 111.5 turns white.
        found = scan_both(shot(48), fine(48, broken_from=30))

        assert found[0].score == pytest.approx(255 - 111.5, abs=0.001)

    def test_without_finer_frames_no_impact_is_looked_for(self) -> None:
        assert scan_frames(timed(shot(48)), FINE_LIMITS) == ()

    def test_a_still_finer_picture_has_no_impact(self) -> None:
        assert scan_both(shot(48), fine(48)) == ()

    @pytest.mark.parametrize(
        ("pictures", "expected"),
        [
            pytest.param([*shot(30), *other_shot(18)], ["cut"], id="the frame after a cut"),
            pytest.param(
                [*shot(29), solid(255), *shot(18, 30)], ["flash"], id="the frame after a flash"
            ),
            pytest.param(
                [*shot(26), *held(solid(0), 4), *shot(18, 30)], ["black"], id="after black frames"
            ),
        ],
    )
    def test_a_frame_another_event_took_is_no_impact(
        self, pictures: list[bytes], expected: list[str]
    ) -> None:
        assert kinds(scan_both(pictures, fine(48, broken_from=30))) == expected

    def test_an_impact_is_told_in_order_among_the_other_events(self) -> None:
        pictures = [*shot(40), *other_shot(8)]

        found = scan_both(pictures, fine(48, broken_from=30))

        assert [(event.kind, event.from_frame) for event in found] == [("impact", 31), ("cut", 40)]

    def test_finer_frames_of_another_count_are_refused(self) -> None:
        with pytest.raises(ValueError, match="the finer decode holds 10 frames, the scan's 48"):
            scan_both(shot(48), fine(10))

    def test_finer_frames_at_other_times_are_refused(self) -> None:
        finer = timed(fine(48), rate=25)

        with pytest.raises(ValueError, match="the frames of the scan at the same times"):
            scan_frames(timed(shot(48)), FINE_LIMITS, finer)

    def test_no_finer_frames_at_all_are_refused(self) -> None:
        with pytest.raises(ValueError, match="non-empty list of Frame"):
            scan_frames(timed(shot(48)), FINE_LIMITS, [])


class TestTheOrderAndTheEdges:
    def test_events_come_in_the_order_they_happen_whichever_detector_found_them(self) -> None:
        pictures = [*shot(30), *other_shot(10), *held(inverse(10), 14), *shot(10, 11)]

        found = scan(pictures)

        assert [(event.kind, event.from_frame) for event in found] == [
            ("cut", 30),
            ("freeze", 41),
            ("cut", 54),
        ]

    def test_one_frame_is_a_take_with_nothing_to_compare(self) -> None:
        assert scan_frames(timed([ramp()]), LIMITS) == ()

    @pytest.mark.parametrize(
        ("frames", "problem"),
        [
            pytest.param([], "non-empty list of Frame", id="no frames"),
            pytest.param(["x"], "non-empty list of Frame", id="not frames"),
        ],
    )
    def test_input_that_is_not_frames_is_refused(self, frames: list[object], problem: str) -> None:
        with pytest.raises(ValueError, match=problem):
            scan_frames(frames, LIMITS)  # type: ignore[arg-type]

    def test_frames_of_different_sizes_are_refused(self) -> None:
        frames = [Frame(1, 0.0, ramp()), Frame(2, 0.04, ramp()[:-1])]

        with pytest.raises(ValueError, match="same non-zero number of pixels"):
            scan_frames(frames, LIMITS)

    def test_empty_pictures_are_refused(self) -> None:
        with pytest.raises(ValueError, match="same non-zero number of pixels"):
            scan_frames([Frame(1, 0.0, b"")], LIMITS)

    def test_frames_out_of_the_order_of_their_times_are_refused(self) -> None:
        frames = [Frame(1, 0.5, ramp()), Frame(2, 0.1, ramp())]

        with pytest.raises(ValueError, match="order of their times"):
            scan_frames(frames, LIMITS)

    def test_limits_that_are_not_thresholds_are_refused(self) -> None:
        with pytest.raises(ValueError, match="limits must be MotionThresholds"):
            scan_frames(timed(shot(5)), {"cut_diff": 30})  # type: ignore[arg-type]
