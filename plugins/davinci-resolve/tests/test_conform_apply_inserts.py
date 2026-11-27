"""`dvr-conform apply` with inserts, from a manifest to a built timeline on the fake Resolve."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from conform_apply_docs import (
    EXAMPLES_DIR,
    ExampleFolder,
    InsertSpec,
    PlanFiles,
    PlanSpec,
    ShotSpec,
    StemSpec,
    World,
    shift_one_frame,
)
from dvrkit.conform_apply import ApplyResult, InputRefused
from dvrkit.conform_build import MAX_VIDEO_TRACKS
from dvrkit.conform_report import Counts

PARKED = "dvr r1 conform (failed 080000)"


def an_insert(shot_id: str, order: int, over: str, at_s: float, sound: str) -> dict[str, Any]:
    """A one second generated insert, made from the first shot of the generated-short example."""
    document = json.loads((EXAMPLES_DIR / "generated-short.json").read_text(encoding="utf-8"))
    made: dict[str, Any] = copy.deepcopy(document["shots"][0])
    made.pop("transition_in", None)
    made.update(
        {
            "shot_id": shot_id,
            "order": order,
            "planned_s": 1,
            "file": f"shots/{shot_id}.mov",
            "insert_over": over,
            "at_s": at_s,
            "insert_sound": sound,
            "criticality": "should",
        }
    )
    return made


SHOTS = [
    an_insert("i1", 5, "s01", 1, "under"),
    an_insert("i2", 6, "s01", 0.5, "add"),
    an_insert("i3", 7, "s02", 1, "own"),
]


@pytest.fixture
def chain(tmp_path: Path) -> tuple[World, PlanFiles]:
    """The example manifest with three inserts, planned, and a fake Resolve that can read it."""
    files = ExampleFolder(tmp_path, extra_shots=SHOTS).files()
    world = World(tmp_path)
    world.register(files.plan)
    return world, files


def report_of(result: ApplyResult) -> list[tuple[str, str]]:
    return [(f.level, f.code) for f in result.report.findings]


class TestFromManifestToTimeline:
    def test_the_plan_puts_the_later_insert_above_the_earlier_one_it_overlaps(
        self, chain: tuple[World, PlanFiles]
    ) -> None:
        plan = chain[1].plan

        assert [(i.shot_id, i.track, i.start_frame, i.sound) for i in plan.inserts] == [
            ("i2", 3, 12, "add"),
            ("i1", 2, 24, "under"),
            ("i3", 2, 120, "own"),
        ]

    def test_a_run_over_it_is_built_without_a_finding(self, chain: tuple[World, PlanFiles]) -> None:
        world, files = chain

        result = world.apply(files)

        assert report_of(result) == []
        assert result.report.status == "built"

    def test_the_report_counts_the_inserts(self, chain: tuple[World, PlanFiles]) -> None:
        world, files = chain

        counts = world.apply(files).report.counts

        assert (counts.pictures, counts.inserts, counts.inserts_left_out) == (4, 3, 0)

    def test_the_timeline_holds_each_insert_on_its_track(
        self, chain: tuple[World, PlanFiles]
    ) -> None:
        world, files = chain
        world.apply(files)

        assert world.items("r1", "video", 2) == [(24, 48, (0, 24)), (120, 144, (0, 24))]
        assert world.items("r1", "video", 3) == [(12, 36, (0, 24))]

    def test_the_sound_that_an_insert_adds_lies_on_its_lane(
        self, chain: tuple[World, PlanFiles]
    ) -> None:
        world, files = chain
        world.apply(files)
        (lane,) = [t.index for t in files.plan.audio_tracks if t.kind == "insert"]

        assert world.items("r1", "audio", lane) == [(12, 36, (0, 24))]

    def test_a1_is_cut_for_the_insert_that_plays_instead(
        self, chain: tuple[World, PlanFiles]
    ) -> None:
        world, files = chain
        world.apply(files)

        starts = [start for start, _, _ in world.items("r1", "audio", 1)]
        assert {120, 144} <= set(starts)

    def test_the_text_of_the_report_names_the_inserts(self, chain: tuple[World, PlanFiles]) -> None:
        world, files = chain

        assert "3 inserts (0 left out)" in world.apply(files).report.describe()


class TestWhenAnInsertIsOff:
    def test_an_insert_a_frame_late_fails_the_run_and_parks_the_timeline(
        self, chain: tuple[World, PlanFiles]
    ) -> None:
        world, files = chain
        world.on_items(shift_one_frame, "video", 3)

        result = world.apply(files)

        assert result.report.status == "failed"
        assert ("fail", "insert_missing") in report_of(result)
        assert result.report.timeline is not None
        assert result.report.timeline.parked_as == PARKED

    def test_the_counts_of_a_failed_run_say_what_was_placed(
        self, chain: tuple[World, PlanFiles]
    ) -> None:
        world, files = chain
        world.on_items(shift_one_frame, "video", 3)

        counts = world.apply(files).report.counts

        assert counts.inserts == 3


class TestRefusals:
    def test_a_plan_that_needs_more_video_tracks_than_the_limit_is_refused_before_resolve(
        self, tmp_path: Path
    ) -> None:
        world = World(tmp_path)
        spec = PlanSpec(
            shots=(ShotSpec("a", 24),),
            inserts=(InsertSpec("i1", 2, 4, track=MAX_VIDEO_TRACKS + 1),),
        )
        files = world.plan(spec)

        with pytest.raises(InputRefused, match=f"uses video track {MAX_VIDEO_TRACKS + 1}"):
            world.apply(files)

        assert world.connections == []


class TestCounts:
    def test_a_plan_that_left_an_insert_out_says_so_in_the_report(self, tmp_path: Path) -> None:
        world = World(tmp_path)
        spec = PlanSpec(
            shots=(ShotSpec("a", 24),),
            stems=(StemSpec("v", 0, 10, 2, "voice"),),
            inserts=(InsertSpec("i1", 2, 4),),
            left_out=("i9",),
        )

        counts = world.apply(world.plan(spec)).report.counts

        assert counts == Counts(1, 0, 1, 1, 1, 0, 0, 0)
