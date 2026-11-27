"""Which file a shot uses, how it is told apart from the one promised, and what is recorded."""

from __future__ import annotations

import errno
from pathlib import Path

import pytest
from conform_docs import (
    NOW,
    RaisingHasher,
    Rig,
    clip_of,
    finding_of,
    reasons,
    segment_of,
    sound_of,
    with_sound,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import ConformPlanner, PlanOptions, PlanRefused
from dvrkit.conform_values import MediaFile
from dvrkit.probe import FfprobeUnavailableError, ProbeError
from dvrkit.probe_rules import ProbeRules
from manifest_docs import fake_sha256, manifest, shot


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestWhereTheFileIs:
    def test_a_relative_file_starts_at_the_media_root(self, rig: Rig) -> None:
        digest = rig.file("media/s1.mov", clip_of())
        document = manifest(
            [shot("s1", status="ok", file="s1.mov", sha256=digest)], media_root="media"
        )
        plan = rig.plan(document)
        assert [item.path for item in plan.media] == [str(rig.path("media/s1.mov"))]

    def test_a_relative_file_starts_at_the_folder_of_the_manifest_without_a_root(
        self, rig: Rig
    ) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1")]))
        assert [item.path for item in plan.media] == [str(rig.path("s1.mov"))]

    def test_an_absolute_file_is_used_as_it_is(self, rig: Rig) -> None:
        digest = rig.file("elsewhere/s1.mov", clip_of())
        absolute = str(rig.path("elsewhere/s1.mov"))
        document = manifest([shot("s1", status="ok", file=absolute, sha256=digest)], media_root="x")
        assert reasons(rig.plan(document)) == {"s1": None}

    def test_a_path_that_wanders_is_made_plain(self, rig: Rig) -> None:
        digest = rig.file("s1.mov", clip_of())
        document = manifest([shot("s1", status="ok", file="deep/../s1.mov", sha256=digest)])
        plan = rig.plan(document)
        assert [item.path for item in plan.media] == [str(rig.path("s1.mov"))]


class TestFileDoesNotMatch:
    def test_a_changed_file_is_a_gap_and_does_not_fail_the_run(self, rig: Rig) -> None:
        shots = [rig.ok_shot("s1", 1, sha256=fake_sha256("b")), rig.ok_shot("s2", 2)]
        plan = rig.plan(manifest(shots))
        assert reasons(plan) == {"s1": "hash_changed", "s2": None}
        message = finding_of(plan, "hash_changed").message
        assert "'s1.mov' has sha256" in message
        assert f"not the sha256 {'b' * 12} that was promised" in message
        assert not plan.blocked

    def test_a_file_that_is_not_there_is_unreadable(self, rig: Rig) -> None:
        ghost = shot("s1", status="ok", file="ghost.mov", sha256=fake_sha256("a"))
        plan = rig.plan(manifest([ghost]))
        assert reasons(plan) == {"s1": "file_unreadable"}
        assert "'ghost.mov' does not exist" in finding_of(plan, "file_unreadable").message

    def test_a_folder_is_not_a_media_file(self, rig: Rig) -> None:
        rig.path("s1.mov").mkdir()
        folder = shot("s1", status="ok", file="s1.mov", sha256=fake_sha256("a"))
        plan = rig.plan(manifest([folder]))
        assert reasons(plan) == {"s1": "file_unreadable"}
        assert "is a folder, not a media file" in finding_of(plan, "file_unreadable").message

    def test_a_file_the_prober_cannot_read_is_unreadable_with_the_probes_words(
        self, rig: Rig
    ) -> None:
        broken = ProbeError("ffprobe could not read 's1.mov': invalid data found")
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=broken)]))
        assert reasons(plan) == {"s1": "file_unreadable"}
        assert "invalid data found" in finding_of(plan, "file_unreadable").message

    def test_a_file_the_hasher_cannot_read_is_unreadable(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("s1")])
        denied = RaisingHasher(PermissionError(errno.EACCES, "Permission denied"))
        planner = ConformPlanner(rig.prober, denied, lambda: NOW, ProbeRules())
        plan = planner.plan(rig.write_manifest(document), PlanOptions())
        assert reasons(plan) == {"s1": "file_unreadable"}
        assert "cannot be read (Permission denied)" in finding_of(plan, "file_unreadable").message

    def test_a_missing_ffprobe_ends_the_run_and_does_not_make_every_shot_a_gap(
        self, rig: Rig
    ) -> None:
        unavailable = FfprobeUnavailableError("ffprobe could not be started; install FFmpeg")
        document = manifest([rig.ok_shot("s1", clip=unavailable)])
        with pytest.raises(PlanRefused, match="install FFmpeg"):
            rig.plan(document)

    def test_a_probed_file_is_not_probed_when_its_hash_already_differs(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("s1", sha256=fake_sha256("b"))])
        rig.plan(document)
        assert rig.prober.asked == []


class TestFilesAreReadOnce:
    @staticmethod
    def two_ranges(rig: Rig) -> ConformPlan:
        first = rig.ok_shot("f1", 1, frames=240, origin="footage", planned_s=2, in_s=0, out_s=2)
        second = shot(
            "f2",
            2,
            origin="footage",
            status="ok",
            planned_s=2,
            in_s=2,
            out_s=4,
            file=first["file"],
            sha256=first["sha256"],
        )
        return rig.plan(manifest([first, second]))

    def test_a_file_that_two_shots_use_is_hashed_and_probed_once(self, rig: Rig) -> None:
        plan = self.two_ranges(rig)
        assert reasons(plan) == {"f1": None, "f2": None}
        assert rig.hasher.asked == [rig.path("f1.mov")]
        assert rig.prober.asked == [rig.path("f1.mov")]

    def test_each_shot_still_gets_its_own_range_and_record(self, rig: Rig) -> None:
        plan = self.two_ranges(rig)
        assert [(s.source_in, s.source_out) for s in plan.segments] == [(0, 48), (48, 96)]
        assert [item.key for item in plan.media] == ["shot:f1", "shot:f2"]

    def test_a_file_that_failed_once_fails_the_same_way_for_the_next_shot(self, rig: Rig) -> None:
        first = rig.ok_shot("f1", 1, clip=ProbeError("broken"), origin="footage", in_s=0, out_s=2)
        second = shot(
            "f2",
            2,
            origin="footage",
            status="ok",
            in_s=2,
            out_s=4,
            file=first["file"],
            sha256=first["sha256"],
        )
        plan = rig.plan(manifest([first, second]))
        assert reasons(plan) == {"f1": "file_unreadable", "f2": "file_unreadable"}
        assert rig.prober.asked == [rig.path("f1.mov")]


class TestRecordedInputs:
    def test_a_placed_shot_records_its_file_as_it_was_probed(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        plan = rig.plan(manifest([entry]))
        assert plan.media == (
            MediaFile(
                key="shot:s1",
                path=str(rig.path("s1.mov")),
                sha256=str(entry["sha256"]),
                bytes=1000,
                kind="video",
                frames=97,
                fps="24/1",
                width=1080,
                height=1920,
                has_audio=True,
                audio_codec="pcm_s24le",
                audio_rate=48000,
                audio_channels=2,
            ),
        )

    def test_a_silent_clip_records_no_sound(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=clip_of(sound=False))]))
        item = plan.media[0]
        assert (item.has_audio, item.audio_codec, item.audio_rate, item.audio_channels) == (
            False,
            None,
            None,
            None,
        )

    @pytest.mark.parametrize("channels", [1, 2, None])
    def test_a_clip_and_a_stem_record_the_channels_of_their_sound(
        self, rig: Rig, channels: int | None
    ) -> None:
        clip = with_sound(clip_of(), channels=channels)
        bed = rig.ok_stem("bed", kind="music", clip=with_sound(sound_of(), channels=channels))
        plan = rig.plan(manifest([rig.ok_shot("s1", clip=clip)], stems=[bed]))
        assert [item.audio_channels for item in plan.media] == [channels, channels]

    def test_a_gap_records_no_file(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", frames=98)]))
        assert segment_of(plan, "s1").kind == "gap"
        assert plan.media == ()

    def test_the_manifest_is_recorded_by_path_hash_and_id(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("s1")])
        path = rig.write_manifest(document)
        plan = rig.planner.plan(path, PlanOptions())
        assert plan.manifest.path == str(path)
        assert plan.manifest.manifest_id == "demo"
        assert plan.manifest.sha256 == rig.hasher(path)
        assert plan.prepared is None

    def test_the_manifest_path_is_recorded_absolute(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document = manifest([rig.ok_shot("s1")])
        rig.write_manifest(document)
        monkeypatch.chdir(rig.folder)
        plan = rig.planner.plan(Path("manifest.json"), PlanOptions())
        assert plan.manifest.path == str(rig.path("manifest.json"))
