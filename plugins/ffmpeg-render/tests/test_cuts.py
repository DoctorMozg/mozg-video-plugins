"""Cut tails: the check, the snap, the longer fade at a phrase end and the verify warning, on a
synthetic voice (tone bursts that decay exponentially over room noise) and no speech model."""

from __future__ import annotations

import io
import json
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from builders import requires_ffmpeg
from ffkit.cli import main
from ffkit.cuts_cli import voice_cut_findings
from ffkit.graph import compile_plan
from ffkit.plan import RenderPlan
from ffkit.probe import FfprobeProber
from ffkit.reel import ReelPlanner, load_reel
from ffkit.verify import Level

RATE = 16000
LENGTH_S = 8.0
DECAY_S = 0.04
# (start, end) of the steady tone; each decays exponentially after its end.
BURSTS = [(1.0, 2.0), (4.0, 4.5), (4.72, 5.5)]


def voice_wave() -> np.ndarray:
    t = np.arange(int(RATE * LENGTH_S)) / RATE
    wave_ = np.random.default_rng(1).uniform(-0.002, 0.002, t.size)
    for start, end in BURSTS:
        envelope = np.where(t < end, 1.0, np.exp(-(t - end) / DECAY_S)) * (t >= start)
        wave_ += 0.3 * envelope * np.sin(2 * np.pi * 300 * t)
    return wave_


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("voice")
    pcm = (voice_wave() * 32767).astype("<i2")
    with wave.open(str(folder / "voice.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(pcm.tobytes())
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    command += ["-f", "lavfi", "-i", f"testsrc2=size=64x36:rate=24:duration={LENGTH_S}"]
    command += ["-i", str(folder / "voice.wav"), "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    command += ["-c:a", "pcm_s16le", str(folder / "talk.mov")]
    subprocess.run(command, check=True, timeout=60)
    return folder / "talk.mov"


def write_reel(folder: Path, source: Path, shots: list[dict[str, Any]], **top: object) -> Path:
    path = folder / "reel.json"
    document = {
        "schema": "ffkit-reel/1",
        "size": [64, 36],
        "fps": 24,
        "sources": {"a": str(source)},
        "shots": shots,
    } | top
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


SHOTS: list[dict[str, Any]] = [
    # Cut 20 ms after the burst ends, with the decay still to come.
    {"id": "late", "source": "a", "in_s": 0.8, "out_s": 2.04},
    # Cut 40 ms after the burst ends; the next word starts 220 ms later, with no room.
    {"id": "tight", "source": "a", "in_s": 3.8, "out_s": 4.54},
    {"id": "clean", "source": "a", "in_s": 6.3, "out_s": 7.5},
]


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), out, err), out.getvalue(), err.getvalue()


def rows_of(path: Path) -> dict[str, Any]:
    code, _, _ = run("cuts", "check", str(path), "--out", str(path.parent / "rows.json"))
    document = json.loads((path.parent / "rows.json").read_text(encoding="utf-8"))
    (path.parent / "rows.json").unlink()
    assert code in (0, 1)
    return {row["shot_id"]: row for row in document["cuts"]}


@requires_ffmpeg
class TestCheck:
    def test_a_cut_into_the_decay_is_flagged_and_a_cut_in_room_tone_is_not(
        self, source: Path, tmp_path: Path
    ) -> None:
        reel = write_reel(tmp_path, source, SHOTS)
        code, text, _ = run("cuts", "check", str(reel))
        rows = rows_of(reel)
        assert code == 1
        assert rows["late"]["flag_out"]
        assert rows["late"]["tail_kept_ms"] == 0
        assert rows["late"]["decay_lost_ms"] >= 120
        assert rows["late"]["kind"] == "phrase end"
        assert not rows["clean"]["flag_out"]
        assert "UNTESTED" in text

    def test_the_input_is_never_written_and_an_output_is_never_replaced(
        self, source: Path, tmp_path: Path
    ) -> None:
        reel = write_reel(tmp_path, source, SHOTS)
        before = reel.read_text(encoding="utf-8")
        out = tmp_path / "rows.json"
        out.write_text("{}", encoding="utf-8")
        code, _, err = run("cuts", "check", str(reel), "--out", str(out))
        assert code == 1
        assert "never overwrites" in err
        assert reel.read_text(encoding="utf-8") == before

    def test_a_clipped_onset_is_flagged_at_the_in_point(self, source: Path, tmp_path: Path) -> None:
        shots = [{"id": "mid", "source": "a", "in_s": 1.5, "out_s": 7.0}]
        assert rows_of(write_reel(tmp_path, source, shots))["mid"]["flag_in"]

    def test_a_cut_just_before_a_word_warns_tight_and_does_not_fail(
        self, source: Path, tmp_path: Path
    ) -> None:
        shots = [
            {"id": "lead", "source": "a", "in_s": 3.98, "out_s": 6.0},
            {"id": "clean", "source": "a", "in_s": 6.3, "out_s": 7.5},
        ]
        reel = write_reel(tmp_path, source, shots)
        code, text, _ = run("cuts", "check", str(reel))
        rows = rows_of(reel)
        assert code == 0
        assert rows["lead"]["tight_in"]
        assert rows["lead"]["onset_after_ms"] < 60
        assert not rows["clean"]["tight_in"]
        assert not rows["clean"]["tight_out"]
        assert "tight-in" in text
        assert "warning: 1 cut(s)" in text

    def test_an_out_point_just_before_the_next_word_warns_tight(
        self, source: Path, tmp_path: Path
    ) -> None:
        shots = [{"id": "gap", "source": "a", "in_s": 3.8, "out_s": 4.69}]
        row = rows_of(write_reel(tmp_path, source, shots))["gap"]
        assert not row["flag_out"]
        assert row["tight_out"]
        assert row["next_voice_ms"] < 60

    def test_a_contiguous_cut_is_not_a_cut(self, source: Path, tmp_path: Path) -> None:
        shots = [
            {"id": "one", "source": "a", "in_s": 0.8, "out_s": 2.0},
            {"id": "two", "source": "a", "in_s": 2.0, "out_s": 2.5},
        ]
        row = rows_of(write_reel(tmp_path, source, shots))["one"]
        assert row["kind"] == "contiguous"
        assert not row["flag_out"]


@requires_ffmpeg
class TestSnap:
    def snap(self, reel: Path, *extra: str) -> tuple[int, str, dict[str, Any]]:
        out = reel.parent / "snapped.json"
        code, text, err = run("cuts", "snap", str(reel), "--out", str(out), *extra)
        assert code == 0, err
        return (
            code,
            text,
            {s["id"]: s for s in json.loads(out.read_text(encoding="utf-8"))["shots"]},
        )

    def test_the_out_point_moves_past_the_decay_and_a_cut_with_no_room_is_left_and_said(
        self, source: Path, tmp_path: Path
    ) -> None:
        reel = write_reel(tmp_path, source, SHOTS)
        before = reel.read_text(encoding="utf-8")
        _, text, shots = self.snap(reel)
        decayed = BURSTS[0][1] + 0.19
        assert shots["late"]["out_s"] == pytest.approx(decayed + 0.18, abs=1 / 24 + 0.02)
        assert shots["tight"]["out_s"] == 4.54
        assert "shot tight out: left, no room" in text
        assert reel.read_text(encoding="utf-8") == before
        rows = rows_of(tmp_path / "snapped.json")
        assert not rows["late"]["flag_out"]
        assert rows["tight"]["flag_out"]

    def test_a_move_into_another_window_of_the_source_is_refused(
        self, source: Path, tmp_path: Path
    ) -> None:
        shots = [SHOTS[0], {"id": "next", "source": "a", "in_s": 2.1, "out_s": 2.5}]
        _, text, moved = self.snap(write_reel(tmp_path, source, shots))
        assert moved["late"]["out_s"] == 2.04
        assert "run into shot next" in text

    def test_frames_stay_frames_and_the_copy_names_its_files_in_full(
        self, source: Path, tmp_path: Path
    ) -> None:
        folder = tmp_path / "work"
        folder.mkdir()
        shots = [{"id": "late", "source": "a", "in_s": 0.8, "frames": 30}]
        reel = write_reel(folder, Path(source.name), shots)
        (folder / source.name).write_bytes(source.read_bytes())
        out = tmp_path / "snapped.json"
        assert run("cuts", "snap", str(reel), "--out", str(out))[0] == 0
        document = json.loads(out.read_text(encoding="utf-8"))
        assert document["shots"][0]["frames"] > 30
        assert "out_s" not in document["shots"][0]
        assert Path(document["sources"]["a"]).is_absolute()

    def test_snap_needs_an_output(self, source: Path, tmp_path: Path) -> None:
        code, _, err = run("cuts", "snap", str(write_reel(tmp_path, source, SHOTS)))
        assert code == 1
        assert "--out" in err


@requires_ffmpeg
class TestPhraseEnd:
    def plan(self, reel: Path) -> RenderPlan:
        return ReelPlanner(FfprobeProber(), with_captions=False).plan(load_reel(reel))

    def test_a_phrase_end_gets_the_long_fade_and_a_mid_sentence_jump_keeps_the_cut_fade(
        self, source: Path, tmp_path: Path
    ) -> None:
        shots = [
            {"id": "jump", "source": "a", "in_s": 0.8, "out_s": 2.0},
            {"id": "end", "source": "a", "in_s": 3.3, "out_s": 4.0},
            {"id": "own", "source": "a", "in_s": 5.6, "out_s": 6.2, "fade_out_ms": 90},
            {"id": "last", "source": "a", "in_s": 6.5, "out_s": 7.0},
        ]
        plan = self.plan(write_reel(tmp_path, source, shots))
        fades = {piece.shot_id: piece.end_fade_s for piece in plan.pieces}
        assert fades == {"jump": 0.0, "end": 0.04, "own": 0.09, "last": 0.04}
        graph = compile_plan(plan).script
        assert "afade=t=out:ss=" in graph
        assert "ns=1920" in graph
        assert "ns=4320" in graph

    def test_the_reel_field_sets_the_default_and_zero_turns_it_off(
        self, source: Path, tmp_path: Path
    ) -> None:
        plan = self.plan(write_reel(tmp_path, source, SHOTS, phrase_end_fade_ms=0))
        assert {piece.end_fade_s for piece in plan.pieces} == {0.0}


@requires_ffmpeg
class TestVerifyWarning:
    def test_a_phrase_end_in_the_decay_warns_and_never_fails(
        self, source: Path, tmp_path: Path
    ) -> None:
        reel = write_reel(tmp_path, source, SHOTS)
        plan = ReelPlanner(FfprobeProber(), with_captions=False).plan(load_reel(reel))
        found = voice_cut_findings(reel, plan)
        assert {each.data["shot"] for each in found} == {"late", "tight"}
        assert {each.level for each in found} == {Level.WARN}
        assert {each.code for each in found} == {"voice_cut_short"}

    def test_a_snapped_reel_warns_only_where_there_is_no_room(
        self, source: Path, tmp_path: Path
    ) -> None:
        reel = write_reel(tmp_path, source, SHOTS)
        snapped = tmp_path / "snapped.json"
        assert run("cuts", "snap", str(reel), "--out", str(snapped))[0] == 0
        plan = ReelPlanner(FfprobeProber(), with_captions=False).plan(load_reel(snapped))
        assert [each.data["shot"] for each in voice_cut_findings(snapped, plan)] == ["tight"]


class TestSettings:
    def test_a_decayed_line_above_the_voice_line_is_refused(self, tmp_path: Path) -> None:
        code, _, err = run(
            "cuts", "check", str(tmp_path / "x.json"), "--decayed-db", "20", "--voice-db", "10"
        )
        assert code == 1
        assert "decayed line" in err
