"""Where a take is padded or drifts, and the window of it that is clean."""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_motion_docs import event, scan_of
from fal_scan_docs import RATE, TINY, encode, held, ramp, scenes, shot, timed
from falkit.config import TRIM_WINDOW_PATH
from falkit.expect import Window
from falkit.fetch_process import SubprocessRunner
from falkit.judge_scan import ScanEvent
from falkit.judge_take_scan import TakeScan
from falkit.motion_thresholds import shipped_thresholds
from falkit.trim_window import (
    TrimLimits,
    TrimLimitsError,
    WindowReading,
    measure_window,
    shipped_limits,
    window_text,
)

LIMITS = shipped_limits()


def zoomed(step: int) -> bytes:
    """The ramp stretched a little more each step, as a camera that pulls back changes it."""
    return bytes(min(255, int(place * 4 / (1 + step * 0.06))) for place in range(TINY))


def take_of(pictures: list[bytes], *events: ScanEvent) -> tuple[list, TakeScan]:  # type: ignore[type-arg]
    frames = timed(pictures)
    scan = scan_of(len(frames), *events)
    return frames, scan


def read(
    pictures: list[bytes],
    planned: Window | None = None,
    *,
    locked: bool = False,
    speech_from_s: float | None = None,
    events: tuple[ScanEvent, ...] = (),
) -> WindowReading:
    frames, scan = take_of(pictures, *events)
    return measure_window(frames, scan, LIMITS, planned, locked=locked, speech_from_s=speech_from_s)


def seconds(frames: int) -> float:
    return float(frames / RATE)


CALM = [ramp(0)] * 120


class TestHeldHead:
    def test_a_first_second_that_only_holds_the_first_frame_is_found_with_its_onset(self) -> None:
        found = read([*held(ramp(0), 24), *shot(48, 20)])

        assert found.held_head_until_s == pytest.approx(1.0, abs=0.05)
        assert found.window is not None
        assert found.window.in_s == pytest.approx(1.0, abs=0.05)

    def test_a_head_shorter_than_the_minimum_is_no_padding(self) -> None:
        found = read([*held(ramp(0), 3), *shot(48, 20)])

        assert found.held_head_until_s is None
        assert found.window is not None
        assert found.window.in_s == 0.0

    def test_a_take_that_never_moves_has_no_head_to_cut(self) -> None:
        assert read(held(ramp(0), 48)).held_head_until_s is None


class TestASpeakingHead:
    HELD: ClassVar[list[bytes]] = [*held(ramp(0), 24), *shot(48, 20)]

    def test_a_head_that_holds_while_the_take_speaks_from_the_start_is_not_cut(self) -> None:
        found = read(self.HELD, speech_from_s=0.0)

        assert found.held_head_until_s == pytest.approx(1.0, abs=0.05)
        assert found.window is not None
        assert found.window.in_s == 0.0

    def test_the_window_starts_at_the_first_speech_when_that_is_inside_the_head(self) -> None:
        found = read(self.HELD, speech_from_s=0.5)

        assert found.window is not None
        assert found.window.in_s == pytest.approx(0.5)

    def test_speech_that_starts_after_the_head_leaves_the_head_cut(self) -> None:
        found = read(self.HELD, speech_from_s=1.5)

        assert found.window is not None
        assert found.window.in_s == pytest.approx(1.0, abs=0.05)

    def test_without_speech_the_head_is_cut_as_before(self) -> None:
        found = read(self.HELD, speech_from_s=None)

        assert found.window is not None
        assert found.window.in_s == pytest.approx(1.0, abs=0.05)

    def test_a_settling_start_is_kept_when_the_take_speaks_from_zero(self) -> None:
        settling = (event("bad_start", 1, 8),)
        found = read(self.HELD, speech_from_s=0.0, events=settling)

        assert found.window is not None
        assert found.window.in_s == 0.0

    def test_a_planned_start_after_the_speech_is_kept_and_named(self) -> None:
        found = read(self.HELD, Window(1.5, 3.0), speech_from_s=0.0)

        assert found.window is not None
        assert found.window.in_s == pytest.approx(1.5)
        text = window_text("shot", found)
        assert "the planned start cuts speech that starts at 0.00 s" in text
        assert "in_s to 0" in text

    def test_a_planned_start_before_the_speech_says_nothing(self) -> None:
        found = read(self.HELD, Window(0.0, 3.0), speech_from_s=0.0)

        assert "cuts speech" not in window_text("shot", found)


class TestIdleTail:
    def test_a_last_second_that_only_holds_the_last_frame_is_found_with_its_onset(self) -> None:
        found = read([*shot(48), *held(ramp(48), 24)])

        assert found.idle_tail_from_s == pytest.approx(seconds(48), abs=0.05)
        assert found.window is not None
        assert found.window.out_s == pytest.approx(seconds(48), abs=0.05)

    def test_a_take_that_moves_to_its_last_frame_has_no_idle_tail(self) -> None:
        assert read(shot(72)).idle_tail_from_s is None


class TestDrift:
    DRIFTING: ClassVar[list[bytes]] = [*held(ramp(0), 48), *(zoomed(step) for step in range(1, 49))]

    def test_a_zoom_out_from_two_seconds_is_recorded_on_a_locked_shot_but_cuts_nothing(
        self,
    ) -> None:
        found = read(self.DRIFTING, locked=True)

        assert found.drift_from_s is not None
        assert 2.0 <= found.drift_from_s < 2.6
        assert found.as_document()["drift_from_s"] == pytest.approx(found.drift_from_s, abs=0.001)
        assert found.window is not None
        assert found.window.out_s == pytest.approx(seconds(len(self.DRIFTING)), abs=0.1)
        assert found.window.in_s == pytest.approx(found.held_head_until_s)

    def test_the_same_zoom_is_the_shots_own_move_when_the_camera_may_move(self) -> None:
        found = read(self.DRIFTING)

        assert found.drift_from_s is None
        assert found.window is not None
        assert found.window.out_s == pytest.approx(seconds(len(self.DRIFTING)), abs=0.1)

    def test_a_flicker_that_comes_straight_back_is_no_drift(self) -> None:
        blip = [zoomed(30)] * 2
        found = read([*held(ramp(0), 40), *blip, *held(ramp(0), 40)], locked=True)

        assert found.drift_from_s is None

    def test_a_small_wobble_of_a_locked_shot_is_no_drift(self) -> None:
        wobble = [*held(ramp(0), 24), *held(ramp(3), 24), *held(ramp(0), 24)]

        assert read(wobble, locked=True).drift_from_s is None

    def test_a_take_that_drifts_at_once_still_loses_its_held_head(self) -> None:
        pictures = [*held(ramp(0), 12), *(zoomed(step) for step in range(1, 40))]
        found = read(pictures, locked=True)

        assert found.window is not None
        assert found.window.in_s == pytest.approx(found.held_head_until_s)
        assert found.window.out_s == pytest.approx(seconds(len(pictures)), abs=0.1)


def _block_frame(left: int) -> bytes:
    """A still ramp background and a bright block at `left`, as a person crosses a locked shot."""
    from fal_scan_docs import HIGH, WIDE

    rows = []
    for y in range(HIGH):
        row = bytearray(x * 200 // WIDE for x in range(WIDE))
        if 25 <= y < 65:
            row[left : left + 40] = bytes([255]) * 40
        rows.append(bytes(row))
    return b"".join(rows)


# Held 0.83 s, a block crossing the frame until 3.42 s, then held: the camera never moves.
SUBJECT_CROSSES: list[bytes] = [
    *held(_block_frame(5), 20),
    *(_block_frame(5 + step * 110 // 62) for step in range(1, 63)),
    *held(_block_frame(115), 24),
]


class TestASubjectThatMovesIsNoCameraDrift:
    PLANNED = Window(1.0, 3.0)

    def test_it_is_read_as_drift_but_does_not_cut_the_window(self) -> None:
        found = read(SUBJECT_CROSSES, self.PLANNED, locked=True)

        assert found.drift_from_s is not None
        assert found.window is not None
        assert found.window.in_s <= self.PLANNED.in_s
        assert found.window.out_s >= self.PLANNED.out_s

    def test_the_window_is_the_same_whether_or_not_the_shot_is_locked(self) -> None:
        locked = read(SUBJECT_CROSSES, self.PLANNED, locked=True)
        free = read(SUBJECT_CROSSES, self.PLANNED)

        assert locked.window == free.window
        assert free.drift_from_s is None

    def test_the_stretch_before_the_drift_is_offered_in_the_text(self) -> None:
        from falkit.trim_window import window_text

        found = read(SUBJECT_CROSSES, self.PLANNED, locked=True)
        text = window_text("take.mp4", found)

        assert found.drift_from_s is not None
        assert f"0.00 to {found.drift_from_s:.2f} s" in text
        assert "if the camera moved" in text
        assert "cannot tell a camera move from a subject's move" in text

    def test_no_drift_offers_no_stretch(self) -> None:
        from falkit.trim_window import window_text

        text = window_text("take.mp4", read(SUBJECT_CROSSES, self.PLANNED))

        assert "if the camera moved" not in text


class TestTheWindowProposed:
    def test_it_is_the_planned_length_nearest_the_planned_start(self) -> None:
        drifting = [*held(ramp(0), 5), *(zoomed(step) for step in range(1, 100))]
        found = read(drifting, Window(1.0, 4.0), locked=True)

        assert found.drift_from_s is not None
        assert found.window is not None
        assert found.window.length_s == pytest.approx(3.0)
        assert found.window.in_s == pytest.approx(1.0, abs=0.1)

    def test_it_is_the_whole_clean_stretch_when_the_stretch_is_shorter(self) -> None:
        pictures = [*held(ramp(0), 30), *(zoomed(step) for step in range(1, 91))]
        found = read(pictures, Window(0.0, 4.0), locked=True)

        assert found.window is not None
        assert found.window.length_s < 4.0
        assert found.window.in_s == pytest.approx(found.held_head_until_s)

    def test_with_no_plan_it_is_the_whole_clean_stretch(self) -> None:
        found = read([*held(ramp(0), 24), *shot(48, 20), *held(ramp(68), 24)])

        assert found.window is not None
        assert found.window.length_s == pytest.approx(seconds(48), abs=0.1)

    def test_the_stretch_nearest_the_plan_wins_when_a_cut_splits_the_take(self) -> None:
        cut = ScanEvent("cut", 49, 50, 2.0, 2.04, 90.0)
        frames, scan = take_of([*shot(48), *shot(48, 100)], cut)

        late = measure_window(frames, scan, LIMITS, Window(2.2, 3.2))
        early = measure_window(frames, scan, LIMITS, Window(0.2, 1.2))

        assert late.window is not None
        assert early.window is not None
        assert late.window.in_s >= 2.0
        assert early.window.out_s <= 2.0

    def test_a_plan_across_a_cut_stays_inside_one_stretch(self) -> None:
        cut = ScanEvent("cut", 49, 50, 2.0, 2.04, 90.0)
        frames, scan = take_of([*shot(48), *shot(48, 100)], cut)

        found = measure_window(frames, scan, LIMITS, Window(1.5, 2.5))

        assert found.window is not None
        assert (found.window.in_s, found.window.out_s) == pytest.approx((1.0, 2.0), abs=0.05)

    def test_with_no_plan_the_longest_stretch_wins(self) -> None:
        cut = ScanEvent("cut", 21, 22, 0.83, 0.875, 90.0)
        frames, scan = take_of([*shot(20), *shot(76, 100)], cut)

        found = measure_window(frames, scan, LIMITS)

        assert found.window is not None
        assert found.window.in_s == pytest.approx(0.875, abs=0.05)

    def test_the_stretch_sharing_most_with_the_plan_beats_the_one_nearer_its_middle(self) -> None:
        cut = ScanEvent("cut", 73, 74, 3.0, 3.04, 90.0)
        frames, scan = take_of([*shot(72), *shot(28, 100)], cut)

        found = measure_window(frames, scan, LIMITS, Window(2.0, 3.6))

        assert found.window is not None
        assert found.window.out_s <= 3.05

    def test_a_take_shorter_than_the_minimum_proposes_nothing(self) -> None:
        assert read(shot(10)).window is None

    def test_no_clean_stretch_proposes_nothing(self) -> None:
        frames = timed(shot(10))
        scan = scan_of(10, ScanEvent("freeze", 1, 10, 0.0, 0.375, 0.4))
        found = measure_window(frames, scan, LIMITS)

        assert found.window is None
        assert found.as_document().get("window") is None

    def test_the_document_holds_only_what_was_found(self) -> None:
        found = read([*held(ramp(0), 24), *shot(48, 20)])

        assert set(found.as_document()) == {"held_head_until_s", "window"}

    def test_one_frame_cannot_be_measured(self) -> None:
        with pytest.raises(ValueError, match="at least 2 frames"):
            read([ramp(0)])


class TestTheLimits:
    def test_the_shipped_file_carries_a_source_and_says_untested(self) -> None:
        document = json.loads(TRIM_WINDOW_PATH.read_text(encoding="utf-8"))

        assert "UNTESTED" in document["source"]
        assert all(
            {"value", "unit", "means"} <= set(each) for each in document["thresholds"].values()
        )

    def test_a_value_outside_its_bounds_is_refused_by_name(self, tmp_path: Path) -> None:
        document = json.loads(TRIM_WINDOW_PATH.read_text(encoding="utf-8"))
        document["thresholds"]["still_diff"]["value"] = 900
        path = tmp_path / "limits.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(TrimLimitsError, match="thresholds/still_diff/value"):
            TrimLimits.load(path)

    def test_a_missing_threshold_is_refused(self, tmp_path: Path) -> None:
        document = json.loads(TRIM_WINDOW_PATH.read_text(encoding="utf-8"))
        del document["thresholds"]["drift_diff"]
        path = tmp_path / "limits.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(TrimLimitsError, match="drift_diff"):
            TrimLimits.load(path)


@requires_ffmpeg
class TestOnRealFiles:
    """Takes made with ffmpeg: a held first second, an idle last second, a zoom out from 2 s."""

    def measure(
        self, path: Path, planned: Window | None = None, *, locked: bool = False
    ) -> WindowReading:
        from falkit.judge_take_scan import scan_take
        from falkit.trim_window import measure_take_window

        runner = SubprocessRunner()
        scan = scan_take(path, runner, shipped_thresholds())
        return measure_take_window(path, runner, scan, planned, locked=locked)

    def test_a_held_first_second_and_an_idle_last_second_are_trimmed(self, tmp_path: Path) -> None:
        moving = scenes("across", 60)[:48]
        path = encode(
            tmp_path / "padded.mp4", [*held(moving[0], 24), *moving, *held(moving[-1], 24)]
        )

        found = self.measure(path)

        assert found.held_head_until_s == pytest.approx(1.0, abs=0.1)
        assert found.idle_tail_from_s == pytest.approx(3.0, abs=0.15)
        assert found.window is not None
        assert found.window.in_s == pytest.approx(1.0, abs=0.1)
        assert found.window.out_s == pytest.approx(3.0, abs=0.15)

    def test_a_zoom_out_from_two_seconds_is_read_as_drift_on_a_locked_shot(
        self, tmp_path: Path
    ) -> None:
        still = scenes("across", 1)[0]
        pictures = [*held(still, 48), *(_zoom_scene(step) for step in range(1, 25))]
        path = encode(tmp_path / "zoom.mp4", pictures)

        found = self.measure(path, locked=True)

        assert found.drift_from_s is not None
        assert 2.0 <= found.drift_from_s < 2.6

    def test_a_subject_crossing_a_still_frame_leaves_the_planned_use_in_the_window(
        self, tmp_path: Path
    ) -> None:
        path = encode(tmp_path / "crossing.mp4", SUBJECT_CROSSES)

        found = self.measure(path, Window(1.0, 3.0), locked=True)

        assert found.drift_from_s is not None
        assert found.window is not None
        assert found.window.in_s == pytest.approx(1.0, abs=0.1)
        assert found.window.out_s == pytest.approx(3.0, abs=0.1)


def _zoom_scene(step: int) -> bytes:
    """The across scene seen from further away each step: its columns packed toward the middle."""
    from fal_scan_docs import HIGH, WIDE

    base = scenes("across", 1)[0]
    scale = 1 + step * 0.04
    rows = []
    for y in range(HIGH):
        row = base[y * WIDE : (y + 1) * WIDE]
        rows.append(
            bytes(
                row[min(WIDE - 1, max(0, int(WIDE / 2 + (x - WIDE / 2) * scale)))]
                for x in range(WIDE)
            )
        )
    return b"".join(rows)
