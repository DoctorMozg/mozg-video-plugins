"""Planning a dvr-prepare run: what is decided per file, the room, the names, a saved plan."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.manifest_checks import Finding
from dvrkit.prepare_estimate import estimate_bytes
from dvrkit.prepare_model import Conflict, DiskCheck, Plan, Skipped
from dvrkit.prepare_plan import PlanSettings, blockers, share_files
from dvrkit.prepare_select import Candidate, Refusal, Selection
from dvrkit.probe import FfprobeUnavailableError, ProbeError
from dvrkit.sizes import GIB
from prepare_docs import (
    CLIPS,
    aac_stem,
    fine_clip,
    item,
    plan_of,
    prores_recipe,
    provider_clip,
    silent_clip,
)
from prepare_fakes import ROOM, Rig, clip_at, shot_of


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path / "out")


def outcome_of(plan: Plan, key: str) -> str:
    return next(item.outcome for item in plan.items if item.key == key)


class TestDecisions:
    def test_a_clip_with_aac_is_prepared_into_the_target_folder(self, rig: Rig) -> None:
        facts = provider_clip(path=clip_at("s1"))
        rig.add(clip_at("s1"), facts)

        plan = rig.plan(shot_of("s1"))

        found = plan.items[0]
        assert (found.outcome, found.target) == ("prepare", rig.out / "s1.mov")
        assert found.recipe is not None
        assert found.estimated_bytes == estimate_bytes(facts, found.recipe)
        assert [action.code for action in found.actions] == ["audio_rewrite", "video_copy"]

    def test_the_facts_and_the_warnings_of_the_rules_stay_with_the_item(self, rig: Rig) -> None:
        facts = replace(provider_clip(path=clip_at("s1")), audio_streams=2)
        rig.add(clip_at("s1"), facts)

        found = rig.plan(shot_of("s1")).items[0]

        assert found.facts == facts
        assert "audio_streams_dropped" in [each.code for each in found.findings]

    def test_a_shot_that_is_a_picture_is_refused_naming_its_origin(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), replace(fine_clip(path=clip_at("s1")), kind="image"))

        found = rig.plan(shot_of("s1", origin="footage")).items[0]

        assert found.outcome == "refused"
        assert found.reason is not None
        assert "'footage'" in found.reason

    def test_a_stem_must_be_sound_whatever_the_file_is(self, rig: Rig) -> None:
        path = CLIPS / "v1.mp4"
        rig.add(path, provider_clip(path=path))

        found = rig.plan(Candidate("v1", "stem", path)).items[0]

        assert (found.outcome, found.reason_code) == ("refused", "not_audio")

    def test_the_source_carries_its_size_and_the_hash_of_its_bytes(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1"), size_bytes=1234))

        plan = rig.plan(shot_of("s1"))

        assert plan.items[0].source.size == 1234
        assert plan.items[0].source.sha256 == rig.hasher.hash_file(clip_at("s1"))

    def test_a_clip_that_needs_nothing_is_unchanged_and_gets_no_target(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), fine_clip(path=clip_at("s1")))

        found = rig.plan(shot_of("s1")).items[0]

        assert (found.outcome, found.target, found.recipe, found.estimated_bytes) == (
            "unchanged",
            None,
            None,
            0,
        )

    def test_a_sound_file_becomes_a_wav(self, rig: Rig) -> None:
        path = CLIPS / "v1.m4a"
        rig.add(path, aac_stem(path=path))

        found = rig.plan(Candidate("v1", "stem", path)).items[0]

        assert (found.outcome, found.target) == ("prepare", rig.out / "v1.wav")

    def test_a_refused_clip_keeps_the_reason_and_the_code_of_the_rules(self, rig: Rig) -> None:
        facts = provider_clip(path=clip_at("s1"))
        assert facts.video is not None
        rig.add(clip_at("s1"), replace(facts, video=replace(facts.video, codec="vp9")))

        found = rig.plan(shot_of("s1")).items[0]

        assert (found.outcome, found.reason_code, found.target) == ("refused", "video_codec", None)
        assert found.reason is not None
        assert "'vp9'" in found.reason

    def test_the_silence_policy_reaches_the_rules(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), silent_clip(path=clip_at("s1")))
        selection = Selection(candidates=(shot_of("s1"),))

        added = rig.planner.plan(selection, PlanSettings(rig.out, silence="add"))
        left = rig.planner.plan(selection, PlanSettings(rig.out, silence="leave"))

        assert (outcome_of(added, "s1"), outcome_of(left, "s1")) == ("prepare", "unchanged")

    def test_the_sound_rate_of_the_selection_is_the_one_asked_for(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), fine_clip(path=clip_at("s1")))

        plan = rig.plan(shot_of("s1"), audio_rate=44100)

        assert (plan.audio_rate, outcome_of(plan, "s1")) == (44100, "prepare")

    def test_a_still_image_given_as_a_file_is_skipped_not_judged(self, rig: Rig) -> None:
        rig.add(CLIPS / "cover.mp4", replace(fine_clip(), kind="image"))

        plan = rig.plan(Candidate("cover", "file", CLIPS / "cover.mp4"))

        assert plan.items == ()
        assert [(s.key, s.reason) for s in plan.skipped] == [
            ("cover", "a still image is not prepared")
        ]

    def test_the_entries_the_selection_left_out_stay_in_the_plan(self, rig: Rig) -> None:
        plan = rig.plan(skipped=(Skipped("notes.txt", "not a media file"),))

        assert [s.key for s in plan.skipped] == ["notes.txt"]

    def test_the_plan_names_its_time_its_folder_and_its_manifest(self, rig: Rig) -> None:
        plan = rig.plan()

        assert plan.created_at == "2023-11-14T22:13:20Z"
        assert plan.out == rig.out
        assert plan.manifest is None


class TestFilesThatCannotBeLookedAt:
    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (ProbeError("'s1.mp4' is empty (0 bytes)"), "'s1.mp4' is empty (0 bytes)"),
            (ProbeError("x" * 500), None),
        ],
        ids=["short", "long"],
    )
    def test_a_file_the_probe_cannot_read_is_refused_with_its_message(
        self, rig: Rig, error: Exception, reason: str | None
    ) -> None:
        rig.add(clip_at("s1"), error)

        found = rig.plan(shot_of("s1")).items[0]

        assert (found.outcome, found.reason_code, found.source.sha256) == (
            "refused",
            "unreadable",
            None,
        )
        assert found.reason is not None
        assert reason is None or found.reason == reason
        assert len(found.reason) <= 240

    def test_a_file_that_vanishes_before_it_is_hashed_is_refused_not_fatal(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        rig.hasher.errors[clip_at("s1")] = PermissionError(13, "Permission denied")

        found = rig.plan(shot_of("s1")).items[0]

        assert (found.outcome, found.reason_code, found.reason) == (
            "refused",
            "unreadable",
            "cannot be read (Permission denied)",
        )

    def test_the_probe_speaks_first_when_it_and_the_hash_both_fail(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), ProbeError("'s1.mp4' is empty (0 bytes)"))
        rig.hasher.errors[clip_at("s1")] = PermissionError(13, "Permission denied")

        found = rig.plan(shot_of("s1")).items[0]

        assert found.reason == "'s1.mp4' is empty (0 bytes)"

    def test_a_missing_ffprobe_stops_the_whole_plan(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), FfprobeUnavailableError("ffprobe could not be started"))

        with pytest.raises(FfprobeUnavailableError):
            rig.plan(shot_of("s1"))

    def test_a_candidate_refused_by_its_name_is_not_probed_at_all(self, rig: Rig) -> None:
        refused = replace(shot_of("a b"), refusal=Refusal("unsafe_key", "the name 'a b' is unfit"))

        found = rig.plan(refused).items[0]

        assert (found.outcome, found.reason_code, found.reason) == (
            "refused",
            "unsafe_key",
            "the name 'a b' is unfit",
        )
        assert (found.kind, found.source.path) == ("shot", clip_at("a b"))
        assert rig.prober.calls == []
        assert rig.hasher.calls == []

    def test_a_manifest_that_failed_its_checks_plans_nothing_and_opens_nothing(
        self, rig: Rig
    ) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        finding = Finding("fail", "json", "", "not JSON")

        plan = rig.plan(shot_of("s1"), manifest_findings=(finding,))

        assert (plan.items, plan.manifest_failed, plan.startable, plan.ok) == (
            (),
            True,
            False,
            False,
        )
        assert rig.prober.calls == []

    def test_a_warning_of_the_manifest_does_not_stop_the_plan(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        warning = Finding("warn", "shared_generated_file", "", "two shots use one file")

        plan = rig.plan(shot_of("s1"), manifest_findings=(warning,))

        assert (len(plan.items), plan.startable) == (1, True)


class TestSharedFootage:
    def test_two_shots_cut_from_one_file_share_one_prepared_file(self, rig: Rig) -> None:
        path = clip_at("s1", "footage.mp4")
        rig.add(path, provider_clip(path=path))

        plan = rig.plan(shot_of("s1", "footage.mp4"), shot_of("s2", "footage.mp4"))

        first, second = plan.items
        assert (first.shares, first.writes) == (None, True)
        assert (second.shares, second.writes) == ("s1", False)
        assert second.target == first.target == rig.out / "s1.mov"
        assert second.estimated_bytes == 0
        assert plan.disk.needed_bytes == first.estimated_bytes

    def test_shots_whose_files_differ_do_not_share(self, rig: Rig) -> None:
        for key in ("s1", "s2"):
            rig.add(clip_at(key), provider_clip(path=clip_at(key)))

        plan = rig.plan(shot_of("s1"), shot_of("s2"))

        assert [item.shares for item in plan.items] == [None, None]

    def test_shots_that_need_different_things_from_one_file_do_not_share(self, rig: Rig) -> None:
        path = clip_at("s1", "footage.mp4")
        rig.add(path, silent_clip(path=path))

        plan = rig.plan(
            shot_of("s1", "footage.mp4"), shot_of("s2", "footage.mp4", audio_content="ambience")
        )

        assert [item.shares for item in plan.items] == [None, None]
        assert [item.outcome for item in plan.items] == ["prepare", "refused"]

    def test_a_shot_and_a_file_of_one_path_do_not_share(self, rig: Rig) -> None:
        path = clip_at("s1", "footage.mp4")
        rig.add(path, provider_clip(path=path))

        plan = rig.plan(shot_of("s1", "footage.mp4"), Candidate("s2", "file", path))

        assert [item.shares for item in plan.items] == [None, None]

    def test_items_of_one_file_that_are_made_differently_are_not_merged(self) -> None:
        first = item("s1")
        second = item("s2", source=first.source, recipe=prores_recipe())

        assert [each.shares for each in share_files([first, second])] == [None, None]

    def test_unchanged_items_have_nothing_to_share(self, rig: Rig) -> None:
        path = clip_at("s1", "footage.mp4")
        rig.add(path, fine_clip(path=path))

        plan = rig.plan(shot_of("s1", "footage.mp4"), shot_of("s2", "footage.mp4"))

        assert [item.shares for item in plan.items] == [None, None]


class TestRoom:
    def test_only_files_that_are_written_count(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        rig.add(clip_at("s2"), fine_clip(path=clip_at("s2")))

        plan = rig.plan(shot_of("s1"), shot_of("s2"))

        assert plan.disk.needed_bytes == plan.items[0].estimated_bytes > 0
        assert plan.disk.free_bytes == ROOM
        assert plan.disk.min_free_bytes == 2 * GIB

    def test_a_plan_that_leaves_exactly_the_reserve_is_fine_and_one_byte_less_is_not(
        self, rig: Rig
    ) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        needed = rig.plan(shot_of("s1")).disk.needed_bytes

        rig.free = needed + 2 * GIB
        enough = rig.plan(shot_of("s1"))
        rig.free = needed + 2 * GIB - 1
        short = rig.plan(shot_of("s1"))

        assert (enough.disk.ok, enough.startable) == (True, True)
        assert (short.disk.ok, short.startable, short.ok) == (False, False, False)

    def test_room_that_cannot_be_measured_stops_a_plan_that_writes(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        rig.free = None

        assert rig.plan(shot_of("s1")).startable is False

    def test_room_that_cannot_be_measured_does_not_stop_a_plan_that_writes_nothing(
        self, rig: Rig
    ) -> None:
        rig.add(clip_at("s1"), fine_clip(path=clip_at("s1")))
        rig.free = None

        assert rig.plan(shot_of("s1")).startable is True

    def test_the_room_is_asked_of_the_target_folder(self, rig: Rig) -> None:
        rig.plan()

        assert rig.asked == [rig.out]

    def test_the_refusal_is_logged(self, rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.prepare_plan")
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        rig.free = 0

        rig.plan(shot_of("s1"))

        assert "not enough room in" in caplog.text


class TestNamesInTheTargetFolder:
    def test_a_free_folder_has_no_conflicts(self, rig: Rig) -> None:
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))

        assert rig.plan(shot_of("s1")).conflicts == ()

    def made(self, rig: Rig, name: str, make: Callable[[Path], object]) -> Plan:
        rig.out.mkdir()
        make(rig.out / name)
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1")))
        return rig.plan(shot_of("s1"))

    @pytest.mark.parametrize(
        ("name", "problem"),
        [
            ("s1.mov", "target_exists"),
            ("s1.mov.part", "part_leftover"),
            ("prepare_report.json", "report_exists"),
        ],
    )
    def test_a_name_in_use_is_a_conflict_that_stops_the_run(
        self, rig: Rig, name: str, problem: str
    ) -> None:
        plan = self.made(rig, name, lambda path: path.write_bytes(b"x"))

        assert [(c.path.name, c.problem) for c in plan.conflicts] == [(name, problem)]
        assert (plan.startable, plan.ok) == (False, False)

    @pytest.mark.parametrize(
        ("name", "problem"),
        [
            ("s1.mov", "target_exists"),
            ("s1.mov.part", "part_leftover"),
            ("prepare_report.json", "report_exists"),
        ],
    )
    def test_a_link_to_nowhere_counts_as_a_name_in_use(
        self, rig: Rig, name: str, problem: str
    ) -> None:
        plan = self.made(rig, name, lambda path: path.symlink_to(rig.out / "nowhere"))

        assert [c.problem for c in plan.conflicts] == [problem]

    def test_a_name_taken_by_a_shared_file_is_one_conflict_and_not_one_per_user(
        self, rig: Rig
    ) -> None:
        path = clip_at("s1", "footage.mp4")
        rig.add(path, provider_clip(path=path))
        rig.out.mkdir()
        (rig.out / "s1.mov").write_bytes(b"x")

        plan = rig.plan(shot_of("s1", "footage.mp4"), shot_of("s2", "footage.mp4"))

        assert [(c.path.name, c.key) for c in plan.conflicts] == [("s1.mov", "s1")]

    def test_the_conflict_names_the_item_it_blocks(self, rig: Rig) -> None:
        plan = self.made(rig, "s1.mov", lambda path: path.write_bytes(b"x"))

        assert plan.conflicts[0].key == "s1"

    def test_a_file_that_is_left_unchanged_blocks_nothing(self, rig: Rig) -> None:
        rig.out.mkdir()
        (rig.out / "s1.mov").write_bytes(b"x")
        rig.add(clip_at("s1"), fine_clip(path=clip_at("s1")))

        assert rig.plan(shot_of("s1")).conflicts == ()

    def test_a_file_that_shares_another_blocks_nothing_of_its_own(self, rig: Rig) -> None:
        path = clip_at("s1", "footage.mp4")
        rig.add(path, provider_clip(path=path))
        rig.out.mkdir()
        (rig.out / "s2.mov").write_bytes(b"x")

        plan = rig.plan(shot_of("s1", "footage.mp4"), shot_of("s2", "footage.mp4"))

        assert plan.conflicts == ()


class TestInputs:
    def test_a_plan_needs_a_selection_and_settings(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match="selection must be a Selection"):
            rig.planner.plan(None, PlanSettings(rig.out))  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="settings must be PlanSettings"):
            rig.planner.plan(Selection(), None)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"out": Path("out")}, "the target folder must be an absolute path"),
            ({"out": "/out"}, "the target folder must be an absolute path"),
            ({"silence": "mute"}, "silence must be one of add, leave"),
            ({"min_free_gib": -1}, "min_free_gib"),
            ({"min_free_gib": float("nan")}, "min_free_gib"),
            ({"min_free_gib": float("inf")}, "min_free_gib"),
        ],
    )
    def test_settings_that_make_no_sense_are_refused(
        self, tmp_path: Path, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            PlanSettings(**{"out": tmp_path, **changes})  # type: ignore[arg-type]

    def test_the_reserve_is_counted_in_bytes(self, tmp_path: Path) -> None:
        assert PlanSettings(tmp_path, min_free_gib=0.5).min_free_bytes == GIB // 2
        assert PlanSettings(tmp_path, min_free_gib=0).min_free_bytes == 0


class TestManyFiles:
    def test_five_hundred_items_are_planned_quickly(self, rig: Rig) -> None:
        candidates = []
        for number in range(500):
            key = f"s{number}"
            rig.add(clip_at(key), provider_clip(path=clip_at(key)))
            candidates.append(shot_of(key))
        started = time.perf_counter()

        plan = rig.plan(*candidates)

        assert len(plan.items) == 500
        assert time.perf_counter() - started < 5.0


class TestBlockers:
    def test_a_plan_with_nothing_in_its_way_has_none(self) -> None:
        assert blockers(plan_of(item())) == []

    def test_each_thing_in_the_way_is_worded_for_a_person(self) -> None:
        plan = plan_of(
            item(),
            manifest_findings=(
                Finding("fail", "json", "", "not JSON"),
                Finding("warn", "x", "", "meh"),
            ),
            conflicts=(Conflict(Path("/out/s1.mov"), "target_exists", "s1"),),
            disk=DiskCheck(3 * GIB, GIB, 2 * GIB + 1),
        )

        assert blockers(plan) == [
            "the manifest fails a check: not JSON",
            "'/out/s1.mov' already exists; dvr-prepare never overwrites a file",
            "not enough room in '/out': 1.00 GiB needed, 3.00 GiB free, 2.00 GiB to be left free",
        ]

    def test_room_that_could_not_be_measured_is_called_unknown(self) -> None:
        plan = plan_of(item(), disk=DiskCheck(None, 1000, 0))

        assert blockers(plan) == [
            "not enough room in '/out': 1000 B needed, unknown free, 0 B to be left free"
        ]
