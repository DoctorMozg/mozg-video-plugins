"""The safe area of a frame: the widest margin of every placement of its aspect."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from ffkit.errors import FfkitError
from ffkit.safe_area import SAFE_FILE, Insets, strictest

ROWS = [
    {"name": "a", "aspect": "9:16", "top": 0.1, "bottom": 0.3, "left": 0.05, "right": 0.2},
    {"name": "b", "aspect": "9:16", "top": 0.2, "bottom": 0.25, "left": 0.1, "right": 0.1},
    {"name": "c", "aspect": "1:1", "top": 0.4, "bottom": 0.4, "left": 0.4, "right": 0.4},
]


@pytest.fixture
def safe_file(tmp_path: Path) -> Path:
    path = tmp_path / "safe.json"
    path.write_text(json.dumps({"schema_version": 1, "placements": ROWS}))
    return path


class TestStrictest:
    def test_each_edge_takes_the_widest_margin_of_the_aspect(self, safe_file: Path) -> None:
        assert strictest(1080, 1920, safe_file) == Insets(0.2, 0.2, 0.3, 0.1)

    def test_a_frame_rounded_to_even_pixels_is_the_same_aspect(self, safe_file: Path) -> None:
        assert strictest(202, 360, safe_file) == Insets(0.2, 0.2, 0.3, 0.1)

    def test_an_aspect_no_placement_names_keeps_the_broadcast_margin(self, safe_file: Path) -> None:
        assert strictest(1920, 1080, safe_file).percent() == [5.0, 5.0, 5.0, 5.0]

    def test_a_frame_without_size_is_refused(self, safe_file: Path) -> None:
        with pytest.raises(ValueError, match="positive size"):
            strictest(0, 1920, safe_file)

    def test_a_file_without_placements_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("{}")

        with pytest.raises(FfkitError, match="cannot be read"):
            strictest(1080, 1920, path)


class TestTheShippedFile:
    def test_every_placement_leaves_room_and_names_its_source(self) -> None:
        rows = json.loads(SAFE_FILE.read_text())["placements"]

        for row in rows:
            assert row["top"] + row["bottom"] < 0.9
            assert row["left"] + row["right"] < 0.9
            assert all(row[key] for key in ("source", "population", "read_on"))
