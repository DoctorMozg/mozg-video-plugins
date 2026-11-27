# Frames, ranges and tracks

<!-- toc:start -->

## Contents

- Frames: absolute and relative
- Ranges of AppendToTimeline
- Tracks and overlaps
- Subtitles first
- Playhead and inserts
- Chunks, saving and deleting

<!-- toc:end -->

Facts are for Resolve Studio 21.1.1.10 on Linux. "The sweep" is the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). Trap ids point into `traps.md`.

## Frames: absolute and relative

| Quantity                                            | Counted from           | At 30 fps                |
| --------------------------------------------------- | ---------------------- | ------------------------ |
| `timeline.GetStartFrame()`                          | frame 0 of the project | 108000 (86400 at 24 fps) |
| `item.GetStart()`, `item.GetEnd()`                  | frame 0 of the project | 108000 + n               |
| `recordFrame` of `AppendToTimeline`                 | frame 0 of the project | `GetStartFrame() + n`    |
| `frameId` of `AddMarker`, keys of `GetMarkers()`    | the timeline start     | n                        |
| `clip_at(timeline, kind, track, frame)` of `dvrkit` | the timeline start     | n                        |

- Read `GetStartFrame()`, never compute it. 108000 at 30 fps was read on Studio (in the sweep and in the reel) and 86400 at 24 fps on the free edition (an earlier Lua-bridge measurement, 2026-10-15). The rule "3600 seconds times the whole-number rate" fits both and is UNTESTED at 23.976 and 29.97, where a drop-frame start is not that product.
- Convert at the edge: `relative = absolute - timeline.GetStartFrame()`. `dvrkit.timecode.to_frames` and `to_timecode` convert non-drop timecode at a whole-number rate and raise on drop-frame text.
- A marker at an absolute frame is accepted (True) and lands far past the end: `GetMarkers()` keyed it 108010, and the OTIO export held it at 108010 on a timeline that starts at 108000 (`timeline-marker-frame-is-relative`).
- `SetStartTimecode` shifts the items with the start (`timeline-set-start-timecode-shifts`). Set it before the first clip, or read the positions again.
- A `recordFrame` below the timeline start, for example 0 on a timeline that starts at 86400, is reported by a third-party project to read back as placed and to render about zero frames, with the render job still Complete (`timeline-recordframe-before-start-renders-empty`, UNTESTED here). The cure costs nothing: add the start frame to every relative frame, and run `ffprobe` on every render.

## Ranges of AppendToTimeline

`endFrame` is exclusive and nothing is validated (`timeline-append-end-frame-exclusive`). Requests against a clip of 90 frames, in one run and repeated in another:

| `startFrame`..`endFrame` | What came back                                                              |
| ------------------------ | --------------------------------------------------------------------------- |
| 0..30                    | 30 frames, source 0..30                                                     |
| 0..90                    | 90 frames, source end 89: the last frame, never 90                          |
| 0..91                    | 91 frames; the extra frame freezes the last picture                         |
| 80..200                  | 120 frames; 110 of them frozen                                              |
| -5..10                   | 15 frames; 5 frozen at the head                                             |
| 50..50                   | None, nothing placed                                                        |
| 60..40                   | `[None]`, a list holding None; the next `.GetStart()` raises AttributeError |

Rules: `endFrame` is the last frame plus one and never past the clip's `Frames`; `startFrame` is at least 0 and below `endFrame`; every element of the answer is checked for None; `GetDuration()` of what came back is compared with the plan. `build_timeline.py` in `build-timeline.md` does all four (a range past the media end is refused there, not clamped).

Cutting silence and retakes has no scripting method (`timeline-no-api-silence-removal-tools`, UI-ONLY): Ripple Delete Silence, Fairlight Remove Silence, IntelliCut, Text Based Editing and IntelliScript are absent from the stubs, README and CHANGELOG of 21.1.1.10 (searched 2026-10-19). `GetTranscription` marks silence as `(...)` in the word text. The cut is made in the script: read the word times, turn the keep-ranges into frames, and append them with `AppendToTimeline`.

## Tracks and overlaps

A `trackIndex` that names a missing track lands on V1 without a word: with one video track, `trackIndex` 2 returned an item on `['video', 1]`; after `AddTrack("video")` the same call returned `['video', 2]` (`timeline-append-missing-track-lands-on-v1`). Call `AddTrack` first and compare `GetTrackTypeAndIndex()` of the item.

Two clips of 60 frames, the second with `recordFrame` 30, so the ranges overlap by 30 frames (`timeline-append-overlap-trimmed`):

| Case                              | V1                                  | V2                | A1                                               |
| --------------------------------- | ----------------------------------- | ----------------- | ------------------------------------------------ |
| one call, same track              | clip 1 at 0 (60); clip 2 at 60 (30) |                   | same as V1                                       |
| two calls, same track             | same                                |                   | same                                             |
| second call without `recordFrame` | clip 1 at 0 (60); clip 2 at 60 (60) |                   | same as V1                                       |
| clip 2 on V2 after `AddTrack`     | clip 1 at 0 (60)                    | clip 2 at 30 (60) | clip 1 at 0 (60); the sound of clip 2 at 60 (30) |
| no `trackIndex`                   | as same track                       |                   |                                                  |

- The second item of one track starts after the first and loses its head. A third-party ledger (samuelgursky/davinci-resolve-mcp, builds 19.1.3.7 to 21.0.2; desk research of 2026-10-18) says the earlier item wins and the later append is dropped. On 21.1.1.10 it was kept and trimmed; build drift is the likely cause and is UNTESTED.
- Picture and sound appended together put the sound on A1 whatever the video track is. The sound of a V2 item is trimmed by the sound already on A1. The reel places picture and sound apart: `mediaType` 1 for picture, `mediaType` 2 with an explicit `trackIndex` for sound, and one `AddTrack("audio", "stereo")` per extra sound track.
- The call returns the video items only when it places picture and sound: 9 clips with sound came back as 9 items, and A1 held 9 more. The sound is found with `GetItemListInTrack("audio", n)`. A placement with `mediaType` 2 returned a non-empty list in the reel.
- A dissolve is an item of V1 as well, so item counts include it (`retime-and-transitions.md`).

## Subtitles first

Cues keep their own times only when the SRT item is appended while the timeline is still empty (`timeline-srt-needs-empty-timeline`). Three cues at 0.5 s, 2.5 s and 4.2 s on a 150-frame video:

| Order                                            | First cue starts at                                       |
| ------------------------------------------------ | --------------------------------------------------------- |
| video first, then the SRT                        | frame 165 (150 + 15): the cues queue behind the last clip |
| SRT first, then the video                        | frame 15                                                  |
| video first, SRT with `recordFrame` at the start | frame 165: `recordFrame` is ignored for subtitles         |

Russian text, guillemets, `ё` and a line break inside a cue survived, and a side file rendered from the track held the three cues with the right times. The import of the SRT file into the pool and the track settings belong to `resolve-captions`; this file keeps only the order.

Checked offline on 2026-10-19 as a module: it loads with only the plugin `src` on the path, `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and the guard scanner reports no finding and the write names `AddTrack`, `AppendToTimeline`. Not run against Resolve.

```python
"""Appends an imported SRT to an empty timeline first, then pins the video; imported by a script."""

from __future__ import annotations  # the Resolve stub types exist only under TYPE_CHECKING

from typing import TYPE_CHECKING, cast

from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import AppendClipInfo, MediaPoolItem, Timeline


def captions_first(
    session: ResolveSession, timeline: Timeline, srt: MediaPoolItem, video: AppendClipInfo
) -> list[float]:
    """Returns the cue starts counted from the timeline start, read back after both appends."""
    if items_in_track(timeline, "video", 1) or items_in_track(timeline, "audio", 1):
        # Cues appended after clips queue behind the last one, whatever recordFrame says.
        raise ResolveError("the timeline already holds clips; the cues would not keep their times")
    require(timeline.AddTrack("subtitle"), "add a subtitle track")
    # The stub wants dicts; the bare item is the form that ran for an SRT.
    bare = cast("list[AppendClipInfo]", [srt])
    require(session.pool.AppendToTimeline(bare), "append the SRT")
    origin = timeline.GetStartFrame()
    # The video goes second, pinned to the start; recordFrame has no effect on the cues.
    pinned: AppendClipInfo = {**video, "recordFrame": origin, "trackIndex": 1}
    placed = session.pool.AppendToTimeline([pinned])
    if not placed or placed[0] is None:
        raise ResolveError("the video was not placed after the cues")
    return [item.GetStart() - origin for item in items_in_track(timeline, "subtitle", 1)]
```

The append of the bare SRT item (not a dict) ran in the sweep. Pinning the video with `recordFrame` ran in an earlier Lua-bridge measurement of 2026-10-15 on the free edition; the sweep appended it with no `recordFrame` and found one video item. The combination in the module above is UNTESTED.

## Playhead and inserts

- `GetCurrentTimecode` returned the timecode just given to `SetCurrentTimecode` on the first read in 23 of 23 moves on a 772-frame timeline (`timeline-playhead-read-after-set`). The read-back still follows every move that an action depends on, such as `SetSpeed(0)` (see `retime-and-transitions.md`).
- `InsertTitleIntoTimeline`, `InsertFusionTitleIntoTimeline`, `InsertGeneratorIntoTimeline` and `InsertFusionGeneratorIntoTimeline` take names from the Templates list, and the call must match the kind of the template; the wrong call returns None (`timeline-insert-template-kind`):

| Name                                                       | Call that answered                                           |
| ---------------------------------------------------------- | ------------------------------------------------------------ |
| Text                                                       | `InsertTitleIntoTimeline` or `InsertFusionTitleIntoTimeline` |
| Text+, Clean and Simple, Background Reveal, Digital Glitch | `InsertFusionTitleIntoTimeline`                              |
| Noise Gradient, Starfield                                  | `InsertFusionGeneratorIntoTimeline`                          |
| Solid Color                                                | `InsertGeneratorIntoTimeline`                                |

- No API lists titles, generators or transitions (`timeline-no-template-list`). The names are read from `/opt/resolve/Fusion/Templates/Templates.drfx` on this machine (per folder on this build: 111 titles, 67 transitions, 23 generators and 29 effects; subfolders add 18 subtitles, 5 animated subtitles and 21 stinger transitions). What a title says and how it looks belong to `resolve-fusion`.

## Chunks, saving and deleting

- A third-party project (samuelgursky/davinci-resolve-mcp) reports that an `AppendToTimeline` chunk that errored looks present in the live session and is lost at save (573 items came back as 500; `timeline-append-errored-chunk-lost-on-save`, UNTESTED here). Every chunk answer is checked, and the item counts are compared again from a fresh listing after `session.save()`.
- `DeleteClips` touches only the item passed (linked sound stays) and a ripple closes the gap; `DeleteTrack` refuses a locked track (`timeline-delete-clips-scope`). The guard denies every `Delete*` (G1). To restructure a cut, build a new timeline from the items to keep, and name what the user removes: a timeline or clip in the Media Pool (right-click, Delete).
