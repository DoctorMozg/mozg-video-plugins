"""Actions compiled to keys: moves, squash and stretch, blinks, walks, breathing and follows."""

from __future__ import annotations

import copy
import itertools
from typing import Any

import pytest
from anim_rig import FIXTURES
from animkit.actions import BLINK_FRAMES, BLINK_SHORTEST_GAP_S
from animkit.scene import SceneReader
from animkit.scene_model import Scene, SceneError, Track

LEGS = {"thigh_l": "arm", "shin_l": "bob", "thigh_r": "post", "shin_r": "arm"}


@pytest.fixture
def bare(pendulum: dict[str, Any]) -> dict[str, Any]:
    """The pendulum's parts with no tracks, four seconds long, for actions to key."""
    pendulum["tracks"] = []
    pendulum["duration_s"] = 4
    return pendulum


def compiled(scene: dict[str, Any], *actions: dict[str, Any]) -> Scene:
    scene["actions"] = list(actions)
    return SceneReader().parse(scene)


def track(scene: Scene, part: str, prop: str) -> Track:
    return next(t for t in scene.tracks if (t.part, t.prop) == (part, prop))


def keyed(found: Track) -> list[tuple[float, object]]:
    return [
        (round(key.t, 6), round(key.v, 6) if isinstance(key.v, float) else key.v)
        for key in found.keys
    ]


def move(**fields: object) -> dict[str, object]:
    return {"do": "move", "part": "arm", "prop": "rotate", **fields}


class TestMoves:
    def test_a_plain_move_eases_from_start_to_end(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare, move(**{"from": 0, "to": 90, "start": 1, "end": 2, "settle": "spring"})
        )
        found = track(scene, "arm", "rotate")
        assert keyed(found) == [(1.0, 0.0), (2.0, 90.0)]
        assert found.keys[1].ease == "spring"

    def test_anticipation_winds_up_the_other_way_first(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare, move(**{"from": 10, "to": 110, "start": 1, "end": 1.5, "anticipation": 0.2})
        )
        found = track(scene, "arm", "rotate")
        assert keyed(found) == [(0.85, 10.0), (1.0, -10.0), (1.5, 110.0)]
        assert found.keys[1].ease == "cubic-out"

    def test_a_moving_hold_drifts_after_the_move(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare,
            move(**{"from": 0, "to": 40, "start": 0, "end": 1, "hold_drift": 2, "hold_s": 0.75}),
        )
        assert keyed(track(scene, "arm", "rotate"))[-1] == (1.75, 42.0)

    def test_chained_moves_start_where_the_one_before_rests(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare,
            move(to=-30, start=2.5, end=3),
            move(**{"from": 0, "to": 40, "start": 0, "end": 1, "hold_drift": 2, "hold_s": 0.5}),
        )
        assert keyed(track(scene, "arm", "rotate")) == [
            (0.0, 0.0), (1.0, 40.0), (1.5, 42.0), (2.5, 42.0), (3.0, -30.0)
        ]  # fmt: skip

    @pytest.mark.parametrize("meet", [0.1, 1.1, 0.5])
    def test_moves_that_touch_chain_without_a_doubled_key(
        self, bare: dict[str, Any], meet: float
    ) -> None:
        # 0.1 and 1.1 fall between frames at 24 fps.
        scene = compiled(
            bare,
            move(**{"from": 0, "to": 40, "start": 0, "end": meet}),
            move(to=-30, start=meet, end=meet + 1),
            move(to=5, start=1.0 + meet, end=2.0 + meet),
        )
        keys = keyed(track(scene, "arm", "rotate"))
        times = [t for t, _ in keys]
        assert [v for _, v in keys] == [0.0, 40.0, -30.0, 5.0]
        assert all(a < b for a, b in itertools.pairwise(times))

    def test_a_start_an_ulp_before_the_end_still_touches(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare,
            move(**{"from": 0, "to": 40, "start": 0, "end": 0.1 + 0.2}),
            move(to=0, start=0.3, end=1),
        )
        assert len(track(scene, "arm", "rotate").keys) == 3

    @pytest.mark.parametrize(
        ("second", "message"),
        [
            (
                move(**{"from": 5, "to": 0, "start": 2, "end": 3}),
                "from 5 is not where the move before it rests, 40",
            ),
            (move(to=0, start=0.5, end=3), "before the move before it ends at 1"),
        ],
        ids=["origin", "overlap"],
    )
    def test_a_chain_that_jumps_or_overlaps_is_refused(
        self, bare: dict[str, Any], second: dict[str, object], message: str
    ) -> None:
        with pytest.raises(SceneError, match=message):
            compiled(bare, move(**{"from": 0, "to": 40, "start": 0, "end": 1}), second)

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"to": 1, "start": 0, "end": 1}, "first move of arm.rotate needs from"),
            (
                {"from": 0, "to": 1, "start": 0.1, "end": 1, "anticipation": 0.5},
                "the wind-up falls at -0.05 s",
            ),
            ({"from": 0, "to": 1, "start": 2, "end": 1}, "end 1 must come after start 2"),
            ({"from": 0, "to": 1, "start": 0, "end": 5}, "the end falls at 5 s"),
            (
                {"from": 0, "to": 1, "start": 0, "end": 1, "settle": "wobble"},
                "settle must be one of",
            ),
            ({"from": 0, "to": 1, "start": 0, "end": 1, "prop": "swap"}, "prop must be one of x"),
        ],
        ids=["no origin", "early wind-up", "backwards", "late", "settle", "swap"],
    )
    def test_a_bad_move_names_the_fault(
        self, bare: dict[str, Any], fields: dict[str, object], message: str
    ) -> None:
        with pytest.raises(SceneError, match=message):
            compiled(bare, move(**fields))


class TestShowAndHide:
    def test_a_part_that_appears_is_hidden_until_then(self, bare: dict[str, Any]) -> None:
        scene = compiled(bare, {"do": "show", "part": "bob", "at": 1.0})
        found = track(scene, "bob", "opacity")
        assert keyed(found) == [(0.0, 0.0), (1.0, 1.0)]
        assert all(key.hold for key in found.keys)
        assert found.stepping == 1

    def test_a_part_that_goes_shows_until_then(self, bare: dict[str, Any]) -> None:
        scene = compiled(bare, {"do": "hide", "part": "bob", "at": 2.0})
        assert keyed(track(scene, "bob", "opacity")) == [(0.0, 1.0), (2.0, 0.0)]

    def test_changes_alternate_in_time_order_and_land_on_frames(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare,
            {"do": "hide", "part": "bob", "at": 2.51},
            {"do": "show", "part": "bob", "at": 0},
            {"do": "show", "part": "bob", "at": 3.0},
        )
        assert keyed(track(scene, "bob", "opacity")) == [
            (0.0, 1.0), (2.5, 0.0), (3.0, 1.0)
        ]  # fmt: skip

    def test_two_changes_at_one_time_are_refused(self, bare: dict[str, Any]) -> None:
        with pytest.raises(SceneError, match="bob changes twice at 1 s"):
            compiled(
                bare,
                {"do": "show", "part": "bob", "at": 1},
                {"do": "hide", "part": "bob", "at": 1.01},
            )

    def test_a_track_of_opacity_and_a_show_may_not_both_key_it(self, bare: dict[str, Any]) -> None:
        bare["tracks"] = [{"part": "bob", "prop": "opacity", "keys": [{"t": 0, "v": 1}]}]
        with pytest.raises(SceneError, match="two opacity tracks"):
            compiled(bare, {"do": "show", "part": "bob", "at": 1})

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"part": "ghost", "at": 1}, "part 'ghost' is not a part"),
            ({"part": "bob", "at": 9}, "at falls at 9 s"),
            ({"part": "bob"}, "at must be a number"),
            ({"part": "bob", "at": 1, "ease": "linear"}, "has no field ease"),
        ],
        ids=["no part", "late", "no time", "extra field"],
    )
    def test_a_bad_show_names_the_fault(
        self, bare: dict[str, Any], fields: dict[str, object], message: str
    ) -> None:
        with pytest.raises(SceneError, match=message):
            compiled(bare, {"do": "show", **fields})


class TestSquash:
    def test_stretch_squash_rebound_and_rest_land_on_frames(self, bare: dict[str, Any]) -> None:
        scene = compiled(bare, {"do": "squash", "part": "bob", "t": 1, "amount": 0.4, "frames": 3})
        found = track(scene, "bob", "squash")
        frame = 1 / 24
        assert keyed(found) == [
            (round(1 - 9 * frame, 6), 1.0),
            (round(1 - 3 * frame, 6), 1.2),
            (1.0, 0.6),
            (round(1 + 6 * frame, 6), 1.1),
            (round(1 + 12 * frame, 6), 1.0),
        ]
        assert found.stepping == 1

    def test_the_impact_snaps_to_the_nearest_frame(self, bare: dict[str, Any]) -> None:
        scene = compiled(bare, {"do": "squash", "part": "bob", "t": 0.65})
        impact = track(scene, "bob", "squash").keys[2]
        assert impact.t * 24 == pytest.approx(16)
        assert impact.v == pytest.approx(0.7)

    def test_two_impacts_on_one_part_share_a_track(self, bare: dict[str, Any]) -> None:
        scene = compiled(
            bare,
            {"do": "squash", "part": "bob", "t": 2},
            {"do": "squash", "part": "bob", "t": 1},
        )
        assert len(track(scene, "bob", "squash").keys) == 10

    @pytest.mark.parametrize(
        ("second", "message"),
        [
            ({"t": 1.1}, "overlaps the squash before it on bob"),
            ({"t": 0.05}, "the fall before the impact falls at"),
            ({"t": 2, "amount": 1}, "amount must be above 0 and below 1"),
        ],
        ids=["overlap", "too early", "flat"],
    )
    def test_a_bad_squash_names_the_fault(
        self, bare: dict[str, Any], second: dict[str, object], message: str
    ) -> None:
        with pytest.raises(SceneError, match=message):
            compiled(
                bare,
                {"do": "squash", "part": "bob", "t": 1},
                {"do": "squash", "part": "bob", **second},
            )


class TestBlink:
    @pytest.fixture
    def eyes(self, bare: dict[str, Any]) -> dict[str, Any]:
        bob = bare["parts"][2]
        bob["swaps"] = {"open": "<rect/>", "half": "<rect/>", "closed": "<rect/>"}
        bob.pop("swap_default", None)
        bare["duration_s"] = 20
        return bare

    def test_blinks_are_the_frame_pattern_at_seeded_gaps(self, eyes: dict[str, Any]) -> None:
        keys = track(compiled(eyes, {"do": "blink", "part": "bob", "seed": 7}), "bob", "swap").keys
        assert keys[0].v == "open"
        starts = [k.t for k in keys if k.v == "half" and keys[keys.index(k) - 1].v == "open"]
        assert len(starts) >= 4
        frame = 1 / 24
        for start in starts:
            pattern = [
                k for k in keys if start - 1e-9 <= k.t < start + len(BLINK_FRAMES) * frame - 1e-9
            ]
            assert [k.v for k in pattern] == ["half", "closed", "half", "open"]
            assert [round((k.t - start) / frame) for k in pattern] == [0, 1, 3, 5]
        gaps = [b - a for a, b in itertools.pairwise(starts)]
        assert min(gaps) >= len(BLINK_FRAMES) * frame + BLINK_SHORTEST_GAP_S - 1e-9

    def test_the_same_seed_blinks_the_same_and_another_does_not(self, eyes: dict[str, Any]) -> None:
        def blinks(seed: int) -> list[float]:
            scene = compiled(eyes, {"do": "blink", "part": "bob", "seed": seed})
            return [key.t for key in track(scene, "bob", "swap").keys]

        assert blinks(3) == blinks(3)
        assert blinks(3) != blinks(4)

    def test_without_a_half_drawing_the_eye_shuts_at_once(self, eyes: dict[str, Any]) -> None:
        del eyes["parts"][2]["swaps"]["half"]
        keys = track(compiled(eyes, {"do": "blink", "part": "bob"}), "bob", "swap").keys
        assert {key.v for key in keys} == {"open", "closed"}

    def test_a_missing_drawing_is_refused(self, eyes: dict[str, Any]) -> None:
        with pytest.raises(SceneError, match="part bob has no drawing shut"):
            compiled(eyes, {"do": "blink", "part": "bob", "drawings": {"closed": "shut"}})


class TestWalkAndIdle:
    def test_the_right_leg_is_the_left_half_a_stride_later(self, bare: dict[str, Any]) -> None:
        bare["parts"].append({"id": "leg", "art": "<rect/>"})
        roles = {"thigh_l": "arm", "shin_l": "bob", "thigh_r": "post", "shin_r": "leg"}
        scene = compiled(bare, {"do": "walk", "parts": roles, "period_s": 1.2})
        left = [key.v for key in track(scene, "arm", "rotate").keys]
        right = [key.v for key in track(scene, "post", "rotate").keys]
        assert right[:5] == left[4:9]
        assert all(t.loop and t.stepping == 2 for t in scene.tracks)
        assert track(scene, "arm", "rotate").keys[-1].t == pytest.approx(1.2)

    def test_a_limb_swings_about_its_own_rest_turn_and_the_hip_bobs_about_its_height(
        self, bare: dict[str, Any]
    ) -> None:
        bare["parts"].append({"id": "leg", "art": "<rect/>"})
        roles = {"thigh_l": "arm", "shin_l": "bob", "thigh_r": "post", "shin_r": "leg"}
        plain = compiled(copy.deepcopy(bare), {"do": "walk", "parts": roles})
        bare["parts"][1]["rotate"] = 20
        rested = compiled(bare, {"do": "walk", "parts": {**roles, "hip": "post"}})

        swing = [float(k.v) for k in track(plain, "arm", "rotate").keys]
        assert [k.v for k in track(rested, "arm", "rotate").keys] == [20 + v for v in swing]
        assert {float(k.v) for k in track(rested, "post", "y").keys} == {16.0, 20.0, 24.0}

    def test_facing_left_swings_the_other_way(self, bare: dict[str, Any]) -> None:
        bare["parts"].append({"id": "leg", "art": "<rect/>"})
        roles = {"thigh_l": "arm", "shin_l": "bob", "thigh_r": "post", "shin_r": "leg"}
        right = compiled(dict(bare), {"do": "walk", "parts": roles})
        left = compiled(dict(bare), {"do": "walk", "parts": roles, "facing": "left"})
        assert [k.v for k in track(left, "arm", "rotate").keys] == [
            -float(k.v) for k in track(right, "arm", "rotate").keys
        ]

    def test_a_walk_names_known_roles_and_every_leg(self, bare: dict[str, Any]) -> None:
        with pytest.raises(SceneError, match="no role tail"):
            compiled(bare, {"do": "walk", "parts": {**LEGS, "tail": "bob"}})
        with pytest.raises(SceneError, match="needs shin_r"):
            compiled(
                bare, {"do": "walk", "parts": {k: v for k, v in LEGS.items() if k != "shin_r"}}
            )

    def test_one_piece_legs_swing_in_turn_to_13_degrees_with_no_knee(
        self, bare: dict[str, Any]
    ) -> None:
        roles = {"leg_l": "arm", "leg_r": "post", "arm_l": "bob", "hip": "bob"}
        scene = compiled(bare, {"do": "walk", "parts": roles})
        left = [float(key.v) for key in track(scene, "arm", "rotate").keys]
        right = [float(key.v) for key in track(scene, "post", "rotate").keys]
        assert right[:5] == left[4:9]
        assert max(abs(v) for v in left) == pytest.approx(13)
        assert {(t.part, t.prop) for t in scene.tracks} == {
            ("arm", "rotate"),
            ("post", "rotate"),
            ("bob", "rotate"),
            ("bob", "y"),
        }

    def test_a_walk_takes_knees_or_one_piece_legs_not_both(self, bare: dict[str, Any]) -> None:
        with pytest.raises(SceneError, match="not both"):
            compiled(bare, {"do": "walk", "parts": {**LEGS, "leg_l": "bob"}})
        with pytest.raises(SceneError, match="needs leg_r"):
            compiled(bare, {"do": "walk", "parts": {"leg_l": "bob"}})

    def test_idle_breathes_in_a_loop(self, bare: dict[str, Any]) -> None:
        found = track(
            compiled(bare, {"do": "idle", "part": "post", "period_s": 2}), "post", "scale_y"
        )
        assert (keyed(found), found.loop) == ([(0.0, 1.0), (1.0, 1.015), (2.0, 1.0)], True)


class TestFollowsAndConflicts:
    def test_an_action_and_a_track_may_not_key_the_same_property(
        self, pendulum: dict[str, Any]
    ) -> None:
        with pytest.raises(SceneError, match="part arm has two rotate tracks"):
            compiled(pendulum, move(**{"from": 0, "to": 1, "start": 0, "end": 0.5}))

    def test_a_follow_track_reads_its_driver(self, pendulum: dict[str, Any]) -> None:
        pendulum["tracks"].append(
            {"part": "bob", "prop": "rotate", "follow": {"part": "arm", "lag_s": 0.1, "gain": 0.5}}
        )
        found = track(SceneReader().parse(pendulum), "bob", "rotate")
        assert (found.keys, found.follow and found.follow.gain) == ((), 0.5)

    @pytest.mark.parametrize(
        ("extra", "message"),
        [
            (
                [{"part": "bob", "prop": "y", "follow": {"part": "arm", "lag_s": 0.1}}],
                "arm, which has no y track",
            ),
            (
                [
                    {"part": "post", "prop": "x", "follow": {"part": "bob", "lag_s": 0.1}},
                    {"part": "bob", "prop": "x", "follow": {"part": "post", "lag_s": 0.1}},
                ],
                "follows form a loop: post > bob > post",
            ),
            (
                [
                    {
                        "part": "bob",
                        "prop": "rotate",
                        "keys": [],
                        "follow": {"part": "arm", "lag_s": 0.1},
                    }
                ],
                "no keys or loop",
            ),
            (
                [{"part": "bob", "prop": "rotate", "follow": {"part": "arm", "lag_s": 0}}],
                "lag_s must be above 0",
            ),
        ],
        ids=["no driver", "loop", "keys too", "no lag"],
    )
    def test_a_bad_follow_names_the_fault(
        self, pendulum: dict[str, Any], extra: list[dict[str, object]], message: str
    ) -> None:
        pendulum["tracks"] += extra
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(pendulum)

    def test_squash_keys_stay_above_zero(self, pendulum: dict[str, Any]) -> None:
        pendulum["tracks"].append({"part": "bob", "prop": "squash", "keys": [{"t": 0, "v": 0}]})
        with pytest.raises(SceneError, match="squash must be above 0"):
            SceneReader().parse(pendulum)


def test_the_robot_showcase_reads_with_every_kind_of_action() -> None:
    scene = SceneReader().read(FIXTURES / "robot_walk.json")
    assert (len(scene.parts), len(scene.tracks)) == (16, 16)
    assert {t.prop for t in scene.tracks} >= {"rotate", "x", "y", "swap", "squash", "scale_y"}
