"""The crop path compiled into the filtergraph, and the side file that names it."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from builders import FakeProber, Write, document, facts, shot
from ffkit.errors import ManifestError, PlanError
from ffkit.graph import compile_plan
from ffkit.plan import Planner, RenderPlan
from ffkit.reframe_path import CropShot, Key, crop_filter, fixed, load_reframes, parse_path

GOLDEN = Path(__file__).parent / "golden" / "reframe.graph.txt"
UPDATE = "FFKIT_UPDATE_GOLDEN"
SIZE = (1920, 1080)

DRIFT = CropShot(0, 4, 608, 1080, (Key(0, 100, 0), Key(1, 300, 0), Key(3, 300, 0), Key(4, 200, 0)))


def path_document(*shots: CropShot) -> dict[str, object]:
    return {
        "schema": "ffkit-reframe/1",
        "src_w": 1920,
        "src_h": 1080,
        "shots": [
            {
                "start": each.start,
                "end": each.end,
                "w": each.w,
                "h": each.h,
                "keys": [{"t": k.t, "x": k.x, "y": k.y} for k in each.keys],
            }
            for each in shots
        ],
    }


def plan_with(write_manifest: Write, side: dict[str, Any], tmp_path: Path) -> RenderPlan:
    doc = document(
        [shot("a", 1, in_s=1, out_s=3, planned_s=2), shot("b", 2, in_s=0, out_s=1, planned_s=1)],
        fit="fill",
        width=108,
        height=192,
    )
    known = FakeProber(
        facts("/media/a.mp4", size=SIZE, seconds=6), facts("/media/b.mp4", size=SIZE, seconds=6)
    )
    reframe_file = tmp_path / "side.json"
    reframe_file.write_text(json.dumps(side), encoding="utf-8")
    return Planner(known, reframes=load_reframes(reframe_file)).plan(write_manifest(doc))


class TestCropFilter:
    def test_a_path_is_one_balanced_expression_in_the_stream_time(self) -> None:
        text = crop_filter(DRIFT, 1.0)
        assert text.startswith("crop=w=608:h=1080:x='round(if(lt(t,")
        assert text.endswith(":y='0':exact=1")
        # The stream starts at source time 1 s: the key at 3 s is at t = 2.
        assert "lt(t,2)" in text

    def test_a_fixed_window_has_plain_numbers(self) -> None:
        window = fixed(40, 10, 600, 1000).shots[0]
        assert crop_filter(window, 5.0) == "crop=w=600:h=1000:x='40':y='10':exact=1"

    def test_a_long_path_nests_as_deep_as_its_logarithm(self) -> None:
        keys = tuple(Key(i * 0.1, 100 + i % 7, 0) for i in range(400))
        text = crop_filter(CropShot(0, 40, 608, 1080, keys), 0.0)
        depth = max(
            text[: index + 1].count("(") - text[: index + 1].count(")")
            for index in range(len(text))
        )
        assert depth < 40


class TestSideFile:
    def test_a_name_loads_the_path_beside_the_side_file(self, tmp_path: Path) -> None:
        (tmp_path / "p.json").write_text(json.dumps(path_document(DRIFT)), encoding="utf-8")
        (tmp_path / "side.json").write_text(json.dumps({"a": "p.json"}), encoding="utf-8")
        found = load_reframes(tmp_path / "side.json")
        assert found["a"].shots[0].keys[1] == Key(1, 300, 0)
        assert found["a"].source_size == (1920, 1080)

    def test_an_object_is_a_fixed_window(self, tmp_path: Path) -> None:
        (tmp_path / "side.json").write_text(
            json.dumps({"*": {"x": 5, "y": 6, "w": 7, "h": 8}}), encoding="utf-8"
        )
        window = load_reframes(tmp_path / "side.json")["*"].shots[0]
        assert (window.w, window.h, window.keys) == (7, 8, (Key(0, 5, 6),))

    @pytest.mark.parametrize(
        "content",
        [
            {"schema": "other/1", "shots": []},
            {"schema": "ffkit-reframe/1", "shots": []},
            {
                "schema": "ffkit-reframe/1",
                "shots": [{"start": 0, "end": 1, "w": 1, "h": 9, "keys": []}],
            },
        ],
    )
    def test_a_path_that_is_not_one_is_refused(self, content: dict[str, object]) -> None:
        with pytest.raises(ManifestError):
            parse_path(content, "p.json")

    def test_a_missing_path_file_is_named(self, tmp_path: Path) -> None:
        (tmp_path / "side.json").write_text(json.dumps({"a": "gone.json"}), encoding="utf-8")
        with pytest.raises(ManifestError, match=r"gone\.json"):
            load_reframes(tmp_path / "side.json")


class TestCompile:
    def test_the_graph_of_a_reframed_film_is_unchanged(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        cut = CropShot(2, 6, 405, 720, (Key(2, 10, 20), Key(6, 500, 100)))
        (tmp_path / "p.json").write_text(json.dumps(path_document(DRIFT, cut)), encoding="utf-8")
        side = {"a": "p.json", "b": {"x": 40, "y": 0, "w": 608, "h": 1080}}
        text = compile_plan(plan_with(write_manifest, side, tmp_path)).script
        if os.environ.get(UPDATE):
            GOLDEN.write_text(text, encoding="utf-8")
        assert text == GOLDEN.read_text(encoding="utf-8")

    def test_the_crop_comes_before_the_fit_to_the_output_size(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        side = {"*": {"x": 40, "y": 0, "w": 608, "h": 1080}}
        script = compile_plan(plan_with(write_manifest, side, tmp_path)).script
        for line in script.splitlines():
            if "crop=w=608" in line:
                assert line.index("crop=w=608") < line.index("scale=108:192")

    def test_a_piece_over_two_crop_shots_is_cut_where_the_second_begins(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        cut = CropShot(2, 6, 405, 720, (Key(2, 10, 20), Key(6, 500, 100)))
        (tmp_path / "p.json").write_text(json.dumps(path_document(DRIFT, cut)), encoding="utf-8")
        script = compile_plan(plan_with(write_manifest, {"a": "p.json"}, tmp_path)).script
        # Shot a plays source 1 to 3 s: the cut at 2 s is one second in.
        assert "trim=start=0.000000:end=1.000000" in script
        assert "trim=start=1.000000:end=" in script
        assert "concat=n=2:v=1:a=0" in script

    def test_a_shot_without_an_entry_is_left_alone(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        script = compile_plan(
            plan_with(write_manifest, {"b": {"x": 0, "y": 0, "w": 608, "h": 1080}}, tmp_path)
        ).script
        assert script.count("crop=w=608") == 1

    def test_a_path_made_for_another_picture_size_stops_the_plan(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        wrong = path_document(DRIFT) | {"src_w": 1280, "src_h": 720}
        (tmp_path / "p.json").write_text(json.dumps(wrong), encoding="utf-8")
        with pytest.raises(PlanError, match="1280x720"):
            plan_with(write_manifest, {"a": "p.json"}, tmp_path)
