"""The blockout page is drawn from pinned three.js, and Chromium hides a box behind another."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.blockout_render import DATA, BlockoutBrowser, vendored_files
from dramakit.blockout_scene import build_scene
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.errors import DataFileError, DramaError
from dramakit.export_frame import Frame
from dramakit.floor_plan import FloorPlan, PieceKind, PlanCamera, PlanPiece, PlanPoint
from PIL import Image

LANDSCAPE = Frame(320, 180)
CUPBOARD = PlanPiece(
    id="cupboard", kind=PieceKind.FURNITURE, x_m=5, y_m=7, width_m=1, depth_m=1, height_m=2
)
SCREEN = PlanPiece(
    id="screen", kind=PieceKind.WALL, x_m=5, y_m=4, width_m=3, depth_m=0.3, height_m=3
)
NORTHWARD = PlanCamera(
    id="northward",
    at=PlanPoint(x_m=5, y_m=1, z_m=1.0),
    looks_at=PlanPoint(x_m=5, y_m=7, z_m=1.0),
    lens_mm=35,
)


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "data"
    for part in ("blockout", "vendor"):
        shutil.copytree(DATA / part, copy / part)
    return copy


class TestThePinnedPage:
    def test_the_shipped_three_js_matches_its_pin(self) -> None:
        files = vendored_files()

        pin = json.loads((DATA / "vendor" / "three.json").read_text(encoding="utf-8"))
        scripts = sorted(f"vendor/three/{name}" for name in pin["files"] if name.endswith(".js"))

        assert sorted(files) == sorted(["blockout.js", "page.html", *scripts])
        assert {"vendor/three/three.core.js", "vendor/three/three.module.js"} <= set(files)

    def test_the_pin_names_its_version_source_and_dates(self) -> None:
        pin = json.loads((DATA / "vendor" / "three.json").read_text(encoding="utf-8"))

        assert (pin["name"], pin["version"], pin["license"]) == ("three", "0.187.0", "MIT")
        assert pin["source"].startswith("https://registry.npmjs.org/three/-/")
        assert pin["fetched"] >= pin["published"]

    def test_a_changed_vendored_file_is_refused(self, data_copy: Path) -> None:
        core = data_copy / "vendor" / "three" / "three.core.js"
        core.write_bytes(core.read_bytes() + b"// changed\n")

        with pytest.raises(DataFileError, match="does not match its pin"):
            vendored_files(data_copy)

    def test_a_missing_vendored_file_is_refused(self, data_copy: Path) -> None:
        (data_copy / "vendor" / "three" / "three.module.js").unlink()

        with pytest.raises(DataFileError, match="sha256 None"):
            vendored_files(data_copy)

    def test_a_browser_used_outside_its_block_is_refused(self) -> None:
        with pytest.raises(DramaError, match="outside its `with` block"):
            BlockoutBrowser().webgl_renderer()


def colour_at_centre(png: bytes) -> tuple[int, int, int]:
    picture = Image.open(io.BytesIO(png)).convert("RGB")
    pixel = picture.getpixel((picture.width // 2, picture.height // 2))
    assert isinstance(pixel, tuple)
    return int(pixel[0]), int(pixel[1]), int(pixel[2])


def is_orange(colour: tuple[int, int, int]) -> bool:
    red, _, blue = colour
    return red - blue > 80


@pytest.mark.live_render
class TestDrawing:
    def test_a_box_behind_another_is_hidden(self) -> None:
        hidden = build_scene(
            FloorPlan(width_m=10, depth_m=10, pieces=(SCREEN, CUPBOARD)), LANDSCAPE
        )
        alone = build_scene(FloorPlan(width_m=10, depth_m=10, pieces=(CUPBOARD,)), LANDSCAPE)
        # From the middle of the south edge, the centre ray passes the screen, then the cupboard;
        # the screen is listed first, so only the depth test can keep the cupboard out of sight.
        view = next(each for each in hidden.views if each.id == "from-south")

        with BlockoutBrowser() as browser:
            behind = colour_at_centre(browser.render(hidden, view))
            seen = colour_at_centre(browser.render(alone, view))

        assert is_orange(seen), f"the cupboard alone should fill the centre, got {seen}"
        assert not is_orange(behind), f"the screen should hide the cupboard, got {behind}"

    def test_the_example_harbour_draws_one_png_per_view_at_its_size(
        self, examples_dir: Path, tmp_path: Path
    ) -> None:
        out = io.StringIO()

        status = main(
            [
                "blockout",
                "render",
                str(examples_dir / "harbour-morning.json"),
                "--place",
                "harbour",
                "--out",
                str(tmp_path),
            ],
            out,
            io.StringIO(),
        )

        assert status == EXIT_OK
        sizes = {Path(line).stem: Image.open(line).size for line in out.getvalue().splitlines()}
        assert sizes == {"iso": (1280, 720), "pier-west": (720, 1280), "from-south": (720, 1280)}

    def test_doctor_finds_webgl(self) -> None:
        out = io.StringIO()

        assert main(["blockout", "doctor"], out, io.StringIO()) == EXIT_OK
        assert out.getvalue().startswith("blockouts: ready, WebGL by ")

    def test_doctor_names_the_install_command_when_chromium_is_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "no-browsers"))
        out = io.StringIO()

        assert main(["blockout", "doctor"], out, io.StringIO()) == EXIT_FAILED
        assert "python3 -m playwright install --only-shell chromium" in out.getvalue()
