"""The arithmetic of subject tracking: tracks, the subject chosen, and the smooth window path."""

from __future__ import annotations

import pytest
from ffkit.errors import FfkitError
from ffkit.reframe_track import (
    Detection,
    FitSettings,
    fit_shot,
    link_tracks,
    parse_aspect,
    parse_box,
    pick_track,
    seed_plan,
    window_size,
)

PORTRAIT = FitSettings((9, 16))
LANDSCAPE_SOURCE = (1920, 1080)


def head(t: float, x: float, size: float = 100, y: float = 300) -> Detection:
    return Detection(t, x, y, size, "face")


def subject(xs: list[tuple[float, float]], y: float = 300) -> list[tuple[float, float, float]]:
    return [(t, x, y) for t, x in xs]


class TestWindowSize:
    def test_a_portrait_window_has_the_full_height_of_a_landscape_source(self) -> None:
        assert window_size(LANDSCAPE_SOURCE, (9, 16), 1.0) == (608, 1080)

    def test_a_square_window_has_the_full_width_of_a_portrait_source(self) -> None:
        assert window_size((1080, 1920), (1, 1), 1.0) == (1080, 1080)

    def test_zoom_shrinks_the_window_and_keeps_its_aspect(self) -> None:
        width, height = window_size(LANDSCAPE_SOURCE, (9, 16), 1.5)
        assert (width, height) == (405, 720)

    def test_an_aspect_is_written_with_two_positive_numbers(self) -> None:
        assert parse_aspect("9:16") == (9, 16)
        for bad in ("9x16", "9:", "0:16", "-1:2"):
            with pytest.raises(FfkitError, match="aspect"):
                parse_aspect(bad)


class TestChoosingTheSubject:
    @pytest.fixture
    def two_people(self) -> list[list[Detection]]:
        frames = []
        for step in range(8):
            t = step * 0.25
            frames.append([head(t, 300, 80), head(t, 1500, 120)])
        frames[3] = [head(0.75, 1500, 120)]
        return frames

    def test_two_steady_heads_make_two_tracks(self, two_people: list[list[Detection]]) -> None:
        tracks = link_tracks(two_people, gate_px=200)
        assert sorted(len(each) for each in tracks) == [7, 8]

    def test_a_head_that_jumps_past_the_gate_starts_a_new_track(self) -> None:
        tracks = link_tracks([[head(0, 100)], [head(0.25, 900)]], gate_px=200)
        assert len(tracks) == 2

    @pytest.mark.parametrize(
        ("mode", "expected_x"), [("auto", 1500), ("largest", 1500), ("left", 300), ("right", 1500)]
    )
    def test_each_mode_picks_its_track(
        self, two_people: list[list[Detection]], mode: str, expected_x: float
    ) -> None:
        picked = pick_track(link_tracks(two_people, 200), mode)
        assert picked is not None
        assert picked[0].x == expected_x

    def test_a_glimpse_does_not_win_left_or_right(self) -> None:
        frames = [[head(i * 0.25, 900)] for i in range(10)]
        frames[4].append(head(1.0, 50))
        picked = pick_track(link_tracks(frames, 200), "left")
        assert picked is not None
        assert picked[0].x == 900

    def test_no_track_means_no_subject(self) -> None:
        assert pick_track([], "auto") is None


class TestPath:
    def test_a_still_subject_gives_a_still_window_with_the_head_centred(self) -> None:
        shot = fit_shot(LANDSCAPE_SOURCE, subject([(0, 1000), (4, 1000)]), None, (0, 4), PORTRAIT)
        assert (shot.w, shot.h) == (608, 1080)
        assert {round(key.x) for key in shot.keys} == {1000 - 304}
        assert {key.y for key in shot.keys} == {0.0}

    def test_the_window_never_leaves_the_source(self) -> None:
        wandering = subject([(0, 20), (1, 1900), (2, 20), (3, 1900), (4, 1000)])
        shot = fit_shot(LANDSCAPE_SOURCE, wandering, None, (0, 4), PORTRAIT)
        assert all(0 <= key.x <= 1920 - shot.w and 0 <= key.y <= 1080 - shot.h for key in shot.keys)

    def test_jitter_inside_the_dead_zone_moves_nothing(self) -> None:
        shaking = subject([(i * 0.25, 960 + (-1) ** i * 12) for i in range(17)])
        shot = fit_shot(LANDSCAPE_SOURCE, shaking, None, (0, 4), PORTRAIT)
        xs = [key.x for key in shot.keys]
        assert max(xs) - min(xs) < 5.0  # the dead zone is 30 px

    def test_a_fast_move_is_followed_within_a_third_of_a_second(self) -> None:
        # 600 px in 0.6 s, after two seconds of standing still.
        moving = subject([(0, 700), (2, 700), (2.6, 1300), (5, 1300)])
        shot = fit_shot(LANDSCAPE_SOURCE, moving, None, (0, 5), PORTRAIT)
        reached = next(t / 100 for t in range(200, 500) if shot.at(t / 100)[0] + 304 >= 1300 - 60)
        assert reached - 2.6 < 0.3

    def test_no_step_between_frames_is_a_jump(self) -> None:
        moving = subject([(0, 700), (2, 700), (2.25, 1300), (5, 1300)])
        shot = fit_shot(LANDSCAPE_SOURCE, moving, None, (0, 5), PORTRAIT)
        steps = [abs(shot.at((i + 1) / 24)[0] - shot.at(i / 24)[0]) for i in range(5 * 24 - 1)]
        # An instant jump of the subject, 600 px, is spread over several frames.
        assert max(steps) < 90

    def test_a_shot_starts_on_the_subject_instead_of_gliding_in(self) -> None:
        shot = fit_shot(LANDSCAPE_SOURCE, subject([(0, 1500), (3, 1500)]), None, (0, 3), PORTRAIT)
        assert shot.keys[0].x == pytest.approx(1500 - 304, abs=1)

    def test_the_head_sits_on_the_upper_third_when_the_window_can_move_up_and_down(self) -> None:
        zoomed = FitSettings((9, 16), max_zoom=1.5)
        shot = fit_shot(LANDSCAPE_SOURCE, subject([(0, 900), (3, 900)], y=600), 90, (0, 3), zoomed)
        top = shot.keys[0].y
        assert top == pytest.approx(600 - shot.h / 3, abs=1)

    def test_zoom_is_held_inside_the_limit(self) -> None:
        zoomed = FitSettings((9, 16), max_zoom=1.5)
        tiny_head = fit_shot(LANDSCAPE_SOURCE, subject([(0, 900)]), 10, (0, 3), zoomed)
        big_head = fit_shot(LANDSCAPE_SOURCE, subject([(0, 900)]), 400, (0, 3), zoomed)
        assert tiny_head.h == 720
        assert big_head.h == 1080

    def test_no_zoom_without_a_limit_above_one(self) -> None:
        shot = fit_shot(LANDSCAPE_SOURCE, subject([(0, 900)]), 10, (0, 3), PORTRAIT)
        assert shot.h == 1080

    def test_no_subject_holds_the_centre(self) -> None:
        shot = fit_shot(LANDSCAPE_SOURCE, [], None, (0, 2), PORTRAIT)
        assert shot.keys[0].x == pytest.approx((1920 - 608) / 2, abs=1)

    def test_a_moving_subject_gets_room_in_front(self) -> None:
        rightward = subject([(0, 600), (4, 1400)])
        shot = fit_shot(LANDSCAPE_SOURCE, rightward, None, (0, 4), PORTRAIT)
        t = 2.0
        centre = shot.at(t)[0] + 304
        assert centre > 1000


class TestAction:
    def test_the_track_with_the_most_motion_wins_over_a_bigger_steadier_one(self) -> None:
        frames = []
        for step in range(8):
            t = step * 0.25
            still = Detection(t, 300, 300, 200, "face", 5.0)
            busy = Detection(t, 1500, 300, 60, "blob", 400.0)
            frames.append([still, busy])
        picked = pick_track(link_tracks(frames, 200), "action")
        assert picked is not None
        assert picked[0].kind == "blob"

    def test_without_any_energy_action_falls_back_to_the_largest_persistent_track(self) -> None:
        frames = [[head(i * 0.25, 300, 80), head(i * 0.25, 1500, 120)] for i in range(6)]
        picked = pick_track(link_tracks(frames, 200), "action")
        assert picked is not None
        assert picked[0].x == 1500


class TestBoxes:
    def test_a_box_is_time_then_x_y_w_h(self) -> None:
        box = parse_box("12.5:100,200,60,80")
        assert (box.t, box.centre) == (12.5, (130.0, 240.0))

    @pytest.mark.parametrize("bad", ["", "5", "5:1,2,3", "x:1,2,3,4", "-1:1,2,3,4", "1:1,2,0,4"])
    def test_a_bad_box_is_refused(self, bad: str) -> None:
        with pytest.raises(FfkitError, match="box"):
            parse_box(bad)

    def test_samples_follow_the_first_seed_backward_and_each_later_seed_forward(self) -> None:
        times = [0.0, 0.25, 0.5, 0.75, 1.0, 1.25]
        plan = seed_plan(times, [0.5, 1.0])
        assert plan == [(0, 2), (0, 2), (0, 2), (0, 2), (1, 4), (1, 4)]

    def test_seeds_given_out_of_order_keep_their_own_numbers(self) -> None:
        plan = seed_plan([0.0, 0.5, 1.0], [1.0, 0.0])
        assert plan == [(1, 0), (1, 0), (0, 2)]

    def test_a_seed_sits_on_the_nearest_sample(self) -> None:
        assert seed_plan([0.0, 0.25, 0.5], [0.4]) == [(0, 2)] * 3
