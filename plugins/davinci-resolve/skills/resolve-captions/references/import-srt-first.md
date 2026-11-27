# Import an SRT first, then the picture

<!-- toc:start -->

## Contents

- The script
- What it does, in order
- Running it
- Reading the result
- When a run stops
- Not covered

<!-- toc:end -->

Provenance: Resolve Studio 21.1.1.10, Linux. The calls of the script ran live in the sandbox sweep of 2026-10-17: `ImportMedia` of an SRT, `AddTrack("subtitle")`, `AppendToTimeline` of the bare SRT item to an empty timeline, and the cue read-back through `GetItemListInTrack` (srt-first-rule.md). The script strings them together with a new bin, a new timeline and the picture pinned afterwards, and was not run on Resolve.

Checked offline on 2026-10-21: it imports with only `<plugin>/src` on the path (the Resolve stub is loaded for the type checker alone, hence `from __future__ import annotations`), and `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository. 66 tests against the plugin's in-memory fakes pass; the fakes were extended with what the sweep measured (cues queue after a picture, `recordFrame` is ignored for subtitles, a line break reads back as U+2028, a relative import path answers `[]`). Each of 17 injected defects failed at least one test. The tests are not shipped. The plugin's guard engine finds the write calls `AddTrack`, `AppendToTimeline`, `CreateEmptyTimeline` and `ImportMedia` and no other rule: G7 denies the run without a fresh backup and allows it with one.

## The script

Save as `import_srt_first.py`. It needs no other file of this skill. The SRT is made beforehand for the rate of the new timeline (transcript-to-srt.md, align-known-text.md); the script reads the rate from the new timeline and refuses a rate that is not a whole number.

```python
"""Captions first: an SRT on a new empty timeline, then one source pinned under it."""

from __future__ import annotations

import argparse
import logging
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.srt import SrtCue
from dvrkit.stage import RunStage
from dvrkit.timecode import seconds_to_frames
from dvrkit.track_items import items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import (
        AppendClipInfo,
        Folder,
        ImportClipInfo,
        MediaPoolItem,
        Timeline,
        TrackType,
    )

logger = logging.getLogger("import_srt_first")

PROJECT = "SandboxProject"  # the only project this run may change; another needs the user's word
TOLERANCE = 1  # frames; whether Resolve rounds or floors a time between frames is UNTESTED
VIDEO_ONLY, AUDIO_ONLY = 1, 2  # mediaType of AppendToTimeline
_TIMING = re.compile(r"(\d+):(\d\d):(\d\d),(\d{3}) --> (\d+):(\d\d):(\d\d),(\d{3})")

Timed = tuple[int, int, str]  # start and end in milliseconds, and the text


@dataclass(frozen=True)
class Plan:
    """What one run does; built before Resolve is contacted, so a bad input stops it there."""

    names: RunNames
    srt: Path
    timed: Sequence[Timed]
    source: str
    sound: bool

    def __post_init__(self) -> None:
        if not self.srt.is_absolute():
            # ImportMedia answers [] for a relative path, silently (media-pool-import-empty-list).
            raise ValueError(f"the SRT path must be absolute, got {self.srt}")
        if not self.source.strip():
            raise ValueError("the name of the source clip or timeline must not be empty")


def read_srt(path: Path) -> list[Timed]:
    """Cues of an SRT file; a BOM, CRLF line ends and a missing index line are accepted."""
    if not path.is_file():
        raise ValueError(f"SRT file is missing or is not a file: {path}")
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(
            f"{path.name} is not UTF-8 text ({error.reason} at byte {error.start})"
        ) from error
    except OSError as error:
        raise ValueError(f"cannot read {path.name}: {error.strerror}") from error
    text = raw.replace("\r\n", "\n").strip()
    cues: list[Timed] = []
    for block in re.split(r"\n\s*\n", text) if text else []:
        lines = block.split("\n")
        at = next((n for n, line in enumerate(lines) if "-->" in line), None)
        found = _TIMING.fullmatch(lines[at].strip()) if at is not None else None
        if at is None or found is None:
            raise ValueError(f"{path.name}: no timing line in the block starting {lines[0]!r}")
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(part) for part in found.groups())
        start = ((h1 * 60 + m1) * 60 + s1) * 1000 + ms1
        end = ((h2 * 60 + m2) * 60 + s2) * 1000 + ms2
        cues.append((start, end, "\n".join(lines[at + 1 :]).strip()))
    if not cues:
        raise ValueError(f"{path.name} holds no cues")
    return cues


def cues_at(timed: Sequence[Timed], fps: int) -> list[SrtCue]:
    return [
        SrtCue(seconds_to_frames(a / 1000, fps), seconds_to_frames(b / 1000, fps), text)
        for a, b, text in timed
    ]


def squash(text: str) -> str:
    """Resolve reads a line break of a cue back as U+2028, which split() counts as a blank."""
    return " ".join(text.split())


def whole_rate(timeline: Timeline) -> int:
    rate = float(timeline.GetSettings()["timelineFrameRate"])
    if rate != int(rate) or rate < 1:
        raise ResolveError(
            f"the timeline runs at {rate:g} fps; whole rates only (23.976: UNTESTED)"
        )
    return int(rate)


def find_items(folder: Folder, name: str) -> list[MediaPoolItem]:
    found = [clip for clip in folder.GetClipList() if clip.GetName() == name]
    for child in folder.GetSubFolderList():
        found += find_items(child, name)
    return found


def import_srt(session: ResolveSession, folder: Folder, path: Path) -> MediaPoolItem:
    imported = session.pool.ImportMedia(cast("list[ImportClipInfo]", [str(path)]))
    if not imported or len(imported) != 1:
        raise ResolveError(
            f"Resolve imported {len(imported or [])} items for {path.name}, wanted 1"
        )
    kind = imported[0].GetClipProperty("Type")
    if kind != "Subtitle":
        raise ResolveError(f"{path.name} imported with Type {kind!r}, not 'Subtitle'")
    # The pool answers with fresh handles, so the bin is checked by name.
    if imported[0].GetName() not in [clip.GetName() for clip in folder.GetClipList()]:
        raise ResolveError(f"{imported[0].GetName()!r} is not in bin {folder.GetName()!r}")
    return imported[0]


def subtitle_cues(timeline: Timeline) -> list[tuple[str, int, int]]:
    """Text, start and length of every cue on S1, the start counted from the timeline start."""
    origin = timeline.GetStartFrame()
    return [
        (item.GetName(), round(item.GetStart() - origin), round(item.GetDuration()))
        for item in items_in_track(timeline, "subtitle", 1)
    ]


def compare(wanted: Sequence[SrtCue], got: Sequence[tuple[str, int, int]]) -> list[str]:
    if len(got) != len(wanted):
        raise ResolveError(f"the SRT holds {len(wanted)} cues, the subtitle track {len(got)}")
    lines, problems = [], []
    for number, (cue, (text, start, length)) in enumerate(zip(wanted, got, strict=True), start=1):
        early, longer = start - cue.start_frame, length - (cue.end_frame - cue.start_frame)
        if abs(early) > TOLERANCE or abs(longer) > TOLERANCE:
            problems.append(
                f"cue {number} starts {early:+d} and lasts {longer:+d} frames off the SRT"
            )
        if squash(text) != squash(cue.text):
            problems.append(f"cue {number} reads {text!r}, the SRT says {cue.text!r}")
        lines.append(f"cue {number}: start {start} ({early:+d}), {length} frames ({longer:+d})")
    if problems:
        raise ResolveError("; ".join(problems))
    return lines


def pin_source(
    session: ResolveSession, timeline: Timeline, source: MediaPoolItem, sound: bool
) -> list[str]:
    """Picture, and sound when asked, from the first frame: one call each, found again after."""
    origin = timeline.GetStartFrame()
    parts: list[tuple[int, TrackType]] = [(VIDEO_ONLY, "video")]
    if sound:
        parts.append((AUDIO_ONLY, "audio"))
    report = []
    for media_type, kind in parts:
        info: AppendClipInfo = {
            "mediaPoolItem": source,
            "mediaType": media_type,
            "trackIndex": 1,
            "recordFrame": origin,
        }
        placed = session.pool.AppendToTimeline([info])
        if len(placed) != 1 or placed[0] is None:
            raise ResolveError(f"AppendToTimeline answered {placed!r} for the {kind} of the source")
        items = items_in_track(timeline, kind, 1)
        if len(items) != 1 or items[0].GetStart() != origin or items[0].GetDuration() < 1:
            raise ResolveError(f"the {kind} of the source is not one item from frame {origin}")
        report.append(f"{kind} {items[0].GetDuration():g} frames")
    return report


def fill(
    session: ResolveSession,
    timeline: Timeline,
    srt_item: MediaPoolItem,
    source: MediaPoolItem,
    plan: Plan,
) -> list[str]:
    fps = whole_rate(timeline)
    wanted = cues_at(plan.timed, fps)
    if timeline.GetTrackCount("subtitle") != 0 or items_in_track(timeline, "video", 1):
        raise ResolveError("the new timeline is not empty; the cues would not keep their times")
    require(timeline.AddTrack("subtitle"), "add a subtitle track")
    if timeline.GetTrackCount("subtitle") != 1:
        raise ResolveError("the timeline has no subtitle track after AddTrack")
    # The bare item is the form that ran; the stub wants dicts.
    placed = session.pool.AppendToTimeline(cast("list[AppendClipInfo]", [srt_item]))
    if len(placed) != 1 or placed[0] is None:
        raise ResolveError(f"AppendToTimeline answered {placed!r} for the SRT")
    first = subtitle_cues(timeline)
    logger.info("SRT appended: %d cues on S1", len(first))
    origin = timeline.GetStartFrame()
    report = [f"timeline {timeline.GetName()!r}: {fps} fps, starts at frame {origin}"]
    report += compare(wanted, first)
    pinned = pin_source(session, timeline, source, plan.sound)
    logger.info("source pinned at frame %s", origin)
    if subtitle_cues(timeline) != first:
        raise ResolveError("the cues moved when the picture was appended")
    report.append(f"{source.GetName()!r} pinned at the start: " + ", ".join(pinned))
    picture_end = max(item.GetEnd() for item in items_in_track(timeline, "video", 1)) - origin
    if wanted[-1].end_frame > picture_end:
        over = wanted[-1].end_frame - picture_end
        report.append(f"warning: the last cue ends {over:g} frames after the picture")
    return report


def build(session: ResolveSession, plan: Plan) -> list[str]:
    found = find_items(session.pool.GetRootFolder(), plan.source)
    if len(found) != 1:
        raise ResolveError(
            f"the media pool holds {len(found)} items named {plan.source!r}, wanted 1"
        )
    name = plan.names.timeline("captioned")
    session.assert_timelines_free([name])  # every refusal that needs no write comes first
    with RunStage(session, plan.names, ()).run_bin(create=True) as folder:
        srt_item = import_srt(session, folder, plan.srt)
        logger.info("SRT imported into bin %r", folder.GetName())
        timeline = session.pool.CreateEmptyTimeline(name)
        require(timeline, f"create timeline {name!r}")
        session.activate(timeline)
        try:
            report = fill(session, timeline, srt_item, found[0], plan)
        except ResolveError:
            print(f"timeline left in the project: {name!r}", file=sys.stderr)
            raise
    session.save()
    return report


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="1 to 12 lower-case letters or digits, never reused")
    parser.add_argument("srt", type=Path, help="SRT file made for the rate of the new timeline")
    parser.add_argument("source", help="name of the pool clip or timeline to put under the cues")
    parser.add_argument("--sound", action="store_true", help="also place the sound of the source")
    args = parser.parse_args(argv)
    srt = args.srt.expanduser().resolve()
    # A bad file or name stops the run here, before Resolve is contacted.
    plan = Plan(RunNames(args.run), srt, read_srt(srt), args.source, args.sound)
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        session.open_page("edit")
        report = build(session, plan)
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

1. Reads the SRT before Resolve is contacted. A BOM, CRLF line ends and a missing index line are accepted; a block without a timing line, a file that is not UTF-8 and a file without cues are refused. The path is made absolute (a relative path would import as `[]`, `media-pool-import-empty-list`).
1. Connects to `SandboxProject`, checks for Studio and opens the Edit page.
1. Finds the source by name in the whole media pool, folders included; exactly one item must match. A timeline is a pool item too.
1. Refuses a timeline name that exists (`dvr <run> captioned`), then creates the bin `dvr <run>` and imports the SRT into it. The item must be exactly one and of type `Subtitle`, and must be listed in that bin.
1. Creates the empty timeline, makes it current and checks that it holds no subtitle track and no video.
1. Adds the subtitle track (count must read 1), appends the bare SRT item first and reads the cues back: same count as the SRT, each start and length within one frame of the SRT after the timeline's own rate has turned milliseconds into frames, each text equal once U+2028 and blanks are normalised.
1. Appends the picture to V1 with `mediaType` 1 and `recordFrame` at the timeline's first frame; with `--sound` the sound follows in a second call with `mediaType` 2. It checks that V1 (and A1) hold one item starting at that frame.
1. Reads the cues again and refuses when any moved, saves the project and prints the report.

## Running it

```bash
dvr-doctor status
dvr-backup --label captions
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B import_srt_first.py r1021a /abs/path/captions.srt "pool item name"
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). The backup is its own Bash call, run before the script: the hook judges the script text before it runs (G7). The run name is 1 to 12 lower-case letters or digits and is never reused; the last argument is the name of the pool clip or timeline that becomes the picture.

Exit statuses: 0 done; 1 a `failed:` line from Resolve or a refusal (a name already used, a cue that moved, no Studio); 2 bad input found before Resolve is contacted (an SRT that is missing, not UTF-8 or without timing lines, a run name that breaks the pattern); 86 the dialog watchdog stopped the run; 124 the timeout.

## Reading the result

The report has one line for the timeline (name, rate, first frame), one line per cue (`cue 1: start 15 (+0), 45 frames (+0)`: the start and length read back, and the difference from the SRT in frames), one line for the pinned picture and, when it applies, `warning: the last cue ends N frames after the picture`. Quote the lines in the reply. A difference of +1 or -1 frame is allowed and is the unmeasured rounding of times between frames (`captions-srt-times-between-frames`); anything more stops the run.

## When a run stops

- After the timeline exists, a refusal prints `timeline left in the project: <name>` and re-raises. The bin and the timeline stay: the script never deletes (`Delete*` is denied, G1). Name both for the user to remove in Resolve (Media Pool, right-click, Delete) and use a new run name for the next try.
- `the cues moved when the picture was appended` means the order assumption failed on this build. Do not retry in a loop: keep the timeline for the user to look at and report the read-back lines.
- A modal dialog freezes every call: the watchdog ends the run with status 86; the user dismisses the dialog.

## Not covered

- Pinning the picture after live cues from Python is UNTESTED here; only an earlier Lua-bridge measurement on the free edition (2026-10-15) ran it. The read-back is the safety net.
- `--sound`: the sound of a clip or of a nested timeline is UNTESTED.
- Fractional frame rates, SRT times between frames and a second subtitle track (srt-first-rule.md).
- Styling of the cues (`styled-captions.md`) and rendering them (`resolve-render`).
