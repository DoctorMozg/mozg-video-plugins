# Retime and transitions

<!-- toc:start -->

## Contents

- SetSpeed: what it does
- Reading the source range after a retime
- Constants of a retime
- Transitions
- The script: a variant on a copy

<!-- toc:end -->

Facts are for Resolve Studio 21.1.1.10 on Linux. "The sweep" is the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "The reel" is a real build of the author (a phone-footage reel, made live on 2026-10-18), cited as such. Trap ids point into `traps.md`.

## SetSpeed: what it does

One item of 120 frames over source frames 60..180 of an 8 s clip (240 frames, 30 fps), handles 60 and 60, then `SetSpeed({"Percentage": p})` (`timeline-set-speed-semantics`):

| Call          | Item after             | Source after         | Note                                                                                 |
| ------------- | ---------------------- | -------------------- | ------------------------------------------------------------------------------------ |
| 50            | 120 frames             | 60..120              | duration kept                                                                        |
| 25            | 120 frames             | 60..90               | duration kept                                                                        |
| 100           | 120 frames             | 60..180              | unchanged                                                                            |
| 200           | 90 frames              | 60..238              | clamped: 240 source frames would be needed                                           |
| 400           | 45 frames              | 60..236              | clamped                                                                              |
| 0             | two items of 60 frames | 60..120 and 120..120 | frozen at the playhead, the item split there; the first item still reads 100 percent |
| -100          | 120 frames             | 179..59              | reversed                                                                             |
| -200          | 90 frames              | 179..0               | reversed, clamped at the media start                                                 |
| 200, then 100 | 90 frames              | 60..150              | does not round-trip                                                                  |
| 200, then 50  | 90 frames              | 60..105              |                                                                                      |
| 50, then 200  | 90 frames              | 60..238              |                                                                                      |

- The in-point stays. The duration stays while the media has enough frames after the in-point; otherwise the item gets shorter, and the lost frames do not come back. Set the speed once. In the reel every `GetEnd()` matched the plan after its speed changes (50, 200 and 300 percent, and two freezes), because each clip had the frames.
- A speed change replaces the item. The handle from before the call is stale and answers None, so the item is looked up again with `clip_at` (reel; `timeline-set-speed-replaces-item`).
- The linked sound follows: after each call the audio item had the same start and length as the picture.
- `PitchCorrection` keeps a 1 kHz tone at 1 kHz at 200 percent; with `False` it doubled to 2 kHz (measured on a render). The key rides in the same dict: `{"Percentage": 200, "PitchCorrection": False}`.
- Freeze: the sweep split the item at the playhead and froze the second half. The reel's two freezes (48 and 78 frames) each came out as one item that holds the last frame of the placed range (`source_start + length - 1`). The cause is UNTESTED. The sweep's frame grabs had moved the playhead into the item before the call, and the reel sets no playhead until its build is done. After `SetSpeed(0)` the item count and every source range are read back, and the playhead is moved and read back first.
- `RippleTimeline` ran once: a 60-frame item followed by a 30-frame item, slowed to 200 percent. With `False` the second item stayed at frame 60 and left a gap of 30 frames; with `True` it moved up to frame 30. The sound followed the picture both times. A call without the key was not run (the stub says the default is False). `StretchKeyframesToFit` never ran: UNTESTED.

## Reading the source range after a retime

`GetSourceStartFrame()` equalled the planned in-point in every run. `GetSourceEndFrame()` can fall short of `start + frames * speed / 100`:

| Case                                          | Shortfall                                              | Source                              |
| --------------------------------------------- | ------------------------------------------------------ | ----------------------------------- |
| 25 and 50 percent, duration kept              | none                                                   | the sweep                           |
| 300 percent, 19 frames, in the reel           | up to 1 frame (the audit tolerates 1)                  | `timeline-retimed-source-end-slack` |
| 200 and 400 percent, clamped by the media end | 2 and 4 frames (238 and 236 against 240)               | the sweep                           |
| speed 100, range ending at the media end      | the last frame, never the exclusive end (89 for 0..90) | the sweep                           |

Rule: compare the in-point and the duration exactly, the speed with a tolerance of 0.01 and the end with a slack of 1 frame, as the reel does. A changed duration means the media end clamped the item (200 and 400 percent in the sweep). A shortfall above 1 frame on an item of unchanged duration was never measured and counts as drift. Why the shortfall differs between media is UNTESTED.

## Constants of a retime

- Use the module constants by name (`timeline-constants-not-in-name-order`). `DYNAMIC_ZOOM_EASE_IN_AND_OUT` and `RETIME_OPTICAL_FLOW` are both 3, `MOTION_EST_SPEED_WARP_BETTER` is 5 and `MOTION_EST_SPEED_WARP_FASTER` is 6 (the sweep, 2026-10-17). `RETIME_NEAREST` 1, `RETIME_FRAME_BLEND` 2 and `RETIME_OPTICAL_FLOW` 3 were also read back from `RetimeProcess`.
- The reel sets optical flow with `SetProperties({"RetimeProcess": resolve.RETIME_OPTICAL_FLOW, "MotionEstimation": resolve.MOTION_EST_SPEED_WARP_BETTER})` and a slow pull-back with `{"DynamicZoomEnabled": True, "DynamicZoomEase": resolve.DYNAMIC_ZOOM_EASE_IN_AND_OUT}`, on the fresh item after the speed, and reads every key back.
- A picture clip always reports `DynamicZoomEnabled`, `DynamicZoomEase`, `RetimeProcess` and `MotionEstimation` (False, 0, 0, 0 until set); an audio clip reports none (`timeline-picture-clip-default-properties`). A default is not a setting someone made.

## Transitions

`item.AddTransition({"type": name, "category": c, "position": "end", "alignment": "center", "duration": n})` returns the transition item or None (`timeline-transitions`).

| Category | Answered with an item                                                                                      | Answered None                                              |
| -------- | ---------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| `simple` | Cross Dissolve, Dip To Color Dissolve, Additive Dissolve, Non-Additive Dissolve, Blur Dissolve, Smooth Cut | an unknown name; `Dip to Color Dissolve` (lower-case "to") |
| `fusion` | Block Glitch, Box Twist, Box Wipe, Brightness Flash, Camera Shake, Checker Wipe, Circle Spin, Circles      | an unknown name                                            |
| `audio`  | Cross Fade +3 dB, Cross Fade -3 dB                                                                         | Cross Fade +0 dB                                           |

- The sweep paired each name with one item in turn, so a None for a known name may owe to its item or its options and not to the spelling. The same holds for `Dip To Color Dissolve` with `position` `start` and `alignment` `right` on the second of two clips that already had a dissolve at their cut (None). The cause of these three answers is UNTESTED.
- The stub lists the categories `simple`, `fusion`, `ofx` and `audio`, the positions `start` and `end`, the alignments `left`, `center` and `right`, and a `duration` in frames that is automatic when omitted. The `ofx` category and the omitted duration never ran: UNTESTED.
- Names come from the Templates list, which no API reads (`timeline-no-template-list`, `placement-and-frames.md`). The first eight names of the sorted fusion list were tried; the bundle holds 67 transitions (ledger).
- A transition is an item. On V1 it has `GetType()` of `transition` and an empty `GetProperties()`, and it spans the cut: a dissolve of `n` frames at the cut `at` runs from `at - n // 2` to `at - n // 2 + n` (a 6-frame dissolve at 272 read 269 to 275 in the sweep). The reel's audit holds both of its dissolves, of 6 and 8 frames, to this span. A cut of 11 clips and 2 dissolves lists 13 items, so `clips_on` of `dvrkit` leaves transitions out and `items_in_track` keeps them.
- Audio transitions need audio items. `AppendToTimeline` returns the video items only, so they come from `GetItemListInTrack("audio", n)`. The first probe appended with `mediaType` 1, found 0 audio items and so tried none; the second appended picture and sound, and two crossfades answered.
- The reel adds the dissolves after the speeds: `SetSpeed` replaces the item, and what a dissolve on the old item would become was not tried.
- The reel's audit compares each dissolve with its planned span because Resolve may shorten a dissolve to the handles it has. No run showed a shortened one: UNTESTED.

## The script: a variant on a copy

`variant_cut.py` duplicates a finished cut, slows one clip to 50 percent, adds a 12-frame dissolve at a cut on the copy, and proves that the original did not change. The name of the finished cut goes into `SOURCE` (`build_timeline.py` prints it). Run order as in `resolve-python`: `dvr-doctor status`, `dvr-backup`, then the script under `timeout`.

Checked offline on 2026-10-19: the module loads with only the plugin `src` on the path, `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and the guard scanner reports no finding and the write names `AddTransition`, `DuplicateTimeline`, `SetSpeed`. It was not run against Resolve.

```python
"""Slows one clip and adds a dissolve on a COPY of a finished cut; the original stays as built."""

from __future__ import annotations  # the Resolve stub types exist only under TYPE_CHECKING

import math
import sys
import time
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage
from dvrkit.track_items import clip_at, clips_on, items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TransitionOptions

PROJECT = ""  # the project the user named; a blank name stops the run
SOURCE = "dvr 1019120000 cut"  # the finished timeline, named exactly as it is in the project
NAMES = RunNames(time.strftime("%m%d%H%M%S"))
SLOW_AT = 48  # timeline frame where the clip to slow down starts, counted from the timeline start
SLOW_PERCENT = 50.0  # slower than 100 always fits; a speed-up can hit the end of the media
DISSOLVE_AT = 48  # the cut where the outgoing clip ends
DISSOLVE_FRAMES = 12
END_SLACK = 1  # a retimed clip may report its source end one frame short (reel, 300 percent)

Layout = list[tuple[int, int, int]]


def layout(timeline: Timeline) -> Layout:
    """Start, length and first source frame of every clip on V1, counted from the timeline start."""
    origin = timeline.GetStartFrame()
    return [
        (int(item.GetStart() - origin), int(item.GetDuration()), item.GetSourceStartFrame())
        for item in clips_on(timeline, "video", 1)
    ]


def duplicate(session: ResolveSession, source: Timeline, name: str) -> Timeline:
    session.assert_timelines_free([name])  # a repeated name opens a blocking dialog
    copy = source.DuplicateTimeline(name)
    require(copy, f"duplicate the cut as {name!r}")
    session.activate(copy)  # edits are read back on the current timeline only
    return copy


def retime(timeline: Timeline, at: int, percent: float) -> None:
    if percent <= 0:
        raise ValueError("a freeze or a reverse is read back by hand, see retime-and-transitions")
    clip = clip_at(timeline, "video", 1, at)
    start, frames, first = clip.GetStart(), clip.GetDuration(), clip.GetSourceStartFrame()
    require(clip.SetSpeed({"Percentage": percent}), f"set {percent} percent at frame {at}")
    # A speed change replaces the item, so the handle from before the call is stale.
    clip = clip_at(timeline, "video", 1, at)
    problems: list[str] = []
    if abs(clip.GetSpeed().get("Percentage", -1.0) - percent) > 0.01:
        problems.append(f"speed reads {clip.GetSpeed()}")
    if (clip.GetStart(), clip.GetDuration()) != (start, frames):
        problems.append(f"length is {clip.GetDuration()}, was {frames}; the media end clamped it")
    if clip.GetSourceStartFrame() != first:
        problems.append(f"in-point moved to {clip.GetSourceStartFrame()}")
    wanted_end = first + math.floor(frames * percent / 100 + 0.5)
    if not 0 <= wanted_end - clip.GetSourceEndFrame() <= END_SLACK:
        problems.append(f"source ends at {clip.GetSourceEndFrame()}, wanted {wanted_end}")
    if problems:
        raise ResolveError(f"retime at frame {at} drifted: " + "; ".join(problems))


def dissolve(timeline: Timeline, at: int, frames: int) -> None:
    origin = timeline.GetStartFrame()
    outgoing = next((c for c in clips_on(timeline, "video", 1) if c.GetEnd() == origin + at), None)
    if outgoing is None:
        raise ResolveError(f"no clip ends at frame {at}")
    options: TransitionOptions = {
        "type": "Cross Dissolve",
        "category": "simple",
        "position": "end",
        "alignment": "center",
        "duration": frames,
    }
    require(outgoing.AddTransition(options), f"add a dissolve at frame {at}")
    # The dissolve is an item of V1 that spans the cut, so it is read back as one.
    spans = [
        (item.GetStart() - origin, item.GetEnd() - origin)
        for item in items_in_track(timeline, "video", 1)
        if item.GetType().lower() == "transition"
    ]
    wanted = (at - frames // 2, at - frames // 2 + frames)
    if wanted not in spans:
        raise ResolveError(f"the dissolve spans {spans}, wanted {wanted}")


def main() -> int:
    session = ResolveSession.connect(PROJECT)
    with dialog_watchdog(session.dialogs):
        source = session.require_timeline(SOURCE)
        before = layout(source)
        copy = duplicate(session, source, NAMES.timeline("variant"))
        try:
            if layout(copy) != before:
                raise ResolveError("the copy does not start as the same cut")
            retime(copy, SLOW_AT, SLOW_PERCENT)  # speeds first, then dissolves, as the reel did
            dissolve(copy, DISSOLVE_AT, DISSOLVE_FRAMES)
        except ResolveError:
            # A script cannot delete, so the failed copy is renamed to free its name.
            RunStage(session, NAMES, ()).park(copy)
            raise
        if layout(source) != before:
            raise ResolveError("the source cut changed; restore it from the backup")
        session.save()
    print(f"built {copy.GetName()!r}; {SOURCE!r} is unchanged")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ResolveError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What each call did live, on other scripts: `DuplicateTimeline` (the sweep; the reel's mix and graphics stages), `SetSpeed` with `Percentage` (the sweep and the reel), `AddTransition` with these five keys (the sweep and the reel), `GetSpeed`, `GetSourceStartFrame`, `GetSourceEndFrame`, `GetType` (the reel's audit), `RunStage.park` (the reel's failed rehearsals). Whether the copy is the current timeline after `DuplicateTimeline`, and reading the source timeline while the copy is current, are UNTESTED. The whole script: not run.
