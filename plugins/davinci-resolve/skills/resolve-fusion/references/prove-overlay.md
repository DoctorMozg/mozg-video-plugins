# Prove the overlay with a still and a measurement

<!-- toc:start -->

## Contents

- Why pixels, and which stills
- The still script
- The measuring script
- What the scripts do, in order
- Running it
- Reading the numbers
- Not covered

<!-- toc:end -->

A title that reads back correctly can still be missing, off the frame or too dim: `GetInput` proves what the tool holds, not what the picture shows (fusion-setinput-returns-none). The proof is a rendered still and a measured box. The reel did this for every card: stills of the overlay carrier, which shows its text on black, held against the design within max(0.05 em, 5 px) on a frame 8 frames after the animation came to rest.

## Why pixels, and which stills

Provenance: `StillGrabber` (`dvrkit.stills`) and `dvrkit.ink` were ported from the reel's still and ink modules, which ran on Resolve Studio 21.1.1.10 on 2026-10-18; in that build 23 playhead moves all read back right at once. The two scripts below are new. `measure_overlay.py` ran for real on synthetic stills; `grab_stills.py` was checked offline only and not run on Resolve.

- The carrier timeline holds the title on black. Light text is found there by `ink`: every pixel with a channel above 200 counts, so anti-aliased edges stay out and the boxes are those of the solid glyphs.
- Text over video is found by `diff`: a still of the nested copy against a still of the same frame of the untouched source timeline. Dark text and text on a bright picture need this mode. Whether two stills of one untouched frame are identical in Resolve is UNTESTED; the default `--level 8` leaves room for noise.
- A frame without video under it exports as black and answers True (verify-still-black-without-video). `grab_stills.py` refuses such a frame before it exports.
- A still needs the Edit page, and a wrong playhead exports another frame without an error (verify-still-needs-edit-page, verify-still-takes-the-playhead-frame). `StillGrabber` opens the page, moves the playhead, waits 0.4 s and reads the timecode back before each export.
- Frame choice for `add_title.py`: any frame from `fade` to `length - 1 - fade` of the title has `Blend` 1.0. The middle, `length // 2`, is the safe pick; for the nested copy add the title's `start`.

## The still script

Save as `grab_stills.py`. It refuses a file that exists, so each pass uses a new folder or label.

```python
"""Stills of one timeline at chosen frames, for measuring an overlay (run dvr-backup first)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession
from dvrkit.stills import LABEL_PATTERN, StillGrabber
from dvrkit.track_items import items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline

PROJECT = "SandboxProject"  # the only project this run may touch; another needs the user's word


def absolute_folder(text: str) -> Path:
    path = Path(text)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError(f"the folder must be an absolute path, got {text!r}")
    return path


def label(text: str) -> str:
    if not LABEL_PATTERN.fullmatch(text):
        raise argparse.ArgumentTypeError(f"a label is letters, digits, spaces, . - _, got {text!r}")
    return text


def whole_fps(timeline: Timeline) -> int:
    # Timecode counts whole frames: 23.976 counts in 24. A drop-frame start is refused later.
    rate = float(timeline.GetSettings()["timelineFrameRate"])
    return round(rate)


def require_video_under(timeline: Timeline, frames: list[int]) -> None:
    """A still of a frame without video is black and still answers True."""
    origin = timeline.GetStartFrame()
    spans = [
        (item.GetStart(), item.GetStart() + item.GetDuration())
        for track in range(1, timeline.GetTrackCount("video") + 1)
        for item in items_in_track(timeline, "video", track)
    ]
    bare = [f for f in frames if not any(a <= origin + f < b for a, b in spans)]
    if bare:
        raise ResolveError(f"frames {bare} have no video under them: the stills would be black")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", help="name of the timeline to take stills of")
    parser.add_argument("folder", type=absolute_folder, help="where the PNG files go")
    parser.add_argument("label", type=label, help="file name start: <label>_<frame>.png")
    parser.add_argument(
        "frames", type=int, nargs="+", help="frames counted from the timeline start"
    )
    args = parser.parse_args(argv)
    session = ResolveSession.connect(PROJECT)
    with dialog_watchdog(session.dialogs):
        timeline = session.require_timeline(args.timeline)
        require_video_under(timeline, args.frames)
        grabber = StillGrabber(session, timeline, args.folder, whole_fps(timeline))
        for frame in args.frames:
            print(grabber.grab(frame, args.label))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        sys.exit(main(sys.argv[1:]))
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(2)
    except ResolveError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

## The measuring script

Save as `measure_overlay.py`. It needs numpy and Pillow, which the plugin does not install, and no Resolve at all.

```python
"""Measure where an overlay landed in stills: light ink on dark, or change against a control."""

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
from dvrkit import ink
from dvrkit.geometry import Rect

# The reel held text to max(0.05 em, 5 px); shifts worth catching are tens of pixels.
TOLERANCE_PX = 5.0
# Levels of 255 a pixel must change to count; two stills of one untouched frame must read zero.
CHANGE_LEVEL = 8


def absolute_path(text: str) -> Path:
    path = Path(text)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError(f"a path must be absolute, got {text!r}")
    return path


def bounded(low: float, high: float, whole: bool = False) -> Callable[[str], float]:
    """An argument parser for a number in low..high; NaN, infinity and (if asked) fractions fail."""

    def parse(text: str) -> float:
        try:
            value = float(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"a number is expected, got {text!r}") from None
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"{text!r} is outside {low:g}..{high:g}")
        if whole and value != int(value):
            raise argparse.ArgumentTypeError(f"a whole number is expected, got {text!r}")
        return value

    return parse


def frame_size(text: str) -> tuple[int, int]:
    found = re.fullmatch(r"([1-9][0-9]{2,4})x([1-9][0-9]{2,4})", text)
    if found is None:
        raise argparse.ArgumentTypeError(f"a size looks like 1080x1920, got {text!r}")
    return int(found.group(1)), int(found.group(2))


def pixel_box(text: str) -> Rect:
    try:
        x0, y0, x1, y1 = (float(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"a box looks like 65,270,1015,1250, got {text!r}"
        ) from None
    if not (x0 < x1 and y0 < y1):
        raise argparse.ArgumentTypeError(f"a box needs x0 < x1 and y0 < y1, got {text!r}")
    return Rect(x0, y0, x1, y1)


def shown(box: Rect) -> str:
    corners = f"{box.x0:.0f},{box.y0:.0f},{box.x1:.0f},{box.y1:.0f}"
    return f"{corners} ({box.width:.0f} x {box.height:.0f} px)"


def overshoot(inner: Rect, outer: Rect) -> str:
    """How far the inner box reaches past each side of the outer one, for the sides that it does."""
    past = {
        "left": outer.x0 - inner.x0,
        "top": outer.y0 - inner.y0,
        "right": inner.x1 - outer.x1,
        "bottom": inner.y1 - outer.y1,
    }
    return ", ".join(f"{side} by {amount:.0f} px" for side, amount in past.items() if amount > 0)


def finish(findings: list[str]) -> int:
    for text in findings:
        print(f"finding: {text}")
    print("verdict: ok" if not findings else f"verdict: {len(findings)} finding(s)")
    return 1 if findings else 0


def measure_ink(args: argparse.Namespace) -> int:
    pixels = ink.load_rgb(args.still, args.size)
    mask = ink.bright(pixels)
    box = ink.bounds(mask)
    if box is None:
        return finish(["no light ink: the text is missing, off the frame, or darker than 200"])
    rows = ink.lines(mask)
    colour = tuple(int(v) for v in np.median(pixels[mask], axis=0))
    print(f"ink: {len(rows)} line(s), box {shown(box)}, median colour {colour}")
    for number, row in enumerate(rows, start=1):
        print(f"line {number}: {shown(row)}")
    found: list[str] = []
    if args.lines is not None and len(rows) != args.lines:
        found.append(f"{len(rows)} line(s) of text, wanted {args.lines:g}")
    if args.inside is not None and not args.inside.contains(box):
        found.append(f"the text reaches past the allowed box: {overshoot(box, args.inside)}")
    if args.center_x is not None and abs(box.center[0] - args.center_x) > args.tolerance:
        found.append(f"centred at x={box.center[0]:.0f}, wanted {args.center_x:.0f}")
    if args.width is not None and abs(box.width - args.width) > args.tolerance:
        found.append(
            f"{box.width:.0f} px wide, wanted {args.width:.0f}: Size x {args.width / box.width:.3f}"
        )
    return finish(found)


def measure_diff(args: argparse.Namespace) -> int:
    before = ink.load_rgb(args.before, args.size)
    after = ink.load_rgb(args.after, args.size)
    level = int(args.level)
    changed = np.abs(before.astype(np.int16) - after.astype(np.int16)).max(axis=2) > level
    box = ink.bounds(changed)
    if box is None:
        return finish([f"no pixel changed by more than {level} levels: the overlay is not visible"])
    share = changed.mean() * 100
    print(f"changed: {int(changed.sum())} px ({share:.2f} percent), box {shown(box)}")
    found: list[str] = []
    if args.inside is not None and not args.inside.contains(box):
        found.append(f"the change reaches past the allowed box: {overshoot(box, args.inside)}")
    return finish(found)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    on_ink = modes.add_parser("ink", help="light text on a dark frame, such as a carrier timeline")
    on_ink.add_argument("still", type=absolute_path)
    on_ink.add_argument("--lines", type=bounded(0, 100, whole=True), help="lines in the design")
    on_ink.add_argument("--center-x", type=bounded(0, 100_000), help="x of the text middle, px")
    on_ink.add_argument(
        "--width", type=bounded(1, 100_000), help="ink width, px; a miss prints Size x"
    )
    on_ink.add_argument(
        "--tolerance", type=bounded(0, 1000), default=TOLERANCE_PX, help="slack, px"
    )
    on_diff = modes.add_parser("diff", help="a still with the overlay against one without it")
    on_diff.add_argument("before", type=absolute_path)
    on_diff.add_argument("after", type=absolute_path)
    on_diff.add_argument(
        "--level", type=bounded(0, 255, whole=True), default=CHANGE_LEVEL, help="levels of change"
    )
    for sub in (on_ink, on_diff):
        sub.add_argument("--size", type=frame_size, required=True, help="frame size, 1080x1920")
        sub.add_argument(
            "--inside", type=pixel_box, help="box the result must stay in: x0,y0,x1,y1"
        )
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return measure_ink(args) if args.mode == "ink" else measure_diff(args)
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

## What the scripts do, in order

`grab_stills.py`: refuses a relative folder and a label outside `[A-Za-z0-9 _.-]` (exit 2); connects to the sandbox project; finds the timeline by name; refuses frames with no video under them; makes a `StillGrabber`, which activates the timeline and opens the Edit page; for each frame refuses an existing file and a frame outside the timeline, moves the playhead, reads it back, exports, waits up to 4 s for a non-empty file, and prints the path `<folder>/<label>_<frame:04d>.png`.

`measure_overlay.py ink`: loads the still as 8-bit RGB of exactly `--size` (anything else exits 2), builds the bright mask, prints the box of all ink, one box per text line (ink rows split into lines where more than 20 empty pixel rows lie between them) and the median colour of the ink, then checks the options that were given: `--lines`, `--inside` (the ink box must lie in the given box), `--center-x` and `--width` within `--tolerance` pixels. A missed width prints the factor for Size. `diff`: the same loading for two stills, the box and share of the pixels that changed by more than `--level`, and `--inside`. Both end with `verdict: ok` or `verdict: N finding(s)`.

## Running it

Each line is its own Bash call. The still script needs the backup first, because its still export is made inside `dvrkit`, which the guard hook follows but does not scan: the hook cannot enforce the rule, so it stays a rule of this skill, as in `resolve-verify`. A backup newer than the age limit (30 minutes by default) covers the runs that follow it. The measurement needs neither Resolve nor a backup.

```bash
dvr-doctor status
dvr-backup --label fusion-stills
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B grab_stills.py "dvr r1019a title card" /abs/new/stills title 45
PYTHONPATH="<plugin>/src" python3 -B measure_overlay.py ink /abs/new/stills/title_0045.png --size 1080x1920 --lines 1 --center-x 540
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B grab_stills.py "dvr r1019a cut" /abs/new/stills cut 75
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B grab_stills.py "dvr r1019a titled" /abs/new/stills titled 75
PYTHONPATH="<plugin>/src" python3 -B measure_overlay.py diff /abs/new/stills/cut_0075.png /abs/new/stills/titled_0075.png --size 1080x1920 --inside 65,270,1015,1250
dvr-doctor status
```

The numbers are those of `add_title.py`'s default spec: a title of 90 frames, so its middle is frame 45 of the carrier, and frame 75 of the copy because the title starts at frame 30.

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. `grab_stills.py` exit status 0 done, 1 with a `failed:` line, 2 usage or a bad folder or label, 86 dialog watchdog, 124 timeout. Observed on 2026-10-19 without Resolve: `--help` exits 0, and a relative folder, a label with a slash, a frame that is not a whole number and a missing argument exit 2 with an argparse message. Observed exit statuses of `measure_overlay.py` on 2026-10-19, on synthetic 1080x1920 stills made with Pillow:

| Case                                                                                                                             | Exit | Output                                                                                                                                  |
| -------------------------------------------------------------------------------------------------------------------------------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `ink`, one white line                                                                                                            | 0    | `ink: 1 line(s), box 289,1470,796,1535 (507 x 65 px), median colour (255, 255, 255)` then `verdict: ok`                                 |
| `--lines 1` on a two-line still                                                                                                  | 1    | `finding: 2 line(s) of text, wanted 1`                                                                                                  |
| `--width 900` on 507 px of ink                                                                                                   | 1    | `finding: 507 px wide, wanted 900: Size x 1.775`                                                                                        |
| `--center-x 100`                                                                                                                 | 1    | `finding: centred at x=542, wanted 100`                                                                                                 |
| `--inside 0,0,200,200`                                                                                                           | 1    | `finding: the text reaches past the allowed box: right by 596 px, bottom by 1335 px`                                                    |
| an all-black still                                                                                                               | 1    | `finding: no light ink: the text is missing, off the frame, or darker than 200`                                                         |
| `diff` of two different stills                                                                                                   | 0    | `changed: 176880 px (8.53 percent), box 100,1500,980,1701 (880 x 201 px)`                                                               |
| `diff` of two identical stills                                                                                                   | 1    | `finding: no pixel changed by more than 8 levels: the overlay is not visible`                                                           |
| wrong `--size`, a 16-bit PNG, a missing file                                                                                     | 2    | `failed: ... is 1080x1920, not 1920x1080`, `failed: ... holds I;16 samples, wider than 8 bits ...`, `failed: cannot read the still ...` |
| relative path, `--size 1080`, `--lines 1.5`, `--width nan`, `--tolerance -1`, `--level 300`, a box with `x0 >= x1`, no arguments | 2    | an argparse message that names the argument                                                                                             |

## Reading the numbers

- Size: ink width is linear in Size. Reel: Text+ Size 1.0 is 714 px of em for Ubuntu Sans Condensed ExtraBold on a 1080x1920 frame, line pitch 1.21 em, cap height 0.73 em. Short film: em in pixels is Size x `em_per_width` x frame width, with `em_per_width` 0.7135 for Ubuntu Bold, 0.666 for Lato Black and 0.800 for URW Bookman Demi, measured on 1920 px of width. Another frame width is UNTESTED. A miss prints the factor: new Size = old Size x factor, in a new run.
- Shadow: the offset moves the shadow by Offset x 1.05 x frame width x Size pixels. The reel measured 1.59 px per unit per px of em (Ubuntu Sans Condensed ExtraBold, 714 px of em per unit of Size on 1080 px of width), and 1.59 x 714 / 1080 = 1.051 (derived here). The short film carried that value over, so it is one measurement, not two. Other fonts and frame widths: UNTESTED.
- Colour: a median of (255, 255, 255) is display white. In the reel's colour-managed setup 1.0 showed at about 72 percent, which is about 184 of 255 and under the threshold of 200, so `ink` finds no ink at all until the fill is raised (the reel used 12). The same silence means a missing title, so the printed `colour science: <mode>` of `add_title.py` and a still of the carrier tell the two apart.
- Safe area: the reel's figures for 1080x1920 are 65 px at the sides, 270 at the top and 670 at the bottom, so `--inside 65,270,1015,1250`. They are third-party figures for the Reels interface, not Meta's; the ledger entry deliver-captions-burn-in-safe-zone is UNTESTED and low confidence. The box is checked on the ink, so the shadow or outline width must be added by hand.
- Tolerance: the default is 5 px. The reel allowed max(0.05 em, 5 px) because Fusion's ink runs about 3 px wider and 1 px flatter than the font's own outlines.

## Not covered

- `diff` on real Resolve stills: UNTESTED (see above). Dark text: `ink` looks for light pixels only, so dark text is measured with `diff` against a still of the untouched cut.
- Colour-keyed text such as the reel's yellow key word: `dvrkit.ink.key_mask` and `ColorKey` exist, and neither script offers them.
- A timeline with a drop-frame start timecode: `StillGrabber` refuses it; a fractional rate is rounded to whole frames for timecode only.
- Two or more simultaneous titles in one still: `ink` reports their lines together.
- Seeing the picture. Python has no viewer (verify-no-eyes); the numbers above are the only eyes there are. When a picture itself must be judged, `resolve-verify` covers frames and `ffprobe` of renders.
