"""`ffkit scan`: the arithmetic on synthetic arrays, the file format, and the real ffmpeg on a tiny
clip with a known cut, a known motion step and a known tone burst."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest
from builders import requires_ffmpeg
from ffkit.cli import main

pytest.importorskip("numpy")

import numpy as np
from ffkit.scan import filter_cuts
from ffkit.scandata import ScanError, ScanFile, choose_paths
from ffkit.scansignal import (
    Candidate,
    Peak,
    Phrase,
    Settings,
    Window,
    bin_to_steps,
    fit_window,
    frame_levels,
    merge_peaks,
    normalise_motion,
    pick_peaks,
    rank_candidates,
    silence_mask,
)
from ffkit.scantranscript import read_phrases

STEP = 0.1
SETTINGS = Settings()


def series(length: int, bursts: dict[int, float], floor: float = 0.0) -> np.ndarray:
    values = np.full(length, floor)
    for index, height in bursts.items():
        values[index] = height
    return values


class TestNormaliseMotion:
    def test_the_sample_spanning_a_cut_is_not_an_action(self) -> None:
        raw = np.full(40, 1.0)
        raw[20] = 50.0
        motion = normalise_motion(raw, [2.0], STEP, 10.0)
        assert motion.max() == 0.0

    def test_each_shot_is_measured_against_its_own_floor(self) -> None:
        raw = np.concatenate([np.full(20, 1.0), np.full(20, 6.0)])
        raw[10] = 4.0
        raw[30] = 9.0
        motion = normalise_motion(raw, [2.0], STEP, 10.0)
        assert motion[10] == pytest.approx(0.3)
        assert motion[30] == pytest.approx(0.3)
        assert motion[5] == 0.0
        assert motion[25] == 0.0

    def test_a_shot_busy_half_the_time_keeps_its_activity(self) -> None:
        raw = np.concatenate([np.full(30, 0.3), np.full(30, 2.0)])
        assert normalise_motion(raw, [], STEP, 1.0)[45] > 1.5


class TestPickPeaks:
    def test_a_burst_gives_one_peak_with_its_onset_before_it(self) -> None:
        values = series(60, {28: 0.3, 29: 0.6, 30: 1.0, 31: 0.4})
        found = pick_peaks(values, STEP, 0.12, 0.5, 1.5)
        assert [(p, o) for p, o, _ in found] == [(30, 28)]
        assert found[0][2] == pytest.approx(1.0)

    def test_a_rise_below_the_minimum_is_ignored(self) -> None:
        assert pick_peaks(series(60, {30: 0.05}), STEP, 0.12, 0.5, 1.5) == []

    def test_two_bursts_inside_the_radius_give_the_higher_one(self) -> None:
        found = pick_peaks(series(60, {30: 0.5, 33: 0.9}), STEP, 0.12, 0.5, 1.5)
        assert [p for p, _, _ in found] == [33]

    def test_a_plateau_is_one_peak_at_its_start(self) -> None:
        values = series(60, {30: 0.8, 31: 0.8, 32: 0.8})
        assert [p for p, _, _ in pick_peaks(values, STEP, 0.12, 0.5, 1.5)] == [30]

    def test_a_steady_level_is_no_peak(self) -> None:
        assert pick_peaks(np.full(60, 0.7), STEP, 0.12, 0.5, 1.5) == []


class TestMergePeaks:
    def test_close_peaks_become_one_with_both_kinds_and_the_earlier_onset(self) -> None:
        merged = merge_peaks([Peak(5.0, 4.8, 0.4, "motion"), Peak(5.1, 4.95, 0.7, "sound")], 0.15)
        assert merged == [Peak(5.1, 4.8, 0.7, "sound", ("motion", "sound"))]

    def test_distant_peaks_stay_apart(self) -> None:
        peaks = [Peak(5.0, 4.9, 0.4, "motion"), Peak(6.0, 5.9, 0.7, "sound")]
        assert merge_peaks(peaks, 0.15) == peaks


class TestWindows:
    SHOT = (10.0, 30.0)

    def window(
        self, peak_t: float, phrases: list[Phrase], shot: tuple[float, float] = SHOT
    ) -> Window | None:
        motion = np.zeros(400)
        motion[int(peak_t / STEP) : int(peak_t / STEP) + 3] = 1.0
        peak = Peak(peak_t, peak_t - 0.2, 1.0, "motion")
        return fit_window(peak, motion, STEP, shot, phrases, SETTINGS)

    def test_the_window_is_one_to_six_seconds_and_inside_its_shot(self) -> None:
        window = self.window(10.1, [])
        assert window is not None
        assert 1.0 <= window.end - window.start <= 6.0
        assert window.start >= 10.0

    def test_a_shot_shorter_than_a_window_gives_none(self) -> None:
        assert self.window(10.2, [], shot=(10.0, 10.8)) is None

    def test_an_edge_inside_a_phrase_moves_to_the_phrase_edge(self) -> None:
        window = self.window(20.0, [Phrase(19.0, 19.9)])
        assert window is not None
        assert window.start == pytest.approx(19.0)
        assert not window.cuts_speech

    def test_a_phrase_that_cannot_be_cleared_is_flagged(self) -> None:
        window = self.window(20.0, [Phrase(18.0, 24.5)])
        assert window is not None
        assert window.cuts_speech


class TestRanking:
    def rank(
        self,
        peaks: list[Peak],
        phrases: list[Phrase] | None = None,
        spread: np.ndarray | None = None,
        top: int = 5,
    ) -> list[Candidate]:
        count = 400
        motion = np.zeros(count)
        for peak in peaks:
            motion[int(peak.t / STEP)] = peak.strength
        return rank_candidates(
            peaks,
            motion,
            np.zeros(count) if spread is None else spread,
            np.zeros(count),
            STEP,
            [],
            40.0,
            phrases or [],
            SETTINGS,
            top,
        )

    def test_the_stronger_peak_ranks_first(self) -> None:
        ranked = self.rank([Peak(10.0, 9.8, 0.3, "motion"), Peak(20.0, 19.8, 0.9, "motion")])
        assert ranked[0].start > 15

    def test_overlapping_windows_keep_only_the_better(self) -> None:
        ranked = self.rank([Peak(10.0, 9.8, 0.9, "motion"), Peak(10.6, 10.5, 0.4, "motion")])
        assert len(ranked) == 1

    def test_cutting_a_phrase_ranks_lower_than_the_same_window_without(self) -> None:
        clean = self.rank([Peak(20.0, 19.8, 0.9, "motion")])[0].score
        cut = self.rank([Peak(20.0, 19.8, 0.9, "motion")], [Phrase(18.0, 24.5)])[0]
        assert cut.score < clean
        assert "cuts a spoken phrase (penalised)" in cut.reasons

    def test_a_whole_phrase_in_the_window_is_a_reason_and_a_bonus(self) -> None:
        plain = self.rank([Peak(20.0, 19.8, 0.9, "motion")])[0].score
        spoken = self.rank([Peak(20.0, 19.8, 0.9, "motion")], [Phrase(20.1, 20.9)])[0]
        assert spoken.score > plain
        assert "1 whole spoken phrase(s)" in spoken.reasons

    def test_a_frame_that_changes_wholesale_is_penalised(self) -> None:
        calm = self.rank([Peak(20.0, 19.8, 0.9, "motion")])[0].score
        crowded = self.rank([Peak(20.0, 19.8, 0.9, "motion")], spread=np.full(400, 0.5))[0]
        assert crowded.score == pytest.approx(calm - SETTINGS.spread_weight)
        assert any("penalised" in reason for reason in crowded.reasons)

    def test_motion_evidence_accounts_for_the_score(self) -> None:
        [candidate] = self.rank(
            [Peak(20.0, 19.8, 0.9, "motion")],
            [Phrase(20.1, 20.9, "A lamp")],
            spread=np.full(400, 0.12),
        )
        terms = candidate.details["score_terms"]
        assert terms["peak_strength"] == pytest.approx(0.55)
        assert terms["whole_phrase"] == pytest.approx(0.10)
        assert terms["frame_change_penalty"] == pytest.approx(-0.12)
        assert round(sum(terms.values()), 4) == candidate.score
        assert candidate.details["frame_change_p75"] == pytest.approx(0.12)

    def test_no_window_crosses_a_cut(self) -> None:
        count = 400
        ranked = rank_candidates(
            [Peak(10.2, 10.1, 0.9, "motion")],
            np.zeros(count),
            np.zeros(count),
            np.zeros(count),
            STEP,
            [10.0],
            40.0,
            [],
            SETTINGS,
            3,
        )
        assert ranked
        assert all(c.start >= 10.0 for c in ranked)


class TestCuts:
    def test_close_cuts_keep_the_higher_score_and_the_ends_are_dropped(self) -> None:
        found = [(0.2, 30.0), (5.0, 12.0), (5.3, 20.0), (9.9, 40.0), (8.0, 15.0)]
        assert filter_cuts(found, 0.5, 10.0) == [(5.3, 20.0), (8.0, 15.0)]


class TestSoundHelpers:
    def test_a_tone_burst_raises_the_levels_of_its_steps_only(self) -> None:
        rate = 16000
        wave = np.zeros(rate * 3, np.float32)
        wave[rate * 2 : rate * 2 + 4800] = 0.5 * np.sin(np.arange(4800) * 0.2)
        levels = bin_to_steps(frame_levels(wave, rate, 0.01), 0.01, STEP, 31, "energy")
        assert levels[21] > -20
        assert levels[10] == pytest.approx(-90.0, abs=0.1)

    def test_silence_mask_marks_the_steps_inside(self) -> None:
        mask = silence_mask([(0.0, 0.5), (1.0, 1.2)], STEP, 20)
        assert mask[:6].tolist() == [1.0] * 6
        assert mask[6:10].sum() == 0
        assert mask[10:13].tolist() == [1.0] * 3


class TestScanFile:
    def make(self) -> ScanFile:
        return ScanFile(
            source="/v/a.mp4",
            duration_s=3.0,
            fps=25.0,
            cuts=[1.0],
            step_s=0.1,
            motion=[0.0, 0.5],
            loudness_db=[-90.0, -20.0],
            silences=[{"start": 0.0, "end": 1.0}],
            peaks=[{"t": 1.4, "onset_t": 1.36, "strength": 0.5, "kind": "motion"}],
            candidates=[{"start": 1.0, "end": 2.0, "score": 0.5, "reasons": ["x"]}],
            extra={"samples": {"spread": [0.0, 0.1]}, "note": "kept"},
        )

    def test_a_file_round_trips_with_the_fields_a_reader_may_add(self) -> None:
        scan = self.make()
        again = ScanFile.from_dict(json.loads(json.dumps(scan.to_dict())))
        assert again == scan
        assert scan.to_dict()["schema"] == "ffkit-scan/1"
        assert scan.to_dict()["samples"]["spread"] == [0.0, 0.1]

    def test_another_schema_is_refused(self) -> None:
        with pytest.raises(ScanError, match="not a ffkit-scan/1 file"):
            ScanFile.from_dict({"schema": "ffkit-scan/2"})

    def test_a_missing_field_is_named(self) -> None:
        document = self.make().to_dict()
        del document["peaks"]
        with pytest.raises(ScanError, match="peaks"):
            ScanFile.from_dict(document)

    def test_writing_never_overwrites(self, tmp_path: Path) -> None:
        path = tmp_path / "a.scan.json"
        self.make().write_new(path)
        with pytest.raises(ScanError, match="not overwritten"):
            self.make().write_new(path)
        assert ScanFile.read(path) == self.make()

    def test_a_taken_name_gets_the_next_revision(self, tmp_path: Path) -> None:
        (tmp_path / "a.scan.json").write_text("{}", encoding="utf-8")
        (tmp_path / "a-r2.sheets").mkdir()
        assert choose_paths(tmp_path, "a").scan.name == "a-r3.scan.json"


class TestTranscript:
    def test_srt_vtt_and_json_give_the_same_phrases(self, tmp_path: Path) -> None:
        srt = tmp_path / "t.srt"
        srt.write_text(
            "1\n00:00:01,000 --> 00:00:02,500\nhi\n\n2\n00:01:00,250 --> 00:01:01,000\nyo\n"
        )
        vtt = tmp_path / "t.vtt"
        vtt.write_text("WEBVTT\n\n00:01.000 --> 00:02.500\nhi\n\n01:00.250 --> 01:01.000\nyo\n")
        js = tmp_path / "t.json"
        js.write_text(
            json.dumps(
                [{"start": 1, "end": 2.5, "text": "hi"}, {"start": 60.25, "end": 61, "text": "yo"}]
            )
        )
        want = [Phrase(1.0, 2.5), Phrase(60.25, 61.0)]
        assert read_phrases(srt) == read_phrases(vtt) == read_phrases(js) == want

    def test_a_file_without_cues_is_refused(self, tmp_path: Path) -> None:
        bad = tmp_path / "t.srt"
        bad.write_text("nothing here\n")
        with pytest.raises(ScanError, match="no timed cue"):
            read_phrases(bad)

    def test_a_segment_ending_before_it_starts_is_refused(self, tmp_path: Path) -> None:
        bad = tmp_path / "t.json"
        bad.write_text(json.dumps([{"start": 3, "end": 2}]))
        with pytest.raises(ScanError, match="segment 0"):
            read_phrases(bad)


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), out, err), out.getvalue(), err.getvalue()


def make_known_clip(path: Path) -> Path:
    """3 s at 25 fps: a cut at 1.0 s, a box that appears at 1.4 s, a tone from 2.0 to 2.3 s."""
    graph = (
        "color=c=0x101060:s=96x54:r=25:d=1[a];"
        "color=c=gray:s=96x54:r=25:d=2,"
        "drawbox=x=20:y=14:w=24:h=24:color=white:t=fill:enable='gte(t,0.4)'[b];"
        "[a][b]concat=n=2:v=1:a=0[v];"
        "sine=frequency=440:sample_rate=48000:duration=3,"
        "volume='if(between(t,2,2.3),0.5,0)':eval=frame[s]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-map",
            "[s]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-map_metadata",
            "-1",
            str(path),
        ],
        check=True,
        timeout=60,
    )
    return path


@requires_ffmpeg
class TestScanEndToEnd:
    @pytest.fixture(scope="class")
    def scanned(self, tmp_path_factory: pytest.TempPathFactory) -> tuple[ScanFile, Path]:
        folder = tmp_path_factory.mktemp("scan")
        clip = make_known_clip(folder / "known.mp4")
        status, _, err = call(
            "scan", str(clip), "--out", str(folder / "out"), "--step", "0.04", "--top", "3"
        )
        assert status == 0, err
        return ScanFile.read(folder / "out" / "known.scan.json"), folder

    def test_the_cut_is_found_at_one_second(self, scanned: tuple[ScanFile, Path]) -> None:
        scan, _ = scanned
        assert len(scan.cuts) == 1
        assert scan.cuts[0] == pytest.approx(1.0, abs=0.08)

    def test_the_motion_step_is_a_peak_within_two_frames_of_when_it_appears(
        self, scanned: tuple[ScanFile, Path]
    ) -> None:
        scan, _ = scanned
        motion = [p for p in scan.peaks if "motion" in p["kinds"]]
        assert len(motion) == 1
        assert motion[0]["t"] == pytest.approx(1.4, abs=2 / 25)

    def test_the_tone_burst_is_a_sound_peak_within_two_frames_of_its_start(
        self, scanned: tuple[ScanFile, Path]
    ) -> None:
        scan, _ = scanned
        sound = [p for p in scan.peaks if p["kind"] == "sound"]
        assert len(sound) == 1
        assert sound[0]["t"] == pytest.approx(2.0, abs=2 / 25)

    def test_the_silence_before_the_tone_is_reported(self, scanned: tuple[ScanFile, Path]) -> None:
        scan, _ = scanned
        assert any(
            s["start"] < 0.1 and s["end"] == pytest.approx(2.0, abs=0.1) for s in scan.silences
        )

    def test_candidates_stay_inside_the_second_shot_and_have_sheets(
        self, scanned: tuple[ScanFile, Path]
    ) -> None:
        scan, folder = scanned
        assert scan.candidates
        for candidate in scan.candidates:
            assert candidate["start"] >= scan.cuts[0] - 1e-6
            assert 1.0 <= candidate["end"] - candidate["start"] <= 6.0
            assert (folder / "out" / candidate["sheet"]).stat().st_size > 0

    def test_the_samples_cover_the_clip_on_the_step_grid(
        self, scanned: tuple[ScanFile, Path]
    ) -> None:
        scan, _ = scanned
        assert len(scan.motion) == len(scan.loudness_db)
        assert len(scan.motion) * scan.step_s == pytest.approx(3.0, abs=0.1)

    def test_a_second_scan_is_named_r2_and_the_first_is_untouched(
        self, scanned: tuple[ScanFile, Path]
    ) -> None:
        _, folder = scanned
        first = folder / "out" / "known.scan.json"
        before = first.read_bytes()
        status, _, err = call("scan", str(folder / "known.mp4"), "--out", str(folder / "out"))
        assert status == 0, err
        assert (folder / "out" / "known-r2.scan.json").is_file()
        assert first.read_bytes() == before

    def test_a_transcript_phrase_keeps_its_edges_off_the_window(
        self, scanned: tuple[ScanFile, Path]
    ) -> None:
        _, folder = scanned
        srt = folder / "t.srt"
        srt.write_text("1\n00:00:01,300 --> 00:00:01,700\nhey\n")
        status, summary, err = call(
            "scan",
            str(folder / "known.mp4"),
            "--out",
            str(folder / "spoken"),
            "--step",
            "0.04",
            "--transcript",
            str(srt),
        )
        assert status == 0, err
        scan = ScanFile.read(folder / "spoken" / "known.scan.json")
        for candidate in scan.candidates:
            assert not 1.3 < candidate["start"] < 1.7
            assert not 1.3 < candidate["end"] < 1.7
        assert any(
            {"start": 1.3, "end": 1.7, "text": "hey", "clipped": False}
            in candidate["transcript_cues"]
            for candidate in scan.candidates
        )
        peak = next(candidate for candidate in scan.candidates if candidate["peak_kind"] == "sound")
        assert peak["peak_t"] == pytest.approx(2.0, abs=2 / 25)
        assert "inspect" in summary
        assert "peak strength" in summary


class TestScanCommandLine:
    def test_a_step_out_of_range_is_reported(self, tmp_path: Path) -> None:
        status, _, err = call("scan", str(tmp_path / "v.mp4"), "--step", "5")
        assert status == 1
        assert "step must be" in err

    def test_a_missing_video_is_reported(self, tmp_path: Path) -> None:
        status, _, err = call("scan", str(tmp_path / "nope.mp4"), "--out", str(tmp_path / "o"))
        assert status == 1
        assert "the file is not there" in err
