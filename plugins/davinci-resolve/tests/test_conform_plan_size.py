"""The timeline size of a plan: the manifest's size, unless the takes show the same picture tier
with a differently rounded long side (a pilot episode: 768x1366 declared, 768x1344 made)."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import Rig, finding_codes, finding_of, video_facts
from dvrkit.conform_model import ConformPlan
from manifest_docs import manifest

DECLARED = (768, 1366)
MADE = (768, 1344)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def take(rig: Rig, shot_id: str, order: int, size: tuple[int, int]) -> dict[str, object]:
    return rig.ok_shot(shot_id, order, clip=video_facts(rig.path(f"{shot_id}.mov"), size=size))


def plan_sized(rig: Rig, sizes: list[tuple[int, int]], declared: tuple[int, int]) -> ConformPlan:
    shots = [take(rig, f"s{n}", n, size) for n, size in enumerate(sizes, start=1)]
    return rig.plan(manifest(shots, width=declared[0], height=declared[1]))


class TestTimelineSizeFromTakes:
    def test_the_size_the_takes_share_replaces_a_derived_long_side(self, rig: Rig) -> None:
        plan = plan_sized(rig, [MADE] * 4, DECLARED)
        assert (plan.project.width, plan.project.height) == MADE
        assert "aspect_differs" not in finding_codes(plan)
        notice = finding_of(plan, "timeline_size_from_takes")
        assert notice.level == "warn"
        assert "768x1366" in notice.message
        assert "768x1344" in notice.message

    def test_the_most_common_size_wins_over_a_minority(self, rig: Rig) -> None:
        plan = plan_sized(rig, [MADE, MADE, (768, 1360)], DECLARED)
        assert (plan.project.width, plan.project.height) == MADE

    def test_a_tie_keeps_the_manifest_size(self, rig: Rig) -> None:
        plan = plan_sized(rig, [MADE, (768, 1360)], DECLARED)
        assert (plan.project.width, plan.project.height) == DECLARED
        assert "timeline_size_from_takes" not in finding_codes(plan)

    def test_takes_that_already_match_change_nothing_and_say_nothing(self, rig: Rig) -> None:
        plan = plan_sized(rig, [DECLARED] * 2, DECLARED)
        assert (plan.project.width, plan.project.height) == DECLARED
        assert "timeline_size_from_takes" not in finding_codes(plan)

    def test_a_deliberately_larger_timeline_is_kept(self, rig: Rig) -> None:
        plan = plan_sized(rig, [MADE] * 3, (1080, 1920))
        assert (plan.project.width, plan.project.height) == (1080, 1920)
        assert "timeline_size_from_takes" not in finding_codes(plan)

    def test_a_landscape_take_does_not_turn_a_portrait_timeline(self, rig: Rig) -> None:
        plan = plan_sized(rig, [(1366, 768)] * 3, DECLARED)
        assert (plan.project.width, plan.project.height) == DECLARED

    def test_a_shot_that_is_not_placed_does_not_vote(self, rig: Rig) -> None:
        refused = take(rig, "s2", 2, (768, 1360))
        refused["status"] = "refused"
        shots = [take(rig, "s1", 1, MADE), refused, take(rig, "s3", 3, (768, 1360))]
        plan = rig.plan(manifest(shots, width=DECLARED[0], height=DECLARED[1]))
        assert (plan.project.width, plan.project.height) == DECLARED


class TestSizeResolveCannotSet:
    def test_a_project_below_the_smallest_settable_size_blocks_the_plan(self, rig: Rig) -> None:
        # Measured 2026-11-19: Resolve read width 256 after 144 was set.
        plan = plan_sized(rig, [(144, 256)] * 2, (144, 256))
        blocker = finding_of(plan, "timeline_size_unsettable")
        assert blocker.level == "fail"
        assert "144x256" in blocker.message
        assert plan.blocked

    def test_the_smallest_settable_size_plans(self, rig: Rig) -> None:
        plan = plan_sized(rig, [(256, 256)] * 2, (256, 256))
        assert "timeline_size_unsettable" not in finding_codes(plan)
