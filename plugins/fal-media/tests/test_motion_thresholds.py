"""The thresholds of the scan: what ships with its units, what the reader refuses."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from falkit.config import MOTION_SCAN_PATH
from falkit.motion_thresholds import (
    MotionThresholds,
    MotionThresholdsError,
    shipped_thresholds,
)

NAMES = (
    "cut_diff",
    "flash_diff",
    "flash_alike_diff",
    "flash_max_frames",
    "black_luma",
    "freeze_diff",
    "freeze_min_s",
    "start_window_s",
    "start_unlike_diff",
    "start_jump_diff",
)
IMPACT_NAMES = ("jump_diff", "jump_ratio", "baseline_s", "max_share", "gap_s")


@pytest.fixture
def document() -> dict[str, object]:
    loaded = json.loads(MOTION_SCAN_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def with_value(document: dict[str, object], name: str, value: object) -> dict[str, object]:
    changed = copy.deepcopy(document)
    thresholds = changed["thresholds"]
    assert isinstance(thresholds, dict)
    thresholds[name]["value"] = value
    return changed


def impact_of(document: dict[str, object]) -> dict[str, Any]:
    impact = document["impact"]
    assert isinstance(impact, dict)
    return impact


def refusal(document: object) -> str:
    with pytest.raises(MotionThresholdsError) as caught:
        MotionThresholds.parse(document, "data")
    return str(caught.value)


class TestWhatShips:
    def test_the_shipped_file_reads_and_names_its_version_and_source(self) -> None:
        found = shipped_thresholds()

        assert found.version == "start-1"
        assert "UNTESTED" in found.source

    def test_every_threshold_says_its_unit_and_what_it_decides(
        self, document: dict[str, object]
    ) -> None:
        thresholds = document["thresholds"]
        assert isinstance(thresholds, dict)

        assert tuple(thresholds) == NAMES
        for name in NAMES:
            assert thresholds[name]["unit"].strip(), name
            assert thresholds[name]["means"].strip(), name

    def test_the_values_reach_the_dataclass_in_their_own_fields(
        self, document: dict[str, object]
    ) -> None:
        found = shipped_thresholds()
        thresholds = document["thresholds"]
        assert isinstance(thresholds, dict)

        for name in NAMES:
            assert getattr(found, name) == thresholds[name]["value"], name
        assert isinstance(found.flash_max_frames, int)

    def test_the_raster_size_is_read(self) -> None:
        found = shipped_thresholds()

        assert (found.raster_width, found.raster_height) == (64, 36)

    def test_the_reader_is_cached_per_process(self) -> None:
        assert shipped_thresholds() is shipped_thresholds()


class TestRefusing:
    @pytest.mark.parametrize("document", [[], None, "x", 3])
    def test_a_document_that_is_not_an_object(self, document: object) -> None:
        assert "must be an object" in refusal(document)

    def test_a_missing_part_is_named(self, document: dict[str, object]) -> None:
        del document["thresholds"]

        assert "lacks thresholds" in refusal(document)

    def test_an_unknown_part_is_named(self, document: dict[str, object]) -> None:
        document["colour"] = 1

        assert "has unexpected colour" in refusal(document)

    @pytest.mark.parametrize("version", [2, "1", 1.5, None])
    def test_another_schema_version(self, document: dict[str, object], version: object) -> None:
        document["schema_version"] = version

        assert "schema_version: must be 1" in refusal(document)

    def test_a_threshold_that_is_missing(self, document: dict[str, object]) -> None:
        thresholds = document["thresholds"]
        assert isinstance(thresholds, dict)
        del thresholds["cut_diff"]

        assert "lacks cut_diff" in refusal(document)

    def test_a_threshold_without_a_unit_or_a_meaning(self, document: dict[str, object]) -> None:
        thresholds = document["thresholds"]
        assert isinstance(thresholds, dict)
        del thresholds["black_luma"]["unit"]

        assert "thresholds/black_luma: lacks unit" in refusal(document)

    def test_a_blank_meaning(self, document: dict[str, object]) -> None:
        thresholds = document["thresholds"]
        assert isinstance(thresholds, dict)
        thresholds["freeze_min_s"]["means"] = "  "

        assert "thresholds/freeze_min_s/means: must be a non-empty text" in refusal(document)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            pytest.param("cut_diff", 0, id="a cut at no difference"),
            pytest.param("cut_diff", 300, id="a cut above the grey scale"),
            pytest.param("cut_diff", "30", id="text for a number"),
            pytest.param("cut_diff", True, id="a flag for a number"),
            pytest.param("flash_max_frames", 2.5, id="half a frame"),
            pytest.param("flash_max_frames", 0, id="no frame"),
            pytest.param("flash_max_frames", 11, id="a flash that is a shot"),
            pytest.param("freeze_min_s", 0, id="a freeze of no time"),
            pytest.param("freeze_min_s", 500, id="a freeze in minutes"),
            pytest.param("black_luma", 200, id="black that is bright"),
            pytest.param("start_window_s", 30, id="a start of half a minute"),
        ],
    )
    def test_a_value_outside_its_range_is_named_with_its_range(
        self, document: dict[str, object], name: str, value: object
    ) -> None:
        problem = refusal(with_value(document, name, value))

        assert f"thresholds/{name}/value: must be a" in problem
        assert " from " in problem

    def test_a_flash_alike_limit_at_or_above_the_flash_limit_finds_no_flash(
        self, document: dict[str, object]
    ) -> None:
        changed = with_value(document, "flash_alike_diff", 25)

        assert "flash_alike_diff: must be below flash_diff" in refusal(changed)

    def test_a_freeze_limit_at_or_above_the_alike_limit_is_no_repeat(
        self, document: dict[str, object]
    ) -> None:
        changed = with_value(with_value(document, "flash_alike_diff", 0.1), "freeze_diff", 0.5)

        assert "freeze_diff: must be below flash_alike_diff" in refusal(changed)

    @pytest.mark.parametrize("size", [4, 1000, 36.5, "64"])
    def test_a_raster_size_that_cannot_be_measured(
        self, document: dict[str, object], size: object
    ) -> None:
        raster = document["raster"]
        assert isinstance(raster, dict)
        raster["width"] = size

        assert "raster/width: must be a whole number from 8 to 256" in refusal(document)


class TestTheImpactPass:
    def test_its_source_says_it_is_untested_and_chosen_on_synthetic_clips(self) -> None:
        source = shipped_thresholds().impact.source

        assert source.startswith("UNTESTED")
        assert "synthetic clips only" in source
        assert "2026-11-03" in source

    def test_its_picture_is_finer_than_the_scan_and_cut_into_a_grid(self) -> None:
        found = shipped_thresholds()

        assert (found.impact.raster_width, found.impact.raster_height) == (160, 90)
        assert (found.impact.columns, found.impact.rows) == (8, 6)
        assert found.impact.raster_width > found.raster_width
        assert found.impact.raster_height > found.raster_height

    def test_every_impact_threshold_says_its_unit_and_reaches_its_field(
        self, document: dict[str, object]
    ) -> None:
        thresholds = impact_of(document)["thresholds"]
        found = shipped_thresholds().impact

        assert tuple(thresholds) == IMPACT_NAMES
        assert all(str(thresholds[name]["unit"]).strip() for name in IMPACT_NAMES)
        assert all(str(thresholds[name]["means"]).strip() for name in IMPACT_NAMES)
        assert {name: getattr(found, name) for name in IMPACT_NAMES} == {
            name: thresholds[name]["value"] for name in IMPACT_NAMES
        }

    def test_a_missing_impact_block_is_named(self, document: dict[str, object]) -> None:
        del document["impact"]

        assert "the file: lacks impact" in refusal(document)

    @pytest.mark.parametrize(
        ("key", "problem"),
        [
            pytest.param("grid", "impact: lacks grid", id="no grid"),
            pytest.param("what", "impact: lacks what", id="no meaning"),
            pytest.param("thresholds", "impact: lacks thresholds", id="no thresholds"),
        ],
    )
    def test_a_missing_part_of_the_block_is_named(
        self, document: dict[str, object], key: str, problem: str
    ) -> None:
        del impact_of(document)[key]

        assert problem in refusal(document)

    def test_an_unknown_part_of_the_block_is_named(self, document: dict[str, object]) -> None:
        impact_of(document)["colour"] = {}

        assert "impact: has unexpected colour" in refusal(document)

    def test_a_blank_source_is_refused(self, document: dict[str, object]) -> None:
        impact_of(document)["source"] = " "

        assert "impact/source: must be a non-empty text" in refusal(document)

    @pytest.mark.parametrize(
        ("width", "height"),
        [pytest.param(32, 90, id="narrower"), pytest.param(160, 18, id="lower")],
    )
    def test_a_picture_coarser_than_the_scan_is_refused(
        self, document: dict[str, object], width: int, height: int
    ) -> None:
        impact_of(document)["raster"].update(width=width, height=height)

        assert f"impact/raster: {width}x{height} must be at least the scan's own 64x36" in refusal(
            document
        )

    def test_a_picture_size_beyond_the_limits_is_refused(self, document: dict[str, object]) -> None:
        impact_of(document)["raster"]["width"] = 300

        assert "impact/raster/width: must be a whole number from 8 to 256" in refusal(document)

    @pytest.mark.parametrize(
        ("key", "value", "highest"),
        [
            pytest.param("columns", 0, 32, id="no column"),
            pytest.param("columns", 33, 32, id="more columns than allowed"),
            pytest.param("rows", 2.5, 32, id="half a row"),
            pytest.param("rows", "6", 32, id="text"),
        ],
    )
    def test_a_grid_that_cannot_be_cut_is_refused(
        self, document: dict[str, object], key: str, value: object, highest: int
    ) -> None:
        impact_of(document)["grid"][key] = value

        assert f"impact/grid/{key}: must be a whole number from 1 to {highest}" in refusal(document)

    def test_a_grid_with_more_cells_than_pixels_is_refused(
        self, document: dict[str, object]
    ) -> None:
        raster = document["raster"]
        assert isinstance(raster, dict)
        raster.update(width=8, height=8)
        impact_of(document)["raster"].update(width=10, height=9)
        impact_of(document)["grid"]["rows"] = 10

        assert "impact/grid/rows: must be a whole number from 1 to 9" in refusal(document)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            pytest.param("jump_diff", 0, id="a jump of nothing"),
            pytest.param("jump_diff", 300, id="a jump above the grey scale"),
            pytest.param("jump_ratio", 1, id="a ratio that any change meets"),
            pytest.param("baseline_s", 3, id="a baseline of seconds"),
            pytest.param("max_share", 1, id="every cell at once is a cut"),
            pytest.param("gap_s", 0, id="no gap"),
            pytest.param("gap_s", "0.5", id="text"),
        ],
    )
    def test_an_impact_threshold_outside_its_range_is_named(
        self, document: dict[str, object], name: str, value: object
    ) -> None:
        impact_of(document)["thresholds"][name]["value"] = value

        assert f"impact/thresholds/{name}/value: must be a number from" in refusal(document)

    def test_a_missing_impact_threshold_is_named(self, document: dict[str, object]) -> None:
        del impact_of(document)["thresholds"]["gap_s"]

        assert "impact/thresholds: lacks gap_s" in refusal(document)


class TestLoading:
    def test_a_file_that_is_not_there_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(MotionThresholdsError, match="motion scan data"):
            MotionThresholds.load(tmp_path / "gone.json")

    def test_a_file_that_is_not_json_is_named(self, tmp_path: Path) -> None:
        path = tmp_path / "broken.json"
        path.write_text("{ not json", encoding="utf-8")

        with pytest.raises(MotionThresholdsError, match=r"broken\.json"):
            MotionThresholds.load(path)

    def test_a_file_with_the_same_content_reads_the_same(
        self, document: dict[str, object], tmp_path: Path
    ) -> None:
        path = tmp_path / "copy.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        assert MotionThresholds.load(path) == shipped_thresholds()
