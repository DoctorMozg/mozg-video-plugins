# Formats: matrix, losses, relink, handover

<!-- toc:start -->

## Contents

- Export calls
- What each format keeps and loses
- How each format finds its media
- Reading an export back
- Handover
- Boundaries and fallbacks

<!-- toc:end -->

Every measurement below comes from the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux: probes for the exports and first re-imports, for deep reads of the re-imported timelines, and for AAF. The test timeline: 30 fps, 1080x1920, two video clips of 60 frames with a 30-frame gap, the second at 200 % from source frame 120, one timeline marker, two audio items. The project default rate was 24 fps. A cell that was not measured says UNTESTED.

## Export calls

`timeline.Export(path, type, subtype)` takes constants from `session.resolve`. The probes passed constants only; a third party reports that string names are rejected (python-string-enum-keys-rejected, UNTESTED here). The path must not exist yet: that is the never-overwrite rule, and what Resolve itself does with an existing file was not measured. Every export is write class for the guard (G7), so `dvr-backup` runs first.

| Format       | `type`, `subtype`                   | Target                          | Measured                             |
| ------------ | ----------------------------------- | ------------------------------- | ------------------------------------ |
| OTIO         | `EXPORT_OTIO`, `EXPORT_NONE`        | file                            | 62308 B, 0.7 ms                      |
| EDL          | `EXPORT_EDL`, `EXPORT_NONE`         | file                            | 359 B, 0.2 ms                        |
| EDL with CDL | `EXPORT_EDL`, `EXPORT_CDL`          | file                            | ran in the reel build, 2026-10-17/18 |
| FCP7 XML     | `EXPORT_FCP_7_XML`, `EXPORT_NONE`   | file                            | 30246 B, 1.6 ms                      |
| FCPXML 1.8   | `EXPORT_FCPXML_1_8`, `EXPORT_NONE`  | file                            | 1979 B, 1.0 ms                       |
| FCPXML 1.9   | `EXPORT_FCPXML_1_9`, `EXPORT_NONE`  | file                            | 2405 B, 0.9 ms                       |
| FCPXML 1.10  | `EXPORT_FCPXML_1_10`, `EXPORT_NONE` | directory holding `Info.fcpxml` | 2406 B inside, 0.9 ms                |
| AAF          | `EXPORT_AAF`, `EXPORT_AAF_NEW`      | file                            | 307200 B, 66.7 ms                    |
| DRT          | `EXPORT_DRT`, `EXPORT_NONE`         | file (a zip)                    | 21749 B, 95.6 ms                     |
| ALE          | `EXPORT_ALE`, `EXPORT_NONE`         | file                            | 1142 B, 0.7 ms                       |
| CSV          | `EXPORT_TEXT_CSV`, `EXPORT_NONE`    | file                            | 1254 B, 0.6 ms                       |
| TAB          | `EXPORT_TEXT_TAB`, `EXPORT_NONE`    | file                            | 1254 B, 0.2 ms                       |

Not run, so nothing is known of their output (UNTESTED): `EXPORT_AAF_EXISTING`, `EXPORT_ALE_CDL`, `EXPORT_SDL`, `EXPORT_MISSING_CLIPS`, `EXPORT_HDR_10_PROFILE_A`, `EXPORT_HDR_10_PROFILE_B` and the three `EXPORT_DOLBY_VISION_VER_*` constants.

## What each format keeps and loses

Re-import means `ImportTimelineFromFile` into the same project, except AAF (`ImportIntoTimeline`). The in-point numbers are source frames.

| Format          | Kept (measured)                                                                                                                                     | Lost or changed (measured)                                                                                                                                                                                                          | UNTESTED                                                                                             |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| OTIO            | Cuts at 0/60 and 90/60, 200 %, the marker, both audio items. Online with `importSourceClips` True.                                                  | The timeline came back at 24 fps although the file says 30.0, so the 60-frame items last 2.5 s instead of 2.0 s. In-point 120 became 119; an edited file with 15, 45, 120 gave 14, 44, 119. Offline with `importSourceClips` False. | Grades, changed effect values, audio levels, Link Group ID, `global_start_time` on a generated file. |
| EDL             | Video events and clip names. Online with or without `importSourceClips`; the match was probably by clip name against the Media Pool (an inference). | The marker. 200 % became 250 % (the `M2` line holds 60.0, read against 24 fps: an inference). Lengths 60 and 60 became 48 and 48, the same seconds at the project rate. In-point 119. One video track only.                         | A project at the file's rate, `EXPORT_SDL`, `EXPORT_MISSING_CLIPS`.                                  |
| EDL with CDL    | The EDL above plus `*ASC_SOP` and `*ASC_SAT` lines per event, six decimals.                                                                         | Everything the EDL loses.                                                                                                                                                                                                           | Re-import of the CDL lines.                                                                          |
| FCP7 XML        | Cuts and rate (30.0). Online with `importSourceClips` True.                                                                                         | The file itself holds 1920x1080 for the 1080x1920 timeline, and the re-import came back as 1920x1080. The marker. 200 % came back as 199.83 %. In-point 119.                                                                        | Vertical media other than the one phone clip.                                                        |
| FCPXML 1.10     | Size 1080x1920, rate 30.0, exact 200 %, cuts. The package directory itself imported.                                                                | The marker. In-point 119. Without `importSourceClips` the first clip stayed offline and the second linked.                                                                                                                          | Grades, effects, audio levels.                                                                       |
| FCPXML 1.8, 1.9 | Export only.                                                                                                                                        |                                                                                                                                                                                                                                     | Re-import.                                                                                           |
| AAF             | Export. Into a new empty timeline, both cuts at (0, 30) and (30, 40).                                                                               | On V2 and A2 unless `insertAdditionalTracks` is False.                                                                                                                                                                              | Retime, markers, in-points, levels, media files, `ImportTimelineFromFile` of an AAF.                 |
| DRT             | Cuts at 0/60 and 90/60, in-points 0 and 120 (no shift), the marker, both audio items, media online with `importSourceClips` False.                  | The import ignores `timelineName` (the stub: not valid for DRT).                                                                                                                                                                    | Speed, settings of the imported timeline, grades, effects, the name the import gave, a name clash.   |
| ALE             | Export: one tab-delimited row per timeline clip, with the whole source clip's range, not the used range. CRLF line ends.                            | No cut structure.                                                                                                                                                                                                                   | Import (no API call).                                                                                |
| CSV, TAB        | Export: 23 columns, rows for V1 and A1 events, an `M2` row after each retimed event, UTF-8 with a byte order mark.                                  | The timeline marker is not in the `Marker Keywords` column.                                                                                                                                                                         | Import (no API call).                                                                                |

The rate rows differ by format. Resolve-written OTIO and EDL came back at the project's 24 fps; FCP7 XML and FCPXML 1.10 came back at the file's 30.0. The OTIO the probes wrote by hand, at the media rate 29.97, was converted in time (60, 30, 60 became 48, 24, 48) where the Resolve-written file kept its 60 frames. The cause is UNTESTED, so every import is compared with the plan.

## How each format finds its media

`importSourceClips`: the stub says default True, but the offline result came from an explicit False. The omitted key was never measured: pass it every time. An import with True added 1 or 2 clips to the Media Pool (OTIO 2, edited OTIO 1, FCP7 XML 1, FCPXML 1.10 2, EDL 1).

| Format      | Link on re-import (measured)                                                                                                                                                                     | Media moved |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------- |
| OTIO        | `target_url` is a bare absolute path. Offline unless `importSourceClips` is True.                                                                                                                | UNTESTED    |
| EDL         | Online with and without the option; the file holds only the clip name, so the match was by name against the pool (inferred).                                                                     | UNTESTED    |
| FCP7 XML    | Offline unless `importSourceClips` is True.                                                                                                                                                      | UNTESTED    |
| FCPXML 1.10 | One of two clips linked without the option; both with it.                                                                                                                                        | UNTESTED    |
| DRT         | Online with `importSourceClips` False.                                                                                                                                                           | UNTESTED    |
| AAF         | `autoImportSourceClipsIntoMediaPool` is True by default (the stub). `sourceClipsPath` returned True with the media in place. `sourceClipsFolders` with a pool folder returned False in two runs. | UNTESTED    |

For moved media the relink calls (`UnlinkClips`, then `RelinkClips`) belong to `resolve-media-pool`; on pool items that an import created they are UNTESTED. Untried routes: `sourceClipsPath` in the import options, a rewritten `target_url` in the OTIO JSON, or `ReplaceClip`. The cheapest experiment: copy a scratch clip, point an OTIO at the copy, import with `importSourceClips` True and count the items whose `GetMediaPoolItem()` is None.

## Reading an export back

An `Export` that returned True proves nothing (python-setter-return-values-lie). `check_export` below returns one line per file (size and what parsed) and raises `ValueError` for a missing, empty or unreadable file. It reads OTIO, EDL, FCP7 XML, FCPXML (a file or the `.fcpxmld` package), DRT, AAF (header only), ALE, CSV and TAB. As a script it needs no Resolve and no backup: `python3 -B export_check.py FILE...`.

Checked offline on 2026-10-19: `ruff` and `mypy --strict` pass, and it ran on the 11 export files of the sweep plus one edited OTIO, and refused 12 damaged, missing or unknown inputs (empty, truncated, wrong type, wrong header, no header row). The plugin's `GuardEngine` finds nothing in it. It never contacts Resolve.

```python
"""Reads an exported timeline file back, so "it worked" rests on the file and not on a True."""

from __future__ import annotations

import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

CFB_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")  # an AAF is a Microsoft Compound File
EDL_EVENT = re.compile(r"^\d{3,}\s", re.MULTILINE)
PROJECT_NAME = re.compile(rb"<ProjectName>([^<]*)</ProjectName>")


def _otio(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not str(data.get("OTIO_SCHEMA", "")).startswith("Timeline."):
        raise ValueError("no Timeline at the top")
    tracks = data["tracks"]["children"]
    clips = [sum(c["OTIO_SCHEMA"].startswith("Clip") for c in t["children"]) for t in tracks]
    start = data.get("global_start_time", {}).get("value")
    return f"{len(tracks)} tracks, clips per track {clips}, start frame {start}"


def _edl(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    events = len(EDL_EVENT.findall(text))
    if "FCM:" not in text or not events:
        raise ValueError("no FCM line or no event lines")
    return f"{events} events, {text.count(chr(10) + 'M2 ')} retime lines"


def _xml(path: Path) -> str:
    root = ElementTree.parse(path).getroot()
    if root.tag == "xmeml":
        clips = len(list(root.iter("clipitem")))
        shapes = root.iter("samplecharacteristics")
        sizes = {(e.findtext("width"), e.findtext("height")) for e in shapes}
        return f"FCP7 XML, {clips} clipitems, frame sizes {sorted(sizes, key=str)}"
    if root.tag == "fcpxml":
        clips = len(list(root.iter("asset-clip")))
        sizes = {(f.get("width"), f.get("height")) for f in root.iter("format")}
        return f"FCPXML {root.get('version')}, {clips} clips, frame sizes {sorted(sizes, key=str)}"
    raise ValueError(f"unexpected XML root {root.tag!r}")


def _aaf(path: Path) -> str:
    with path.open("rb") as handle:
        if handle.read(len(CFB_MAGIC)) != CFB_MAGIC:
            raise ValueError("not a Compound File")
    return "Compound File header"


def drt_name(path: Path) -> str:
    """The timeline name stored in a DRT, which an import keeps whatever timelineName says."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        found = PROJECT_NAME.search(archive.read("project.xml"))
    if found is None or not any(n.startswith("SeqContainer/") for n in names):
        raise ValueError(f"{path} is not a DRT: no ProjectName or no SeqContainer")
    return found.group(1).decode("utf-8")


def _drt(path: Path) -> str:
    return f"zip, stored timeline name {drt_name(path)!r}"


def _ale(path: Path) -> str:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0] != "Heading" or "Column" not in lines or "Data" not in lines:
        raise ValueError("no Heading, Column and Data blocks")
    return f"{sum(bool(line.strip()) for line in lines[lines.index('Data') + 1 :])} rows"


def _table(path: Path) -> str:
    text = path.read_text(encoding="utf-8-sig")  # Resolve writes a byte order mark
    delimiter = "\t" if "\t" in text.partition("\n")[0] else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not rows or "Source In" not in rows[0]:
        raise ValueError("no header row with a Source In column")
    return f"{len(rows) - 1} rows, {len(rows[0])} columns"


READERS = {
    ".otio": _otio,
    ".edl": _edl,
    ".xml": _xml,
    ".fcpxml": _xml,
    ".aaf": _aaf,
    ".drt": _drt,
    ".ale": _ale,
    ".csv": _table,
    ".txt": _table,
}


def check_export(path: Path) -> str:
    """One line on what the export holds; ValueError when it is not what its extension says."""
    document = path / "Info.fcpxml" if path.is_dir() else path  # FCPXML 1.10 is a package
    if not document.is_file() or document.stat().st_size == 0:
        raise ValueError(f"{path} is missing or empty")
    reader = READERS.get(document.suffix.lower())
    if reader is None:
        raise ValueError(f"no reader for {document.suffix!r}; known: {sorted(READERS)}")
    try:
        held = reader(document)
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        zipfile.BadZipFile,
        ElementTree.ParseError,
    ) as error:
        raise ValueError(f"{document} does not read back: {error}") from error
    return f"{path.name}: {document.stat().st_size} B, {held}"


if __name__ == "__main__":
    try:
        for argument in sys.argv[1:]:
            print(check_export(Path(argument)))
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

## Handover

| Receiver                            | Send                                                   | Receives (measured)                                                                                       | Loses or unknown                                                                                                                       |
| ----------------------------------- | ------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| A colourist working in Resolve      | DRT                                                    | Cuts, in-points, the marker and both audio items with online media; the ledger calls DRT lossless.        | Speed, grades, effects and settings inside a DRT: UNTESTED.                                                                            |
| A colourist in another grading tool | EDL with CDL                                           | One video track of events, clip names, the ASC CDL per event (six decimals, read back in the reel build). | Markers, further video tracks, nodes, masks, ResolveFX. 200 % reads 250 % at 24 fps. What the other tool does with the file: UNTESTED. |
| An audio editor                     | AAF                                                    | A Compound File that Resolve imports back with the cuts in place.                                         | Levels, fades, pan, the media files and what the audio tool reads: UNTESTED.                                                           |
| An editor in another NLE            | FCPXML 1.10, 1.9 or FCP7 XML, as the receiver names it | Files that Resolve itself re-imports; 1.10 kept the vertical size.                                        | FCP7 XML makes a vertical cut 1920x1080. Markers are lost in both. No other application was tried: UNTESTED.                           |
| A script that edits the cut         | OTIO                                                   | Cuts, speed, the marker, effect slot names; plain JSON.                                                   | Grades. Effect values beyond the one slot that carried them (below).                                                                   |
| A log or conform sheet              | ALE, CSV or TAB                                        | Rows per clip or per event.                                                                               | ALE has no cut structure. No import call.                                                                                              |

## Boundaries and fallbacks

- The OTIO that Resolve wrote names effect slots (Transform, Cropping, Composite, Dynamic Zoom, the Fairlight slots) and, in the sample, carried values and key frames only for the disabled Dynamic Zoom. Whether a changed Transform or Composite is written, and whether an import applies any slot, is UNTESTED.
- No format here was shown to carry node graphs, masks, ResolveFX or OpenFX, or Fusion comps. No API call adds a node, a mask or an effect (colour-no-node-building, UI-ONLY). Whether a DRX or DRT carrying effects imports was not tried.
- Fallbacks, in order: a grade as data (CDL, LUT, DRX) through `resolve-colour`; a Fusion comp through its own text export (`resolve-fusion`); a rendered file next to the cut (`resolve-render`, `resolve-deliver`), since the grade then sits in the pixels; or the user builds the look in the interface and the reply names what to build.
- A copy that stays inside one project needs no file: `DuplicateTimeline` carries the LUT, CDL, volumes, fades and markers into the copy (timeline-duplicate-carries-grade, QUIRK). That is `resolve-timeline`.
- A whole project moves as a `.drp` (`ExportProject`, `ImportProject`): that is `resolve-python`.
