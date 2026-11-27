"""The live mix: a timeline read at the plan's places, what it leaves out and what it names."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from audit_docs import answer_none
from conform_apply_docs import PlanSpec, ShotSpec
from dvrkit.mix_live import LiveMix, read_live_mix
from dvrkit.mix_sum import plan_items
from mix_apply_world import MixWorld
from resolve_fakes import FakeItem, as_api

# The plan's 48 kHz over its 24 fps.
SAMPLES_PER_FRAME = 2000


@pytest.fixture
def world(tmp_path: Path) -> MixWorld:
    return MixWorld(tmp_path)


def live(world: MixWorld) -> LiveMix:
    return read_live_mix(as_api(world.timeline), world.files.plan)


def labels(found: LiveMix) -> list[str]:
    return [each.label for each in found.items]


class TestRead:
    def test_a_timeline_as_the_conform_left_it_reads_as_the_plan_sums(
        self, world: MixWorld
    ) -> None:
        found = live(world)

        assert found == LiveMix(plan_items(world.files.plan, {}, {})[0], (), ())

    def test_a_gain_and_fades_changed_by_hand_are_what_is_read(self, world: MixWorld) -> None:
        take = world.sound(1, 0)
        take.props["AudioVolume"] = -6.0
        take.fades = {"FadeIn": 6, "FadeOut": 2}

        first = live(world).items[0]

        assert (first.label, first.gain_db, first.fade_in, first.fade_out) == (
            "A1@0:a",
            -6.0,
            6 * SAMPLES_PER_FRAME,
            2 * SAMPLES_PER_FRAME,
        )

    def test_a_volume_at_the_measured_top_of_12_db_is_read(self, world: MixWorld) -> None:
        world.sound(1, 0).props["AudioVolume"] = 12.0

        found = live(world)

        assert (found.items[0].gain_db, found.not_modelled) == (12.0, ())

    def test_the_source_range_is_the_plans(self, world: MixWorld) -> None:
        second = live(world).items[1]

        assert (second.label, second.start, second.source_start, second.length) == (
            "A1@36:b",
            36 * SAMPLES_PER_FRAME,
            10 * SAMPLES_PER_FRAME,
            36 * SAMPLES_PER_FRAME,
        )

    def test_a_switched_off_item_is_silent_and_named_nowhere(self, world: MixWorld) -> None:
        world.sound(2).enabled = False

        found = live(world)

        assert labels(found) == ["A1@0:a", "A1@36:b", "A3@0:m"]
        assert (found.not_modelled, found.unmatched) == ((), ())

    def test_a_take_the_plan_mutes_is_left_out(self, tmp_path: Path) -> None:
        spec = PlanSpec(shots=(ShotSpec("a", 24, muted=True), ShotSpec("b", 24)))
        world = MixWorld(tmp_path, spec)

        assert labels(live(world)) == ["A1@24:b"]

    def test_only_a_plan_is_read_against(self, world: MixWorld) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan"):
            read_live_mix(as_api(world.timeline), "plan.json")  # type: ignore[arg-type]


def switch_unread(world: MixWorld) -> None:
    answer_none(world.sound(1, 0), "GetClipEnabled")


def volume_unread(world: MixWorld) -> None:
    world.sound(1, 0).props["AudioVolume"] = "loud"


def volume_above_range(world: MixWorld) -> None:
    world.sound(1, 0).props["AudioVolume"] = 13.0


def fades_unread(world: MixWorld) -> None:
    answer_none(world.sound(1, 0), "GetFades")


def fades_past_the_item(world: MixWorld) -> None:
    world.sound(1, 0).fades = {"FadeIn": 20, "FadeOut": 20}


def trimmed_by_hand(world: MixWorld) -> None:
    world.sound(1, 0).end -= 1


def track_of_six(world: MixWorld) -> None:
    world.timeline.audio_subtypes[3] = "5.1"


class TestNotModelled:
    @pytest.mark.parametrize(
        ("change", "label", "reason"),
        [
            (switch_unread, "A1@0:a", "its switch reads None: whether it plays is unknown"),
            (volume_unread, "A1@0:a", "its volume reads no number"),
            (volume_above_range, "A1@0:a", "its volume reads +13.0 dB, above the measured +12 dB"),
            (fades_unread, "A1@0:a", "its fades read {}, no whole frames that fit its 24"),
            (fades_past_the_item, "A1@0:a", "no whole frames that fit its 24"),
            (trimmed_by_hand, "A1@0:a", "its length reads 23 frames where the plan has 24"),
            (track_of_six, "A3@0:m", "its track reads '5.1', so the render level is unknown"),
        ],
    )
    def test_an_item_whose_render_level_is_unknown_is_named_with_why(
        self, world: MixWorld, change: Callable[[MixWorld], None], label: str, reason: str
    ) -> None:
        change(world)

        found = live(world)

        assert [each.label for each in found.not_modelled] == [label]
        assert reason in found.not_modelled[0].reason
        assert label not in labels(found)


class TestUnmatched:
    def test_an_item_missing_from_its_place_is_named(self, world: MixWorld) -> None:
        world.timeline.items.remove(world.sound(1, 1))

        found = live(world)

        assert found.unmatched == ("A1@36:b: no item where the plan puts it",)
        assert labels(found) == ["A1@0:a", "A2@5:v", "A3@0:m"]

    def test_an_item_the_plan_does_not_place_is_named_on_any_track(self, world: MixWorld) -> None:
        timeline = world.timeline
        origin = timeline.GetStartFrame()
        timeline.tracks["audio"] = 4
        for track, frame in ((2, 50), (4, 0)):
            begin = origin + frame
            timeline.add(FakeItem(timeline, "audio", track, begin, begin + 10, (0, 10), "x.wav"))

        assert live(world).unmatched == (
            "A2@50: an item the plan does not place",
            "A4@0: an item the plan does not place",
        )
