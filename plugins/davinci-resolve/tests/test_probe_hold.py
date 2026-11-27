"""Held stretches: a footage clip whose picture stops for a while is a hold, not a shot."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from dvrkit.probe import MediaProber
from dvrkit.probe_hold import FreezeReader, longest_hold
from dvrkit.probe_rules import Expectation
from media_files import requires_ffmpeg
from rules_docs import codes

FOOTAGE = Expectation(origin="footage")
ENCODE = ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-frames:v", "72")


def ffmpeg(*args: str) -> None:
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-n", *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr


def held_clip(folder: Path, name: str, held_frames: int) -> Path:
    """A 3 s clip that moves for a second, repeats one frame `held_frames` times, then moves."""
    path = folder / name
    hold = f"loop=loop={held_frames}:size=1:start=24"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24", "-vf", hold, *ENCODE, str(path))
    return path


def panned_clip(folder: Path) -> Path:
    """A static picture seen through a window that slides 6 px a second."""
    path = folder / "pan.mp4"
    still = folder / "big.png"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=1", "-frames:v", "1", str(still))
    pan = "crop=320:240:x='n/4':y=100"
    ffmpeg("-loop", "1", "-framerate", "24", "-i", str(still), "-vf", pan, *ENCODE, str(path))
    return path


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("held")
    return {
        "held_1s": held_clip(folder, "held_1s.mp4", 24),
        "held_02s": held_clip(folder, "held_02s.mp4", 5),
        "pan": panned_clip(folder),
    }


def gate_codes(path: Path, expectation: Expectation) -> list[str]:
    facts = MediaProber(holds=FreezeReader()).probe(path)
    return codes(facts, expectation)


@requires_ffmpeg
class TestHeldStretchOnRealClips:
    def test_a_second_of_one_repeated_picture_is_a_hold(self, clips: dict[str, Path]) -> None:
        assert "hold_not_shot" in gate_codes(clips["held_1s"], FOOTAGE)

    def test_two_tenths_of_a_second_is_a_pause_in_footage(self, clips: dict[str, Path]) -> None:
        assert "hold_not_shot" not in gate_codes(clips["held_02s"], FOOTAGE)

    def test_a_slow_pan_over_a_still_picture_is_footage(self, clips: dict[str, Path]) -> None:
        assert "hold_not_shot" not in gate_codes(clips["pan"], FOOTAGE)

    def test_a_generated_shot_is_not_judged_by_it(self, clips: dict[str, Path]) -> None:
        assert "hold_not_shot" not in gate_codes(clips["held_1s"], Expectation(origin="generated"))

    def test_the_measure_is_the_stretch_in_seconds(self, clips: dict[str, Path]) -> None:
        facts = MediaProber(holds=FreezeReader()).probe(clips["held_1s"])

        assert facts.video is not None
        assert facts.video.longest_hold_s == pytest.approx(1.04, abs=0.1)

    def test_a_prober_without_a_reader_measures_nothing(self, clips: dict[str, Path]) -> None:
        facts = MediaProber().probe(clips["held_1s"])

        assert facts.video is not None
        assert facts.video.longest_hold_s is None
        assert "hold_not_shot" not in codes(facts, FOOTAGE)


class TestReadingTheReport:
    def test_the_longest_of_several_freezes_wins(self) -> None:
        report = (
            "freeze_start: 1\nfreeze_duration: 0.25\nfreeze_end: 1.25\n"
            "freeze_start: 2\nfreeze_duration: 1.5\nfreeze_end: 3.5\n"
        )

        assert longest_hold(report, 5.0) == 1.5

    def test_a_freeze_that_never_ends_runs_to_the_end_of_the_clip(self) -> None:
        assert longest_hold("freeze_start: 1\n", 3.0) == 2.0

    def test_a_report_without_a_freeze_is_no_hold(self) -> None:
        assert longest_hold("frame=1\n", 3.0) == 0.0
