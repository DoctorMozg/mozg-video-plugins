"""Scenes rendered to takes: the encoding, refusals before Chrome starts, and real frames."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from anim_rig import FIXTURES, requires_tools
from animkit import app
from animkit.errors import GraphicsError
from animkit.graphics import GraphicsRenderer
from animkit.render import STAGE_PAGE, SceneRenderer
from animkit.scene import SceneReader
from PIL import Image

ORANGE = (239, 131, 84)
INK = (45, 49, 66)
PAPER = (244, 239, 230)


def probe(path: Path) -> dict[str, Any]:
    reply = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt,nb_frames",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=30,
    )  # fmt: skip
    stream: dict[str, Any] = json.loads(reply.stdout)["streams"][0]
    return stream


def frame_hashes(path: Path) -> list[str]:
    reply = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "framemd5", "-"],
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    return [
        line.rsplit(",", 1)[-1].strip() for line in reply.stdout.splitlines() if line[:1] != "#"
    ]


def frame_rgb(path: Path, frame: int) -> bytes:
    """One frame of a 320-wide take as RGB bytes, row by row."""
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{frame})",
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, timeout=60,
    ).stdout  # fmt: skip


def pixel(path: Path, frame: int, x: int, y: int) -> tuple[int, int, int]:
    raw = frame_rgb(path, frame)
    offset = (y * 320 + x) * 3
    return raw[offset], raw[offset + 1], raw[offset + 2]


def close(found: tuple[int, int, int], wanted: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= 12 for a, b in zip(found, wanted, strict=True))


class TestJob:
    def test_the_job_carries_the_checked_scene_to_the_stage(self, pendulum: dict[str, Any]) -> None:
        scene = SceneReader().parse(pendulum)
        job = SceneRenderer().job(scene)
        assert (job.page, job.size, job.encoding, job.duration_s) == (
            STAGE_PAGE,
            (320, 180),
            "h264",
            1.0,
        )
        assert job.params == {"scene": scene.page_params()}

    @pytest.mark.parametrize(("background", "wrong"), [("#ffffff", "take.mov"), (None, "take.mp4")])
    def test_a_suffix_that_does_not_match_the_encoding_is_refused(
        self, pendulum: dict[str, Any], tmp_path: Path, background: str | None, wrong: str
    ) -> None:
        pendulum["background"] = background
        renderer = SceneRenderer(GraphicsRenderer(chrome="/no/chrome", ffmpeg="/bin/true"))
        with pytest.raises(GraphicsError, match="must be a"):
            renderer.render(SceneReader().parse(pendulum), tmp_path / wrong)
        assert not (tmp_path / wrong).exists()


class TestCommandLine:
    def test_scene_check_says_how_the_scene_renders(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        scene = FIXTURES / "pendulum.json"
        assert app.main(["scene", "check", str(scene)], out, err) == 0
        assert out.getvalue() == (
            f"{scene}: 320x180 at 24 fps, 1 s, 24 frame(s), "
            "3 part(s), 2 track(s); renders as h264\n"
        )

    def test_scene_check_refuses_a_duration_that_does_not_make_a_frame(
        self, pendulum: dict[str, Any], tmp_path: Path
    ) -> None:
        scene = tmp_path / "short.json"
        scene.write_text(json.dumps({**pendulum, "duration_s": 0.01, "tracks": []}))
        out, err = io.StringIO(), io.StringIO()

        assert app.main(["scene", "check", str(scene)], out, err) == 1
        assert "0 frames" in err.getvalue()

    def test_a_bad_scene_is_one_message_and_exit_one(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.json"
        bad.write_text('{"scene_version": 9}', encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        assert app.main(["scene", "check", str(bad)], out, err) == 1
        assert err.getvalue() == "animkit: scene_version must be 2, got 9\n"


@requires_tools
class TestRealRender:
    @pytest.fixture(scope="class")
    def take(self, tmp_path_factory: pytest.TempPathFactory) -> Path:
        out = tmp_path_factory.mktemp("take") / "pendulum.mp4"
        SceneRenderer().render(SceneReader().read(FIXTURES / "pendulum.json"), out)
        return out

    def test_an_opaque_scene_is_an_h264_take_with_every_frame(self, take: Path) -> None:
        assert probe(take) == {"codec_name": "h264", "pix_fmt": "yuv420p", "nb_frames": "24"}

    def test_the_pivots_place_the_bob_and_the_swap_changes_it(self, take: Path) -> None:
        assert close(pixel(take, 0, 231, 120), ORANGE)
        assert close(pixel(take, 0, 89, 120), PAPER)
        assert close(pixel(take, 12, 89, 120), INK)
        assert close(pixel(take, 12, 231, 120), PAPER)

    def test_on_twos_each_drawing_shows_for_two_frames(
        self, pendulum: dict[str, Any], tmp_path: Path
    ) -> None:
        # ProRes codes each frame alone, so equal drawings hash equal; H.264 frames would not.
        pendulum["background"] = None
        out = tmp_path / "twos.mov"
        SceneRenderer().render(SceneReader().parse(pendulum), out)
        hashes = frame_hashes(out)
        assert hashes[2] == hashes[3]
        assert hashes[3] != hashes[4]

    def test_a_second_render_draws_the_same_frames(self, take: Path, tmp_path: Path) -> None:
        again = tmp_path / "again.mp4"
        SceneRenderer().render(SceneReader().read(FIXTURES / "pendulum.json"), again)
        assert frame_hashes(again) == frame_hashes(take)

    def test_a_scene_without_background_keeps_its_alpha(
        self, pendulum: dict[str, Any], tmp_path: Path
    ) -> None:
        pendulum["background"] = None
        pendulum["duration_s"] = 0.25
        pendulum["tracks"][0]["loop"] = False
        pendulum["tracks"][0]["keys"] = [{"t": 0, "v": 0}]
        pendulum["tracks"][1]["keys"] = [{"t": 0, "v": "open"}]
        out = tmp_path / "clear.mov"
        SceneRenderer().render(SceneReader().parse(pendulum), out)
        assert probe(out) == {"codec_name": "prores", "pix_fmt": "yuva444p12le", "nb_frames": "6"}


@requires_tools
class TestPaintedLayers:
    def test_a_picture_part_is_drawn_at_its_place_and_moves_with_the_camera(
        self, tmp_path: Path
    ) -> None:
        Image.new("RGBA", (40, 30), (*ORANGE, 255)).save(tmp_path / "card.png")
        scene = {
            "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 0.5,
            "background": "#f4efe6",
            "parts": [{"id": "card", "image": "card.png", "position": [100, 50], "depth": 1}],
            "tracks": [{"part": "camera", "prop": "x",
                        "keys": [{"t": 0, "v": 0}, {"t": 0.5, "v": 80, "ease": "linear"}]}],
        }  # fmt: skip
        (tmp_path / "scene.json").write_text(json.dumps(scene), encoding="utf-8")
        out = tmp_path / "card.mp4"

        SceneRenderer().render(SceneReader().read(tmp_path / "scene.json"), out)

        assert close(pixel(out, 0, 120, 65), ORANGE)
        assert close(pixel(out, 0, 95, 65), PAPER)
        # The camera pans right, so a layer at the focal plane slides left by the same amount.
        assert close(pixel(out, 11, 120, 65), PAPER)
        assert close(pixel(out, 11, 50, 65), ORANGE)


WALL = (100, 120, 160)
HAZE = (220, 230, 240)


def mean_rgb(raw: bytes) -> tuple[int, int, int]:
    count = len(raw) // 3
    return tuple(round(sum(raw[c::3]) / count) for c in range(3))  # type: ignore[return-value]


@pytest.fixture
def still_layers() -> dict[str, Any]:
    """A still two-layer scene: a wall filling the frame at depth 3, an orange disc at depth 1."""
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 0.5,
        "background": "#000000",
        "parts": [
            {"id": "wall", "depth": 3, "art": "<rect width='320' height='180' fill='#6478a0'/>"},
            {"id": "disc", "depth": 1, "art": "<circle cx='160' cy='90' r='30' fill='#ef8354'/>"},
        ],
    }  # fmt: skip


@requires_tools
class TestEffects:
    def test_haze_mixes_a_far_layer_toward_its_colour_and_leaves_the_focal_plane(
        self, still_layers: dict[str, Any], tmp_path: Path
    ) -> None:
        still_layers["effects"] = {"haze": {"color": "#dce6f0", "amount": 0.6}}
        out = tmp_path / "haze.mp4"
        SceneRenderer().render(SceneReader().parse(still_layers), out)
        # At depth 3 the share is 0.6 * (1 - 1/3) = 0.4 of the way to the haze colour.
        hazed = tuple(round(w + 0.4 * (h - w)) for w, h in zip(WALL, HAZE, strict=True))
        assert close(pixel(out, 0, 20, 20), hazed)  # type: ignore[arg-type]
        assert close(pixel(out, 0, 160, 90), ORANGE)

    def test_grain_changes_every_frame_and_keeps_the_tone(
        self, still_layers: dict[str, Any], tmp_path: Path
    ) -> None:
        still_layers["effects"] = {"grain": {"amount": 0.15, "seed": 2}}
        out = tmp_path / "grain.mp4"
        SceneRenderer().render(SceneReader().parse(still_layers), out)
        hashes = frame_hashes(out)
        assert len(set(hashes)) == len(hashes)
        assert close(mean_rgb(frame_rgb(out, 3)[: 320 * 40 * 3]), WALL)

    def test_a_shake_moves_the_picture_without_showing_its_edge_and_repeats(
        self, still_layers: dict[str, Any], tmp_path: Path
    ) -> None:
        still_layers["tracks"] = [{"part": "camera", "prop": "shake", "keys": [{"t": 0, "v": 12}]}]
        scene = SceneReader().parse(still_layers)
        first, second = tmp_path / "a.mp4", tmp_path / "b.mp4"
        SceneRenderer().render(scene, first)
        SceneRenderer().render(scene, second)

        assert frame_hashes(first) == frame_hashes(second)
        assert len(set(frame_hashes(first))) > 1
        for frame in range(12):
            raw = frame_rgb(first, frame)
            for x, y in ((0, 0), (319, 0), (0, 179), (319, 179)):
                at = (y * 320 + x) * 3
                assert close((raw[at], raw[at + 1], raw[at + 2]), WALL), (frame, x, y)


@requires_tools
def test_a_part_without_art_carries_its_children(pendulum: dict[str, Any], tmp_path: Path) -> None:
    pendulum["duration_s"] = 0.25
    pendulum["tracks"] = []
    pendulum["parts"] = [
        {"id": "node", "position": [100, 90]},
        {"id": "dot", "parent": "node", "position": [60, 0], "pivot": [0, 0],
         "art": '<circle r="12" fill="#ef8354"/>'},
    ]  # fmt: skip
    scene = SceneReader().parse(pendulum)
    out = tmp_path / "group.mp4"
    SceneRenderer().render(scene, out)
    assert close(pixel(out, 0, 160, 90), ORANGE)
    assert close(pixel(out, 0, 100, 90), PAPER)
