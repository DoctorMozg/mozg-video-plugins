"""The four example manifests of the contract, planned with files made up for them."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import CREATED_AT, finding_codes, finding_of, findings_with, segment_of
from conform_examples import ExampleFolder
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import Marker, Skipped


@pytest.fixture
def short(tmp_path: Path) -> ExampleFolder:
    return ExampleFolder(tmp_path, "generated-short")


@pytest.fixture
def partial(tmp_path: Path) -> ExampleFolder:
    return ExampleFolder(tmp_path, "partial-with-gaps")


class TestGeneratedShort:
    def test_four_shots_of_four_seconds_follow_each_other_without_a_hole(
        self, short: ExampleFolder
    ) -> None:
        plan = short.plan()
        assert [(s.shot_id, s.start_frame, s.frames) for s in plan.segments] == [
            ("s01", 0, 96),
            ("s02", 96, 96),
            ("s03", 192, 96),
            ("s04", 288, 96),
        ]
        assert (plan.totals.frames, plan.totals.seconds) == (384, 16.0)
        assert (plan.totals.placed, plan.totals.gaps, plan.totals.skipped) == (4, 0, 0)

    def test_the_findings_are_the_dissolve_that_becomes_a_cut_and_the_continued_pair(
        self, short: ExampleFolder
    ) -> None:
        plan = short.plan()
        assert finding_codes(plan) == ["transition_not_applied", "uncut_stretch"]
        assert finding_of(plan, "transition_not_applied").path == "/shots/1/transition_in"
        assert "from 4.00 s to 12.00 s" in finding_of(plan, "uncut_stretch").message
        assert not plan.blocked

    def test_the_narration_and_the_bed_are_on_their_own_tracks(self, short: ExampleFolder) -> None:
        plan = short.plan()
        voice, bed = plan.stems
        assert (voice.stem_id, voice.track, voice.start_frame, voice.frames) == (
            "narration_s01",
            2,
            10,
            77,
        )
        assert (bed.stem_id, bed.track, bed.start_frame, bed.frames) == ("cue_bed", 3, 0, 384)
        assert (voice.gain_db, bed.gain_db) == (0.0, -14.0)
        # The bed is 1 and the voice above it, as the contract examples write them.
        assert (voice.duck_priority, bed.duck_priority) == (2, 1)

    def test_the_caption_follows_its_shot_and_the_title_becomes_a_marker(
        self, short: ExampleFolder
    ) -> None:
        plan = short.plan()
        assert [(c.cue_id, c.start_frame, c.end_frame) for c in plan.captions] == [
            ("line_s01", 10, 86)
        ]
        assert plan.markers == (Marker(0, "Yellow", "TEXT title", "HARBOUR MORNING", 36),)

    def test_every_file_is_recorded_as_it_was_planned(self, short: ExampleFolder) -> None:
        plan = short.plan()
        assert [item.key for item in plan.media] == [
            "shot:s01",
            "shot:s02",
            "shot:s03",
            "shot:s04",
            "stem:narration_s01",
            "stem:cue_bed",
        ]
        assert all(item.sha256 == short.promised[Path(item.path)] for item in plan.media)

    def test_the_plan_survives_a_round_trip_through_its_json(self, short: ExampleFolder) -> None:
        plan = short.plan()
        assert ConformPlan.from_json(plan.to_json()) == plan

    def test_the_plan_reads_like_a_plan_a_person_can_approve(self, short: ExampleFolder) -> None:
        text = short.plan().describe()
        assert "READY: nothing blocks this plan." in text
        assert "00:00:16:00 (384 frames), 4 shots placed" in text
        assert "narration_s01  00:00:00:10-00:00:03:15" in text

    def test_the_plan_is_stamped_and_names_its_manifest(self, short: ExampleFolder) -> None:
        plan = short.plan()
        assert plan.created_at == CREATED_AT
        assert (plan.manifest.path, plan.manifest.manifest_id) == (
            str(short.manifest),
            short.document["manifest_id"],
        )


class TestPartialWithGaps:
    def test_the_must_shot_that_was_refused_blocks_the_plan_and_nothing_else_does(
        self, partial: ExampleFolder
    ) -> None:
        plan = partial.plan()
        assert plan.blocked
        assert [(f.code, f.path) for f in plan.blockers] == [("must_unavailable", "/shots/5")]

    def test_each_shot_is_placed_skipped_or_replaced_as_its_status_and_fallback_say(
        self, partial: ExampleFolder
    ) -> None:
        plan = partial.plan()
        assert [(s.shot_id, s.kind, s.start_frame, s.frames) for s in plan.segments] == [
            ("g01", "shot", 0, 120),
            ("g03", "gap", 120, 96),
            ("g04", "gap", 216, 120),
            ("g05", "gap", 336, 96),
            ("g06", "gap", 432, 144),
        ]
        assert plan.skipped == (Skipped("g02", "market", "status_missing"),)
        assert [segment_of(plan, g).wanted_fallback for g in ("g03", "g04", "g05", "g06")] == [
            "hold",
            "hold",
            "black",
            "title",
        ]

    def test_the_wishes_nothing_stands_in_for_are_warned_about_where_they_are_made(
        self, partial: ExampleFolder
    ) -> None:
        plan = partial.plan()
        assert [f.path for f in findings_with(plan, "fallback_unavailable")] == [
            "/shots/2",
            "/shots/3",
            "/shots/5",
        ]

    def test_stale_files_are_used_on_request_and_warned_about(self, partial: ExampleFolder) -> None:
        plan = partial.plan(stale="use")
        assert segment_of(plan, "g04").kind == "shot"
        assert finding_of(plan, "stale_used").path == "/shots/3"
        assert (plan.totals.placed, plan.totals.gaps) == (2, 3)

    def test_every_gap_is_marked_in_red_at_its_first_frame(self, partial: ExampleFolder) -> None:
        plan = partial.plan()
        assert [(m.frame, m.color, m.name, m.duration) for m in plan.markers] == [
            (120, "Red", "GAP g03", 96),
            (216, "Red", "GAP g04", 120),
            (336, "Red", "GAP g05", 96),
            (432, "Red", "GAP g06", 144),
        ]

    def test_the_description_names_what_blocks_the_plan(self, partial: ExampleFolder) -> None:
        text = partial.plan().describe()
        assert "BLOCKED" in text
        assert "must_unavailable /shots/5" in text


class TestSkeletons:
    @pytest.mark.parametrize(
        ("name", "blocker", "frames"),
        [("generated-skeleton", "/shots/0", 384), ("footage-skeleton", "/shots/0", 300)],
    )
    def test_a_manifest_without_files_is_all_black_and_blocked_by_its_must_shot(
        self, tmp_path: Path, name: str, blocker: str, frames: int
    ) -> None:
        example = ExampleFolder(tmp_path, name)
        plan = example.plan()
        assert all(segment.kind == "gap" for segment in plan.segments)
        assert [(f.code, f.path) for f in plan.blockers] == [("must_unavailable", blocker)]
        assert (plan.totals.frames, plan.media) == (frames, ())
        assert example.prober.asked == []

    def test_the_generated_skeleton_still_places_the_caption_over_its_black_shot(
        self, tmp_path: Path
    ) -> None:
        plan = ExampleFolder(tmp_path, "generated-skeleton").plan()
        assert [(c.cue_id, c.start_frame, c.end_frame) for c in plan.captions] == [
            ("line_s01", 0, 77)
        ]
        assert finding_codes(plan).count("stem_unavailable") == 2

    def test_the_footage_skeleton_counts_in_its_own_rate_and_merges_the_end_card_marker(
        self, tmp_path: Path
    ) -> None:
        plan = ExampleFolder(tmp_path, "footage-skeleton").plan()
        assert plan.project.timeline_fps == 30
        assert [(s.shot_id, s.frames) for s in plan.segments] == [
            ("f01", 150),
            ("f03", 90),
            ("f04", 60),
        ]
        marker = plan.markers[-1]
        assert (marker.frame, marker.color, marker.name) == (240, "Red", "GAP f04 / TEXT end_card")

    def test_the_footage_skeleton_leaves_out_the_shot_whose_fallback_is_skip(
        self, tmp_path: Path
    ) -> None:
        plan = ExampleFolder(tmp_path, "footage-skeleton").plan()
        assert plan.skipped == (Skipped("f02", "demolition", "status_planned"),)
