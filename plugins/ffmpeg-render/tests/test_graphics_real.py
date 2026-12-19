"""Graphics pages rendered by a real Chrome and laid over a real clip with the real ffmpeg."""

from __future__ import annotations

import io
import json
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest
from builders import document, make_clip, requires_chrome, requires_ffmpeg, shot
from ffkit import graphics
from ffkit.cli import main
from ffkit.errors import GraphicsError
from ffkit.graphics import GraphicsRenderer, PageJob, _Server
from ffkit.templates import resolve_template

pytestmark = [requires_chrome, requires_ffmpeg]

SIZE = (96, 54)
FPS = Fraction(24)
CARD = {"text": "WW", "size": 28.0, "duration": 0.5, "color": "#FFFFFF"}


def framemd5(path: Path) -> str:
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-f",
            "framemd5",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return "\n".join(line for line in done.stdout.splitlines() if not line.startswith("#"))


def luma(path: Path, frame: int) -> bytes:
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            f"select=eq(n\\,{frame})",
            "-frames:v",
            "1",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    assert len(done.stdout) == SIZE[0] * SIZE[1]
    return done.stdout


def title_job() -> PageJob:
    made = resolve_template("title", {**CARD, "background": "none"})
    return PageJob(made.page, SIZE, FPS, None, made.params)


class TestRenderPage:
    def test_a_page_becomes_prores_4444_with_alpha_and_the_same_page_gives_the_same_frames(
        self, tmp_path: Path
    ) -> None:
        renderer = GraphicsRenderer()
        first = renderer.render(title_job(), tmp_path / "a.mov")
        second = renderer.render(title_job(), tmp_path / "b.mov")
        assert first.frames == 12
        assert framemd5(first.path) == framemd5(second.path)
        fields = "stream=codec_name,profile,pix_fmt,nb_frames"
        done = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", fields, "-of", "json", str(first.path)],
            capture_output=True,
            text=True,
            check=True,
        )
        (video,) = json.loads(done.stdout)["streams"]
        assert (video["codec_name"], video["profile"], video["nb_frames"]) == (
            "prores",
            "4444",
            "12",
        )
        assert video["pix_fmt"].startswith("yuva444")

    def test_a_page_without_the_contract_is_refused_and_nothing_is_left(
        self, tmp_path: Path
    ) -> None:
        page = tmp_path / "plain.html"
        page.write_text("<!doctype html><p>no seek here</p>", encoding="utf-8")
        out = tmp_path / "out" / "plain.mov"
        with pytest.raises(GraphicsError, match=r"page contract.*__duration.*__seek"):
            GraphicsRenderer().render(PageJob(page, SIZE, FPS), out)
        assert list(out.parent.iterdir()) == []

    def test_an_existing_output_is_never_overwritten(self, tmp_path: Path) -> None:
        out = tmp_path / "a.mov"
        out.write_bytes(b"keep")
        with pytest.raises(GraphicsError, match="never overwrites"):
            GraphicsRenderer().render(title_job(), out)
        assert out.read_bytes() == b"keep"


def colour_page(folder: Path) -> Path:
    """A page that is red before 1 s and blue after, 2 s long."""
    page = folder / "colour.html"
    page.write_text(
        '<!doctype html><script src="/__ffkit/ffkit-page.js"></script><body style="margin:0">'
        "<script>window.__duration = 2; window.__seek = async (t) => {"
        "document.body.style.background = t < 1 ? '#ff0000' : '#0000ff';};</script>",
        encoding="utf-8",
    )
    return page


def centre_rgb(png: bytes) -> tuple[int, int, int]:
    done = subprocess.run(
        [
            *("ffmpeg", "-nostdin", "-v", "error", "-f", "image2pipe", "-c:v", "png", "-i", "-"),
            *("-vf", "crop=1:1:60:40", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"),
        ],
        input=png,
        capture_output=True,
        check=True,
    )
    return done.stdout[0], done.stdout[1], done.stdout[2]


class TestSample:
    def test_each_moment_gives_its_own_picture_and_probe_value(self, tmp_path: Path) -> None:
        job = PageJob(colour_page(tmp_path), SIZE, FPS)
        found = GraphicsRenderer().sample(job, [0.5, 1.5], probe="document.body.style.background")
        assert [each.moment for each in found] == [0.5, 1.5]
        assert found[0].png is not None
        assert found[1].png is not None
        assert centre_rgb(found[0].png) == (255, 0, 0)
        assert centre_rgb(found[1].png) == (0, 0, 255)
        assert [each.probe for each in found] == ["rgb(255, 0, 0)", "rgb(0, 0, 255)"]

    def test_without_a_screenshot_only_the_probe_comes_back(self, tmp_path: Path) -> None:
        job = PageJob(colour_page(tmp_path), SIZE, FPS)
        (found,) = GraphicsRenderer().sample(job, [0.0], probe="1 + 1", screenshot=False)
        assert (found.png, found.probe) == (None, 2)

    def test_a_moment_past_the_page_is_refused(self, tmp_path: Path) -> None:
        job = PageJob(colour_page(tmp_path), SIZE, FPS)
        with pytest.raises(GraphicsError, match=r"lasts 2.000 s.*3"):
            GraphicsRenderer().sample(job, [0.0, 3.0])


class TestStillCommand:
    def test_the_command_writes_named_pngs_and_a_sheet_and_refuses_a_second_run(
        self, tmp_path: Path
    ) -> None:
        argv = ["graphics", "still", str(colour_page(tmp_path)), "--size", "96x54"]
        argv += ["--at", "0.5,1.5", "--out", str(tmp_path / "stills"), "--sheet"]
        err = io.StringIO()
        assert main(argv, io.StringIO(), err) == 0
        names = sorted(path.name for path in (tmp_path / "stills").iterdir())
        assert names == ["colour_sheet.jpg", "colour_t000.500.png", "colour_t001.500.png"]
        assert main(argv, io.StringIO(), err) == 1
        assert "already exists" in err.getvalue()


def script_page(folder: Path, src: str) -> Path:
    """A page whose only drawing comes from the script at `src`, so a lost script shows."""
    page = folder / "page.html"
    page.write_text(
        '<!doctype html><script src="/__ffkit/ffkit-page.js"></script>'
        f'<script src="{src}"></script><body style="margin:0">'
        "<script>window.__duration = 0.25; document.body.style.background = window.paint;</script>",
        encoding="utf-8",
    )
    return page


class TestPageFiles:
    def test_a_script_in_a_symlinked_folder_is_served(self, tmp_path: Path) -> None:
        shared = tmp_path / "shared"
        shared.mkdir()
        (shared / "paint.js").write_text('window.paint = "#ffffff";', encoding="utf-8")
        pages = tmp_path / "pages"
        pages.mkdir()
        (pages / "lib").symlink_to(shared, target_is_directory=True)
        page = script_page(pages, "lib/paint.js")
        rendered = GraphicsRenderer().render(PageJob(page, SIZE, FPS), tmp_path / "a.mov")
        assert rendered.frames == 6
        assert max(luma(rendered.path, 0)) > 200

    def test_a_missing_script_fails_the_render_and_leaves_nothing(self, tmp_path: Path) -> None:
        page = script_page(tmp_path, "lib/paint.js")
        out = tmp_path / "out" / "a.mov"
        with pytest.raises(GraphicsError, match=r"files that are not there: /lib/paint\.js"):
            GraphicsRenderer().render(PageJob(page, SIZE, FPS), out)
        assert list(out.parent.iterdir()) == []

    def test_a_script_that_throws_fails_the_render(self, tmp_path: Path) -> None:
        (tmp_path / "paint.js").write_text("window.Series.draw();", encoding="utf-8")
        page = script_page(tmp_path, "paint.js")
        with pytest.raises(GraphicsError, match="failed while rendering: TypeError"):
            GraphicsRenderer().render(PageJob(page, SIZE, FPS), tmp_path / "a.mov")

    def test_a_path_cannot_climb_out_of_its_mount(self, tmp_path: Path) -> None:
        server = _Server({"/": tmp_path})
        try:
            assert server.locate("/lib/../a.js") == tmp_path / "a.js"
            assert server.locate("/../secret.txt") is None
            assert server.locate("/lib/../../secret.txt") is None
        finally:
            server.server_close()


class TestComposite:
    def render(self, tmp_path: Path, graphics: Path | None) -> Path:
        clip = tmp_path / "a.mp4"
        if not clip.exists():
            make_clip(clip, frames=24, size=SIZE, tone=None)
        doc = document([shot("s1", 1, file=str(clip), planned_s=1)], width=SIZE[0], height=SIZE[1])
        manifest = tmp_path / "manifest.json"
        manifest.write_text(json.dumps(doc), encoding="utf-8")
        out = tmp_path / ("with" if graphics else "without")
        extra = ["--graphics", str(graphics)] if graphics else []
        stdout = io.StringIO()
        code = main(["render", str(manifest), "--out", str(out), *extra], stdout, io.StringIO())
        assert code == 0, stdout.getvalue()
        return out / "manifest_master.mov"

    def test_a_shared_cache_renders_no_page_the_second_time(self, tmp_path: Path) -> None:
        spec = tmp_path / "graphics.json"
        overlays = [{"page": "template:title", "params": CARD, "shot": "s1", "offset": 0.0}]
        spec.write_text(json.dumps({"overlays": overlays}), encoding="utf-8")
        self.render(tmp_path, None)
        said = []
        for out in ("r1", "r2"):
            err = io.StringIO()
            argv = ["render", str(tmp_path / "manifest.json"), "--out", str(tmp_path / out)]
            argv += ["--graphics", str(spec), "--graphics-cache", str(tmp_path / "cache")]
            assert main(argv, io.StringIO(), err) == 0, err.getvalue()
            said.append(err.getvalue())
        assert "graphics: 1 rendered, 0 reused" in said[0]
        assert "graphics: 0 rendered, 1 reused" in said[1]
        assert not (tmp_path / "r2" / "graphics-cache").exists()

    def test_a_graphic_covers_its_pixels_only_and_two_renders_agree(self, tmp_path: Path) -> None:
        spec = tmp_path / "graphics.json"
        overlays = [{"page": "template:title", "params": CARD, "shot": "s1", "offset": 0.0}]
        spec.write_text(json.dumps({"overlays": overlays}), encoding="utf-8")
        base = self.render(tmp_path, None)
        covered = self.render(tmp_path, spec)
        frame, late = 6, 18
        before, after = luma(base, frame), luma(covered, frame)
        width, height = SIZE
        # ProRes picks its quantiser per slice of 16 rows, so the rows the title touches differ a
        # little everywhere; the rows below it must be the base clip.
        below = range(40 * width, height * width)
        assert max(abs(before[i] - after[i]) for i in below) <= 1, "outside the graphic: base clip"
        changed = sum(abs(a - b) > 40 for a, b in zip(before, after, strict=True))
        assert changed > 30, "the title must be drawn over the clip"
        assert luma(base, late) == luma(covered, late), "after the graphic the film is untouched"
        cached = list((tmp_path / "with" / "graphics-cache").glob("*.mov"))
        assert len(cached) == 1
        again = self.render(tmp_path, spec)
        assert framemd5(again) == framemd5(covered)


class TestFileBox:
    def test_an_opaque_clip_with_a_contain_box_lands_inside_it(self, tmp_path: Path) -> None:
        base = make_clip(
            tmp_path / "base.mp4",
            frames=24,
            size=SIZE,
            pattern_args="color=black",
            tone=None,
            pattern="color",
        )
        white = make_clip(
            tmp_path / "white.mp4",
            frames=24,
            size=(64, 36),
            pattern_args="color=white",
            tone=None,
            pattern="color",
        )
        doc = document([shot("s1", 1, file=str(base), planned_s=1)], width=SIZE[0], height=SIZE[1])
        manifest = tmp_path / "manifest.json"
        manifest.write_text(json.dumps(doc), encoding="utf-8")
        entry = {"file": str(white), "start": 0, "w": 48, "h": 48, "fit": "contain"}
        spec = tmp_path / "graphics.json"
        spec.write_text(json.dumps({"overlays": [entry]}), encoding="utf-8")
        out = tmp_path / "out"
        stdout = io.StringIO()
        args = ["render", str(manifest), "--out", str(out), "--graphics", str(spec)]
        assert main(args, stdout, io.StringIO()) == 0, stdout.getvalue()
        pixels = luma(out / "manifest_master.mov", 6)

        def at(x: int, y: int) -> int:
            return pixels[y * SIZE[0] + x]

        # 64x36 into 48x48 keeps 16:9: 48x27 on rows 10 to 36, transparent bars above and below.
        assert at(24, 24) > 200, "the clip fills the middle of its box"
        assert at(24, 4) < 40, "the bar above the clip stays transparent"
        assert at(24, 44) < 40, "the bar below the clip stays transparent"
        assert at(70, 24) < 40, "nothing is drawn right of the box"


WEBGL_PAGE = """<!doctype html><html><body style="margin:0">
<canvas id="c" width="96" height="54"></canvas>
<script src="/__ffkit/ffkit-page.js"></script>
<script>
  window.__duration = 1;
  const gl = document.getElementById('c').getContext('webgl2');
  window.render = (t) => { gl.clearColor(1, t, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT); };
</script></body></html>
"""


class TestWebGl:
    def test_a_webgl_canvas_is_captured_drawn_and_the_gl_is_reported(self, tmp_path: Path) -> None:
        page = tmp_path / "gl.html"
        page.write_text(WEBGL_PAGE, encoding="utf-8")
        job = PageJob(page, SIZE, FPS, None, {}, encoding="h264")
        renderer = GraphicsRenderer()

        found = renderer.sample(job, [0.0])
        done = renderer.render(job, tmp_path / "gl.mp4")

        assert found[0].png is not None
        red, green, blue = centre_rgb(found[0].png)
        assert (red > 240, green < 15, blue < 15) == (True, True, True)
        assert done.gl is not None
        assert done.gl == renderer.backend().renderer


class TestEncoderStall:
    def test_an_encoder_exiting_early_leaves_no_output(self, tmp_path: Path) -> None:
        failed = tmp_path / "ffmpeg"
        failed.write_text("#!/bin/sh\nexit 3\n")
        failed.chmod(0o755)
        out = tmp_path / "title.mov"
        with pytest.raises(GraphicsError, match=r"status 3"):
            GraphicsRenderer(ffmpeg=str(failed)).render(title_job(), out)
        assert not out.exists()
        assert not (tmp_path / "title.mov.part").exists()

    def test_an_encoder_that_takes_no_frame_is_stopped_with_the_limit_named(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stuck = tmp_path / "ffmpeg"
        stuck.write_text("#!/bin/sh\nexec sleep 30\n")
        stuck.chmod(0o755)
        monkeypatch.setattr(graphics, "ENCODE_STALL_S", 1.0)
        out = tmp_path / "title.mov"

        # How many frames the pipe takes before it blocks depends on its buffer and the load.
        with pytest.raises(
            GraphicsError,
            match=r"stalled: ffmpeg took no frame for 1 s and was "
            r"stopped at frame \d+ of 12; the page drew \d+ frame\(s\) at",
        ):
            GraphicsRenderer(ffmpeg=str(stuck)).render(title_job(), out)
        assert not out.exists()


LOGO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20">'
    '<rect width="40" height="20" fill="#ff0000"/></svg>'
)
WHERE = (
    "(() => { const box = document.getElementById('logo').getBoundingClientRect();"
    " return [box.left, box.top, box.width, document.getElementById('logo').style.opacity]; })()"
)


class TestTheLogoPage:
    def job(self, folder: Path, **given: object) -> PageJob:
        (folder / "logo.svg").write_text(LOGO_SVG, encoding="utf-8")
        made = resolve_template("logo", {"logo": str(folder / "logo.svg"), **given})
        return PageJob(made.page, (200, 100), FPS, None, made.params, made.mounts)

    def test_it_sits_in_its_corner_inside_the_safe_area_at_its_width(self, tmp_path: Path) -> None:
        job = self.job(tmp_path, position="top_left", size=0.2, duration=1.0)

        (found,) = GraphicsRenderer().sample(job, [0.5], probe=WHERE, screenshot=False)

        assert found.probe == [10, 5, 40, "1"]

    def test_the_bottom_right_corner_keeps_the_same_margins(self, tmp_path: Path) -> None:
        job = self.job(tmp_path, position="bottom_right", size=0.2, duration=1.0)

        (found,) = GraphicsRenderer().sample(job, [0.5], probe=WHERE, screenshot=False)

        assert found.probe[:3] == [200 - 10 - 40, 100 - 5 - 20, 40]

    def test_it_fades_in_and_out_over_the_seconds_given(self, tmp_path: Path) -> None:
        job = self.job(tmp_path, duration=4.0, fade_in=1.0, fade_out=2.0)

        found = GraphicsRenderer().sample(job, [0.5, 2.0, 3.5], probe=WHERE, screenshot=False)

        assert [each.probe[3] for each in found] == ["0.5", "1", "0.25"]


BAR_WIDTH = "document.getElementById('bar').getBoundingClientRect().width"


@requires_chrome
class TestTheSlamBanner:
    def widths(self, **given: object) -> list[float]:
        made = resolve_template("slam_banner", {"text": "Call now", "duration": 2.0, **given})
        job = PageJob(made.page, (360, 640), FPS, None, made.params, made.mounts)
        found = GraphicsRenderer().sample(
            job, [0.05, 0.15, 0.2, 0.25, 0.3, 1.0], probe=BAR_WIDTH, screenshot=False
        )
        return [float(each.probe) for each in found]

    def test_it_comes_in_big_overshoots_and_has_landed_by_the_slam_time(self) -> None:
        start, *middle, landed, held = self.widths()

        assert start > 1.5 * held
        assert min(middle) < 0.97 * held
        assert landed == pytest.approx(held, rel=0.02)

    def test_a_longer_slam_is_slower_to_come_down(self) -> None:
        assert self.widths(slam=0.6)[0] > self.widths()[0]
