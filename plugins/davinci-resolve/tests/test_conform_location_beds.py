"""A bed of scenes: laid once for each run of its scenes on the main line, each run reading on in
its file, with a lead before and a tail after every run."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from conform_docs import Rig, film, findings_with, report_item, sound_of
from dvrkit.conform_describe import describe_plan
from dvrkit.conform_model import ConformPlan
from manifest_docs import Doc, manifest, shot

# Shots of 4 s at 24 fps: 96 frames each.
RUN = 96


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def scenes(rig: Rig, *names: str, **planned: float) -> list[Doc]:
    """One shot per scene name, in play order; `planned` gives a shot other seconds by its id."""
    return [
        rig.ok_shot(f"s{order}", order, scene_id=name, planned_s=planned.get(f"s{order}", 4.0))
        for order, name in enumerate(names, start=1)
    ]


def laid(plan: ConformPlan, stem_id: str = "bed") -> list[tuple[int, int, int, int]]:
    """(track, start, source_in, source_out) of each placement of a stem, in time order."""
    return sorted(
        (stem.start_frame, stem.track, stem.source_in, stem.source_out)
        for stem in plan.stems
        if stem.stem_id == stem_id
    )


def bed(rig: Rig, scene_ids: Sequence[str], seconds: float = 20.0, **fields: Any) -> Doc:  # noqa: ANN401
    return rig.ok_stem("bed", kind="sfx", seconds=seconds, bed_for=list(scene_ids), **fields)


class TestRuns:
    def test_scenes_a_b_a_give_two_placements_the_second_reading_on(self, rig: Rig) -> None:
        plan = film(rig, [bed(rig, ["A"])], shots=scenes(rig, "A", "B", "A"))

        assert laid(plan) == [(0, 2, 0, RUN), (2 * RUN, 2, RUN, 2 * RUN)]

    def test_shots_of_one_scene_in_a_row_are_one_run(self, rig: Rig) -> None:
        plan = film(rig, [bed(rig, ["A"])], shots=scenes(rig, "A", "A", "B"))

        assert laid(plan) == [(0, 2, 0, 2 * RUN)]

    def test_a_bed_of_two_scenes_runs_through_both(self, rig: Rig) -> None:
        plan = film(rig, [bed(rig, ["A", "B"])], shots=scenes(rig, "A", "B", "C", "A"))

        assert laid(plan) == [(0, 2, 0, 2 * RUN), (3 * RUN, 2, 2 * RUN, 3 * RUN)]

    def test_offset_s_does_not_move_a_bed(self, rig: Rig) -> None:
        plan = film(rig, [bed(rig, ["B"], offset_s=1)], shots=scenes(rig, "A", "B"))

        assert laid(plan) == [(RUN, 2, 0, RUN)]


class TestLeadAndTail:
    def test_every_run_starts_its_lead_early_and_ends_its_tail_late(self, rig: Rig) -> None:
        stems = [bed(rig, ["A"], lead_s=0.5, tail_s=0.25)]

        plan = film(rig, stems, shots=scenes(rig, "B", "A", "B", "A", "B"))

        first, second = RUN - 12, 3 * RUN - 12
        assert laid(plan) == [(first, 2, 0, RUN + 18), (second, 2, RUN + 18, 2 * (RUN + 18))]

    def test_runs_whose_lead_and_tail_meet_are_one_piece(self, rig: Rig) -> None:
        shots = scenes(rig, "A", "B", "A", s2=0.5)
        stems = [bed(rig, ["A"], lead_s=0.25, tail_s=0.25)]

        plan = film(rig, stems, shots=shots)

        # One piece from frame 0, its lead cut there, to the last picture, its tail cut there.
        assert laid(plan) == [(0, 2, 6, 6 + 2 * RUN + 12)]

    def test_a_lead_at_frame_0_and_a_tail_past_the_end_are_cut_without_a_word(
        self, rig: Rig
    ) -> None:
        stems = [bed(rig, ["A"], lead_s=0.5, tail_s=0.5)]

        plan = film(rig, stems, shots=scenes(rig, "A", "B", "A"))

        assert laid(plan) == [(0, 2, 12, 12 + RUN + 12), (2 * RUN - 12, 2, 12 + RUN + 12, 228)]
        assert findings_with(plan, "stem_trimmed") == []

    def test_beds_that_overlap_at_a_cut_take_two_tracks(self, rig: Rig) -> None:
        stems = [
            bed(rig, ["A"], tail_s=0.5),
            rig.ok_stem("other", kind="sfx", seconds=20, bed_for=["B"], lead_s=0.5),
        ]

        plan = film(rig, stems, shots=scenes(rig, "A", "B"))

        assert laid(plan) == [(0, 2, 0, RUN + 12)]
        assert laid(plan, "other") == [(RUN - 12, 3, 0, RUN + 12)]


class TestWhatIsLeft:
    def test_a_file_that_runs_out_stops_the_bed_where_it_ends(self, rig: Rig) -> None:
        plan = film(rig, [bed(rig, ["A"], seconds=5)], shots=scenes(rig, "A", "B", "A"))

        assert laid(plan) == [(0, 2, 0, RUN), (2 * RUN, 2, RUN, 120)]
        (found,) = findings_with(plan, "stem_trimmed")
        assert found.message == (
            "stem bed holds 120 frames, fewer than its scenes ask for: it stops at frame 216"
        )

    def test_a_run_the_file_no_longer_reaches_is_left_silent(self, rig: Rig) -> None:
        plan = film(rig, [bed(rig, ["A"], seconds=4)], shots=scenes(rig, "A", "B", "A"))

        assert laid(plan) == [(0, 2, 0, RUN)]
        assert len(findings_with(plan, "stem_trimmed")) == 1

    def test_a_bed_whose_scenes_are_all_skipped_is_left_out(self, rig: Rig) -> None:
        shots = [
            rig.ok_shot("s1", 1, scene_id="A"),
            shot("s2", 2, scene_id="B", status="missing", fallback="skip"),
        ]

        plan = film(rig, [bed(rig, ["B"])], shots=shots)

        (found,) = findings_with(plan, "stem_dropped")
        assert found.message == "stem bed is left out: none of its scenes B is on the timeline"
        assert laid(plan) == []


class TestThePlanPage:
    def test_each_run_names_only_the_dips_that_fall_on_it(self, rig: Rig) -> None:
        stems = [
            bed(rig, ["A"], duck_priority=1),
            rig.ok_stem("hit", shot_id="s3", offset_s=1, duration_s=0.5, duck_priority=2),
        ]

        page = describe_plan(film(rig, stems, shots=scenes(rig, "A", "B", "A")))

        assert "      bed  00:00:00:00-00:00:04:00\n" in page
        assert (
            "      bed  00:00:08:00-00:00:12:00  dips under a higher stem at "
            "00:00:09:00-00:00:09:12 (carried, not applied)\n"
        ) in page


class TestDuckedBed:
    """A hit at 1 s into the second run of scene A dips the bed in its file's frames 120 to 132."""

    def plan(self, rig: Rig, windows: list[list[int]]) -> ConformPlan:
        shots = scenes(rig, "A", "B", "A")
        stems = [
            bed(rig, ["A"], duck_priority=1),
            rig.ok_stem("hit", kind="voice", shot_id="s3", offset_s=1, duration_s=0.5),
        ]
        stems[1]["duck_priority"] = 2
        items = [rig.prepared("shot", shot) for shot in shots]
        items += [rig.prepared("stem", stems[0], sound_of(20.0)), rig.prepared("stem", stems[1])]
        name = "prepared/bed.ducked.wav"
        digest = rig.file(name, sound_of(20.0), data=b"bed")
        dips = {
            "windows": windows,
            "start_frame": 0,
            "fps": 24,
            "depth_db": 8.0,
            "attack_s": 0.15,
            "release_s": 0.35,
        }
        made = {"prepared": str(rig.path(name)), "prepared_sha256": digest, "duck": dips}
        items.append(report_item("bed", "bed", source_sha256=stems[0]["sha256"], **made))
        return rig.plan_with_report(manifest(shots, stems), items)

    def test_a_bed_baked_with_dips_in_its_file_frames_plays_in_every_run(self, rig: Rig) -> None:
        plan = self.plan(rig, [[120, 132]])

        placed = [stem for stem in plan.stems if stem.stem_id == "bed"]
        assert [stem.ducked for stem in placed] == [True, True]
        assert findings_with(plan, "ducked_bed_stale") == []

    def test_a_bed_baked_with_dips_in_timeline_frames_is_stale(self, rig: Rig) -> None:
        plan = self.plan(rig, [[216, 228]])

        (found,) = findings_with(plan, "ducked_bed_stale")
        assert "this plan lowers it in frames 120-132 from frame 0" in found.message
