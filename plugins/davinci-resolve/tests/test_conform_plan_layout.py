"""Where shots go on the timeline, what stands in for a missing one, and what the plan settles."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from conform_docs import (
    CREATED_AT,
    Rig,
    clip_of,
    film,
    finding_codes,
    finding_of,
    findings_with,
    missing_shot,
    segment_of,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import PlanRefused
from dvrkit.conform_values import Marker, Skipped
from dvrkit.probe import Rate
from manifest_docs import manifest, shot

HOUR = 3600


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestOrder:
    def test_shots_follow_their_order_and_not_their_place_in_the_list(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("late", 2), rig.ok_shot("early", 1)]))
        assert [(s.shot_id, s.start_frame) for s in plan.segments] == [("early", 0), ("late", 96)]

    def test_the_first_picture_is_at_frame_zero_and_the_rest_follow_without_holes(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, planned_s=2.5), rig.ok_shot("c", 7)]
        plan = rig.plan(manifest(shots))
        assert [(s.start_frame, s.end_frame) for s in plan.segments] == [
            (0, 96),
            (96, 156),
            (156, 252),
        ]

    def test_the_totals_add_up_what_was_laid_out(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2), missing_shot("c", 3, fallback="skip")]
        totals = rig.plan(manifest(shots)).totals
        assert (totals.frames, totals.seconds) == (192, 8.0)
        assert (totals.placed, totals.gaps, totals.skipped) == (1, 1, 1)


class TestKeyShots:
    def test_the_key_of_a_shot_reaches_its_segment_its_gap_and_its_insert(self, rig: Rig) -> None:
        shots = [
            rig.ok_shot("a", 1, key="opening"),
            rig.ok_shot("b", 2),
            missing_shot("c", 3, key="ending"),
            rig.ok_insert("i", 4, "b", 0, key="turn"),
        ]

        plan = film(rig, shots=shots)

        assert [(s.shot_id, s.kind, s.key) for s in plan.segments] == [
            ("a", "shot", "opening"),
            ("b", "shot", None),
            ("c", "gap", "ending"),
        ]
        assert [(i.shot_id, i.key) for i in plan.inserts] == [("i", "turn")]


class TestFallbacks:
    def test_black_fills_the_time_the_shot_was_to_take(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, planned_s=3.5), rig.ok_shot("c", 3)]
        plan = rig.plan(manifest(shots))
        gap = segment_of(plan, "b")
        assert (gap.kind, gap.start_frame, gap.frames) == ("gap", 96, 84)
        assert (gap.media_key, gap.source_in, gap.source_out) == (None, None, None)
        assert (gap.reason, gap.wanted_fallback) == ("status_missing", "black")
        assert segment_of(plan, "c").start_frame == 180

    def test_the_gap_is_a_warning_with_the_reason_as_its_code(self, rig: Rig) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1)]))
        finding = finding_of(plan, "status_missing")
        assert (finding.level, finding.path) == ("warn", "/shots/0")
        assert "shot b has no picture (its status is missing); black is planned" in finding.message
        assert not plan.blocked

    @pytest.mark.parametrize("wish", ["hold", "title"])
    def test_hold_and_title_without_a_stand_in_are_planned_as_black_with_the_wish_kept(
        self, rig: Rig, wish: str
    ) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, fallback=wish)]))
        gap = segment_of(plan, "b")
        assert (gap.kind, gap.wanted_fallback) == ("gap", wish)
        warning = finding_of(plan, "fallback_unavailable")
        assert (warning.level, warning.path) == ("warn", "/shots/0")
        assert f"wants a {wish} in its place, and no clip made by dvr-prepare" in warning.message
        assert not plan.blocked

    def test_skip_leaves_no_segment_and_the_later_shots_move_up(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip"), rig.ok_shot("c", 3)]
        plan = rig.plan(manifest(shots))
        assert [(s.shot_id, s.start_frame) for s in plan.segments] == [("a", 0), ("c", 96)]
        assert plan.skipped == (Skipped("b", "sc1", "status_missing"),)
        assert (
            "skipped and the shots after it move up" in finding_of(plan, "status_missing").message
        )
        assert "fallback_unavailable" not in finding_codes(plan)
        assert not plan.blocked

    def test_a_skipped_first_shot_lets_the_second_start_the_timeline(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, fallback="skip"), rig.ok_shot("b", 2)]
        assert segment_of(rig.plan(manifest(shots)), "b").start_frame == 0

    @pytest.mark.parametrize("policy", ["hold", "title"])
    def test_the_policy_of_the_project_is_the_fallback_of_a_shot_that_names_none(
        self, rig: Rig, policy: str
    ) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1)], gap_policy=policy))
        assert segment_of(plan, "b").wanted_fallback == policy
        assert findings_with(plan, "fallback_unavailable")

    def test_a_shot_that_names_a_fallback_overrides_the_policy(self, rig: Rig) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, fallback="black")], gap_policy="hold"))
        assert segment_of(plan, "b").wanted_fallback == "black"
        assert not findings_with(plan, "fallback_unavailable")

    def test_black_is_the_policy_when_the_project_names_none(self, rig: Rig) -> None:
        assert (
            segment_of(rig.plan(manifest([missing_shot("b", 1)])), "b").wanted_fallback == "black"
        )

    def test_a_plan_of_nothing_but_skipped_shots_is_blocked_as_empty(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, fallback="skip"), missing_shot("b", 2, fallback="skip")]
        plan = rig.plan(manifest(shots))
        blocker = finding_of(plan, "empty_plan")
        assert (blocker.level, blocker.path) == ("fail", "")
        assert (
            blocker.message == "no shot has a place on the timeline, so there is nothing to build"
        )
        assert (plan.segments, plan.length, plan.blocked) == ((), 0, True)


class TestCriticality:
    def test_a_must_shot_that_cannot_be_placed_blocks_the_plan(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), shot("b", 2, status="refused", criticality="must")]
        plan = rig.plan(manifest(shots))
        blocker = finding_of(plan, "must_unavailable")
        assert (blocker.level, blocker.path) == ("fail", "/shots/1")
        assert "shot b must be in the film and has no picture: status_refused" in blocker.message
        assert plan.blocked

    def test_the_blocked_plan_still_shows_the_hole_as_black(self, rig: Rig) -> None:
        plan = rig.plan(manifest([shot("b", 1, status="refused", criticality="must")]))
        assert segment_of(plan, "b").kind == "gap"
        assert [m.name for m in plan.markers] == ["GAP b"]

    def test_the_reason_is_not_reported_twice(self, rig: Rig) -> None:
        plan = rig.plan(manifest([shot("b", 1, status="refused", criticality="must")]))
        assert finding_codes(plan) == ["must_unavailable"]

    @pytest.mark.parametrize("fallback", ["skip", "hold"])
    def test_a_must_shot_is_never_skipped_and_its_wish_does_not_unblock_it(
        self, rig: Rig, fallback: str
    ) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, criticality="must", fallback=fallback)]))
        assert plan.skipped == ()
        assert segment_of(plan, "b").kind == "gap"
        assert plan.blocked

    @pytest.mark.parametrize("criticality", ["should", "may"])
    def test_other_shots_fall_back_without_blocking(self, rig: Rig, criticality: str) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, criticality=criticality)]))
        assert not plan.blocked

    def test_a_must_shot_whose_clip_fails_the_gate_blocks_with_the_gates_code(
        self, rig: Rig
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("b", frames=98, criticality="must")]))
        assert "has no picture: frames_off_plan" in finding_of(plan, "must_unavailable").message

    def test_a_must_shot_that_is_placed_is_no_trouble(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("b", criticality="must")]))
        assert not plan.blocked


class TestGapLength:
    @pytest.mark.parametrize(
        ("planned_s", "fps", "frames"),
        [(3.5, 24, 84), (4, 24, 96), (0.35, 10, 4), (0.25, 10, 3), (0.01, 24, 1), (1, 30, 30)],
    )
    def test_a_gap_lasts_the_planned_seconds_in_whole_frames_and_a_frame_at_least(
        self, rig: Rig, planned_s: float, fps: int, frames: int
    ) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, planned_s=planned_s)], timeline_fps=fps))
        assert segment_of(plan, "b").frames == frames


class TestTransitions:
    @pytest.mark.parametrize("transition", ["cut", "continuous"])
    def test_cut_and_continuous_are_cuts_and_say_nothing(self, rig: Rig, transition: str) -> None:
        # Short shots: two of 4 s joined continuously would play past the limit on uncut picture.
        shots = [
            rig.ok_shot("a", 1, frames=49, planned_s=2),
            rig.ok_shot("b", 2, frames=49, planned_s=2, transition_in=transition),
        ]
        assert finding_codes(rig.plan(manifest(shots))) == []

    def test_a_dissolve_between_takes_used_whole_becomes_a_cut_with_a_warning(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2, transition_in="dissolve")]
        plan = rig.plan(manifest(shots))
        warning = finding_of(plan, "transition_not_applied")
        assert (warning.level, warning.path) == ("warn", "/shots/1/transition_in")
        assert warning.message == (
            "shot b asks for a dissolve and the conform cuts: the takes hold 0 frame(s) before "
            "the window of b and 1 after the window of a, too few to dissolve over"
        )
        assert (segment_of(plan, "b").start_frame, segment_of(plan, "b").dissolve_in) == (96, None)

    @pytest.mark.parametrize(
        ("first", "second", "frames"),
        [
            pytest.param({}, {"in_s": 1, "out_s": 3}, 12, id="half a second"),
            pytest.param({}, {"in_s": 0.125, "out_s": 2.125}, 7, id="three frames of head"),
            pytest.param({"frames": 52}, {"in_s": 1, "out_s": 3}, 8, id="four frames of tail"),
        ],
    )
    def test_a_dissolve_is_centred_on_the_cut_over_the_frames_the_takes_hold(
        self, rig: Rig, first: dict[str, Any], second: dict[str, Any], frames: int
    ) -> None:
        window = {"frames": 240, "planned_s": 2}
        shots = [
            rig.ok_shot("a", 1, **{**window, "in_s": 0, "out_s": 2, **first}),
            rig.ok_shot("b", 2, **{**window, **second}, transition_in="dissolve"),
        ]

        plan = rig.plan(manifest(shots))

        assert (segment_of(plan, "b").start_frame, segment_of(plan, "b").dissolve_in) == (
            48,
            frames,
        )
        assert finding_codes(plan) == []

    def test_the_dissolve_of_the_first_shot_has_nothing_to_dissolve_from(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("a", 1, transition_in="dissolve")]))
        assert finding_codes(plan) == []

    def test_the_first_picture_on_the_timeline_is_the_first_even_after_a_skipped_shot(
        self, rig: Rig
    ) -> None:
        shots = [
            missing_shot("a", 1, fallback="skip"),
            rig.ok_shot("b", 2, transition_in="dissolve"),
        ]
        assert "transition_not_applied" not in finding_codes(rig.plan(manifest(shots)))

    @pytest.mark.parametrize(("missing", "order"), [("a", 1), ("b", 2)])
    def test_a_dissolve_beside_a_gap_is_a_cut(self, rig: Rig, missing: str, order: int) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2)]
        shots[order - 1] = missing_shot(missing, order)
        shots[1]["transition_in"] = "dissolve"

        warning = finding_of(rig.plan(manifest(shots)), "transition_not_applied")

        assert warning.message.endswith("a dissolve needs a take on both sides of the cut")

    def test_a_skipped_shot_asks_for_nothing(self, rig: Rig) -> None:
        shots = [
            rig.ok_shot("a", 1),
            missing_shot("b", 2, fallback="skip", transition_in="dissolve"),
        ]
        assert "transition_not_applied" not in finding_codes(rig.plan(manifest(shots)))


class TestMarkers:
    def test_each_gap_gets_a_red_marker_on_its_first_frame_for_its_length(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, planned_s=2)]
        plan = rig.plan(manifest(shots))
        assert plan.markers == (
            Marker(
                96,
                "Red",
                "GAP b",
                "status missing; status_missing: its status is missing; criticality should; "
                "wanted fallback black",
                48,
            ),
        )

    def test_the_note_keeps_the_wish_that_v1_cannot_fulfil(self, rig: Rig) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, fallback="title", criticality="may")]))
        note = plan.markers[0].note
        assert note.endswith("criticality may; wanted fallback title")

    def test_a_skipped_shot_has_no_frame_and_so_no_marker(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip")]
        assert rig.plan(manifest(shots)).markers == ()

    def test_placed_shots_are_marked_blue_only_when_asked(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("a", 1), rig.ok_shot("b", 2, scene_id="sc9", planned_s=4)])
        assert rig.plan(document).markers == ()
        marks = rig.plan(document, shot_markers=True).markers
        assert marks == (
            Marker(0, "Blue", "a", "scene sc1, planned 4 s", 96),
            Marker(96, "Blue", "b", "scene sc9, planned 4 s", 96),
        )

    def test_a_planned_length_with_a_fraction_is_written_plainly(self, rig: Rig) -> None:
        clip = clip_of(85)
        plan = rig.plan(manifest([rig.ok_shot("a", clip=clip, planned_s=3.5)]), shot_markers=True)
        assert plan.markers[0].note == "scene sc1, planned 3.5 s"

    def test_gaps_keep_their_red_marker_when_shot_markers_are_on(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2)]
        marks = rig.plan(manifest(shots), shot_markers=True).markers
        assert [(m.frame, m.color) for m in marks] == [(0, "Blue"), (96, "Red")]


class TestSettings:
    def test_the_settings_come_in_the_order_resolve_needs_all_as_texts(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("a")]))
        assert plan.settings == (
            ("useCustomSettings", "1"),
            ("timelineResolutionWidth", "1080"),
            ("timelineResolutionHeight", "1920"),
            ("timelineFrameRate", "24"),
            ("timelineInputResMismatchBehavior", "scaleToCrop"),
        )

    @pytest.mark.parametrize(
        ("fields", "fit"),
        [
            pytest.param({}, "fill", id="fill when the manifest says nothing"),
            pytest.param({"fit": "fit"}, "fit", id="fit"),
            pytest.param({"fit": "crop"}, "crop", id="crop"),
        ],
    )
    def test_the_fit_of_the_manifest_is_the_fit_of_the_plan(
        self, rig: Rig, fields: dict[str, Any], fit: str
    ) -> None:
        assert rig.plan(manifest([rig.ok_shot("a")], **fields)).project.fit == fit

    @pytest.mark.parametrize(
        ("fields", "fit", "scaling"),
        [
            pytest.param({}, None, [], id="Resolve's own setting when the manifest says nothing"),
            pytest.param({"fit": "fit"}, "fit", ["scaleToFit"], id="a stated fit is set"),
        ],
    )
    def test_footage_alone_is_scaled_only_by_a_stated_fit(
        self, rig: Rig, fields: dict[str, Any], fit: str | None, scaling: list[str]
    ) -> None:
        footage = rig.ok_shot("f", frames=240, origin="footage", planned_s=2, in_s=0, out_s=2)

        plan = rig.plan(manifest([footage], **fields))

        assert plan.project.fit == fit
        assert [v for k, v in plan.settings if k == "timelineInputResMismatchBehavior"] == scaling

    def test_one_generated_take_among_footage_makes_the_default_fill(self, rig: Rig) -> None:
        footage = rig.ok_shot("f", frames=240, origin="footage", planned_s=2, in_s=0, out_s=2)

        assert rig.plan(manifest([footage, rig.ok_shot("a", 2)])).project.fit == "fill"

    def test_the_project_is_recorded_with_the_default_audio_rate(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("a")], name="Night Market"))
        project = plan.project
        assert (project.name, project.timeline_fps, project.width, project.height) == (
            "Night Market",
            24,
            1080,
            1920,
        )
        assert project.audio_rate == 48000

    def test_an_audio_rate_of_the_manifest_is_kept(self, rig: Rig) -> None:
        assert rig.plan(manifest([rig.ok_shot("a")], audio_rate=44100)).project.audio_rate == 44100

    @pytest.mark.parametrize("name", [" ", "   ", "\t \t"])
    def test_a_blank_project_name_is_no_name(self, rig: Rig, name: str) -> None:
        assert rig.plan(manifest([rig.ok_shot("a")], name=name)).project.name is None

    def test_an_empty_project_name_is_refused_by_the_schema_before_any_planning(
        self, rig: Rig
    ) -> None:
        with pytest.raises(PlanRefused, match="at /project/name"):
            rig.plan(manifest([rig.ok_shot("a")], name=""))

    def test_the_plan_is_stamped_by_the_clock_in_utc(self, rig: Rig) -> None:
        assert rig.plan(manifest([rig.ok_shot("a")])).created_at == CREATED_AT


class TestTakeSound:
    @pytest.mark.parametrize(
        ("project", "content", "muted", "unstated"),
        [
            pytest.param({}, {}, False, True, id="by_content keeps a take that does not say"),
            pytest.param({}, {"audio_content": "none"}, True, False, id="a stated none mutes"),
            pytest.param({}, {"audio_content": "ambience"}, False, False, id="ambience plays"),
            pytest.param({}, {"audio_content": "speech_lipsync"}, False, False, id="speech plays"),
            pytest.param({"take_sound": "all"}, {}, False, False, id="all plays it unnamed"),
            pytest.param({"take_sound": "none"}, {}, True, False, id="none mutes it unnamed"),
            pytest.param(
                {"take_sound": "none"},
                {"audio_content": "speech_lipsync"},
                True,
                False,
                id="none mutes speech",
            ),
        ],
    )
    def test_the_take_sound_and_the_content_of_a_shot_decide_its_mute(
        self,
        rig: Rig,
        project: dict[str, Any],
        content: dict[str, Any],
        muted: bool,
        unstated: bool,
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("a", **content)], **project))

        assert (plan.segments[0].muted, plan.segments[0].audio_unstated) == (muted, unstated)

    @pytest.mark.parametrize(
        ("fields", "recorded"), [({}, "by_content"), ({"take_sound": "all"}, "all")]
    )
    def test_the_take_sound_is_recorded_in_the_project(
        self, rig: Rig, fields: dict[str, Any], recorded: str
    ) -> None:
        assert rig.plan(manifest([rig.ok_shot("a")], **fields)).project.take_sound == recorded

    @pytest.mark.parametrize("take_sound", ["none", "by_content"])
    def test_the_sound_of_footage_plays_whatever_the_take_sound(
        self, rig: Rig, take_sound: str
    ) -> None:
        footage = rig.ok_shot("f", frames=240, origin="footage", planned_s=2, in_s=0, out_s=2)

        segment = rig.plan(manifest([footage], take_sound=take_sound)).segments[0]

        assert (segment.muted, segment.audio_unstated) == (False, False)

    @pytest.mark.parametrize(
        ("content", "muted"),
        [
            ("none", True),
            ("ambience", False),
            ("sync_sfx", False),
            ("speech_lipsync", False),
        ],
    )
    @pytest.mark.parametrize("take_sound", ["all", "none", "by_content"])
    def test_footage_that_says_what_it_carries_is_muted_only_for_none(
        self, rig: Rig, take_sound: str, content: str, muted: bool
    ) -> None:
        footage = rig.ok_shot(
            "f", frames=240, origin="footage", planned_s=2, in_s=0, out_s=2, audio_content=content
        )

        segment = rig.plan(manifest([footage], take_sound=take_sound)).segments[0]

        assert (segment.muted, segment.audio_unstated) == (muted, False)

    @pytest.mark.parametrize("take_sound", ["none", "by_content"])
    def test_a_take_without_sound_has_nothing_to_mute_or_keep(
        self, rig: Rig, take_sound: str
    ) -> None:
        silent = rig.ok_shot("a", clip=clip_of(sound=False))

        segment = rig.plan(manifest([silent], take_sound=take_sound)).segments[0]

        assert (segment.muted, segment.audio_unstated) == (False, False)

    def test_a_gap_has_no_mute(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("a"), missing_shot("b", 2)], take_sound="none"))

        assert [segment.muted for segment in plan.segments] == [True, None]


class TestFractionalRate:
    @staticmethod
    def fractional(rig: Rig, fps: float, whole_clip_rate: int) -> ConformPlan:
        clip = clip_of(whole_clip_rate * 4 + 1, fps=whole_clip_rate)
        return rig.plan(manifest([rig.ok_shot("a", clip=clip)], timeline_fps=fps))

    @pytest.mark.parametrize(("fps", "whole"), [(23.976, 24), (29.97, 30), (59.94, 60)])
    def test_a_fractional_rate_blocks_the_plan_and_the_plan_counts_the_nearest_whole_rate(
        self, rig: Rig, fps: float, whole: int
    ) -> None:
        plan = self.fractional(rig, fps, whole)
        blocker = finding_of(plan, "fractional_fps")
        assert (blocker.level, blocker.path) == ("fail", "/project/timeline_fps")
        assert f"timeline_fps {fps} is not a whole number" in blocker.message
        assert f"this plan counts {whole} fps and cannot be applied" in blocker.message
        assert plan.blocked
        assert plan.project.timeline_fps == whole

    def test_the_checkers_warning_is_changed_into_the_blocker_and_not_added_to(
        self, rig: Rig
    ) -> None:
        plan = self.fractional(rig, 23.976, 24)
        assert len(findings_with(plan, "fractional_fps")) == 1

    def test_clips_at_the_fractional_rate_are_not_blocked_one_by_one(self, rig: Rig) -> None:
        clip = clip_of(97, rate=Rate(24000, 1001))
        plan = rig.plan(manifest([rig.ok_shot("a", clip=clip)], timeline_fps=23.976))
        assert finding_codes(plan, "fail") == ["fractional_fps"]

    def test_a_rate_below_one_is_counted_as_one_frame_a_second(self, rig: Rig) -> None:
        plan = rig.plan(manifest([missing_shot("a", 1, planned_s=2)], timeline_fps=0.4))
        assert plan.project.timeline_fps == 1
        assert segment_of(plan, "a").frames == 2
        assert finding_of(plan, "fractional_fps").level == "fail"

    def test_the_blocker_that_is_carried_from_the_checker_is_logged(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.conform_run")
        self.fractional(rig, 23.976, 24)
        logged = [record.getMessage() for record in caplog.records]
        assert any("blocker fractional_fps at /project/timeline_fps" in line for line in logged)

    def test_a_rate_written_with_a_point_but_whole_is_fine_and_counted_as_a_whole_number(
        self, rig: Rig
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("a")], timeline_fps=24.0))
        assert finding_codes(plan) == []
        assert type(plan.project.timeline_fps) is int


class TestAbsurdPlans:
    def test_a_shot_of_more_than_a_day_is_refused_by_name(self, rig: Rig) -> None:
        document = manifest([missing_shot("b", 1, planned_s=24 * HOUR + 1)])
        with pytest.raises(PlanRefused, match="planned_s of shot 'b' is 86401 s, longer than"):
            rig.plan(document)

    def test_a_shot_of_exactly_a_day_is_planned(self, rig: Rig) -> None:
        plan = rig.plan(manifest([missing_shot("b", 1, planned_s=24 * HOUR)]))
        assert segment_of(plan, "b").frames == 24 * HOUR * 24

    def test_shots_that_together_pass_a_day_are_refused_at_the_one_that_does(
        self, rig: Rig
    ) -> None:
        shots = [missing_shot("a", 1, planned_s=24 * HOUR), missing_shot("b", 2, planned_s=0.05)]
        with pytest.raises(
            PlanRefused, match="the end of the gap of shot 'b' lies at frame 2073601"
        ):
            rig.plan(manifest(shots))

    def test_placed_shots_that_together_pass_a_day_are_refused_at_the_one_that_does(
        self, rig: Rig
    ) -> None:
        day = 24 * HOUR * 24
        long = rig.ok_shot(
            "a", 1, frames=day, origin="footage", source_in_frame=0, source_out_frame=day
        )
        with pytest.raises(PlanRefused, match="the end of shot 'b' lies at frame 2073601"):
            rig.plan(manifest([long, rig.ok_shot("b", 2, frames=1, planned_s=1 / 24)]))

    def test_shots_that_together_make_exactly_a_day_are_planned(self, rig: Rig) -> None:
        shots = [
            missing_shot("a", 1, planned_s=12 * HOUR),
            missing_shot("b", 2, planned_s=12 * HOUR),
        ]
        assert rig.plan(manifest(shots)).length == 24 * HOUR * 24

    def test_a_placed_footage_range_beyond_a_day_is_refused(self, rig: Rig) -> None:
        clip = clip_of(97)
        footage = rig.ok_shot("f", clip=clip, origin="footage", in_s=0, out_s=24 * HOUR + 1)
        with pytest.raises(PlanRefused, match="out_s of shot 'f' is 86401 s"):
            rig.plan(manifest([footage]))
