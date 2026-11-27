"""Reframing end to end: a moving bright disc on a landscape clip, followed by the analysis and
cropped by the real ffmpeg through `ffkit render --reframe`."""

from __future__ import annotations

import io
import json
import math
import subprocess
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import pytest
from builders import document, requires_ffmpeg, shot
from ffkit.cli import main
from ffkit.errors import DependencyError
from ffkit.reframe import need
from ffkit.reframe_path import CropShot, parse_path

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

pytestmark = requires_ffmpeg

SOURCE = (640, 360)
RATE = 24
SECONDS = 8
OUT = (72, 128)
RADIUS = 20


def disc_at(t: float) -> tuple[float, float]:
    """Drifts for four seconds, then sweeps 260 px to the right in under a second."""
    x = 200 + 60 * math.sin(0.8 * t)
    if t > 4:
        x = 200 + 60 * math.sin(3.2) + min(1.0, (t - 4) / 0.8) * 260
    return x, 180 + 20 * math.sin(2 * t)


def make_disc_clip(path: Path, cut_at: float | None = None) -> Path:
    """The disc clip; with `cut_at` the picture changes there to another background with the disc
    far to the right."""
    width, height = SOURCE
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "gray"]
    command += ["-s", f"{width}x{height}", "-r", str(RATE), "-i", "-", "-c:v", "libx264"]
    command += ["-pix_fmt", "yuv420p", "-crf", "12", str(path)]
    ys, xs = np.mgrid[0:height, 0:width]
    # Mirrored light and dark halves: a cut that survives the averaging of a scaled-down picture.
    halves = np.where(np.arange(width) < width // 2, 30, 120).astype(np.uint8)
    backgrounds = [
        np.broadcast_to(halves, (height, width)),
        np.broadcast_to(halves[::-1], (height, width)),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        assert encoder.stdin is not None
        for index in range(RATE * SECONDS):
            x, y = disc_at(index / RATE)
            after = cut_at is not None and index / RATE >= cut_at
            if after:
                x = 480.0
            frame = backgrounds[1 if after else 0].copy()
            frame[(xs - x) ** 2 + (ys - y) ** 2 < RADIUS**2] = 255
            encoder.stdin.write(frame.tobytes())
        encoder.stdin.close()
    return path


def bright_centres(path: Path) -> list[float | None]:
    """The x of the bright blob in each frame of a video, None where there is none."""
    width, height = OUT
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    frames = np.frombuffer(done.stdout, np.uint8).reshape(-1, height, width)
    found: list[float | None] = []
    for frame in frames:
        _, xs = np.nonzero(frame > 200)
        found.append(float(xs.mean()) if xs.size > 20 else None)
    return found


@pytest.fixture(scope="module")
def reframed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("reframe")
    clip = make_disc_clip(folder / "disc.mp4")
    path_file = folder / "disc.reframe.json"
    out, err = io.StringIO(), io.StringIO()
    assert main(["reframe", str(clip), "--aspect", "9:16", "--out", str(path_file)], out, err) == 0
    side = folder / "side.json"
    side.write_text(json.dumps({"s1": path_file.name}), encoding="utf-8")
    manifest = folder / "m.json"
    doc = document(
        [shot("s1", 1, file=str(clip), in_s=0, out_s=SECONDS, planned_s=SECONDS)],
        fit="fill",
        width=OUT[0],
        height=OUT[1],
        timeline_fps=RATE,
    )
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    render_dir = folder / "out"
    status = main(
        ["render", str(manifest), "--out", str(render_dir), "--reframe", str(side)],
        io.StringIO(),
        io.StringIO(),
    )
    assert status == 0
    return {"clip": clip, "path": path_file, "review": render_dir / "m_review.mp4"}


class TestFollowsTheTarget:
    def test_the_window_stays_inside_the_source_and_never_jumps(
        self, reframed: dict[str, Path]
    ) -> None:
        crop = parse_path(json.loads(reframed["path"].read_text(encoding="utf-8")), "path")
        (only,) = crop.shots
        assert (only.w, only.h) == (202, 360)
        positions = [only.at(i / RATE)[0] for i in range(RATE * SECONDS)]
        assert min(positions) >= 0
        assert max(positions) <= SOURCE[0] - only.w
        assert max(abs(b - a) for a, b in pairwise(positions)) < 20

    def test_the_target_is_in_the_middle_third_of_the_rendered_frames(
        self, reframed: dict[str, Path]
    ) -> None:
        centres = bright_centres(reframed["review"])
        assert len(centres) == RATE * SECONDS
        inside = [c is not None and OUT[0] / 3 <= c <= 2 * OUT[0] / 3 for c in centres]
        assert sum(inside) / len(inside) > 0.95

    def test_the_compiled_path_puts_the_crop_where_the_analysis_says(
        self, reframed: dict[str, Path]
    ) -> None:
        crop = parse_path(json.loads(reframed["path"].read_text(encoding="utf-8")), "path")
        (only,) = crop.shots
        scale = only.w / OUT[0]
        errors = []
        for index, centre in enumerate(bright_centres(reframed["review"])):
            if centre is None:
                continue
            seen = only.at(index / RATE)[0] + centre * scale
            errors.append(abs(seen - disc_at(index / RATE)[0]))
        assert len(errors) > 0.95 * RATE * SECONDS
        assert float(np.median(errors)) < 3.0
        assert max(errors) < 8.0


class TestCommand:
    def test_an_existing_output_is_never_replaced(self, reframed: dict[str, Path]) -> None:
        out, err = io.StringIO(), io.StringIO()
        status = main(["reframe", str(reframed["clip"]), "--out", str(reframed["path"])], out, err)
        assert status == 1
        assert "never overwrites" in err.getvalue()

    def test_a_missing_package_names_the_install_line(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import importlib

        def refuse(name: str) -> None:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)

        monkeypatch.setattr(importlib, "import_module", refuse)
        with pytest.raises(DependencyError, match=r"pip install opencv-contrib-python"):
            need("cv2", "reframe")


class TestCuts:
    @pytest.fixture(scope="class")
    def cut_path(self, tmp_path_factory: pytest.TempPathFactory) -> list[CropShot]:
        folder = tmp_path_factory.mktemp("cuts")
        clip = make_disc_clip(folder / "cut.mp4", cut_at=4.0)
        out = folder / "cut.json"
        status = main(["reframe", str(clip), "--out", str(out)], io.StringIO(), io.StringIO())
        assert status == 0
        return list(parse_path(json.loads(out.read_text(encoding="utf-8")), "cut").shots)

    def test_a_cut_starts_a_new_shot_at_its_time(self, cut_path: list[CropShot]) -> None:
        assert len(cut_path) == 2
        assert cut_path[1].start == pytest.approx(4.0, abs=0.1)

    def test_the_new_shot_starts_on_the_subject_instead_of_gliding_from_the_old_one(
        self, cut_path: list[CropShot]
    ) -> None:
        assert cut_path[1].keys[0].x + cut_path[1].w / 2 == pytest.approx(480, abs=20)

    def test_cuts_given_by_a_scan_file_replace_the_detected_ones(self, tmp_path: Path) -> None:
        clip = make_disc_clip(tmp_path / "plain.mp4")
        scan = tmp_path / "scan.json"
        scan.write_text(
            json.dumps({"schema": "ffkit-scan/1", "cuts": [2.0, 5.5]}), encoding="utf-8"
        )
        out = tmp_path / "plain.json"
        args = ["reframe", str(clip), "--scan", str(scan), "--out", str(out)]
        assert main(args, io.StringIO(), io.StringIO()) == 0
        shots = parse_path(json.loads(out.read_text(encoding="utf-8")), "plain").shots
        assert [round(each.start, 1) for each in shots] == [0.0, 2.0, 5.5]


STATIC = (120.0, 180.0, 45)


def small_at(t: float) -> tuple[float, float]:
    return 250 + 40 * t, 180 + 20 * math.sin(t)


def make_two_discs(path: Path) -> Path:
    """A big dim disc that never moves and a small bright one that crosses the picture."""
    width, height = SOURCE
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "gray"]
    command += ["-s", f"{width}x{height}", "-r", str(RATE), "-i", "-", "-c:v", "libx264"]
    command += ["-pix_fmt", "yuv420p", "-crf", "12", str(path)]
    ys, xs = np.mgrid[0:height, 0:width]
    frame = np.full((height, width), 40, np.uint8)
    frame[(xs - STATIC[0]) ** 2 + (ys - STATIC[1]) ** 2 < STATIC[2] ** 2] = 170
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        assert encoder.stdin is not None
        for index in range(RATE * SECONDS):
            x, y = small_at(index / RATE)
            picture = frame.copy()
            picture[(xs - x) ** 2 + (ys - y) ** 2 < 14**2] = 255
            encoder.stdin.write(picture.tobytes())
        encoder.stdin.close()
    return path


class TestChoosingWhatToFollow:
    @pytest.fixture(scope="class")
    def clip(self, tmp_path_factory: pytest.TempPathFactory) -> Path:
        return make_two_discs(tmp_path_factory.mktemp("discs") / "two.mp4")

    def crop_of(self, clip: Path, *options: str) -> CropShot:
        out = clip.with_name(f"path{len(list(clip.parent.glob('path*.json')))}.json")
        assert (
            main(["reframe", str(clip), *options, "--out", str(out)], io.StringIO(), io.StringIO())
            == 0
        )
        (only,) = parse_path(json.loads(out.read_text(encoding="utf-8")), "path").shots
        return only

    def follows(self, crop: CropShot, target: Callable[[float], float]) -> float:
        """The share of the seconds after the first one where the window centre is within 45 px of
        the target's x."""
        times = [i / RATE for i in range(RATE, RATE * SECONDS)]
        near = [abs(crop.at(t)[0] + crop.w / 2 - target(t)) < 45 for t in times]
        return sum(near) / len(near)

    def test_action_follows_the_small_moving_disc_and_not_the_big_still_one(
        self, clip: Path
    ) -> None:
        crop = self.crop_of(clip, "--subject", "action")
        assert self.follows(crop, lambda t: small_at(t)[0]) > 0.9

    def test_a_box_on_the_small_disc_follows_it(self, clip: Path) -> None:
        x, y = small_at(0)
        crop = self.crop_of(clip, "--box", f"0:{x - 20},{y - 20},40,40")
        assert self.follows(crop, lambda t: small_at(t)[0]) > 0.9

    def test_a_box_on_the_still_disc_holds_the_window_there(self, clip: Path) -> None:
        crop = self.crop_of(clip, "--box", "1:70,130,100,100")
        # The window is as far left as the picture allows: the disc is at x 120.
        assert max(key.x for key in crop.keys) < 25

    def test_a_later_box_takes_over_from_the_first(self, clip: Path) -> None:
        x, y = small_at(0)
        crop = self.crop_of(
            clip, "--box", f"0:{x - 20},{y - 20},40,40", "--box", "5:50,130,140,100"
        )
        assert crop.at(7.5)[0] + crop.w / 2 < 200
        assert crop.at(2.0)[0] + crop.w / 2 > small_at(2.0)[0] - 45

    def test_a_box_that_is_not_a_box_is_refused(self, clip: Path) -> None:
        err = io.StringIO()
        assert (
            main(
                ["reframe", str(clip), "--box", "oops", "--out", str(clip.with_name("x.json"))],
                io.StringIO(),
                err,
            )
            == 2
        )
