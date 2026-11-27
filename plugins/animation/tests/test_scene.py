"""The scene reader: what it keeps, the defaults it writes out, and every refusal."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from animkit.scene import SceneReader
from animkit.scene_model import (
    EASINGS,
    NUMBER_PROPERTIES,
    SCENE_FILES_URL,
    Raster,
    SceneError,
)
from PIL import Image

Change = Callable[[dict[str, Any]], object]
MOTION_JS = Path(__file__).resolve().parents[1] / "data" / "ffkit-motion.js"


def part(scene: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(p for p in scene["parts"] if p["id"] == name)
    return found


class TestReading:
    def test_the_pendulum_reads_whole(self, pendulum: dict[str, Any]) -> None:
        scene = SceneReader().parse(pendulum)

        assert (scene.size, scene.fps, scene.duration_s, scene.stepping) == (
            (320, 180),
            Fraction(24),
            1.0,
            2,
        )
        assert [p.id for p in scene.parts] == ["post", "arm", "bob"]
        assert scene.parts[2].swap_default == "open"
        assert scene.tracks[0].loop
        assert scene.tracks[0].keys[1].ease == "cubic-in-out"

    def test_page_params_write_out_every_default(self, pendulum: dict[str, Any]) -> None:
        params = SceneReader().parse(pendulum).page_params()

        assert params["defaults"] == dict(NUMBER_PROPERTIES)
        tracks: list[dict[str, Any]] = params["tracks"]  # type: ignore[assignment]
        assert tracks[1]["stepping"] == 2
        assert tracks[1]["keys"][0] == {
            "t": 0.0,
            "v": "open",
            "ease": "cubic-in-out",
            "hold": False,
        }

    def test_a_part_rests_at_its_own_position_scale_turn_and_opacity(
        self, pendulum: dict[str, Any]
    ) -> None:
        part(pendulum, "post").update(scale=0.5, rotate=-15, opacity=0.4)
        params = SceneReader().parse(pendulum).page_params()

        parts: list[dict[str, Any]] = params["parts"]  # type: ignore[assignment]
        assert parts[0]["rest"] == {"x": 160, "y": 20, "rotate": -15, "scale": 0.5, "opacity": 0.4}
        assert parts[2]["rest"] == {"x": 4, "y": 110, "rotate": 0, "scale": 1, "opacity": 1}

    def test_a_uniform_scale_is_keyed_beside_the_axis_scales(
        self, pendulum: dict[str, Any]
    ) -> None:
        pendulum["tracks"] = [
            {"part": "post", "prop": "scale", "keys": [{"t": 0, "v": 1}, {"t": 1, "v": 2.5}]}
        ]
        shrink = {"do": "move", "part": "arm", "prop": "scale", "to": 0.5, "start": 0, "end": 1}
        pendulum["actions"] = [{**shrink, "from": 1}]
        params = SceneReader().parse(pendulum).page_params()

        assert params["defaults"]["scale"] == 1.0  # type: ignore[index]
        tracks: list[dict[str, Any]] = params["tracks"]  # type: ignore[assignment]
        assert {(t["part"], t["prop"]) for t in tracks} >= {("post", "scale"), ("arm", "scale")}

    @pytest.mark.parametrize(
        ("background", "encoding"), [("#f4efe6", "h264"), (None, "prores4444")]
    )
    def test_an_opaque_scene_is_h264_and_a_clear_one_keeps_alpha(
        self, pendulum: dict[str, Any], background: str | None, encoding: str
    ) -> None:
        pendulum["background"] = background
        assert SceneReader().parse(pendulum).encoding == encoding

    def test_fps_takes_an_exact_ratio_as_text(self, pendulum: dict[str, Any]) -> None:
        pendulum["fps"] = "24000/1001"
        assert SceneReader().parse(pendulum).fps == Fraction(24000, 1001)

    def test_the_easings_are_those_the_motion_script_draws(self) -> None:
        script = MOTION_JS.read_text(encoding="utf-8")
        block = script[
            script.index("const EASINGS = {") : script.index("  };", script.index("const EASINGS"))
        ]
        assert tuple(re.findall(r"^    '?([a-z-]+)'?[:,]", block, re.MULTILINE)) == EASINGS

    def test_an_unreadable_file_is_one_message(self, tmp_path: Path) -> None:
        bad = tmp_path / "scene.json"
        bad.write_text("{", encoding="utf-8")
        with pytest.raises(SceneError, match="cannot be read as JSON"):
            SceneReader().read(bad)


def _set(path: str, value: object) -> Change:
    def change(scene: dict[str, Any]) -> None:
        *head, last = path.split(".")
        target: Any = scene
        for step in head:
            target = target[int(step)] if step.isdigit() else target[step]
        target[int(last) if last.isdigit() else last] = value

    return change


def _art(markup: str) -> Change:
    return _set("parts.0.art", markup)


REFUSALS: list[tuple[str, Change, str]] = [
    ("version", _set("scene_version", 1), "scene_version must be 2"),
    ("odd size", _set("size", [321, 180]), "even"),
    ("float fps", _set("fps", 23.976), "fps must be"),
    ("zero length", _set("duration_s", 0), "duration_s must be above 0"),
    ("unknown field", _set("speed", 2), "no field speed"),
    ("stepping", _set("stepping", "fours"), "ones, twos, threes"),
    ("background", _set("background", "rgb(1,2,3)"), "background must be a colour"),
    ("id", _set("parts.0.id", "Post"), "lower case"),
    ("twin ids", _set("parts.1.id", "post"), "repeat the id post"),
    ("orphan", _set("parts.1.parent", "base"), "parent base, which is not a part"),
    ("loop", _set("parts.0.parent", "bob"), "parts form a loop: post > bob > arm > post"),
    ("swap default", _set("parts.2.swap_default", "half"), "swap_default 'half'"),
    ("zero scale", _set("parts.0.scale", 0), "scale must be above 0 and at most 100"),
    ("opacity", _set("parts.0.opacity", 1.5), "opacity must be 0 to 1"),
    ("old at", _set("parts.0.at", [1, 2]), "no field at"),
    ("huge scale", _set("parts.0.scale", 101), "scale must be above 0 and at most 100"),
    ("text rotate", _set("parts.0.rotate", "left"), "rotate must be a number"),
    ("z", _set("parts.0.z", 0.5), "z must be a whole number"),
    ("draw_in kind", _set("parts.2.draw_in", 3), "draw_in must be a part id"),
    ("draw_in child", _set("parts.0.draw_in", "arm"), "draw_in names arm, which is not one of its"),
    ("pivot", _set("parts.0.pivot", [1]), r"pivot must be \[x, y\]"),
    ("broken art", _art("<rect"), "not well-formed SVG"),
    ("script", _art("<script>alert(1)</script>"), "holds a <script>"),
    ("handler", _art('<rect onload="go()"/>'), "event handler onload"),
    ("link", _art('<image href="https://example.com/a.png"/>'), "links outside the page"),
    ("style url", _art('<rect style="fill:url(http://x/y)"/>'), r"url\(\) outside the page"),
    ("style tag", _art("<style>rect{fill:url(a.svg)}</style>"), r"url\(\) outside the page"),
    ("track part", _set("tracks.0.part", "leg"), "part 'leg' is not a part"),
    ("prop", _set("tracks.0.prop", "skew"), "prop must be one of x, y, rotate"),
    ("swap prop", _set("tracks.0.prop", "swap"), "part arm has no swaps to key"),
    ("swap value", _set("tracks.1.keys.1.v", "half"), "must be one of open, shut"),
    ("number value", _set("tracks.0.keys.0.v", "left"), "must be a number"),
    ("falling times", _set("tracks.0.keys.1.t", 0), "key times must rise, got 0.0 then 0.0"),
    ("late key", _set("tracks.0.keys.2.t", 1.5), "after the end"),
    ("ease", _set("tracks.0.keys.1.ease", "bounce"), "ease must be one of linear"),
    ("hold", _set("tracks.0.keys.1.hold", "yes"), "hold must be true or false"),
    ("negative time", _set("tracks.0.keys.0.t", -0.1), "must not be negative"),
]


class TestRefusals:
    @pytest.mark.parametrize(
        ("change", "message"),
        [(change, message) for _, change, message in REFUSALS],
        ids=[name for name, _, _ in REFUSALS],
    )
    def test_a_bad_scene_names_the_fault(
        self, pendulum: dict[str, Any], change: Change, message: str
    ) -> None:
        change(pendulum)
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(pendulum)

    def test_opacity_stays_between_zero_and_one(self, pendulum: dict[str, Any]) -> None:
        pendulum["tracks"].append({"part": "post", "prop": "opacity", "keys": [{"t": 0, "v": 1.2}]})
        with pytest.raises(SceneError, match="opacity must be 0 to 1"):
            SceneReader().parse(pendulum)

    def test_a_part_has_one_track_per_property(self, pendulum: dict[str, Any]) -> None:
        pendulum["tracks"].append({"part": "arm", "prop": "rotate", "keys": [{"t": 0, "v": 0}]})
        with pytest.raises(SceneError, match="part arm has two rotate tracks"):
            SceneReader().parse(pendulum)

    def test_a_loop_needs_a_last_key_after_zero(self, pendulum: dict[str, Any]) -> None:
        pendulum["tracks"][0]["keys"] = [{"t": 0, "v": 1}]
        with pytest.raises(SceneError, match="looping track needs a last key after 0 s"):
            SceneReader().parse(pendulum)

    def test_art_may_point_inside_the_page(self, pendulum: dict[str, Any]) -> None:
        part(pendulum, "post")["art"] = (
            '<defs><linearGradient id="g"/></defs><rect fill="url(#g)"/><use href="#g"/>'
        )
        assert SceneReader().parse(pendulum).parts[0].art is not None


@pytest.fixture
def painted(tmp_path: Path, pendulum: dict[str, Any]) -> Callable[[str], Path]:
    """Writes the pendulum with `image` on its post, beside a 6x4 PNG named layers/sky.png."""
    (tmp_path / "layers").mkdir()
    Image.new("RGBA", (6, 4), (90, 140, 200, 255)).save(tmp_path / "layers" / "sky.png")

    def write(image: str) -> Path:
        part(pendulum, "post")["image"] = image
        scene = tmp_path / "scene.json"
        scene.write_text(json.dumps(pendulum), encoding="utf-8")
        return scene

    return write


class TestRasterParts:
    def test_a_picture_beside_the_scene_is_read_for_its_size_and_served_from_its_folder(
        self, painted: Callable[[str], Path]
    ) -> None:
        path = painted("layers/sky.png")

        scene = SceneReader().read(path)

        assert scene.parts[0].image == Raster("layers/sky.png", 6, 4)
        assert scene.mounts() == {SCENE_FILES_URL: path.parent}
        image = scene.page_params()["parts"][0]["image"]  # type: ignore[index]
        assert image == {"url": "/scene-files/layers/sky.png", "width": 6, "height": 4}

    def test_a_scene_without_pictures_mounts_nothing(self, pendulum: dict[str, Any]) -> None:
        scene = SceneReader().parse(pendulum)

        assert scene.mounts() == {}
        assert scene.page_params()["parts"][0]["image"] is None  # type: ignore[index]

    @pytest.mark.parametrize(
        ("image", "fault"),
        [
            ("../sky.png", "must stay inside the scene's folder"),
            ("/tmp/sky.png", "must stay inside the scene's folder"),
            ("layers\\sky.png", "must be a file name beside the scene"),
            ("layers/sky.gif", "must be one of .png, .jpg, .jpeg, .webp"),
            ("layers/rain.png", "is not a file"),
            ("notes.png", "cannot be read"),
        ],
    )
    def test_a_bad_picture_names_the_fault(
        self, painted: Callable[[str], Path], image: str, fault: str
    ) -> None:
        path = painted(image)
        (path.parent / "notes.png").write_text("not a picture", encoding="utf-8")

        with pytest.raises(SceneError, match=re.escape(fault)):
            SceneReader().read(path)

    def test_a_picture_in_another_format_is_refused(self, painted: Callable[[str], Path]) -> None:
        path = painted("layers/odd.png")
        Image.new("RGB", (4, 4)).save(path.parent / "layers" / "odd.png", format="BMP")

        with pytest.raises(SceneError, match="is BMP, not PNG, JPEG or WebP"):
            SceneReader().read(path)

    def test_a_scene_in_memory_has_no_folder_to_read_a_picture_from(
        self, pendulum: dict[str, Any]
    ) -> None:
        part(pendulum, "post")["image"] = "layers/sky.png"

        with pytest.raises(SceneError, match="needs the scene's folder"):
            SceneReader().parse(pendulum)
