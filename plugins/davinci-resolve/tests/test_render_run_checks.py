"""A master run read back: the job record in the queue, and the checks of the finished file."""

from __future__ import annotations

import errno
import json
import logging
import sys
import uuid
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest
from conform_docs import ScriptedProber, missing_shot, sound_facts
from conform_model_docs import make_plan
from conftest import ManualTime, Studio
from dvrkit.audio_measure import Audio
from dvrkit.conform_manifest import LoudnessTarget
from dvrkit.deliver import ColourTags
from dvrkit.errors import ResolveError
from dvrkit.master_sound import MasterSound, SoundReadError, SoundWindow
from dvrkit.mix_live import read_live_mix
from dvrkit.mix_residual import LIMIT_NOTE
from dvrkit.mix_sum import summed
from dvrkit.probe import Kind, ProbeError
from dvrkit.probe import MediaFacts as FileFacts
from dvrkit.probe_rules import QcFinding
from dvrkit.render_cli import load_cuts, load_sound
from dvrkit.render_run import PictureJudge, ReportError, SoundJudge, write_report
from dvrkit.render_sound import (
    ExpectedMix,
    SoundCheck,
    StemWindows,
    load_sound_check,
    stem_windows,
)
from manifest_docs import Doc, insert, manifest, shot, stem
from media_files import requires_ffmpeg
from mix_apply_world import MixWorld
from mix_fakes import ArrayDecoder, steady
from probe_cli_docs import write_manifest
from render_cli_world import build_cli, job_args, report_of
from render_live import (
    Live,
    build_live,
    give_timelines_settings,
    queue_job,
    use_manual_time,
)
from render_run_world import (
    GOOD_FACTS,
    RunWorld,
    SoundCalls,
    build_run_world,
    dead,
    fill,
    finding_codes,
    finding_messages,
    record_calls,
)
from resolve_fakes import as_api
from resolve_fakes.render import FakeJob, write_placeholder
from test_master_sound import (
    FACTS,
    MASTER,
    NARROW,
    SILENT,
    WIDE,
    HeldSound,
    make_wav,
    meter,
    sound,
    wav_facts,
)


@pytest.fixture
def live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    manual_time: ManualTime,
) -> Live:
    give_timelines_settings(monkeypatch)
    use_manual_time(monkeypatch, manual_time)
    return build_live(make_studio, tmp_path, backup_folder, add_backup)


@pytest.fixture
def world(live: Live) -> RunWorld:
    return build_run_world(live)


def after_the_render(live: Live, action: Callable[[Path], None]) -> None:
    """Resolve writes the file as usual, then `action` happens before anyone looks at it."""

    def output(timeline: Any, settings: dict[str, Any], target: Path) -> None:  # noqa: ANN401
        write_placeholder(timeline, settings, target)
        action(target)

    live.project.render_output = output


def break_once(monkeypatch: pytest.MonkeyPatch, owner: object, name: str) -> None:
    """The first call to the method raises like a dead handle; later calls work."""
    original = getattr(owner, name)
    broken: list[bool] = []

    def call(*args: object) -> object:
        if not broken:
            broken.append(True)
            dead()
        return original(*args)

    monkeypatch.setattr(owner, name, call)


def disappear_on_second_completion(
    monkeypatch: pytest.MonkeyPatch, live: Live, target: Path, replacement: Callable[[Path], None]
) -> None:
    """Resolve says Complete twice (the renderer's poll, the read-back), then the file goes."""
    original = live.project.GetRenderJobStatus
    answers: list[str] = []

    def status(job_id: str) -> dict[str, Any]:
        reply = original(job_id)
        answers.append(reply["JobStatus"])
        if answers.count("Complete") == 2:
            replacement(target)
        return reply

    monkeypatch.setattr(live.project, "GetRenderJobStatus", status)


class TestJobRecord:
    def test_a_queue_entry_of_an_earlier_attempt_with_the_same_name_is_not_this_jobs(
        self, world: RunWorld
    ) -> None:
        stale = queue_job(world.live, "m")

        outcome = world.run()

        assert outcome.job is not None
        assert outcome.job["record"]["JobId"] != stale
        assert outcome.findings == ()

    def test_a_queue_unreadable_before_the_render_is_matched_by_name_and_folder(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        break_once(monkeypatch, world.live.project, "GetRenderJobList")

        outcome = world.run()

        assert outcome.job is not None
        assert outcome.job["record"]["OutputFilename"] == "m.mov"
        assert outcome.findings == ()

    def test_two_new_entries_for_the_file_are_flagged_and_the_last_is_recorded(
        self, world: RunWorld
    ) -> None:
        project = world.live.project
        clone = str(uuid.UUID(int=99))
        queue_job(world.live, "old")

        def add_clone(target: Path) -> None:
            first = next(
                job for job in project.render_jobs.values() if job.settings["CustomName"] == "m"
            )
            record = {**first.record, "JobId": clone}
            project.render_jobs[clone] = FakeJob(record, first.timeline, first.settings, "Complete")

        after_the_render(world.live, add_clone)

        outcome = world.run()

        assert finding_messages(outcome, "job_record_ambiguous") == [
            "2 new queue entries name 'm.mov'; the last is recorded"
        ]
        assert outcome.job is not None
        assert outcome.job["record"]["JobId"] == clone
        assert not outcome.failed

    def test_a_new_entry_for_another_file_is_not_this_jobs(self, world: RunWorld) -> None:
        def queue_other(target: Path) -> None:
            queue_job(world.live, "other")

        after_the_render(world.live, queue_other)

        outcome = world.run()

        assert outcome.job is not None
        assert outcome.job["record"]["OutputFilename"] == "m.mov"
        assert outcome.findings == ()

    def test_a_new_entry_for_the_same_name_in_another_folder_is_not_this_jobs(
        self, world: RunWorld
    ) -> None:
        elsewhere = world.live.renders / "elsewhere"

        def queue_elsewhere(target: Path) -> None:
            queue_job(world.live, "m", folder=elsewhere)

        after_the_render(world.live, queue_elsewhere)

        outcome = world.run()

        assert outcome.job is not None
        assert outcome.job["record"]["TargetDir"] == str(world.live.renders)
        assert outcome.findings == ()

    def test_a_job_the_queue_does_not_list_after_a_good_render_is_a_warning(
        self, world: RunWorld
    ) -> None:
        after_the_render(world.live, lambda target: world.live.project.render_jobs.clear())

        outcome = world.run()

        assert finding_messages(outcome, "job_record_missing") == [
            "the render queue holds no new job for 'm.mov'"
        ]
        assert outcome.rendered
        assert outcome.job is None
        assert not outcome.failed

    def test_a_queue_that_cannot_be_read_after_the_render_is_a_warning(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        after_the_render(
            world.live,
            lambda target: monkeypatch.setattr(world.live.project, "GetRenderJobList", dead),
        )

        outcome = world.run()

        assert finding_messages(outcome, "job_record_unread") == [
            "the render queue could not be read: Resolve stopped answering while reading the "
            "render queue (TypeError: 'NoneType' object is not callable)"
        ]
        assert outcome.rendered
        assert not outcome.failed

    def test_a_status_that_cannot_be_read_leaves_the_status_empty(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        after_the_render(
            world.live,
            lambda target: monkeypatch.setattr(world.live.project, "GetRenderJobStatus", dead),
        )

        outcome = world.run()

        assert outcome.job is not None
        assert outcome.job["status"] == {}
        assert outcome.job["record"]["OutputFilename"] == "m.mov"


class TestFileChecks:
    def test_a_wrong_frame_count_fails_and_the_file_is_kept(self, world: RunWorld) -> None:
        world.probe.answer = replace(GOOD_FACTS, frames=779)

        outcome = world.run()

        assert outcome.rendered
        assert outcome.failed
        assert finding_codes(outcome, "fail") == ["master_length"]
        assert outcome.plan.target.read_bytes() == b"render"

    def test_a_master_without_pcm_sound_fails(self, world: RunWorld) -> None:
        world.probe.answer = replace(GOOD_FACTS, audio_codec="aac")

        outcome = world.run()

        assert finding_codes(outcome, "fail") == ["master_sound"]

    def test_a_master_without_a_sound_stream_is_named_as_that(self, world: RunWorld) -> None:
        world.probe.answer = ResolveError("m.mov has no audio stream")

        outcome = world.run()

        assert [(f.level, f.code) for f in outcome.findings] == [("fail", "master_no_sound")]
        assert outcome.findings[0].message == (
            "the master could not be read: m.mov has no audio stream"
        )
        assert outcome.facts is None
        assert outcome.plan.target.exists()

    def test_a_file_ffprobe_cannot_read_fails_with_its_reason(self, world: RunWorld) -> None:
        world.probe.answer = ResolveError("ffprobe failed (moov atom not found)")

        outcome = world.run()

        assert finding_messages(outcome, "master_unreadable") == [
            "the master could not be read: ffprobe failed (moov atom not found)"
        ]

    def test_a_probe_that_breaks_in_an_unforeseen_way_fails_the_file_not_the_tool(
        self, world: RunWorld
    ) -> None:
        world.probe.answer = RuntimeError("boom")

        outcome = world.run()

        assert finding_messages(outcome, "master_unreadable") == [
            "the master could not be read: unexpected RuntimeError: boom"
        ]

    def test_a_length_that_is_off_by_more_than_a_frame_fails(self, world: RunWorld) -> None:
        world.probe.answer = replace(GOOD_FACTS, duration=26.5)

        outcome = world.run()

        assert finding_codes(outcome, "fail") == ["master_duration"]

    def test_the_colour_tags_of_a_measured_output_space_are_judged(self, world: RunWorld) -> None:
        world.probe.answer = replace(
            GOOD_FACTS, colour=ColourTags("bt2020nc", "smpte2084", "bt2020", "")
        )

        assert finding_codes(world.run(), "fail") == ["master_colour"]

    def test_the_colour_tags_of_an_unmeasured_output_space_are_only_recorded(
        self, world: RunWorld
    ) -> None:
        world.live.project.settings["colorSpaceOutput"] = "Rec.2020"
        world.probe.answer = replace(
            GOOD_FACTS, colour=ColourTags("bt2020nc", "smpte2084", "bt2020", "")
        )

        outcome = world.run()

        assert finding_codes(outcome) == ["colour_not_judged"]
        assert not outcome.failed

    def test_hostile_words_from_ffprobe_cannot_break_a_finding(self, world: RunWorld) -> None:
        world.probe.answer = ResolveError("x\x1b[31m\nFAKE: ok" + " pad" * 100)

        message = world.run().findings[0].message

        assert not any(char in message for char in "\x1b\n")
        assert len(message) <= 240

    def test_a_file_that_goes_missing_after_the_render_is_a_finding(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = world.plan().target
        disappear_on_second_completion(monkeypatch, world.live, target, Path.unlink)

        outcome = world.run()

        assert outcome.rendered
        assert finding_messages(outcome, "master_missing") == [
            f"{str(target)!r} is missing or empty, though the render ended"
        ]
        assert finding_codes(outcome, "fail") == ["master_missing"]
        assert (outcome.size, outcome.facts, world.probe.paths) == (None, None, [])

    def test_a_link_at_the_target_is_followed_like_the_file_it_points_at(
        self, world: RunWorld, tmp_path: Path
    ) -> None:
        real = tmp_path / "real.bin"
        real.write_bytes(b"0123456789")

        def link(target: Path) -> None:
            assert target.parent == world.live.renders
            target.unlink()
            target.symlink_to(real)

        after_the_render(world.live, link)

        outcome = world.run()

        assert (outcome.size, world.probe.paths) == (10, [world.live.renders / "m.mov"])

    def test_a_file_replaced_by_a_folder_after_the_render_is_a_finding(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def replace_with_folder(target: Path) -> None:
            target.unlink()
            target.mkdir()

        disappear_on_second_completion(
            monkeypatch, world.live, world.plan().target, replace_with_folder
        )

        outcome = world.run()

        assert finding_codes(outcome) == ["master_missing"]
        assert outcome.size is None

    def test_a_file_emptied_after_the_render_is_a_finding_and_is_not_probed(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def empty(target: Path) -> None:
            fill(target, b"")

        disappear_on_second_completion(monkeypatch, world.live, world.plan().target, empty)

        outcome = world.run()

        assert finding_codes(outcome) == ["master_missing"]
        assert (outcome.size, world.probe.paths) == (0, [])

    def test_an_empty_file_that_resolve_wrote_is_reported_by_the_renderer(
        self, world: RunWorld
    ) -> None:
        after_the_render(world.live, lambda target: fill(target, b""))

        outcome = world.run()

        assert not outcome.rendered
        assert "is missing or empty" in finding_messages(outcome, "render_failed")[0]
        assert (outcome.size, world.probe.paths) == (0, [])


class FullDisk:
    """A file handle that takes the open and then fails on the write, like a disk with no room."""

    def __init__(self, handle: Any) -> None:  # noqa: ANN401
        self._handle = handle

    def __enter__(self) -> FullDisk:
        self._handle.__enter__()
        return self

    def __exit__(self, *exception: object) -> object:
        return self._handle.__exit__(*exception)

    def write(self, data: bytes) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")


def busy(self: Path, *args: object, **kwargs: object) -> None:
    raise OSError(errno.EBUSY, "Device or resource busy")


def fill_up_the_disk(monkeypatch: pytest.MonkeyPatch, target: Path) -> None:
    real_open = Path.open

    def opened(self: Path, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        handle = real_open(self, *args, **kwargs)
        return FullDisk(handle) if self == target else handle

    monkeypatch.setattr(Path, "open", opened)


class TestReportFile:
    DOCUMENT: ClassVar[dict[str, Any]] = {
        "name": "\u043a\u0430\u0434\u0440",
        "frames": 780,
        "nested": {"ok": True},
    }

    def test_the_report_is_readable_utf8_json_ending_in_a_newline(self, tmp_path: Path) -> None:
        target = tmp_path / "m.mov.render.json"

        write_report(target, self.DOCUMENT)

        text = target.read_text(encoding="utf-8")
        assert text.endswith("}\n")
        assert '"name": "\u043a\u0430\u0434\u0440"' in text
        assert text.splitlines()[1].startswith("  ")
        assert json.loads(text) == self.DOCUMENT

    def test_an_existing_report_is_never_overwritten(self, tmp_path: Path) -> None:
        target = tmp_path / "m.mov.render.json"
        target.write_text("old")

        with pytest.raises(ReportError, match="already exists and is never overwritten"):
            write_report(target, self.DOCUMENT)

        assert target.read_text() == "old"

    def test_a_link_is_refused_and_what_it_points_at_is_untouched(self, tmp_path: Path) -> None:
        kept = tmp_path / "kept.json"
        kept.write_text("kept")
        (tmp_path / "to_file.json").symlink_to(kept)
        (tmp_path / "dangling.json").symlink_to(tmp_path / "nowhere.json")

        for name in ("to_file.json", "dangling.json"):
            with pytest.raises(ReportError, match="already exists"):
                write_report(tmp_path / name, self.DOCUMENT)

        assert kept.read_text() == "kept"
        assert not (tmp_path / "nowhere.json").exists()

    @pytest.mark.parametrize(
        "document", [{"x": float("nan")}, {"x": float("inf")}, {"x": object()}, {1: {2, 3}}]
    )
    def test_a_document_json_cannot_hold_is_refused_before_a_file_exists(
        self, tmp_path: Path, document: dict[Any, Any]
    ) -> None:
        with pytest.raises(ReportError, match="the report cannot be written as JSON"):
            write_report(tmp_path / "r.json", document)

        assert list(tmp_path.iterdir()) == []

    def test_a_lone_surrogate_from_a_file_is_spelled_as_an_escape(self, tmp_path: Path) -> None:
        target = tmp_path / "r.json"

        write_report(target, {"codec": "x\ud800y"})

        assert json.loads(target.read_text(encoding="utf-8")) == {"codec": "x\ud800y"}

    def test_a_folder_that_is_gone_is_a_named_error_with_nothing_left(self, tmp_path: Path) -> None:
        with pytest.raises(ReportError, match=r"cannot write the report .*No such file"):
            write_report(tmp_path / "gone" / "r.json", self.DOCUMENT)

        assert list(tmp_path.iterdir()) == []

    def test_a_write_that_fails_halfway_leaves_no_half_report(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "r.json"
        fill_up_the_disk(monkeypatch, target)

        with pytest.raises(ReportError, match="No space left on device"):
            write_report(target, self.DOCUMENT)

        assert not target.exists()

    def test_a_file_this_call_did_not_make_is_never_removed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "r.json"
        target.write_text("somebody else's", encoding="utf-8")

        def denied(self: Path, *args: object, **kwargs: object) -> None:
            raise PermissionError(errno.EACCES, "Permission denied")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "open", denied)
            with pytest.raises(ReportError, match="Permission denied"):
                write_report(target, self.DOCUMENT)

        assert target.read_text(encoding="utf-8") == "somebody else's"

    def test_a_half_report_that_cannot_be_removed_is_logged(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        target = tmp_path / "r.json"
        fill_up_the_disk(monkeypatch, target)
        monkeypatch.setattr(Path, "unlink", busy)

        with caplog.at_level(logging.WARNING), pytest.raises(ReportError):
            write_report(target, self.DOCUMENT)

        assert "could not remove the half-written report" in caplog.text

    @pytest.mark.parametrize("path", ["r.json", Path("r.json"), None])
    def test_the_path_must_be_an_absolute_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="the report path must be an absolute Path"):
            write_report(path, self.DOCUMENT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("document", [["a"], "text", None])
    def test_the_report_must_be_a_mapping(self, tmp_path: Path, document: object) -> None:
        with pytest.raises(ValueError, match="the report must be a mapping"):
            write_report(tmp_path / "r.json", document)  # type: ignore[arg-type]

        assert list(tmp_path.iterdir()) == []


@pytest.fixture
def heard() -> SoundCalls:
    return SoundCalls()


@pytest.fixture
def listening(live: Live, heard: SoundCalls) -> RunWorld:
    return build_run_world(live, sound=heard)


class TestSoundOfTheRun:
    def test_the_probed_master_is_judged_for_sound_after_its_facts(
        self, listening: RunWorld, heard: SoundCalls
    ) -> None:
        heard.findings = [QcFinding("fail", "stereo_lost", "folded")]
        listening.probe.answer = replace(GOOD_FACTS, frames=779)

        outcome = listening.run()

        assert finding_codes(outcome) == ["master_length", "stereo_lost"]
        assert heard.heard == [(outcome.plan.target, outcome.facts)]

    @pytest.mark.parametrize(
        ("error", "says"),
        [
            (SoundReadError("ffmpeg gave no sound"), "ffmpeg gave no sound"),
            (RuntimeError("boom"), "unexpected RuntimeError: boom"),
        ],
    )
    def test_a_sound_check_that_breaks_is_a_warning_and_the_facts_stay(
        self, listening: RunWorld, heard: SoundCalls, error: Exception, says: str
    ) -> None:
        heard.error = error

        outcome = listening.run()

        assert finding_messages(outcome, "sound_unchecked") == [
            f"the sound check did not finish: {says}"
        ]
        assert (finding_codes(outcome), outcome.failed) == (["sound_unchecked"], False)
        assert outcome.facts == GOOD_FACTS

    def test_a_master_ffprobe_cannot_read_is_not_listened_to(
        self, listening: RunWorld, heard: SoundCalls
    ) -> None:
        listening.probe.answer = ResolveError("moov atom not found")

        assert finding_codes(listening.run()) == ["master_unreadable"]
        assert heard.heard == []

    def test_the_timeline_is_read_for_the_sound_before_it_renders(
        self, listening: RunWorld, heard: SoundCalls, live: Live
    ) -> None:
        jobs_then: list[int] = []
        read = heard.before

        def noting(timeline: Any) -> None:  # noqa: ANN401
            jobs_then.append(len(live.project.render_jobs))
            read(timeline)

        vars(heard)["before"] = noting

        listening.run()

        assert (heard.read, jobs_then) == (["cut"], [0])

    def test_a_master_gone_after_the_render_is_not_listened_to(
        self, listening: RunWorld, heard: SoundCalls, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = listening.plan().target
        disappear_on_second_completion(monkeypatch, listening.live, target, Path.unlink)

        assert finding_codes(listening.run()) == ["master_missing"]
        assert heard.heard == []


class TestCutsOfTheRun:
    def test_the_cuts_are_judged_after_the_sound_on_the_probed_master(
        self, live: Live, heard: SoundCalls
    ) -> None:
        heard.findings = [QcFinding("fail", "stereo_lost", "folded")]
        seen = SoundCalls(findings=[QcFinding("warn", "cut_black", "black")])
        world = build_run_world(live, sound=heard, cuts=seen)

        outcome = world.run()

        assert finding_codes(outcome) == ["stereo_lost", "cut_black"]
        assert seen.heard == [(outcome.plan.target, GOOD_FACTS)]

    def test_a_cut_check_that_breaks_is_a_warning_and_the_facts_stay(self, live: Live) -> None:
        world = build_run_world(live, cuts=SoundCalls(error=RuntimeError("boom")))

        outcome = world.run()

        assert finding_messages(outcome, "cuts_unchecked") == [
            "the cut check did not finish: unexpected RuntimeError: boom"
        ]
        assert (outcome.failed, outcome.facts) == (False, GOOD_FACTS)

    def test_a_master_ffprobe_cannot_read_is_not_judged_for_cuts(self, live: Live) -> None:
        seen = SoundCalls()
        world = build_run_world(live, cuts=seen)
        world.probe.answer = ResolveError("moov atom not found")

        assert finding_codes(world.run()) == ["master_unreadable"]
        assert seen.heard == []


def stem_file(seconds: float | None, channels: int = 2, kind: Kind = "audio") -> FileFacts:
    """A sound file of `seconds` that says nothing of its length when `seconds` is None."""
    facts = sound_facts(Path("stem.wav"), 1.0)
    assert facts.audio is not None
    stream = replace(facts.audio, channels=channels, duration_s=seconds)
    return replace(facts, kind=kind, duration_s=seconds, audio=stream)


def ok_stem(stem_id: str, **fields: object) -> Doc:
    return stem(stem_id, status="ok", file=f"{stem_id}.wav", **fields)


def windows_of(
    folder: Path, document: Doc, files: dict[str, FileFacts | Exception]
) -> tuple[StemWindows, ScriptedProber]:
    prober = ScriptedProber()
    prober.script = {folder / name: answer for name, answer in files.items()}
    return stem_windows(write_manifest(folder, document), prober), prober


TWO_SHOTS = [shot("s1", 1), shot("s2", 2)]
TARGET = LoudnessTarget(-14.0)


class TestStemWindows:
    def test_a_stem_starts_at_its_shot_plus_its_offset_and_keeps_its_channels(
        self, tmp_path: Path
    ) -> None:
        stems = [
            ok_stem("song", kind="music"),
            ok_stem("line", shot_id="s2", offset_s=0.5, duration_s=2),
        ]
        files: dict[str, FileFacts | Exception] = {
            "song.wav": stem_file(6.0),
            "line.wav": stem_file(3.0, channels=1),
        }

        found, _ = windows_of(tmp_path, manifest(TWO_SHOTS, stems), files)

        assert found == StemWindows(
            (
                SoundWindow("stem song", 0.0, 6.0, stereo=True),
                SoundWindow("stem line", 4.5, 6.5, stereo=False),
            ),
            (),
            (4.0,),
        )

    def test_a_stem_that_asks_more_than_its_file_holds_ends_with_the_file(
        self, tmp_path: Path
    ) -> None:
        document = manifest(TWO_SHOTS, [ok_stem("song", offset_s=1, duration_s=10)])

        found, _ = windows_of(tmp_path, document, {"song.wav": stem_file(6.0)})

        assert found.windows == (SoundWindow("stem song", 1.0, 7.0, stereo=True),)

    def test_a_lead_starts_the_window_that_much_earlier(self, tmp_path: Path) -> None:
        document = manifest(TWO_SHOTS, [ok_stem("line", shot_id="s2", lead_s=0.5, duration_s=2)])

        found, _ = windows_of(tmp_path, document, {"line.wav": stem_file(3.0)})

        assert found.windows == (SoundWindow("stem line", 3.5, 5.5, stereo=True),)

    def test_a_bed_of_scenes_has_a_window_for_each_run(self, tmp_path: Path) -> None:
        shots = [shot("s1", 1), shot("s2", 2, scene_id="sc2"), shot("s3", 3)]
        document = manifest(shots, [ok_stem("bed", bed_for=["sc1"], tail_s=0.5)])

        found, _ = windows_of(tmp_path, document, {"bed.wav": stem_file(20.0)})

        assert found.windows == (
            SoundWindow("stem bed", 0.0, 4.5, stereo=True),
            SoundWindow("stem bed", 8.0, 12.0, stereo=True),
        )

    def test_a_stem_of_an_insert_starts_where_the_insert_does(self, tmp_path: Path) -> None:
        shots = [*TWO_SHOTS, insert("i1", 3, over="s2", at_s=1.5)]
        document = manifest(shots, [ok_stem("hit", shot_id="i1", duration_s=1)])

        found, _ = windows_of(tmp_path, document, {"hit.wav": stem_file(2.0)})

        assert found.windows == (SoundWindow("stem hit", 5.5, 6.5, stereo=True),)

    def test_a_skipped_shot_takes_no_time_and_its_stems_have_no_window(
        self, tmp_path: Path
    ) -> None:
        shots = [missing_shot("s1", 1, fallback="skip"), shot("s2", 2)]
        stems = [ok_stem("gone", shot_id="s1"), ok_stem("kept", shot_id="s2", offset_s=1)]

        found, prober = windows_of(tmp_path, manifest(shots, stems), {"kept.wav": stem_file(2.0)})

        assert found.windows == (SoundWindow("stem kept", 1.0, 3.0, stereo=True),)
        assert prober.asked == [tmp_path / "kept.wav"]

    def test_stems_a_conform_leaves_out_have_no_window_and_no_note(self, tmp_path: Path) -> None:
        stems = [
            stem("planned"),
            ok_stem("spoken", shot_id="s1", lip_sync=True),
            ok_stem("stray", shot_id="nowhere"),
            ok_stem("picture"),
        ]
        files: dict[str, FileFacts | Exception] = {"picture.wav": stem_file(2.0, kind="video")}

        found, prober = windows_of(tmp_path, manifest(TWO_SHOTS, stems), files)

        assert found == StemWindows((), (), (4.0,))
        assert prober.asked == [tmp_path / "picture.wav"]

    def test_a_stem_without_a_usable_file_or_timing_is_noted(self, tmp_path: Path) -> None:
        stems = [ok_stem("lost"), ok_stem("vague"), ok_stem("late", offset_s=-1, duration_s=1)]
        files: dict[str, FileFacts | Exception] = {
            "lost.wav": ProbeError("'lost.wav' does not exist"),
            "vague.wav": stem_file(None),
            "late.wav": stem_file(2.0),
        }

        found, _ = windows_of(tmp_path, manifest(TWO_SHOTS, stems), files)

        assert found.windows == ()
        assert [note.message for note in found.notes] == [
            "stem lost: its file cannot be probed ('lost.wav' does not exist), "
            "so its window is not judged",
            "stem vague: its file does not say how long the sound is, so its window is not judged",
            "stem late: its timing makes no window (stem late: start_s must be a finite number, "
            "0 or more), so its window is not judged",
        ]
        assert {(note.level, note.code) for note in found.notes} == {("warn", "stem_not_judged")}

    def test_an_episode_moves_every_window_and_cut_past_its_intro(self, tmp_path: Path) -> None:
        stems = [
            ok_stem("song", kind="music"),
            ok_stem("line", shot_id="s2", offset_s=0.5, duration_s=2),
        ]
        document = manifest(TWO_SHOTS, stems)
        document["project"]["series"] = {  # type: ignore[index]
            "series_id": "harbour",
            "episode": 2,
            "intro": {"file": "intro.mov", "sha256": "1" * 64, "length_s": 2.5},
            "outro": {"file": "outro.mov", "sha256": "2" * 64, "length_s": 3.0},
        }
        files: dict[str, FileFacts | Exception] = {
            "song.wav": stem_file(6.0),
            "line.wav": stem_file(3.0, channels=1),
        }

        found, _ = windows_of(tmp_path, document, files)

        assert (found.windows, found.cuts) == (
            (
                SoundWindow("stem song", 2.5, 8.5, stereo=True),
                SoundWindow("stem line", 7.0, 9.0, stereo=False),
            ),
            (2.5, 6.5, 10.5),
        )

    def test_the_loudness_target_of_the_manifest_comes_with_the_windows(
        self, tmp_path: Path
    ) -> None:
        document = manifest(TWO_SHOTS, loudness_target={"integrated_lufs": -16})

        found, _ = windows_of(tmp_path, document, {})

        assert found.target == LoudnessTarget(-16.0)

    @pytest.mark.parametrize(
        ("content", "error", "says"),
        [
            ("[]", ValueError, "must hold a JSON object"),
            ('{"manifest_id": "m"}', ValueError, "lacks what the checks guarantee"),
            ("{", ResolveError, "is not valid JSON"),
        ],
    )
    def test_a_manifest_that_cannot_be_read_is_refused(
        self, tmp_path: Path, content: str, error: type[Exception], says: str
    ) -> None:
        with pytest.raises(error, match=says):
            stem_windows(write_manifest(tmp_path, content), ScriptedProber())


def judge_of(samples: Audio, windows: StemWindows | None) -> SoundCheck:
    return SoundCheck(MasterSound(HeldSound(samples), meter()), windows)


class TestSoundJudge:
    def test_without_a_manifest_the_whole_master_is_judged_and_the_stereo_is_not(self) -> None:
        silence = sound((SILENT, round(FACTS.duration * FACTS.sample_rate)))

        findings = judge_of(silence, None)(MASTER, FACTS)

        assert [(f.level, f.code) for f in findings] == [
            ("warn", "stereo_not_checked"),
            ("fail", "silent_window"),
        ]
        assert "the stereo check was not run because no manifest was given" in findings[0].message
        assert findings[1].message == (
            "the master is digital silence over the whole master (0.000-26.000 s)"
        )

    def test_with_a_manifest_its_notes_come_first_and_a_folded_stem_fails(self) -> None:
        note = QcFinding("warn", "stem_not_judged", "stem lost: ...")
        windows = StemWindows((SoundWindow("stem song", 0.0, 2.0, stereo=True),), (note,))

        findings = judge_of(sound((NARROW, 8)), windows)(MASTER, FACTS)

        assert [(f.level, f.code) for f in findings] == [
            ("warn", "stem_not_judged"),
            ("fail", "stereo_lost"),
        ]

    def test_a_floor_that_jumps_at_a_cut_of_the_manifest_is_a_warning(self) -> None:
        rate = 48000
        steps = np.concatenate([np.full((rate, 2), 0.004), np.full((rate, 2), 0.01)])
        steps[:, 1] *= -1
        windows = StemWindows((SoundWindow("stem song", 0.0, 2.0, stereo=True),), (), (1.0,))

        found = judge_of(steps, windows)(MASTER, replace(FACTS, sample_rate=rate, duration=2.0))

        assert [(f.level, f.code) for f in found] == [("warn", "sound_floor_jump")]
        assert found[0].message.startswith("the noise floor jumps +8.0 dB at the cut at 1.000 s")

    def test_the_manifests_target_judges_the_masters_loudness(self) -> None:
        windows = StemWindows((SoundWindow("stem song", 0.0, 2.0, stereo=True),), (), (), TARGET)
        check = SoundCheck(
            MasterSound(HeldSound(sound((WIDE, 8))), meter(integrated=-17.0)), windows
        )

        found = check(MASTER, FACTS)

        assert [(f.level, f.code) for f in found] == [("warn", "loudness_off_target")]

    def test_a_master_without_a_length_cannot_be_judged_without_a_manifest(self) -> None:
        with pytest.raises(SoundReadError, match="has no length"):
            judge_of(sound((WIDE, 4)), None)(MASTER, replace(FACTS, duration=0.0))

    @pytest.mark.parametrize(
        ("meter_of", "windows", "says"),
        [("meter", None, "a MasterSound"), (None, ("song",), "StemWindows or None")],
    )
    def test_a_judge_takes_only_a_meter_and_windows(
        self, meter_of: object, windows: object, says: str
    ) -> None:
        real = MasterSound(HeldSound(sound((WIDE, 4))), meter())
        with pytest.raises(ValueError, match=says):
            SoundCheck(meter_of or real, windows)  # type: ignore[arg-type]


@requires_ffmpeg
class TestRealFiles:
    def test_a_real_stereo_stem_folded_to_mono_in_the_master_fails(self, tmp_path: Path) -> None:
        stems, masters = tmp_path / "stems", tmp_path / "master"
        stems.mkdir()
        masters.mkdir()
        make_wav(stems, "0.3*sin(2*PI*440*t)|0.3*sin(2*PI*660*t)", seconds=2.0)
        folded = make_wav(masters, "0.3*sin(2*PI*440*t)|0.3*sin(2*PI*440*t)", seconds=2.0)
        song = stem("song", kind="music", status="ok", file="stems/sound.wav")
        document = write_manifest(tmp_path, manifest(TWO_SHOTS, [song]))

        findings = load_sound_check(document, None)(folded, replace(wav_facts(), duration=2.0))

        assert [(f.level, f.code) for f in findings] == [("fail", "stereo_lost")]
        assert "over stem song (0.000-2.000 s)" in findings[0].message

    def test_with_a_plan_the_floor_is_read_at_its_frames_not_at_the_planned_seconds(
        self, tmp_path: Path
    ) -> None:
        # The manifest plans the cut at 3.5 s; the plan's frames put it at 96 / 24 = 4.0 s, where
        # the master's floor steps up 8 dB. Read at 3.5 s, the step would be half in the after side.
        wave = "0.004*(1+1.5*gte(t\\,4))*sin(2*PI*440*t)"
        master = make_wav(tmp_path, f"{wave}|{wave}", seconds=8.0)
        timed = manifest([shot("s1", 1, planned_s=3.5), shot("s2", 2, planned_s=4.5)], [])
        plan = tmp_path / "plan.json"
        plan.write_text(make_plan().to_json(), encoding="utf-8")
        facts = replace(wav_facts(), duration=8.0)

        by_seconds = load_sound_check(write_manifest(tmp_path, timed), None)(master, facts)
        by_frames = load_sound_check(write_manifest(tmp_path, timed), plan)(master, facts)

        assert [f.code for f in by_seconds] == []
        assert [f.code for f in by_frames] == ["mix_unread", "sound_floor_jump"]
        assert "jumps +8.0 dB at the cut at 4.000 s" in by_frames[1].message


class TestManifestOption:
    def test_the_manifest_reaches_the_sound_check_and_the_master_is_heard(
        self, live: Live, heard: SoundCalls, tmp_path: Path
    ) -> None:
        asked: list[tuple[Path | None, Path | None]] = []

        def load(manifest_path: Path | None, plan: Path | None) -> SoundJudge:
            asked.append((manifest_path, plan))
            return heard

        cli = build_cli(live).with_sources(sound=load)
        given = tmp_path / "manifest.json"

        result = cli("run", *job_args(cli), "--manifest", str(given))

        assert (result.code, asked) == (0, [(given, None)])
        assert [path for path, _ in heard.heard] == [live.renders / "m.mov"]
        assert report_of(cli)["findings"] == []

    def test_a_sound_check_that_cannot_load_refuses_the_run_before_resolve_is_asked(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "numpy", None)
        cli = build_cli(live).with_sources(sound=load_sound)
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli))

        assert result.code == 2
        assert "numpy is not installed, but the master sound check of dvr-render run" in (
            result.err
        )
        assert (calls, live.project.render_jobs) == ([], {})

    def test_the_real_loader_judges_the_whole_master_without_a_manifest(self) -> None:
        assert isinstance(load_sound(None, None), SoundCheck)

    def test_the_conform_plan_reaches_the_sound_check(
        self, live: Live, heard: SoundCalls, tmp_path: Path
    ) -> None:
        asked: list[tuple[Path | None, Path | None]] = []

        def load(manifest_path: Path | None, plan: Path | None) -> SoundJudge:
            asked.append((manifest_path, plan))
            return heard

        cli = build_cli(live).with_sources(sound=load)
        given = tmp_path / "conform_plan.json"

        result = cli("run", *job_args(cli), "--plan", str(given))

        assert (result.code, asked, heard.read) == (0, [(None, given)], ["cut"])

    def test_the_conform_plan_and_the_no_grade_flag_reach_the_cut_check(
        self, live: Live, tmp_path: Path
    ) -> None:
        asked: list[tuple[Path, bool]] = []
        seen = SoundCalls()

        def load(plan: Path, no_grade: bool) -> PictureJudge:
            asked.append((plan, no_grade))
            return seen

        cli = build_cli(live).with_sources(cuts=load)
        given = tmp_path / "conform_plan.json"

        result = cli("run", *job_args(cli), "--plan", str(given), "--no-grade")

        assert (result.code, asked) == (0, [(given, True)])
        assert [path for path, _ in seen.heard] == [live.renders / "m.mov"]

    def test_without_a_plan_the_cuts_are_not_judged(self, live: Live) -> None:
        asked: list[tuple[Path, bool]] = []

        def load(plan: Path, no_grade: bool) -> PictureJudge:
            asked.append((plan, no_grade))
            return SoundCalls()

        cli = build_cli(live).with_sources(cuts=load)

        assert (cli("run", *job_args(cli)).code, asked) == (0, [])

    def test_no_grade_without_a_plan_refuses_the_run_before_resolve_is_asked(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli = build_cli(live)
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli), "--no-grade")

        assert result.code == 2
        assert "--no-grade needs --plan" in result.err
        assert (calls, live.project.render_jobs) == ([], {})

    def test_a_cut_check_without_numpy_refuses_the_run_before_resolve_is_asked(
        self, live: Live, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setitem(sys.modules, "numpy", None)
        cli = build_cli(live).with_sources(cuts=load_cuts)
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli), "--plan", str(tmp_path / "plan.json"))

        assert result.code == 2
        assert "numpy is not installed, but the cut check of dvr-render run --plan" in result.err
        assert (calls, live.project.render_jobs) == ([], {})

    def test_the_real_cut_check_judges_frames_then_colour(self, tmp_path: Path) -> None:
        written = tmp_path / "plan.json"
        written.write_text(make_plan().to_json(), encoding="utf-8")

        # A master at another rate is not read, so no ffmpeg is needed to see both checks run.
        found = load_cuts(written, no_grade=False)(MASTER, replace(GOOD_FACTS, fps=25.0))

        assert [finding.code for finding in found] == [
            "cut_not_judged",
            "cut_colour_not_judged",
            "cut_colour_not_judged",
        ]

    def test_a_conform_plan_that_cannot_be_read_refuses_the_run_before_resolve_is_asked(
        self, live: Live, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cli = build_cli(live).with_sources(sound=load_sound)
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli), "--plan", str(tmp_path / "gone.json"))

        assert result.code == 2
        assert "gone.json" in result.err
        assert (calls, live.project.render_jobs) == ([], {})


MIX_RATE = 48000
MIX_FACTS = replace(FACTS, sample_rate=MIX_RATE, duration=3.0)


def decoder_for(world: MixWorld) -> ArrayDecoder:
    """Every file of the world's plan as a steady sound, longer than any window it plays."""
    return ArrayDecoder(
        {
            Path(each.path).name: steady(0.1, 200_000, each.audio_channels or 2)
            for each in world.files.plan.media
            if each.has_audio
        }
    )


def as_rendered(world: MixWorld, decoder: ArrayDecoder) -> Audio:
    """The master of the timeline as it stands now, by the measured channel laws."""
    live = read_live_mix(as_api(world.timeline), world.files.plan)
    with summed(live.items, MIX_RATE, decoder) as mix:
        return mix.block(0, 3 * MIX_RATE)


def mix_check(world: MixWorld, master: Audio, decoder: ArrayDecoder) -> SoundCheck:
    meter_ = MasterSound(HeldSound(master), meter())
    return SoundCheck(meter_, None, ExpectedMix(world.files.plan, decoder))


@pytest.fixture
def mixed(tmp_path: Path) -> MixWorld:
    return MixWorld(tmp_path)


class TestExpectedMix:
    def test_a_master_that_plays_the_live_mix_adds_no_finding(self, mixed: MixWorld) -> None:
        decoder = decoder_for(mixed)
        check = mix_check(mixed, as_rendered(mixed, decoder), decoder)

        check.before(as_api(mixed.timeline))

        assert [each.code for each in check(MASTER, MIX_FACTS)] == ["stereo_not_checked"]

    def test_a_gain_changed_by_hand_before_the_render_is_expected_not_the_plans(
        self, mixed: MixWorld
    ) -> None:
        decoder = decoder_for(mixed)
        as_planned = as_rendered(mixed, decoder)
        mixed.sound(3).props["AudioVolume"] = 0.0
        mixed.sound(1, 0).fades = {"FadeIn": 6, "FadeOut": 6}
        as_edited = as_rendered(mixed, decoder)

        found = []
        for master in (as_edited, as_planned):
            check = mix_check(mixed, master, decoder)
            check.before(as_api(mixed.timeline))
            found.append([each.code for each in check(MASTER, MIX_FACTS)])

        assert found == [["stereo_not_checked"], ["stereo_not_checked", "mix_residual"]]

    def test_the_cuts_are_judged_from_the_same_read_as_the_residual(self, mixed: MixWorld) -> None:
        decoder = decoder_for(mixed)
        master = as_rendered(mixed, decoder)
        master[MIX_RATE * 3 // 2 :] *= 4
        windows = StemWindows((), (), (1.5,))
        check = SoundCheck(
            MasterSound(HeldSound(master), meter()), windows, ExpectedMix(mixed.files.plan, decoder)
        )
        check.before(as_api(mixed.timeline))

        codes = [each.code for each in check(MASTER, MIX_FACTS)]

        assert (codes[0], codes[-1]) == ("mix_residual", "sound_floor_jump")

    def test_the_residual_warns_with_its_untested_limit_and_never_fails(
        self, mixed: MixWorld
    ) -> None:
        decoder = decoder_for(mixed)
        check = mix_check(mixed, as_rendered(mixed, decoder) * 0.5, decoder)
        check.before(as_api(mixed.timeline))

        residual = [each for each in check(MASTER, MIX_FACTS) if each.code == "mix_residual"]

        assert [each.level for each in residual] == ["warn"]
        assert residual[0].message.startswith(
            "the master differs from the expected mix by -6.0 dB over the whole"
        )
        assert residual[0].message.endswith(f"({LIMIT_NOTE})")

    def test_without_a_reading_before_the_render_the_residual_is_not_judged(
        self, mixed: MixWorld
    ) -> None:
        decoder = decoder_for(mixed)
        check = mix_check(mixed, as_rendered(mixed, decoder_for(mixed)), decoder)

        found = check(MASTER, MIX_FACTS)

        assert [(each.code, each.message) for each in found][-1] == (
            "mix_unread",
            "the live mix was not read before the render, so the residual is not judged",
        )
        assert decoder.asked == []

    def test_a_reading_that_fails_is_named_and_the_master_is_still_judged(
        self, mixed: MixWorld
    ) -> None:
        decoder = decoder_for(mixed)
        check = mix_check(mixed, as_rendered(mixed, decoder), decoder)

        def gone() -> int:
            raise ResolveError("the timeline handle went stale")

        vars(mixed.timeline)["GetStartFrame"] = gone
        check.before(as_api(mixed.timeline))

        found = check(MASTER, MIX_FACTS)

        assert [each.code for each in found] == ["stereo_not_checked", "mix_unread"]
        assert found[-1].message == (
            "the live mix could not be read (the timeline handle went stale) before the "
            "render, so the residual is not judged"
        )

    def test_a_master_at_another_rate_is_not_compared(self, mixed: MixWorld) -> None:
        decoder = decoder_for(mixed)
        check = mix_check(mixed, as_rendered(mixed, decoder_for(mixed)), decoder)
        check.before(as_api(mixed.timeline))

        found = check(MASTER, replace(MIX_FACTS, sample_rate=44100))

        assert found[-1].message == (
            "the master is 44100 Hz and the plan's mix 48000 Hz, so the residual is not judged"
        )
        assert decoder.asked == []

    def test_an_item_left_out_of_the_expectation_is_named(self, mixed: MixWorld) -> None:
        decoder = decoder_for(mixed)
        mixed.sound(1, 0).props["AudioVolume"] = 13.0
        check = mix_check(mixed, as_rendered(mixed, decoder), decoder)
        check.before(as_api(mixed.timeline))

        found = [each for each in check(MASTER, MIX_FACTS) if each.code == "mix_not_modelled"]

        assert len(found) == 1
        assert found[0].message.startswith(
            "the expected mix leaves out A1@0:a (its volume reads +13.0 dB, above the measured "
            "+12 dB)"
        )

    def test_a_mix_check_takes_only_an_expected_mix_and_a_plan(self, mixed: MixWorld) -> None:
        real = MasterSound(HeldSound(sound((WIDE, 4))), meter())
        with pytest.raises(ValueError, match="the mix must be an ExpectedMix or None"):
            SoundCheck(real, None, "plan.json")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="the plan must be a ConformPlan"):
            ExpectedMix("plan.json", decoder_for(mixed))  # type: ignore[arg-type]
