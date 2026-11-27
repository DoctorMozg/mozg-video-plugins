"""A whole delivery: the order of the programs, the report, the cover time and the log."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from deliver_docs import (
    LIMITED_PEAK,
    MASTER_FACTS,
    MASTER_LOUDNESS,
    METER,
    PROBE_FIELDS,
    SPEC,
    DeliveryRig,
    FakeFfmpeg,
    Targets,
    changed,
    exactly,
    folder_names,
    rule,
)
from dvrkit.deliver import UNSET_COLOUR, ColourTags, DeliveryError, Loudness
from dvrkit.deliver_run import Deliverer
from dvrkit.validate import require_number


class TestWorkflowSteps(DeliveryRig):
    def test_the_programs_run_in_the_order_of_the_delivery(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        # The master is probed and measured, the finish tried, the cover taken before the encode,
        # then the result is checked.
        steps = ["probe", "measure", "measure", "cover", "encode", "probe", "measure"]
        assert ffmpeg.kinds() == steps

    def test_a_master_the_caller_has_probed_already_is_not_probed_again(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover, facts=MASTER_FACTS)

        # Only the delivered file is probed, at the end.
        steps = ["measure", "measure", "cover", "encode", "probe", "measure"]
        assert ffmpeg.kinds() == steps

    def test_the_facts_are_given_by_name_so_they_are_never_taken_for_the_cover_time(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        with pytest.raises(TypeError, match="positional argument"):
            deliverer.deliver(master, targets.out, targets.cover, None, MASTER_FACTS)  # type: ignore[misc]

        assert ffmpeg.calls == []

    def test_the_master_is_measured_bare_and_then_through_the_chain_that_is_encoded(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        report = deliverer.deliver(master, targets.out, targets.cover)

        bare, through_chain, _ = (c[c.index("-af") + 1] for c in ffmpeg.commands("measure"))
        (encoded,) = ffmpeg.commands("encode")
        assert bare == METER
        assert through_chain == f"{report.finish.chain},{METER}"
        assert encoded[encoded.index("-af") + 1] == report.finish.chain

    def test_the_delivered_file_is_probed_and_measured_without_a_filter(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        assert ffmpeg.commands("probe")[1][-1] == str(targets.out)
        last_measure = ffmpeg.commands("measure")[-1]
        assert last_measure[last_measure.index("-i") + 1] == str(targets.out)
        assert last_measure[last_measure.index("-af") + 1] == METER

    def test_the_cover_is_taken_from_the_master_and_not_from_the_encode(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        (command,) = ffmpeg.commands("cover")
        assert command[command.index("-i") + 1] == str(master)
        assert command[-1] == str(targets.cover)


class TestRequireMaster(DeliveryRig):
    def test_a_master_is_probed_when_no_facts_come_with_it(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        assert deliverer.require_master(master) == MASTER_FACTS
        assert ffmpeg.kinds() == ["probe"]

    def test_facts_that_come_with_it_are_returned_as_they_are_and_nothing_is_probed(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        known = changed(MASTER_FACTS, frames=61)

        assert deliverer.require_master(master, known) is known
        assert ffmpeg.calls == []


class TestDeliver(DeliveryRig):
    def test_a_good_master_is_delivered_with_a_clean_report(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        report = deliverer.deliver(master, targets.out, targets.cover)

        assert report.problems == []
        assert report.spec is SPEC
        assert report.master == MASTER_FACTS
        assert report.master_loudness == MASTER_LOUDNESS
        assert report.cover == targets.cover
        assert report.size_bytes == targets.out.stat().st_size
        assert (report.delivered.width, report.delivered.height) == (1080, 1920)
        assert (report.delivered.video_codec, report.delivered.audio_codec) == ("h264", "aac")
        assert report.delivered.colour == SPEC.colour

    def test_the_finish_reports_the_gain_that_reached_the_target(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        report = deliverer.deliver(master, targets.out, targets.cover)

        assert report.finish.gain_db == pytest.approx(5.0)
        assert report.finish.result == Loudness(-14.0, LIMITED_PEAK)
        assert report.delivered_loudness == Loudness(-14.0, LIMITED_PEAK)

    def test_both_files_exist_and_nothing_else_is_left_behind(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        assert folder_names(targets.out.parent) == ["master.mov", "out.mp4", "out_cover.png"]

    def test_the_facts_the_caller_gave_are_the_master_the_report_and_the_qc_go_by(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        known = changed(MASTER_FACTS, frames=61)

        report = deliverer.deliver(master, targets.out, targets.cover, facts=known)

        assert report.master is known
        assert report.problems == ["frame count is 60, the master has 61"]

    @pytest.mark.parametrize(
        ("lufs", "gain"), [(-23.8, 9.8), (-8.0, -6.0), (-14.0, 0.0), (-26.0, 12.0)]
    )
    def test_a_master_off_the_target_is_brought_to_it(
        self,
        deliverer: Deliverer,
        make_master: Callable[..., Path],
        targets: Targets,
        lufs: float,
        gain: float,
    ) -> None:
        report = deliverer.deliver(make_master(lufs=lufs), targets.out, targets.cover)

        assert report.problems == []
        assert report.finish.gain_db == pytest.approx(gain)
        assert report.delivered_loudness.integrated == pytest.approx(-14.0)

    def test_a_limiter_that_eats_some_of_the_gain_is_made_up_for(
        self, ffmpeg: FakeFfmpeg, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        ffmpeg.slope = 0.8

        report = deliverer.deliver(master, targets.out, targets.cover)

        assert report.problems == []
        assert report.finish.gain_db > 5.0
        assert abs(report.delivered_loudness.integrated + 14.0) <= SPEC.finish_tolerance_lu

    @pytest.mark.parametrize(
        ("lufs", "gain"),
        [(-60.0, SPEC.max_finish_gain_db), (20.0, -SPEC.max_finish_gain_db)],
    )
    def test_a_master_too_far_off_to_rescue_is_delivered_but_flagged(
        self,
        deliverer: Deliverer,
        make_master: Callable[..., Path],
        targets: Targets,
        lufs: float,
        gain: float,
    ) -> None:
        report = deliverer.deliver(make_master(lufs=lufs), targets.out, targets.cover)

        assert targets.out.is_file()
        assert report.finish.gain_db == gain
        assert [p[:19] for p in report.problems] == ["integrated loudness"]

    def test_a_peak_the_limiter_could_not_hold_is_flagged(
        self, ffmpeg: FakeFfmpeg, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        ffmpeg.limited_peak = -0.5

        report = deliverer.deliver(master, targets.out, targets.cover)

        assert report.problems == ["true peak is -0.5 dBTP, limit -1"]

    def test_a_delivered_file_that_differs_from_what_was_asked_is_flagged(
        self, ffmpeg: FakeFfmpeg, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        ffmpeg.delivered_changes = {"fps": 25.0, "duration": 2.5}

        report = deliverer.deliver(master, targets.out, targets.cover)

        assert report.problems == [
            "frame rate is 25.00, not 30",
            "length is 2.50 s, the master is 2.00 s",
        ]

    def test_a_master_described_differently_is_delivered_and_reported_as_renamed(
        self, deliverer: Deliverer, make_master: Callable[..., Path], targets: Targets
    ) -> None:
        renamed = make_master(colour=ColourTags("bt709", "bt709", "bt709", ""))

        report = deliverer.deliver(renamed, targets.out, targets.cover)

        assert report.problems == [
            "the master says bt709/bt709/bt709 but the file says bt709/bt470m/bt709: "
            "its picture is renamed"
        ]
        assert targets.out.is_file()

    def test_a_master_with_no_tags_at_all_is_delivered_clean(
        self, deliverer: Deliverer, make_master: Callable[..., Path], targets: Targets
    ) -> None:
        report = deliverer.deliver(make_master(colour=UNSET_COLOUR), targets.out, targets.cover)

        assert report.problems == []

    def test_deliveries_to_different_names_are_independent(
        self, deliverer: Deliverer, master: Path, tmp_path: Path
    ) -> None:
        first = deliverer.deliver(master, tmp_path / "a.mp4", tmp_path / "a.png")
        second = deliverer.deliver(master, tmp_path / "b.mp4", tmp_path / "b.png")

        assert (first.cover, second.cover) == (tmp_path / "a.png", tmp_path / "b.png")
        assert first.problems == second.problems == []

    def test_delivering_to_the_same_names_twice_is_refused_the_second_time(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        with pytest.raises(DeliveryError, match="refusing to overwrite"):
            deliverer.deliver(master, targets.out, targets.cover)

    def test_names_relative_to_the_current_folder_work(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        clip = ffmpeg.add_master(Path("clip.mov"), MASTER_FACTS, MASTER_LOUDNESS)

        report = deliverer.deliver(clip, Path("clip.mp4"), Path("clip.png"))

        assert report.problems == []
        assert folder_names(tmp_path) == ["clip.mov", "clip.mp4", "clip.png"]


class TestCoverTime(DeliveryRig):
    @staticmethod
    def cover_seconds(ffmpeg: FakeFfmpeg) -> str:
        (command,) = ffmpeg.commands("cover")
        return command[command.index("-ss") + 1]

    def test_the_spec_decides_when_no_time_is_given(
        self, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        early = Deliverer(replace(SPEC, cover_at=0.5), run=ffmpeg)

        early.deliver(master, targets.out, targets.cover)

        assert self.cover_seconds(ffmpeg) == "0.500"

    def test_the_preset_takes_its_cover_a_second_in(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover)

        assert self.cover_seconds(ffmpeg) == "1.000"

    def test_a_time_given_beats_the_spec(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover, 1.5)

        assert self.cover_seconds(ffmpeg) == "1.500"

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
        deliverer.deliver(master, targets.out, targets.cover, cast("float", at))

        assert self.cover_seconds(ffmpeg) == seconds

    def test_the_first_frame_can_be_asked_for_and_is_not_mistaken_for_no_answer(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover, 0)

        assert self.cover_seconds(ffmpeg) == "0.000"

    def test_a_time_just_under_the_length_of_the_master_is_accepted(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        deliverer.deliver(master, targets.out, targets.cover, 1.999)

        assert self.cover_seconds(ffmpeg) == "1.999"

    @pytest.mark.parametrize("cover_at", [2.0, 2.001, 5.0, -0.1, -0.001])
    def test_a_time_outside_the_master_is_rejected_before_anything_is_encoded(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        cover_at: float,
    ) -> None:
        message = f"cover time {cover_at} s is outside the master's 2.00 s"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.deliver(master, targets.out, targets.cover, cover_at)

        assert ffmpeg.kinds() == ["probe"]
        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_a_time_past_the_last_frame_stops_the_delivery_before_any_video_is_written(
        self, deliverer: Deliverer, ffmpeg: FakeFfmpeg, master: Path, targets: Targets
    ) -> None:
        # Measured: a 3.008 s master with its cover at 3.0 s got exit 0 from ffmpeg and no file.
        ffmpeg.writes_no_cover = True
        message = "ffmpeg wrote no cover for 1.990 s of master.mov: pick an earlier time"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.deliver(master, targets.out, targets.cover, 1.99)

        assert "encode" not in ffmpeg.kinds()
        assert folder_names(targets.out.parent) == ["master.mov"]

    def test_a_numpy_time_outside_the_master_is_named_as_a_decimal(
        self, deliverer: Deliverer, master: Path, targets: Targets
    ) -> None:
        message = "cover time 2.5 s is outside the master's 2.00 s"

        with pytest.raises(DeliveryError, match=exactly(message)):
            deliverer.deliver(master, targets.out, targets.cover, cast("float", np.float32(2.5)))

    @pytest.mark.parametrize("cover_at", [math.nan, math.inf, -math.inf, True, "1"])
    def test_a_time_that_is_not_a_number_is_refused_before_anything_runs(
        self,
        deliverer: Deliverer,
        ffmpeg: FakeFfmpeg,
        master: Path,
        targets: Targets,
        cover_at: object,
    ) -> None:
        message = rule(require_number, "cover time", cover_at)

        with pytest.raises(ValueError, match=exactly(message)):
            deliverer.deliver(master, targets.out, targets.cover, cast("float", cover_at))

        assert ffmpeg.calls == []


class TestLogging(DeliveryRig):
    def test_the_steps_of_a_delivery_are_logged(
        self,
        deliverer: Deliverer,
        master: Path,
        targets: Targets,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # The finish passes are logged by deliver_finish, so the package logger catches both.
        with caplog.at_level(logging.INFO, logger="dvrkit"):
            deliverer.deliver(master, targets.out, targets.cover)

        assert [r.getMessage() for r in caplog.records] == [
            f"delivering {master} as {targets.out}",
            "master: -19.0 LUFS, true peak -3.0 dBTP",
            "finish pass 1: +5.00 dB gives -14.0 LUFS, true peak -1.4 dBTP",
            f"encoded {targets.out}",
            "QC found 0 problem(s)",
        ]

    def test_the_number_of_problems_found_is_logged(
        self,
        ffmpeg: FakeFfmpeg,
        deliverer: Deliverer,
        master: Path,
        targets: Targets,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        ffmpeg.delivered_changes = {"fps": 25.0}

        with caplog.at_level(logging.INFO, logger="dvrkit.deliver_run"):
            deliverer.deliver(master, targets.out, targets.cover)

        assert caplog.records[-1].getMessage() == "QC found 1 problem(s)"

    def test_every_program_run_is_logged_as_a_command_line_when_asked_for(
        self, deliverer: Deliverer, master: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dvrkit.deliver_run"):
            deliverer.probe(master)

        (record,) = caplog.records
        assert record.levelno == logging.DEBUG
        assert record.getMessage() == (
            f"running ffprobe -v error -show_entries {PROBE_FIELDS} -of json {master}"
        )

    def test_a_refused_delivery_logs_only_that_it_started(
        self, deliverer: Deliverer, master: Path, targets: Targets, caplog: pytest.LogCaptureFixture
    ) -> None:
        targets.out.write_bytes(b"x")

        with (
            caplog.at_level(logging.INFO, logger="dvrkit.deliver_run"),
            pytest.raises(DeliveryError),
        ):
            deliverer.deliver(master, targets.out, targets.cover)

        assert [r.getMessage() for r in caplog.records] == [f"delivering {master} as {targets.out}"]
