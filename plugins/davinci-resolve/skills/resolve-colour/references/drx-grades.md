# DRX grade files: export and apply

<!-- toc:start -->

## Contents

- What a DRX is
- Exporting the grade of a clip
- Running the export
- Applying a DRX
- When something goes wrong
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Stub" is `DaVinciResolveScript.pyi` of 21.1.1.10, read 2026-10-19; "stub only" marks a call that the stub declares and no run recorded. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1.

## What a DRX is

A DRX is the file form of a gallery still: the grade of the node graph at the moment of the grab, without the picture. It is XML (`<Gallery::GyStill DbId=...>`) whose grade sits in `<Body>` hex blobs; `drx-edit.md` takes them apart. The export of a one-node clip with a CDL came to 8,074 bytes. The only call that applies a grade file is `Graph.ApplyGradeFromDRX(path, gradeMode)`; no call applies a gallery still object to a clip (stub). The user can import the file into the Gallery: after the sweep deleted its grabbed still, `ImportStills` answered True for the `.drx` and the album listed six stills again, the new one labelled `imp_1`.

## Exporting the grade of a clip

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass. The plugin's guard scanner reports the write calls `ExportStills`, `GrabStill` and `SetLabel`; the real `GuardEngine` denied the run command with G7 while no backup existed and let it pass once a fresh `.drp` did. The script ran against a throwaway fake of project, timeline, clips and gallery in 40 checks: an export of clip 2 whose DRX then went through `apply_grade.py --drx` onto clip 3, a start from the Deliver page, every argument refusal, a folder outside the volumes and a link that leads out of it, files already there, `GrabStill` answering None, a playhead that does not move, a clip on V2 over the frame, no video item, `SetLabel` and `ExportStills` refused, an export that answers True and writes nothing or only the PNG, the free edition and another project open. It was not run against Resolve.

The calls ran in the sweep: `GrabStill` and `ExportStills`, `SetLabel` before an export with a read-back and `GetCurrentVideoItem`. No record shows `GetStart()` called on the answer of `GetCurrentVideoItem`. The page: one run grabbed and exported on the Color page. A third-party report says `ExportStills` answers False off that page (`colour-page-bound-calls-return-false`, UNTESTED), and another run contradicts it for the Edit page: its gallery calls followed `OpenPage('edit')` directly, `GrabAllStills`, `SetLabel` and `ExportStills` all answered True, and an exported still file was found in the run's own render folder. Three more runs opened no page of their own and their exports answered True; the page they sat on is not recorded. The script still uses the Color page, as the colour sweep did, and puts the original page back. `PROJECT` names the one project it may use; the sandbox is `SandboxProject`, and another project only when the user names it.

```python
"""Exports the grade of one clip as a DRX file: a gallery still of its middle frame."""

from __future__ import annotations

import re
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.timecode import to_frames, to_timecode
from dvrkit.track_items import clips_on

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

PROJECT = "SandboxProject"  # the only project whose gallery this run may add a still to
USAGE = "usage: export_drx.py TIMELINE CLIP FOLDER PREFIX"
GRAB_PAGE = "color"  # a sweep run grabbed and exported its DRX here
SETTLE_S = 0.4  # Resolve has to land on the frame before the grab
WRITE_POLLS = 50  # the sweep waited up to 5 s for the files
WRITE_POLL_S = 0.1
PREFIX_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,60}")


def pick_clip(timeline: Timeline, clip_number: int) -> TimelineItem:
    clips = clips_on(timeline, "video", 1)
    if not 1 <= clip_number <= len(clips):
        raise ValueError(f"clip numbers run from 1 to {len(clips)}, got {clip_number}")
    return clips[clip_number - 1]


def middle_frame(item: TimelineItem) -> int:
    return int(item.GetStart()) + int(item.GetDuration()) // 2


def require_alone(timeline: Timeline, frame: int) -> None:
    """The grab takes the clip Resolve calls current, so no other video clip may cover the frame."""
    for track in range(2, int(timeline.GetTrackCount("video")) + 1):
        for other in clips_on(timeline, "video", track):
            if int(other.GetStart()) <= frame < int(other.GetEnd()):
                raise ResolveError(f"{other.GetName()!r} on V{track} covers frame {frame}")


def timecode_of(timeline: Timeline, frame: int) -> str:
    rate = float(str(timeline.GetSettings().get("timelineFrameRate")))
    if rate != int(rate):
        raise ResolveError(f"a timecode needs a whole frame rate, the timeline runs at {rate}")
    start = to_frames(timeline.GetStartTimecode(), int(rate))
    return to_timecode(start + frame - timeline.GetStartFrame(), int(rate))


def require_under_volume(session: ResolveSession, folder: Path) -> None:
    """The render rule, applied by caution: a folder outside every volume may open a dialog."""
    storage = session.resolve.GetMediaStorage()
    volumes = [Path(volume).resolve() for volume in storage.GetMountedVolumeList() or []]
    if not any(folder.resolve().is_relative_to(volume) for volume in volumes):
        listing = ", ".join(str(volume) for volume in volumes) or "none mounted"
        raise ResolveError(f"{folder} is not under a Media Storage volume ({listing})")


def move_playhead(timeline: Timeline, item: TimelineItem, timecode: str) -> None:
    require(timeline.SetCurrentTimecode(timecode), f"move the playhead to {timecode}")
    time.sleep(SETTLE_S)
    # A True answer may mean nothing moved, and the grab takes whichever clip lies under the head.
    shown = timeline.GetCurrentTimecode()
    if shown != timecode:
        raise ResolveError(f"the playhead is at {shown}, not at {timecode}: wrong clip")
    current = timeline.GetCurrentVideoItem()
    if current is None or int(current.GetStart()) != int(item.GetStart()):
        name = item.GetName()
        raise ResolveError(f"the video clip under the playhead at {timecode} is not {name!r}")


def wait_for_drx(folder: Path, prefix: str) -> Path:
    for _ in range(WRITE_POLLS):
        found = sorted(folder.glob(f"{prefix}*.drx"))
        if found and found[0].stat().st_size > 0:
            return found[0]
        time.sleep(WRITE_POLL_S)
    raise ResolveError(f"Resolve answered the export but wrote no {prefix}*.drx into {folder}")


def grab_and_export(session: ResolveSession, timeline: Timeline, folder: Path, prefix: str) -> Path:
    still = timeline.GrabStill()
    if still is None:
        raise ResolveError("Resolve grabbed no still: no video clip under the playhead?")
    album = session.project.GetGallery().GetCurrentStillAlbum()
    # The still stays in the gallery (Delete* is denied), so it is labelled for the user to find.
    require(album.SetLabel(still, prefix), f"label the still {prefix!r}")
    require(album.ExportStills([still], str(folder), prefix, "png"), "export the still")
    return wait_for_drx(folder, prefix)


def export_drx(
    session: ResolveSession, name: str, clip_number: int, folder: Path, prefix: str
) -> Path:
    timeline = session.require_timeline(name)
    item = pick_clip(timeline, clip_number)
    frame = middle_frame(item)
    require_alone(timeline, frame)
    timecode = timecode_of(timeline, frame)
    require_under_volume(session, folder)
    if any(folder.glob(f"{prefix}*")):
        raise ResolveError(f"{folder} already holds files that start with {prefix!r}")
    folder.mkdir(parents=True, exist_ok=True)
    session.activate(timeline)
    original_page = session.resolve.GetCurrentPage()
    session.open_page(GRAB_PAGE)
    try:
        move_playhead(timeline, item, timecode)
        return grab_and_export(session, timeline, folder, prefix)
    finally:
        session.open_page(original_page)


def parse(argv: Sequence[str]) -> tuple[str, int, Path, str]:
    name, clip, folder, prefix = argv
    if not clip.isdigit():
        raise ValueError(f"CLIP is a clip number on V1 such as 2, got {clip!r}")
    if not Path(folder).is_absolute():
        raise ValueError(f"FOLDER must be an absolute path, got {folder!r}")
    if not PREFIX_PATTERN.fullmatch(prefix):
        raise ValueError(f"PREFIX is 1-60 letters, digits, - or _, got {prefix!r}")
    return name, int(clip), Path(folder), prefix


def main(argv: Sequence[str]) -> int:
    if len(argv) != 4:
        print(USAGE, file=sys.stderr)
        return 2
    name, clip_number, folder, prefix = parse(argv)
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        path = export_drx(session, name, clip_number, folder, prefix)
    print(path)
    print(f"the gallery gained one still, labelled {prefix}: the user deletes it in the Gallery")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. Checks the four arguments before Resolve is touched: CLIP is a number on V1, FOLDER is absolute, PREFIX is 1 to 60 letters, digits, `-` or `_`.
1. Connects to `PROJECT`, refuses the free edition and an unknown timeline, and takes the middle frame of the chosen clip.
1. Refuses when a clip on V2 or above covers that frame (the grab takes the clip Resolve calls current), when FOLDER lies outside the Media Storage volumes, and when FOLDER already holds files that start with PREFIX. Then it creates FOLDER.
1. Makes the timeline current, opens the Color page, moves the playhead (0.4 s settle, timecode read back) and checks that the video clip under the playhead starts where the chosen clip starts.
1. Runs `GrabStill()`, `SetLabel(still, PREFIX)` and `ExportStills([still], FOLDER, PREFIX, 'png')`, then waits up to 5 s for `PREFIX*.drx`.
1. Puts the original page back, prints the path of the DRX and a note that the gallery gained a still.

## Running the export

Each line is its own Bash call. The backup comes first because the script text names write calls (G7): the grab adds a still to the gallery of the project.

```bash
dvr-doctor status
dvr-backup --label drx-export
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B export_drx.py grade 2 /abs/volume/colour-drx mine1
dvr-doctor status
```

`grade` is the timeline name and `2` the clip on V1. FOLDER lies under a Media Storage volume (`GetMountedVolumeList()` is the authority). The render rule is applied by caution: the gallery exports of the sweep went to folders under the volume, except one run, whose folder `color` beside its script no longer exists, so whether that export left the volume cannot be checked. The files are `mine1_1.1.1.drx` and `mine1_1.1.1.png`; the `_1.1.1` stayed the same in four runs and its meaning was not established. Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout.

Every run leaves one more still in the current album of the gallery: the album went from 5 to 6 after one `GrabStill`. The still carries PREFIX as its label. The script cannot remove it, because `DeleteStills` is a `Delete*` call and the guard denies it (G1): the user deletes it in the Gallery. A run that fails after the grab leaves the still too.

## Applying a DRX

`apply_grade.py --drx /abs/volume/colour-drx/mine1_1.1.1.drx` (`apply-grade.md`) adds a new version per chosen clip, fetches a fresh node graph and calls `ApplyGradeFromDRX(path, 0)`, so the earlier grade of the clip stays in its old version.

- **Fresh handle.** One run reset a clip to mean RGB (109.9, 103.5, 89.7), applied the exported DRX and read (76.8, 103.5, 116.7): the cool grade the file was taken from. Two other runs re-applied a warm CDL the same way and white came back to (255, 255, 178) within the probe's 12 levels.
- **Stale handle.** `ResetAllGrades` through a handle fetched before `LoadVersionByName` answered True and changed nothing in one run. In another run the `ApplyGradeFromDRX` that followed such a reset left the frame as it was, but the frame already held the grade of the DRX, so whether that call did anything is not known. Never apply through a handle fetched before `AddVersion` or `LoadVersionByName`.
- **Mode.** Only `gradeMode` 0 ran. The stub names 1 (source timecode aligned), 2 (start frames aligned) and `applyToAllLayers`; none was run (stub only).
- **Another clip.** Every run applied the DRX to the clip it was taken from. A different clip or timeline was never tried (UNTESTED); `CopyGrades` is the measured clip-to-clip route (`choose-method.md`).
- **A DRX Resolve dislikes is ignored without a word.** `ApplyGradeFromDRX` answered True for an edited file in one run and the white stayed (255, 255, 255), so no script can judge a DRX by its answer. Take stills before and after (`grab-stills.md`) and compare them (`measure-stills.md`).

## When something goes wrong

| `failed:` text                                                         | Cause and next step                                                                                                                                                                                                                                                                                                                                                  |
| ---------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `the video clip under the playhead at <tc> is not '<name>'`            | The playhead landed on another clip or on none. Nothing was grabbed                                                                                                                                                                                                                                                                                                  |
| `'<name>' on V2 covers frame <n>`                                      | A clip above V1 would be grabbed instead. Nothing was grabbed. Ask the user: the covering clip is theirs to move, or they export the grade from the Gallery                                                                                                                                                                                                          |
| `Resolve grabbed no still: no video clip under the playhead?`          | `GrabStill` answered None although `GetCurrentVideoItem` had returned the chosen clip. Never seen: in one run, where `GrabStill` answered None, the timeline had no video item (`GetCurrentVideoItem` None, `AddRenderJob` answering `''`, a black exported frame), and the script stops earlier on that with the first row of this table. Do not loop, ask the user |
| `Resolve refused to label the still`, `... to export the still`        | The grab happened: tell the user the gallery holds an unexported still                                                                                                                                                                                                                                                                                               |
| `Resolve answered the export but wrote no <prefix>*.drx into <folder>` | `ExportStills` said True and no file came within 5 s. Never seen live, only in the fake. Do not loop: look for a dialog (`dvr-doctor status`)                                                                                                                                                                                                                        |
| `<folder> is not under a Media Storage volume (...)`                   | Choose a folder under a volume                                                                                                                                                                                                                                                                                                                                       |
| `<folder> already holds files that start with '<prefix>'`              | Nothing is overwritten. Use a new prefix                                                                                                                                                                                                                                                                                                                             |
| `the playhead is at A, not at B: wrong clip`                           | `SetCurrentTimecode` answered True and the head stayed. Nothing was grabbed                                                                                                                                                                                                                                                                                          |

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- What a DRX carries beyond a CDL on one node: a LUT on a node, several nodes, windows, qualifiers, curves, ResolveFX. Whether a DRX that carries effects imports was not tried (`colour-no-node-building`).
- A DRX made in one project or build and applied in another.
- Any `ExportStills` format but `'png'`, which wrote the DRX beside the picture in every run.
- A clip with several node stack layers (`applyToAllLayers`).
- `Timeline.GrabAllStills(1 or 2)` as a way to export every clip at once: it grabbed one still for one clip, and no export of the lot was run.

Hand-offs: cutting and placing the clips first is `resolve-timeline`; the proof of the delivered picture is `resolve-verify`.
