"""The read-back of logos and titles: one finding for each way the cut differs from the plan."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from audit_docs import Built
from conform_apply_docs import PlanSpec, ShotSpec, World
from test_conform_build_graphics import logo_at, title_at


@pytest.fixture
def graphic(tmp_path: Path) -> Built:
    world = World(tmp_path)
    spec = PlanSpec(
        shots=(ShotSpec("a", 24), ShotSpec("b", 36)),
        logos=(logo_at(tmp_path),),
        titles=(title_at(tmp_path, track=3),),
    )
    return Built(world, spec)


def test_a_timeline_laid_out_like_the_plan_has_no_finding(graphic: Built) -> None:
    assert graphic.audit() == ()


def test_a_logo_that_is_gone_is_a_failure_at_its_place(graphic: Built) -> None:
    graphic.timeline.items.remove(graphic.item("video", 2))

    assert [(f.code, f.path, f.message) for f in graphic.audit()] == [
        ("graphic_missing", "/logos/0", "logo mark is not on V2 at frame 6")
    ]


def test_a_title_a_frame_late_is_missing_at_its_place(graphic: Built) -> None:
    graphic.item("video", 3).start += 1

    assert graphic.marks() == [("fail", "graphic_missing", "/titles/0")]


def test_a_logo_of_the_wrong_length_is_named(graphic: Built) -> None:
    graphic.item("video", 2).end -= 1

    (finding,) = graphic.audit()
    assert (finding.code, finding.path) == ("graphic_length", "/logos/0")
    assert "lasts 29 frames on V2, the plan says 30" in finding.message


def test_a_plan_without_graphics_reads_none(tmp_path: Path) -> None:
    built = Built(World(tmp_path), replace(PlanSpec(), logos=(), titles=()))

    assert built.audit() == ()
