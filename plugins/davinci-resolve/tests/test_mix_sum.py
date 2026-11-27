"""The summed mix: the measured channel laws, gain, linear fades and edge ramps, `add` overlaps,
blocks and window levels, from a fake decoder and from tiny real files through ffmpeg."""

from __future__ import annotations

import logging
import math
import subprocess
from collections.abc import Mapping
from dataclasses import FrozenInstanceError, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile
from conform_model_docs import (
    bed_stem,
    gap_segment,
    make_plan,
    picture_file,
    project,
    shot_segment,
    sound_file,
)
from dvrkit.audio_items import Fades
from dvrkit.audio_measure import SILENCE_DB
from dvrkit.conform_model import ConformPlan
from dvrkit.mix_sum import (
    EDGE_RAMP_SAMPLES,
    MONO_TRACK_SCALE,
    FfmpegDecoder,
    NotModelled,
    SumError,
    SumItem,
    Summed,
    decode_command,
    plan_items,
    summed,
)
from media_files import requires_ffmpeg
from mix_fakes import ArrayDecoder, Samples, steady

LOGGER = "dvrkit.mix_sum"
RATE = 1000


def item(**changes: Any) -> SumItem:  # noqa: ANN401
    fields: dict[str, Any] = {
        "label": "A1@0:s01",
        "path": Path("/m/take.wav"),
        "start": 0,
        "source_start": 0,
        "length": 1000,
        "channels": 2,
        "layout": "stereo",
    }
    return SumItem(**{**fields, **changes})


def sum_of(items: list[SumItem], files: Mapping[str, Samples | str]) -> tuple[Samples, Summed]:
    with summed(items, RATE, ArrayDecoder(files)) as found:
        return found.block(0, found.length), found


def middle(sound: Samples) -> tuple[float, float]:
    left, right = sound[500]
    return round(float(left), 6), round(float(right), 6)


class TestChannelLaws:
    def test_a_stereo_clip_on_a_stereo_track_plays_as_it_is(self) -> None:
        source = np.column_stack([np.full(1000, 0.5), np.full(1000, -0.25)])

        sound, _ = sum_of([item()], {"take.wav": source})

        assert middle(sound) == (0.5, -0.25)

    def test_a_stereo_clip_on_a_mono_track_plays_its_left_3_db_down_on_both_sides(self) -> None:
        source = np.column_stack([np.full(1000, 0.5), np.full(1000, -0.25)])

        sound, _ = sum_of([item(layout="mono")], {"take.wav": source})

        down = round(0.5 * MONO_TRACK_SCALE, 6)
        assert middle(sound) == (down, down)
        assert pytest.approx(0.70795, 1e-5) == MONO_TRACK_SCALE

    def test_a_mono_clip_on_a_mono_track_plays_3_db_down_on_both_sides(self) -> None:
        sound, _ = sum_of([item(channels=1, layout="mono")], {"take.wav": steady(0.5, channels=1)})

        down = round(0.5 * MONO_TRACK_SCALE, 6)
        assert middle(sound) == (down, down)

    def test_a_mono_clip_on_a_stereo_track_plays_at_its_own_level_on_both_sides(self) -> None:
        sound, found = sum_of(
            [item(channels=1, layout="stereo", gain_db=-6.0)], {"take.wav": steady(0.5, channels=1)}
        )

        half = round(0.5 * 10 ** (-6 / 20), 6)
        assert (middle(sound), found.not_modelled) == ((half, half), ())

    @pytest.mark.parametrize(
        ("channels", "layout", "reason"),
        [
            (4, "mono", "a clip of 4 channels plays its first only, at a level not measured"),
            (4, "stereo", "a clip of 4 channels plays its first only, at a level not measured"),
        ],
    )
    def test_a_law_that_was_not_measured_leaves_the_item_out_unread(
        self, channels: int, layout: str, reason: str
    ) -> None:
        decoder = ArrayDecoder({"take.wav": steady(0.5, channels=channels)})

        with summed([item(channels=channels, layout=layout)], RATE, decoder) as found:
            assert (found.items, found.not_modelled) == ((), (NotModelled("A1@0:s01", reason),))
        assert decoder.asked == []


class TestEnvelope:
    def test_the_gain_scales_the_item(self) -> None:
        sound, _ = sum_of([item(gain_db=-6.0)], {"take.wav": steady(0.5)})

        assert middle(sound)[0] == round(0.5 * 10 ** (-6 / 20), 6)

    @pytest.mark.parametrize(
        ("changes", "at", "factor"),
        [
            ({"fade_in": 400}, 200, 0.5),
            ({"fade_in": 400}, 400, 1.0),
            ({"fade_out": 400}, 799, 0.5),
            ({"fade_out": 400}, 599, 1.0),
            ({}, 0, 0.0),
            ({}, EDGE_RAMP_SAMPLES // 2, 0.5),
            ({}, EDGE_RAMP_SAMPLES, 1.0),
            ({}, 999, 0.0),
            ({}, 999 - EDGE_RAMP_SAMPLES // 2, 0.5),
        ],
        ids=[
            "fade-in-half",
            "fade-in-done",
            "fade-out-half",
            "fade-out-not-begun",
            "first-sample",
            "ramp-half",
            "ramp-done",
            "last-sample",
            "ramp-out-half",
        ],
    )
    def test_fades_and_edge_ramps_are_linear(
        self, changes: dict[str, int], at: int, factor: float
    ) -> None:
        sound, _ = sum_of([item(**changes)], {"take.wav": steady(1.0)})

        assert float(sound[at, 0]) == pytest.approx(factor)

    def test_a_fade_and_an_edge_ramp_multiply(self) -> None:
        sound, _ = sum_of([item(fade_in=144)], {"take.wav": steady(1.0)})

        assert float(sound[36, 0]) == pytest.approx(0.25 * 0.5)


class TestSum:
    def test_overlapping_items_add(self) -> None:
        take = item(length=600)
        bed = item(label="A2@0:bed", path=Path("/m/bed.wav"), start=400, length=600)

        sound, found = sum_of([take, bed], {"take.wav": steady(0.25), "bed.wav": steady(0.5)})

        assert [round(float(sound[at, 0]), 6) for at in (200, 500, 800)] == [0.25, 0.75, 0.5]
        assert found.length == 1000

    def test_a_block_away_from_every_item_is_silence(self) -> None:
        with summed([item()], RATE, ArrayDecoder({"take.wav": steady(0.5)})) as found:
            assert not found.block(1000, 50).any()
            assert found.block(990, 20)[10:].shape == (10, 2)

    def test_a_block_reads_the_item_from_where_the_block_starts(self) -> None:
        with summed([item()], RATE, ArrayDecoder({"take.wav": steady(0.5)})) as found:
            whole = found.block(0, 1000)

            assert np.array_equal(found.block(300, 400), whole[300:700])

    def test_the_window_comes_from_where_the_item_reads_its_file(self) -> None:
        source = np.column_stack([np.arange(2000) / 2000, np.arange(2000) / 2000])

        sound, _ = sum_of([item(source_start=1000)], {"take.wav": source})

        assert float(sound[500, 0]) == pytest.approx(1500 / 2000)

    def test_a_file_that_ends_early_is_silent_after_its_end(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)

        sound, found = sum_of([item()], {"take.wav": steady(0.5, samples=600)})

        assert (round(float(sound[300, 0]), 6), float(sound[700, 0]), found.length) == (
            0.5,
            0,
            1000,
        )
        assert "A1@0:s01: its file ends 400 samples early" in caplog.text

    @pytest.mark.parametrize(
        ("answer", "reason"),
        [
            ("cannot decode its window of take.wav: ffmpeg broke", "ffmpeg broke"),
            (np.zeros((0, 2)), "take.wav gave no sound over its window"),
        ],
        ids=["decoder-failed", "empty"],
    )
    def test_an_item_that_cannot_be_decoded_is_named_and_the_rest_are_summed(
        self, answer: Samples | str, reason: str
    ) -> None:
        bed = item(label="A2@0:bed", path=Path("/m/bed.wav"))
        files = {"take.wav": answer, "bed.wav": steady(0.5)}

        sound, found = sum_of([item(), bed], files)

        assert [each.label for each in found.not_modelled] == ["A1@0:s01"]
        assert reason in found.not_modelled[0].reason
        assert middle(sound) == (0.5, 0.5)

    def test_bytes_that_hold_no_whole_samples_are_refused(self) -> None:
        @dataclass
        class Torn:
            def decode(self, item: SumItem, rate: int, target: Path) -> None:
                target.write_bytes(b"\0" * 12)

        with summed([item()], RATE, Torn()) as found:
            assert found.not_modelled == (
                NotModelled("A1@0:s01", "the decoder wrote 12 bytes, no whole number of samples"),
            )

    def test_the_decoded_files_are_removed_afterwards(self) -> None:
        decoder = ArrayDecoder({"take.wav": steady(0.5)})

        with summed([item()], RATE, decoder):
            written = decoder.targets[0].exists()

        assert (written, decoder.targets[0].parent.exists()) == (True, False)

    def test_nothing_to_sum_is_an_empty_mix(self) -> None:
        with summed([], RATE, ArrayDecoder({})) as found:
            assert (found.length, found.levels(), found.block(0, 3).shape) == (0, (), (3, 2))

    @pytest.mark.parametrize(
        ("items", "rate", "message"),
        [
            (["A1"], RATE, "items must be SumItem values"),
            ([], 0, "the mix rate must be a whole number, 1 or more"),
        ],
    )
    def test_the_inputs_are_checked(self, items: list[Any], rate: int, message: str) -> None:
        with pytest.raises(ValueError, match=message), summed(items, rate, ArrayDecoder({})):
            pass


class TestLevels:
    def test_each_window_reads_the_whole_mix_over_its_item(self) -> None:
        take = item(length=50000)
        bed = item(label="A2@0:bed", path=Path("/m/bed.wav"), length=100000)
        files = {"take.wav": steady(0.25, 50000), "bed.wav": steady(0.25, 100000)}

        _, found = sum_of([take, bed], files)

        # Long items keep the edge ramps under 0.01 dB of the plain sums 0.5 and 0.5-then-0.25.
        take_level, bed_level = found.levels()
        assert [(each.label, each.start, each.end) for each in (take_level, bed_level)] == [
            ("A1@0:s01", 0, 50000),
            ("A2@0:bed", 0, 100000),
        ]
        assert take_level.rms_db == pytest.approx(20 * math.log10(0.5), abs=0.01)
        assert bed_level.rms_db == pytest.approx(10 * math.log10(0.15625), abs=0.01)

    def test_a_silent_item_reads_silence(self) -> None:
        _, found = sum_of([item()], {"take.wav": steady(0.0)})

        assert found.levels()[0].rms_db == SILENCE_DB

    def test_the_level_over_many_blocks_is_the_level_of_the_whole(self) -> None:
        source = np.column_stack([np.sin(np.arange(25000) / 7), np.cos(np.arange(25000) / 5)])
        decoder = ArrayDecoder({"take.wav": source})

        with summed([item(length=25000)], 100, decoder) as found:
            whole = found.block(0, found.length)
            expected = 10 * math.log10(float(np.sum(whole * whole)) / whole.size)

            assert found.levels()[0].rms_db == pytest.approx(expected, abs=1e-9)


class TestSumItem:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"label": ""}, "the item label"),
            ({"path": "/m/take.wav"}, "the path must be a Path"),
            ({"start": -1}, "start must be a whole number"),
            ({"length": 0}, "length must be a whole number, 1 or more"),
            ({"channels": 0}, "channels must be a whole number, 1 or more"),
            ({"layout": "5.1"}, "layout must be mono or stereo, got '5.1'"),
            ({"gain_db": math.nan}, "gain_db must be"),
            ({"fade_in": 1001}, "fade_in runs past its 1000 samples"),
            ({"fade_out": -2}, "fade_out must be a whole number"),
        ],
    )
    def test_an_item_that_cannot_play_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            item(**changes)

    def test_an_item_ends_where_its_length_runs_out(self) -> None:
        assert item(start=200, length=300).end == 500

    def test_an_item_cannot_be_changed_afterwards(self) -> None:
        with pytest.raises(FrozenInstanceError):
            item().length = 6  # type: ignore[misc]


def stereo_plan(**changes: Any) -> ConformPlan:  # noqa: ANN401
    """The default plan with both files stated as stereo."""
    media = (picture_file(audio_channels=2), sound_file(audio_channels=2))
    return make_plan(**{"media": media, **changes})


class TestPlanItems:
    def test_the_take_and_the_bed_play_in_samples_at_the_project_rate(self) -> None:
        items, left_out = plan_items(stereo_plan(), {}, {})

        assert left_out == ()
        assert items == (
            SumItem("A1@0:s01", Path("/work/media/s01.mov"), 0, 0, 192000, 2, "stereo"),
            SumItem("A2@0:bed", Path("/work/media/bed.wav"), 0, 0, 384000, 2, "stereo", -14.0),
        )

    def test_given_gains_and_fades_replace_the_planned_ones(self) -> None:
        gains = {"A2@0:bed": -20.0, "A1@0:s01": 3.0}
        fades = {"A1@0:s01": Fades(6, 2)}

        items, _ = plan_items(stereo_plan(), gains, fades)

        assert [(each.gain_db, each.fade_in, each.fade_out) for each in items] == [
            (3.0, 12000, 4000),
            (-20.0, 0, 0),
        ]

    def test_a_bed_planned_without_a_gain_plays_at_0_db(self) -> None:
        items, _ = plan_items(stereo_plan(stems=(bed_stem(gain_db=None),)), {}, {})

        assert items[1].gain_db == 0.0

    def test_a_mono_bed_sits_on_a_mono_track(self) -> None:
        media = (picture_file(audio_channels=2), sound_file(audio_channels=1))

        items, _ = plan_items(stereo_plan(media=media), {}, {})

        assert (items[1].channels, items[1].layout) == (1, "mono")

    def test_a_muted_take_does_not_play(self) -> None:
        plan = stereo_plan(segments=(shot_segment(muted=True), gap_segment()))

        items, left_out = plan_items(plan, {}, {})

        assert ([each.label for each in items], left_out) == (["A2@0:bed"], ())

    def test_a_file_of_unknown_channels_is_left_out(self) -> None:
        items, left_out = plan_items(make_plan(), {}, {})

        assert (items, [each.label for each in left_out]) == ((), ["A1@0:s01", "A2@0:bed"])
        assert left_out[0].reason == (
            "the channel count of its file or the layout of its track is unknown"
        )

    def test_a_rate_without_whole_samples_per_frame_is_rounded_and_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)
        bed = bed_stem(start_frame=1, source_out=191)
        plan = stereo_plan(project=project(audio_rate=44100), stems=(bed,))

        items, _ = plan_items(plan, {}, {})

        # 1837.5 and 350962.5 samples, rounded half to even.
        assert (items[1].start, items[1].length) == (1838, 350962)
        assert "44100 Hz holds no whole number of samples per frame at 24 fps" in caplog.text

    def test_only_a_plan_is_read(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan, got 'plan'"):
            plan_items("plan", {}, {})  # type: ignore[arg-type]


class TestFfmpegDecoder:
    def test_the_window_is_cut_in_samples_after_the_resample(self) -> None:
        command = decode_command(item(source_start=48000, length=96000), 48000, Path("/t/0.f32"))

        assert command == [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-i",
            "/m/take.wav",
            "-map",
            "0:a:0",
            "-af",
            "aresample=48000,atrim=start_sample=48000:end_sample=144000",
            "-f",
            "f32le",
            "/t/0.f32",
        ]

    def test_a_failed_run_names_the_file(self, tmp_path: Path) -> None:
        def broken(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
            raise subprocess.CalledProcessError(1, "ffmpeg", b"", b"moov atom not found")

        with pytest.raises(SumError, match=r"cannot decode its window of take\.wav: .*moov atom"):
            FfmpegDecoder(broken).decode(item(), 48000, tmp_path / "0.f32")

    @pytest.mark.parametrize(
        ("options", "said"),
        [({"run": "ffmpeg"}, "run must be callable"), ({"timeout_s": 0}, "timeout_s must be")],
        ids=["runner", "time-limit"],
    )
    def test_the_decoder_needs_a_runner_and_a_time_limit(
        self, options: dict[str, Any], said: str
    ) -> None:
        with pytest.raises(ValueError, match=said):
            FfmpegDecoder(**options)


@pytest.fixture(scope="module")
def ramp_wav(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Samples]:
    """Two seconds of float stereo at 48 kHz whose samples are all different."""
    at = np.arange(96000) / 96000
    samples = np.column_stack([at, -at]).astype(np.float32).astype(np.float64)
    path = tmp_path_factory.mktemp("sum") / "ramp.wav"
    soundfile.write(path, samples, 48000, subtype="FLOAT")
    return path, samples


@requires_ffmpeg
class TestRealFfmpeg:
    def test_the_decoded_window_is_the_file_sample_for_sample(
        self, ramp_wav: tuple[Path, Samples]
    ) -> None:
        path, samples = ramp_wav
        window = item(path=path, start=0, source_start=24000, length=48000)

        with summed([window], 48000, FfmpegDecoder()) as found:
            sound = found.block(0, 48000)

        inner = slice(EDGE_RAMP_SAMPLES, 48000 - EDGE_RAMP_SAMPLES)
        assert np.array_equal(sound[inner], samples[24000:72000][inner])

    def test_a_file_at_another_rate_is_resampled_to_the_mix_rate(
        self, ramp_wav: tuple[Path, Samples], caplog: pytest.LogCaptureFixture
    ) -> None:
        path, _ = ramp_wav
        caplog.set_level(logging.WARNING, logger=LOGGER)

        with summed([item(path=path, length=44100)], 44100, FfmpegDecoder()) as found:
            near_end = float(found.block(44000, 1)[0, 0])

        # The file holds t/2 at t seconds, so 44000 samples at 44.1 kHz read about 0.499.
        assert near_end == pytest.approx(44000 / 88200, abs=1e-3)
        assert caplog.text == ""

    def test_a_missing_file_is_left_out_and_named(self, tmp_path: Path) -> None:
        with summed([item(path=tmp_path / "gone.wav")], 48000, FfmpegDecoder()) as found:
            assert found.not_modelled[0].reason.startswith("cannot decode its window of gone.wav")
