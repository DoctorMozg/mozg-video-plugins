"""Planning inserts: where each starts, which track it takes and what becomes of one left out."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import (
    Rig,
    film,
    finding_codes,
    finding_of,
    missing_shot,
    reasons,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import InsertPlacement
from manifest_docs import cue


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def inserted(rig: Rig, *inserts: dict[str, object]) -> ConformPlan:
    """Shots a and b of 4 s each (frames 0-96 and 96-192 at 24 fps) with the inserts over them."""
    shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2), *inserts]
    return film(rig, shots=shots)


def insert_of(plan: ConformPlan, shot_id: str) -> InsertPlacement:
    found = [insert for insert in plan.inserts if insert.shot_id == shot_id]
    assert len(found) == 1, f"{shot_id}: expected one insert, got {len(found)}"
    return found[0]


def where(plan: ConformPlan, shot_id: str) -> tuple[int, int, int]:
    """Track, first frame and frame count of an insert."""
    insert = insert_of(plan, shot_id)
    return insert.track, insert.start_frame, insert.frames


class TestWhereAnInsertStarts:
    def test_an_insert_at_zero_starts_with_its_anchor(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "a", 0))

        assert where(plan, "i") == (2, 0, 24)
        assert not plan.findings

    def test_an_insert_starts_at_s_after_the_start_of_its_anchor(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "b", 1.5))

        assert where(plan, "i") == (2, 96 + 36, 24)

    def test_an_insert_crossing_a_cut_runs_on_over_the_next_shot(self, rig: Rig) -> None:
        crossing = rig.ok_insert("i", 3, "a", 3.5, planned_s=2, frames=49)

        plan = inserted(rig, crossing)

        assert where(plan, "i") == (2, 84, 48)
        assert insert_of(plan, "i").end_frame > plan.segments[0].end_frame
        assert not plan.findings

    def test_an_insert_may_end_exactly_where_the_pictures_end(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "b", 3))

        assert insert_of(plan, "i").end_frame == plan.length == 192
        assert not plan.findings

    def test_inserts_add_no_time(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "a", 0), rig.ok_insert("j", 4, "b", 0))

        assert (plan.length, plan.totals.frames) == (192, 192)

    def test_an_insert_follows_its_anchor_when_a_shot_before_it_is_left_out(self, rig: Rig) -> None:
        shots = [
            missing_shot("a", 1, fallback="skip"),
            rig.ok_shot("b", 2),
            rig.ok_insert("i", 3, "b", 1),
        ]

        plan = film(rig, shots=shots)

        assert where(plan, "i") == (2, 24, 24)

    def test_the_order_of_the_main_line_places_the_anchor_not_the_list(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 2), rig.ok_shot("b", 1), rig.ok_insert("i", 3, "a", 0)]

        plan = film(rig, shots=shots)

        assert where(plan, "i") == (2, 96, 24)


class TestTheShotsUnderneath:
    def test_the_main_line_is_planned_as_if_the_inserts_were_not_there(self, rig: Rig) -> None:
        with_inserts = inserted(rig, rig.ok_insert("i", 3, "a", 1))
        plain = film(Rig(rig.folder / "plain"))

        assert with_inserts.segments == plain.segments
        assert (with_inserts.totals.placed, with_inserts.totals.gaps) == (2, 0)

    def test_a_gap_is_an_anchor_all_the_same(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1), rig.ok_shot("b", 2), rig.ok_insert("i", 3, "a", 2)]

        plan = film(rig, shots=shots)

        assert where(plan, "i") == (2, 48, 24)
        assert reasons(plan)["a"] == "status_missing"


class TestStacking:
    def test_inserts_that_do_not_overlap_share_v2(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "a", 0), rig.ok_insert("j", 4, "a", 2))

        assert [insert_of(plan, name).track for name in "ij"] == [2, 2]

    def test_an_insert_that_starts_where_another_ends_shares_its_track(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "a", 0), rig.ok_insert("j", 4, "a", 1))

        assert [insert_of(plan, name).track for name in "ij"] == [2, 2]

    def test_overlapping_inserts_go_up_a_track_each_with_the_later_one_on_top(
        self, rig: Rig
    ) -> None:
        plan = inserted(
            rig,
            rig.ok_insert("i", 3, "a", 0),
            rig.ok_insert("j", 4, "a", 0.5),
            rig.ok_insert("k", 5, "a", 0.75),
        )

        assert [insert_of(plan, name).track for name in "ijk"] == [2, 3, 4]

    def test_a_later_insert_covers_every_earlier_insert_it_overlaps(self, rig: Rig) -> None:
        # j sits on V3 over i; k overlaps only j, and first-fit alone would drop it to V2 under j.
        plan = inserted(
            rig,
            rig.ok_insert("i", 3, "a", 0, planned_s=2, frames=49),
            rig.ok_insert("j", 4, "a", 1, planned_s=2, frames=49),
            rig.ok_insert("k", 5, "a", 2.5, planned_s=2, frames=49),
        )

        assert [insert_of(plan, name).track for name in "ijk"] == [2, 3, 4]
        assert insert_of(plan, "k").track > insert_of(plan, "j").track

    def test_a_later_insert_on_a_free_stretch_returns_to_v2(self, rig: Rig) -> None:
        plan = inserted(
            rig,
            rig.ok_insert("i", 3, "a", 0),
            rig.ok_insert("j", 4, "a", 0.5),
            rig.ok_insert("k", 5, "b", 0),
        )

        assert [insert_of(plan, name).track for name in "ijk"] == [2, 3, 2]

    def test_the_inserts_are_listed_by_start_then_track(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("late", 3, "b", 0), rig.ok_insert("early", 4, "a", 1))

        assert [insert.shot_id for insert in plan.inserts] == ["early", "late"]

    def test_a_later_order_stacks_above_whatever_the_list_says(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("j", 5, "a", 0.5), rig.ok_insert("i", 3, "a", 0))

        assert (insert_of(plan, "i").track, insert_of(plan, "j").track) == (2, 3)


class TestKindsOfInserts:
    def test_a_reuse_insert_plays_a_window_of_another_take(self, rig: Rig) -> None:
        owner = rig.ok_shot("b", 2)
        window = rig.ok_reuse("i", 3, owner, (1, 2), insert_over="a", at_s=0.5)

        plan = film(rig, shots=[rig.ok_shot("a", 1), owner, window])

        insert = insert_of(plan, "i")
        assert (insert.media_key, insert.source_in, insert.source_out) == ("shot:i", 24, 48)
        assert (insert.start_frame, insert.frames) == (12, 24)
        assert {file.key: Path(file.path).name for file in plan.media}["shot:i"] == "b.mov"

    def test_a_footage_insert_plays_a_stretch_of_its_clip(self, rig: Rig) -> None:
        footage = rig.ok_insert(
            "i", 3, "a", 1, origin="footage", clip_id="f1", in_s=2, out_s=3, frames=240
        )

        plan = inserted(rig, footage)

        insert = insert_of(plan, "i")
        assert (insert.source_in, insert.source_out) == (48, 72)
        assert insert.start_frame == 24

    def test_an_insert_that_says_nothing_about_sound_is_under(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "a", 0))

        assert (insert_of(plan, "i").sound, insert_of(plan, "i").sound_track) == ("under", None)


class TestAnInsertThatFitsNot:
    def test_an_insert_whose_file_is_missing_is_left_out_with_a_warning(self, rig: Rig) -> None:
        plan = inserted(rig, missing_shot("i", 3, insert_over="a", at_s=1, planned_s=1))

        assert plan.inserts == ()
        assert [(s.shot_id, s.reason, s.insert) for s in plan.skipped] == [
            ("i", "status_missing", True)
        ]
        assert (plan.totals.inserts, plan.totals.inserts_skipped, plan.totals.skipped) == (0, 1, 0)
        assert finding_of(plan, "status_missing").level == "warn"
        assert not plan.blocked

    def test_a_must_insert_without_a_file_blocks_the_plan(self, rig: Rig) -> None:
        missing = missing_shot("i", 3, insert_over="a", at_s=1, planned_s=1, criticality="must")

        plan = inserted(rig, missing)

        assert plan.blocked
        assert "must_unavailable" in finding_codes(plan, "fail")

    def test_an_insert_never_becomes_a_gap_or_a_hold(self, rig: Rig) -> None:
        wanting = missing_shot("i", 3, insert_over="a", at_s=1, planned_s=1, fallback="hold")

        plan = inserted(rig, wanting)

        assert [segment.kind for segment in plan.segments] == ["shot", "shot"]
        assert plan.totals.gaps == 0

    def test_an_insert_over_a_shot_that_was_skipped_is_left_out_with_it(self, rig: Rig) -> None:
        shots = [
            rig.ok_shot("a", 1),
            missing_shot("c", 2, fallback="skip"),
            rig.ok_insert("i", 3, "c", 0),
        ]

        plan = film(rig, shots=shots)

        assert [(s.shot_id, s.reason) for s in plan.skipped if s.insert] == [
            ("i", "anchor_skipped")
        ]
        assert "anchor_skipped" in finding_codes(plan, "warn")

    def test_an_insert_starting_after_the_last_picture_is_left_out(self, rig: Rig) -> None:
        # c is skipped, so the pictures end at frame 192 and the insert over b would start at 216.
        shots = [
            rig.ok_shot("a", 1),
            rig.ok_shot("b", 2),
            missing_shot("c", 3, fallback="skip"),
            rig.ok_insert("i", 4, "b", 5),
        ]

        plan = film(rig, shots=shots)

        assert [(s.shot_id, s.reason) for s in plan.skipped if s.insert] == [
            ("i", "insert_past_end")
        ]

    def test_an_insert_that_runs_past_the_last_picture_is_cut_there(self, rig: Rig) -> None:
        # The skipped c would have held the end of the insert, 12 frames are left of it.
        shots = [
            rig.ok_shot("a", 1),
            rig.ok_shot("b", 2),
            missing_shot("c", 3, fallback="skip"),
            rig.ok_insert("i", 4, "b", 3.5, planned_s=2, frames=49),
        ]

        plan = film(rig, shots=shots)

        insert = insert_of(plan, "i")
        assert (insert.start_frame, insert.frames, insert.end_frame) == (180, 12, 192)
        assert (insert.source_in, insert.source_out) == (0, 12)
        assert finding_of(plan, "insert_trimmed").level == "warn"

    def test_a_file_off_its_plan_is_left_out_for_that_reason(self, rig: Rig) -> None:
        plan = inserted(rig, rig.ok_insert("i", 3, "a", 0, frames=60))

        assert plan.inserts == ()
        assert [(s.shot_id, s.reason, s.insert) for s in plan.skipped] == [
            ("i", "frames_off_plan", True)
        ]

    def test_every_insert_left_out_names_its_scene(self, rig: Rig) -> None:
        plan = inserted(rig, missing_shot("i", 3, insert_over="a", at_s=1, planned_s=1))

        assert plan.skipped[0].scene_id == "sc1"


class TestSoundAndTextOnAnInsert:
    def test_a_stem_on_an_insert_counts_from_the_start_of_the_insert(self, rig: Rig) -> None:
        plan = film(
            rig,
            [rig.ok_stem("v", shot_id="i", offset_s=0.25, duration_s=0.5)],
            shots=[rig.ok_shot("a", 1), rig.ok_shot("b", 2), rig.ok_insert("i", 3, "b", 1)],
        )

        stem = plan.stems[0]
        assert (stem.start_frame, stem.end_frame) == (96 + 24 + 6, 96 + 24 + 18)

    def test_a_caption_on_an_insert_counts_from_the_start_of_the_insert(self, rig: Rig) -> None:
        plan = film(
            rig,
            cues=[cue("c1", shot_id="i", start_s=0.25, end_s=0.75)],
            shots=[rig.ok_shot("a", 1), rig.ok_shot("b", 2), rig.ok_insert("i", 3, "b", 1)],
        )

        caption = plan.captions[0]
        assert (caption.start_frame, caption.end_frame) == (96 + 24 + 6, 96 + 24 + 18)

    def test_a_stem_on_an_insert_that_was_left_out_is_dropped_with_a_warning(
        self, rig: Rig
    ) -> None:
        plan = film(
            rig,
            [rig.ok_stem("v", shot_id="i", offset_s=0, duration_s=0.5)],
            shots=[
                rig.ok_shot("a", 1),
                missing_shot("i", 2, insert_over="a", at_s=1, planned_s=1),
            ],
        )

        assert plan.stems == ()
        assert finding_of(plan, "stem_dropped").path == "/stems/0"
