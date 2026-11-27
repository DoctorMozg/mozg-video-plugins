"""The master sound check: block sums against windows, the judgement, and the ffmpeg reader."""

from __future__ import annotations

import math
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from dvrkit.audio_measure import SILENCE_DB, Audio
from dvrkit.conform_manifest import LoudnessTarget
from dvrkit.deliver import VERTICAL_1080X1920_30, DeliveryError, Loudness, MediaFacts
from dvrkit.deliver_run import Deliverer
from dvrkit.master_sound import (
    CLIP_RUN,
    FULL_SCALE,
    FfmpegSound,
    MasterSound,
    SoundReadError,
    SoundReading,
    SoundWindow,
    WindowReading,
    judge,
    off_target,
)
from dvrkit.probe_rules import QcFinding
from media_files import requires_ffmpeg
from render_docs import good_master, timeline_facts

# Four samples a second keep every block boundary in reach of a hand-written case.
RATE = 4
FACTS = replace(good_master(timeline_facts()), sample_rate=RATE)
MASTER = Path("/renders/m.mov")
QUIET_PEAK = -3.0
HALF = 0.5
# A two-channel signal with a side of exactly HALF: left +HALF, right -HALF.
WIDE = np.array([HALF, -HALF])
NARROW = np.array([HALF, HALF])
SILENT = np.array([0.0, 0.0])
HOT = np.array([FULL_SCALE, 0.0])


def sound(*runs: tuple[np.ndarray[Any, Any], int]) -> Audio:
    """Samples in runs of (frame, count): `sound((WIDE, 8), (SILENT, 4))` is 3 s at 4 Hz."""
    samples: Audio = np.concatenate([np.tile(frame, (count, 1)) for frame, count in runs])
    return samples.astype(np.float64)


@dataclass
class HeldSound:
    """A reader over samples in memory, cut into the blocks the check asks for."""

    samples: Audio
    asked: list[int] = field(default_factory=list)

    @contextmanager
    def blocks(self, path: Path, block_samples: int) -> Iterator[Iterator[Audio]]:
        self.asked.append(block_samples)
        cuts = range(0, len(self.samples), block_samples)
        yield iter([self.samples[start : start + block_samples] for start in cuts])


@dataclass
class HeardBlocks:
    """A sink that keeps each block it is handed, with its offset."""

    blocks: list[tuple[int, Audio]] = field(default_factory=list)

    def feed(self, block: Audio, offset: int) -> None:
        self.blocks.append((offset, block.copy()))


def meter(peak: float = QUIET_PEAK, integrated: float = -14.0) -> Callable[[Path], Loudness]:
    return lambda path: Loudness(integrated=integrated, true_peak=peak)


def measured(samples: Audio, *windows: SoundWindow, block_seconds: int = 1) -> SoundReading:
    return MasterSound(HeldSound(samples), meter(), block_seconds).measure(MASTER, FACTS, windows)


def checked(samples: Audio, *windows: SoundWindow, peak: float = QUIET_PEAK) -> list[QcFinding]:
    return MasterSound(HeldSound(samples), meter(peak)).check(MASTER, FACTS, windows)


def codes(findings: list[QcFinding]) -> list[tuple[str, str]]:
    return [(finding.level, finding.code) for finding in findings]


def reading_of(*windows: WindowReading, runs: int = 0, first: int | None = None) -> SoundReading:
    return SoundReading(samples=40, rate=RATE, windows=windows, clip_runs=runs, first_clip=first)


SONG = SoundWindow("song", 0.0, 2.0, stereo=True)
VOICE = SoundWindow("voice", 1.0, 3.0)


class TestWindows:
    @pytest.mark.parametrize(
        ("label", "start", "end", "stereo", "says"),
        [
            ("", 0.0, 1.0, False, "label"),
            ("a", -1.0, 1.0, False, "start_s must be a finite number"),
            ("a", math.nan, 1.0, False, "start_s must be a finite number"),
            ("a", 0.0, math.inf, False, "end_s must be a finite number"),
            ("a", True, 1.0, False, "start_s must be a finite number"),
            ("a", 1.0, 1.0, False, "must end after it starts"),
            ("a", 2.0, 1.0, False, "must end after it starts"),
            ("a", 0.0, 1.0, 1, "stereo must be True or False"),
        ],
    )
    def test_a_bad_window_is_refused(
        self, label: str, start: float, end: float, stereo: bool, says: str
    ) -> None:
        with pytest.raises(ValueError, match=says):
            SoundWindow(label, start, end, stereo)

    def test_whole_seconds_are_kept_as_floats(self) -> None:
        window = SoundWindow("a", 1, 2)
        assert (type(window.start_s), type(window.end_s)) == (float, float)


class TestMeasure:
    def test_a_stereo_stem_keeps_its_side(self) -> None:
        reading = measured(sound((WIDE, 8)), SONG)
        assert reading.windows == (WindowReading(SONG, 8, False, 10 * math.log10(HALF**2)),)

    def test_a_folded_stem_has_a_silent_side(self) -> None:
        assert measured(sound((NARROW, 8)), SONG).windows[0].side_db == SILENCE_DB

    def test_silence_counts_only_when_the_whole_window_is_zero(self) -> None:
        reading = measured(sound((WIDE, 4), (SILENT, 8)), SONG, VOICE)
        assert [window.silent for window in reading.windows] == [False, True]

    def test_a_window_past_the_end_counts_only_what_the_master_holds(self) -> None:
        reading = measured(sound((WIDE, 6)), SoundWindow("tail", 1.0, 10.0))
        assert (reading.samples, reading.windows[0].heard) == (6, 2)

    def test_a_window_shorter_than_a_sample_covers_the_sample_it_starts_in(self) -> None:
        assert measured(sound((WIDE, 6)), SoundWindow("tick", 1.0, 1.1)).windows[0].heard == 1

    def test_a_window_wholly_past_the_end_is_not_heard(self) -> None:
        assert measured(sound((WIDE, 6)), SoundWindow("late", 5.0, 6.0)).windows[0].heard == 0

    @pytest.mark.parametrize("block_seconds", [1, 3, 100])
    def test_the_reading_does_not_depend_on_the_blocks(self, block_seconds: int) -> None:
        samples = sound((WIDE, 3), (HOT, 3), (NARROW, 5), (SILENT, 4), (HOT, 2), (WIDE, 3))
        assert measured(samples, SONG, VOICE, block_seconds=block_seconds) == measured(
            samples, SONG, VOICE, block_seconds=1000
        )

    def test_blocks_are_asked_for_by_whole_seconds_of_the_master(self) -> None:
        held = HeldSound(sound((WIDE, 8)))
        MasterSound(held, meter(), block_seconds=3).measure(MASTER, FACTS, [SONG])
        assert held.asked == [3 * RATE]

    @pytest.mark.parametrize(
        ("facts", "says"),
        [
            (replace(FACTS, channels=1), r"^m\.mov has 1 channel\(s\) at 4 Hz; only 2-channel"),
            (replace(FACTS, channels=6), r"^m\.mov has 6 channel\(s\)"),
            (replace(FACTS, sample_rate=0), r"^m\.mov has 2 channel\(s\) at 0 Hz"),
        ],
    )
    def test_another_layout_is_never_read(self, facts: MediaFacts, says: str) -> None:
        held = HeldSound(sound((WIDE, 8)))
        with pytest.raises(SoundReadError, match=says):
            MasterSound(held, meter()).measure(MASTER, facts, [SONG])
        assert held.asked == []

    @pytest.mark.parametrize("block_seconds", [1, 3])
    def test_each_sink_is_handed_every_block_at_the_sample_it_starts(
        self, block_seconds: int
    ) -> None:
        samples = sound((WIDE, 5), (HOT, 6), (NARROW, 3))
        sinks = [HeardBlocks(), HeardBlocks()]

        MasterSound(HeldSound(samples), meter(), block_seconds).measure(
            MASTER, FACTS, [SONG], sinks
        )

        step = block_seconds * RATE
        for sink in sinks:
            assert [offset for offset, _ in sink.blocks] == list(range(0, len(samples), step))
            assert np.array_equal(np.concatenate([block for _, block in sink.blocks]), samples)

    def test_a_sink_without_feed_is_refused_before_the_read(self) -> None:
        held = HeldSound(sound((WIDE, 8)))
        with pytest.raises(ValueError, match="sinks must each have a feed method"):
            MasterSound(held, meter()).measure(MASTER, FACTS, [SONG], [object()])  # type: ignore[list-item]
        assert held.asked == []

    def test_windows_must_be_sound_windows(self) -> None:
        with pytest.raises(ValueError, match="windows must be SoundWindow values"):
            MasterSound(HeldSound(sound((WIDE, 8))), meter()).measure(
                MASTER,
                FACTS,
                [(0.0, 1.0)],  # type: ignore[list-item]
            )


class TestClipRuns:
    @pytest.mark.parametrize(
        ("samples", "runs", "first"),
        [
            (sound((WIDE, 2), (HOT, CLIP_RUN - 1), (WIDE, 2)), 0, None),
            (sound((WIDE, 2), (HOT, CLIP_RUN), (WIDE, 2)), 1, 2),
            (sound((WIDE, 3), (HOT, 2), (WIDE, 1)), 0, None),
            # Samples 3 to 5 straddle the first block boundary at 4.
            (sound((WIDE, 3), (HOT, 3), (WIDE, 2)), 1, 3),
            (sound((WIDE, 1), (HOT, 10), (WIDE, 1)), 1, 1),
            (sound((WIDE, 5), (HOT, 3)), 1, 5),
            (sound((HOT, 3), (WIDE, 1), (HOT, 4)), 2, 0),
            (sound((-HOT, 3), (WIDE, 1)), 1, 0),
            (sound((np.array([FULL_SCALE, -FULL_SCALE]), 3)), 2, 0),
        ],
        ids=[
            "short",
            "one",
            "short at a boundary",
            "across a boundary",
            "across three blocks",
            "at the end",
            "two",
            "negative",
            "both channels",
        ],
    )
    def test_runs_at_full_scale(self, samples: Audio, runs: int, first: int | None) -> None:
        reading = measured(samples)
        assert (reading.clip_runs, reading.first_clip) == (runs, first)

    def test_a_loud_sample_below_full_scale_is_no_clip(self) -> None:
        assert measured(sound((np.array([0.9999, 0.0]), 9))).clip_runs == 0


class TestJudge:
    def test_a_silent_window_fails_and_names_its_span(self) -> None:
        findings = judge(reading_of(WindowReading(VOICE, 8, True, SILENCE_DB)), QUIET_PEAK)
        assert findings == [
            QcFinding(
                "fail", "silent_window", "the master is digital silence over voice (1.000-3.000 s)"
            )
        ]

    def test_a_folded_stereo_stem_fails(self) -> None:
        findings = judge(reading_of(WindowReading(SONG, 8, False, SILENCE_DB)), QUIET_PEAK)
        assert codes(findings) == [("fail", "stereo_lost")]
        assert "song (0.000-2.000 s)" in findings[0].message

    @pytest.mark.parametrize(
        "window",
        [
            WindowReading(SONG, 8, False, -6.0),
            WindowReading(VOICE, 8, False, SILENCE_DB),
            WindowReading(SONG, 0, True, SILENCE_DB),
        ],
        ids=["wide stereo", "mono stem", "not heard"],
    )
    def test_nothing_is_wrong(self, window: WindowReading) -> None:
        assert judge(reading_of(window), QUIET_PEAK) == []

    def test_a_silent_stereo_window_is_reported_once_as_silence(self) -> None:
        findings = judge(reading_of(WindowReading(SONG, 8, True, SILENCE_DB)), QUIET_PEAK)
        assert codes(findings) == [("fail", "silent_window")]

    @pytest.mark.parametrize(
        ("peak", "runs", "first", "message"),
        [
            (0.04, 0, None, "the true peak is +0.0 dBTP, above 0 dBTP"),
            (0.3, 0, None, "the true peak is +0.3 dBTP, above 0 dBTP"),
            (-1.0, 2, 6, "2 run(s) of 3 or more samples sit at full scale, the first at 1.500 s"),
            (
                1.0,
                1,
                0,
                "the true peak is +1.0 dBTP, above 0 dBTP; "
                "1 run(s) of 3 or more samples sit at full scale, the first at 0.000 s",
            ),
        ],
    )
    def test_a_clip_only_warns(
        self, peak: float, runs: int, first: int | None, message: str
    ) -> None:
        assert judge(reading_of(runs=runs, first=first), peak) == [
            QcFinding("warn", "clipping", message)
        ]

    @pytest.mark.parametrize("peak", [0.0, -0.3, -math.inf])
    def test_a_peak_up_to_0_dbtp_is_no_clip(self, peak: float) -> None:
        assert judge(reading_of(), peak) == []

    @pytest.mark.parametrize("peak", [math.nan, math.inf, "0", None, True])
    def test_a_peak_that_is_no_reading_is_refused(self, peak: object) -> None:
        with pytest.raises(ValueError, match="the true peak must be a number of dBTP"):
            judge(reading_of(), peak)  # type: ignore[arg-type]

    def test_only_a_reading_is_judged(self) -> None:
        with pytest.raises(ValueError, match="the reading must be a SoundReading"):
            judge({}, QUIET_PEAK)  # type: ignore[arg-type]


class TestLoudnessTarget:
    @pytest.mark.parametrize(("integrated", "peak"), [(-14.0, -3.0), (-15.0, -1.0), (-13.0, -2.0)])
    def test_a_master_within_1_lu_and_under_the_ceiling_is_on_target(
        self, integrated: float, peak: float
    ) -> None:
        assert off_target(Loudness(integrated, peak), LoudnessTarget(-14.0, -1.0)) is None

    def test_a_master_3_lu_off_its_target_is_flagged(self) -> None:
        found = off_target(Loudness(-17.0, -3.0), LoudnessTarget(-14.0))

        assert found == QcFinding(
            "warn",
            "loudness_off_target",
            "the master measures -17.0 LUFS against the target of -14 LUFS, -3.0 LU (allowed 1)",
        )

    def test_a_peak_over_the_targets_ceiling_is_flagged_with_the_loudness(self) -> None:
        found = off_target(Loudness(-11.0, -0.4), LoudnessTarget(-14.0, -1.0))

        assert found is not None
        assert found.message == (
            "the master measures -11.0 LUFS against the target of -14 LUFS, +3.0 LU (allowed 1); "
            "the true peak is -0.4 dBTP, above the target's -1 dBTP"
        )

    def test_a_target_without_a_ceiling_leaves_the_peak_to_the_clip_check(self) -> None:
        assert off_target(Loudness(-14.0, -0.1), LoudnessTarget(-14.0)) is None


class TestCheck:
    def test_a_check_hands_its_blocks_to_the_sinks(self) -> None:
        samples = sound((WIDE, 8))
        sink = HeardBlocks()

        MasterSound(HeldSound(samples), meter()).check(MASTER, FACTS, [SONG], [sink])

        assert np.array_equal(np.concatenate([block for _, block in sink.blocks]), samples)

    def test_judges_the_measured_sound_with_the_measured_peak(self) -> None:
        gap = SoundWindow("gap", 2.0, 4.0)
        findings = checked(sound((NARROW, 8), (SILENT, 8)), SONG, gap, peak=0.5)
        assert codes(findings) == [
            ("fail", "stereo_lost"),
            ("fail", "silent_window"),
            ("warn", "clipping"),
        ]

    def test_a_target_adds_its_finding_after_the_others_and_none_leaves_them_alone(self) -> None:
        check = MasterSound(HeldSound(sound((WIDE, 8))), meter(integrated=-17.0))

        alone = check.check(MASTER, FACTS, [SONG])
        aimed = check.check(MASTER, FACTS, [SONG], target=LoudnessTarget(-14.0))

        assert (codes(alone), codes(aimed)) == ([], [("warn", "loudness_off_target")])

    def test_a_target_that_is_no_target_is_refused(self) -> None:
        check = MasterSound(HeldSound(sound((WIDE, 8))), meter())
        with pytest.raises(ValueError, match="the target must be a LoudnessTarget or None"):
            check.check(MASTER, FACTS, [SONG], target=-14.0)  # type: ignore[arg-type]

    def test_a_meter_that_fails_leaves_the_sound_unjudged(self) -> None:
        def broken(path: Path) -> Loudness:
            raise DeliveryError("ebur128 printed no summary")

        check = MasterSound(HeldSound(sound((WIDE, 8))), broken)
        with pytest.raises(
            SoundReadError, match=r"^cannot measure the true peak of m\.mov: ebur128"
        ):
            check.check(MASTER, FACTS, [SONG])

    @pytest.mark.parametrize(
        ("sound_reader", "loudness", "seconds", "says"),
        [
            (object(), meter(), 1, "a block reader and a loudness meter"),
            (HeldSound(sound((WIDE, 1))), None, 1, "a block reader and a loudness meter"),
            (HeldSound(sound((WIDE, 1))), meter(), 0, "the block length in seconds"),
        ],
    )
    def test_construction_is_checked(
        self, sound_reader: object, loudness: object, seconds: int, says: str
    ) -> None:
        with pytest.raises(ValueError, match=says):
            MasterSound(sound_reader, loudness, seconds)  # type: ignore[arg-type]


def stand_in(program: str) -> Callable[..., subprocess.Popen[bytes]]:
    """Starts a small Python program where ffmpeg would run, with the same pipes."""

    def spawn(command: list[str], **pipes: Any) -> subprocess.Popen[bytes]:  # noqa: ANN401
        return subprocess.Popen([sys.executable, "-c", program], **pipes)

    return spawn


def read_all(reader: FfmpegSound, path: Path, block_samples: int = 4) -> list[Audio]:
    with reader.blocks(path, block_samples) as blocks:
        return list(blocks)


class TestStandIns:
    def test_a_silent_program_is_stopped_at_the_time_limit(self) -> None:
        reader = FfmpegSound(spawn=stand_in("import time; time.sleep(30)"), block_timeout_s=0.3)
        with pytest.raises(
            SoundReadError, match=r"^ffmpeg gave no sound within 0.3 s for the sound"
        ):
            read_all(reader, MASTER)

    def test_a_cut_sample_is_refused(self) -> None:
        reader = FfmpegSound(spawn=stand_in("import sys; sys.stdout.buffer.write(bytes(12))"))
        with pytest.raises(SoundReadError, match=r"12 bytes of the sound of m\.mov, not a whole"):
            read_all(reader, MASTER)

    def test_a_failure_gives_the_last_lines_of_the_complaint(self) -> None:
        program = "import sys; sys.stderr.write('one\\ntwo\\nthree\\nfour\\n'); sys.exit(1)"
        reader = FfmpegSound(spawn=stand_in(program))
        with pytest.raises(
            SoundReadError, match=r"decode the sound of m\.mov: two \| three \| four$"
        ):
            read_all(reader, MASTER)

    def test_a_failure_after_a_cut_block_names_ffmpeg_s_reason(self) -> None:
        program = (
            "import sys; sys.stdout.buffer.write(bytes(12)); sys.stderr.write('boom'); sys.exit(1)"
        )
        with pytest.raises(SoundReadError, match=r"could not decode the sound of m\.mov: boom$"):
            read_all(FfmpegSound(spawn=stand_in(program)), MASTER)

    def test_a_program_that_cannot_start_is_named(self) -> None:
        def missing(command: list[str], **pipes: Any) -> subprocess.Popen[bytes]:  # noqa: ANN401
            raise FileNotFoundError(2, "No such file or directory", "ffmpeg")

        with pytest.raises(SoundReadError, match=r"^cannot start ffmpeg for m\.mov: "):
            read_all(FfmpegSound(spawn=missing), MASTER)

    def test_full_blocks_then_the_rest(self) -> None:
        # Ten stereo samples of zeros in blocks of four: 4, 4 and 2.
        program = "import sys; sys.stdout.buffer.write(bytes(80))"
        blocks = read_all(FfmpegSound(spawn=stand_in(program)), MASTER)
        assert [block.shape for block in blocks] == [(4, 2), (4, 2), (2, 2)]

    @pytest.mark.parametrize(
        ("options", "says"),
        [
            ({"spawn": None}, "spawn and timer must be callable"),
            ({"timer": 5}, "spawn and timer must be callable"),
            ({"block_timeout_s": 0}, "the block time limit in seconds"),
        ],
    )
    def test_construction_is_checked(self, options: dict[str, object], says: str) -> None:
        with pytest.raises(ValueError, match=says):
            FfmpegSound(**options)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("path", "size", "says"),
        [("m.mov", 4, "the path must be a Path"), (MASTER, 0, "the block size in samples")],
    )
    def test_a_bad_call_is_refused(self, path: object, size: int, says: str) -> None:
        with pytest.raises(ValueError, match=says):
            read_all(FfmpegSound(spawn=stand_in("pass")), path, size)  # type: ignore[arg-type]


def make_wav(folder: Path, expressions: str, seconds: float = 1.0) -> Path:
    """A 48 kHz 24-bit WAV from ffmpeg's expression source, one expression per channel."""
    path = folder / "sound.wav"
    source = f"aevalsrc=exprs={expressions}:s=48000:d={seconds}"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source]
    subprocess.run([*command, "-c:a", "pcm_s24le", str(path)], check=True, timeout=60)
    return path


def wav_facts(channels: int = 2) -> MediaFacts:
    return replace(FACTS, sample_rate=48000, channels=channels)


@requires_ffmpeg
class TestRealFfmpeg:
    def test_decodes_both_channels_exactly(self, tmp_path: Path) -> None:
        wav = make_wav(tmp_path, "0.5|-0.25")
        blocks = read_all(FfmpegSound(), wav, block_samples=20_000)
        assert [len(block) for block in blocks] == [20_000, 20_000, 8_000]
        assert np.array_equal(np.unique(np.concatenate(blocks), axis=0), [[0.5, -0.25]])

    def test_a_folded_stem_and_a_hot_tail_on_a_real_file(self, tmp_path: Path) -> None:
        wav = make_wav(
            tmp_path,
            "if(lt(t\\,0.5)\\,0.3*sin(2*PI*440*t)\\,1.5)|if(lt(t\\,0.5)\\,0.3*sin(2*PI*440*t)\\,0)",
        )
        check = MasterSound(FfmpegSound(), Deliverer(VERTICAL_1080X1920_30).measure_loudness)
        findings = check.check(wav, wav_facts(), [SoundWindow("song", 0.0, 0.5, stereo=True)])
        assert codes(findings) == [("fail", "stereo_lost"), ("warn", "clipping")]

    def test_a_missing_file_gives_ffmpeg_s_reason(self, tmp_path: Path) -> None:
        with pytest.raises(SoundReadError, match="No such file or directory"):
            read_all(FfmpegSound(), tmp_path / "gone.wav")
