"""CDL proposals toward the hero of a scene, its key shot or else its longest: the slope that
undoes a known gain, the shots that get none, and the reasons a slope is not proposed."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conform_model_docs import (
    empty_plan,
    gap_segment,
    insert_file,
    insert_placement,
    picture_file,
    project,
    shot_segment,
    text_of,
    without,
)
from dvrkit.cdl_edl import Cdl
from dvrkit.cdl_propose import SLOPE_RANGE, hero_of, proposal, scenes, slope_toward
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import ShotKey
from dvrkit.cut_colour import CutColour
from dvrkit.cut_frames import Layer
from dvrkit.master_frames import Rgb, Shape
from dvrkit.probe_rules import QcFinding
from render_docs import good_master, timeline_facts

WIDTH, HEIGHT = 32, 18
FACTS = replace(good_master(timeline_facts()), width=WIDTH, height=HEIGHT, fps=24.0)
GAIN = (1.2, 1.0, 0.85)
# Code values kept clear of 0 and 255, so that the gain clips nothing.
TEXTURE = np.random.default_rng(7).integers(40, 180, size=(HEIGHT, WIDTH, 3)).astype(np.float64)


def layer(shot: str, start: int, end: int, scene: str = "sc1", key: ShotKey | None = None) -> Layer:
    return Layer(shot, 1, start, end, 0, f"shot:{shot}", scene, key)


def segment(
    shot: str, start: int, frames: int, scene: str = "sc1", key: ShotKey | None = None
) -> Any:  # noqa: ANN401
    return shot_segment(
        shot_id=shot,
        scene_id=scene,
        media_key=f"shot:{shot}",
        start_frame=start,
        frames=frames,
        source_in=0,
        source_out=frames,
        key=key,
    )


def plan_of(*segments: Any, inserts: tuple[Any, ...] = ()) -> ConformPlan:  # noqa: ANN401
    shots = {s.shot_id for s in segments if s.kind == "shot"}
    files = [
        picture_file(key=f"shot:{shot}", path=f"/work/{shot}.mov", width=WIDTH, height=HEIGHT)
        for shot in sorted(shots)
    ]
    return empty_plan(
        media=(*files, *([insert_file()] if inserts else [])),
        segments=segments,
        inserts=inserts,
        project=project(width=WIDTH, height=HEIGHT),
    )


class Master:
    """A master whose frame shows the texture under the gain `paint` gives that frame."""

    def __init__(self, paint: Callable[[int], tuple[float, float, float]]) -> None:
        self._paint = paint

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        yield iter([(number, self._picture(number)) for number in sorted(set(numbers))])

    def _picture(self, number: int) -> Rgb:
        gain = np.array(self._paint(number))
        picture: Rgb = np.clip(np.rint(TEXTURE * gain), 0, 255).astype(np.uint8)
        return picture


def checked(
    plan: ConformPlan, paint: Callable[[int], tuple[float, float, float]]
) -> list[QcFinding]:
    return CutColour(plan, Master(paint))(Path("/renders/m.mov"), FACTS)


def slope_in(finding: QcFinding) -> tuple[float, ...]:
    words = finding.message.split("SetCDL slope ")[1].split()
    return tuple(float(word) for word in words[:3])


class TestSlope:
    def test_a_gain_is_undone_exactly_on_flat_means(self) -> None:
        cdl = slope_toward((0.6, 0.5, 0.34), (0.5, 0.5, 0.4))

        assert cdl == Cdl(slope=(0.8333, 1.0, 1.1765))

    def test_a_dark_channel_gives_no_slope(self) -> None:
        assert slope_toward((0.5, 0.5, 0.01), (0.5, 0.5, 0.5)) == (
            "a channel mean is under 0.02 of full scale"
        )

    def test_a_slope_past_the_range_is_not_proposed(self) -> None:
        low, high = SLOPE_RANGE

        assert isinstance(slope_toward((0.5, 0.5, 0.5), (0.5 * low, 0.5, 0.5)), Cdl)
        assert slope_toward((0.5, 0.5, 0.5), (0.5, 0.5, 0.8)) == (
            f"slope 1.0000 1.0000 1.6000 lies outside {low:g}-{high:g}: they differ by more "
            "than a grade"
        )


class TestScenes:
    def test_only_scenes_of_more_than_one_shot_count(self) -> None:
        shots = [layer("a", 0, 10), layer("b", 10, 20, "sc2"), layer("c", 20, 30)]

        assert scenes(shots) == {"sc1": [shots[0], shots[2]]}

    def test_the_longest_shot_leads_and_the_first_of_equals(self) -> None:
        a, b, c = layer("a", 0, 10), layer("b", 10, 30), layer("c", 30, 50)

        assert (hero_of([a, b, c]), hero_of([a, c])) == (b, c)
        with pytest.raises(ValueError, match="a scene without a shot has no hero"):
            hero_of([])

    def test_a_key_shot_leads_however_short_it_is(self) -> None:
        a, turn, c = layer("a", 0, 40), layer("t", 40, 45, key="turn"), layer("c", 45, 90)

        assert hero_of([a, turn, c]) == turn

    def test_of_several_key_shots_the_longest_leads_and_the_first_of_equals(self) -> None:
        opening, b = layer("o", 0, 10, key="opening"), layer("b", 10, 60)
        ending, last = layer("e", 60, 72, key="ending"), layer("l", 72, 84, key="turn")

        assert (hero_of([opening, b, ending]), hero_of([b, ending, last])) == (ending, ending)


class TestProposals:
    def test_a_known_gain_is_recovered_within_two_percent(self) -> None:
        plan = plan_of(segment("s01", 0, 48), segment("s02", 48, 24))

        found = checked(plan, lambda frame: (1.0, 1.0, 1.0) if frame < 48 else GAIN)

        (cdl,) = [f for f in found if f.code == "cut_colour_cdl"]
        assert cdl.message.startswith("shot s02 (V1 clip 2): SetCDL slope ")
        assert "toward s01, the longest shot of scene sc1 (ΔE2000 " in cdl.message
        assert slope_in(cdl) == pytest.approx([1 / gain for gain in GAIN], rel=0.02)

    def test_a_scene_whose_key_shot_is_shorter_is_brought_toward_the_key_shot(self) -> None:
        plan = plan_of(segment("s01", 0, 48), segment("s02", 48, 24, key="turn"))

        found = checked(plan, lambda frame: GAIN if frame < 48 else (1.0, 1.0, 1.0))

        (cdl,) = [f for f in found if f.code == "cut_colour_cdl"]
        assert cdl.message.startswith("shot s01 (V1 clip 1): SetCDL slope ")
        assert "toward s02, the key shot (turn) of scene sc1 (ΔE2000 " in cdl.message
        assert slope_in(cdl) == pytest.approx([1 / gain for gain in GAIN], rel=0.02)

    def test_a_plan_written_before_keys_brings_the_scene_toward_its_longest_shot(self) -> None:
        keyed = plan_of(segment("s01", 0, 48), segment("s02", 48, 24, key="turn"))
        plan = ConformPlan.from_json(text_of(without(keyed.as_dict(), "/segments/1/key")))

        found = checked(plan, lambda frame: (1.0, 1.0, 1.0) if frame < 48 else GAIN)

        (cdl,) = [f for f in found if f.code == "cut_colour_cdl"]
        assert cdl.message.startswith("shot s02 (V1 clip 2): SetCDL slope ")
        assert "toward s01, the longest shot of scene sc1 (ΔE2000 " in cdl.message

    def test_the_longest_shot_is_the_target_wherever_it_lies(self) -> None:
        plan = plan_of(segment("s01", 0, 24), segment("s02", 24, 48))

        found = checked(plan, lambda frame: GAIN if frame < 24 else (1.0, 1.0, 1.0))

        (cdl,) = [f for f in found if f.code == "cut_colour_cdl"]
        assert cdl.message.startswith("shot s01 (V1 clip 1): ")
        assert slope_in(cdl) == pytest.approx([1 / gain for gain in GAIN], rel=0.02)

    def test_a_shot_whose_colour_runs_on_gets_none(self) -> None:
        plan = plan_of(segment("s01", 0, 48), segment("s02", 48, 24))

        assert checked(plan, lambda frame: (1.0, 1.0, 1.0) if frame < 48 else (1.02, 1, 1)) == []

    @pytest.mark.parametrize(
        ("hero", "proposed"),
        [((0.51, 0.5, 0.49), None), ((0.5, 0.5, 0.48995), "SetCDL slope 1.0000 1.0000 0.9799")],
        ids=["two-percent-off-one", "just-past"],
    )
    def test_a_slope_within_two_percent_of_one_is_not_proposed(
        self, hero: tuple[float, float, float], proposed: str | None
    ) -> None:
        means = ((0.5, 0.5, 0.5), hero)

        found = proposal(layer("s02", 48, 72), 2, layer("s01", 0, 48), means, "luma P50 23 to 16")

        assert (found and found.message.split(": ")[1].split(" on ")[0]) == proposed

    def test_a_proposal_says_where_it_was_measured(self) -> None:
        plan = plan_of(segment("s01", 0, 48), segment("s02", 48, 24))

        found = checked(plan, lambda frame: (1.0, 1.0, 1.0) if frame < 48 else GAIN)

        (cdl,) = [f for f in found if f.code == "cut_colour_cdl"]
        assert cdl.message.endswith("; measured on one film, UNTESTED beyond it")

    def test_a_clip_number_counts_the_shots_on_v1_and_not_the_gaps(self) -> None:
        gap = gap_segment(shot_id="g01", scene_id="sc9", start_frame=0, frames=12)
        plan = plan_of(gap, segment("s01", 12, 48), segment("s02", 60, 24))

        found = checked(plan, lambda frame: GAIN if frame >= 60 else (1.0, 1.0, 1.0))

        assert [f.message.split(":")[0] for f in found if f.code == "cut_colour_cdl"] == [
            "shot s02 (V1 clip 2)"
        ]

    def test_shots_of_another_scene_are_not_matched(self) -> None:
        plan = plan_of(segment("s01", 0, 48), segment("s02", 48, 24, "sc2"))

        assert checked(plan, lambda frame: (1.0, 1.0, 1.0) if frame < 48 else GAIN) == []

    @pytest.mark.parametrize(
        ("key", "named"), [(None, "longest shot"), ("ending", "key shot (ending)")]
    )
    def test_a_hero_fully_covered_by_an_insert_is_noted(
        self, key: ShotKey | None, named: str
    ) -> None:
        cover = insert_placement(start_frame=0, frames=48, source_in=0, source_out=48)
        shots = (segment("s01", 0, 48, key=key), segment("s02", 48, 24))
        plan = plan_of(*shots, inserts=(cover,))

        found = checked(plan, lambda frame: (1.0, 1.0, 1.0))

        assert [(f.code, f.message) for f in found if "cdl" in f.code] == [
            ("cut_colour_no_cdl", f"scene sc1: its {named} s01 shows no frame of its own")
        ]

    def test_a_shot_too_far_off_gets_the_reason_instead(self) -> None:
        plan = plan_of(segment("s01", 0, 48), segment("s02", 48, 24))

        found = checked(plan, lambda frame: (1.0, 1.0, 1.0) if frame < 48 else (0.5, 1.0, 1.0))

        (note,) = [f for f in found if "cdl" in f.code]
        assert note.code == "cut_colour_no_cdl"
        assert note.message.startswith("shot s02 (V1 clip 2) is off s01, the longest shot of ")
        assert ", but no CDL is proposed: slope 2.0" in note.message
