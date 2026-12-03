"""An animkit ProRes 4444 take stays transparent in the ffkit graphics layer."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from .reading import sha256_of
from .suite import requires_programs
from .test_takes_film import CHROME_NAMES
from .workshop import MakeWorkshop

pytestmark = [
    requires_programs,
    pytest.mark.skipif(
        not any(shutil.which(name) for name in CHROME_NAMES), reason="the animation needs Chrome"
    ),
]

WIDTH, HEIGHT = 72, 128
FRAME_BYTES = WIDTH * HEIGHT * 3
FRAME_COUNT = 12
OVERLAY_FRAMES = range(3, 6)
INSIDE = (36, 64)
OUTSIDE = (6, 12)


def rgb_frames(path: Path) -> list[bytes]:
    raw = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout  # fmt: skip
    assert len(raw) == FRAME_COUNT * FRAME_BYTES
    return [raw[offset : offset + FRAME_BYTES] for offset in range(0, len(raw), FRAME_BYTES)]


def pixel(frame: bytes, point: tuple[int, int]) -> bytes:
    x, y = point
    first = (y * WIDTH + x) * 3
    return frame[first : first + 3]


def test_an_animation_overlay_leaves_the_base_visible_and_ends_on_its_last_frame(
    make_workshop: MakeWorkshop, tmp_path: Path
) -> None:
    workshop = make_workshop("animation-alpha")
    scene = workshop.save({
        "scene_version": 2,
        "size": [WIDTH, HEIGHT],
        "fps": 24,
        "duration_s": 0.125,
        "parts": [{
            "id": "badge",
            "position": [22, 48],
            "art": '<rect width="28" height="32" fill="#fa3510"/>',
        }],
    }, "badge.scene.json")  # fmt: skip
    take = scene.with_name("badge.mov")
    workshop.suite.animkit("render", scene, "--out", take).succeeded()
    pix_fmt = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt",
         "-of", "csv=p=0", str(take)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout  # fmt: skip
    assert pix_fmt.startswith("yuva444p")

    base = scene.with_name("base.mp4")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
         f"color=c=0x3264bd:s={WIDTH}x{HEIGHT}:r=24", "-frames:v", str(FRAME_COUNT),
         "-c:v", "libx264", str(base)],
        capture_output=True,
        check=True,
        timeout=60,
    )  # fmt: skip
    manifest = workshop.save({
        "contract_version": "1.8.0",
        "manifest_id": "badge",
        "project": {"width": WIDTH, "height": HEIGHT, "timeline_fps": 24},
        "shots": [{
            "shot_id": "base", "scene_id": "base", "order": 1, "origin": "generated",
            "status": "ok", "planned_s": 0.5, "file": base.name, "sha256": sha256_of(base),
        }],
    }, "bound.json")  # fmt: skip
    graphics = workshop.save({
        "overlays": [{"file": take.name, "start": 0.125, "duration": 0.125}],
    }, "graphics.json")  # fmt: skip

    baseline, composed = tmp_path / "baseline", tmp_path / "composed"
    workshop.suite.ffkit("render", manifest, "--out", baseline).succeeded()
    workshop.suite.ffkit("render", manifest, "--out", composed, "--graphics", graphics).succeeded()
    old = rgb_frames(baseline / "bound_master.mov")
    new = rgb_frames(composed / "bound_master.mov")
    for index, (before, after) in enumerate(zip(old, new, strict=True)):
        assert pixel(after, OUTSIDE) == pixel(before, OUTSIDE), index
        if index in OVERLAY_FRAMES:
            red, green, blue = pixel(after, INSIDE)
            assert red > 210, (index, red)
            assert green < 80, (index, green)
            assert blue < 60, (index, blue)
        else:
            assert after == before, index
