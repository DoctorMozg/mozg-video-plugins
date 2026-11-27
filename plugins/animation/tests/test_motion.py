"""Motion graphics in a scene: paths a part follows, strokes drawn on, and their refusals."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit.render import SceneRenderer
from animkit.scene import SceneReader
from animkit.scene_model import SceneError

INK = (45, 49, 66)
PAPER = (244, 239, 230)
LINE = '<path d="M20 150 L300 150" stroke="#2d3142" stroke-width="8" fill="none"/>'
DOT = '<circle r="10" fill="#2d3142"/>'


@pytest.fixture
def graphic(pendulum: dict[str, Any]) -> dict[str, Any]:
    """A dot that runs along a path and a line drawn on, both over half a second on ones."""
    pendulum["duration_s"] = 0.5
    pendulum["stepping"] = "ones"
    pendulum["parts"] = [
        {"id": "dot", "position": [60, 60], "path": [[0, 0], [100, 30], [200, 0]], "art": DOT},
        {"id": "line", "art": LINE},
    ]
    rise = [{"t": 0, "v": 0}, {"t": 0.4, "v": 1, "ease": "linear"}]
    pendulum["tracks"] = [
        {"part": "dot", "prop": "along", "keys": rise},
        {"part": "line", "prop": "draw", "keys": rise},
    ]
    return pendulum


class TestPathsAndDraw:
    def test_the_page_gets_the_path_and_its_orientation(self, graphic: dict[str, Any]) -> None:
        graphic["parts"][0]["orient"] = True
        dot = SceneReader().parse(graphic).page_params()["parts"]
        assert isinstance(dot, list)
        assert (dot[0]["path"], dot[0]["orient"]) == ([[0, 0], [100, 30], [200, 0]], True)

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"path": [[0, 0]]}, "path must be a list of 2 to 64"),
            ({"path": [[0, 0], [0, 0]]}, "path repeats a point back to back"),
            ({"path": None, "orient": True}, "orient turns a part along its path, and it has none"),
            ({"path": None}, "part dot has no path to move along"),
        ],
        ids=["one point", "repeat", "orient", "no path"],
    )
    def test_a_bad_path_names_the_fault(
        self, graphic: dict[str, Any], change: dict[str, object], message: str
    ) -> None:
        graphic["parts"][0].update(change)
        if change.get("path", 0) is None:
            del graphic["parts"][0]["path"]
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(graphic)

    def test_draw_stays_a_share(self, graphic: dict[str, Any]) -> None:
        graphic["tracks"][1]["keys"] = [{"t": 0, "v": 1.5}]
        with pytest.raises(SceneError, match=r"draw must be 0 to 1, got 1\.5"):
            SceneReader().parse(graphic)

    @pytest.mark.parametrize(
        ("action", "message"),
        [
            ({"part": "line", "prop": "along"}, "part line has no path to move along"),
            ({"part": "line", "prop": "draw", "to": 2}, "line.draw that an action keys at 0.4 s"),
        ],
        ids=["no path", "past one"],
    )
    def test_an_action_on_a_path_or_a_stroke_is_held_to_the_same_rules(
        self, graphic: dict[str, Any], action: dict[str, object], message: str
    ) -> None:
        graphic["tracks"] = []
        graphic["actions"] = [{"do": "move", "from": 0, "to": 1, "start": 0, "end": 0.4, **action}]
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(graphic)


SQUARE = "M140,70 L180,70 L180,110 L140,110 Z"
BAR = "M60,85 L260,85 L260,95 L60,95 Z"


@pytest.fixture
def morphing(graphic: dict[str, Any]) -> dict[str, Any]:
    """A square that morphs into a long bar over the first 0.4 s."""
    graphic["parts"] = [{"id": "blob", "morph": {"shapes": [SQUARE, BAR], "fill": "#2d3142"}}]
    graphic["tracks"] = [
        {"part": "blob", "prop": "shape", "keys": [{"t": 0, "v": 0}, {"t": 0.4, "v": 1}]}
    ]
    return graphic


class TestMorph:
    def test_the_page_gets_the_shapes_and_their_paint(self, morphing: dict[str, Any]) -> None:
        parts = SceneReader().parse(morphing).page_params()["parts"]
        assert isinstance(parts, list)
        assert parts[0]["morph"] == {
            "shapes": [SQUARE, BAR], "fill": "#2d3142", "stroke": None, "stroke_width": 2.0
        }  # fmt: skip

    @pytest.mark.parametrize(
        ("morph", "message"),
        [
            ({"shapes": [SQUARE], "fill": "#000"}, "morph.shapes must be 2 to 16"),
            (
                {"shapes": [SQUARE, "L0,0"], "fill": "#000"},
                r"morph.shapes\[1\] must be SVG path data",
            ),
            ({"shapes": [SQUARE, "M0,0 url(x)"], "fill": "#000"}, "must be SVG path data"),
            ({"shapes": [SQUARE, BAR]}, "morph needs a fill, a stroke or both"),
            (
                {"shapes": [SQUARE, BAR], "stroke": "red", "stroke_width": -1},
                "must not be negative",
            ),
        ],
        ids=["one shape", "no move", "not path data", "unpainted", "width"],
    )
    def test_a_bad_morph_names_the_fault(
        self, morphing: dict[str, Any], morph: dict[str, object], message: str
    ) -> None:
        morphing["parts"][0]["morph"] = morph
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(morphing)

    def test_the_shape_number_stays_within_the_shapes(self, morphing: dict[str, Any]) -> None:
        morphing["tracks"][0]["keys"] = [{"t": 0, "v": 2}]
        with pytest.raises(SceneError, match="shape counts the morph shapes from 0 to 1, got 2"):
            SceneReader().parse(morphing)

    def test_a_part_without_shapes_has_no_shape_to_key(self, morphing: dict[str, Any]) -> None:
        morphing["parts"].append({"id": "plain", "art": DOT})
        morphing["tracks"][0]["part"] = "plain"
        with pytest.raises(SceneError, match="part plain has no morph shapes"):
            SceneReader().parse(morphing)


@pytest.fixture
def typed(graphic: dict[str, Any]) -> dict[str, Any]:
    """A word that rises in letter by letter over the first 0.4 s."""
    text = {"content": "MOTION", "size": 60, "weight": 700, "by": "letter"}
    graphic["parts"] = [{"id": "word", "position": [40, 110], "text": text}]
    graphic["tracks"] = [
        {"part": "word", "prop": "reveal", "keys": [{"t": 0, "v": 0}, {"t": 0.4, "v": 1}]}
    ]
    return graphic


class TestKineticType:
    def test_the_page_gets_the_text_with_every_default(self, typed: dict[str, Any]) -> None:
        parts = SceneReader().parse(typed).page_params()["parts"]
        assert isinstance(parts, list)
        assert parts[0]["text"] == {
            "content": "MOTION", "size": 60.0, "weight": 700, "fill": "#2d3142",
            "family": "sans-serif", "anchor": "start", "by": "letter", "mode": "rise", "span": 3.0,
        }  # fmt: skip

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"content": ""}, "content must be 1 to 400 characters"),
            ({"content": "two\nlines"}, "content is one line"),
            ({"size": 2}, "size must be 4 to 400 pixels"),
            ({"weight": 450}, "weight must be one of 300 to 900"),
            ({"family": "Comic Sans"}, "family must be one of sans-serif, serif, monospace"),
            ({"mode": "spin"}, "mode must be one of rise, fade, type"),
            ({"span": 0}, "span must be 1 to 20 units"),
        ],
        ids=["empty", "two lines", "tiny", "weight", "family", "mode", "span"],
    )
    def test_a_bad_text_names_the_fault(
        self, typed: dict[str, Any], change: dict[str, object], message: str
    ) -> None:
        typed["parts"][0]["text"].update(change)
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(typed)

    def test_a_part_without_text_has_nothing_to_reveal(self, typed: dict[str, Any]) -> None:
        del typed["parts"][0]["text"]
        with pytest.raises(SceneError, match="part word has no text to reveal"):
            SceneReader().parse(typed)


def pixel(path: Path, frame: int, x: int, y: int) -> tuple[int, int, int]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{frame})",
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, timeout=60,
    ).stdout  # fmt: skip
    offset = (y * 320 + x) * 3
    return raw[offset], raw[offset + 1], raw[offset + 2]


def close(found: tuple[int, int, int], wanted: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= 12 for a, b in zip(found, wanted, strict=True))


@requires_tools
def test_the_dot_runs_the_path_while_the_line_draws_on(
    graphic: dict[str, Any], tmp_path: Path
) -> None:
    take = tmp_path / "graphic.mp4"
    SceneRenderer().render(SceneReader().parse(graphic), take)
    assert close(pixel(take, 0, 60, 60), INK)
    assert close(pixel(take, 0, 160, 150), PAPER)
    # Half way the dot is on the middle point and the line is drawn to its middle.
    assert close(pixel(take, 5, 160, 90), INK)
    assert close(pixel(take, 5, 120, 150), INK)
    assert close(pixel(take, 5, 220, 150), PAPER)
    assert close(pixel(take, 11, 260, 60), INK)
    assert close(pixel(take, 11, 290, 150), INK)


def test_the_vendored_flubber_matches_its_record() -> None:
    vendor = Path(__file__).resolve().parents[1] / "data" / "vendor"
    record = json.loads((vendor / "flubber.json").read_text(encoding="utf-8"))
    found = {
        name: hashlib.sha256((vendor / "flubber" / name).read_bytes()).hexdigest()
        for name in record["files"]
    }
    assert (record["version"], found) == ("0.4.2", record["files"])


@requires_tools
def test_the_square_becomes_the_bar(morphing: dict[str, Any], tmp_path: Path) -> None:
    take = tmp_path / "morph.mp4"
    SceneRenderer().render(SceneReader().parse(morphing), take)
    assert close(pixel(take, 0, 145, 75), INK)
    assert close(pixel(take, 0, 70, 90), PAPER)
    assert close(pixel(take, 11, 145, 75), PAPER)
    assert close(pixel(take, 11, 70, 90), INK)


def ink_share(path: Path, frame: int) -> float:
    """The share of dark pixels in the box the word is set in."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", f"select=eq(n\\,{frame}),crop=260:80:30:50", "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True, check=True, timeout=60,
    ).stdout  # fmt: skip
    return sum(1 for value in raw if value < 120) / len(raw)


@requires_tools
def test_the_word_rises_in_from_nothing(typed: dict[str, Any], tmp_path: Path) -> None:
    take = tmp_path / "type.mp4"
    SceneRenderer().render(SceneReader().parse(typed), take)
    shares = [ink_share(take, frame) for frame in (0, 4, 11)]
    assert shares[0] == 0
    assert 0 < shares[1] < shares[2]
    assert shares[2] > 0.1
