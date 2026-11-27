"""beatfit end to end with the real ffmpeg: two takes with a flash at a known source frame and a
click track; after `ffkit beats`, `ffkit beatfit` and `ffkit render` each flash sits on a click."""

from __future__ import annotations

import io
import json
import subprocess
import wave
from itertools import pairwise
from pathlib import Path

import numpy as np
from builders import document, requires_ffmpeg, shot, stem
from ffkit.cli import main

pytestmark = requires_ffmpeg

FPS = 24
SIZE = {"width": 64, "height": 36}
RATE = 22050
# source frame of the flash in each take
FLASHES = {"a": 55, "b": 80}


def take_with_flash(path: Path, flash: int, rate: int = FPS) -> Path:
    source = f"color=c=black:s=64x36:r={rate}:d=6"
    box = f"drawbox=x=0:y=0:w=64:h=36:color=white:t=fill:enable='between(n,{flash},{flash + 2})'"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", source]
    command += ["-vf", box, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(path)]
    subprocess.run(command, check=True, timeout=60)
    return path


def click_wav(path: Path, *, seconds: float = 8.0, bpm: float = 120, offset: float = 0.5) -> Path:
    sound = np.zeros(int(seconds * RATE))
    t = np.arange(int(0.05 * RATE)) / RATE
    tick = 0.4 * np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 120)
    thump = 0.9 * np.sin(2 * np.pi * 70 * t) * np.exp(-t * 40)
    for index, when in enumerate(np.arange(offset, seconds - 0.3, 60 / bpm)):
        start = int(when * RATE)
        sound[start : start + len(t)] += tick + (thump if index % 4 == 0 else 0)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes((np.clip(sound, -1, 1) * 32000).astype("<i2").tobytes())
    return path


def flash_starts(video: Path) -> list[int]:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video)]
    command += ["-vf", "scale=4:4,format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(command, capture_output=True, check=True).stdout
    means = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 16).mean(axis=1)
    bright = means > 128
    return [i for i in range(len(bright)) if bright[i] and (i == 0 or not bright[i - 1])]


def click_times(video: Path) -> list[float]:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-vn", "-ac", "1"]
    command += ["-ar", "48000", "-f", "f32le", "-"]
    sound = np.abs(
        np.frombuffer(subprocess.run(command, capture_output=True, check=True).stdout, "<f4")
    )
    loud = np.flatnonzero(sound > 0.1 * sound.max())
    starts = [int(loud[0])]
    starts += [int(b) for a, b in pairwise(loud) if b - a > 48000 * 0.2]
    return [each / 48000 for each in starts]


def test_the_action_of_each_take_lands_on_a_click(tmp_path: Path) -> None:
    takes = {name: take_with_flash(tmp_path / f"{name}.mp4", FLASHES[name]) for name in FLASHES}
    song = click_wav(tmp_path / "song.wav")
    doc = document(
        [
            shot(
                "a", 1, file=str(takes["a"]), in_s=1.0, out_s=3.0, planned_s=2, audio_content="none"
            ),
            shot(
                "b", 2, file=str(takes["b"]), in_s=2.5, out_s=4.5, planned_s=2, audio_content="none"
            ),
        ],
        [stem("song", file=str(song), duration_s=4)],
        **SIZE,
    )
    manifest = tmp_path / "film.json"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    for name, frame in FLASHES.items():
        peak = {"t": frame / FPS, "onset_t": (frame - 1) / FPS, "strength": 1, "kind": "flash"}
        scan = {"schema": "ffkit-scan/1", "source": str(takes[name]), "duration_s": 6.0, "cuts": []}
        (tmp_path / f"scan_{name}.json").write_text(
            json.dumps({**scan, "peaks": [peak]}), encoding="utf-8"
        )

    err = io.StringIO()
    beats = tmp_path / "beats.json"
    assert (
        main(["beats", str(song), "--out", str(beats), "--tracker", "numpy"], io.StringIO(), err)
        == 0
    )
    fitted = tmp_path / "fitted.json"
    effects = tmp_path / "effects.json"
    args = ["beatfit", str(manifest), "--beats", str(beats), "--out", str(fitted)]
    args += ["--effects-out", str(effects), "--no-pace"]
    for name in FLASHES:
        args += ["--scan", str(tmp_path / f"scan_{name}.json")]
    assert main(args, io.StringIO(), err) == 0, err.getvalue()
    assert "land:" in err.getvalue()
    assert json.loads(effects.read_text()) == {}

    out = io.StringIO()
    assert main(["render", str(fitted), "--out", str(tmp_path / "out")], out, io.StringIO()) == 0
    master = tmp_path / "out" / "fitted_master.mov"
    clicks = click_times(master)
    flashes = [start / FPS for start in flash_starts(master)]
    assert len(flashes) == 2
    for flash in flashes:
        assert min(abs(flash - click) for click in clicks) <= 1 / FPS

    # the input manifest is untouched and the old windows would have missed the beats
    assert json.loads(manifest.read_text(encoding="utf-8")) == doc
    before = tmp_path / "before"
    assert main(["render", str(manifest), "--out", str(before)], io.StringIO(), io.StringIO()) == 0
    missed = [start / FPS for start in flash_starts(before / "film_master.mov")]
    assert max(min(abs(flash - click) for click in clicks) for flash in missed) > 1 / FPS


def test_beatfit_refuses_to_overwrite_and_without_beats_names_the_command(tmp_path: Path) -> None:
    take = take_with_flash(tmp_path / "a.mp4", 55)
    doc = document([shot("a", 1, file=str(take), in_s=1.0, out_s=3.0, planned_s=2)], **SIZE)
    manifest = tmp_path / "film.json"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    err = io.StringIO()
    assert (
        main(["beatfit", str(manifest), "--out", str(tmp_path / "x.json")], io.StringIO(), err) == 1
    )
    assert "ffkit beats SONG --out FILE" in err.getvalue()
    assert not (tmp_path / "x.json").exists()


def test_a_bound_footage_recap_renders_with_ranges_counted_at_the_clip_rate(tmp_path: Path) -> None:
    """The shape `dvr-manifest bind` writes for footage: a file, a clip id and source frames of
    the clip at its own rate (25 fps here, on a 30 fps timeline)."""
    clip = take_with_flash(tmp_path / "cam_a01.mp4", 50, rate=25)
    entry = {
        "origin": "footage",
        "clip_id": "cam_a01",
        "file": clip.name,
        "source_in_frame": 25,
        "source_out_frame": 100,
        "planned_s": 3,
        "audio_content": "none",
        "criticality": "must",
        "fallback": "skip",
    }
    doc = document([shot("f01", 1, **entry)], timeline_fps=30, **SIZE)
    manifest = tmp_path / "recap.json"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    out = io.StringIO()
    assert main(["render", str(manifest), "--out", str(tmp_path / "out")], out, io.StringIO()) == 0
    master = tmp_path / "out" / "recap_master.mov"
    # frame 50 of the 25 fps clip is second 2.0; the window starts at second 1.0
    assert flash_starts(master) == [30]
    assert "verdict: passed" in out.getvalue()
