"""The command lines of ffprobe and ffmpeg, their time limits, the encode and the cover."""

from __future__ import annotations

import errno
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from deliver_docs import (
    METER,
    NON_NUMBERS,
    NOT_POSITIVE,
    PNG_STUB,
    PROBE_FIELDS,
    SPEC,
    DeliveryRig,
    FakeFfmpeg,
    Targets,
    changed,
    exactly,
    folder_names,
    joined,
    missing_folder,
    overwrite_refusal,
    rule,
)
from dvrkit.cli_io import NO_HARD_LINKS
from dvrkit.commands import CommandError
from dvrkit.deliver import DEFAULT_TIMEOUTS, ColourTags, DeliveryError, Timeouts, X264Settings
from dvrkit.deliver_finish import finish_chain
from dvrkit.deliver_run import Deliverer
from dvrkit.validate import require_non_negative, require_positive, require_text

TIMEOUT_FIELDS = ["probe", "loudness", "encode", "cover"]
NO_LINK_CODES = [pytest.param(code, id=errno.errorcode[code]) for code in sorted(NO_HARD_LINKS)]
OTHER_LINK_CODES = [
    pytest.param(code, id=errno.errorcode[code])
    for code in (errno.EACCES, errno.ENOSPC, errno.EXDEV, errno.EIO)
]


def failing_with(code: int) -> Callable[..., None]:
    """A stand-in for os.link or os.rename that fails the way a filesystem reports `code`."""

    def fail(*_: object) -> None:
        raise OSError(code, os.strerror(code))

    return fail


class TestTimeouts:
    def test_the_defaults_are_a_policy_per_program(self) -> None:
        assert (DEFAULT_TIMEOUTS.probe, DEFAULT_TIMEOUTS.loudness) == (30.0, 300.0)
        assert (DEFAULT_TIMEOUTS.encode, DEFAULT_TIMEOUTS.cover) == (1800.0, 60.0)

    @pytest.mark.parametrize("value", NOT_POSITIVE)
    @pytest.mark.parametrize("name", TIMEOUT_FIELDS)
    def test_a_time_limit_must_be_a_positive_number_of_seconds(
        self, name: str, value: object
    ) -> None:
        message = rule(require_positive, f"{name} time limit", value)

        with pytest.raises(ValueError, match=exactly(message)):
            changed(DEFAULT_TIMEOUTS, **{name: value})

    def test_a_limit_can_be_changed_by_name(self) -> None:
        assert Timeouts(encode=7200).encode == 7200


class TestCommandLines(DeliveryRig):
    def test_the_probe_asks_for_the_fields_the_facts_are_made_of(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        deliverer.probe(master)

        assert ffmpeg.commands("probe") == [
            ("ffprobe", "-v", "error", "-show_entries", PROBE_FIELDS, "-of", "json", str(master))
        ]

    def test_the_loudness_of_a_file_is_measured_with_the_meter_alone(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        deliverer.measure_loudness(master)

        assert ffmpeg.commands("measure") == [
            joined(
                ("ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(master)),
                ("-map", "0:a:0", "-af", METER, "-f", "null", "-"),
            )
        ]

    def test_the_loudness_after_a_filter_is_measured_with_the_meter_behind_it(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        chain = finish_chain(SPEC, 5.0)

        deliverer.measure_loudness(master, chain)

        assert ffmpeg.commands("measure") == [
            joined(
                ("ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(master)),
                ("-map", "0:a:0", "-af", f"{chain},{METER}", "-f", "null", "-"),
            )
        ]

    def test_an_empty_filter_means_no_filter(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        deliverer.measure_loudness(master, "")

        (command,) = ffmpeg.commands("measure")
        assert command[command.index("-af") + 1] == METER

    def test_the_encode_command_line_of_the_preset_is_pinned_word_by_word(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.encode(master, targets.out, "anull")

        (command,) = ffmpeg.commands("encode")
        assert command[:-1] == joined(
            ("ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(master)),
            ("-map", "0:v:0", "-map", "0:a:0"),
            ("-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-pix_fmt", "yuv420p"),
            ("-b:v", "10M", "-maxrate", "12M", "-bufsize", "24M", "-fps_mode", "cfr"),
            ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "gamma22"),
            ("-color_range", "tv", "-af", "anull"),
            ("-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"),
            ("-movflags", "+faststart", "-write_tmcd", "0", "-f", "mp4"),
        )

    def test_the_encode_writes_to_a_partial_name_next_to_the_target(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.encode(master, targets.out, "anull")

        (command,) = ffmpeg.commands("encode")
        assert re.fullmatch(rf"{re.escape(str(targets.out))}\.[0-9a-f]{{32}}\.part", command[-1])

    def test_the_cover_command_line_of_the_preset_is_pinned_word_by_word(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.grab_cover(master, 1.0, targets.cover)

        assert ffmpeg.commands("cover") == [
            joined(
                ("ffmpeg", "-nostdin", "-v", "error", "-n", "-ss", "1.000", "-i", str(master)),
                ("-map", "0:v:0", "-frames:v", "1", "-update", "1"),
                ("-vf", "scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24"),
                (str(targets.cover),),
            )
        ]

    @pytest.mark.parametrize(
        ("at", "text"),
        [(0, "0.000"), (1, "1.000"), (1.5, "1.500"), (0.7774, "0.777"), (0.0004, "0.000")],
    )
    def test_the_cover_time_is_written_to_the_millisecond(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        at: float,
        text: str,
    ) -> None:
        deliverer.grab_cover(master, at, targets.cover)

        (command,) = ffmpeg.commands("cover")
        assert command[command.index("-ss") + 1] == text

    def test_each_program_gets_its_own_time_limit(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        limits = {call.kind: call.timeout for call in ffmpeg.calls}
        assert limits == {"probe": 30.0, "measure": 300.0, "encode": 1800.0, "cover": 60.0}

    def test_the_time_limits_can_be_changed(
        self, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        slow = Deliverer(
            SPEC, run=ffmpeg, timeouts=Timeouts(probe=1, loudness=2, encode=3, cover=4)
        )

        slow.deliver(master, targets.out, targets.cover)

        limits = {call.kind: call.timeout for call in ffmpeg.calls}
        assert limits == {"probe": 1, "measure": 2, "encode": 3, "cover": 4}

    @pytest.mark.parametrize(
        ("transfer", "option"),
        [
            ("bt470m", "gamma22"),
            ("bt470bg", "gamma28"),
            ("bt709", "bt709"),
            ("smpte170m", "smpte170m"),
            ("arib-std-b67", "arib-std-b67"),
        ],
    )
    def test_a_transfer_is_written_the_way_ffmpegs_option_spells_it(
        self, ffmpeg: FakeFfmpeg, master: Path, targets: Targets, transfer: str, option: str
    ) -> None:
        spec = replace(SPEC, colour=ColourTags("bt709", transfer, "bt709", "tv"))

        Deliverer(spec, run=ffmpeg).encode(master, targets.out, "anull")

        (command,) = ffmpeg.commands("encode")
        assert command[command.index("-color_trc") + 1] == option

    def test_every_setting_of_the_spec_reaches_the_encode_command(
        self, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        spec = replace(
            SPEC,
            sample_rate=44100,
            channels=1,
            audio_bitrate="128k",
            colour=ColourTags("smpte170m", "bt709", "bt470bg", "pc"),
            video=X264Settings(
                preset="fast",
                profile="main",
                pix_fmt="yuv420p10le",
                bitrate="6M",
                max_rate="8M",
                buffer_size="16M",
                fps_mode="vfr",
            ),
        )

        Deliverer(spec, run=ffmpeg).encode(master, targets.out, "anull")

        (command,) = ffmpeg.commands("encode")
        assert command[command.index("-c:v") :][:-1] == joined(
            ("-c:v", "libx264", "-preset", "fast", "-profile:v", "main", "-pix_fmt", "yuv420p10le"),
            ("-b:v", "6M", "-maxrate", "8M", "-bufsize", "16M", "-fps_mode", "vfr"),
            ("-colorspace", "smpte170m", "-color_primaries", "bt470bg", "-color_trc", "bt709"),
            ("-color_range", "pc", "-af", "anull"),
            ("-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "1"),
            ("-movflags", "+faststart", "-write_tmcd", "0", "-f", "mp4"),
        )

    def test_the_cover_is_converted_with_the_matrix_and_range_of_the_spec(
        self, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        spec = replace(SPEC, colour=ColourTags("smpte170m", "bt709", "bt470bg", "pc"))

        Deliverer(spec, run=ffmpeg).grab_cover(master, 0, targets.cover)

        (command,) = ffmpeg.commands("cover")
        assert command[command.index("-vf") + 1] == (
            "scale=in_color_matrix=smpte170m:in_range=pc:out_range=pc,format=rgb24"
        )

    def test_ffmpeg_itself_is_told_never_to_overwrite_an_output(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        for command in ffmpeg.commands("encode") + ffmpeg.commands("cover"):
            assert "-n" in command
            assert "-y" not in command

    def test_names_with_spaces_unicode_and_shell_characters_reach_ffmpeg_whole(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        make_master: Callable[..., Path],
        tmp_path: Path,
    ) -> None:
        odd = make_master(name="my master (final) é;$HOME.mov")
        out, cover = tmp_path / "out put & more.mp4", tmp_path / "cover 'x' é.png"

        report = deliverer.deliver(odd, out, cover)

        assert report.problems == []
        assert [c[c.index("-i") + 1] for c in ffmpeg.commands("encode")] == [str(odd)]
        assert ffmpeg.commands("cover")[0][-1] == str(cover)
        assert out.is_file()


class TestEncode(DeliveryRig):
    def test_the_encoded_file_ends_up_under_the_name_asked_for_and_alone(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        deliverer.encode(master, targets.out, "anull")

        assert targets.out.is_file()
        assert folder_names(targets.out.parent) == ["master.mov", "out.mp4"]

    def test_two_encodes_to_one_name_do_not_share_a_partial_file(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.encode(master, targets.out, "anull")
        targets.out.unlink()
        deliverer.encode(master, targets.out, "anull")

        partials = [command[-1] for command in ffmpeg.commands("encode")]
        assert len(set(partials)) == 2
        assert all(Path(p).name.startswith("out.mp4.") for p in partials)

    def test_an_existing_output_is_refused_before_ffmpeg_runs(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        targets.out.write_bytes(b"keep me")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.out))):
            deliverer.encode(master, targets.out, "anull")

        assert targets.out.read_bytes() == b"keep me"
        assert ffmpeg.calls == []

    def test_a_folder_that_does_not_exist_is_refused_before_ffmpeg_runs(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "gone" / "out.mp4"

        with pytest.raises(DeliveryError, match=exactly(missing_folder(out))):
            deliverer.encode(master, out, "anull")

        assert ffmpeg.calls == []

    def test_an_output_that_appears_while_encoding_is_not_replaced(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.while_encoding = lambda: targets.out.write_bytes(b"the other delivery")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.out))):
            deliverer.encode(master, targets.out, "anull")

        assert targets.out.read_bytes() == b"the other delivery"
        assert folder_names(targets.out.parent) == ["master.mov", "out.mp4"]

    def test_a_name_that_cannot_be_linked_is_reported_with_the_reason(
        self,
        deliverer: Deliverer,
        master: Path,
        targets: Targets,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def no_links(source: Path, target: Path) -> None:
            raise PermissionError("operation not permitted")

        monkeypatch.setattr(os, "link", no_links)
        message = f"cannot place the encoded file at {targets.out}: operation not permitted"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    @pytest.mark.parametrize("code", NO_LINK_CODES)
    def test_a_filesystem_without_hard_links_gets_the_file_by_rename(
        self,
        deliverer: Deliverer,
        master: Path,
        targets: Targets,
        monkeypatch: pytest.MonkeyPatch,
        code: int,
    ) -> None:
        monkeypatch.setattr(os, "link", failing_with(code))

        deliverer.encode(master, targets.out, "anull")

        assert targets.out.read_text() == "encoded 0"
        assert folder_names(targets.out.parent) == ["master.mov", "out.mp4"]

    def test_an_output_that_appears_while_encoding_is_not_replaced_by_the_rename_either(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(os, "link", failing_with(errno.EPERM))
        ffmpeg.while_encoding = lambda: targets.out.write_bytes(b"the other delivery")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.out))):
            deliverer.encode(master, targets.out, "anull")

        assert targets.out.read_bytes() == b"the other delivery"
        assert folder_names(targets.out.parent) == ["master.mov", "out.mp4"]

    def test_a_rename_that_fails_is_reported_with_the_reason_and_leaves_no_partial_file(
        self,
        deliverer: Deliverer,
        master: Path,
        targets: Targets,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(os, "link", failing_with(errno.EPERM))
        monkeypatch.setattr(os, "rename", failing_with(errno.EIO))
        reason = OSError(errno.EIO, os.strerror(errno.EIO))
        message = f"cannot place the encoded file at {targets.out}: {reason}"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    @pytest.mark.parametrize("code", OTHER_LINK_CODES)
    def test_any_other_reason_a_link_fails_is_reported_and_no_rename_is_tried(
        self,
        deliverer: Deliverer,
        master: Path,
        targets: Targets,
        monkeypatch: pytest.MonkeyPatch,
        code: int,
    ) -> None:
        monkeypatch.setattr(os, "link", failing_with(code))
        monkeypatch.setattr(os, "rename", failing_with(errno.EBUSY))
        reason = OSError(code, os.strerror(code))
        message = f"cannot place the encoded file at {targets.out}: {reason}"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_a_failed_encode_leaves_no_partial_file(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.failures["encode"] = subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"died\n")

        with pytest.raises(CommandError, match=exactly("ffmpeg failed (died)")):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_an_encode_that_died_before_writing_anything_still_reports_why(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.writes_no_encode = True
        ffmpeg.failures["encode"] = subprocess.CalledProcessError(
            1, ["ffmpeg"], stderr=b"no input\n"
        )

        with pytest.raises(CommandError, match=exactly("ffmpeg failed (no input)")):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_an_encode_that_ends_well_without_a_file_is_reported_as_such(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.writes_no_encode = True
        placed = re.escape(f"cannot place the encoded file at {targets.out}: ")

        with pytest.raises(DeliveryError, match=f"^{placed}"):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_an_encode_that_runs_out_of_time_leaves_no_partial_file(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.failures["encode"] = subprocess.TimeoutExpired(["ffmpeg"], 1800)

        with pytest.raises(CommandError, match="timed out") as caught:
            deliverer.encode(master, targets.out, "anull")

        assert caught.value.ran is False
        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_an_interrupted_encode_leaves_no_partial_file(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.failures["encode"] = KeyboardInterrupt()

        with pytest.raises(KeyboardInterrupt):
            deliverer.encode(master, targets.out, "anull")

        assert folder_names(targets.out.parent) == ["master.mov"]

    @pytest.mark.parametrize("audio_filter", ["", " ", "\n", None, 5])
    def test_an_audio_filter_that_is_no_text_is_refused_before_anything_runs(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        audio_filter: object,
    ) -> None:
        message = rule(require_text, "audio filter", audio_filter)

        with pytest.raises(ValueError, match=exactly(message)):
            deliverer.encode(master, targets.out, cast("str", audio_filter))

        assert ffmpeg.calls == []


class TestGrabCover(DeliveryRig):
    def test_the_cover_is_written_where_asked(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        deliverer.grab_cover(master, 1.0, targets.cover)

        assert targets.cover.read_bytes() == PNG_STUB

    @pytest.mark.parametrize(
        ("at", "seconds"),
        [(np.float32(1.5), "1.500"), (np.float32(1 / 3), "0.333"), (np.int64(1), "1.000")],
        ids=["numpy float", "numpy float of many digits", "numpy int"],
    )
    def test_a_time_that_is_not_a_float_reaches_ffmpeg_as_a_decimal(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        at: object,
        seconds: str,
    ) -> None:
        deliverer.grab_cover(master, cast("float", at), targets.cover)

        (command,) = ffmpeg.commands("cover")
        assert command[command.index("-ss") + 1] == seconds

    def test_an_existing_cover_is_refused_before_ffmpeg_runs(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        targets.cover.write_bytes(b"keep me")

        with pytest.raises(DeliveryError, match=exactly(overwrite_refusal(targets.cover))):
            deliverer.grab_cover(master, 1.0, targets.cover)

        assert targets.cover.read_bytes() == b"keep me"
        assert ffmpeg.calls == []

    def test_a_folder_that_does_not_exist_is_refused_before_ffmpeg_runs(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, tmp_path: Path
    ) -> None:
        cover = tmp_path / "gone" / "c.png"

        with pytest.raises(DeliveryError, match=exactly(missing_folder(cover))):
            deliverer.grab_cover(master, 1.0, cover)

        assert ffmpeg.calls == []

    @pytest.mark.parametrize("at", [-0.001, -1, *NON_NUMBERS])
    def test_a_cover_time_that_is_no_time_in_the_picture_is_refused(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets, at: object
    ) -> None:
        message = rule(require_non_negative, "cover time", at)

        with pytest.raises(ValueError, match=exactly(message)):
            deliverer.grab_cover(master, cast("float", at), targets.cover)

        assert ffmpeg.calls == []

    def test_a_time_that_leaves_no_picture_is_reported_and_not_passed_over(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        ffmpeg.writes_no_cover = True
        message = "ffmpeg wrote no cover for 1.990 s of master.mov: pick an earlier time"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.grab_cover(master, 1.99, targets.cover)
