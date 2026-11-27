# OTIO round trip and the Resolve-facing helpers

<!-- toc:start -->

## Contents

- What Resolve writes
- What the import does
- Rules
- The helpers
- The round-trip script
- Running it
- Reading the result

<!-- toc:end -->

The recipe: export a timeline as OTIO, cut a record range out of the JSON, import the result under a new name and compare it with the plan. Four files sit side by side in the working folder: `otio_edit.py` (`references/otio-edit.md`), `export_check.py` (`references/format-matrix.md`), and `timeline_files.py` and `otio_roundtrip.py` (both below). Every measurement is from the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux.

## What Resolve writes

The sample is the OTIO that Resolve wrote in the sweep: two clips with a 30-frame gap, the second at 200 %, one marker, 62308 B.

- `Timeline.1` with `global_start_time` 108000 at 30.0, which is 01:00:00:00 at 30 fps (at 24 fps it would be 86400).
- A `Stack.1` holding the tracks and a stack-level `Marker.2`. Its `marked_range` counts from the timeline start (frame 10 for a marker added at 10), and the note sits under `metadata.Resolve_OTIO`.
- `Track.1` (kind `Video` or `Audio`) with `Clip.2` and `Gap.1` children. No trailing gap.
- `source_range` at the timeline rate (30.0), `available_range` at the media rate (29.97003), `target_url` a bare absolute path.
- A retime as a `LinearTimeWarp.1` effect with `time_scalar` 2.0: the source frames consumed per record frame. The 200 % clip has `source_range` 120 + 60.
- `Link Group ID` under `metadata.Resolve_OTIO` ties a video clip to its audio.

## What the import does

Resolve-written file, project at 24 fps, source timeline at 30 fps:

- Positions and lengths came back as 60 frames at 0 and at 90. The 200 % speed, the marker and both audio items survived.
- The settings read rate 24.0, width 1080, height 1920: the project's rate, not the file's.
- Source in read 0 and 119, where the file says 0 and 120. The edited file (15, 45, 120) gave 14, 44, 119.
- With `importSourceClips` False the video items had no source frame (offline). With True both were online and the pool gained 2 clips.

## Rules

1. Pass `{"timelineName": name, "importSourceClips": True}`, both keys, every time (interchange-otio-offline-media). The name must be free first: `session.assert_timelines_free([name])`, since a clash opens a blocking dialog (timeline-duplicate-name-dialog).
1. The import takes the project's rate. `timelineFrameRate` is refused on a timeline that an import made, and the project rate is fixed after its first timeline (timeline-frame-rate-fixed). The ledger line "set the timeline rate before the import" therefore holds only before the first timeline of a project. The script refuses a source whose rate or size differs from the project. Such a source goes through DRT (the ledger's lossless route; the imported rate and size are UNTESTED) or FCPXML 1.10 (30.0 and 1080x1920 came back in the probe), and the imported settings are read back.
1. Compare the in-points. One frame early at a non-zero start on 29.97 media is known (interchange-otio-rate-and-in-point). The script reports exactly that shift as a note and any other difference as a finding.
1. A generated file uses the shape that imported online with audio: `Clip.2`, `media_references.DEFAULT_MEDIA`, `ExternalReference.1` with a bare absolute `target_url` and an `available_range` (interchange-otio-hand-written-shape). `Clip.1` also imported online on Studio (`authored-clip1` in a sweep probe, the same items as `authored-clip2`); Clip.2 is generated because an earlier Lua run (2026-10-15, free edition) found it to be the shape that worked.
1. A generated file's lengths are converted from the media rate to the project rate: 60, 30 and 60 frames of 29.97 media became 48, 24 and 48 at 24 fps. Plan the expected lengths with that ratio. The rounding of a fraction was not measured.
1. The start frame is read, never remembered: 01:00:00:00 is 86400 at 24 fps and 108000 at 30 fps. Whether Resolve honours `global_start_time` of a generated file is UNTESTED; the script compares the imported start frame with the source.
1. Edits are file operations on a copy: export, edit, save under a new name, import under a new name. Nothing is edited in place, and nothing is deleted.

## The helpers

`timeline_files.py` is the Resolve half of interchange.

- `export_timeline(timeline, path, resolve.EXPORT_X, resolve.EXPORT_NONE)` refuses an existing path, requires a true return, reads the file back with `check_export` and returns the proof line. Pass the constants as attribute expressions: a computed `getattr` is denied by the guard (G3).
- `layout(timeline)` lists every clip per track as `(start, duration, source_in, speed)` with starts counted from the timeline start. `source_in` is read for video only and is None for offline media. `GetSpeed` ran in two probes of the sweep.
- `import_drt(session, path, new_name)` checks the new name, imports without options (the stub calls both options not valid for DRT; the probe passed two and got a timeline back), renames the returned timeline and requires that the timeline count grew by one. The name a DRT import gives is unmeasured. A stored name that already existed in the project did not open a dialog in the one probe run, so only the new name is checked.
- `import_aaf(session, path, timeline)` imports into a new empty timeline with `ImportIntoTimeline`, not `ImportTimelineFromFile`: the export and re-import probe skipped that call because an AAF import "can raise Resolve's own options dialog". `insertAdditionalTracks` is False so the cuts land on V1. The layout decides, since the call returned True in every probe run. `insertWithOffset` is left out because it is added on top of the start timecode. Run it inside `dialog_watchdog`.

Checked offline on 2026-10-19: imports resolve, `ruff` and `mypy --strict` pass, the plugin's `GuardEngine` denies it with G7 while the backup folder is empty and passes it once a fresh `.drp` exists, and `layout`, `export_timeline`, `import_drt` and `import_aaf` ran over hand-made fakes, refusals included. It was not run against Resolve: UNTESTED as a whole. Each Resolve call in it ran in the probes (`Export`, `ImportTimelineFromFile`, `ImportIntoTimeline`).

```python
"""The Resolve half of interchange: read a timeline, export any format, import DRT and AAF."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import clips_on
from export_check import check_export

if TYPE_CHECKING:
    from DaVinciResolveScript import (
        AAFImportOptions,
        Timeline,
        TimelineExportSubtype,
        TimelineExportType,
        TrackType,
    )

KINDS: tuple[TrackType, ...] = ("video", "audio")


class Item(NamedTuple):
    start: int
    duration: int
    source_in: int | None  # video only: audio was not read in the probes, offline media has none
    speed: float


Layout = dict[tuple[str, int], list[Item]]


def layout(timeline: Timeline) -> Layout:
    """Every clip per track, with positions counted from the timeline start."""
    base = timeline.GetStartFrame()
    found: Layout = {}
    for kind in KINDS:
        video = kind == "video"
        for index in range(1, timeline.GetTrackCount(kind) + 1):
            found[(kind, index)] = [
                Item(
                    int(item.GetStart() - base),
                    int(item.GetDuration()),
                    item.GetSourceStartFrame() if video else None,
                    item.GetSpeed().get("Percentage", 100.0) / 100 if video else 1.0,
                )
                for item in clips_on(timeline, kind, index)
            ]
    return found


def pool_clip_count(session: ResolveSession) -> int:
    """Clips in the whole Media Pool; timelines are pool items too and are left out."""
    count, pending = 0, [session.pool.GetRootFolder()]
    while pending:
        folder = pending.pop()
        count += sum(1 for c in folder.GetClipList() if c.GetClipProperty("Type") != "Timeline")
        pending.extend(folder.GetSubFolderList())
    return count


def export_timeline(
    timeline: Timeline, target: Path, kind: TimelineExportType, subtype: TimelineExportSubtype
) -> str:
    """Export to a path that does not exist yet, read the file back, return the proof line."""
    if target.exists():
        raise ResolveError(f"export target already exists: {target}")
    require(timeline.Export(str(target), kind, subtype), f"export {target.name}")
    try:
        return check_export(target)
    except ValueError as error:
        raise ResolveError(f"Resolve answered True but the export is wrong: {error}") from error


def import_drt(session: ResolveSession, drt: Path, new_name: str) -> Timeline:
    """A DRT import ignores timelineName, so the returned timeline is renamed after the import."""
    session.assert_timelines_free([new_name])
    before = session.project.GetTimelineCount()
    imported = session.pool.ImportTimelineFromFile(str(drt))  # the stub: no options for DRT
    require(imported, f"import {drt.name}")
    imported.SetName(new_name)  # the return value is not trusted; the lookup below decides
    timeline = session.require_timeline(new_name)
    if session.project.GetTimelineCount() != before + 1:
        raise ResolveError(f"the import of {drt.name} did not add exactly one timeline")
    return timeline


def import_aaf(session: ResolveSession, aaf: Path, target: Timeline) -> Layout:
    """AAF goes into a new empty timeline, and V1 is asked for because V2 is the default."""
    if any(layout(target).values()):
        raise ResolveError(f"{target.GetName()!r} is not empty; the probes used new empty ones")
    session.activate(target)
    options: AAFImportOptions = {"insertAdditionalTracks": False}
    target.ImportIntoTimeline(str(aaf), options)  # True in every probe run; the layout decides
    landed = layout(target)
    if not landed.get(("video", 1)):
        raise ResolveError(f"no video item landed on V1 of {target.GetName()!r}")
    return landed
```

## The round-trip script

Edit `PROJECT`, `SOURCE` and `CUT` first. The script
(1) refuses anything but Studio and a source whose rate or size differs from the project default,
(2) records the layout and the pool clip count,
(3) exports the source as OTIO and reads the file back,
(4) cuts the record range `CUT` out of every track,
(5) imports the result as a new timeline inside a new run bin,
(6) compares counts, starts, lengths and video source-in per track with the plan, and the settings and the start frame with the source,
(7) prints the leftovers.
Audio source-in is not compared.

Checked offline on 2026-10-19 the same way as the helpers (imports, `ruff`, `mypy --strict`, the `GuardEngine` scan with G7 only, `compare` and `setting_differences` over hand-made layouts). Not run against Resolve: UNTESTED as a whole.

```python
"""Cut a record range out of a timeline through OTIO, import it as a new timeline, read it back."""

from __future__ import annotations

import sys
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

import otio_edit
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage, same_setting
from timeline_files import Layout, export_timeline, layout, pool_clip_count

if TYPE_CHECKING:
    from DaVinciResolveScript import ImportOptions, Timeline

PROJECT = ""  # the project the user named; a blank name stops the run
SOURCE = "name of the timeline to cut"
CUT = (60, 90)  # record frames counted from the timeline start; removes [60, 90)
SETTINGS = ("timelineFrameRate", "timelineResolutionWidth", "timelineResolutionHeight")


def setting_differences(mine: Mapping[str, object], other: Mapping[str, object]) -> list[str]:
    return [
        f"{key} {mine.get(key)} against {other.get(key)}"
        for key in SETTINGS
        if not same_setting(mine.get(key), str(other.get(key)))
    ]


def import_otio(session: ResolveSession, path: Path, name: str) -> Timeline:
    options: ImportOptions = {"timelineName": name, "importSourceClips": True}
    require(session.pool.ImportTimelineFromFile(str(path), options), f"import {path.name}")
    return session.require_timeline(name)  # the lookup by the new name is the first read-back


def compare(before: Layout, after: Layout) -> tuple[list[str], list[str]]:
    """Findings are differences the cut does not explain; notes are the known one-frame shift."""
    findings: list[str] = []
    notes: list[str] = []
    if after.keys() != before.keys():
        findings.append(f"tracks differ: {sorted(before)} before, {sorted(after)} after")
    for key, items in before.items():
        pieces = otio_edit.pieces_after_cut([(i.start, i.duration) for i in items], *CUT)
        got = after.get(key, [])
        wanted = [(p.start, p.duration) for p in pieces]
        found = [(i.start, i.duration) for i in got]
        if wanted != found:
            findings.append(f"{key}: expected {wanted}, imported {found}")
            continue
        for piece, item in zip(pieces, got, strict=True):
            original = items[piece.origin]
            if key[0] != "video":
                continue
            if item.source_in is None or original.source_in is None:
                findings.append(f"{key} item at {item.start}: no source frame, media offline?")
                continue
            expected = original.source_in + round(piece.skipped * original.speed)
            where = f"{key} item at {item.start}: source in {item.source_in}, expected {expected}"
            if item.source_in - expected == -1:
                notes.append(f"{where} (the known one frame early on 29.97 media)")
            elif item.source_in != expected:
                findings.append(where)
    return findings, notes


def main() -> int:
    session = ResolveSession.connect(PROJECT)
    resolve = session.resolve
    if not resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    names = RunNames(time.strftime("%m%d%H%M"))
    name = names.timeline("otio cut")
    scratch = Path(tempfile.mkdtemp(prefix="otio-roundtrip-"))
    with dialog_watchdog(session.dialogs):
        source = session.require_timeline(SOURCE)
        session.assert_timelines_free([name])
        # The import takes the project's rate, and the rate is fixed once a timeline exists.
        off_default = setting_differences(source.GetSettings(), session.project.GetSettings())
        if off_default:
            raise ResolveError(
                f"{SOURCE!r} differs from the project ({off_default}); "
                "an OTIO import would come back at the project's rate"
            )
        before, clips_before = layout(source), pool_clip_count(session)
        exported, edited = scratch / "source.otio", scratch / "edited.otio"
        print(export_timeline(source, exported, resolve.EXPORT_OTIO, resolve.EXPORT_NONE))
        otio_edit.save(otio_edit.ripple_delete(otio_edit.load(exported), *CUT), edited)
        with RunStage(session, names, expected=()).run_bin(create=True):
            imported = import_otio(session, edited, name)
        findings, notes = compare(before, layout(imported))
        findings += setting_differences(imported.GetSettings(), source.GetSettings())
        if imported.GetStartFrame() != source.GetStartFrame():
            findings.append(
                f"start frame {imported.GetStartFrame()} against {source.GetStartFrame()}"
            )
        added = pool_clip_count(session) - clips_before
    print(f"imported {name!r}; pool clips added: {added}; files in {scratch}")
    print(f"leftovers to remove in Resolve: bin {names.bin!r} and timeline {name!r}")
    for note in notes:
        print(note)
    if findings:
        raise ResolveError("; ".join(findings))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ResolveError, ValueError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

## Running it

```bash
dvr-doctor status            # project, dialog and backup lines
dvr-backup --label otio-roundtrip
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B otio_roundtrip.py
dvr-doctor status
```

Each line is its own Bash call. `<plugin>` is the plugin root as SKILL.md expands it; this file is read as plain text, so the variable is not expanded here. `dvr-backup` saves whichever project is open, so the `project` line must name the project the user named before it runs. Exit statuses and the dialog watchdog: the skill `resolve-python`.

## Reading the result

- Exit 0 and no findings: the output holds the proof line of the export, the new timeline's name, the pool clips added, the scratch folder, the leftovers and the notes (the known one-frame shift).
- Exit 1: `failed:` lists the findings joined by `;`, for example `('video', 1): expected [(0, 60), (60, 30)], imported [...]`. The imported timeline stays.
- Exit 86 or 124: a dialog or the timeout. The state is unknown: read the project before repeating anything.
- Leftovers are never deleted by the script. The run bin, the imported timeline and the scratch folder in `/tmp` are named in the reply for the user to remove.
- UNTESTED inside the script: that `ImportTimelineFromFile` puts the source clips into the current (run) bin, and whether `GetSourceStartFrame` is meaningful for audio items.
