"""The documented apply script grades the clips of every video track and reads each one back."""

from __future__ import annotations

import re
import sys
import types
from pathlib import Path

import pytest
from conftest import Studio
from dvrkit.errors import ResolveError
from resolve_fakes import FakeItem, FakeTimeline

SCRIPT_DOC = Path(__file__).parents[1] / "skills/resolve-colour/references/apply-grade-script.md"
SLOPE = ["--slope", "1.05", "1.0", "0.95"]


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    text = SCRIPT_DOC.read_text(encoding="utf-8")
    source = re.search(r"```python\n(.*?)\n```", text, re.DOTALL)
    assert source is not None
    module = types.ModuleType("apply_grade")
    monkeypatch.setitem(sys.modules, "apply_grade", module)
    exec(compile(source.group(1), str(SCRIPT_DOC), "exec"), module.__dict__)
    monkeypatch.setattr(module, "SETTLE_S", 0.0)
    return module


@pytest.fixture
def timeline(studio: Studio) -> FakeTimeline:
    made = studio.project.pool.CreateEmptyTimeline("graded")
    made.AddTrack("video")
    made.AddTrack("video")
    return made


def clip(timeline: FakeTimeline, track: int, start: int, end: int) -> FakeItem:
    first = timeline.GetStartFrame()
    item = FakeItem(timeline, "video", track, first + start, first + end, (0, end - start), "c")
    timeline.add(item)
    return item


def grade_for(script: types.ModuleType, *extra: str, version: str = "warm1") -> object:
    args = script.parse_args(["graded", "all", "--version", version, *extra])
    return script.build_grade(args)


class TestGradesEveryVideoTrack:
    def test_all_grades_the_clips_on_v2_and_v3_too(
        self, studio: Studio, timeline: FakeTimeline, script: types.ModuleType
    ) -> None:
        items = [clip(timeline, 1, 0, 30), clip(timeline, 2, 0, 30), clip(timeline, 3, 10, 20)]

        report = script.run_grade(studio.session, "graded", "all", grade_for(script, *SLOPE))

        assert all(item.version == "warm1" and item.cdl is not None for item in items)
        assert [line for line in report if line.startswith("clip")] == [
            "clip V1:1 'c'",
            "clip V2:1 'c'",
            "clip V3:1 'c'",
        ]

    def test_a_label_picks_one_clip_and_leaves_the_others_alone(
        self, studio: Studio, timeline: FakeTimeline, script: types.ModuleType
    ) -> None:
        v1, v2 = clip(timeline, 1, 0, 30), clip(timeline, 2, 0, 30)
        other = clip(timeline, 2, 30, 60)

        script.run_grade(studio.session, "graded", "V2:2", grade_for(script, *SLOPE))

        assert (v1.version, v2.version, other.version) == ("Version 1", "Version 1", "warm1")
        assert (v1.cdl, v2.cdl) == (None, None)

    def test_a_grade_that_did_not_take_on_v2_is_named(
        self,
        studio: Studio,
        timeline: FakeTimeline,
        script: types.ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        clip(timeline, 1, 0, 30)
        stuck = clip(timeline, 2, 0, 30)
        stuck.ignore.add("LUT")
        (tmp_path / "look.cube").write_text("LUT_3D_SIZE 2\n")
        studio.project.lut_root = tmp_path
        monkeypatch.setattr(script, "lut_name_for", lambda spec: "look.cube")

        with pytest.raises(ResolveError, match=r"V2:1.*LUT"):
            script.run_grade(
                studio.session,
                "graded",
                "all",
                script.Grade(None, Path("look.cube"), "look1", None, None),
            )
