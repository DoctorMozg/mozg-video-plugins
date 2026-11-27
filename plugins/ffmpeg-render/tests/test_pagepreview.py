from __future__ import annotations

import argparse
import io
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from ffkit.compose import load_spec
from ffkit.errors import GraphicsError
from ffkit.graphics import GraphicsRenderer, PageJob, PageSample
from ffkit.pagepreview import entries_for_shot, parse_moments, run_still, write_stills


class TestParseMoments:
    def test_seconds_are_read_in_order(self) -> None:
        assert parse_moments("0,3, 6.5") == [0.0, 3.0, 6.5]

    @pytest.mark.parametrize("text", ["", "a", "1,,2", "-1", "nan"])
    def test_a_bad_list_is_refused(self, text: str) -> None:
        with pytest.raises(GraphicsError, match="--at"):
            parse_moments(text)


class TestEntryChoice:
    def spec(self, tmp_path: Path) -> list[dict[str, Any]]:
        path = tmp_path / "graphics.json"
        path.write_text(
            '{"overlays": [{"page": "a.html", "shot": "s1"}, {"file": "b.mov", "shot": "s1"},'
            ' {"page": "c.html", "shot": "s2", "params": {"k": 1}},'
            ' {"page": "d.html", "start": 1}]}',
            encoding="utf-8",
        )
        return load_spec(path)

    def test_only_page_entries_on_the_shot_are_taken(self, tmp_path: Path) -> None:
        found = entries_for_shot(self.spec(tmp_path), "s1")
        assert [each["page"] for each in found] == ["a.html"]

    def test_an_unknown_shot_names_the_ones_that_have_entries(self, tmp_path: Path) -> None:
        with pytest.raises(GraphicsError, match="s1, s2"):
            entries_for_shot(self.spec(tmp_path), "s9")


class TestWriteStills:
    def samples(self) -> list[PageSample]:
        return [PageSample(3.0, b"a"), PageSample(6.5, b"b")]

    def test_files_are_named_by_time(self, tmp_path: Path) -> None:
        paths = write_stills(self.samples(), tmp_path / "out", "title")
        assert [path.name for path in paths] == ["title_t003.000.png", "title_t006.500.png"]
        assert paths[1].read_bytes() == b"b"

    def test_an_existing_file_stops_the_run_before_any_is_written(self, tmp_path: Path) -> None:
        (tmp_path / "title_t006.500.png").write_bytes(b"keep")
        with pytest.raises(GraphicsError, match="never overwrites"):
            write_stills(self.samples(), tmp_path, "title")
        assert not (tmp_path / "title_t003.000.png").exists()


class FakeRenderer(GraphicsRenderer):
    def __init__(self) -> None:
        self.jobs: list[PageJob] = []

    def sample(
        self,
        job: PageJob,
        moments: Sequence[float],
        probe: str | None = None,
        screenshot: bool = True,
    ) -> list[PageSample]:
        self.jobs.append(job)
        return [PageSample(each, b"png") for each in moments]


class TestRunStill:
    def args(self, tmp_path: Path, **fields: object) -> argparse.Namespace:
        base: dict[str, Any] = {
            "page": None,
            "graphics": None,
            "shot": None,
            "size": (96, 54),
            "at": "1",
            "params": None,
            "out": tmp_path / "out",
            "sheet": False,
        }
        return argparse.Namespace(**{**base, **fields})

    def test_a_page_and_a_graphics_file_together_are_refused(self, tmp_path: Path) -> None:
        args = self.args(tmp_path, page="a.html", graphics=tmp_path / "g.json")
        with pytest.raises(GraphicsError, match="PAGE, or --graphics"):
            run_still(args, io.StringIO())

    def test_a_graphics_file_needs_a_shot(self, tmp_path: Path) -> None:
        with pytest.raises(GraphicsError, match="--shot"):
            run_still(self.args(tmp_path, graphics=tmp_path / "g.json"), io.StringIO())

    def test_the_entry_of_the_shot_is_sampled_with_its_params(self, tmp_path: Path) -> None:
        page = tmp_path / "c.html"
        page.write_text("<p>x</p>", encoding="utf-8")
        spec = tmp_path / "g.json"
        spec.write_text(
            '{"overlays": [{"page": "c.html", "shot": "s2", "params": {"k": 1}}]}',
            encoding="utf-8",
        )
        renderer = FakeRenderer()
        out = io.StringIO()
        args = self.args(tmp_path, graphics=spec, shot="s2", at="2")
        assert run_still(args, out, renderer) == 0
        assert renderer.jobs[0].page == page
        assert dict(renderer.jobs[0].params) == {"k": 1}
        assert out.getvalue().strip().endswith("c_t002.000.png")
