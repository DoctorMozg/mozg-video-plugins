"""What a delivery refuses before it encodes, and how it reports a program that fails."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from deliver_docs import (
    MASTER_FACTS,
    MASTER_LOUDNESS,
    NO_SUMMARY,
    PICTURE,
    SPEC,
    SPELLINGS_OF_30,
    DeliveryRig,
    FakeFfmpeg,
    Targets,
    changed,
    exactly,
    folder_names,
    missing_folder,
    overwrite_refusal,
    with_streams,
)
from dvrkit.commands import CommandError
from dvrkit.deliver import DeliveryError, MediaFacts
from dvrkit.deliver_run import Deliverer
from dvrkit.errors import ResolveError

WRONG_SHAPES = [
    ({"width": 540, "height": 960}, "master is 540x960 at 30.00 fps, expected 1080x1920 at 30"),
    ({"width": 1920, "height": 1080}, "master is 1920x1080 at 30.00 fps, expected 1080x1920 at 30"),
    ({"width": 1081}, "master is 1081x1920 at 30.00 fps, expected 1080x1920 at 30"),
    ({"height": 1919}, "master is 1080x1919 at 30.00 fps, expected 1080x1920 at 30"),
    ({"fps": 25.0}, "master is 1080x1920 at 25.00 fps, expected 1080x1920 at 30"),
    ({"fps": 29.97}, "master is 1080x1920 at 29.97 fps, expected 1080x1920 at 30"),
]
OTHER_SOUNDS = [
    ({"channels": 1}, "48000 Hz with 1 channels"),
    ({"channels": 6}, "48000 Hz with 6 channels"),
    ({"sample_rate": 44100}, "44100 Hz with 2 channels"),
    ({"sample_rate": 96000, "channels": 1}, "96000 Hz with 1 channels"),
]


def same_file(path: Path) -> str:
    return f"the video and its cover must be different files, got {path} for both"


def shape_refusal(found: str) -> str:
    return f"{found}: check the timeline and render settings in Resolve"


def sound_refusal(found: str) -> str:
    wanted = "expected 48000 Hz with 2: check the audio render settings in Resolve"
    return f"master sound is {found}, {wanted}"


class TestRefusals(DeliveryRig):
    def test_a_missing_master_is_reported_by_name(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, tmp_path: Path, targets: Targets
    ) -> None:
        gone = tmp_path / "gone.mov"

        with pytest.raises(DeliveryError, match=exactly(f"master not found: {gone}")):
            deliverer.deliver(gone, targets.out, targets.cover)

        assert ffmpeg.calls == []

    def test_a_folder_is_not_a_master(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, tmp_path: Path, targets: Targets
    ) -> None:
        with pytest.raises(DeliveryError, match=exactly(f"master not found: {tmp_path}")):
            deliverer.deliver(tmp_path, targets.out, targets.cover)

        assert ffmpeg.calls == []

    def test_an_existing_output_is_never_overwritten(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        targets.out.write_bytes(b"keep me")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.out))):
            deliverer.deliver(master, targets.out, targets.cover)

        assert targets.out.read_bytes() == b"keep me"
        assert not targets.cover.exists()
        assert ffmpeg.kinds() == ["probe"]

    def test_an_existing_cover_is_never_overwritten(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        targets.cover.write_bytes(b"keep me")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.cover))):
            deliverer.deliver(master, targets.out, targets.cover)

        assert targets.cover.read_bytes() == b"keep me"
        assert not targets.out.exists()
        assert ffmpeg.kinds() == ["probe"]

    def test_the_video_is_named_first_when_both_targets_are_taken(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        targets.out.write_bytes(b"keep me")
        targets.cover.write_bytes(b"keep me")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.out))):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_a_folder_in_the_way_is_not_overwritten_either(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        targets.out.mkdir()

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.out))):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_a_dangling_link_is_taken_for_an_existing_file(
        self, deliverer: Deliverer, master: Path, targets: Targets, tmp_path: Path
    ) -> None:
        targets.cover.symlink_to(tmp_path / "nowhere.png")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.cover))):
            deliverer.deliver(master, targets.out, targets.cover)

        assert not (tmp_path / "nowhere.png").exists()

    @pytest.mark.parametrize(("which", "name"), [("out", "out.mp4"), ("cover", "cover.png")])
    def test_a_missing_folder_is_reported_before_anything_is_encoded(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        tmp_path: Path,
        which: str,
        name: str,
    ) -> None:
        broken = tmp_path / "gone" / name
        paths = targets._replace(**{which: broken})

        with pytest.raises(DeliveryError, match=exactly(missing_folder(broken))):
            deliverer.deliver(master, *paths)

        assert ffmpeg.kinds() == ["probe"]

    def test_a_file_where_the_folder_should_be_is_no_folder(
        self, deliverer: Deliverer, master: Path, tmp_path: Path, targets: Targets
    ) -> None:
        (tmp_path / "file").write_bytes(b"x")
        out = tmp_path / "file" / "out.mp4"

        with pytest.raises(DeliveryError, match=exactly(missing_folder(out))):
            deliverer.deliver(master, out, targets.cover)

    def test_the_video_and_its_cover_cannot_be_one_file(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        with pytest.raises(ValueError, match=exactly(same_file(targets.out))):
            deliverer.deliver(master, targets.out, targets.out)

        assert ffmpeg.calls == []

    @pytest.mark.parametrize("odd_one", ["out", "cover"])
    def test_two_spellings_of_one_file_are_still_one_file(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, tmp_path: Path, odd_one: str
    ) -> None:
        plain, odd = tmp_path / "a.mp4", tmp_path / "side" / ".." / "a.mp4"
        paths = Targets(plain, plain)._replace(**{odd_one: odd})

        with pytest.raises(ValueError, match=exactly(same_file(paths.out))):
            deliverer.deliver(master, *paths)

        assert ffmpeg.calls == []

    @pytest.mark.parametrize(("changes", "message"), WRONG_SHAPES)
    def test_a_master_of_the_wrong_shape_is_rejected_before_encoding(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        make_master: Callable[..., Path],
        targets: Targets,
        changes: dict[str, object],
        message: str,
    ) -> None:
        with pytest.raises(DeliveryError, match=exactly(shape_refusal(message))):
            deliverer.deliver(make_master(**changes), targets.out, targets.cover)

        assert ffmpeg.kinds() == ["probe"]
        assert folder_names(targets.out.parent) == ["master.mov"]

    @pytest.mark.parametrize("spec_fps", SPELLINGS_OF_30)
    def test_the_wanted_rate_reads_the_same_whichever_way_the_spec_spells_it(
        self,
        ffmpeg: FakeFfmpeg,
        make_master: Callable[..., Path],
        targets: Targets,
        spec_fps: float,
    ) -> None:
        deliverer = Deliverer(replace(SPEC, fps=spec_fps), run=ffmpeg)
        message = shape_refusal("master is 1080x1920 at 25.00 fps, expected 1080x1920 at 30")

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.deliver(make_master(fps=25.0), targets.out, targets.cover)

    @pytest.mark.parametrize("fps", [30.005, 29.995])
    def test_a_frame_rate_a_hair_off_is_accepted(
        self, deliverer: Deliverer, make_master: Callable[..., Path], targets: Targets, fps: float
    ) -> None:
        assert deliverer.deliver(make_master(fps=fps), targets.out, targets.cover).problems == []

    @pytest.mark.parametrize(("changes", "found"), OTHER_SOUNDS)
    def test_a_master_with_other_sound_is_rejected_before_encoding(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        make_master: Callable[..., Path],
        targets: Targets,
        changes: dict[str, object],
        found: str,
    ) -> None:
        with pytest.raises(DeliveryError, match=exactly(sound_refusal(found))):
            deliverer.deliver(make_master(**changes), targets.out, targets.cover)

        assert ffmpeg.kinds() == ["probe"]

    def test_the_shape_is_asked_of_the_spec_and_not_of_the_preset(
        self, ffmpeg: FakeFfmpeg, make_master: Callable[..., Path], targets: Targets
    ) -> None:
        spec = replace(SPEC, width=640, height=360, fps=25, sample_rate=44100, channels=1)
        small = make_master(width=640, height=360, fps=25.0, sample_rate=44100, channels=1)

        report = Deliverer(spec, run=ffmpeg).deliver(small, targets.out, targets.cover)

        assert report.problems == []
        with pytest.raises(DeliveryError, match="expected 640x360 at 25"):
            Deliverer(spec, run=ffmpeg).deliver(
                make_master(name="big.mov"),
                targets.out.with_name("b.mp4"),
                targets.cover.with_name("b.png"),
            )

    def test_a_master_without_sound_is_rejected_by_name(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.raw_probes[master] = json.dumps(with_streams([PICTURE])).encode()

        with pytest.raises(DeliveryError, match=r"^master\.mov has no audio stream$"):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_probe_output_that_is_not_json_is_a_delivery_error(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.raw_probes[master] = b"ffprobe says hello"

        with pytest.raises(DeliveryError, match=r"did not print JSON for master\.mov"):
            deliverer.deliver(master, targets.out, targets.cover)


class TestRefusalsOnKnownFacts(DeliveryRig):
    @pytest.mark.parametrize(("changes", "message"), WRONG_SHAPES)
    def test_facts_of_the_wrong_shape_are_refused_the_way_a_probed_master_is(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        changes: dict[str, object],
        message: str,
    ) -> None:
        facts = changed(MASTER_FACTS, **changes)

        with pytest.raises(DeliveryError, match=exactly(shape_refusal(message))):
            deliverer.deliver(master, targets.out, targets.cover, facts=facts)

        assert ffmpeg.calls == []

    @pytest.mark.parametrize(("changes", "found"), OTHER_SOUNDS)
    def test_facts_with_other_sound_are_refused_the_way_a_probed_master_is(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        changes: dict[str, object],
        found: str,
    ) -> None:
        facts = changed(MASTER_FACTS, **changes)

        with pytest.raises(DeliveryError, match=exactly(sound_refusal(found))):
            deliverer.deliver(master, targets.out, targets.cover, facts=facts)

        assert ffmpeg.calls == []

    def test_a_master_that_is_gone_is_refused_whatever_its_facts_say(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, tmp_path: Path, targets: Targets
    ) -> None:
        gone = tmp_path / "gone.mov"

        with pytest.raises(DeliveryError, match=exactly(f"master not found: {gone}")):
            deliverer.deliver(gone, targets.out, targets.cover, facts=MASTER_FACTS)

        assert ffmpeg.calls == []

    def test_the_cover_time_is_judged_against_the_length_in_the_facts(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        shorter = changed(MASTER_FACTS, duration=0.5)
        message = f"cover time {SPEC.cover_at} s is outside the master's 0.50 s"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.deliver(master, targets.out, targets.cover, facts=shorter)

        assert ffmpeg.calls == []

    @pytest.mark.parametrize(
        "facts", ["1080x1920", 5, 1.5, {"width": 1080}, [MASTER_FACTS], MASTER_LOUDNESS]
    )
    def test_facts_that_are_no_media_facts_are_refused_before_anything_runs(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        facts: object,
    ) -> None:
        with pytest.raises(ValueError, match=exactly(f"facts must be MediaFacts, got {facts!r}")):
            deliverer.deliver(master, targets.out, targets.cover, facts=cast("MediaFacts", facts))

        assert ffmpeg.calls == []
        assert folder_names(targets.out.parent) == ["master.mov"]


class TestToolFailures(DeliveryRig):
    @pytest.mark.parametrize(
        ("kind", "program", "left"),
        [
            ("probe", "ffprobe", []),
            ("measure", "ffmpeg", []),
            ("encode", "ffmpeg", ["out_cover.png"]),
            ("cover", "ffmpeg", []),
        ],
    )
    def test_a_program_that_fails_is_named_and_leaves_only_what_was_finished(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        kind: str,
        program: str,
        left: list[str],
    ) -> None:
        ffmpeg.failures[kind] = subprocess.CalledProcessError(1, [program], stderr=b"broke\n")

        with pytest.raises(CommandError, match=rf"{program} failed \(broke\)") as caught:
            deliverer.deliver(master, targets.out, targets.cover)

        assert (caught.value.program, caught.value.ran) == (program, True)
        assert folder_names(targets.out.parent) == sorted(["master.mov", *left])

    @pytest.mark.parametrize("kind", ["probe", "measure", "encode", "cover"])
    def test_a_missing_program_is_reported_as_one_that_could_not_run(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets, kind: str
    ) -> None:
        ffmpeg.failures[kind] = FileNotFoundError(2, "No such file or directory")

        with pytest.raises(CommandError, match="could not run") as caught:
            deliverer.deliver(master, targets.out, targets.cover)

        assert caught.value.ran is False

    @pytest.mark.parametrize("kind", ["probe", "measure", "encode", "cover"])
    def test_a_program_that_hangs_is_cut_off_with_an_error(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets, kind: str
    ) -> None:
        ffmpeg.failures[kind] = subprocess.TimeoutExpired(["ffmpeg"], 5)

        with pytest.raises(CommandError, match="timed out"):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_every_step_error_can_be_caught_as_a_resolve_error(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.failures["measure"] = OSError("gone")

        with pytest.raises(ResolveError):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_a_loudness_summary_ffmpeg_did_not_print_is_an_error_of_the_delivery(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.raw_measure = b"Input #0, lavfi\n"

        with pytest.raises(DeliveryError, match=exactly(NO_SUMMARY)):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_a_file_that_is_not_media_is_rejected_with_what_ffprobe_said(
        self, deliverer: Deliverer, tmp_path: Path, targets: Targets
    ) -> None:
        junk = tmp_path / "junk.mov"
        junk.write_text("not a movie")

        with pytest.raises(CommandError, match=r"ffprobe failed \(.*Invalid data found"):
            deliverer.deliver(junk, targets.out, targets.cover)
