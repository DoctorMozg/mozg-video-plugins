# Measure a rendered master

<!-- toc:start -->

## Contents

- What it answers
- Reading the numbers
- The script
- Running it
- Observed runs
- Not covered

<!-- toc:end -->

A read-back is not a sound (`python-setter-return-values-lie`, `verify-settings-do-not-prove-the-file`). The only number that counts for a mix is one measured on a rendered file. `measure_master.py` measures a master in windows and, given the same cut rendered without the music, says how far under the voices the bed sits. It needs no Resolve: it reads two files with `ffprobe` and `ffmpeg`.

The commands for a single file (silence, level, channels, loudness, true peak) are in `resolve-verify`, `references/ffmpeg-recipes.md`, section 7. They are not repeated here.

## What it answers

- How loud is the master, in LUFS and true peak, over the whole file and over each window asked for?
- With `--plain`, the cut rendered without the music: how loud is that, and how loud is the difference between the two? The difference is the bed, because the two masters are the same render except for the bed. The script subtracts the sound of one from the other (`amerge` and `pan`) and measures the remainder.
- How far does the master lie from the mix the timeline held? Not this script: `dvr-render run --plan PLAN` (`resolve-render`) reads each sound item's gain, fades and switch at the plan's places before the render, sums that mix from the files and reports the residual over the whole master and over each item (`mix_residual` past -30 dB, a limit UNTESTED beyond one master; `mix_not_modelled` for what the sum leaves out). It warns and never fails a run.

Both masters must be video renders of the same range. An audio-only render is not an option: its start is refused unpredictably (`render-audio-only-start-refused`; the reel measures sound from its ProRes masters, 7.4 s to 8.1 s each). The master is rendered by `resolve-render` as ProRes with 24-bit PCM, 48 kHz stereo. The cut with music is best made as a copy of the finished cut, because a copy keeps volumes and fades (`timeline-duplicate-carries-grade`).

## Reading the numbers

- Windows answer a bed question, the whole-file line does not. On stand-in masters made with ffmpeg (a 220 Hz tone as the voice in 2 to 5 s and 8 to 10 s of 12 s, a quiet two-tone bed ducked 8 dB under it), the plain cut read -19.5 LUFS over the whole file and the cut with the bed read -21.5 LUFS: a bed lowers the whole-file number. The speech window read -19.0 LUFS plain and -18.8 LUFS with the bed. The gate is the reason: blocks under 10 LU below the average of the loud blocks are left out, and a quiet bed fills the gaps that the gate had dropped (BS.1770 gating: blocks of 400 ms, absolute gate at -70 LUFS, relative gate 10 LU under the average of the blocks above it; read in the Audacity manual, page "Perceived Loudness (EBU R 128)", the standard text itself was not read).
- The bed line reads `bed N LU under plain` where the plain cut has speech. Where the plain cut is silent, the line says `nothing in plain here`: there is no voice to compare with. Where the bed is silent, it says `no bed here`.
- A window shorter than 0.4 s reads the -70 LUFS floor, so the script refuses it. Windows are seconds from the start of the file. A master that starts at a timecode offset is measured from its first sample (the script zeroes the timestamps first).
- The starting points of the reel: plain cut -19.3 LUFS and -1.5 dBTP, cut with music -18.6 LUFS and -0.7 dBTP; the bed at least 12 LU under the voices in the speech windows (22.8 LU and 14.3 LU there). These are limits that sit between that reel's measurements, not rules. Resolve masters are quiet by design (`deliver-rendered-master-is-quiet`); the level of the delivery file is `resolve-deliver`'s.

## The script

```python
"""Loudness of a rendered master by window; with --plain the bed is the music master less it."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from dvrkit.commands import run_captured, run_text
from dvrkit.deliver import Loudness
from dvrkit.deliver_parse import parse_ebur128
from dvrkit.errors import ResolveError

TIMEOUT_S = 300.0
# The integrated loudness gates on 400 ms blocks, so a shorter window reads the -70 LUFS floor.
MIN_WINDOW_S = 0.4
FLOOR_LUFS = -70.0
# Masters of one timeline differ by less than a frame; more means they cover different ranges.
MAX_LENGTH_GAP_S = 0.05


@dataclass(frozen=True)
class Sound:
    path: Path
    sample_rate: int
    channels: int
    seconds: float


@dataclass(frozen=True)
class Window:
    start: float
    end: float

    @property
    def label(self) -> str:
        return f"{self.start:g}-{self.end:g} s"


def positive(*readings: object) -> float:
    """The first reading that is a number above 0; ffprobe says N/A for what a container lacks."""
    for reading in readings:
        try:
            seconds = float(str(reading))
        except ValueError:
            continue
        if seconds > 0:
            return seconds
    raise ResolveError("ffprobe gave no length for the sound")


def sound_of(path: Path) -> Sound:
    """The first sound stream of a file; a relative path, a missing file or no sound is refused."""
    if not path.is_absolute():
        raise ResolveError(f"{path} is a relative path: give an absolute one")
    if not path.is_file():
        raise ResolveError(f"{path} is not a file")
    entries = "stream=sample_rate,channels,duration:format=duration"
    argv = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", entries]
    try:
        data = json.loads(run_text([*argv, "-of", "json", str(path)], timeout=60.0))
    except json.JSONDecodeError as error:
        raise ResolveError(f"ffprobe printed no JSON for {path.name}") from error
    streams = data.get("streams") or []
    if not streams:
        raise ResolveError(f"{path.name} has no sound stream")
    stream = streams[0]
    seconds = positive(stream.get("duration"), data.get("format", {}).get("duration"))
    return Sound(path, int(stream["sample_rate"]), int(stream["channels"]), seconds)


def check_pair(master: Sound, plain: Sound) -> None:
    if master.path == plain.path:
        raise ResolveError("the master and --plain are the same file: the difference is silence")
    for sound in (master, plain):
        if sound.channels != 2:
            raise ResolveError(f"{sound.path.name} has {sound.channels} channels, not 2")
    if master.sample_rate != plain.sample_rate:
        raise ResolveError(f"{master.sample_rate} Hz against {plain.sample_rate} Hz")
    if abs(master.seconds - plain.seconds) > MAX_LENGTH_GAP_S:
        raise ResolveError(
            f"the masters run {master.seconds:.2f} s and {plain.seconds:.2f} s: "
            "render both from the same range"
        )


def check_window(window: Window, seconds: float) -> None:
    if window.start < 0 or window.end - window.start < MIN_WINDOW_S:
        raise ResolveError(
            f"window {window.label} must start at 0 or later and last {MIN_WINDOW_S:g} s or more"
        )
    if window.end > seconds:
        raise ResolveError(f"window {window.label} ends after the {seconds:.2f} s of the sound")


def measure(sources: Sequence[Path], window: Window | None) -> Loudness:
    """EBU R128 loudness of the first file, or of the first less the second."""
    cut = "" if window is None else f"atrim=start={window.start}:end={window.end},"
    # PTS is zeroed first, since a master may start at a timecode offset; atrim counts from zero.
    tail = f"asetpts=PTS-STARTPTS,{cut}ebur128=peak=true:framelog=quiet[out]"
    head = "[0:a:0]"
    if len(sources) == 2:
        head = "[0:a:0][1:a:0]amerge=inputs=2,pan=stereo|c0=c0-c2|c1=c1-c3,"
    argv = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats"]
    for source in sources:
        argv += ["-i", str(source)]
    argv += ["-filter_complex", head + tail, "-map", "[out]", "-f", "null", "-"]
    return parse_ebur128(run_captured(argv, TIMEOUT_S).stderr)


def line(label: str, master: Loudness, plain: Loudness | None, bed: Loudness | None) -> str:
    parts = [f"{label:<14}"]
    if plain is None or bed is None:
        parts.append(f"{master.integrated:6.1f} LUFS, true peak {master.true_peak:5.1f} dBTP")
        return " ".join(parts)
    parts.append(f"master {master.integrated:6.1f} LUFS, true peak {master.true_peak:5.1f} dBTP")
    parts += [f"plain {plain.integrated:6.1f} LUFS", f"bed {bed.integrated:6.1f} LUFS"]
    if plain.integrated <= FLOOR_LUFS:
        parts.append("nothing in plain here")
    elif bed.integrated <= FLOOR_LUFS:
        parts.append("no bed here")
    else:
        parts.append(f"bed {plain.integrated - bed.integrated:.1f} LU under plain")
    return " | ".join(parts)


def report(master: Sound, plain: Sound | None, windows: Sequence[Window]) -> list[str]:
    lines: list[str] = []
    for window in (None, *windows):
        label = "whole file" if window is None else window.label
        loud = measure([master.path], window)
        if plain is None:
            lines.append(line(label, loud, None, None))
        else:
            quiet = measure([plain.path], window)
            lines.append(line(label, loud, quiet, measure([master.path, plain.path], window)))
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("master", type=Path, help="absolute path of the rendered master")
    parser.add_argument("--plain", type=Path, help="the same range rendered without the music")
    parser.add_argument(
        "--window",
        nargs=2,
        type=float,
        action="append",
        default=[],
        metavar=("START", "END"),
        help="seconds from the start of the file; repeat for more windows",
    )
    args = parser.parse_args(argv)
    try:
        master = sound_of(args.master)
        plain = sound_of(args.plain) if args.plain else None
        shortest = master.seconds
        if plain is not None:
            check_pair(master, plain)
            shortest = min(master.seconds, plain.seconds)
        windows = [Window(start, end) for start, end in args.window]
        for window in windows:
            check_window(window, shortest)
        print("\n".join(report(master, plain, windows)))
    except ResolveError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

## Running it

Save the file outside the plugin, in the working folder of the task. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). As its own Bash call:

```bash
PYTHONPATH="<plugin>/src" timeout 300 python3 -B measure_master.py /abs/master_music.mov --plain /abs/master_plain.mov --window 2 5 --window 8 10
```

The paths are absolute. Without `--plain` the script prints loudness and true peak per window. The script names no Resolve call, so the backup gate does not apply (the real `GuardEngine` returned no decision for it, with and without a fresh backup). Exit status 0 done, 1 with a `failed:` line on stderr, 2 usage, 124 timeout.

## Observed runs

Ran on 2026-10-19 on stand-in masters made with ffmpeg (ProRes with 24-bit PCM, 12 s, 48 kHz stereo), not on Resolve renders. `ruff`, `ruff format --check` and `mypy --strict` pass.

| Case                                                                                  | Exit | Output                                                                                                                                                              |
| ------------------------------------------------------------------------------------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Plain master, three windows                                                           | 0    | whole file -19.5 LUFS; 2 to 5 s -19.0 LUFS and 8 to 10 s -19.0 LUFS; 5.5 to 7.5 s -70.0 LUFS (silence)                                                              |
| Music master against plain                                                            | 0    | whole file master -21.5, plain -19.5, bed -27.8 (8.3 LU under); 2 to 5 s master -18.8, plain -19.0, bed -33.6 (14.6 LU under); 5.5 to 7.5 s `nothing in plain here` |
| Master with a start time of 3600 s (a timecode offset)                                | 0    | the same numbers as the plain master at 0 s                                                                                                                         |
| That master as the music master against a plain master at 0 s                         | 0    | bed -70.0 LUFS, `no bed here`: the two files are paired from their first samples                                                                                    |
| The music master at 0 s against a plain master at 3600 s                              | 0    | the numbers of the music case above                                                                                                                                 |
| Relative path; missing file; picture without sound; text file; truncated master       | 1    | `failed:` naming the file and the cause                                                                                                                             |
| `--plain` is the master itself; plain 6 s against 12 s; a mono file against `--plain` | 1    | `failed:` naming the mismatch                                                                                                                                       |
| Window past the end; window of 0.2 s; window starting before 0                        | 1    | `failed:` naming the window                                                                                                                                         |
| No arguments; `--window` with one number                                              | 2    | argparse usage                                                                                                                                                      |

## Not covered

UNTESTED unless a measurement says otherwise:

- Real Resolve masters. Every number above comes from stand-in files. The reel's masters were measured with its own tools, and the measurement method here was not run on them.
- Real speech and real music. The stand-ins are steady tones; masking, intelligibility and taste need a listener.
- The sample-exact check of the reel: the music master less the plain one, against the bed file times its gain, measured at -120.5 dB there with a limit of at most -70 dB, and the residual against the mix the plan predicts, -81.5 dB with a limit of at most -60 dB. The library has the functions (`dvrkit.audio_measure`: `read_wav`, `mix_down`, `residual_db`); no script of this skill runs them. `dvr-render run` reads its master in blocks for three faults (a stereo stem whose side is gone, clipped runs or a true peak above 0 dBTP, digital silence where the plan has sound) and, with `--plan`, for the residual against the live mix; its thresholds are tested on stand-in files only.
- A master that is not 2 channels: refused, not folded down (checked on a mono and a 5.1 file through MasterSound, 2026-11-19; the standalone script and stems stay UNTESTED).
- Stems and per-track renders.

Hand-offs: rendering the masters, `resolve-render`. Delivery level and the limiter, `resolve-deliver`. A single-file sound check and the thresholds table, `resolve-verify`.
