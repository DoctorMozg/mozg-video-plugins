# Stills of the picture

<!-- toc:start -->

## Contents

- Why a still
- The stills script
- Running it
- Reading the result
- Which frames
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Reel" is the real build of the phone-footage reel.

## Why a still

Python cannot see the screen (`verify-no-eyes`), and `SetCDL` has no getter (`colour-setcdl-no-readback`). A still exported from the timeline is the graded, composited frame (`verify-still-black-without-video`), so it is the evidence for a picture claim: the colour sweep measured every grade through such frames (a warm CDL moved red minus blue from 20.2 to 80.1, switching the node off and `ResetAllGrades` brought 20.2 back). The grade is judged on the numbers of two stills of the same frame, one before and one after (`measure-stills.md`).

Three traps decide the procedure, and `StillGrabber` of the plugin (`dvrkit.stills`) carries all three:

- The export is refused on the Deliver page, where every render leaves Resolve (`verify-still-needs-edit-page`). The grabber opens the Edit page. The sweep's own colour frames were taken on the Color page, so the export works on the Color page too.
- The export takes whatever frame is under the playhead and reports no error for a wrong one (`verify-still-takes-the-playhead-frame`). The grabber moves the playhead with `SetCurrentTimecode`, waits 0.4 s and reads `GetCurrentTimecode` back.
- The export answers `True` and writes a black frame when no video lies under the playhead (`verify-still-black-without-video`). The grabber cannot see that; the measuring script does: a mean luma near 0 on a frame that should have a picture is a failed still. One run wrote such a frame (luma 0.0) on a new timeline that had no video item: `GetCurrentVideoItem` and `GrabStill` answered None there, and `AddRenderJob` answered `''`, which the sweep found to be the answer for a timeline holding only an audio clip. Another run, 105 s later and with `GetCurrentVideoItem` returning an item, read luma 103.9. No other exported frame in the record is black.

## The stills script

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass, and the plugin's guard scanner finds nothing in the text, because the export hides inside `StillGrabber`. It ran against a throwaway fake of the project and timeline in 15 checks: `mids` and explicit frames, a start from the Deliver page, an existing still, a frame listed twice, a frame out of range, a word that is not a number, a relative folder, a bad label, an unknown timeline, a fractional frame rate, and an export that writes nothing. It was not run against Resolve. The pattern is the reel's `StillGrabber`, which ran live in its verification stages.

It writes no grade: it makes the timeline current, opens the Edit page and writes PNG files. Its still export is write class all the same (`data/api_classes.json`), and the hook cannot see it inside `StillGrabber`: run `dvr-backup` first. Save it in a scratch folder. `PROJECT` names the one project it may use; the sandbox is `SandboxProject`, and another project only when the user names it.

```python
"""Exports PNG stills of chosen frames, so a grade can be measured before and after."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession
from dvrkit.stills import StillGrabber
from dvrkit.track_items import clips_on

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline

PROJECT = "SandboxProject"  # the project the stills are taken from
USAGE = "usage: grab_stills.py TIMELINE LABEL FOLDER mids|FRAME [FRAME ...]"


def whole_rate(timeline: Timeline) -> int:
    rate = float(str(timeline.GetSettings().get("timelineFrameRate")))
    if rate != int(rate):
        raise ResolveError(f"stills need a whole frame rate, the timeline runs at {rate}")
    return int(rate)


def mid_frames(timeline: Timeline) -> list[int]:
    """The middle of every clip on V1, counted from the timeline start."""
    origin = timeline.GetStartFrame()
    return [
        int(item.GetStart()) - origin + int(item.GetDuration()) // 2
        for item in clips_on(timeline, "video", 1)
    ]


def wanted_frames(timeline: Timeline, words: Sequence[str]) -> list[int]:
    if list(words) == ["mids"]:
        return mid_frames(timeline)
    try:
        frames = [int(word) for word in words]
    except ValueError as error:
        raise ValueError(f"frames are 'mids' or whole numbers, got {list(words)}") from error
    if len(set(frames)) != len(frames):
        raise ValueError(f"a frame is listed twice: {frames}")
    return frames


def grab(
    session: ResolveSession, name: str, label: str, folder: Path, words: Sequence[str]
) -> list[str]:
    timeline = session.require_timeline(name)
    frames = wanted_frames(timeline, words)
    grabber = StillGrabber(session, timeline, folder, whole_rate(timeline))
    return [str(grabber.grab(frame, label)) for frame in frames]


def main(argv: Sequence[str]) -> int:
    if len(argv) < 4:
        print(USAGE, file=sys.stderr)
        return 2
    name, label, folder, *words = argv
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        print("\n".join(grab(session, name, label, Path(folder), words)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. Prints the usage and ends with status 2 on fewer than four arguments; refuses the free edition and a timeline that is not in the project.
1. Turns `mids` into the middle frame of every clip on V1, counted from the timeline start, or reads the frames given as whole numbers and refuses a frame listed twice.
1. Refuses a timeline whose frame rate is not whole (29.97, 23.976): the plugin's timecode maths needs whole rates, and a drop-frame start timecode is refused the same way.
1. Makes a `StillGrabber`, which makes the timeline current, opens the Edit page, creates the folder if it is missing, and then per frame checks the range and the label, refuses an existing file (a dangling link counts), moves the playhead and checks it, exports, and waits up to 4 s for a non-empty file.
1. Prints one path per still, `FOLDER/LABEL_FRAME.png`, with the frame as four digits.

## Running it

```bash
dvr-doctor status
dvr-backup --label colour
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B grab_stills.py grade before /abs/scratch/stills mids
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B grab_stills.py grade after /abs/scratch/stills mids
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. The first `grab_stills.py` line is the ungraded take, the second the graded one; the same `mids` gives the same frames, so `measure_stills.py compare` can pair `before_0045.png` with `after_0045.png`. The label is 1 to 80 letters, digits, spaces, dots, dashes and underscores. The folder is an absolute scratch folder; it is not a render folder, and the stills are PNG files, not video. The reel wrote its stills to a folder outside the Media Storage volume in its live verification stages, so this export needs no volume (unlike a render). Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout.

A second run with the same label and frames fails on the first still it finds already written, because nothing is overwritten. Use a new label (`after2`) or a new folder.

## Reading the result

| Output                                                       | Reads as                                                                                                                          |
| ------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| One path per frame, exit 0                                   | The files exist and hold data. That does not prove the picture: measure them                                                      |
| `a still is already there, not overwriting it`               | A still of that label and frame exists. Pick a new label                                                                          |
| `the playhead is at ..., not at ...`                         | The playhead did not land on the frame, so the still would show another one. Do not use the file                                  |
| `Resolve shows the '<page>' page, where a still is refused`  | The page changed under the run. Run the script again; the grabber opens the Edit page itself                                      |
| `stills need a whole frame rate, the timeline runs at 29.97` | A fractional rate. This script cannot take stills of that timeline                                                                |
| `Resolve answered the export but wrote no still to ...`      | The export said `True` and no file followed within 4 s. Do not retry in a loop: look for a dialog                                 |
| A mean luma near 0 in `measure_stills.py stats`              | No video under the playhead (a timeline without a video item, `GetCurrentVideoItem` None): the still is black, not a grade result |

## Which frames

- `mids` takes the middle of every clip on V1. A grade that differs between clips shows on its own clip's middle frame; a look that is the same on every clip is measured on all of them.
- Take the frames of a cut that is final. A still is judged against the frame of the same timeline position; when the cut changes between the before and the after, the pair compares different pictures. Cutting, placing and retiming belong to `resolve-timeline` and come first.
- A frame inside a dissolve or a title holds both layers; pick frames at rest.
- Each still costs the 0.4 s settle plus the export (35 to 70 ms, `verify-still-black-without-video`), so a hundred stills take about 50 seconds.

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- `Timeline.GetCurrentVideoItem()` as the check that video lies under the playhead: it answered None on the timeline without a video item in the black run and an item in the run 105 s later, but no run called it on a timeline that has video with the playhead outside every clip, so what it answers there is unknown.
- A timeline at a fractional frame rate. Render a short clip and take frames with `ffmpeg` instead (`resolve-verify`).
- `GetCurrentClipThumbnailImage` as a measuring tool: it answered `None` on the Edit page in four runs, on the Color page in one of them and on the first call of another; later Color-page calls returned a 288x162 dict. The three thumbnails of one run, taken at three timecodes, all had the mean luma 33.3, so whether the thumbnail follows the playhead was not established. Not a measuring tool.
- The gallery route (`GrabStill`, `ExportStills`): `drx-grades.md`.

Hand-offs: the proof of a delivered file (a decoded frame of the render, `ffprobe`) is `resolve-verify`; the numbers of the stills are `measure-stills.md`.
