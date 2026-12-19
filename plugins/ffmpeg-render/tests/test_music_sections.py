"""`SectionFinder` on synthetic signals: steps in level and in brightness, each snapped to a
downbeat. Real tracks are checked by hand, see the thresholds' comment in the module."""

from __future__ import annotations

import numpy as np
import pytest
from ffkit.beats import RATE
from ffkit.music_sections import SectionFinder


def tone(seconds: float, amplitude: float = 0.3, pitch: float = 220.0) -> np.ndarray:
    samples: np.ndarray = amplitude * np.sin(
        2 * np.pi * pitch * np.arange(int(seconds * RATE)) / RATE
    )
    return samples


def fade(seconds: float, start: float = 0.3) -> np.ndarray:
    samples: np.ndarray = tone(seconds, 1.0) * np.linspace(start, 0.0005, int(seconds * RATE))
    return samples


def kinds(sound: np.ndarray, downbeats: tuple[float, ...] = ()) -> list[tuple[str, float]]:
    return [(s.kind, s.time_s) for s in SectionFinder().find(sound, downbeats)]


class TestSections:
    def test_a_steady_track_has_none(self) -> None:
        assert kinds(tone(30)) == []

    def test_a_clip_shorter_than_a_few_seconds_has_none(self) -> None:
        assert kinds(tone(5)) == []

    def test_leading_silence_is_not_a_change(self) -> None:
        assert kinds(np.concatenate([np.zeros(2 * RATE), tone(20)])) == []

    def test_a_fade_in_is_not_a_change(self) -> None:
        assert kinds(np.concatenate([fade(3, 0.0005)[::-1], tone(20)])) == []

    def test_a_breakdown_its_return_and_the_outro_come_in_time_order(self) -> None:
        sound = np.concatenate([tone(14), tone(6, 0.02), tone(14), tone(8, 0.02)])
        found = kinds(sound)
        assert [kind for kind, _ in found] == ["breakdown", "drop", "outro"]
        assert [at for _, at in found][:2] == pytest.approx([14.0, 20.0], abs=1.0)
        assert found[2][1] == pytest.approx(34.0, abs=1.0)

    def test_a_level_that_never_returns_is_an_outro_not_a_breakdown(self) -> None:
        found = kinds(np.concatenate([tone(16), tone(10, 0.02)]))
        assert [kind for kind, _ in found] == ["outro"]

    def test_a_change_of_brightness_at_one_level_is_a_timbre_change(self) -> None:
        sound = np.concatenate([tone(12, 0.3, 220), tone(12, 0.3, 3520)])
        (found,) = SectionFinder().find(sound)
        assert found.kind == "timbre change"
        assert found.time_s == pytest.approx(12.0, abs=1.0)
        assert abs(found.step_db) < 1.0

    def test_each_section_is_snapped_to_the_nearest_downbeat(self) -> None:
        sound = np.concatenate([tone(14, 0.03), tone(14, 0.6)])
        (found,) = SectionFinder().find(sound, (2.0, 6.0, 13.6, 14.4, 20.0))
        assert found.kind == "drop"
        assert found.downbeat_s == 14.4 or found.downbeat_s == 13.6
        assert found.landing_s == found.downbeat_s

    def test_without_a_grid_the_measured_time_is_the_landing(self) -> None:
        (found,) = SectionFinder().find(np.concatenate([tone(14, 0.03), tone(14, 0.6)]))
        assert found.downbeat_s is None
        assert found.landing_s == found.time_s

    def test_a_downbeat_farther_than_a_second_is_not_trusted(self) -> None:
        sound = np.concatenate([tone(14, 0.03), tone(14, 0.6)])
        (found,) = SectionFinder().find(sound, (2.0, 20.0))
        assert found.downbeat_s is None
