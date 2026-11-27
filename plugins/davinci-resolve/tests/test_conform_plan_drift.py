"""Cuts sit where the running sum of planned lengths puts them, to within half a frame, however
many shots with fractional lengths come before."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import Rig, film
from dvrkit.conform_model import ConformPlan
from manifest_docs import Doc, shot

FPS = 24
LENGTHS = (2.087, 3.131, 1.043)
HALF_FRAME = 0.5 + 1e-6


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def run_of_shots(rig: Rig, repeats: int = 30) -> list[Doc]:
    lengths = [LENGTHS[index % len(LENGTHS)] for index in range(repeats * len(LENGTHS))]
    return [
        rig.ok_shot(f"s{number:03d}", number, frames=97, in_s=0, out_s=length, planned_s=length)
        for number, length in enumerate(lengths, start=1)
    ]


def drift(plan: ConformPlan, shots: list[Doc]) -> list[float]:
    """Frames each placed shot starts away from the running sum of the planned lengths before it."""
    starts = {segment.shot_id: segment.start_frame for segment in plan.segments}
    found: list[float] = []
    total = 0.0
    for entry in shots:
        # A fill runs inside the planned length of the shot it covers.
        if "fills" in entry:
            continue
        found.append(starts[str(entry["shot_id"])] - total * FPS)
        total += float(str(entry["planned_s"]))
    return found


class TestFractionalLengths:
    def test_no_cut_is_more_than_half_a_frame_from_its_planned_time(self, rig: Rig) -> None:
        shots = run_of_shots(rig)

        plan = film(rig, shots=shots)

        assert max(abs(each) for each in drift(plan, shots)) <= HALF_FRAME

    def test_the_end_of_the_last_shot_is_on_the_sum_too(self, rig: Rig) -> None:
        shots = run_of_shots(rig)

        plan = film(rig, shots=shots)

        planned = sum(float(str(entry["planned_s"])) for entry in shots) * FPS
        assert abs(plan.segments[-1].end_frame - planned) <= HALF_FRAME


class TestAWindowThatFallsShort:
    def short_run(self, rig: Rig, fill: bool) -> list[Doc]:
        shots = run_of_shots(rig, repeats=10)
        # One second less of picture than the shot plans, in shot 10.
        planned = float(str(shots[9]["planned_s"]))
        shots[9] = rig.ok_shot(
            "s010", 10, frames=97, in_s=0, out_s=round(planned - 1, 3), planned_s=planned
        )
        if fill:
            shots.insert(10, shot("s010-fill", 11, fills="s010", planned_s=1))
            for later in shots[11:]:
                later["order"] = int(str(later["order"])) + 1
        return shots

    def test_without_a_fill_the_later_cuts_move_by_the_missing_second_and_no_more(
        self, rig: Rig
    ) -> None:
        shots = self.short_run(rig, fill=False)

        plan = film(rig, shots=shots)

        later = drift(plan, shots)[10:]
        assert all(abs(each + FPS) <= HALF_FRAME + 1 for each in later)
        assert max(later) - min(later) <= HALF_FRAME * 2

    def test_a_planned_fill_takes_its_place_in_the_sum_and_brings_them_back(self, rig: Rig) -> None:
        shots = self.short_run(rig, fill=True)

        plan = film(rig, shots=shots)

        assert max(abs(each) for each in drift(plan, shots)) <= HALF_FRAME


class TestInsertsAndSongShots:
    def test_an_insert_keeps_its_offset_from_the_shot_it_covers(self, rig: Rig) -> None:
        shots = run_of_shots(rig, repeats=5)
        shots.append(rig.ok_insert("i1", 99, "s013", at_s=0.5, frames=25))

        plan = film(rig, shots=shots)

        anchor = next(each for each in plan.segments if each.shot_id == "s013")
        assert plan.inserts[0].start_frame == anchor.start_frame + 12

    def test_song_synced_shots_are_cut_on_the_sum_like_any_other(self, rig: Rig) -> None:
        shots = run_of_shots(rig)
        for entry in shots:
            entry["song_sync"] = True

        plan = film(rig, shots=shots)

        assert max(abs(each) for each in drift(plan, shots)) <= HALF_FRAME
