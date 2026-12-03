from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from builders import Write
from ffkit import graphics
from ffkit.compose import ComposerTools, GraphicOverlay, GraphicsComposer, load_spec, start_of
from ffkit.errors import GraphicsError
from ffkit.graph import compile_plan
from ffkit.graphics import GraphicsRenderer, PageJob, Rendered
from ffkit.probe import MediaFacts
from ffkit.templates import FONT_MOUNT
from test_graph import small_film


def write_spec(tmp_path: Path, overlays: object) -> Path:
    path = tmp_path / "graphics.json"
    path.write_text(json.dumps({"overlays": overlays}), encoding="utf-8")
    return path


class TestSpec:
    def test_an_entry_needs_a_file_or_a_page_and_a_start_or_a_shot(self, tmp_path: Path) -> None:
        both = write_spec(tmp_path, [{"file": "a.mov", "page": "p.html", "start": 0}])
        with pytest.raises(GraphicsError, match="exactly one of file and page"):
            load_spec(both)
        neither = write_spec(tmp_path, [{"file": "a.mov"}])
        with pytest.raises(GraphicsError, match="exactly one of start"):
            load_spec(neither)

    def test_a_misspelled_field_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(GraphicsError, match="no field durtion"):
            load_spec(write_spec(tmp_path, [{"file": "a.mov", "start": 0, "durtion": 1}]))

    def test_an_empty_list_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(GraphicsError, match="non-empty"):
            load_spec(write_spec(tmp_path, []))


class TestStart:
    def test_a_shot_and_an_offset_land_on_the_timeline(self, write_manifest: Write) -> None:
        plan = small_film(write_manifest)
        entry = {"shot": "b", "offset": 0.5, "_where": "x"}
        piece = next(each for each in plan.pieces if each.shot_id == "b")
        assert start_of(plan, entry) == float(piece.start / plan.rate) + 0.5

    def test_an_insert_is_a_shot_too(self, write_manifest: Write) -> None:
        plan = small_film(write_manifest)
        assert start_of(plan, {"shot": "i", "_where": "x"}) == 3.5

    def test_an_unknown_shot_lists_the_shots(self, write_manifest: Write) -> None:
        with pytest.raises(GraphicsError, match=r"no shot 'zz'.*a, h, k"):
            start_of(small_film(write_manifest), {"shot": "zz", "_where": "x"})


class TestGraph:
    def graph(self, write_manifest: Write) -> str:
        graphics = (
            GraphicOverlay(Path("/g/title.mov"), 1.0, 2.0),
            GraphicOverlay(Path("/g/bug.webm"), 4.5, None, x=10, y=20),
        )
        return compile_plan(small_film(write_manifest), graphics).script

    def test_the_graph_with_graphics_is_unchanged(self, write_manifest: Write) -> None:
        golden = Path(__file__).parent / "golden" / "small_film_graphics.graph.txt"
        text = self.graph(write_manifest)
        if os.environ.get("FFKIT_UPDATE_GOLDEN"):
            golden.write_text(text, encoding="utf-8")
        assert text == golden.read_text(encoding="utf-8")

    def test_a_film_without_graphics_compiles_as_before(self, write_manifest: Write) -> None:
        plan = small_film(write_manifest)
        assert compile_plan(plan).script == compile_plan(plan, ()).script
        assert "vgfx" not in compile_plan(plan).script

    def test_graphics_are_blended_in_444_with_straight_alpha_and_named_matrices(
        self, write_manifest: Write
    ) -> None:
        script = self.graph(write_manifest)
        assert script.count("format=yuv444:alpha=straight") == 2
        assert script.count("in_color_matrix=bt709:in_range=tv:out_color_matrix=bt709") >= 4
        assert "format=yuva444p[gf0]" in script
        assert "x=10:y=20" in script
        assert "enable='between(t\\,1.000000\\,3.000000)'" in script
        assert "enable='gte(t\\,4.500000)'" in script

    def test_a_webm_is_decoded_with_the_vp9_decoder_for_its_alpha(
        self, write_manifest: Write
    ) -> None:
        graph = compile_plan(
            small_film(write_manifest), (GraphicOverlay(Path("/g/bug.webm"), 0.0, None),)
        )
        (webm,) = [each for each in graph.inputs if each.path == "/g/bug.webm"]
        assert webm.options == ("-c:v", "libvpx-vp9")


class RecordingRenderer(GraphicsRenderer):
    """Writes a stand-in clip for each page and keeps the jobs, so no browser starts."""

    def __init__(self) -> None:
        super().__init__()
        self.jobs: list[PageJob] = []

    def render(self, job: PageJob, out: Path) -> Rendered:
        self.jobs.append(job)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"clip")
        return Rendered(out, 1, 0.1)


class TestTheCache:
    def card(self, tmp_path: Path, logo: bytes) -> dict[str, object]:
        mark = tmp_path / "mark.png"
        mark.write_bytes(logo)
        params = {"brand": "Harbour", "logo": str(mark)}
        return {
            "page": "template:end_card",
            "params": params,
            "start": 0,
            "_where": "x",
            "_base": str(tmp_path),
        }

    def test_a_logo_without_a_font_file_is_rendered_and_a_new_logo_renders_again(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        renderer = RecordingRenderer()
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "out", ComposerTools(renderer)
        )

        first = composer.overlays([self.card(tmp_path, b"ring")])
        again = composer.overlays([self.card(tmp_path, b"ring")])
        other = composer.overlays([self.card(tmp_path, b"square")])

        assert first[0].path == again[0].path != other[0].path
        assert len(renderer.jobs) == 2

    def custom_page(self, tmp_path: Path, font: str) -> dict[str, object]:
        (tmp_path / "sign.html").write_text("<html></html>", encoding="utf-8")
        if not (tmp_path / "Face.ttf").exists():
            (tmp_path / "Face.ttf").write_bytes(b"face")
        return {
            "page": "sign.html",
            "dependencies": [],
            "params": {"font_file": font},
            "start": 0,
            "_where": "x",
            "_base": str(tmp_path),
        }

    def test_a_custom_page_gets_its_font_mounted_and_named_by_url(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        renderer = RecordingRenderer()
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "out", ComposerTools(renderer)
        )

        composer.overlays([self.custom_page(tmp_path, "Face.ttf")])

        (job,) = renderer.jobs
        assert job.params == {"font_url": FONT_MOUNT + "Face.ttf"}
        assert job.mounts == {FONT_MOUNT: tmp_path.resolve()}

    def test_a_new_font_renders_a_custom_page_again(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        renderer = RecordingRenderer()
        plan = small_film(write_manifest)
        tools = ComposerTools(renderer)

        first = GraphicsComposer(plan, tmp_path / "out", tools).overlays(
            [self.custom_page(tmp_path, "Face.ttf")]
        )
        (tmp_path / "Face.ttf").write_bytes(b"other face")
        other = GraphicsComposer(plan, tmp_path / "out", tools).overlays(
            [self.custom_page(tmp_path, "Face.ttf")]
        )

        assert first[0].path != other[0].path

    def test_a_missing_font_of_a_custom_page_is_an_error(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "out", ComposerTools(RecordingRenderer())
        )

        with pytest.raises(GraphicsError, match=r"params\.font_file is not a file"):
            composer.overlays([self.custom_page(tmp_path, "no.ttf")])

    def test_two_renders_into_other_folders_share_one_cache(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        renderer = RecordingRenderer()
        plan = small_film(write_manifest)
        lines: list[str] = []
        tools = ComposerTools(renderer, progress=lines.append)
        first = GraphicsComposer(plan, tmp_path / "cache", tools)
        second = GraphicsComposer(plan, tmp_path / "cache", tools)

        made = first.overlays([self.card(tmp_path, b"ring")])
        again = second.overlays([self.card(tmp_path, b"ring")])

        assert made[0].path == again[0].path
        assert (first.rendered, first.reused, second.rendered, second.reused) == (1, 0, 0, 1)
        assert lines == ["rendering graphic 1: template:end_card (x)"]

    def test_a_change_to_the_motion_script_renders_the_page_again(
        self, write_manifest: Write, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = tmp_path / "data"
        data.mkdir()
        for name in ("ffkit-page.js", "ffkit-motion.js"):
            (data / name).write_bytes((graphics.DATA / name).read_bytes())
        monkeypatch.setattr(graphics, "DATA", data)
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "out", ComposerTools(RecordingRenderer())
        )
        entry = {
            "page": "template:title",
            "params": {"text": "x"},
            "start": 0,
            "_where": "x",
            "_base": ".",
        }

        before = composer.overlays([dict(entry)])[0].path
        (data / "ffkit-motion.js").write_text("// changed", encoding="utf-8")
        after = composer.overlays([dict(entry)])[0].path

        assert before != after


class TestSharedFiles:
    """Pages that share a stylesheet in their folder, as a film's graphics do."""

    def pages(self, folder: Path, css: str = "a{}") -> list[dict[str, object]]:
        folder.mkdir(exist_ok=True)
        (folder / "ui.css").write_text(css, encoding="utf-8")
        entries: list[dict[str, object]] = []
        for shot in ("a", "b"):
            (folder / f"{shot}.html").write_text(f"<p>{shot}</p>", encoding="utf-8")
            entries.append(
                {"page": f"{shot}.html", "shot": shot, "dependencies": ["ui.css"],
                 "_where": shot, "_base": str(folder)}
            )  # fmt: skip
        return entries

    def composer(
        self, write_manifest: Write, tmp_path: Path, refresh: frozenset[str] | None = None
    ) -> tuple[GraphicsComposer, RecordingRenderer]:
        renderer = RecordingRenderer()
        plan = small_film(write_manifest)
        return GraphicsComposer(
            plan, tmp_path / "cache", ComposerTools(renderer), refresh
        ), renderer

    def test_a_touched_stylesheet_with_the_same_bytes_costs_no_render(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        folder = tmp_path / "pages"
        first, renderer = self.composer(write_manifest, tmp_path)
        first.overlays(self.pages(folder))
        os.utime(folder / "ui.css", ns=(1, 1))
        second, _ = self.composer(write_manifest, tmp_path)
        second.overlays(self.pages(folder))
        assert (first.rendered, second.rendered, second.reused) == (2, 0, 2)
        assert len(renderer.jobs) == 2

    def test_a_changed_stylesheet_renders_every_page_again(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        folder = tmp_path / "pages"
        self.composer(write_manifest, tmp_path)[0].overlays(self.pages(folder))
        second, _ = self.composer(write_manifest, tmp_path)
        second.overlays(self.pages(folder, "a{color:red}"))
        assert second.rendered == 2

    @pytest.mark.parametrize("declared", [True, False], ids=["declared", "legacy"])
    def test_refresh_renders_the_named_shots_and_reports_stale_reuse(
        self, write_manifest: Write, tmp_path: Path, declared: bool
    ) -> None:
        folder = tmp_path / "pages"
        entries = self.pages(folder)
        if not declared:
            for entry in entries:
                entry.pop("dependencies")
        before = self.composer(write_manifest, tmp_path)[0]
        old = before.overlays(entries)
        (folder / "ui.css").write_text("a{color:red}", encoding="utf-8")
        lines: list[str] = []
        renderer = RecordingRenderer()
        second = GraphicsComposer(
            small_film(write_manifest),
            tmp_path / "cache",
            ComposerTools(renderer, progress=lines.append),
            frozenset({"a"}),
        )
        new = second.overlays(entries)
        assert new[0].path != old[0].path
        assert new[1].path == old[1].path
        assert (second.rendered, second.reused, second.reused_despite_changes) == (1, 0, 1)
        assert [job.page.name for job in renderer.jobs] == ["a.html"]
        reason = "inputs changed" if declared else "dependencies undeclared"
        expected = f"reusing graphic: b.html (b) as {old[1].path.name} "
        assert expected + f"(--refresh-graphics; {reason})" in lines

    def test_refresh_without_an_older_clip_renders_the_page(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        composer, renderer = self.composer(write_manifest, tmp_path, frozenset({"a"}))
        composer.overlays(self.pages(tmp_path / "pages"))
        assert (composer.rendered, composer.reused_despite_changes) == (2, 0)
        assert len(renderer.jobs) == 2

    def test_refresh_naming_a_shot_without_a_page_is_refused(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        composer, _ = self.composer(write_manifest, tmp_path, frozenset({"zz"}))
        with pytest.raises(GraphicsError, match="no page entry: zz"):
            composer.overlays(self.pages(tmp_path / "pages"))


@pytest.fixture
def nested_graphic(tmp_path: Path) -> tuple[Path, Path]:
    page = tmp_path / "pages" / "sign.html"
    asset = page.parent / "assets" / "logo.svg"
    asset.parent.mkdir(parents=True)
    page.write_text('<img src="assets/logo.svg">', encoding="utf-8")
    asset.write_text("<svg/>", encoding="utf-8")
    return page, asset


class TestGraphicDependencies:
    def test_nested_asset_content_is_the_cache_input(
        self, write_manifest: Write, tmp_path: Path, nested_graphic: tuple[Path, Path]
    ) -> None:
        page, asset = nested_graphic
        renderer = RecordingRenderer()
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "cache", ComposerTools(renderer)
        )
        entries = load_spec(write_spec(tmp_path, [{
            "page": "pages/sign.html", "start": 0, "dependencies": ["assets/logo.svg"],
        }]))  # fmt: skip
        prepared = composer.prepare(entries)
        assert set(prepared[0].dependencies) >= {page, asset}
        first = composer.render_overlays(prepared)[0].path

        # Another file in the page folder and a touch must leave the cached clip reusable.
        (page.parent / "unrelated.txt").write_text("another job", encoding="utf-8")
        os.utime(asset, ns=(1, 1))
        assert composer.overlays(entries)[0].path == first
        assert len(renderer.jobs) == 1

        asset.write_text("<svg>changed logo</svg>", encoding="utf-8")
        assert composer.overlays(entries)[0].path != first
        assert len(renderer.jobs) == 2

    def test_a_legacy_page_rerenders_even_if_only_a_nested_dependency_could_have_changed(
        self, write_manifest: Write, tmp_path: Path, nested_graphic: tuple[Path, Path]
    ) -> None:
        _, asset = nested_graphic
        renderer = RecordingRenderer()
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "cache", ComposerTools(renderer)
        )
        entries = load_spec(write_spec(tmp_path, [{"page": "pages/sign.html", "start": 0}]))
        first = composer.overlays(entries)[0].path
        asset.write_text("<svg>changed logo</svg>", encoding="utf-8")
        assert composer.overlays(entries)[0].path != first
        assert len(renderer.jobs) == 2

    @pytest.mark.parametrize(
        "declaration", [None, "assets/logo.svg", [3], ["../other.svg"], ["missing.png"], ["assets"]]
    )
    def test_an_invalid_dependency_names_the_field_before_rendering(
        self,
        declaration: object,
        write_manifest: Write,
        tmp_path: Path,
        nested_graphic: tuple[Path, Path],
    ) -> None:
        renderer = RecordingRenderer()
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "cache", ComposerTools(renderer)
        )
        with pytest.raises(GraphicsError, match=r"overlays\[0\]\.dependencies"):
            composer.overlays(load_spec(write_spec(tmp_path, [{
                "page": str(nested_graphic[0]), "start": 0, "dependencies": declaration,
            }])))  # fmt: skip
        assert renderer.jobs == []

    def test_a_symlink_outside_the_page_folder_is_refused(
        self, write_manifest: Write, tmp_path: Path, nested_graphic: tuple[Path, Path]
    ) -> None:
        page, _ = nested_graphic
        external = tmp_path / "outside.txt"
        external.write_text("outside", encoding="utf-8")
        (page.parent / "link.txt").symlink_to(external)
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "cache", ComposerTools(RecordingRenderer())
        )
        with pytest.raises(GraphicsError, match="inside the page folder"):
            composer.prepare(load_spec(write_spec(tmp_path, [{
                "page": "pages/sign.html", "start": 0, "dependencies": ["link.txt"],
            }])))  # fmt: skip


class TestFileBox:
    def chain(self, write_manifest: Write, fit: str | None = None) -> str:
        box = {} if fit is None else {"w": 40, "h": 30, "fit": fit}
        overlay = GraphicOverlay(Path("/g/bug.mov"), 0.0, None, **box)  # type: ignore[arg-type]
        script = compile_plan(small_film(write_manifest), (overlay,)).script
        return next(line for line in script.splitlines() if line.endswith("[gf0];"))

    def test_a_graphic_without_a_box_has_no_size_in_its_chain(self, write_manifest: Write) -> None:
        chain = self.chain(write_manifest)
        assert "pad=" not in chain
        assert "crop=" not in chain
        assert "scale=in_color" in chain

    def test_stretch_scales_to_the_box_with_alpha_and_matrices(self, write_manifest: Write) -> None:
        chain = self.chain(write_manifest, "stretch")
        assert "scale=40:30:in_color_matrix=bt709:in_range=tv:out_color_matrix=bt709" in chain
        assert "force_original" not in chain
        assert chain.endswith("format=yuva444p[gf0];")

    def test_contain_keeps_the_aspect_and_pads_with_transparency(
        self, write_manifest: Write
    ) -> None:
        chain = self.chain(write_manifest, "contain")
        assert "scale=40:30:force_original_aspect_ratio=decrease:in_color_matrix" in chain
        pad = "pad=40:30:(ow-iw)/2:(oh-ih)/2:color=black@0"
        assert chain.index("format=yuva444p") < chain.index(pad)

    def test_cover_fills_the_box_and_crops_the_middle(self, write_manifest: Write) -> None:
        chain = self.chain(write_manifest, "cover")
        assert "force_original_aspect_ratio=increase" in chain
        assert chain.index("format=yuva444p") < chain.index("crop=40:30")


class StubProber:
    def probe(self, path: Path) -> MediaFacts:
        return MediaFacts(path, 1.0, False, video_codec="h264", width=200, height=100)


class TestBoxSpec:
    def overlay(self, tmp_path: Path, write_manifest: Write, **fields: object) -> GraphicOverlay:
        (tmp_path / "bug.mov").write_bytes(b"x")
        entries = load_spec(write_spec(tmp_path, [{"file": "bug.mov", "start": 0, **fields}]))
        composer = GraphicsComposer(
            small_film(write_manifest), tmp_path / "out", ComposerTools(prober=StubProber())
        )
        return composer.overlays(entries)[0]

    def test_one_side_follows_the_aspect_of_the_clip(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        wide = self.overlay(tmp_path, write_manifest, w=60)
        assert (wide.w, wide.h) == (60, 30)
        tall = self.overlay(tmp_path, write_manifest, h=25)
        assert (tall.w, tall.h) == (50, 25)

    def test_both_sides_default_to_stretch(self, tmp_path: Path, write_manifest: Write) -> None:
        both = self.overlay(tmp_path, write_manifest, w=10, h=20)
        assert (both.w, both.h, both.fit) == (10, 20, "stretch")

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"w": 0}, r"overlays\[0\].w must be a whole number of pixels, 1 or more, got 0"),
            ({"h": 1.5}, r"overlays\[0\].h must be a whole number of pixels, 1 or more, got 1.5"),
            ({"w": 10, "h": 10, "fit": "zoom"}, r"overlays\[0\].fit must be one of .*'zoom'"),
            ({"w": 10, "fit": "contain"}, r"overlays\[0\].fit 'contain' needs both w and h"),
            ({"fit": "cover"}, r"overlays\[0\].fit 'cover' needs both w and h"),
        ],
    )
    def test_a_bad_box_is_refused_naming_the_entry(
        self, tmp_path: Path, fields: dict[str, object], message: str
    ) -> None:
        spec = write_spec(tmp_path, [{"file": "bug.mov", "start": 0, **fields}])
        with pytest.raises(GraphicsError, match=message):
            load_spec(spec)

    def test_a_page_takes_size_and_not_a_box(self, tmp_path: Path) -> None:
        spec = write_spec(tmp_path, [{"page": "template:title", "start": 0, "w": 10}])
        with pytest.raises(
            GraphicsError, match=r"overlays\[0\] is a page, so it takes size and not w"
        ):
            load_spec(spec)
