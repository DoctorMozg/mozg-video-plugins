# Probe and convert before import

<!-- toc:start -->

## Contents

- What to probe, and what each finding means
- The probe script
- Running it
- Converting by hand
- Not covered

<!-- toc:end -->

Resolve decodes more than it plays back. An import can return a clip for a file whose sound renders as silence, and only the Resolve log says so. The cheap check comes before the import: `ffprobe` the file, decide, convert outside Resolve, import the result. The original file stays untouched.

## What to probe, and what each finding means

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10, Linux), including an audio ingest run (one tone per codec and container, one render, the level of every slot; the PCM class read -30.1 dBFS).

| ffprobe shows                                                     | Resolve does                                                                                                                                                   | Do                                                                                                                              |
| ----------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| AAC sound (mp4, mov, mkv, m4a)                                    | Imports; `Audio Codec` reads `AAC`; the render holds silence (-120 dBFS). Only the log says "Failed to decode the audio samples" (media-pool-aac-input-silent) | Convert the sound to PCM, keep the picture stream                                                                               |
| `.ogg`, `.opus` or `.ac3` as a file of its own                    | Does not import: `ImportMedia` answers `[]` (media-pool-unsupported-audio-files)                                                                               | Convert to `.wav`                                                                                                               |
| WebM with Opus                                                    | Imports as `Video` with `Audio Ch` `0` and an empty `Audio Codec`; the render holds silence                                                                    | The script refuses it, because a stream copy of VP9 into mov was not tried (UNTESTED). Transcode the picture on purpose, or ask |
| AC3 sound inside mkv                                              | Imports; renders about 25 dB too loud (-5.1 dBFS against -30.1 for the same tone as PCM)                                                                       | Convert the sound to PCM                                                                                                        |
| `pcm_s16le`, `pcm_s24le`, `pcm_s16be` (aiff), FLAC, MP3           | Decode and render as sound (MP3 reads 0.3 to 0.4 dB off)                                                                                                       | Import as they are                                                                                                              |
| Another PCM variant (float, 32-bit, u-law)                        | Not run: UNTESTED                                                                                                                                              | The script converts it to `pcm_s24le`                                                                                           |
| A file still being written                                        | A fragmented mp4 imports as `[]`; a growing MXF imports and `MonitorGrowingFile` answers True, yet the frame count never changes (media-pool-growing-file)     | Import finished files only; the script waits for the size to settle                                                             |
| `r_frame_rate` 30/1 with a lower `avg_frame_rate` (variable rate) | A 30/1 HEVC phone clip read as 29.97 fps and 2184 frames (media-pool-vfr-phone-clip-rate)                                                                      | Frame rate and count for placement come from Resolve after the import; `ffprobe` describes the source file only                 |

## The probe script

Ran on 2026-10-19 against scratch files with ffprobe and ffmpeg 6.1.1: an AAC mp4, an AC3 mkv, a WebM with VP9 and Opus, a silent mp4, an `.ogg`, an `.opus`, an `.ac3`, a variable-rate mp4, and PCM, float and aiff audio. Each converted or passed through as the table says; the WebM was refused. `ruff` and `mypy --strict` pass. It does not touch Resolve, so it needs no backup, and the real `GuardEngine` judged its run command as nothing to add (no decision, with or without a backup).

```python
"""Probe media with ffprobe and convert what Resolve decodes badly; prints the paths to import."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from dvrkit.commands import run_captured, run_text
from dvrkit.errors import ResolveError

PROBE_FIELDS = (
    "stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames,"
    "sample_rate,channels:format=duration"
)
# Measured to render as sound on Studio 21.1.1.10; any other audio codec is converted.
MEASURED_SOUND = ("pcm_s16le", "pcm_s24le", "pcm_s16be", "flac", "mp3")
# Picture codecs that imported on Studio; a stream copy into mov leaves them untouched.
COPYABLE_PICTURE = ("h264", "hevc", "dnxhd")
SETTLE_S = 2.0
CONVERT_TIMEOUT_S = 600.0


@dataclass(frozen=True)
class Picture:
    codec: str
    size: tuple[int, int]
    frames: int
    nominal_rate: Fraction  # r_frame_rate
    average_rate: Fraction  # avg_frame_rate


@dataclass(frozen=True)
class Sound:
    codec: str
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class MediaFacts:
    path: Path
    picture: Picture | None
    sound: Sound | None

    def describe(self) -> str:
        parts = [self.path.name]
        if self.picture:
            pic = self.picture
            parts.append(
                f"picture {pic.codec} {pic.size[0]}x{pic.size[1]} {pic.frames} frames "
                f"r={float(pic.nominal_rate):.3f} avg={float(pic.average_rate):.3f}"
            )
        if self.sound:
            parts.append(
                f"sound {self.sound.codec} {self.sound.sample_rate} Hz x{self.sound.channels}"
            )
        return "; ".join(parts)


def _rate(text: object) -> Fraction:
    try:
        return Fraction(str(text))
    except (ValueError, ZeroDivisionError):
        return Fraction(0)  # ffprobe prints 0/0 for a stream without a rate


def _first(streams: Sequence[Mapping[str, Any]], kind: str) -> Mapping[str, Any] | None:
    return next((s for s in streams if s.get("codec_type") == kind), None)


def _picture(stream: Mapping[str, Any], duration: float) -> Picture:
    nominal, average = _rate(stream.get("r_frame_rate")), _rate(stream.get("avg_frame_rate"))
    counted = str(stream.get("nb_frames", ""))
    # mkv and webm carry no frame count; the duration times the average rate stands in.
    frames = int(counted) if counted.isdigit() else round(duration * float(average or nominal))
    size = (int(stream.get("width", 0)), int(stream.get("height", 0)))
    return Picture(str(stream["codec_name"]), size, frames, nominal, average)


def require_file(path: Path) -> None:
    if not path.is_absolute():
        raise ResolveError(f"{path}: Resolve is another process, so a relative path imports as []")
    if not path.is_file():
        raise ResolveError(f"{path} is not a file")


def probe(path: Path) -> MediaFacts:
    """First picture stream and first sound stream of a file; raises when it has neither."""
    require_file(path)
    argv = ["ffprobe", "-v", "error", "-show_entries", PROBE_FIELDS, "-of", "json", str(path)]
    try:
        data = json.loads(run_text(argv, timeout=60.0))
    except json.JSONDecodeError as error:
        raise ResolveError(f"ffprobe printed no JSON for {path.name}") from error
    streams = data.get("streams", [])
    duration = float(data.get("format", {}).get("duration") or 0)
    picture, sound = _first(streams, "video"), _first(streams, "audio")
    if picture is None and sound is None:
        raise ResolveError(f"{path.name} holds neither picture nor sound")
    return MediaFacts(
        path,
        _picture(picture, duration) if picture else None,
        Sound(
            str(sound["codec_name"]),
            int(sound.get("sample_rate", 0)),
            int(sound.get("channels", 0)),
        )
        if sound
        else None,
    )


def wait_until_finished(path: Path, settle_s: float = SETTLE_S) -> None:
    """A file that is still being written imports as [] or frozen (media-pool-growing-file)."""
    first = path.stat().st_size
    time.sleep(settle_s)
    if path.stat().st_size != first:
        raise ResolveError(f"{path.name} is still growing: import finished files only")


def needs_pcm(sound: Sound) -> bool:
    return sound.codec not in MEASURED_SOUND


def convert(facts: MediaFacts, out_dir: Path) -> Path:
    """Sound to PCM in a new file, picture copied; the original stays and is never overwritten."""
    if facts.picture and facts.picture.codec not in COPYABLE_PICTURE:
        raise ResolveError(
            f"{facts.path.name}: a stream copy of {facts.picture.codec} into mov was not tried"
        )
    target = out_dir / (f"{facts.path.stem}.pcm.mov" if facts.picture else f"{facts.path.stem}.wav")
    if target.exists():
        raise ResolveError(f"{target} exists: a conversion never overwrites; use a new out_dir")
    out_dir.mkdir(parents=True, exist_ok=True)
    # ffmpeg -n exits 0 when the target exists, so the check above is the real one.
    argv = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(facts.path)]
    argv += ["-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy"] if facts.picture else ["-vn"]
    argv += ["-c:a", "pcm_s24le", str(target)]
    run_captured(argv, timeout=CONVERT_TIMEOUT_S)
    made = probe(target)
    if made.sound is None or made.sound.codec != "pcm_s24le":
        raise ResolveError(f"{target.name} came out without PCM sound")
    if facts.picture and (
        made.picture is None or abs(made.picture.frames - facts.picture.frames) > 1
    ):
        raise ResolveError(f"{target.name} lost frames against {facts.path.name}")
    return target


def prepare(path: Path, out_dir: Path) -> Path:
    """The path to import: the file itself when Resolve decodes it, else its converted copy."""
    require_file(path)  # a missing file would crash the size check below with a traceback
    wait_until_finished(path)
    facts = probe(path)
    print(facts.describe(), file=sys.stderr)
    if facts.sound is None or not needs_pcm(facts.sound):
        return path
    print(f"  -> converting {facts.sound.codec} sound to PCM", file=sys.stderr)
    return convert(facts, out_dir)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_dir", type=Path, help="where converted copies go")
    parser.add_argument("sources", nargs="+", type=Path, help="absolute paths of finished files")
    args = parser.parse_args(argv)
    try:
        ready = [prepare(path, args.out_dir.absolute()) for path in args.sources]
    except ResolveError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    print("\n".join(str(path) for path in ready))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

What it does, in order: refuses a relative or missing path; waits until the file stops growing; probes the first picture stream and the first sound stream (codec, size, frame count, both frame rates, sample rate, channels); prints one line per file to stderr; converts only what `needs_pcm` flags; probes the converted file again; prints the paths to import, one per line, to stdout. A file without `nb_frames` (mkv, webm) gets its frame count from the duration times the average rate.

It refuses a relative path, a missing file, a file with no stream, a picture codec outside h264, hevc and dnxhd when the sound needs converting, and an existing target (`ffmpeg -n` exits 0 when it skips an existing target, so the script checks first). Two sources with the same stem collide on the same target; the second is refused, and a new `out_dir` solves it.

The sound becomes `pcm_s24le`. The short film's conform step used it (it ran live there), the ledger entry names `pcm_s16le`, and both read as sound in the audio ingest run.

## Running it

Save the file outside the plugin, in the working folder of the task. Then, as its own Bash call:

```bash
PYTHONPATH="<plugin>/src" timeout 1800 python3 -B probe_media.py /abs/prepared /abs/take1.mp4 /abs/music.ogg
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). The first argument is the folder for converted copies; the rest are finished files with absolute paths. The output lines are the paths for `import_media.py`: the original where Resolve decodes it, the converted copy where not. Exit status 0 done, 1 with a `failed:` line on stderr, 2 usage, 124 timeout.

## Converting by hand

For a file the script refuses, or a one-off. The `test` first, because `-n` never overwrites but exits 0 on a skip.

```bash
test ! -e out.pcm.mov && ffmpeg -nostdin -v error -n -i in.mp4 -map 0:v:0 -map 0:a:0 -c:v copy -c:a pcm_s24le out.pcm.mov
test ! -e out.wav && ffmpeg -nostdin -v error -n -i in.ogg -vn -c:a pcm_s24le out.wav
ffprobe -v error -show_entries stream=codec_type,codec_name,nb_frames:format=duration -of default=nw=1 out.pcm.mov
```

The last line is the read-back: `pcm_s24le` for the sound, the frame count of the source for the picture. The picture is copied, not re-encoded, so no generation is lost.

## Not covered

UNTESTED, not measured in the sandbox sweep or in a live run:

- A stream copy of VP9, AV1 or ProRes into mov, and any picture codec outside h264, hevc and dnxhd.
- The level Resolve renders for an AC3 file after the PCM conversion. The PCM class read the right level in Resolve, and ffmpeg decoded a scratch AC3 mkv and its PCM conversion to the same level (`volumedetect`: mean -21.1 dB, max -18.1 dB, offline on 2026-10-19); a Resolve render of the converted file was not made.
- The research-only claims about generated clips (frame counts that are not 24N+1, an average frame rate drifting from the nominal one, AAC at 32, 44.1 and 48 kHz). The probe prints both rates and the frame count, so such a file shows up before the import.
- A clip whose frame rate differs from the project's: only imports at the project rate were measured.

Hand-offs: the render side of the AAC trap (AAC cannot be selected on output, so FLAC is rendered and remuxed) is `resolve-deliver` and `resolve-render`; measuring the sound after the import is `resolve-verify`.
