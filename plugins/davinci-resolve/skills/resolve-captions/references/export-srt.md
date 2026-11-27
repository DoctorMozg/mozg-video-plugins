# A subtitle track back into an SRT

<!-- toc:start -->

## Contents

- Why this script exists
- The script
- What it does, in order
- Running it
- Round trip as a proof
- Not covered

<!-- toc:end -->

Provenance: Resolve Studio 21.1.1.10, Linux. Every read call of the script ran live in the sandbox sweep of 2026-10-17: `GetTrackCount("subtitle")`, `GetItemListInTrack("subtitle", n)`, `GetName`, `GetStart`, `GetDuration` on the cue items, `GetStartFrame` and `GetSettings` (srt-first-rule.md). The script strings them together and was not run on Resolve.

Checked offline on 2026-10-21: it imports with only `<plugin>/src` on the path (the Resolve stub is loaded for the type checker alone, hence `from __future__ import annotations`), and `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository. 30 tests against the plugin's in-memory fakes pass, among them a round trip: the SRT of the sweep, imported into the fake the way Resolve read it back, comes out byte for byte. Each of 8 injected defects failed at least one test. The tests are not shipped. The plugin's guard engine finds no rule in the script: it calls no write method.

## Why this script exists

The API has no subtitle export. `Timeline.Export` takes no SRT type: the stub lists AAF, DRT, EDL, FCP 7 XML, FCPXML 1.8 to 1.10, HDR10 profiles, text CSV and TAB, Dolby Vision, OTIO and ALE. A render with `SubtitleFormat` SeparateFile writes a `.ttml` side file with exact times (read back at 0.5-2.0 s, 2.5-4.0 s and 4.2-4.9 s; `captions-subtitle-render-formats`), and that file is the render's business (`resolve-render`). A TTML to SRT converter is not shipped: no TTML sample file survives to test one against. The sweep read the TTML as `<p begin="..." end="...">` elements with `<br/>` for a line break.

This script reads the cues from the track in the project instead and writes an SRT with the kit (cue-rules.md). Typical uses: the captions Resolve made on its own (own-captions-script.md) as a file for editing outside; a track the user corrected by hand; a proof that an import kept the cues (below).

## The script

Save as `export_srt.py`, beside `captionkit.py` (cue-rules.md).

```python
"""Writes one subtitle track of a timeline to an SRT file; the project is only read."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession
from dvrkit.srt import SrtCue
from dvrkit.track_items import items_in_track
from dvrkit.transcribe import require_new_file
from dvrkit.validate import require_whole

from captionkit import CueRules, describe, write_srt

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline

logger = logging.getLogger("export_srt")

PROJECT = "SandboxProject"  # the only project this run may read; another needs the user's word
LINE_BREAK = "\N{LINE SEPARATOR}"  # how Resolve reads a line break inside a cue back


def whole_rate(timeline: Timeline) -> int:
    rate = float(timeline.GetSettings()["timelineFrameRate"])
    if rate != int(rate) or rate < 1:
        raise ResolveError(
            f"the timeline runs at {rate:g} fps; whole rates only (23.976: UNTESTED)"
        )
    return int(rate)


def track_cues(timeline: Timeline, track: int) -> list[SrtCue]:
    """The cues of one subtitle track in start order; a start counts from the timeline start."""
    origin = timeline.GetStartFrame()
    cues = []
    for item in items_in_track(timeline, "subtitle", track):
        start = round(item.GetStart() - origin)
        text = item.GetName().replace(LINE_BREAK, "\n")
        cues.append(SrtCue(start, start + round(item.GetDuration()), text))
    return sorted(cues, key=lambda cue: cue.start_frame)


def export_track(session: ResolveSession, name: str, track: int, out: Path) -> list[str]:
    timeline = session.require_timeline(name)
    session.activate(timeline)
    count = timeline.GetTrackCount("subtitle")
    if not 1 <= track <= count:
        raise ResolveError(f"{name!r} has {count} subtitle track(s), so there is no track {track}")
    cues = track_cues(timeline, track)
    if not cues:
        raise ResolveError(f"subtitle track {track} of {name!r} holds no cues")
    rules = CueRules(fps=whole_rate(timeline))
    try:
        write_srt(cues, rules, out)
    except (ValueError, OSError) as error:
        raise ResolveError(f"cannot write {out}: {error}") from error
    logger.info("%d cues of S%d written to %s", len(cues), track, out)
    return [
        f"{len(cues)} cue(s) of S{track} at {rules.fps} fps written to {out}",
        *describe(cues, rules),
    ]


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", help="name of the timeline")
    parser.add_argument("out", type=Path, help="SRT file to write; must not exist")
    parser.add_argument("--track", type=int, default=1, help="subtitle track number (default 1)")
    args = parser.parse_args(argv)
    require_whole(args.track, "track", least=1)
    require_new_file(args.out)  # before Resolve is contacted
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        report = export_track(session, args.timeline, args.track, args.out)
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

1. Before Resolve is contacted: refuses a track number below 1 and an output file that exists.
1. Connects to `SandboxProject`, checks for Studio, finds the timeline by name and makes it current (a navigation call; nothing else changes and the project is not saved).
1. Refuses a track number above `GetTrackCount("subtitle")`, a track without items and a timeline rate that is not a whole number.
1. Reads each cue: the text from `GetName()` with U+2028 turned into a newline, the start as `GetStart()` minus the timeline's `GetStartFrame()`, the end as that start plus `GetDuration()`. The cues are sorted by start.
1. Writes the SRT at the timeline's rate, UTF-8 without a BOM, to a new file, and prints the count, the rate, the path and one line per cue.

## Running it

```bash
dvr-doctor status
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B export_srt.py "timeline name" /abs/new/captions.srt --track 1
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). No backup is needed: the script writes nothing to the project. The output path must not exist; pick a new name for every export.

Exit statuses: 0 done; 1 a `failed:` line from Resolve (no such timeline, no such track, no cues, a rate that is not whole, a file that cannot be written, no Studio); 2 bad input found before Resolve is contacted (a track number below 1, an output file that exists) or a usage error; 86 the dialog watchdog stopped the run; 124 the timeout.

## Round trip as a proof

After `import_srt_first.py` the exported file must equal the SRT that was imported when the kit wrote that SRT (another writer may differ in blank lines or index numbers), up to the frame rounding of times between frames:

```bash
diff captions.srt exported.srt
```

Equal files prove the count, the texts, the line breaks and the times in one step. A difference of one frame in a time is the unmeasured rounding (`captions-srt-times-between-frames`); anything else is a finding. On a real Resolve this check is UNTESTED: the round trip held against the plugin's fake only.

## Not covered

- Styling: an SRT carries none, and the track's look stays in Resolve (`captions-style-is-ui-only`).
- TTML and other subtitle formats, and several tracks in one file (run once per track with `--track`).
- Frame rates that are not whole numbers; the script refuses them.
- A cue whose text contains `-->`: the kit refuses to write it.
