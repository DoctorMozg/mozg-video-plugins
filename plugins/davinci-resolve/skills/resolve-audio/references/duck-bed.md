# Duck a music bed outside Resolve

<!-- toc:start -->

## Contents

- Why outside Resolve
- The order
- Planning the bed
- The script
- Running it
- Observed runs
- Not covered

<!-- toc:end -->

## Why outside Resolve

An audio item has one `AudioVolume`. The scripting API has no ducker, no sidechain, no compressor and no gain keyframe: the stub, the README and the CHANGELOG of 21.1.1.10 were searched for those names on 2026-10-19 (`audio-no-dynamics-eq-or-ducking-api`). The reel therefore baked the duck into the bed file: the bed fell 8 dB under each speech window, with an attack of 0.15 s and a release of 0.35 s. `duck_bed.py` does the same for any bed file and writes a new 24-bit WAV. Its envelope is the reel's (half-cosine ramps, the bed fully down when the speech starts and rising when it ends), written again here, not copied.

Cutting the bed on the timeline into pieces with different `AudioVolume` values and fades is a possible alternative. It was never tried: UNTESTED.

## The order

1. Plan the sections and write the request: `dvr-music-plan` (next section).
1. Generate the music. The call itself is outside the plugin. The reel used `elevenlabs/music/v2.5` through fal.ai at $0.60 a minute: a request of 26.4 s cost $0.2637, and three seeds of one plan plus one single-prompt request cost $1.055. The takes differed a great deal: one seed all but dropped out in the verse and the build, another stayed flat, the single prompt had almost no final hit. Several takes are measured against the plan, and one is chosen by its numbers.
1. Measure the takes against the request with `ffkit music check-plan /abs/take1.mp3 /abs/take2.mp3 --plan /abs/request_s11.json --bpm 136.5` (the ffmpeg-render plugin: tempo against the request, steadiness of the beat, level per section, the strongest hit at each section start, loudness; `--json OUT` keeps the raw numbers) and choose one by its numbers. The plugin is installed with the suite bundle; without it there is no plan check here. Aligning the beat is not covered here. The reel stretched its bed by 0.99522 so that its beats met the hit frames to within 0.03 frames.
1. Duck last. The windows are timeline seconds, so any stretch or trim after the duck would move the ducks off the speech. A bed laid across the runs of its scenes (`bed_for`, `resolve-assemble-ai-media`) plays its file on from run to run, so there timeline seconds are not file seconds: move each window into the file's time first, as `dvr-prepare` does for the beds it bakes. `duck_bed.py` takes the windows as given.
1. Import the WAV with `resolve-media-pool`, place it on the bed track with `resolve-timeline`, then set its gain and fades (`references/mix-script.md`).
1. Render the plain cut and the cut with the bed and measure the speech windows (`references/measure-master.md`).

The music licence is unverified for a bed made this way: for the reel no source was found for what applies, and the cut was posted without music. The user decides before the file leaves the machine.

## Planning the bed

`dvr-music-plan` writes the request for a music model that plans by sections, one chunk of whole bars each, and prints the minutes it will bill. Ran on 2026-10-19 with a four-section plan:

```json
[
  {"name": "Intro", "bars": 2, "direction": "sparse pulse, room to speak", "styles": ["minimal electronic", "dry drums"]},
  {"name": "Verse", "bars": 4, "direction": "steady groove under dialogue", "styles": ["electronic", "muted bass"], "adherence": "high"},
  {"name": "Drop", "bars": 4, "direction": "full band, big hit on bar one", "styles": ["electronic", "heavy bass"]},
  {"name": "Outro", "bars": 2, "direction": "decay to a final hit", "styles": ["electronic"]}
]
```

```bash
dvr-music-plan --sections /abs/sections.json --seed 11 --bpm 136.5 --out /abs/request_s11.json
```

| Case                                                                 | Exit | Output                                                                                                              |
| -------------------------------------------------------------------- | ---- | ------------------------------------------------------------------------------------------------------------------- |
| The plan above                                                       | 0    | `0.35163` (billed minutes); the file holds `composition_plan`, `seed` and `output_format` (default `mp3_48000_192`) |
| `--out` names an existing file                                       | 2    | `already exists and is never overwritten; name a new file`, nothing written                                         |
| A section key that is not name, bars, direction, styles or adherence | 2    | `unknown keys ['mood']` and the list of the allowed ones                                                            |
| A section of 1 bar at 136.5 BPM                                      | 2    | `would last 1758 ms ... outside 3000-120000 ms`: at this tempo a section needs 2 bars                               |
| `--sections` given the JSON text instead of a path                   | 2    | `No such file or directory`: the option takes a FILE (`--sections FILE` in the help)                                |
| `--seed -1`                                                          | 2    | `seed must be a whole number, 0 or more`                                                                            |

Each section becomes a chunk with its length in milliseconds (4 bars = 7033 ms), its styles, and built-in negative styles (vocals, singing, lyrics, rap, spoken words, choir), because a voice in the bed would fight the words. The chunk limits are the music service's as they stood when the module was written; they were not re-checked live. One request per seed: the same file with another `--seed` gives another take.

## The script

```python
"""Ducks a music bed under speech windows and writes it as a new 24-bit WAV."""

from __future__ import annotations

import argparse
import math
import os
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile
from dvrkit.commands import run_captured
from dvrkit.errors import ResolveError

SAMPLE_RATE = 48_000
CHANNELS = 2
DECODE_TIMEOUT_S = 300.0
MIN_WINDOW_S = 0.1
# A 24-bit file rounds every sample by at most half a step of 1 / 2**23; this leaves room.
WRITE_TOLERANCE = 1e-6

Audio = npt.NDArray[np.float64]
Window = tuple[float, float]


@dataclass(frozen=True)
class Ducking:
    """How far the bed falls and how fast; the defaults are the phone-footage reel's, a starting point."""

    depth_db: float = 8.0
    attack_s: float = 0.15
    release_s: float = 0.35

    def __post_init__(self) -> None:
        if not all(math.isfinite(n) for n in (self.depth_db, self.attack_s, self.release_s)):
            raise ResolveError("depth, attack and release must be finite numbers")
        if self.depth_db < 0 or self.attack_s <= 0 or self.release_s <= 0:
            raise ResolveError("depth must be 0 dB or more; attack and release above 0 s")


@dataclass(frozen=True)
class Job:
    """Windows count in timeline seconds; bed_start is where the bed's first sample plays."""

    source: Path
    out: Path
    windows: tuple[Window, ...]
    bed_start: float = 0.0
    ducking: Ducking = field(default_factory=Ducking)


def decode(path: Path) -> Audio:
    """The file as stereo floats at 48 kHz; ffmpeg decodes, so any format it reads will do."""
    argv = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", str(CHANNELS)]
    argv += ["-ar", str(SAMPLE_RATE), "-f", "f32le", "-"]
    raw = run_captured(argv, DECODE_TIMEOUT_S).stdout
    if not raw or len(raw) % (4 * CHANNELS):
        raise ResolveError(f"{path.name} decoded to {len(raw)} bytes, not whole stereo frames")
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64).reshape(-1, CHANNELS)


def require_headroom(samples: Audio, name: str) -> None:
    """A 24-bit WAV holds nothing above full scale; it would clip without a word."""
    peak = float(np.max(np.abs(samples)))
    if peak > 1.0:
        raise ResolveError(
            f"{name} peaks at {20 * math.log10(peak):+.1f} dBFS: lower the bed first"
        )


def place_windows(job: Job, seconds: float) -> list[Window]:
    """The windows on the bed file's own clock, cut to its length; one that misses it is refused."""
    if not math.isfinite(job.bed_start):
        raise ResolveError(f"bed start {job.bed_start} is not a finite number of seconds")
    placed: list[Window] = []
    for start, end in job.windows:
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ResolveError(f"window {start}-{end} s must hold finite numbers")
        first, last = max(start - job.bed_start, 0.0), min(end - job.bed_start, seconds)
        if last - first < MIN_WINDOW_S:
            raise ResolveError(
                f"window {start:g}-{end:g} s leaves under {MIN_WINDOW_S:g} s on the bed, "
                f"which plays from {job.bed_start:g} s to {job.bed_start + seconds:.2f} s"
            )
        placed.append((first, last))
    return placed


def duck_envelope(length: int, windows: Sequence[Window], ducking: Ducking) -> Audio:
    """Gain per sample: 1 outside the windows, depth_db down inside, half-cosine ramps around."""
    floor = 10 ** (-ducking.depth_db / 20)
    time = np.arange(length) / SAMPLE_RATE
    gain = np.ones(length)
    for start, end in windows:
        # The bed is fully down when the speech starts and begins to rise when it ends.
        down = np.clip((time - (start - ducking.attack_s)) / ducking.attack_s, 0.0, 1.0)
        up = np.clip((time - end) / ducking.release_s, 0.0, 1.0)
        depth = np.clip(np.cos(np.pi * up) / 2 - np.cos(np.pi * down) / 2, 0.0, 1.0)
        gain = np.minimum(gain, 1.0 - (1.0 - floor) * depth)
    return gain


def drop_in_window(source: Audio, ducked: Audio, window: Window) -> str:
    """The bed's level against its source inside a window, as a sentence for the report."""
    first, last = (round(t * SAMPLE_RATE) for t in window)
    before = float(np.sqrt(np.mean(source[first:last] ** 2)))
    after = float(np.sqrt(np.mean(ducked[first:last] ** 2)))
    if before == 0:
        return "the bed is silent there"
    return f"bed {-20 * math.log10(after / before):.2f} dB down"


def write_new_wav(out: Path, samples: Audio) -> None:
    """24-bit PCM under a name of its own, linked into place; a file that appeared stays."""
    partial = out.with_name(f"{out.name}.{uuid.uuid4().hex}.part")
    try:
        soundfile.write(str(partial), samples, SAMPLE_RATE, subtype="PCM_24", format="WAV")
        os.link(partial, out)
    except FileExistsError as error:
        raise ResolveError(f"{out} appeared meanwhile and is not replaced") from error
    except (OSError, soundfile.LibsndfileError) as error:
        raise ResolveError(f"could not write {out}: {error}") from error
    finally:
        partial.unlink(missing_ok=True)


def read_back(out: Path, expected: Audio) -> float:
    """The largest gap between the file on disk and the samples that were meant to be in it."""
    try:
        written, rate = soundfile.read(str(out), dtype="float64", always_2d=True)
    except (OSError, soundfile.LibsndfileError) as error:
        raise ResolveError(f"{out.name} cannot be read back: {error}") from error
    if rate != SAMPLE_RATE or written.shape != expected.shape:
        raise ResolveError(f"{out.name} reads back as {rate} Hz {written.shape}")
    return float(np.max(np.abs(written - expected)))


def require_paths(job: Job) -> None:
    if not job.source.is_absolute() or not job.out.is_absolute():
        raise ResolveError("give absolute paths for the bed and the output")
    if not job.source.is_file():
        raise ResolveError(f"{job.source} is not a file")
    if job.out.exists():
        raise ResolveError(f"{job.out} exists and is never overwritten: give a new name")
    if job.out.suffix.lower() != ".wav":
        raise ResolveError(f"{job.out.name} must end in .wav: PCM keeps the bed sample-exact")


def duck(job: Job) -> list[str]:
    require_paths(job)
    bed = decode(job.source)
    require_headroom(bed, job.source.name)
    seconds = len(bed) / SAMPLE_RATE
    placed = place_windows(job, seconds)
    ducked = bed * duck_envelope(len(bed), placed, job.ducking)[:, None]
    lines = [
        f"window {start:g}-{end:g} s: {drop_in_window(bed, ducked, own)}"
        f" (asked {job.ducking.depth_db:g} dB)"
        for (start, end), own in zip(job.windows, placed, strict=True)
    ]
    write_new_wav(job.out, ducked)
    gap = read_back(job.out, ducked)
    if gap > WRITE_TOLERANCE:
        raise ResolveError(
            f"{job.out.name} differs from the samples by {gap:.2e}: do not import it"
        )
    return [*lines, f"wrote {job.out} ({seconds:.2f} s, read-back gap {gap:.1e})"]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bed", type=Path, help="absolute path of the music file")
    parser.add_argument("out", type=Path, help="absolute path of the .wav to write; must not exist")
    parser.add_argument(
        "--window",
        nargs=2,
        type=float,
        action="append",
        required=True,
        metavar=("START", "END"),
        help="speech window in timeline seconds; repeat for more",
    )
    parser.add_argument(
        "--bed-start", type=float, default=0.0, help="timeline second of the bed's first sample"
    )
    parser.add_argument("--depth", type=float, default=Ducking.depth_db, help="dB down inside")
    parser.add_argument("--attack", type=float, default=Ducking.attack_s, help="s before speech")
    parser.add_argument("--release", type=float, default=Ducking.release_s, help="s after speech")
    args = parser.parse_args(argv)
    try:
        ducking = Ducking(args.depth, args.attack, args.release)
        windows = tuple((start, end) for start, end in args.window)
        print("\n".join(duck(Job(args.bed, args.out, windows, args.bed_start, ducking))))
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
PYTHONPATH="<plugin>/src" timeout 300 python3 -B duck_bed.py /abs/bed.mp3 /abs/bed_ducked_v1.wav --window 2 5 --window 8 10 --bed-start 1.6
```

| Argument                           | Meaning                                                                                                                                                                                                                                              |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `bed`, `out`                       | Absolute paths. The output ends in `.wav` and must not exist: a new name for every run                                                                                                                                                               |
| `--window START END`               | A speech window in timeline seconds; repeat for more. The voice items' starts and ends, from the table that `mix_levels.py` prints, divided by the frame rate. Word times from a transcript would be tighter and were never tried as input: UNTESTED |
| `--bed-start`                      | The timeline second at which the file's first sample plays: the item's start minus the seconds skipped at its head. Negative when the item enters the file late. Default 0                                                                           |
| `--depth`, `--attack`, `--release` | 8 dB, 0.15 s and 0.35 s, the reel's numbers and a starting point. The attack ends when the speech starts, the release begins when it ends                                                                                                            |

The bed is decoded by ffmpeg to stereo float at 48 kHz, ducked, and written as 24-bit PCM. A mono bed becomes stereo at 3.01 dB less in each channel (measured: peak 0.125 became 0.0884 in both); its integrated loudness stays the same, -21.8 LUFS before and after. A bed that peaks above full scale is refused, since the WAV would clip without a word. The file is written under a temporary name and linked into place, so an existing file is never replaced, and it is read back: a gap above 1e-6 from the intended samples raises, and that file is not imported. A window is cut to the length of the bed; one that leaves under 0.1 s of it is refused.

Output: one line per window (`window 2-5 s: bed 8.00 dB down (asked 8 dB)`), then `wrote PATH (12.00 s, read-back gap 1.2e-07)`. Exit status 0 done, 1 with a `failed:` line on stderr, 2 usage, 124 timeout. The script names no Resolve call, so the backup gate does not apply (the real `GuardEngine` returned no decision for it).

## Observed runs

Ran on 2026-10-19 on a stand-in 12 s bed (two steady tones, an mp3 like a music model returns), not on music from a generator. The ducked files were measured with `measure_master.py`.

| Case                                                                                                            | Exit | Output                                                                                            |
| --------------------------------------------------------------------------------------------------------------- | ---- | ------------------------------------------------------------------------------------------------- |
| Two windows, 2 to 5 s and 8 to 10 s                                                                             | 0    | 8.00 dB down in both; measured -33.6 LUFS inside the windows against -25.6 LUFS outside           |
| `--bed-start 1.6`, the same windows                                                                             | 0    | 8.00 dB down; measured -33.6 LUFS at file seconds 0.6 to 3.2 and 6.6 to 8.2, -25.6 LUFS at 4 to 6 |
| `--bed-start -1.6`, window 2 to 5 s                                                                             | 0    | 8.00 dB down; measured -33.6 LUFS at file seconds 3.8 to 6.4, -25.6 LUFS at 8 to 10               |
| Speech starts before the bed; speech runs past the end of the bed                                               | 0    | the window is cut to the bed                                                                      |
| Overlapping windows 1 to 4 s and 3 to 6 s on a mono bed                                                         | 0    | one dip over the union: -29.8 LUFS at 1.2 to 5.8 s against -21.8 LUFS outside                     |
| A mono 44.1 kHz bed with `--depth 12`                                                                           | 0    | 12.00 dB down; `ffprobe` of the output reads `pcm_s24le`, 48000 Hz, 2 channels                    |
| A silent bed                                                                                                    | 0    | `the bed is silent there`                                                                         |
| A bed that peaks above full scale                                                                               | 1    | `peaks at +1.0 dBFS: lower the bed first`                                                         |
| A window outside the bed, of 0.05 s, reversed, `nan` or `inf`                                                   | 1    | `failed:` naming the window                                                                       |
| Negative depth, attack 0, `nan` release, `nan` bed start                                                        | 1    | `failed:` naming the value                                                                        |
| Relative path, missing bed, existing output, output not `.wav`, a text file as the bed, a missing output folder | 1    | `failed:` naming the path                                                                         |
| No `--window`; `--window` with one number; no arguments                                                         | 2    | argparse usage                                                                                    |

`ruff`, `ruff format --check` and `mypy --strict` pass.

## Not covered

UNTESTED unless a measurement says otherwise:

- The generator call and the music itself: nobody has listened to a bed of this kind. The stand-in is two steady tones; a real mix may need another depth.
- Beat alignment and the stretch. The beats come from `ffkit beats`; no bed was aligned to them here.
- Importing a WAV written by this script into Resolve. A mono 24-bit PCM WAV imported and was placed in the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10); a .mov with stereo sound imported too (the pan run). A stereo 24-bit WAV is neither of those, and the script's own file was never imported.
- A bed with more than 2 channels: ffmpeg folds it down to stereo, which was not checked.
- Splitting the bed on the timeline instead of baking the duck.

Hand-offs: importing the WAV, `resolve-media-pool` (AAC input renders silent: `media-pool-aac-input-silent`; hence WAV). Placing it, `resolve-timeline`. Gain and fades, `references/mix-script.md`. Measuring the result, `references/measure-master.md`.
