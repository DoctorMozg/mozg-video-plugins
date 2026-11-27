"""Importing layered SVG art: groups to parts, the hierarchy, swaps, pivots and refusals."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from anim_rig import FIXTURES
from animkit import app
from animkit.errors import AnimError
from animkit.importer import ImportOptions, SvgImporter
from animkit.rig import RigChecker, markup_box
from animkit.scene import SceneReader

SQUARE = '<g id="{}"><rect width="2" height="2"/></g>'


@pytest.fixture
def lamp() -> dict[str, Any]:
    return SvgImporter().scene(FIXTURES / "lamp.svg", ImportOptions())


def by_id(scene: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {part["id"]: part for part in scene["parts"]}


class TestSvgImport:
    def test_named_groups_become_parts_in_their_hierarchy(self, lamp: dict[str, Any]) -> None:
        parts = by_id(lamp)
        assert list(parts) == ["base", "lamp_base", "arm", "head", "eyes"]
        assert [parts[name]["parent"] for name in parts] == [None, None, "lamp_base", "arm", "head"]
        assert lamp["size"] == [320, 180]

    def test_loose_shapes_and_the_gradients_go_to_the_base_part(self, lamp: dict[str, Any]) -> None:
        base = by_id(lamp)["base"]["art"]
        assert base.startswith("<defs><linearGradient")
        assert '<rect id="floor"' in base

    def test_pivots_come_from_the_attribute_the_marker_or_the_centre(
        self, lamp: dict[str, Any]
    ) -> None:
        parts = by_id(lamp)
        assert parts["lamp_base"]["pivot"] == [160, 160]
        assert parts["arm"]["pivot"] == [160, 150]
        assert parts["head"]["pivot"] == [160, 92]
        assert parts["eyes"]["pivot"] == [160, 82]
        assert "arm-pivot" not in parts["arm"]["art"]
        assert all(part["position"] == part["pivot"] for part in parts.values())

    def test_a_swaps_group_gives_its_part_named_drawings(self, lamp: dict[str, Any]) -> None:
        eyes = by_id(lamp)["eyes"]
        assert list(eyes["swaps"]) == ["open", "closed"]
        assert "art" not in eyes

    def test_editor_attributes_and_namespaces_are_dropped(self, lamp: dict[str, Any]) -> None:
        markup = json.dumps(lamp)
        assert "inkscape" not in markup
        assert "xmlns" not in markup

    def test_the_scene_reads_and_the_rig_is_sound(self, lamp: dict[str, Any]) -> None:
        scene = SceneReader().parse(lamp)
        assert scene.encoding == "prores4444"
        assert [f.line() for f in RigChecker().findings(scene)] == []

    @pytest.mark.parametrize(
        ("svg", "message"),
        [
            (
                '<g id="a" transform="rotate(5)"><rect width="2" height="2"/></g>',
                "group a carries a transform",
            ),
            (
                f"{SQUARE.format('a')}{SQUARE.format('A')}",
                "names more than one group a",
            ),
            (
                '<g id="a" data-pivot="3"><rect width="2" height="2"/></g>',
                "data-pivot must be two numbers",
            ),
            ("", "has no shapes to make parts of"),
        ],
        ids=["transform", "doubled", "pivot", "empty"],
    )
    def test_art_that_cannot_be_rigged_is_refused(
        self, tmp_path: Path, svg: str, message: str
    ) -> None:
        source = tmp_path / "art.svg"
        source.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{svg}</svg>'
        )
        with pytest.raises(AnimError, match=message):
            SvgImporter().scene(source, ImportOptions())


# A body 0 to 100 wide, a good right leg at x 60 to 80 and a left leg the model drew wrong.
LEGS_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 160">'
    '<g id="body"><rect x="0" y="0" width="100" height="110"/>'
    '<g id="leg_r" data-pivot="70,100"><path d="M60 100 L80 100 L80 150 L60 150 Z"/></g>'
    '<g id="leg_l"><rect x="120" y="10" width="70" height="140"/></g></g></svg>'
)


class TestMirror:
    @pytest.fixture
    def legs(self, tmp_path: Path) -> Path:
        source = tmp_path / "legs.svg"
        source.write_text(LEGS_SVG, encoding="utf-8")
        return source

    def mirrored(self, legs: Path, *pairs: tuple[str, str]) -> dict[str, dict[str, Any]]:
        return by_id(SvgImporter().scene(legs, ImportOptions(mirrors=pairs)))

    def test_the_target_is_the_source_flipped_about_its_parents_middle(self, legs: Path) -> None:
        parts = self.mirrored(legs, ("leg_l", "leg_r"))
        left = parts["leg_l"]
        assert markup_box(left["art"]) == (20, 100, 40, 150)
        assert left["pivot"] == left["position"] == [30, 100]
        assert left["parent"] == "body"
        assert "120" not in left["art"]

    def test_the_mirrored_rig_reads_and_checks_clean(self, legs: Path) -> None:
        scene = SvgImporter().scene(legs, ImportOptions(mirrors=(("leg_l", "leg_r"),)))
        assert [f.line() for f in RigChecker().findings(SceneReader().parse(scene))] == []

    def test_a_target_the_art_lacks_is_added_after_its_source(self, legs: Path) -> None:
        parts = self.mirrored(legs, ("leg_x", "leg_r"))
        assert list(parts) == ["body", "leg_r", "leg_x", "leg_l"]
        assert parts["leg_x"]["parent"] == "body"

    @pytest.mark.parametrize(
        ("pair", "message"),
        [(("leg_l", "tail"), "there is no part tail"), (("leg_r", "leg_r"), "cannot mirror")],
    )
    def test_a_mirror_needs_another_part_to_copy(
        self, legs: Path, pair: tuple[str, str], message: str
    ) -> None:
        with pytest.raises(AnimError, match=message):
            self.mirrored(legs, pair)

    def test_a_rest_turns_a_part_and_names_only_real_parts(self, legs: Path) -> None:
        rested = by_id(SvgImporter().scene(legs, ImportOptions(rests=(("leg_r", -30.0),))))
        assert rested["leg_r"]["rotate"] == -30.0
        assert "rotate" not in rested["leg_l"]
        with pytest.raises(AnimError, match="--rest tail=10: there is no part tail"):
            SvgImporter().scene(legs, ImportOptions(rests=(("tail", 10.0),)))

    def test_the_command_takes_target_equals_source(self, legs: Path, tmp_path: Path) -> None:
        out = tmp_path / "legs.json"
        argv = ["import", str(legs), "--out", str(out), "--mirror", "leg_l=leg_r"]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK
        assert by_id(json.loads(out.read_text()))["leg_l"]["pivot"] == [30, 100]
        err = io.StringIO()
        bad = ["import", str(legs), "--out", str(tmp_path / "b.json"), "--mirror", "leg_l"]
        assert app.main(bad, io.StringIO(), err) == app.EXIT_FAILED
        assert "--mirror takes TARGET=SOURCE" in err.getvalue()
        err = io.StringIO()
        bad = ["import", str(legs), "--out", str(tmp_path / "c.json"), "--rest", "leg_r=down"]
        assert app.main(bad, io.StringIO(), err) == app.EXIT_FAILED
        assert "--rest leg_r=down: the turn is degrees" in err.getvalue()


class TestCommand:
    def test_the_scene_is_written_once_and_never_over(self, tmp_path: Path) -> None:
        out = tmp_path / "lamp.json"
        argv = ["import", str(FIXTURES / "lamp.svg"), "--out", str(out), "--background", "#f4efe6"]
        printed = io.StringIO()
        assert app.main(argv, printed, io.StringIO()) == app.EXIT_OK
        assert json.loads(out.read_text())["background"] == "#f4efe6"
        assert "5 part(s)" in printed.getvalue()
        err = io.StringIO()
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "never overwrites" in err.getvalue()
