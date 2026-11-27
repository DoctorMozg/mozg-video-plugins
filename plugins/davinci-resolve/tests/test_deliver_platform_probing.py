"""A platform delivery probes the master once: the plan's facts carry into the delivery."""

from __future__ import annotations

from pathlib import Path

import pytest
from deliver_platform_world import World, build_world
from dvrkit.deliver_platform_model import PlatformReport


@pytest.fixture
def world(tmp_path: Path) -> World:
    return build_world(tmp_path)


@pytest.fixture
def delivered(world: World) -> PlatformReport:
    return world.deliverer().deliver(world.request(world.master()))


class TestProbing:
    def test_the_master_is_probed_once_and_the_delivered_file_once(self, world: World) -> None:
        master = world.master()

        world.deliverer().deliver(world.request(master))

        assert [command[-1] for command in world.ffmpeg.commands("probe")] == [
            str(master),
            str(world.out),
        ]

    def test_the_delivery_goes_by_the_facts_the_plan_was_made_from(
        self, delivered: PlatformReport
    ) -> None:
        assert delivered.delivery.master is delivered.plan.master

    def test_planning_alone_probes_the_master_once_and_nothing_else(self, world: World) -> None:
        master = world.master()

        world.deliverer().plan(world.request(master))

        assert [command[-1] for command in world.ffmpeg.commands("probe")] == [str(master)]
