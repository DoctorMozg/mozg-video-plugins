"""A generated shot places the window of its take, and a shot may play a window of another's."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import (
    Rig,
    clip_of,
    finding_codes,
    finding_of,
    findings_with,
    reasons,
    segment_of,
)
from dvrkit.probe import MediaFacts
from manifest_docs import Doc, manifest, shot


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def windowed(
    rig: Rig,
    shot_id: str,
    window: tuple[float, float],
    frames: int,
    clip: MediaFacts | None = None,
    **fields: object,
) -> Doc:
    """A generated shot with its own take of `frames` frames and the window of it to show."""
    start, end = window
    own = {"in_s": start, "out_s": end, "planned_s": round(end - start, 6), **fields}
    return {**rig.ok_shot(shot_id, frames=frames, clip=clip), **own}


class TestAWindowOfItsOwnTake:
    def test_the_window_is_placed_in_frames_of_the_file_and_the_file_is_not_held_to_the_plan(
        self, rig: Rig
    ) -> None:
        plan = rig.plan(manifest([windowed(rig, "s1", (1, 3), 240)]))

        segment = segment_of(plan, "s1")
        assert (segment.kind, segment.source_in, segment.source_out, segment.frames) == (
            "shot",
            24,
            72,
            48,
        )
        assert finding_codes(plan) == []

    def test_the_same_file_without_a_window_is_still_held_to_the_plan(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", frames=240, planned_s=2)]))

        assert reasons(plan) == {"s1": "frames_off_plan"}

    def test_a_window_that_ends_on_the_last_frame_of_the_file_is_placed(self, rig: Rig) -> None:
        plan = rig.plan(manifest([windowed(rig, "s1", (4, 5), 120)]))

        segment = segment_of(plan, "s1")
        assert (segment.source_in, segment.source_out) == (96, 120)
        assert not plan.blocked

    def test_a_window_one_frame_past_the_end_makes_a_gap_that_names_the_frames(
        self, rig: Rig
    ) -> None:
        plan = rig.plan(manifest([windowed(rig, "s1", (4, 5.0417), 120)]))

        assert reasons(plan) == {"s1": "source_range_invalid"}
        message = finding_of(plan, "source_range_invalid").message
        assert "frames 96 to 121 of a file that has 120 frames" in message
        assert not plan.blocked

    def test_the_gap_of_a_window_past_the_file_has_the_length_of_the_window(self, rig: Rig) -> None:
        plan = rig.plan(manifest([windowed(rig, "s1", (4, 6), 120)]))

        segment = segment_of(plan, "s1")
        assert (segment.kind, segment.frames) == ("gap", 48)

    @pytest.mark.parametrize(
        ("fps", "window", "frames"),
        [
            (24, (0.4, 2.82), (10, 68)),
            (30, (0.4, 2.82), (12, 85)),
            (30, (0.25, 0.75), (8, 23)),
            (24, (0.0, 0.5), (0, 12)),
        ],
    )
    def test_a_window_in_fractions_of_a_second_falls_on_whole_frames_halves_up(
        self, rig: Rig, fps: int, window: tuple[float, float], frames: tuple[int, int]
    ) -> None:
        clip = clip_of(10 * fps, fps=fps)
        entry = windowed(rig, "s1", window, 10 * fps, clip=clip)

        plan = rig.plan(manifest([entry], timeline_fps=fps))

        segment = segment_of(plan, "s1")
        assert (segment.source_in, segment.source_out) == frames
        assert segment.frames == frames[1] - frames[0]

    def test_the_cut_between_two_windows_of_one_take_falls_on_one_frame(self, rig: Rig) -> None:
        first = windowed(rig, "a", (0, 0.45), 300, clip=clip_of(300, fps=30))
        second = rig.ok_reuse("b", 2, first, (0.45, 1))

        plan = rig.plan(manifest([first, second], timeline_fps=30))

        assert segment_of(plan, "a").source_out == segment_of(plan, "b").source_in == 14

    def test_a_window_shorter_than_half_a_frame_is_no_picture(self, rig: Rig) -> None:
        plan = rig.plan(manifest([windowed(rig, "s1", (0, 0.01), 240)]))

        assert reasons(plan) == {"s1": "source_range_invalid"}
        message = finding_of(plan, "source_range_invalid").message
        assert "frames 0 to 0 of a file that has 240 frames" in message


class TestAStatedSourceRangeBesideAWindow:
    @pytest.mark.parametrize(
        ("stated", "warned"),
        [((24, 72), False), ((0, 96), True), ((24, 73), True)],
    )
    def test_a_range_in_frames_that_agrees_with_the_window_is_silent_and_one_that_differs_warns(
        self, rig: Rig, stated: tuple[int, int], warned: bool
    ) -> None:
        entry = windowed(rig, "s1", (1, 3), 240, source_in_frame=stated[0])
        plan = rig.plan(manifest([{**entry, "source_out_frame": stated[1]}]))

        segment = segment_of(plan, "s1")
        assert (segment.source_in, segment.source_out) == (24, 72)
        assert bool(findings_with(plan, "source_range_ignored")) is warned

    def test_the_warning_says_which_window_was_followed(self, rig: Rig) -> None:
        entry = windowed(rig, "s1", (1, 3), 240, source_in_frame=0, source_out_frame=96)
        plan = rig.plan(manifest([entry]))

        message = finding_of(plan, "source_range_ignored").message
        assert message == (
            "shot s1 states a window of 1 to 3 s, so its source range 0 to 96 is ignored "
            "and frames 24 to 72 are placed"
        )

    def test_without_a_window_the_old_message_stands(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1", source_in_frame=0, source_out_frame=97)
        plan = rig.plan(manifest([entry]))

        assert finding_of(plan, "source_range_ignored").message == (
            "shot s1 is not footage, so its source range 0 to 97 is ignored and frames 0 to 96 "
            "are placed"
        )


class TestShotsThatPlayATakeOfAnother:
    def test_each_shot_places_its_own_window_of_the_one_file(self, rig: Rig) -> None:
        owner = windowed(rig, "a", (0, 2), 240)
        shots = [owner, rig.ok_reuse("b", 2, owner, (5, 7)), rig.ok_reuse("c", 3, owner, (2, 3.5))]

        plan = rig.plan(manifest(shots))

        assert [(s.shot_id, s.start_frame, s.source_in, s.source_out) for s in plan.segments] == [
            ("a", 0, 0, 48),
            ("b", 48, 120, 168),
            ("c", 96, 48, 84),
        ]
        assert finding_codes(plan) == []

    def test_the_shared_file_is_probed_and_hashed_once_and_listed_for_each_shot(
        self, rig: Rig
    ) -> None:
        owner = windowed(rig, "a", (0, 2), 240)
        shots = [owner, rig.ok_reuse("b", 2, owner, (5, 7))]

        plan = rig.plan(manifest(shots))

        assert [item.key for item in plan.media] == ["shot:a", "shot:b"]
        assert len({(item.path, item.sha256) for item in plan.media}) == 1
        assert (len(rig.prober.asked), len(rig.hasher.asked)) == (1, 1)

    def test_a_shot_may_come_before_the_shot_that_made_the_take(self, rig: Rig) -> None:
        owner = windowed(rig, "a", (0, 2), 240)
        reused = rig.ok_reuse("b", 1, owner, (5, 7))

        plan = rig.plan(manifest([reused, {**owner, "order": 2}]))

        assert [s.shot_id for s in plan.segments] == ["b", "a"]
        assert (segment_of(plan, "b").source_in, segment_of(plan, "b").source_out) == (120, 168)

    def test_a_window_past_the_end_of_the_shared_file_makes_a_gap_for_that_shot_only(
        self, rig: Rig
    ) -> None:
        owner = windowed(rig, "a", (0, 2), 120)
        shots = [owner, rig.ok_reuse("b", 2, owner, (4, 6))]

        plan = rig.plan(manifest(shots))

        assert reasons(plan) == {"a": None, "b": "source_range_invalid"}
        assert not plan.blocked

    def test_a_shot_whose_take_has_no_file_yet_is_a_gap_like_any_planned_shot(
        self, rig: Rig
    ) -> None:
        owner = shot("a", 1, in_s=0, out_s=2, planned_s=2)
        planned = shot("b", 2, take_from="a", in_s=5, out_s=7, planned_s=2)

        plan = rig.plan(manifest([owner, planned]))

        assert [s.kind for s in plan.segments] == ["gap", "gap"]
        assert [s.frames for s in plan.segments] == [48, 48]
        assert not plan.blocked

    def test_the_new_attempt_of_a_take_is_the_file_every_shot_places(self, rig: Rig) -> None:
        owner = windowed(rig, "a", (0, 2), 240, attempt=2)
        shots = [owner, rig.ok_reuse("b", 2, owner, (5, 7))]

        plan = rig.plan(manifest(shots))

        assert finding_codes(plan, "fail") == []
        assert segment_of(plan, "b").source_out == 168

    def test_a_shot_that_lists_the_old_file_of_a_retaken_take_places_it_and_the_plan_warns(
        self, rig: Rig
    ) -> None:
        old = windowed(rig, "a1", (0, 2), 240)
        new = windowed(rig, "a", (0, 2), 240, attempt=2)
        stale = rig.ok_reuse("b", 2, old, (5, 7), take_from="a", attempt=1)

        plan = rig.plan(manifest([new, stale]))

        assert segment_of(plan, "b").source_out == 168
        assert finding_of(plan, "take_file_differs").level == "warn"
        assert not plan.blocked
