# Resolve's own captions, started and polled by a script

<!-- toc:start -->

## Contents

- The script
- What it does, in order
- Running it
- Reading the result
- Leftovers
- Not covered

<!-- toc:end -->

Provenance: Resolve Studio 21.1.1.10, Linux. The calls of the script ran live in the sandbox sweep of 2026-10-17: `TranscribeAudio`, `GetTranscribeAudioStatus`, `GetTranscription`, `CreateSubtitlesFromAudio`, `GetCreateSubtitlesFromAudioStatus` and the cue read-back through `GetItemListInTrack` (resolve-own-captions.md). The script wraps them in a bounded wait and was not run on Resolve.

Checked offline on 2026-10-21: it imports with only `<plugin>/src` on the path (the Resolve stub is loaded for the type checker alone, hence `from __future__ import annotations`), and `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository. 87 tests against the plugin's in-memory fakes pass; the fakes were extended with what the sweep measured (a call answers True at once, the status walks `Initializing`, `Analyzing`, `Complete`, the cues appear on a new subtitle track). Each of 22 injected defects failed at least one test. The tests are not shipped. The plugin's guard engine finds the write calls `CreateSubtitlesFromAudio` and `TranscribeAudio` and no other rule: G7 denies the run without a fresh backup and allows it with one. The failure branch (`Failed`, `Cancelled`, an `Error` key) was never produced by Resolve and is checked against fakes only.

## The script

Save as `auto_captions.py`. It needs no other file of this skill. It has two subcommands: `captions` writes cues on a timeline, `transcript` writes the transcript of a clip.

```python
"""Resolve's own AI captions for a timeline, or the transcript of a clip: start, poll, read back."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import items_in_track
from dvrkit.transcribe import require_new_file
from dvrkit.validate import require_positive, require_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import AutoCaptionSettings, Folder, MediaPoolItem, Resolve, Timeline

logger = logging.getLogger("auto_captions")

PROJECT = "SandboxProject"  # the only project this run may change; another needs the user's word
SETTLE_SECONDS = 1.0  # the sweep slept this long first, since a status read at once can be stale
FAILED_STATES = ("Failed", "Cancelling", "Cancelled")
EMPTY_POLLS = 3  # a choice of this script: polls that may see a finished job with no result
CHARS_RANGE, GAP_RANGE = (1, 60), (0, 10)  # the stub: "1 to 60" characters, "0 to 10" frames
LANGUAGES = ("english", "russian")  # the two that ran live; the stub lists 26 constants


def language_constant(resolve: Resolve, name: str) -> float:
    # Explicit attributes: a computed getattr is a rule G3 finding of the guard.
    if name == "english":
        return resolve.AUTO_CAPTION_ENGLISH
    if name == "russian":
        return resolve.AUTO_CAPTION_RUSSIAN
    raise ValueError(f"language must be one of {', '.join(LANGUAGES)}, got {name!r}")


def await_job(
    session: ResolveSession,
    status: Callable[[], Mapping[str, object]],
    has_result: Callable[[], bool],
    what: str,
    timeout_s: float,
) -> list[str]:
    """Polls a job's status until its result exists; returns the statuses seen, in order."""
    seen: list[str] = []
    empty = 0

    def done() -> bool:
        nonlocal empty
        reading = dict(status() or {})
        state = str(reading.get("JobStatus"))
        label = f"{state} {reading.get('CompletionPercentage', '')}".strip()
        if not seen or seen[-1] != label:
            seen.append(label)
        if reading.get("Error") or state in FAILED_STATES:
            raise ResolveError(f"{what} ended as {state}: {reading.get('Error') or 'no message'}")
        if state not in ("Complete", "Inactive"):
            return False
        if has_result():
            return True
        # Inactive can also mean "not started yet", so only Complete counts as empty.
        empty = empty + 1 if state == "Complete" else 0
        if empty >= EMPTY_POLLS:
            raise ResolveError(
                f"{what} finished with no result: no speech heard, or the audio is muted"
            )
        return False

    time.sleep(SETTLE_SECONDS)
    session.wait_until(done, timeout_s, what)
    return seen


def subtitle_cues(timeline: Timeline, track: int) -> list[tuple[str, int, int]]:
    """Text, start and length of the cues of one subtitle track, counted from the timeline start."""
    origin = timeline.GetStartFrame()
    return [
        (item.GetName(), round(item.GetStart() - origin), round(item.GetDuration()))
        for item in items_in_track(timeline, "subtitle", track)
    ]


def has_captions(timeline: Timeline) -> bool:
    return any(subtitle_cues(timeline, n) for n in range(1, timeline.GetTrackCount("subtitle") + 1))


def spoken_tracks(timeline: Timeline) -> list[int]:
    return [
        n
        for n in range(1, timeline.GetTrackCount("audio") + 1)
        if items_in_track(timeline, "audio", n)
    ]


def check_limits(chars: int, gap: int) -> None:
    require_whole(chars, "chars", least=CHARS_RANGE[0])
    require_whole(gap, "gap", least=GAP_RANGE[0])
    if chars > CHARS_RANGE[1] or gap > GAP_RANGE[1]:
        raise ValueError(f"chars is 1 to {CHARS_RANGE[1]} and gap 0 to {GAP_RANGE[1]} frames")


def caption_timeline(
    session: ResolveSession, name: str, language: str, chars: int, gap: int, timeout_s: float
) -> list[str]:
    check_limits(chars, gap)
    settings: AutoCaptionSettings = {
        "language": language_constant(session.resolve, language),
        "charsPerLine": chars,
        "gap": gap,
    }
    timeline = session.require_timeline(name)
    session.activate(timeline)
    session.open_page("edit")
    voices = spoken_tracks(timeline)
    if not voices:
        raise ResolveError(f"{name!r} has no audio item to caption")
    if has_captions(timeline):
        raise ResolveError(
            f"{name!r} already has subtitle items; the outcome next to them is UNTESTED"
        )
    report = [f"audio on tracks {voices}"]
    if len(voices) > 1:
        report.append("warning: several audio tracks; overlapping speech can fail (UNTESTED)")
    require(timeline.CreateSubtitlesFromAudio(settings), "start CreateSubtitlesFromAudio")
    seen = await_job(
        session,
        lambda: session.project.GetCreateSubtitlesFromAudioStatus(),
        lambda: has_captions(timeline),
        "CreateSubtitlesFromAudio",
        timeout_s,
    )
    track = timeline.GetTrackCount("subtitle")
    cues = subtitle_cues(timeline, track)
    report.append(f"statuses seen: {seen}")
    report += [
        f"S{track} cue {n}: start {s}, {d} frames: {t!r}" for n, (t, s, d) in enumerate(cues, 1)
    ]
    return report


def find_clips(folder: Folder, name: str) -> list[MediaPoolItem]:
    found = [clip for clip in folder.GetClipList() if clip.GetName() == name]
    for child in folder.GetSubFolderList():
        found += find_clips(child, name)
    return found


def clip_named(session: ResolveSession, name: str) -> MediaPoolItem:
    found = find_clips(session.pool.GetRootFolder(), name)
    if len(found) != 1:
        raise ResolveError(f"the media pool holds {len(found)} clips named {name!r}, wanted 1")
    return found[0]


def write_new(out: Path, text: str) -> None:
    """Creates `out` for `text`; a half-written file is removed, an existing one never touched."""
    try:
        handle = out.open("x", encoding="utf-8", newline="\n")
    except OSError as error:
        raise ResolveError(
            f"cannot create {out}: {error}; the transcription stays on the clip"
        ) from error
    try:
        with handle:
            handle.write(text)
    except OSError as error:
        out.unlink(missing_ok=True)
        raise ResolveError(
            f"cannot write {out}: {error}; the transcription stays on the clip"
        ) from error


def transcribe_clip(session: ResolveSession, name: str, out: Path, timeout_s: float) -> list[str]:
    require_new_file(out)  # a refusal here leaves the clip untouched
    clip = clip_named(session, name)
    if clip.GetTranscription():
        raise ResolveError(f"{name!r} already has a transcription; clear it in Resolve first")
    require(clip.TranscribeAudio(), "start TranscribeAudio")
    seen = await_job(
        session,
        lambda: session.project.GetTranscribeAudioStatus(),
        lambda: bool((clip.GetTranscription() or {}).get("segments")),
        "TranscribeAudio",
        timeout_s,
    )
    transcript = clip.GetTranscription() or {}
    segments = transcript.get("segments", [])
    try:
        text = json.dumps(transcript, ensure_ascii=False, indent=2) + "\n"
    except TypeError as error:
        raise ResolveError(
            f"the transcription of {name!r} holds a value that is not JSON"
        ) from error
    write_new(out, text)
    words = sum(len(segment.get("words", [])) for segment in segments)
    return [
        f"statuses seen: {seen}",
        f"language {transcript.get('language')!r}: {len(segments)} segments, {words} words: {out}",
    ]


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    caps = commands.add_parser("captions", help="CreateSubtitlesFromAudio on a timeline")
    caps.add_argument("timeline", help="name of the timeline; its audio is captioned")
    caps.add_argument("--language", choices=LANGUAGES, required=True)
    caps.add_argument("--chars", type=int, default=42, help="characters per line, 1 to 60")
    caps.add_argument("--gap", type=int, default=0, help="frames between cues, 0 to 10")
    text = commands.add_parser("transcript", help="TranscribeAudio on a clip of the media pool")
    text.add_argument("clip", help="name of the clip")
    text.add_argument("out", type=Path, help="JSON file to write; must not exist")
    for sub in (caps, text):
        sub.add_argument("--timeout", type=float, default=120.0, help="seconds to wait for the job")
    args = parser.parse_args(argv)
    require_positive(args.timeout, "timeout")
    if args.command == "captions":
        check_limits(args.chars, args.gap)
    else:
        require_new_file(args.out)  # before Resolve is contacted
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        if args.command == "captions":
            report = caption_timeline(
                session, args.timeline, args.language, args.chars, args.gap, args.timeout
            )
        else:
            report = transcribe_clip(session, args.clip, args.out, args.timeout)
        session.save()
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(2)
    except ResolveError as error:
        cause = f" (cause: {error.__cause__!r})" if error.__cause__ else ""
        print(f"failed: {error}{cause}", file=sys.stderr)
        sys.exit(1)
```

## What it does, in order

`captions TIMELINE --language {english,russian} [--chars N] [--gap F] [--timeout S]`:

1. Checks the options before Resolve is contacted: `--chars` 1 to 60 (default 42), `--gap` 0 to 10 frames (default 0), a positive timeout (default 120 s). Only the two languages that ran live are offered.
1. Connects to `SandboxProject`, checks for Studio, finds the timeline by name, makes it current and opens the Edit page.
1. Refuses a timeline without an audio item and a timeline that already holds subtitle items. It warns when audio sits on more than one track (overlapping speech can fail, `captions-overlapping-dialog-tracks`).
1. Calls `CreateSubtitlesFromAudio` with `language`, `charsPerLine` and `gap` and requires True.
1. Sleeps 1 s, then polls `GetCreateSubtitlesFromAudioStatus` through `session.wait_until` until the status is `Complete` or `Inactive` and cues exist. `Failed`, `Cancelling`, `Cancelled` and an `Error` key end the run. Three `Complete` reads with no cues end it too (`no speech heard, or the audio is muted`).
1. Reads the cues of the highest subtitle track and saves the project.

`transcript CLIP OUT.json [--timeout S]`:

1. Refuses an output file that exists before Resolve is contacted.
1. Finds exactly one pool clip of that name (folders included) and refuses a clip that already has a transcription; the user clears it in Resolve (the script never calls `ClearTranscription`).
1. Calls `TranscribeAudio`, polls `GetTranscribeAudioStatus` the same way until `GetTranscription` holds segments, writes the transcription to the new file as UTF-8 JSON and saves the project.

## Running it

```bash
dvr-doctor status
dvr-backup --label captions
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B auto_captions.py captions "timeline name" --language english
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). The backup is its own Bash call, run before the script: the hook judges the script text before it runs (G7). `timeout 300` is the outer limit; `--timeout` (default 120 s) is the script's own wait for the job.

Exit statuses: 0 done; 1 a `failed:` line from Resolve (no audio, existing subtitles, a job that failed or finished without a result, a wait that ran out, no Studio); 2 bad input found before Resolve is contacted (an option out of range, an output file that exists) or a usage error; 86 the dialog watchdog stopped the run; 124 the timeout.

## Reading the result

The `captions` report has `audio on tracks [1]`, `statuses seen: [...]` (for example `['Initializing', 'Analyzing 0', 'Complete']`, or `['Complete']` alone) and one line per cue: `S1 cue 1: start 0, 60 frames: 'Good morning. This is a warm-up'`. The start counts from the first frame of the timeline. Quote the lines, then read the text against the speech: numerals come back as digits, and poor audio comes back as a draft (`captions-transcription-quality`).

The `transcript` file is Resolve's own structure (`language` and `segments` with timecode strings), not the `dvr-transcribe` list, so `transcript_to_srt.py` and `align_to_srt.py` refuse it. Use it to read the text and to compare with a local transcript.

## Leftovers

The cues are written onto the named timeline itself, as a new subtitle track. To keep the cut untouched, duplicate the timeline first (`resolve-timeline`) and name the copy. A second run on the same timeline is refused; the user removes the track in Resolve (`Delete*` is denied, G1).

## Not covered

- Languages other than English and Russian, `captionPreset`, `lineBreak` and speaker detection (resolve-own-captions.md).
- Several audio tracks with overlapping speech: only a warning.
- A timeline that already has subtitle items: refused, because the outcome is UNTESTED (`captions-autocaption-leftovers`).
- Transcribing a nested clip (`transcribeAsNestedClip`) and the transcription calls of timeline items.
- Styling the cues (`styled-captions.md`).
