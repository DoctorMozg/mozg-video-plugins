"""A whole dvr-prepare run on real tiny clips: real ffprobe, ffmpeg and hashes, no fakes."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from dvrkit.conform_inputs import read_report
from dvrkit.prepare_apply import Applier
from dvrkit.prepare_ffmpeg import FfmpegConverter
from dvrkit.prepare_io import Sha256Hasher
from dvrkit.prepare_model import Plan
from dvrkit.prepare_plan import Planner, PlanSettings, blockers
from dvrkit.prepare_report import PrepareReport, ReportItem
from dvrkit.prepare_select import select_folder
from dvrkit.probe import MediaProber
from dvrkit.testmedia_kinds import Scale, kind_named, plan_clip
from media_files import requires_ffmpeg
from prepare_docs import as_json
from prepare_media import (
    DRIFT_FRAMES,
    FRAMES,
    SAMPLES,
    decoded_sound,
    drifted_clip,
    held_tail_clip,
    late_last_clip,
    pcm_clip,
    probe,
    provider_clip,
    silent_clip,
    stem_file,
    webm_clip,
)
from testmedia_docs import render_clip, requires_render

pytestmark = requires_ffmpeg

BYTES_PER_SAMPLE = 3
# One frame at 24 fps is 2000 samples at 48 kHz.
SAMPLES_PER_FRAME = 2000
SOURCE_FRAMES = 49


@dataclass(frozen=True)
class Ran:
    """One whole run: the folders, what the sources held before and the report it left."""

    source: Path
    out: Path
    before: dict[str, str]
    report: PrepareReport

    def item(self, key: str) -> ReportItem:
        return next(each for each in self.report.items if each.key == key)


def hashes(folder: Path) -> dict[str, str]:
    return {
        each.name: hashlib.sha256(each.read_bytes()).hexdigest()
        for each in sorted(folder.iterdir())
    }


def planner() -> Planner:
    return Planner(MediaProber(), Sha256Hasher())


def applier() -> Applier:
    return Applier(MediaProber(), Sha256Hasher(), FfmpegConverter())


def make_plan(source: Path, out: Path) -> Plan:
    return planner().plan(select_folder(source), PlanSettings(out))


def lengths_of(path: Path) -> tuple[int, int]:
    """The frames of the picture and the samples of the sound in a made file."""
    video = probe(path).video
    assert video is not None
    assert video.frames is not None
    return video.frames, len(decoded_sound(path)) // (2 * BYTES_PER_SAMPLE)


def prepared_codes(found: ReportItem) -> list[str]:
    return [each.code for each in found.findings if each.code.startswith("prepared_")]


def drift_kind_clip(folder: Path, seconds: float) -> Path:
    """The drifting clip of dvr-testmedia, rendered by the recipe of its kind at 128x72."""
    kind = replace(kind_named("drift"), small_size=(128, 72))
    return render_clip(plan_clip(kind, Scale.SMALL, seconds), folder / "s03.mp4")


@pytest.fixture(scope="module")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Ran:
    root = tmp_path_factory.mktemp("whole run")
    source = root / "кадры 1 é"
    source.mkdir()
    provider_clip(source, "s1.mp4")
    pcm_clip(source, "s2.mov")
    silent_clip(source, "s3.mp4")
    drifted_clip(source, "s4.mp4")
    webm_clip(source, "s5.webm")
    stem_file(source, "v1.m4a")
    (source / "notes.txt").write_text("not media", encoding="utf-8")
    out = root / "кадры 2 é"
    before = hashes(source)
    report = applier().apply(make_plan(source, out))
    return Ran(source, out, before, report)


class TestTheWholeRun:
    def test_each_file_ends_as_its_kind_of_problem_asks(self, ran: Ran) -> None:
        assert {each.key: each.status for each in ran.report.items} == {
            "s1": "prepared",
            "s2": "unchanged",
            "s3": "prepared",
            "s4": "prepared",
            "s5": "refused",
            "v1": "prepared",
        }
        assert [each.key for each in ran.report.skipped] == ["notes.txt"]
        assert ran.report.ok is False

    def test_the_originals_are_not_touched(self, ran: Ran) -> None:
        assert hashes(ran.source) == ran.before

    def test_the_target_folder_holds_the_prepared_files_and_the_report_and_nothing_else(
        self, ran: Ran
    ) -> None:
        assert sorted(each.name for each in ran.out.iterdir()) == [
            "prepare_report.json",
            "s1.mov",
            "s3.mov",
            "s4.mov",
            "v1.wav",
        ]

    @pytest.mark.parametrize("key", ["s1", "s3", "s4", "v1"])
    def test_the_hash_in_the_report_is_the_hash_of_the_file_on_disk(
        self, ran: Ran, key: str
    ) -> None:
        found = ran.item(key)

        assert found.prepared is not None
        assert found.prepared_sha256 == hashes(found.prepared.parent)[found.prepared.name]

    def test_a_sound_that_was_not_pcm_at_the_rate_is_pcm_at_the_rate_now(self, ran: Ran) -> None:
        after = probe(ran.out / "s1.mov")

        assert after.audio is not None
        assert (after.audio.codec, after.audio.sample_rate, after.audio.channels) == (
            "pcm_s24le",
            48000,
            2,
        )
        assert len(decoded_sound(ran.out / "s1.mov")) == SAMPLES * 2 * BYTES_PER_SAMPLE

    def test_the_picture_of_a_copy_keeps_every_frame(self, ran: Ran) -> None:
        found = ran.item("s1")

        assert found.facts_before is not None
        assert found.facts_after is not None
        assert found.facts_before["video"]["frames"] == FRAMES  # type: ignore[index]
        assert found.facts_after["video"]["frames"] == FRAMES  # type: ignore[index]

    def test_a_clip_without_sound_got_silence_as_long_as_its_picture(self, ran: Ran) -> None:
        after = probe(ran.out / "s3.mov")

        assert after.audio is not None
        assert len(decoded_sound(ran.out / "s3.mov")) == SAMPLES * 2 * BYTES_PER_SAMPLE
        assert not any(decoded_sound(ran.out / "s3.mov"))

    def test_a_drifting_clip_became_a_constant_rate_one_and_the_report_counts_both(
        self, ran: Ran
    ) -> None:
        found = ran.item("s4")

        assert found.facts_before is not None
        assert found.facts_after is not None
        assert found.facts_before["video"]["frames"] == DRIFT_FRAMES  # type: ignore[index]
        assert found.facts_after["video"]["frames"] == DRIFT_FRAMES + 1  # type: ignore[index]
        assert found.facts_after["video"]["codec"] == "prores"  # type: ignore[index]
        assert found.facts_after["video"]["r_frame_rate"]["text"] == "24/1"  # type: ignore[index]

    def test_a_sound_file_became_a_wav(self, ran: Ran) -> None:
        after = probe(ran.out / "v1.wav")

        assert after.kind == "audio"
        assert after.audio is not None
        assert (after.audio.codec, after.audio.sample_rate) == ("pcm_s24le", 48000)

    def test_a_clip_that_needs_nothing_is_listed_with_its_own_file(self, ran: Ran) -> None:
        found = ran.item("s2")

        assert (found.prepared, found.prepared_sha256) == (
            ran.source / "s2.mov",
            ran.before["s2.mov"],
        )

    def test_a_picture_a_mov_cannot_hold_is_refused_naming_the_codec(self, ran: Ran) -> None:
        found = ran.item("s5")

        assert found.prepared is None
        assert found.reason is not None
        assert "'vp9'" in found.reason

    def test_the_report_on_disk_is_the_one_returned_and_dvr_conform_reads_it(
        self, ran: Ran
    ) -> None:
        path = ran.out / "prepare_report.json"

        assert json.loads(path.read_text(encoding="utf-8")) == as_json(ran.report)
        read = read_report(path)
        assert read.items[("file", "s1")].target == (
            ran.out / "s1.mov",
            ran.item("s1").prepared_sha256,
        )
        assert read.items[("file", "s5")].target is None


class TestAClipWhoseLastFrameIsHeld:
    def test_it_is_prepared_and_warned_about_as_ffprobe_leaves_the_held_frame_out(
        self, tmp_path: Path
    ) -> None:
        source = tmp_path / "in"
        source.mkdir()
        held_tail_clip(source)

        report = applier().apply(make_plan(source, tmp_path / "out"))

        found = report.items[0]
        assert found.status == "prepared"
        assert prepared_codes(found) == ["prepared_frames", "prepared_sound_fit"]
        assert {each.level for each in found.findings if each.code.startswith("prepared_")} == {
            "warn"
        }
        assert report.ok


class TestSoundOfAReTimedPicture:
    @pytest.mark.parametrize(
        ("extra_ticks", "frames"),
        [(124, 49), (255, 49), (256, 50), (300, 50), (512, 50), (768, 51)],
    )
    def test_a_longer_last_packet_gives_the_frames_the_rounding_says_and_a_sound_of_them(
        self, tmp_path: Path, extra_ticks: int, frames: int
    ) -> None:
        source = tmp_path / "in"
        source.mkdir()
        late_last_clip(source, "s03.mp4", SOURCE_FRAMES, extra_ticks)

        report = applier().apply(make_plan(source, tmp_path / "out"))

        found = report.items[0]
        assert (found.status, prepared_codes(found)) == ("prepared", [])
        assert lengths_of(tmp_path / "out" / "s03.mov") == (frames, frames * SAMPLES_PER_FRAME)

    # At 3 s the MOV header of the sound states two samples fewer than its sample table holds.
    @requires_render
    @pytest.mark.parametrize("seconds", [0.5, 1.0, 1.5, 2.0, 2.5, 3.0])
    def test_the_drift_kind_of_testmedia_gets_sound_as_long_as_its_picture_to_the_sample(
        self, tmp_path: Path, seconds: float
    ) -> None:
        source = tmp_path / "in"
        source.mkdir()
        drift_kind_clip(source, seconds)

        report = applier().apply(make_plan(source, tmp_path / "out"))

        frames, samples = lengths_of(tmp_path / "out" / "s03.mov")
        assert (report.items[0].status, prepared_codes(report.items[0])) == ("prepared", [])
        assert samples == frames * SAMPLES_PER_FRAME


class TestARunIntoTheSameFolderAgain:
    def test_every_name_in_use_stops_the_plan_and_nothing_is_replaced(self, ran: Ran) -> None:
        before = hashes(ran.out)

        plan = make_plan(ran.source, ran.out)

        assert plan.startable is False
        assert {each.problem for each in plan.conflicts} == {"target_exists", "report_exists"}
        assert len(blockers(plan)) == 5
        assert hashes(ran.out) == before

    def test_a_new_folder_gets_the_same_result(self, ran: Ran, tmp_path: Path) -> None:
        report = applier().apply(make_plan(ran.source, tmp_path / "again"))

        assert [(each.key, each.status) for each in report.items] == [
            (each.key, each.status) for each in ran.report.items
        ]
