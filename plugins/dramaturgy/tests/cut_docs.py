"""Bound cuts built in a test, and short clips that ffmpeg makes from its own test sources."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path

from dramakit.cut_manifest import BoundCut, BoundShot, Window

DEFAULT_SHOT = BoundShot(
    shot_id="s01",
    scene_id="sc1",
    order=1,
    origin="generated",
    status="ok",
    planned_s=2.0,
    file=Path("s01.mp4"),
    window=Window(0.0, 2.0),
    key=None,
    song_sync=False,
    insert_over=None,
    at_s=None,
    skipped=False,
    speech=(),
)


def shot(shot_id: str, order: int, **changes: object) -> BoundShot:
    """A placed shot of 2 s whose file is named after it; `changes` replace its fields."""
    made = replace(DEFAULT_SHOT, shot_id=shot_id, order=order, file=Path(f"{shot_id}.mp4"))
    return replace(made, **changes)  # type: ignore[arg-type]


def cut(*shots: BoundShot, width: int = 1280, height: int = 720, fps: float = 24) -> BoundCut:
    return BoundCut(
        manifest_id="test-bound",
        contract_version="1.2.0",
        path=Path("bound.json"),
        package_id="test",
        fps=fps,
        width=width,
        height=height,
        shots=tuple(sorted(shots, key=lambda each: each.order)),
    )


def lavfi_clip(path: Path, source: str = "testsrc2", seconds: float = 1.0) -> Path:
    """A clip of `seconds` from an ffmpeg test source such as `testsrc2` or `color=c=gray`."""
    joint = ":" if "=" in source else "="
    spec = f"{source}{joint}size=320x240:rate=24:duration={seconds:g}"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", spec]
    subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60)
    return path
