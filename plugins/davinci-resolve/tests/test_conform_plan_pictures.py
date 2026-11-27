"""Which pictures a plan places, how much of each file it uses, and what the gate makes of it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conform_docs import (
    NOW,
    Rig,
    clip_of,
    finding_codes,
    finding_of,
    findings_with,
    reasons,
    segment_of,
    sound_of,
    with_picture,
)
from dvrkit.conform_plan import ConformPlanner, PlanOptions, PlanRefused
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import Expectation, ProbeRules, QcFinding
from manifest_docs import manifest, shot
from rules_docs import audio_file, picture_file


class WaveThrough(ProbeRules):
    """A rule set that finds nothing wrong with any file."""

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]:
        return ()


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestLengths:
    @pytest.mark.parametrize(("frames", "placed"), [(96, 96), (97, 96), (95, 95)])
    def test_a_clip_is_placed_by_its_probed_frames_and_never_past_the_plan(
        self, rig: Rig, frames: int, placed: int
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", frames=frames)]))
        segment = segment_of(plan, "s1")
        assert (segment.kind, segment.frames) == ("shot", placed)
        assert (segment.source_in, segment.source_out) == (0, placed)
        assert finding_codes(plan) == []

    @pytest.mark.parametrize(
        ("planned_s", "fps", "clip_frames", "placed"),
        [(0.35, 10, 4, 4), (0.25, 10, 3, 3), (0.45, 10, 5, 5), (0.01, 24, 1, 1)],
    )
    def test_the_planned_length_is_rounded_half_up_and_is_a_frame_at_least(
        self, rig: Rig, planned_s: float, fps: int, clip_frames: int, placed: int
    ) -> None:
        clip = clip_of(clip_frames, fps=fps)
        document = manifest([rig.ok_shot("s1", clip=clip, planned_s=planned_s)], timeline_fps=fps)
        segment = segment_of(rig.plan(document), "s1")
        assert (segment.kind, segment.frames) == ("shot", placed)

    def test_a_placed_shot_of_more_than_a_day_is_refused_by_name(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1", frames=86401 * 24, planned_s=86401)
        with pytest.raises(PlanRefused, match="planned_s of shot 's1' is 86401 s, longer than"):
            rig.plan(manifest([entry]))

    def test_shots_are_placed_back_to_back_by_what_was_placed(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("s1", 1, frames=97), rig.ok_shot("s2", 2, frames=95)])
        plan = rig.plan(document)
        assert [(s.shot_id, s.start_frame, s.frames) for s in plan.segments] == [
            ("s1", 0, 96),
            ("s2", 96, 95),
        ]


class TestFootageRanges:
    @staticmethod
    def footage(rig: Rig, **fields: Any) -> dict[str, object]:  # noqa: ANN401
        return rig.ok_shot("f1", frames=120, origin="footage", planned_s=2, **fields)

    @pytest.mark.parametrize(
        "fields",
        [
            {"source_in_frame": 24, "source_out_frame": 72},
            {"in_s": 1, "out_s": 3},
            {"source_in_frame": 24, "source_out_frame": 72, "in_s": 0, "out_s": 1},
        ],
    )
    def test_the_range_comes_from_frames_first_and_else_from_seconds(
        self, rig: Rig, fields: dict[str, Any]
    ) -> None:
        plan = rig.plan(manifest([self.footage(rig, **fields)]))
        segment = segment_of(plan, "f1")
        assert (segment.source_in, segment.source_out, segment.frames) == (24, 72, 48)
        assert finding_codes(plan) == []

    def test_without_a_range_the_start_of_the_file_is_used_for_the_planned_length(
        self, rig: Rig
    ) -> None:
        plan = rig.plan(manifest([self.footage(rig)]))
        segment = segment_of(plan, "f1")
        assert (segment.source_in, segment.source_out) == (0, 48)
        warning = finding_of(plan, "footage_range_assumed")
        assert (warning.level, warning.path) == ("warn", "/shots/0")
        assert "frames 0 to 48" in warning.message

    @pytest.mark.parametrize("fields", [{"in_s": 1}, {"out_s": 1}])
    def test_half_a_range_in_seconds_is_refused_with_the_manifest(
        self, rig: Rig, fields: dict[str, Any]
    ) -> None:
        with pytest.raises(PlanRefused, match=r"schema\.dependentRequired at /shots/0"):
            rig.plan(manifest([self.footage(rig, **fields)]))

    def test_a_footage_range_that_starts_beyond_a_day_is_refused_by_name(self, rig: Rig) -> None:
        fields = {"in_s": 86401, "out_s": 86402}
        with pytest.raises(PlanRefused, match="in_s of shot 'f1' is 86401 s, longer than"):
            rig.plan(manifest([self.footage(rig, **fields)]))

    def test_without_a_range_a_short_file_is_used_whole(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("f1", frames=30, origin="footage", planned_s=2)])
        assert segment_of(rig.plan(document), "f1").source_out == 30

    def test_a_footage_range_may_be_any_length_whatever_the_plan_says(self, rig: Rig) -> None:
        fields = {"source_in_frame": 0, "source_out_frame": 100}
        plan = rig.plan(manifest([self.footage(rig, **fields)]))
        assert segment_of(plan, "f1").frames == 100
        assert "frames_off_plan" not in finding_codes(plan)

    def test_a_range_may_end_on_the_last_frame_of_the_file(self, rig: Rig) -> None:
        fields = {"source_in_frame": 100, "source_out_frame": 120}
        assert segment_of(rig.plan(manifest([self.footage(rig, **fields)])), "f1").frames == 20

    @pytest.mark.parametrize(
        "fields",
        [
            {"source_in_frame": 100, "source_out_frame": 121},
            {"in_s": 3, "out_s": 3.01},
            {"in_s": 6, "out_s": 7},
        ],
    )
    def test_a_range_beyond_the_file_or_without_frames_makes_a_gap(
        self, rig: Rig, fields: dict[str, Any]
    ) -> None:
        plan = rig.plan(manifest([self.footage(rig, **fields)]))
        assert reasons(plan) == {"f1": "source_range_invalid"}
        assert not plan.blocked

    def test_the_invalid_range_is_named_in_the_finding(self, rig: Rig) -> None:
        fields = {"source_in_frame": 100, "source_out_frame": 130}
        plan = rig.plan(manifest([self.footage(rig, **fields)]))
        message = finding_of(plan, "source_range_invalid").message
        assert "frames 100 to 130 of a file that has 120 frames" in message

    @pytest.mark.parametrize(
        ("fields", "warned"),
        [
            ({"source_in_frame": 0, "source_out_frame": 97}, True),
            ({"source_in_frame": 4, "source_out_frame": 100}, True),
            ({"source_in_frame": 0, "source_out_frame": 96}, False),
            ({}, False),
        ],
    )
    def test_a_generated_shot_takes_the_plan_whatever_range_it_states(
        self, rig: Rig, fields: dict[str, Any], warned: bool
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", **fields)]))
        segment = segment_of(plan, "s1")
        assert (segment.source_in, segment.source_out) == (0, 96)
        assert bool(findings_with(plan, "source_range_ignored")) is warned


class TestGateFailures:
    @pytest.mark.parametrize(
        ("frames", "reason"), [(98, "frames_off_plan"), (94, "frames_off_plan"), (0, "no_frames")]
    )
    def test_a_clip_the_gate_fails_becomes_a_gap_with_the_gate_code_as_its_reason(
        self, rig: Rig, frames: int, reason: str
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", frames=frames)]))
        assert reasons(plan) == {"s1": reason}
        assert segment_of(plan, "s1").kind == "gap"

    def test_the_finding_of_such_a_gap_is_a_warning_with_the_gates_words(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", frames=98)]))
        finding = finding_of(plan, "frames_off_plan")
        assert (finding.level, finding.path) == ("warn", "/shots/0")
        assert "98 frames where 4 s at 24 fps is 96" in finding.message
        assert not plan.blocked

    @pytest.mark.parametrize("content", ["ambience", "speech_lipsync"])
    def test_a_shot_that_expects_sound_from_a_silent_clip_is_a_gap(
        self, rig: Rig, content: str
    ) -> None:
        shots = [rig.ok_shot("s1", clip=clip_of(sound=False), audio_content=content)]
        assert reasons(rig.plan(manifest(shots))) == {"s1": "audio_missing"}

    def test_a_silent_clip_is_fine_for_a_shot_that_expects_none(self, rig: Rig) -> None:
        shots = [rig.ok_shot("s1", clip=clip_of(sound=False))]
        assert reasons(rig.plan(manifest(shots))) == {"s1": None}

    def test_a_sound_file_cannot_be_a_picture(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=sound_of())]))
        assert reasons(plan) == {"s1": "no_video"}
        assert "holds sound and no picture" in finding_of(plan, "no_video").message

    def test_a_picture_is_no_video_for_a_shot_that_is_not_a_still(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=picture_file())]))
        assert reasons(plan) == {"s1": "no_video"}

    @pytest.mark.parametrize(
        ("clip", "reason"),
        [(audio_file(), "no_video"), (with_picture(clip_of(), frames=None), "no_frames")],
    )
    def test_a_file_without_a_picture_or_a_frame_count_is_no_clip_whatever_the_gate_says(
        self, rig: Rig, clip: MediaFacts, reason: str
    ) -> None:
        planner = ConformPlanner(rig.prober, rig.hasher, lambda: NOW, WaveThrough())
        target = rig.write_manifest(manifest([rig.ok_shot("s1", clip=clip)]))
        plan = planner.plan(target, PlanOptions())
        assert reasons(plan) == {"s1": reason}
        assert plan.media == ()


class TestGateWarnings:
    def test_a_warning_of_the_gate_is_carried_at_the_shot(self, rig: Rig) -> None:
        untagged = with_picture(
            clip_of(), colour_primaries=None, colour_transfer=None, colour_space=None
        )
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=untagged)]))
        warning = finding_of(plan, "colour_untagged")
        assert (warning.level, warning.path) == ("warn", "/shots/0")
        assert reasons(plan) == {"s1": None}
        assert not plan.blocked

    def test_aac_sound_on_a_placed_clip_is_a_blocker(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=clip_of(codec="aac"))]))
        blocker = finding_of(plan, "aac_audio")
        assert (blocker.level, blocker.path) == ("fail", "/shots/0")
        assert blocker.message == (
            "AAC renders as silence in Resolve, ledger media-pool-aac-input-silent: run dvr-prepare"
        )
        assert reasons(plan) == {"s1": None}
        assert plan.blocked

    def test_aac_sound_on_a_clip_that_is_not_placed_stays_a_warning(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=clip_of(98, codec="aac"))]))
        assert finding_of(plan, "aac_audio").level == "warn"
        assert not plan.blocked

    def test_a_clip_at_another_rate_than_the_timeline_is_a_blocker(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=clip_of(121, fps=30))]))
        blocker = finding_of(plan, "frame_rate_not_timeline")
        assert (blocker.level, blocker.path) == ("fail", "/shots/0")
        assert blocker.message == (
            "the clip runs at 30 fps and the timeline at 24 fps; the conform does not retime "
            "in v1, mixed frame rate handling is not measured, ledger "
            "assemble-ai-media-mixed-frame-rate-none: set project.timeline_fps to the clip rate "
            "or convert the clip"
        )
        assert plan.blocked

    def test_the_rate_of_a_clip_that_is_a_gap_stays_a_warning(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=clip_of(1, fps=30))]))
        assert reasons(plan) == {"s1": "frames_off_plan"}
        assert finding_of(plan, "frame_rate_not_timeline").level == "warn"
        assert not plan.blocked

    def test_the_clip_rate_is_read_from_its_own_stream_not_the_timeline(self, rig: Rig) -> None:
        wrong = with_picture(clip_of(98, fps=30), r_frame_rate=Rate(24, 1))
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=wrong)]))
        assert "frame_rate_not_timeline" not in finding_codes(plan)


class TestStillsAndTitles:
    @pytest.mark.parametrize("origin", ["still", "title"])
    def test_a_picture_file_is_a_gap_that_says_who_loops_it(self, rig: Rig, origin: str) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=picture_file(), origin=origin)]))
        assert reasons(plan) == {"s1": "image_not_supported"}
        assert (
            "the clip dvr-prepare loops from it" in finding_of(plan, "image_not_supported").message
        )
        assert not plan.blocked

    def test_the_clip_dvr_prepare_loops_from_a_still_is_placed(self, rig: Rig) -> None:
        still = rig.ok_shot("s1", clip=picture_file(), origin="still")
        looped = rig.prepared("shot", still, clip=clip_of(96))
        plan = rig.plan_with_report(manifest([still]), [looped])
        assert reasons(plan) == {"s1": None}
        assert (segment_of(plan, "s1").frames, plan.media[0].path) == (96, looped["prepared"])

    def test_a_title_shot_without_its_card_is_a_gap_that_says_who_draws_it(self, rig: Rig) -> None:
        title = shot("t1", 1, origin="title", status="ok", planned_s=2)
        plan = rig.plan(manifest([title]))
        assert reasons(plan) == {"t1": "no_file"}
        assert segment_of(plan, "t1").frames == 48
        assert "dvr-prepare draws its card" in finding_of(plan, "no_file").message


class TestStatuses:
    @pytest.mark.parametrize("status", ["planned", "missing", "refused"])
    def test_a_shot_that_is_not_ok_is_a_gap_named_after_its_status(
        self, rig: Rig, status: str
    ) -> None:
        plan = rig.plan(manifest([shot("s1", status=status)]))
        assert reasons(plan) == {"s1": f"status_{status}"}
        assert f"its status is {status}" in finding_of(plan, f"status_{status}").message

    def test_a_stale_shot_is_a_gap_unless_stale_files_are_to_be_used(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("s1", status="stale")])
        assert reasons(rig.plan(document)) == {"s1": "status_stale"}

    def test_a_stale_shot_is_placed_with_a_warning_when_stale_files_are_to_be_used(
        self, rig: Rig
    ) -> None:
        document = manifest([rig.ok_shot("s1", status="stale")])
        plan = rig.plan(document, stale="use")
        assert reasons(plan) == {"s1": None}
        warning = finding_of(plan, "stale_used")
        assert (warning.level, warning.path) == ("warn", "/shots/0")
        assert warning.message == "shot s1 is stale and used as asked"

    def test_a_stale_shot_whose_file_fails_is_not_called_used(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("s1", status="stale", frames=98)])
        plan = rig.plan(document, stale="use")
        assert reasons(plan) == {"s1": "frames_off_plan"}
        assert "stale_used" not in finding_codes(plan)

    def test_an_ok_shot_is_placed_without_a_word(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1")]), stale="use")
        assert finding_codes(plan) == []
