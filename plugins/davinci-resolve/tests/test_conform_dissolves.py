"""Dissolves: added on the picture that ends at the cut after the clips, read back as spans."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from audit_docs import Built
from conform_apply_docs import PlanSpec, ShotSpec, World, answer_instead
from dvrkit.conform_audit import has_failed
from dvrkit.conform_build import DISSOLVE, BuildError
from resolve_fakes import FakeItem

# Two shots cut from one file, so both sides of the cut have frames to spare for 8 frames.
DISSOLVED = PlanSpec(
    shots=(
        ShotSpec("a", 24, file="ab.mov"),
        ShotSpec("b", 24, source_in=30, file="ab.mov", dissolve_in=8),
    )
)
PLAIN = PlanSpec(shots=(DISSOLVED.shots[0], replace(DISSOLVED.shots[1], dissolve_in=None)))
SPAN = (20, 28)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@pytest.fixture
def built(world: World) -> Built:
    return Built(world, DISSOLVED)


def last_index(names: list[str], name: str) -> int:
    return len(names) - 1 - names[::-1].index(name)


class TestPlacing:
    def test_the_dissolve_is_asked_of_the_outgoing_picture_and_lands_centred_on_the_cut(
        self, world: World
    ) -> None:
        builder = world.build(world.plan(DISSOLVED))

        assert world.log.arguments("AddTransition") == [({**DISSOLVE, "duration": 8},)]
        assert world.items("r1", "video", 1) == [
            (0, 24, (0, 24)),
            (*SPAN, (0, 0)),
            (24, 48, (30, 54)),
        ]
        assert builder.progress.dissolves == 1

    def test_dissolves_come_after_every_clip_and_before_the_markers(self, world: World) -> None:
        world.build(world.plan(DISSOLVED))
        names = world.log.names

        assert names.index("AddTransition") > last_index(names, "AppendToTimeline")

    def test_a_plan_without_dissolves_asks_for_none(self, world: World) -> None:
        builder = world.build(world.plan(PLAIN))

        assert "AddTransition" not in world.log.names
        assert builder.progress.dissolves == 0

    def test_a_dissolve_resolve_refuses_stops_the_build_and_names_the_cut(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer_instead(monkeypatch, FakeItem, "AddTransition", None)

        builder, error = world.failing_build(world.plan(DISSOLVED))

        assert isinstance(error, BuildError)
        assert str(error) == "Resolve refused the dissolve into shot b at frame 24 (8 frames)"
        assert builder.progress.dissolves == 0

    def test_a_cut_no_picture_ends_at_stops_the_build_before_any_call(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer_instead(monkeypatch, FakeItem, "GetEnd", 23.5)

        _, error = world.failing_build(world.plan(DISSOLVED))

        assert str(error) == (
            "the dissolve into shot b at frame 24 has no picture on V1 ending at its cut"
        )
        assert "AddTransition" not in world.log.names

    def test_a_run_with_a_dissolve_is_built_and_its_audit_finds_nothing(self, world: World) -> None:
        result = world.apply(world.plan(DISSOLVED))

        assert result.report.status == "built"
        assert [finding.code for finding in result.report.findings] == []


def drop(item: FakeItem) -> None:
    item.timeline.items.remove(item)


def shorten(item: FakeItem) -> None:
    item.start, item.end = item.start + 2, item.end - 2


def move_off_the_cut(item: FakeItem) -> None:
    item.start, item.end = item.start - 10, item.end - 10


class TestReadBack:
    def test_a_dissolve_that_spans_its_cut_as_planned_has_no_finding(self, built: Built) -> None:
        assert built.audit() == ()

    @pytest.mark.parametrize(
        ("change", "marks"),
        [
            pytest.param(
                drop, [("warn", "dissolve_missing", "/segments/1/dissolve_in")], id="gone"
            ),
            pytest.param(
                shorten, [("warn", "dissolve_span", "/segments/1/dissolve_in")], id="shortened"
            ),
            pytest.param(
                move_off_the_cut,
                [
                    ("warn", "dissolve_missing", "/segments/1/dissolve_in"),
                    ("warn", "dissolve_unexpected", ""),
                ],
                id="off-the-cut",
            ),
        ],
    )
    def test_a_dissolve_that_differs_only_warns(
        self, built: Built, change: Callable[[FakeItem], None], marks: list[tuple[str, str, str]]
    ) -> None:
        change(built.item("video", 1, 1))

        assert built.marks() == marks
        assert not has_failed(built.audit())

    def test_the_span_read_is_named_beside_the_planned_one(self, built: Built) -> None:
        shorten(built.item("video", 1, 1))

        (finding,) = built.audit()

        assert finding.message == (
            "the dissolve into shot b spans frames 22 to 26, the plan says 20 to 28"
        )

    def test_a_transition_the_plan_lacks_is_named_by_its_frames(self, world: World) -> None:
        plain = Built(world, PLAIN)
        start, end = (plain.origin + frame for frame in SPAN)
        plain.timeline.add(FakeItem(plain.timeline, "transition", 1, start, end, (0, 0), "x"))

        (finding,) = plain.audit()

        assert (finding.level, finding.code) == ("warn", "dissolve_unexpected")
        assert finding.message == "V1 holds a transition from frame 20 to 28 that the plan lacks"

    def test_the_pictures_under_a_dissolve_are_read_like_any_other(self, built: Built) -> None:
        built.item("video", 1, 2).start += 1

        assert ("fail", "picture_missing", "/segments/1") in built.marks()
