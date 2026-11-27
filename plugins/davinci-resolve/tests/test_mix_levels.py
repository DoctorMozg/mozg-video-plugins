"""The level of a clip over its played window: body, burst, true peak and loudness range."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from dvrkit.mix_levels import (
    BURST_LU,
    FfmpegLevels,
    ItemLevels,
    LevelError,
    Window,
    meter_command,
    parse_levels,
)
from media_files import requires_ffmpeg

# The lines below copy the layout ffmpeg 6.1.1 printed for ebur128 with framelog=info.
SILENT_BLOCK = -120.7
WARM_UP = (SILENT_BLOCK,) * 3
TAKE = Path("/work/media/s04.mov")
MAKE_TIMEOUT_S = 60


def block_line(at: float, momentary: float) -> str:
    level = "-inf" if momentary == float("-inf") else f"{momentary:.1f}"
    return (
        f"[Parsed_ebur128_2 @ 0x5aa66a958580] t: {at - 0.00002:<10g} TARGET:-23 LUFS    "
        f"M:{level:>6} S:-120.7     I: -70.0 LUFS       LRA:   0.0 LU  "
        "FTPK: -41.1 -41.1 dBFS  TPK: -41.1 -41.1 dBFS"
    )


def summary(integrated: str = "-41.1", lra: str = "0.0", peak: str = "-41.1") -> str:
    return (
        "[Parsed_ebur128_2 @ 0x5aa66a958580] Summary:\n\n"
        f"  Integrated loudness:\n    I:         {integrated} LUFS\n    Threshold: -51.1 LUFS\n\n"
        f"  Loudness range:\n    LRA:         {lra} LU\n    Threshold:   0.0 LUFS\n"
        "    LRA low:     0.0 LUFS\n    LRA high:    0.0 LUFS\n\n"
        f"  True peak:\n    Peak:      {peak} dBFS\n"
    )


def log_of(momentary: Sequence[float], **closing: str) -> str:
    """One block per 100 ms from the window start, then the summary."""
    blocks = [block_line(round((n + 1) / 10, 1), level) for n, level in enumerate(momentary)]
    return "\n".join([*blocks, summary(**closing)])


# The quiet take with a late burst, as measured: 24 blocks at -54.0, then four rising ones.
BURST_LOG = log_of(
    (*WARM_UP, *(-54.0,) * 24, -20.0, -17.0, -15.2, -14.0),
    integrated="-16.0",
    lra="21.2",
    peak="-14.0",
)


def levels(**changes: Any) -> ItemLevels:  # noqa: ANN401
    fields: dict[str, Any] = {"measured_s": 3.0, "integrated": -20.0, "median_momentary": -20.0}
    return ItemLevels(**{**fields, **changes})


class TestBodyAndBurst:
    def test_a_quiet_take_with_a_late_burst_is_bursty_and_its_body_is_the_quiet_part(
        self,
    ) -> None:
        found = parse_levels(BURST_LOG)

        assert found == ItemLevels(
            measured_s=3.1,
            integrated=-16.0,
            median_momentary=-54.0,
            loudest_momentary=-14.0,
            loudest_at_s=3.1,
            true_peak=-14.0,
        )
        assert (found.burst_lu, found.bursty, found.body) == (38.0, True, -54.0)

    def test_a_steady_take_sets_its_gain_from_the_integrated_level(self) -> None:
        found = parse_levels(log_of((*WARM_UP, -41.1, -41.3, -40.9)))

        assert (found.median_momentary, found.bursty, found.body) == (-41.1, False, -41.1)

    @pytest.mark.parametrize(
        ("integrated", "bursty"),
        [(-20.0 + BURST_LU, False), (-20.0 + BURST_LU + 0.1, True)],
        ids=["at-the-line", "past-it"],
    )
    def test_a_burst_counts_only_past_the_line(self, integrated: float, bursty: bool) -> None:
        assert levels(integrated=integrated).bursty is bursty

    @pytest.mark.parametrize(
        "changes",
        [{"integrated": None}, {"median_momentary": None}],
        ids=["no-integrated", "no-body"],
    )
    def test_a_level_the_meter_did_not_find_has_no_burst(self, changes: dict[str, Any]) -> None:
        found = levels(**changes)

        assert (found.burst_lu, found.bursty) == (None, False)

    def test_blocks_at_or_under_the_gate_stay_out_of_the_median(self) -> None:
        found = parse_levels(log_of((*WARM_UP, -70.0, -75.0, -69.9, -30.0, -31.0)))

        assert found.median_momentary == -31.0

    def test_the_first_of_two_equal_loudest_blocks_names_the_burst(self) -> None:
        found = parse_levels(log_of((*WARM_UP, -30.0, -12.0, -12.0)))

        assert (found.loudest_momentary, found.loudest_at_s) == (-12.0, 0.5)


class TestRangeAndSilence:
    @pytest.mark.parametrize(
        ("blocks", "loudness_range"), [(99, None), (100, 21.2)], ids=["9.9-s", "10-s"]
    )
    def test_the_loudness_range_is_read_only_from_ten_seconds(
        self, blocks: int, loudness_range: float | None
    ) -> None:
        found = parse_levels(log_of((-30.0,) * blocks, lra="21.2"))

        assert found.loudness_range == loudness_range

    def test_a_silent_window_has_no_level_and_no_peak(self) -> None:
        found = parse_levels(log_of((SILENT_BLOCK,) * 10, integrated="-70.0", peak="-inf"))

        assert found == ItemLevels(measured_s=1.0)
        assert (found.bursty, found.body) == (False, None)

    def test_a_window_past_the_end_of_the_sound_ignores_the_peak_of_the_empty_summary(
        self,
    ) -> None:
        assert parse_levels(summary(integrated="-70.0", peak="0.0")) == ItemLevels(measured_s=0.0)

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            ("\n".join([block_line(0.1, -30.0)] * 3), "printed no summary"),
            (log_of((-30.0,)).replace("I:", "X:"), "states no integrated loudness"),
            (log_of((-30.0,)).replace("Peak:", "Top:"), "states no true peak"),
            (log_of((-30.0,) * 100).replace("LRA:  ", "Range:"), "states no loudness range"),
        ],
        ids=["no-summary", "no-integrated", "no-peak", "no-range"],
    )
    def test_a_log_without_what_it_must_state_is_refused(self, text: str, said: str) -> None:
        with pytest.raises(LevelError, match=said):
            parse_levels(text)

    def test_a_log_that_is_not_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the ebur128 log must be a text"):
            parse_levels(b"Summary:")  # type: ignore[arg-type]


class TestValues:
    @pytest.mark.parametrize(
        ("start", "duration", "said"),
        [
            (-0.1, 1.0, "start_s must be"),
            (0.0, 0.0, "duration_s must be a positive number"),
            (float("nan"), 1.0, "start_s must be"),
            (0.0, True, "duration_s must be a positive number"),
        ],
        ids=["negative-start", "empty", "nan", "bool"],
    )
    def test_a_window_needs_a_start_and_a_length(
        self, start: float, duration: float, said: str
    ) -> None:
        with pytest.raises(ValueError, match=said):
            Window(TAKE, start, duration)

    def test_a_window_needs_a_path(self) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            Window("/work/a.mov", 0.0, 1.0)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "changes",
        [{"measured_s": -1.0}, {"true_peak": float("inf")}, {"loudness_range": "5"}],
        ids=["negative-length", "infinite-peak", "text-range"],
    )
    def test_levels_must_be_finite_numbers(self, changes: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="must be"):
            levels(**changes)


class Recorded:
    """A runner that answers like subprocess.run and keeps what it was asked."""

    def __init__(self, answer: Callable[[], subprocess.CompletedProcess[bytes]]) -> None:
        self.calls: list[tuple[tuple[str, ...], float]] = []
        self._answer = answer

    def __call__(
        self,
        argv: tuple[str, ...],
        **options: Any,  # noqa: ANN401
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((argv, options["timeout"]))
        return self._answer()


def answering(log: str) -> Recorded:
    return Recorded(lambda: subprocess.CompletedProcess((), 0, b"", log.encode()))


def failing(error: Exception) -> Recorded:
    def fail() -> subprocess.CompletedProcess[bytes]:
        raise error

    return Recorded(fail)


class TestMeter:
    def test_the_window_is_cut_out_before_the_meter_and_timed_from_its_start(self) -> None:
        window = Window(TAKE, 0.708333, 3.291667)

        assert meter_command(window) == [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-nostats",
            "-i",
            "/work/media/s04.mov",
            "-map",
            "0:a:0",
            "-af",
            "atrim=start=0.708333:duration=3.291667,asetpts=PTS-STARTPTS,"
            "ebur128=peak=true:framelog=info",
            "-f",
            "null",
            "-",
        ]

    def test_a_measure_runs_that_command_under_the_time_limit_and_reads_its_log(self) -> None:
        run = answering(BURST_LOG)
        window = Window(TAKE, 0.2, 3.2)

        found = FfmpegLevels(run, timeout_s=7.0).measure(window)

        assert run.calls == [(tuple(meter_command(window)), 7.0)]
        assert found.bursty

    def test_a_file_without_sound_is_named(self) -> None:
        refusal = "Failed to set value '0:a:0' for option 'map': Invalid argument"
        run = failing(subprocess.CalledProcessError(1, "ffmpeg", b"", refusal.encode()))

        with pytest.raises(LevelError, match=r"^s04\.mov has no audio stream to meter$"):
            FfmpegLevels(run).measure(Window(TAKE, 0.0, 1.0))

    @pytest.mark.parametrize(
        ("error", "said"),
        [
            (subprocess.TimeoutExpired("ffmpeg", 120.0), "could not run"),
            (OSError("no such program"), "could not run"),
            (subprocess.CalledProcessError(1, "ffmpeg", b"", b"moov atom not found"), "moov atom"),
        ],
        ids=["hang", "missing", "broken-file"],
    )
    def test_any_other_failure_names_the_window(self, error: Exception, said: str) -> None:
        with pytest.raises(LevelError, match=rf"cannot meter s04\.mov from 0 s for 1 s: .*{said}"):
            FfmpegLevels(failing(error)).measure(Window(TAKE, 0.0, 1.0))

    @pytest.mark.parametrize(
        ("options", "said"),
        [({"run": "ffmpeg"}, "run must be callable"), ({"timeout_s": 0}, "timeout_s must be")],
        ids=["runner", "time-limit"],
    )
    def test_the_meter_needs_a_runner_and_a_time_limit(
        self, options: dict[str, Any], said: str
    ) -> None:
        with pytest.raises(ValueError, match=said):
            FfmpegLevels(**options)

    def test_a_window_must_be_a_window(self) -> None:
        with pytest.raises(ValueError, match="window must be a Window"):
            FfmpegLevels(answering(BURST_LOG)).measure((TAKE, 0.0, 1.0))  # type: ignore[arg-type]


def sound_file(folder: Path, name: str, expression: str, seconds: float) -> Path:
    """A stereo WAV of `expression` (an aevalsrc formula of t) made by ffmpeg."""
    path = folder / name
    source = f"aevalsrc=exprs='{expression}':s=48000:d={seconds}:c=stereo"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source, str(path)]
    subprocess.run(command, check=True, timeout=MAKE_TIMEOUT_S)
    return path


def tone(amplitude: float) -> str:
    return f"{amplitude}*sin(2*PI*1000*t)"


def stepped(seconds: float, before: float, after: float) -> str:
    return f"if(lt(t\\,{seconds})\\,{tone(before)}\\,{tone(after)})"


@pytest.fixture(scope="module")
def sounds(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("levels")
    return {
        "burst": sound_file(folder, "burst.wav", stepped(3.0, 0.002, 0.2), 3.4),
        "steady": sound_file(folder, "steady.wav", tone(0.1), 3.0),
        "long": sound_file(folder, "long.wav", stepped(6.0, 0.01, 0.1), 12.0),
    }


@requires_ffmpeg
class TestRealFfmpeg:
    def test_a_late_burst_over_a_quiet_take_is_bursty(self, sounds: dict[str, Path]) -> None:
        found = FfmpegLevels().measure(Window(sounds["burst"], 0.2, 3.2))

        assert (found.bursty, found.measured_s, found.loudest_at_s) == (True, 3.2, 3.2)
        assert found.body == pytest.approx(-54.0, abs=0.5)

    def test_a_steady_tone_reads_the_same_body_and_integrated_level(
        self, sounds: dict[str, Path]
    ) -> None:
        found = FfmpegLevels().measure(Window(sounds["steady"], 0.0, 3.0))

        assert not found.bursty
        assert found.median_momentary == found.integrated

    def test_a_window_across_the_end_measures_only_the_sound_that_is_there(
        self, sounds: dict[str, Path]
    ) -> None:
        assert FfmpegLevels().measure(Window(sounds["steady"], 2.5, 1.0)).measured_s == 0.5

    def test_a_window_of_twelve_seconds_has_a_loudness_range(self, sounds: dict[str, Path]) -> None:
        found = FfmpegLevels().measure(Window(sounds["long"], 0.0, 12.0))

        assert found.loudness_range == pytest.approx(20.0, abs=1.0)

    def test_a_picture_without_sound_is_refused(self, tmp_path: Path) -> None:
        picture = tmp_path / "still.mp4"
        source = ["-f", "lavfi", "-i", "color=black:s=64x36:d=1", "-c:v", "libx264"]
        command = ["ffmpeg", "-nostdin", "-v", "error", *source, str(picture)]
        subprocess.run(command, check=True, timeout=MAKE_TIMEOUT_S)

        with pytest.raises(LevelError, match="has no audio stream"):
            FfmpegLevels().measure(Window(picture, 0.0, 1.0))
