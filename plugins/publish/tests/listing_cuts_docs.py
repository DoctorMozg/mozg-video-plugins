"""Delivered cuts for the listing tests: bound manifests of a given shape and tiny real videos."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import Json, edited
from fixtures_package import SuiteExample

WriteBound = Callable[..., Path]
MakeVideo = Callable[..., Path]

SCENES_OF_THREE: Json = {
    "shots[0].scene_id": "sc1",
    "shots[1].scene_id": "sc1",
    "shots[2].scene_id": "sc2",
    "shots[3].scene_id": "sc3",
}


@pytest.fixture
def write_bound(suite_example: SuiteExample, tmp_path: Path) -> WriteBound:
    """Writes the bound manifest example under a name, edited by paths as `edited` takes them."""

    def write(name: str = "bound.json", edits: Mapping[str, object] | None = None) -> Path:
        document = edited(suite_example("assembly-manifest", "generated-short"), edits or {})
        path = tmp_path / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return write


@pytest.fixture
def make_video(tmp_path: Path) -> MakeVideo:
    """A real video of `seconds` at a size, made by ffmpeg from a flat colour."""

    def make(name: str, width: int, height: int, seconds: float = 1.0) -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        spec = f"color=c=gray:size={width}x{height}:rate=24:duration={seconds:g}"
        command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", spec]
        subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60)
        return path

    return make
