"""Scene effects as read from a scene: shake, haze and grain, their defaults and their refusals."""

from __future__ import annotations

from typing import Any

import pytest
from animkit.scene import SceneReader
from animkit.scene_model import Grain, Haze, SceneError, Shake


@pytest.fixture
def layered() -> dict[str, Any]:
    """An opaque scene of two layers at depths 1 and 3."""
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 1,
        "background": "#f4efe6",
        "parts": [
            {"id": "far", "depth": 3, "art": "<rect width='320' height='180' fill='#88a'/>"},
            {"id": "near", "depth": 1, "art": "<circle cx='160' cy='90' r='30'/>"},
        ],
    }  # fmt: skip


def shaking(scene: dict[str, Any], *values: float) -> dict[str, Any]:
    keys = [{"t": i * 0.5, "v": v} for i, v in enumerate(values)]
    scene["tracks"] = [{"part": "camera", "prop": "shake", "keys": keys}]
    return scene


class TestShake:
    def test_a_shake_track_alone_takes_the_default_speed_and_seed(
        self, layered: dict[str, Any]
    ) -> None:
        scene = SceneReader().parse(shaking(layered, 0, 10, 0))
        assert scene.effects.shake == Shake(speed=6.0, seed=1, reach=11.0)

    def test_the_reach_is_the_largest_key_padded_for_overshoot(
        self, layered: dict[str, Any]
    ) -> None:
        layered["effects"] = {"shake": {"speed": 3, "seed": 9}}
        scene = SceneReader().parse(shaking(layered, 4, 20))
        assert scene.effects.shake == Shake(speed=3.0, seed=9, reach=22.0)
        assert scene.page_params()["effects"] == {
            "shake": {"speed": 3.0, "seed": 9, "reach": 22.0}, "haze": None, "grain": None
        }  # fmt: skip

    def test_a_scene_without_effects_has_none(self, layered: dict[str, Any]) -> None:
        params = SceneReader().parse(layered).page_params()
        assert params["effects"] == {"shake": None, "haze": None, "grain": None}
        assert params["camera"]["shake"] == 0.0  # type: ignore[index]

    def test_a_shake_past_40_pixels_is_refused(self, layered: dict[str, Any]) -> None:
        with pytest.raises(SceneError, match="shake must be 0 to 40 pixels, got 41"):
            SceneReader().parse(shaking(layered, 0, 41))

    @pytest.mark.parametrize(("speed", "match"), [(0, "speed"), (21, "speed")])
    def test_a_speed_out_of_range_is_refused(
        self, layered: dict[str, Any], speed: float, match: str
    ) -> None:
        layered["effects"] = {"shake": {"speed": speed}}
        with pytest.raises(SceneError, match=match):
            SceneReader().parse(layered)

    @pytest.mark.parametrize("seed", [-1, 1.5, True, "7"])
    def test_a_seed_is_a_whole_number(self, layered: dict[str, Any], seed: object) -> None:
        layered["effects"] = {"grain": {"amount": 0.1, "seed": seed}}
        with pytest.raises(SceneError, match="seed must be a whole number"):
            SceneReader().parse(layered)


class TestHazeAndGrain:
    def test_haze_and_grain_are_read(self, layered: dict[str, Any]) -> None:
        layered["effects"] = {
            "haze": {"color": "#c8d4e0", "amount": 0.5}, "grain": {"amount": 0.08, "seed": 4}
        }  # fmt: skip
        effects = SceneReader().parse(layered).effects
        assert (effects.haze, effects.grain) == (Haze("#c8d4e0", 0.5), Grain(0.08, 4))

    def test_haze_needs_a_layer_with_a_depth(self, layered: dict[str, Any]) -> None:
        for part in layered["parts"]:
            del part["depth"]
        layered["effects"] = {"haze": {"color": "#c8d4e0", "amount": 0.5}}
        with pytest.raises(SceneError, match="no part has a depth"):
            SceneReader().parse(layered)

    @pytest.mark.parametrize("color", ["c8d4e0", "#fff", "white", 7])
    def test_haze_takes_a_six_digit_colour(self, layered: dict[str, Any], color: object) -> None:
        layered["effects"] = {"haze": {"color": color, "amount": 0.5}}
        with pytest.raises(SceneError, match="such as #c8d4e0"):
            SceneReader().parse(layered)

    def test_grain_needs_an_opaque_scene(self, layered: dict[str, Any]) -> None:
        layered["background"] = None
        layered["effects"] = {"grain": {"amount": 0.1}}
        with pytest.raises(SceneError, match="grain needs a background"):
            SceneReader().parse(layered)

    @pytest.mark.parametrize(
        ("effects", "match"),
        [({"haze": {"color": "#c8d4e0", "amount": 1.5}}, "haze.amount"),
         ({"grain": {"amount": 0.6}}, "grain.amount"),
         ({"bloom": {}}, "bloom")],
    )  # fmt: skip
    def test_values_out_of_range_and_unknown_effects_are_refused(
        self, layered: dict[str, Any], effects: dict[str, Any], match: str
    ) -> None:
        layered["effects"] = effects
        with pytest.raises(SceneError, match=match):
            SceneReader().parse(layered)
