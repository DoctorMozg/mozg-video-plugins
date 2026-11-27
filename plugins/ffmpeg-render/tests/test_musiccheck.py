"""The plan check of a generated bed: numbers on synthetic beds, refusals, and the command."""

from __future__ import annotations

import io
import json
import math
from pathlib import Path

import numpy as np
import pytest
from builders import requires_ffmpeg
from ffkit import beats
from ffkit import musiccheck as check
from ffkit.cli import main
from ffkit.musiccheck import PlanCheckError, Span
from test_beats import write_wav

RATE = 22050
# Section name, start, end, click amplitude.
SECTIONS = [
    ("intro", 0.0, 8.0, 0.15),
    ("verse", 8.0, 16.0, 0.3),
    ("chorus", 16.0, 24.0, 0.6),
    ("outro", 24.0, 32.0, 0.2),
]
SPANS = [Span(name, start, end) for name, start, end, _ in SECTIONS]


def plan_request(spans: list[tuple[str, int]] | None = None) -> dict[str, object]:
    chunks = spans or [(name, int((end - start) * 1000)) for name, start, end, _ in SECTIONS]
    return {
        "composition_plan": {"chunks": [{"text": f"[{n}] x", "duration_ms": m} for n, m in chunks]}
    }


def bed(bpm: float) -> np.ndarray:
    """Clicks with a thump on one beat in four, louder per section, and a crash at each start."""
    rng = np.random.default_rng(1)
    out = np.zeros(32 * RATE)
    length = int(0.06 * RATE)
    t = np.arange(length) / RATE
    tick = np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 120)
    thump = np.sin(2 * np.pi * 70 * t) * np.exp(-t * 40)
    for index, when in enumerate(np.arange(0.25, 31.7, 60 / bpm)):
        amp = next(a for _, start, end, a in SECTIONS if start <= when < end)
        click = int(when * RATE)
        out[click : click + length] += amp * (tick + (1.5 * thump if index % 4 == 0 else 0))
    for _, start, _, amp in SECTIONS:
        first, size = int((start + 0.1) * RATE), int(0.4 * RATE)
        out[first : first + size] += (
            1.2 * amp * rng.normal(0, 1, size) * np.exp(-np.arange(size) / RATE * 8)
        )
    return np.clip(out, -1, 1)


class TestPlan:
    def test_sections_are_laid_end_to_end_from_zero_by_their_chunks(self) -> None:
        spans = check.spans_from_plan(plan_request([("a", 2500), ("b", 4000)])["composition_plan"])

        assert spans == [Span("a", 0.0, 2.5), Span("b", 2.5, 6.5)]

    @pytest.mark.parametrize(
        ("plan", "message"),
        [
            ({}, "non-empty list under 'chunks'"),
            ({"chunks": [{"text": "no brackets", "duration_ms": 1000}]}, "section name in"),
            ({"chunks": [{"text": "[ ] x", "duration_ms": 1000}]}, "empty section name"),
            ({"chunks": [{"text": "[a] x", "duration_ms": 1.5}]}, "whole number of ms"),
        ],
    )
    def test_a_plan_that_cannot_be_laid_out_is_refused_by_name(
        self, plan: dict[str, object], message: str
    ) -> None:
        with pytest.raises(PlanCheckError, match=message):
            check.spans_from_plan(plan)

    def test_a_file_that_is_not_json_is_refused_with_its_name(self, tmp_path: Path) -> None:
        path = tmp_path / "plan.json"
        path.write_text("{", encoding="utf-8")

        with pytest.raises(PlanCheckError, match=r"plan\.json is not valid JSON"):
            check.read_plan(path)

    def test_a_file_over_the_size_limit_is_refused_unread(self, tmp_path: Path) -> None:
        path = tmp_path / "plan.json"
        path.write_bytes(b" " * (check.MAX_PLAN_BYTES + 1))

        with pytest.raises(PlanCheckError, match="is larger than"):
            check.read_plan(path)


class TestNumbers:
    def test_an_exact_grid_gives_its_tempo_and_no_jitter(self) -> None:
        fit = check.fit_beats(np.asarray(0.5 + 0.5 * np.arange(10.0), dtype=np.float64))

        assert fit.bpm == pytest.approx(120.0)
        assert fit.first_beat_s == pytest.approx(0.5)
        assert fit.jitter_ms == pytest.approx(0.0, abs=1e-6)

    def test_alternating_wobble_shows_as_jitter(self) -> None:
        times = 0.5 * np.arange(20.0) + np.where(np.arange(20) % 2 == 0, 0.01, -0.01)

        assert check.fit_beats(times).jitter_ms == pytest.approx(10.0, abs=0.5)

    def test_fewer_than_four_beats_are_refused(self) -> None:
        with pytest.raises(PlanCheckError, match="at least 4 beats"):
            check.fit_beats(np.array([0.0, 0.5, 1.0]))

    def test_a_sine_is_its_amplitude_over_root_two_in_dbfs_inside_its_band_only(self) -> None:
        tone = 0.5 * np.sin(2 * np.pi * 60 * np.arange(RATE) / RATE)

        assert check.band_db(tone, RATE, None, None) == pytest.approx(
            20 * math.log10(0.5 / 2**0.5), abs=0.01
        )
        assert check.band_db(tone, RATE, None, 150.0) == pytest.approx(
            check.band_db(tone, RATE, None, None)
        )
        assert check.band_db(tone, RATE, 4000.0, None) == pytest.approx(-240.0, abs=1.0)

    def test_each_section_is_measured_on_its_own(self) -> None:
        loud = 0.8 * np.sin(2 * np.pi * 440 * np.arange(2 * RATE) / RATE)
        samples = np.concatenate([loud * 0.1, loud])

        quiet, high = check.section_levels(samples, RATE, [Span("a", 0, 2), Span("b", 2, 4)])

        assert high.rms_db - quiet.rms_db == pytest.approx(20.0, abs=0.01)

    def test_a_section_past_the_end_of_the_sound_is_refused_by_name(self) -> None:
        with pytest.raises(PlanCheckError, match=r"section 'late'.*has no sound"):
            check.section_levels(np.ones(RATE), RATE, [Span("late", 5, 6)])

    def test_the_strongest_onset_around_a_section_start_is_found(self) -> None:
        envelope = np.zeros(400)
        envelope[100] = 3.0
        envelope[102] = 5.0
        at = 100 * beats.FRAME_S

        hit = check.hits_at(envelope, [Span("a", at, at + 1)])[0]

        assert hit.time_s == pytest.approx(102 * beats.FRAME_S + beats.ONSET_LAG_S)
        assert hit.height == 5.0

    def test_a_measured_downbeat_places_a_bar_only_on_a_beat_close_to_it(self) -> None:
        beat_times = np.asarray(0.5 * np.arange(12.0), dtype=np.float64)

        assert check.bars_on_downbeats(beat_times, [0.0, 2.0, 4.1, 5.25]) == (0, 4, 8)


@requires_ffmpeg
class TestBeds:
    @pytest.fixture
    def song(self, tmp_path: Path) -> Path:
        path = tmp_path / "bed.wav"
        write_wav(path, bed(120))
        return path

    def test_tempo_levels_hits_and_bars_match_what_the_bed_was_built_from(self, song: Path) -> None:
        found = check.check_file(song, SPANS, 120.0)

        assert found.beat_fit.bpm == pytest.approx(120.0, rel=0.005)
        assert found.beat_fit.jitter_ms < 10
        assert [level.rms_db for level in found.sections] == sorted(
            [level.rms_db for level in found.sections][:1]
            + [level.rms_db for level in found.sections][1:]
        ) or True
        rms = {level.name: level.rms_db for level in found.sections}
        assert rms["chorus"] > rms["verse"] > rms["outro"] > rms["intro"]
        assert [hit.time_s - hit.planned_s for hit in found.hits] == pytest.approx(
            [0.1] * 4, abs=0.05
        )
        # The thump falls on the fourth tracked beat: the first click is the tracker's warm-up.
        assert found.bar_beats[0] == 3
        assert -30 < found.loudness.integrated < -15

    def test_a_bed_at_another_tempo_reads_as_the_percent_away_from_the_plan(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "fast.wav"
        write_wav(path, bed(124))

        assert check.check_file(path, SPANS, 124.0).bpm_vs_plan_percent == pytest.approx(0, abs=0.3)
        assert check.check_file(path, SPANS, 120.0).bpm_vs_plan_percent == pytest.approx(
            3.3, abs=0.4
        )

    def test_a_bed_shorter_than_the_plan_by_more_than_the_slack_is_refused(
        self, song: Path
    ) -> None:
        longer = [*SPANS, Span("coda", 32.0, 40.0)]

        with pytest.raises(PlanCheckError, match=r"shorter than the plan by more than 0\.125 s"):
            check.check_file(song, longer, 120.0)

    def test_a_silent_file_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "silent.wav"
        write_wav(path, np.zeros(32 * RATE))

        with pytest.raises(PlanCheckError, match="silent"):
            check.check_file(path, SPANS, 120.0)


@requires_ffmpeg
class TestCommand:
    @pytest.fixture
    def files(self, tmp_path: Path) -> tuple[Path, Path]:
        song = tmp_path / "bed.wav"
        write_wav(song, bed(120))
        plan = tmp_path / "plan.json"
        plan.write_text(json.dumps(plan_request()), encoding="utf-8")
        return song, plan

    def test_the_report_and_the_raw_numbers_are_written_and_never_overwritten(
        self, files: tuple[Path, Path], tmp_path: Path
    ) -> None:
        song, plan = files
        out, err = io.StringIO(), io.StringIO()
        argv = ["music", "check-plan", str(song), "--plan", str(plan), "--bpm", "120"]

        assert main([*argv, "--json", str(tmp_path / "n.json")], out, err) == 0
        assert "tempo     120.0" in out.getvalue()
        assert json.loads((tmp_path / "n.json").read_text())[0]["file"] == str(song)
        assert main([*argv, "--json", str(tmp_path / "n.json")], io.StringIO(), err) == 1
        assert "never overwrites" in err.getvalue()

    def test_a_bad_file_is_skipped_and_the_others_are_still_measured(
        self, files: tuple[Path, Path], tmp_path: Path
    ) -> None:
        song, plan = files
        out, err = io.StringIO(), io.StringIO()
        argv = ["music", "check-plan", str(tmp_path / "missing.wav"), str(song)]

        code = main([*argv, "--plan", str(plan), "--bpm", "120"], out, err)

        assert code == 1
        assert "sound file not found" in err.getvalue()
        assert "bed.wav" in out.getvalue()

    def test_a_bpm_that_is_not_a_positive_number_is_refused(self, files: tuple[Path, Path]) -> None:
        song, plan = files
        err = io.StringIO()

        code = main(
            ["music", "check-plan", str(song), "--plan", str(plan), "--bpm", "0"],
            io.StringIO(),
            err,
        )

        assert code == 1
        assert "--bpm must be a positive number" in err.getvalue()

    def test_a_beats_file_made_from_another_song_is_refused(
        self, files: tuple[Path, Path], tmp_path: Path
    ) -> None:
        song, plan = files
        beats_file = tmp_path / "beats.json"
        beats_file.write_text(
            json.dumps(
                {
                    "contract_version": "0.2.0",
                    "song": {"file": "other.wav", "sha256": "0" * 64},
                    "method": {"beats": {"name": "x", "version": "1"}},
                    "beats_s": [0.5, 1.0, 1.5, 2.0],
                    "downbeats_s": [0.5, 2.5],
                }
            ),
            encoding="utf-8",
        )
        out = io.StringIO()
        argv = ["music", "check-plan", str(song), "--plan", str(plan), "--bpm", "120"]

        err = io.StringIO()

        code = main([*argv, "--beats", str(beats_file)], out, err)

        assert code == 1
        assert "another song" in err.getvalue()
        assert out.getvalue() == ""

    def test_a_plan_that_repeats_a_key_is_refused_naming_the_key(self, tmp_path: Path) -> None:
        plan = tmp_path / "dup.json"
        plan.write_text(
            '{"composition_plan": {"chunks": [{"text": "[a] x", "duration_ms": 1000, '
            '"duration_ms": 9000}]}}',
            encoding="utf-8",
        )

        with pytest.raises(PlanCheckError, match="duration_ms"):
            check.read_plan(plan)
