"""The theme level check of dvr-verify: music metered where no voice covers it, against its file."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from dvrkit.mix_levels import FfmpegLevels, ItemLevels, LevelMeter, Window
from dvrkit.verify_model import THEME_LEVEL, CheckResult, Finding, Level
from dvrkit.verify_theme import LEVEL_TOLERANCE_LU, MIN_STRETCH_S, ThemeLevels, energy_mean
from manifest_docs import Doc, fake_sha256, manifest, shot, stem
from media_files import requires_ffmpeg

THEME_FILE_LUFS = -20.0


class ScriptedMeter:
    """Answers by file name: a file's whole level, and the level of the episode in each window."""

    def __init__(self, files: dict[str, float], episode: Callable[[float, float], float]) -> None:
        self.files = files
        self.episode = episode
        self.windows: list[tuple[str, float, float]] = []

    def measure(self, window: Window) -> ItemLevels:
        name = window.path.name
        if name in self.files:
            return ItemLevels(measured_s=12.0, integrated=self.files[name])
        self.windows.append((name, window.start_s, window.duration_s))
        end = window.start_s + window.duration_s
        return ItemLevels(
            measured_s=window.duration_s, integrated=self.episode(window.start_s, end)
        )


def music(**fields: object) -> Doc:
    base: Doc = {
        "kind": "music",
        "status": "ok",
        "file": "theme.wav",
        "sha256": fake_sha256("1"),
        "duration_s": 12,
    }
    return stem("theme", **{**base, **fields})


def voice(offset_s: float = 4, seconds: float = 3) -> Doc:
    return stem(
        "line",
        status="ok",
        file="line.wav",
        sha256=fake_sha256("2"),
        offset_s=offset_s,
        duration_s=seconds,
    )


def check(tmp_path: Path, document: Doc, meter: LevelMeter) -> CheckResult:
    path = tmp_path / "episode.manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return ThemeLevels(meter).check(tmp_path / "episode.mov", path)


def film(*stems: Doc) -> Doc:
    return manifest([shot("s1", 1, planned_s=12)], list(stems))


class TestWhichStretchesAreMetered:
    def test_the_stretches_under_a_voice_are_left_out(self, tmp_path: Path) -> None:
        meter = ScriptedMeter({"theme.wav": -20.0, "line.wav": -16.0}, lambda start, end: -20.0)

        result = check(tmp_path, film(music(), voice()), meter)

        assert meter.windows == [("episode.mov", 0.0, 4.0), ("episode.mov", 7.0, 5.0)]
        assert result.findings[0].level == Level.PASS

    def test_a_stretch_shorter_than_a_short_term_block_is_not_metered(self, tmp_path: Path) -> None:
        meter = ScriptedMeter({"theme.wav": -20.0, "line.wav": -16.0}, lambda start, end: -20.0)

        result = check(tmp_path, film(music(), voice(offset_s=2, seconds=MIN_STRETCH_S + 3)), meter)

        assert meter.windows == [("episode.mov", 8.0, 4.0)]
        assert result.findings[0].level == Level.PASS

    def test_a_cue_a_voice_covers_whole_is_skipped_and_said_so(self, tmp_path: Path) -> None:
        meter = ScriptedMeter({"theme.wav": -20.0, "line.wav": -16.0}, lambda start, end: -20.0)

        result = check(tmp_path, film(music(), voice(offset_s=0, seconds=12)), meter)

        (finding,) = result.findings
        assert (finding.level, finding.code) == (Level.SKIP, "theme_level_unmeasured")
        assert meter.windows == []


class TestTheJudgement:
    @pytest.mark.parametrize(
        ("gain", "heard", "level"),
        [
            (None, -20.0, Level.PASS),
            (None, -20.0 - LEVEL_TOLERANCE_LU, Level.PASS),
            (None, -20.0 + LEVEL_TOLERANCE_LU + 0.5, Level.WARN),
            (-6.0, -26.0, Level.PASS),
            (-6.0, -20.0, Level.WARN),
        ],
    )
    def test_the_mix_is_held_to_the_file_level_plus_the_planned_gain(
        self, tmp_path: Path, gain: float | None, heard: float, level: Level
    ) -> None:
        fields = {} if gain is None else {"gain_db": gain}
        meter = ScriptedMeter({"theme.wav": THEME_FILE_LUFS}, lambda start, end: heard)

        result = check(tmp_path, film(music(**fields)), meter)

        finding = result.findings[0]
        assert (result.id, finding.level) == (THEME_LEVEL, level)
        assert finding.wanted == THEME_FILE_LUFS + (gain or 0.0)

    def test_stretches_are_combined_by_their_energy_and_length(self) -> None:
        assert energy_mean([(-20.0, 5.0), (-20.0, 5.0)]) == pytest.approx(-20.0)
        assert -20.0 < energy_mean([(-20.0, 1.0), (-10.0, 1.0)]) < -10.0

    def test_a_manifest_without_music_has_nothing_to_judge(self, tmp_path: Path) -> None:
        result = check(
            tmp_path, film(voice()), ScriptedMeter({"line.wav": -16.0}, lambda s, e: 0.0)
        )

        (finding,) = result.findings
        assert (finding.level, finding.code) == (Level.SKIP, "theme_level_no_music")

    def test_a_manifest_that_fails_its_checks_is_a_warning_not_a_crash(
        self, tmp_path: Path
    ) -> None:
        broken = film(music())
        broken["shots"] = []

        result = check(tmp_path, broken, ScriptedMeter({}, lambda s, e: 0.0))

        (finding,) = result.findings
        assert finding.code == "theme_level_unmeasurable"


def tone(folder: Path, name: str, frequency: int, seconds: int, volume_db: float) -> None:
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-n",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:duration={seconds}:sample_rate=48000",
        "-af", f"volume={volume_db}dB", str(folder / name),
    ]  # fmt: skip
    subprocess.run(command, check=True)


def mix(folder: Path, name: str, music_db: float) -> None:
    """The episode: the theme over its whole length, a louder voice from 4 s to 7 s."""
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-n",
        "-i", str(folder / "theme.wav"), "-i", str(folder / "line.wav"),
        "-filter_complex",
        f"[0]volume={music_db}dB[m];[1]adelay=4000|4000,volume=6dB[v];[m][v]amix=inputs=2:duration=first:normalize=0",
        str(folder / name),
    ]  # fmt: skip
    subprocess.run(command, check=True)


@requires_ffmpeg
class TestOnAnEpisodeMadeWithFfmpeg:
    @pytest.fixture
    def folder(self, tmp_path: Path) -> Path:
        tone(tmp_path, "theme.wav", 220, 12, -18)
        tone(tmp_path, "line.wav", 1000, 3, -14)
        return tmp_path

    def test_a_theme_left_at_its_level_passes_and_one_pushed_up_warns(self, folder: Path) -> None:
        document = film(music(), voice())
        path = folder / "episode.manifest.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        verdicts: dict[str, Finding] = {}
        for name, lift in (("kept.wav", 0), ("loud.wav", 6)):
            mix(folder, name, lift)
            verdicts[name] = ThemeLevels(FfmpegLevels()).check(folder / name, path).findings[0]

        assert verdicts["kept.wav"].level == Level.PASS
        assert verdicts["loud.wav"].level == Level.WARN
        kept, loud = (verdicts[name].measured for name in ("kept.wav", "loud.wav"))
        assert isinstance(kept, float)
        assert isinstance(loud, float)
        assert loud - kept == pytest.approx(6.0, abs=0.5)
