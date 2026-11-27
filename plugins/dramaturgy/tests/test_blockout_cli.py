"""`dramakit blockout`: which place is drawn, where the files go, and what doctor says."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
from dramakit.blockout_cli import Drawer, Prober, blockout_command
from dramakit.blockout_render import BlockoutUnavailable
from dramakit.blockout_scene import Scene
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE, CommandLine


class Recorder:
    """Stands in for the browser: keeps the scene and folder, and names one file per view."""

    def __init__(self) -> None:
        self.drawn: list[tuple[Scene, Path]] = []

    def __call__(self, scene: Scene, folder: Path) -> list[Path]:
        self.drawn.append((scene, folder))
        return [folder / view.file_name for view in scene.views]


def run(
    *argv: str, draw: Drawer | None = None, probe: Prober | None = None
) -> tuple[int, str, str]:
    command = blockout_command(draw or Recorder(), probe or (lambda: "SwiftShader"))
    out, err = io.StringIO(), io.StringIO()
    status = CommandLine("dramakit", (command,)).run(["blockout", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


@pytest.fixture
def package(examples_dir: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "film" / "package.json"
    copy.parent.mkdir()
    shutil.copy(examples_dir / "harbour-morning.json", copy)
    return copy


def without_floor_plan(package: Path) -> Path:
    document = json.loads(package.read_text(encoding="utf-8"))
    del document["locations"][0]["floor_plan"]
    package.write_text(json.dumps(document), encoding="utf-8")
    return package


class TestRender:
    def test_the_place_is_drawn_beside_the_package_at_the_film_frame(self, package: Path) -> None:
        recorder = Recorder()

        status, out, _ = run("render", str(package), "--place", "harbour", draw=recorder)

        [(scene, folder)] = recorder.drawn
        assert status == EXIT_OK
        assert folder == package.parent / "blockouts" / "harbour"
        assert [view.id for view in scene.views] == ["iso", "pier-west", "from-south"]
        assert (scene.views[1].width, scene.views[1].height) == (720, 1280)
        assert out.splitlines() == [str(folder / f"{v.id}.png") for v in scene.views]

    def test_out_names_the_folder_and_json_lists_the_files(
        self, package: Path, tmp_path: Path
    ) -> None:
        status, out, _ = run(
            "render", str(package), "--place", "harbour", "--out", str(tmp_path / "x"), "--json"
        )

        assert status == EXIT_OK
        shown = json.loads(out)
        assert shown["place"] == "harbour"
        assert shown["files"][0] == str(tmp_path / "x" / "iso.png")

    def test_an_unknown_place_is_refused_with_the_places_there_are(self, package: Path) -> None:
        recorder = Recorder()

        status, _, err = run("render", str(package), "--place", "kitchen", draw=recorder)

        assert status != EXIT_OK
        assert "no location 'kitchen'; it has harbour" in err
        assert recorder.drawn == []

    def test_a_place_without_a_floor_plan_is_refused(self, package: Path) -> None:
        status, _, err = run("render", str(without_floor_plan(package)), "--place", "harbour")

        assert status != EXIT_OK
        assert "location harbour has no floor_plan" in err

    def test_the_place_is_required(self, package: Path) -> None:
        with pytest.raises(SystemExit) as stopped:
            run("render", str(package))

        assert stopped.value.code == EXIT_USAGE


class TestDoctor:
    def test_a_browser_with_webgl_is_ready(self) -> None:
        status, out, _ = run("doctor", probe=lambda: "ANGLE (SwiftShader)")

        assert (status, out) == (EXIT_OK, "blockouts: ready, WebGL by ANGLE (SwiftShader)\n")

    def test_a_missing_browser_is_reported_with_its_install_command(self) -> None:
        def missing() -> str | None:
            raise BlockoutUnavailable("install it with `python3 -m playwright install`")

        status, out, _ = run("doctor", probe=missing)

        assert status == EXIT_FAILED
        assert out.startswith("blockouts: unavailable: install it with")

    def test_a_browser_without_webgl_is_not_ready(self) -> None:
        status, out, _ = run("doctor", probe=lambda: None)

        assert status == EXIT_FAILED
        assert "without WebGL 2" in out
