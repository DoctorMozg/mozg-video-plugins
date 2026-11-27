"""The numpy beat tracker on synthetic click tracks with accented downbeats, and `ffkit beats`."""

from __future__ import annotations

import io
import json
import wave
from pathlib import Path

import numpy as np
import pytest
from builders import requires_ffmpeg
from ffkit import beats
from ffkit.cli import main
from ffkit.songgrid import GridError, load_song_grid

FRAME_S = 1 / 24
SECONDS = 24


def click_track(
    bpm: float, *, accent_beat: int = 0, offset: float = 0.3
) -> tuple[np.ndarray, list[float]]:
    """Clicks every beat, a low thump added on one beat in four; the beats' true times."""
    rate = beats.RATE
    sound = np.zeros(SECONDS * rate)
    period = 60 / bpm
    times = list(np.arange(offset, SECONDS - 0.3, period))
    length = int(0.05 * rate)
    t = np.arange(length) / rate
    tick = 0.4 * np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 120)
    thump = 0.9 * np.sin(2 * np.pi * 70 * t) * np.exp(-t * 40)
    for index, when in enumerate(times):
        start = int(when * rate)
        sound[start : start + length] += tick + (thump if index % 4 == accent_beat else 0)
    return sound, [float(each) for each in times]


def nearest(found: tuple[float, ...], truth: list[float]) -> list[float]:
    return [min(abs(each - real) for real in truth) for each in found]


class TestTracker:
    @pytest.mark.parametrize("bpm", [100, 128])
    def test_beats_land_within_one_frame_of_the_clicks(self, bpm: int) -> None:
        sound, truth = click_track(bpm)
        found = beats.analyse(sound, tracker="numpy")
        assert len(found.beats_s) == len(truth)
        assert max(nearest(found.beats_s, truth)) < FRAME_S
        assert found.bpm == pytest.approx(bpm, rel=0.01)

    @pytest.mark.parametrize("accent", [0, 1, 2, 3])
    def test_the_downbeat_phase_is_the_accented_beat(self, accent: int) -> None:
        sound, truth = click_track(128, accent_beat=accent)
        found = beats.analyse(sound, tracker="numpy")
        expected = truth[accent::4]
        assert len(found.downbeats_s) == len(expected)
        assert max(nearest(found.downbeats_s, expected)) < FRAME_S

    def test_a_silent_or_short_song_is_refused_with_the_reason(self) -> None:
        with pytest.raises(beats.BeatsError, match="silent"):
            beats.analyse(np.zeros(beats.RATE * 8), tracker="numpy")
        with pytest.raises(beats.BeatsError, match="shorter than 4 s"):
            beats.analyse(np.ones(beats.RATE), tracker="numpy")

    def test_a_bar_that_hits_harder_than_the_rest_is_a_hit(self) -> None:
        sound, truth = click_track(120)
        start = int(truth[12] * beats.RATE)
        sound[start : start + 800] += 0.9 * np.sin(2 * np.pi * 900 * np.arange(800) / beats.RATE)
        found = beats.analyse(sound, tracker="numpy")
        assert any(abs(hit - truth[12]) < FRAME_S for hit in found.hits_s)

    def test_forcing_beat_this_without_it_says_what_is_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(beats, "beat_this_gap", lambda: "the package torch is not installed")
        with pytest.raises(beats.BeatsError, match="torch is not installed"):
            beats.choose_tracker("beat-this")
        assert beats.choose_tracker("auto") == "numpy"


def write_wav(path: Path, sound: np.ndarray) -> None:
    data = (np.clip(sound, -1, 1) * 32000).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(beats.RATE)
        handle.writeframes(data.tobytes())


@requires_ffmpeg
class TestCommand:
    def test_the_file_has_the_song_analysis_shape_and_names_its_tool(self, tmp_path: Path) -> None:
        sound, truth = click_track(100)
        song = tmp_path / "song.wav"
        write_wav(song, sound)
        out, err = io.StringIO(), io.StringIO()
        code = main(
            ["beats", str(song), "--out", str(tmp_path / "a.json"), "--tracker", "numpy"], out, err
        )
        assert code == 0
        document = json.loads((tmp_path / "a.json").read_text())
        assert document["contract_version"] == "0.2.0"
        assert len(document["song"]["sha256"]) == 64
        assert document["method"]["beats"]["name"] == "ffkit beats numpy tracker"
        grid = load_song_grid(tmp_path / "a.json")
        assert len(grid.beats_s) == len(truth)
        assert max(nearest(grid.beats_s, truth)) < FRAME_S

    def test_a_file_that_exists_is_never_overwritten(self, tmp_path: Path) -> None:
        song = tmp_path / "song.wav"
        write_wav(song, click_track(100)[0])
        (tmp_path / "a.json").write_text("{}")
        err = io.StringIO()
        code = main(
            ["beats", str(song), "--out", str(tmp_path / "a.json"), "--tracker", "numpy"],
            io.StringIO(),
            err,
        )
        assert code == 1
        assert "never overwrites" in err.getvalue()
        assert (tmp_path / "a.json").read_text() == "{}"


class TestSongFile:
    def test_a_file_without_beats_is_refused_with_the_command_that_makes_one(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "vocal.json"
        path.write_text(json.dumps({"contract_version": "0.2.0", "vocal_activity": []}))
        with pytest.raises(GridError, match=r"ffkit beats SONG --out FILE"):
            load_song_grid(path)
        with pytest.raises(GridError, match="ffkit beats SONG --out FILE"):
            load_song_grid(tmp_path / "missing.json")
