"""Every reason a shot can lack its picture is reached by its own cause and reported alike."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from conform_docs import (
    Fields,
    Rig,
    clip_of,
    finding_of,
    report_item,
    segment_of,
    sound_of,
)
from dvrkit import probe_rules
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import GAP_REASONS, Skipped
from manifest_docs import Doc, fake_sha256, manifest, shot
from rules_docs import picture_file

Cause = Callable[[Rig, Fields], ConformPlan]


def alone(rig: Rig, entry: Doc) -> ConformPlan:
    """A plan of this one shot, named x."""
    return rig.plan(manifest([entry]))


def not_in_report(rig: Rig, extra: Fields) -> ConformPlan:
    return rig.plan_with_report(manifest([rig.ok_shot("x", **extra)]), [])


def report_says_failed(rig: Rig, extra: Fields) -> ConformPlan:
    entry = rig.ok_shot("x", **extra)
    item = report_item("shot", "x", status="failed", reason="no room for the copy")
    return rig.plan_with_report(manifest([entry]), [item])


def report_read_another_file(rig: Rig, extra: Fields) -> ConformPlan:
    entry = rig.ok_shot("x", **extra)
    item = rig.prepared("shot", entry, source_sha256=fake_sha256("c"))
    return rig.plan_with_report(manifest([entry]), [item])


def file_not_there(rig: Rig, extra: Fields) -> ConformPlan:
    ghost = shot("x", 1, status="ok", file="ghost.mov", sha256=fake_sha256("a"), **extra)
    return alone(rig, ghost)


def range_beyond_file(rig: Rig, extra: Fields) -> ConformPlan:
    entry = rig.ok_shot(
        "x", frames=120, origin="footage", source_in_frame=100, source_out_frame=130, **extra
    )
    return alone(rig, entry)


CAUSES: dict[str, Cause] = {
    "status_planned": lambda rig, extra: alone(rig, shot("x", 1, status="planned", **extra)),
    "status_missing": lambda rig, extra: alone(rig, shot("x", 1, status="missing", **extra)),
    "status_refused": lambda rig, extra: alone(rig, shot("x", 1, status="refused", **extra)),
    "status_stale": lambda rig, extra: alone(rig, rig.ok_shot("x", status="stale", **extra)),
    "no_file": lambda rig, extra: alone(rig, shot("x", 1, origin="title", status="ok", **extra)),
    "not_in_report": not_in_report,
    "prepare_failed": report_says_failed,
    "source_changed": report_read_another_file,
    "hash_changed": lambda rig, extra: alone(
        rig, rig.ok_shot("x", sha256=fake_sha256("b"), **extra)
    ),
    "file_unreadable": file_not_there,
    "image_not_supported": lambda rig, extra: alone(
        rig, rig.ok_shot("x", clip=picture_file(), origin="still", **extra)
    ),
    "source_range_invalid": range_beyond_file,
    "no_video": lambda rig, extra: alone(rig, rig.ok_shot("x", clip=sound_of(), **extra)),
    "no_frames": lambda rig, extra: alone(rig, rig.ok_shot("x", frames=0, **extra)),
    "frames_off_plan": lambda rig, extra: alone(rig, rig.ok_shot("x", frames=98, **extra)),
    "audio_missing": lambda rig, extra: alone(
        rig, rig.ok_shot("x", clip=clip_of(sound=False), audio_content="ambience", **extra)
    ),
}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestEveryReason:
    def test_the_table_has_a_cause_for_each_reason_of_the_vocabulary_and_no_other(self) -> None:
        assert sorted(CAUSES) == sorted(GAP_REASONS)

    @pytest.mark.parametrize("reason", GAP_REASONS)
    def test_the_cause_makes_a_black_gap_that_names_it(self, rig: Rig, reason: str) -> None:
        plan = CAUSES[reason](rig, {})
        gap = segment_of(plan, "x")
        assert (gap.kind, gap.reason, gap.wanted_fallback) == ("gap", reason, "black")
        assert gap.frames == 96
        assert not plan.blocked

    @pytest.mark.parametrize("reason", GAP_REASONS)
    def test_the_finding_has_the_reason_for_its_code_and_points_at_the_shot(
        self, rig: Rig, reason: str
    ) -> None:
        finding = finding_of(CAUSES[reason](rig, {}), reason)
        assert (finding.level, finding.path) == ("warn", "/shots/0")
        assert "shot x has no picture (" in finding.message
        assert finding.message.endswith("); black is planned in its place")

    @pytest.mark.parametrize("reason", GAP_REASONS)
    def test_the_red_marker_of_the_gap_carries_the_reason(self, rig: Rig, reason: str) -> None:
        plan = CAUSES[reason](rig, {})
        marker = plan.markers[0]
        assert (marker.color, marker.name, marker.frame) == ("Red", "GAP x", 0)
        assert f"; {reason}: " in marker.note

    @pytest.mark.parametrize("reason", GAP_REASONS)
    def test_skipping_leaves_the_same_reason_with_no_segment(self, rig: Rig, reason: str) -> None:
        plan = CAUSES[reason](rig, {"fallback": "skip"})
        assert plan.segments == ()
        assert plan.skipped == (Skipped("x", "sc1", reason),)
        assert finding_of(plan, reason).level == "warn"

    @pytest.mark.parametrize("reason", GAP_REASONS)
    def test_a_must_shot_blocks_with_the_reason_in_the_words_of_the_blocker(
        self, rig: Rig, reason: str
    ) -> None:
        plan = CAUSES[reason](rig, {"criticality": "must"})
        assert plan.blocked
        assert f"has no picture: {reason}, " in finding_of(plan, "must_unavailable").message


class TestGateCodesAreReasons:
    def test_every_code_the_gate_can_fail_with_is_a_reason_of_the_vocabulary(self) -> None:
        # The planner turns a failing code into a gap reason as it is, so a new code needs a reason.
        source = Path(probe_rules.__file__).read_text(encoding="utf-8")
        codes = set(re.findall(r'_fail\(\s*"([a-z_]+)"', source))
        assert codes == {"no_video", "no_frames", "frames_off_plan", "audio_missing"}
        assert codes <= set(GAP_REASONS)
