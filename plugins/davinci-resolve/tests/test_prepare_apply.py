"""Applying a dvr-prepare plan: what is made, what is checked, what is never touched."""

from __future__ import annotations

import errno
import hashlib
import json
import logging
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.prepare_ffmpeg import Conversion, FfmpegError, FfmpegUnavailableError
from dvrkit.prepare_io import PrepareInputError
from dvrkit.prepare_model import ManifestRef
from dvrkit.prepare_plan import PlanSettings
from dvrkit.prepare_select import Candidate, Selection
from dvrkit.probe import ProbeError
from prepare_docs import CLIPS, as_json, fine_clip, made_copy, provider_clip
from prepare_fakes import Run, codes, entry


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


class TestAPreparedFile:
    def test_it_is_made_in_a_part_file_and_named_only_after_it_was_checked(self, run: Run) -> None:
        report = run.apply(run.shot("s1"))

        found = entry(report, "s1")
        assert found.status == "prepared"
        assert found.prepared == run.out / "s1.mov"
        assert (run.out / "s1.mov").read_bytes() == b"prepared"
        assert run.names() == ["prepare_report.json", "s1.mov"]

    def test_the_converter_is_given_the_source_the_part_the_recipe_and_the_length(
        self, run: Run
    ) -> None:
        plan = run.plan(run.shot("s1"))

        run.applier.apply(plan)

        assert run.converter.calls == [
            Conversion(
                CLIPS / "s1.mp4",
                run.out / "s1.mov.part",
                plan.items[0].recipe,  # type: ignore[arg-type]
                provider_clip().duration_s,
            )
        ]

    def test_the_report_holds_the_hash_of_the_new_file_and_of_the_original(self, run: Run) -> None:
        found = entry(run.apply(run.shot("s1")), "s1")

        assert found.prepared_sha256 == hashlib.sha256(b"prepared").hexdigest()
        assert found.source_sha256 == run.hasher.hash_file(CLIPS / "s1.mp4")

    def test_the_report_holds_the_frames_before_and_after(self, run: Run) -> None:
        found = entry(run.apply(run.shot("s1")), "s1")

        assert found.facts_before is not None
        assert found.facts_after is not None
        assert found.facts_before["video"]["frames"] == 121  # type: ignore[index]
        assert found.facts_after["video"]["frames"] == 121  # type: ignore[index]
        assert found.facts_after["path"] == str(run.out / "s1.mov")

    def test_the_findings_of_the_rules_are_kept_with_the_ones_of_the_check(self, run: Run) -> None:
        two_sounds = replace(provider_clip(path=CLIPS / "s1.mp4"), audio_streams=2)

        found = entry(run.apply(run.shot("s1", two_sounds)), "s1")

        assert "audio_streams_dropped" in codes(found)

    def test_the_report_is_written_beside_the_files_as_it_was_returned(self, run: Run) -> None:
        report = run.apply(run.shot("s1"), run.shot("s2"))

        text = (run.out / "prepare_report.json").read_text(encoding="utf-8")

        assert json.loads(text) == as_json(report)
        assert (report.created_at, report.out, report.audio_rate) == (
            "2023-11-14T22:14:50Z",
            run.out,
            48000,
        )

    def test_the_manifest_of_the_plan_is_named_in_the_report(self, run: Run) -> None:
        manifest = ManifestRef(Path("/m/manifest.json"), "f" * 64)
        selection = Selection(candidates=(run.shot("s1"),), manifest=manifest)

        report = run.applier.apply(run.planner.plan(selection, PlanSettings(run.out)))

        assert report.manifest == manifest

    def test_a_folder_that_is_not_there_is_made(self, run: Run) -> None:
        report = run.apply()

        assert report.items == ()
        assert run.names() == ["prepare_report.json"]

    def test_a_deep_folder_is_made_with_its_parents(self, run: Run) -> None:
        run.out = run.root / "a" / "b" / "out"
        run.leaves("s1", made_copy())

        run.apply(run.shot("s1"))

        assert (run.out / "s1.mov").is_file()


class TestWhatNeedsNothing:
    def test_an_unchanged_item_is_listed_with_its_own_file_and_nothing_is_run(
        self, run: Run
    ) -> None:
        path = CLIPS / "s1.mov"
        run.prober.facts[path] = fine_clip(path=path)

        report = run.apply(Candidate("s1", "shot", path))

        found = entry(report, "s1")
        assert (found.status, found.prepared, found.prepared_sha256) == (
            "unchanged",
            path,
            found.source_sha256,
        )
        assert found.facts_before is not None
        assert found.facts_before == found.facts_after
        assert run.converter.calls == []
        assert run.names() == ["prepare_report.json"]

    def test_an_unchanged_item_is_not_read_a_second_time(self, run: Run) -> None:
        path = CLIPS / "s1.mov"
        run.prober.facts[path] = fine_clip(path=path)

        run.apply(Candidate("s1", "shot", path))

        assert run.hasher.calls.count(path) == 1


class TestARefusedItem:
    def vp9(self, run: Run) -> Candidate:
        facts = provider_clip(path=CLIPS / "s1.webm")
        assert facts.video is not None
        return run.shot("s1", replace(facts, video=replace(facts.video, codec="vp9")), "s1.webm")

    def test_it_is_in_the_report_with_the_reason_of_the_rules_first(self, run: Run) -> None:
        found = entry(run.apply(self.vp9(run)), "s1")

        assert (found.status, found.prepared, found.prepared_sha256) == ("refused", None, None)
        assert found.findings[0].code == "video_codec"
        assert found.reason is not None
        assert "'vp9'" in found.reason

    def test_nothing_is_run_for_it(self, run: Run) -> None:
        run.apply(self.vp9(run))

        assert run.converter.calls == []

    def test_the_report_is_not_ok(self, run: Run) -> None:
        assert run.apply(self.vp9(run)).ok is False


class TestSharedFiles:
    def test_two_shots_of_one_source_are_one_conversion_and_two_entries(self, run: Run) -> None:
        first = run.shot("s1", name="footage.mp4")
        second = run.shot("s2", name="footage.mp4")

        report = run.apply(first, second)

        owner, user = entry(report, "s1"), entry(report, "s2")
        assert len(run.converter.calls) == 1
        assert (user.status, user.shares) == ("prepared", "s1")
        assert (user.prepared, user.prepared_sha256) == (owner.prepared, owner.prepared_sha256)
        assert user.facts_after == owner.facts_after
        assert user.facts_before is not None
        assert user.facts_before == owner.facts_before
        assert user.actions != ()
        assert user.actions == owner.actions
        assert user.findings != ()
        assert user.findings == owner.findings
        assert run.names() == ["prepare_report.json", "s1.mov"]

    def test_when_the_file_cannot_be_made_both_are_failed_and_the_second_says_why(
        self, run: Run
    ) -> None:
        first = run.shot("s1", name="footage.mp4")
        second = run.shot("s2", name="footage.mp4")
        run.converter.errors["footage"] = FfmpegError("ffmpeg failed on 'footage.mp4' (exit 1)")

        report = run.apply(first, second)

        owner, user = entry(report, "s1"), entry(report, "s2")
        assert (owner.status, user.status, user.shares) == ("failed", "failed", "s1")
        assert user.findings[0].code == "shared_file_failed"
        assert user.reason == (
            "the file shared with 's1' was not made: ffmpeg failed on 'footage.mp4' (exit 1)"
        )


class TestWhatChangedSinceThePlan:
    def test_a_source_that_changed_is_failed_before_ffmpeg_starts(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        run.hasher.changed[CLIPS / "s1.mp4"] = "e" * 64

        found = entry(run.applier.apply(plan), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "source_changed")
        assert found.reason == "the source changed since the plan: its SHA-256 differs"
        assert run.converter.calls == []
        assert run.names() == ["prepare_report.json"]

    def test_a_source_that_cannot_be_read_any_more_is_failed_saying_so(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        run.hasher.errors[CLIPS / "s1.mp4"] = PermissionError(errno.EACCES, "Permission denied")

        found = entry(run.applier.apply(plan), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "source_unreadable")
        assert found.reason == "the source cannot be read (Permission denied)"

    def test_a_file_that_took_the_name_is_left_as_it_is_and_the_item_is_failed(
        self, run: Run
    ) -> None:
        plan = run.plan(run.shot("s1"))
        run.out.mkdir()
        (run.out / "s1.mov").write_bytes(b"theirs")

        found = entry(run.applier.apply(plan), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "target_exists")
        assert "already exists" in str(found.reason)
        assert (run.out / "s1.mov").read_bytes() == b"theirs"
        assert run.converter.calls == []

    def test_a_link_to_nowhere_that_took_the_name_is_left_as_it_is(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        run.out.mkdir()
        (run.out / "s1.mov").symlink_to(run.root / "nowhere")

        found = entry(run.applier.apply(plan), "s1")

        assert found.findings[0].code == "target_exists"
        assert (run.out / "s1.mov").is_symlink()
        assert not (run.root / "nowhere").exists()
        assert run.converter.calls == []

    def test_a_part_file_that_appeared_is_never_deleted(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        run.out.mkdir()
        (run.out / "s1.mov.part").write_bytes(b"theirs")

        found = entry(run.applier.apply(plan), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "part_leftover")
        assert "left over from an interrupted run" in str(found.reason)
        assert (run.out / "s1.mov.part").read_bytes() == b"theirs"
        assert run.converter.calls == []

    def test_a_file_that_takes_the_name_while_ffmpeg_works_is_never_replaced(
        self, run: Run
    ) -> None:
        candidate = run.shot("s1")

        def take_the_name(_: Conversion) -> None:
            (run.out / "s1.mov").write_bytes(b"theirs")

        run.converter.before["s1"] = take_the_name

        found = entry(run.apply(candidate), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "target_exists")
        assert "already exists" in str(found.reason)
        assert (run.out / "s1.mov").read_bytes() == b"theirs"
        assert run.names() == ["prepare_report.json", "s1.mov"]


class TestFailures:
    def test_ffmpeg_failing_removes_the_part_and_the_run_goes_on(self, run: Run) -> None:
        bad, good = run.shot("s1"), run.shot("s2")
        run.converter.errors["s1"] = FfmpegError("ffmpeg failed on 's1.mp4' (exit code 1)")

        report = run.apply(bad, good)

        assert [each.status for each in report.items] == ["failed", "prepared"]
        assert entry(report, "s1").findings[0].code == "ffmpeg_failed"
        assert entry(report, "s1").reason == "ffmpeg failed on 's1.mp4' (exit code 1)"
        assert report.ok is False
        assert run.names() == ["prepare_report.json", "s2.mov"]

    def test_a_timeout_is_a_failure_of_that_item_with_its_message(self, run: Run) -> None:
        run.converter.errors["s1"] = FfmpegError("ffmpeg did not finish 's1.mp4' within 210 s")

        found = entry(run.apply(run.shot("s1")), "s1")

        assert found.reason == "ffmpeg did not finish 's1.mp4' within 210 s"
        assert run.names() == ["prepare_report.json"]

    def test_a_disk_that_fills_up_is_a_failure_of_that_item(self, run: Run) -> None:
        run.converter.errors["s1"] = OSError(errno.ENOSPC, "No space left on device")

        found = entry(run.apply(run.shot("s1")), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "io_error")
        assert found.reason == "No space left on device"
        assert run.names() == ["prepare_report.json"]

    def test_a_file_that_does_not_keep_its_promise_is_removed_and_failed(self, run: Run) -> None:
        candidate = run.shot("s1")
        good = made_copy()
        assert good.video is not None
        run.leaves("s1", replace(good, video=replace(good.video, frames=99)))

        found = entry(run.apply(candidate), "s1")

        assert (found.status, found.prepared) == ("failed", None)
        assert found.findings[0].code == "prepared_frames"
        assert run.names() == ["prepare_report.json"]

    def test_what_was_read_of_the_rejected_file_stays_in_the_report(self, run: Run) -> None:
        candidate = run.shot("s1")
        good = made_copy()
        assert good.video is not None
        run.leaves("s1", replace(good, video=replace(good.video, frames=99)))

        found = entry(run.apply(candidate), "s1")

        assert found.facts_after is not None
        assert found.facts_after["video"]["frames"] == 99  # type: ignore[index]

    def test_a_file_the_probe_cannot_read_is_removed_and_failed(self, run: Run) -> None:
        candidate = run.shot("s1")
        run.leaves("s1", ProbeError("'s1.mov.part' is empty (0 bytes)"))

        found = entry(run.apply(candidate), "s1")

        assert (found.status, found.findings[0].code) == ("failed", "prepared_unreadable")
        assert found.reason == "'s1.mov.part' is empty (0 bytes)"
        assert run.names() == ["prepare_report.json"]

    def test_the_other_files_of_the_folder_are_left_alone(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        run.out.mkdir()
        (run.out / "keep.txt").write_text("mine", encoding="utf-8")
        run.converter.errors["s1"] = FfmpegError("ffmpeg failed on 's1.mp4' (exit code 1)")

        run.applier.apply(plan)

        assert (run.out / "keep.txt").read_text(encoding="utf-8") == "mine"

    def test_a_failure_is_logged_with_its_code(
        self, run: Run, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.prepare_apply")
        run.converter.errors["s1"] = FfmpegError("ffmpeg failed on 's1.mp4' (exit code 1)")

        run.apply(run.shot("s1"))

        assert "shot 's1' failed (ffmpeg_failed)" in caplog.text

    def test_an_interrupt_removes_the_part_and_goes_on_up(self, run: Run) -> None:
        run.converter.errors["s1"] = KeyboardInterrupt()

        with pytest.raises(KeyboardInterrupt):
            run.apply(run.shot("s1"))

        assert run.names() == []


class TestFfmpegMissing:
    MISSING = "ffmpeg could not be started for 's1.mp4' (No such file); install FFmpeg"

    def test_when_nothing_was_made_yet_the_call_could_not_run(self, run: Run) -> None:
        run.converter.errors["s1"] = FfmpegUnavailableError(self.MISSING)

        with pytest.raises(FfmpegUnavailableError, match="install FFmpeg"):
            run.apply(run.shot("s1"))

        assert run.names() == []

    def test_a_file_that_needs_nothing_is_not_a_file_made(self, run: Run) -> None:
        fine = CLIPS / "s0.mov"
        run.prober.facts[fine] = fine_clip(path=fine)
        run.converter.errors["s1"] = FfmpegUnavailableError(self.MISSING)

        with pytest.raises(FfmpegUnavailableError, match="install FFmpeg"):
            run.apply(Candidate("s0", "shot", fine), run.shot("s1"))

        assert run.names() == []

    def test_after_a_file_was_made_the_report_is_kept_and_the_rest_fail(self, run: Run) -> None:
        first, second = run.shot("s1"), run.shot("s2")
        run.converter.errors["s2"] = FfmpegUnavailableError(self.MISSING)

        report = run.apply(first, second)

        assert [each.status for each in report.items] == ["prepared", "failed"]
        assert entry(report, "s2").findings[0].code == "ffmpeg_unavailable"
        assert entry(report, "s2").reason == self.MISSING
        assert (run.out / "prepare_report.json").is_file()


class TestWhatTheCallRefuses:
    def test_a_plan_that_cannot_be_started_is_refused_with_its_blockers(self, run: Run) -> None:
        run.out.mkdir()
        (run.out / "s1.mov").write_bytes(b"theirs")
        plan = run.plan(run.shot("s1"))

        with pytest.raises(ValueError, match=r"the plan cannot be started: .* already exists"):
            run.applier.apply(plan)

        assert run.names() == ["s1.mov"]

    def test_a_value_that_is_no_plan_is_refused(self, run: Run) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            run.applier.apply(None)  # type: ignore[arg-type]

    def test_a_target_folder_that_is_a_file_is_an_input_error(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        run.out.write_bytes(b"a file")

        with pytest.raises(
            PrepareInputError, match=r"the target folder .* cannot be made \(File exists\)"
        ):
            run.applier.apply(plan)

    def test_a_report_that_cannot_be_written_is_an_input_error_naming_the_files(
        self, run: Run
    ) -> None:
        plan = run.plan(run.shot("s1"))
        run.out.mkdir()
        (run.out / "prepare_report.json").write_text("theirs", encoding="utf-8")

        with pytest.raises(
            PrepareInputError, match=r"the report could not be written \(File exists\)"
        ) as caught:
            run.applier.apply(plan)

        assert "the prepared files are in" in str(caught.value)
        assert (run.out / "prepare_report.json").read_text(encoding="utf-8") == "theirs"
        assert (run.out / "s1.mov").is_file()

    def test_an_item_with_no_recipe_is_refused_before_anything_is_made(self, run: Run) -> None:
        plan = run.plan(run.shot("s1"))
        broken = replace(plan, items=(replace(plan.items[0], facts=None),))

        with pytest.raises(ValueError, match="needs a recipe, target and facts"):
            run.applier.apply(broken)

        assert not run.out.exists()


class TestOrder:
    def test_the_report_keeps_the_order_of_the_plan_whatever_became_of_each_item(
        self, run: Run
    ) -> None:
        fine = CLIPS / "s2.mov"
        run.prober.facts[fine] = fine_clip(path=fine)
        candidates = (
            run.shot("s1"),
            Candidate("s2", "shot", fine),
            run.shot("s3"),
            run.shot("s4"),
        )
        run.converter.errors["s3"] = FfmpegError("ffmpeg failed on 's3.mp4' (exit code 1)")

        report = run.apply(*candidates)

        assert [(each.key, each.status) for each in report.items] == [
            ("s1", "prepared"),
            ("s2", "unchanged"),
            ("s3", "failed"),
            ("s4", "prepared"),
        ]
        assert report.counts() == {
            "prepared": 2,
            "unchanged": 1,
            "refused": 0,
            "failed": 1,
            "skipped": 0,
        }
