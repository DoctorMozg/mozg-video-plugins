"""The pure logic of beatfit on fixtures: a 120 bpm grid at 24 fps (a beat every 12 frames, a
downbeat every 48), peaks at known frames and takes with known handles."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest
from ffkit.beatdefaults import FitOptions
from ffkit.beatfit import (
    BeatFitter,
    Clip,
    Energy,
    pink_factors,
    retime_selection,
    rewrite_document,
)
from ffkit.songgrid import Peak, Scan, SongGrid

FPS = 24
SOURCE = Path("/media/a.mp4")


def grid(*, beats: list[float] | None = None, hits: list[float] | None = None) -> SongGrid:
    times = beats if beats is not None else [i * 0.5 for i in range(0, 61)]
    return SongGrid(
        Path("song.json"), None, tuple(times), tuple(times[::4]), tuple(hits or ()), "test"
    )


def clip(shot_id: str, start: int, length: int, seek: int = 0, **fields: object) -> Clip:
    base: dict[str, object] = {
        "scene_id": "sc1",
        "file": SOURCE,
        "source_frames": 400,
        "movable": True,
    }
    base.update(fields)
    return Clip(shot_id, start=start, length=length, seek=seek, **base)  # type: ignore[arg-type]


def scan(peaks: list[Peak], cuts: list[float] | None = None) -> dict[Path, Scan]:
    return {SOURCE: Scan(Path("scan.json"), SOURCE, 20.0, tuple(cuts or ()), tuple(peaks))}


def fitter(
    song: SongGrid | None = None,
    scans: dict[Path, Scan] | None = None,
    energy: Energy | None = None,
    **options: object,
) -> BeatFitter:
    chosen = FitOptions(pace=energy is not None, **options)  # type: ignore[arg-type]
    return BeatFitter(FPS, song or grid(), 0.0, scans or {}, energy, chosen)


class TestSnapping:
    def test_a_cut_moves_to_the_nearest_beat_and_the_film_keeps_its_length(self) -> None:
        fitted = fitter().fit([clip("a", 0, 50), clip("b", 50, 50, seek=20)])
        first, second = fitted.clips
        assert (first.length, second.start, second.length) == (48, 48, 52)
        assert second.seek == 18  # what the shot shows at a given timeline frame is unchanged
        assert first.length + second.length == 100
        assert "cut a>b moved -2 frame(s) to frame 48" in fitted.report.lines()[0]

    def test_a_cut_later_than_its_beat_lends_frames_from_the_outgoing_take(self) -> None:
        fitted = fitter().fit([clip("a", 0, 46, seek=5), clip("b", 46, 50, seek=30)])
        first, second = fitted.clips
        assert (first.seek, first.length) == (5, 48)
        assert (second.start, second.seek, second.length) == (48, 32, 48)

    def test_a_move_beyond_the_handle_is_refused_with_the_reason(self) -> None:
        fitted = fitter().fit([clip("a", 0, 50), clip("b", 50, 50, seek=1)])
        assert fitted.clips[1].start == 50
        text = " ".join(fitted.report.failures)
        assert "b holds 1 frame(s) before its window, 2 are needed" in text

    def test_no_beat_in_reach_leaves_the_cut_and_says_how_far_the_beat_is(self) -> None:
        fitted = fitter(within_frames=2).fit([clip("a", 0, 53), clip("b", 53, 50, seek=20)])
        assert fitted.clips[1].start == 53
        assert "no beat within ±2 frames" in fitted.report.failures[0]

    def test_a_source_cut_inside_the_frames_to_lend_stops_the_move(self) -> None:
        scans = scan([], cuts=[(5 + 47) / FPS])  # one frame past the old end of a
        fitted = fitter(scans=scans).fit([clip("a", 0, 46, seek=5), clip("b", 46, 50, seek=30)])
        assert fitted.clips[0].length == 46
        assert "cross a cut of its source" in fitted.report.failures[0]

    def test_a_title_beside_a_cut_keeps_it_where_it_is(self) -> None:
        fitted = fitter().fit([clip("a", 0, 50, movable=False, file=None), clip("b", 50, 50)])
        assert fitted.clips[1].start == 50
        assert "has no source frames to lend" in fitted.report.failures[0]

    def test_a_downbeat_wins_at_a_scene_change_when_it_is_as_near(self) -> None:
        # beats at frames 36, 48 (a downbeat) and 60; the cut at 42 is as near to 36
        fitted = fitter(within_frames=8).fit(
            [clip("a", 0, 42), clip("b", 42, 60, seek=20, scene_id="sc2")]
        )
        assert fitted.clips[1].start == 48


class TestLanding:
    def test_a_peak_is_slid_onto_the_nearest_beat(self) -> None:
        peaks = [Peak(t=30 / FPS, onset_t=27 / FPS, strength=1.0, kind="hit")]
        fitted = fitter(scans=scan(peaks)).fit([clip("a", 0, 48, seek=10)])
        moved = fitted.clips[0]
        assert moved.seek == 6
        # the peak is source frame 30: timeline frame 24, a beat
        assert moved.start + (30 - moved.seek) == 24
        assert fitted.report.moves[0].kind == "land"

    def test_a_peak_near_the_start_opens_the_shot_on_the_action(self) -> None:
        peaks = [Peak(t=103 / FPS, onset_t=101 / FPS, strength=1.0, kind="hit")]
        fitted = fitter(scans=scan(peaks)).fit([clip("a", 48, 48, seek=100)])
        assert fitted.clips[0].seek == 99  # onset 2 frames after the cut, which sits on a beat
        assert fitted.report.moves[0].kind == "cut on action"

    def test_a_blocked_slide_becomes_a_bounded_ramp(self) -> None:
        peaks = [Peak(t=20 / FPS, onset_t=18 / FPS, strength=1.0, kind="hit")]
        fitted = fitter(scans=scan(peaks)).fit([clip("a", 0, 48, seek=0)])
        # no frames before the window to slide into, so 20 source frames play in 24 timeline frames
        assert fitted.ramps == {"a": pytest.approx(0.8333, abs=1e-4)}
        assert fitted.clips[0].seek == 0
        assert 0.8 <= fitted.ramps["a"] <= 1.25

    def test_a_ramp_outside_the_bounds_is_refused_and_the_failure_says_why(self) -> None:
        peaks = [Peak(t=17 / FPS, onset_t=15 / FPS, strength=1.0, kind="hit")]
        fitted = fitter(scans=scan(peaks)).fit([clip("a", 0, 48, seek=0, source_frames=48)])
        assert not fitted.ramps
        assert "handles allow no slide" in fitted.report.failures[0]

    def test_a_slide_never_brings_a_new_source_cut_into_the_window(self) -> None:
        peaks = [Peak(t=30 / FPS, onset_t=27 / FPS, strength=1.0, kind="hit")]
        scans = scan(peaks, cuts=[5 / FPS])  # the slide to seek 6 stays clear; seek 10 -> 6 is fine
        assert fitter(scans=scans).fit([clip("a", 0, 48, seek=10)]).clips[0].seek == 6
        near = scan(peaks, cuts=[8 / FPS])  # sliding earlier would take frame 8 into the window
        blocked = fitter(scans=near).fit([clip("a", 0, 48, seek=10, source_frames=58)])
        assert blocked.clips[0].seek == 10

    def test_a_shot_without_a_peak_in_its_window_is_left_alone(self) -> None:
        peaks = [Peak(t=300 / FPS, onset_t=299 / FPS, strength=1.0, kind="hit")]
        fitted = fitter(scans=scan(peaks)).fit([clip("a", 0, 48, seek=10)])
        assert fitted.clips[0].seek == 10


class TestPace:
    @staticmethod
    def two_ways(levels: list[float]) -> int:
        # beats at frames 44 and 52 either side of the cut at 48
        song = grid(beats=[0.0, 44 / FPS, 52 / FPS, 96 / FPS, 120 / FPS])
        energy = Energy([0.0, 100.0], levels)
        clips = [clip("a", 0, 48), clip("b", 48, 48, seek=20), clip("c", 96, 48, seek=20)]
        return fitter(song, energy=energy).fit(clips).clips[1].start

    def test_loud_music_cuts_sooner_and_quiet_music_later(self) -> None:
        assert self.two_ways([-10.0, -30.0]) == 44
        assert self.two_ways([-30.0, -10.0]) == 52

    def test_the_variation_is_repeatable_and_1_over_f_like(self) -> None:
        run = pink_factors(64)
        assert run == pink_factors(64)
        assert len({round(value, 3) for value in run}) > 40
        # neighbours are alike more than distant ones: the series is not white noise
        near = sum(abs(a - b) for a, b in pairwise(run)) / 63
        far = sum(abs(a - b) for a, b in zip(run, run[32:], strict=False)) / 32
        assert near < far

    def test_a_long_shot_is_named_as_a_place_that_wants_more_cuts(self) -> None:
        energy = Energy([0.0, 100.0], [-10.0, -30.0])
        clips = [clip("a", 0, 48), clip("b", 48, 48, seek=20), clip("c", 96, 240, seek=20)]
        fitted = fitter(energy=energy).fit(clips)
        notes = " ".join(fitted.report.notes)
        assert "more cut(s) than the footage was given" in notes
        assert "c (" in notes


class TestOutput:
    def test_the_window_is_written_where_the_shot_already_states_it(self) -> None:
        document = {
            "shots": [
                {"shot_id": "a", "source_in_frame": 10, "source_out_frame": 58, "planned_s": 2.0},
                {"shot_id": "b", "in_s": 1.0, "out_s": 3.0, "planned_s": 2.0},
                {"shot_id": "c", "planned_s": 2.0},
            ]
        }
        before = [clip("a", 0, 48, seek=10), clip("b", 48, 48, seek=24), clip("c", 96, 48)]
        after = [clip("a", 0, 50, seek=10), clip("b", 50, 46, seek=26), clip("c", 96, 48, seek=3)]
        changed = rewrite_document(document, before, after, FPS)
        assert changed == ["a", "b", "c"]
        a, b, c = document["shots"]
        assert (a["source_in_frame"], a["source_out_frame"]) == (10, 60)
        assert "in_s" not in a
        assert (b["in_s"], b["out_s"]) == (round(26 / 24, 6), round(72 / 24, 6))
        assert (c["in_s"], c["out_s"]) == (0.125, 2.125)
        assert a["planned_s"] == round(50 / 24, 6)

    def test_a_ramp_is_stated_as_a_constant_speed_in_the_effects_file(self) -> None:
        assert retime_selection({"a": 0.9}) == {
            "a": {"effect": "speed-ramp", "retime": [[1.0, 0.9]]}
        }


class TestReach:
    def test_a_peak_far_from_every_beat_is_not_dragged_to_a_far_one(self) -> None:
        # one beat in the shot, 40 frames from the peak: moving the action that far is a new shot
        song = grid(beats=[0.0, 3.0])
        peaks = [Peak(t=60 / FPS, onset_t=58 / FPS, strength=1.0, kind="hit")]
        fitted = fitter(song, scan(peaks)).fit([clip("a", 0, 96, seek=40)])
        assert fitted.clips[0].seek == 40
        assert "within 12 frames of its peak" in fitted.report.failures[0]
