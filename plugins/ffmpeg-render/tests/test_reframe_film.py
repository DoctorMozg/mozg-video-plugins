"""reframe-film: a crop path for every take a manifest shows, and the map render reads."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from builders import Write, document, shot
from ffkit.errors import FfkitError
from ffkit.manifest import Manifest
from ffkit.reframe_film import MAP_NAME, FilmReframer, parse_shot_box
from ffkit.reframe_track import Box

Call = tuple[str, float, float | None, int]


class FakeAnalysis:
    """Stands in for the OpenCV analysis and records what each take was asked for."""

    def __init__(self) -> None:
        self.calls: list[Call] = []

    def __call__(
        self, video: Path, start: float, end: float | None, boxes: Sequence[Box]
    ) -> dict[str, object]:
        self.calls.append((video.name, start, end, len(boxes)))
        return {"schema": "ffkit-reframe/1", "source": video.name}


@pytest.fixture
def analysis() -> FakeAnalysis:
    return FakeAnalysis()


def film(write_manifest: Write) -> Manifest:
    return write_manifest(
        document(
            [
                shot("a", 1, in_s=1, out_s=3),
                shot("b", 2, keep_in_frame=["product"]),
                shot("c", 3, status="missing", file=None),
            ]
        )
    )


class TestTheCropPaths:
    def test_each_take_is_analysed_over_the_stretch_it_shows(
        self, write_manifest: Write, analysis: FakeAnalysis, tmp_path: Path
    ) -> None:
        FilmReframer(analysis).run(film(write_manifest), tmp_path / "crops")

        assert analysis.calls == [("a.mp4", 1.0, 3.0, 0), ("b.mp4", 0.0, None, 0)]

    def test_the_map_names_each_shot_s_path_beside_it(
        self, write_manifest: Write, analysis: FakeAnalysis, tmp_path: Path
    ) -> None:
        out = tmp_path / "crops"
        FilmReframer(analysis).run(film(write_manifest), out)

        assert json.loads((out / MAP_NAME).read_text()) == {"a": "a.json", "b": "b.json"}
        assert json.loads((out / "b.json").read_text())["source"] == "b.mp4"


class TestTheProduct:
    def test_a_product_shot_without_a_box_is_warned_of(
        self, write_manifest: Write, analysis: FakeAnalysis, tmp_path: Path
    ) -> None:
        report = FilmReframer(analysis).run(film(write_manifest), tmp_path)

        assert len(report.warnings) == 1
        assert report.warnings[0].startswith("shot b keeps the product in frame")

    def test_a_box_is_followed_in_its_shot_alone(
        self, write_manifest: Write, analysis: FakeAnalysis, tmp_path: Path
    ) -> None:
        boxes = [parse_shot_box("b=0.5:10,20,30,40")]

        report = FilmReframer(analysis, boxes).run(film(write_manifest), tmp_path)

        assert [call[3] for call in analysis.calls] == [0, 1]
        assert report.warnings == ()


class TestRefused:
    def test_a_box_for_a_shot_without_a_take(
        self, write_manifest: Write, analysis: FakeAnalysis, tmp_path: Path
    ) -> None:
        boxes = [parse_shot_box("c=0:1,1,4,4")]

        with pytest.raises(FfkitError, match="--box names c"):
            FilmReframer(analysis, boxes).run(film(write_manifest), tmp_path)
        assert analysis.calls == []

    def test_a_folder_that_holds_a_map_already(
        self, write_manifest: Write, analysis: FakeAnalysis, tmp_path: Path
    ) -> None:
        (tmp_path / MAP_NAME).write_text("{}")

        with pytest.raises(FfkitError, match="never overwrites"):
            FilmReframer(analysis).run(film(write_manifest), tmp_path)

    @pytest.mark.parametrize("text", ["0:1,1,4,4", "=0:1,1,4,4"])
    def test_a_box_that_names_no_shot(self, text: str) -> None:
        with pytest.raises(FfkitError, match="SHOT=T:X,Y,W,H"):
            parse_shot_box(text)
