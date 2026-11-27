# Properties, sync and markers

<!-- toc:start -->

## Contents

- Item properties: transform, crop, opacity
- Composite modes and output blanking
- SmartReframe
- Sync, alignment and multicam
- Markers
- The module: sync_and_marks.py

<!-- toc:end -->

Facts are for Resolve Studio 21.1.1.10 on Linux. "The sweep" is the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "The reel" is a real build of the author (a phone-footage reel, made live on 2026-10-18), cited as such. Trap ids point into `traps.md`.

## Item properties: transform, crop, opacity

`item.SetProperties({...})` takes the keys that `item.GetProperties()` lists for a picture clip: `Pan`, `Tilt`, `ZoomX`, `ZoomY`, `ZoomGang`, `RotationAngle`, `AnchorPointX`, `AnchorPointY`, `Pitch`, `Yaw`, `FlipX`, `FlipY`, `CropLeft`, `CropRight`, `CropTop`, `CropBottom`, `CropSoftness`, `CropRetain`, `Opacity`, `Distortion`, `CompositeMode`, the retime and dynamic-zoom keys, `Scaling`, `ResizeFilter` and the `...Enabled` switches. Pixels of the viewer, on a 1080x1920 timeline with a clip of four coloured quadrants (`timeline-item-properties-clip-silently`):

| Call                                         | What the picture did                             |
| -------------------------------------------- | ------------------------------------------------ |
| `ZoomX` 0.5 and `ZoomY` 0.5                  | shrank to the centre                             |
| `Pan` 270                                    | moved right by a quarter of the width            |
| `Tilt` 480                                   | moved up by a quarter of the height              |
| `FlipX` or `FlipY` True                      | mirrored left-right or top-bottom                |
| `RotationAngle` 180                          | turned over                                      |
| `RotationAngle` 90                           | turned counter-clockwise                         |
| `CropLeft` 540, with or without `CropRetain` | left half hidden, the rest stayed in place       |
| `CropTop` 960                                | top half hidden, the rest stayed in place        |
| `Opacity` 50                                 | a white quadrant read 128 over an empty timeline |
| `Opacity` 0                                  | black                                            |

Pan and tilt are timeline pixels here: 270 is a quarter of 1080 and 480 a quarter of 1920. A value outside the range is clipped without a word, and the call still answers True:

| Asked                   | Stored          |
| ----------------------- | --------------- |
| `Opacity` 150, then -20 | 100.0, then 0.0 |
| `ZoomX` -1, then 1000   | 0.0, then 100.0 |
| `RotationAngle` 400     | 360.0           |
| `Pan` 100000            | 4320.0          |
| `CropLeft` 5000         | 1080.0          |
| `Distortion` 5          | 1.0             |

One unknown key among valid ones made the whole call False, and the valid keys of that call were not applied (`Pan` stayed at its default).

Rules:

- `GetProperties()` is read back after every write, and every key is compared.
- One key per call, as the ledger advises (`timeline-item-properties-clip-silently`): a False answer for several keys names none of them. The reel sets `RetimeProcess` and `MotionEstimation` in one call and reads both back; that pair worked, and a wider rule from it is UNTESTED.
- Audio keys (`AudioVolume` and the like) answered False on an item of a timeline that was not current, while `Pan` answered True there. `session.activate(timeline)` comes first.
- `SetClipEnabled(False)` renders a video item black and `True` restores it.
- The default values of the retime and zoom keys are in `retime-and-transitions.md` (`timeline-picture-clip-default-properties`).

## Composite modes and output blanking

- `CompositeMode` takes the module constants, and their values are not 0, 1, 2: `COMPOSITE_NORMAL` read 0.0, `COMPOSITE_MULTIPLY` 4.0 and `COMPOSITE_SCREEN` 5.0. A second layer needs `AddTrack("video")` and `trackIndex` 2. Normal, multiply and screen matched gamma-space arithmetic within 30 levels per channel on a grey layer over a coloured one; a 50 percent grey layer over red read (203, 76, 62) where the arithmetic gives (191, 64, 64).
- Output blanking is a visible rectangle in pixel coordinates, not margins (`timeline-output-blanking-is-a-rectangle`). The keys are named like margins and the stub says "blanking in pixels", which misleads. On a 1080x1920 timeline the default reads `Top` 0, `Left` 0, `Right` 1080, `Bottom` 1920.

| `timeline.SetOutputBlanking(...)`                              | Result                                                                                   |
| -------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `Top` 300, `Bottom` 300, `Left` 0, `Right` 0 (read as margins) | True, stored as given, the whole frame black in the viewer                               |
| `Top` 300, `Bottom` 1620, `Left` 0, `Right` 1080               | True; 300 pixels black at the top and the bottom, the middle visible; the render matched |

An item follows the timeline blanking and reports `{}` until `item.SetUseTimelineForOutputBlanking(False)`. Its own `SetOutputBlanking` takes the same rectangle and showed in the viewer. The rectangle is passed, and a rendered or exported frame is checked (`resolve-verify`).

## SmartReframe

- `item.SmartReframe()` answered True and `project.GetSmartReframeStatus()` went from `Initializing` to `Complete` without an error. No item property changed, and the render kept the letterbox of the control (0.68 black rows before and after; `timeline-smart-reframe-analysis-only`).
- That run used a landscape clip on a 1080x1920 timeline with the default `scaleToFit`: no duplicated timeline, no `scaleToCrop`. Since 21.1.1 the feature is asynchronous (`Inactive`, `Initializing`, `Analyzing`, `Cancelled`, `Complete`, `Failed` in the stub). The manual is reported to want a duplicated timeline at the target aspect, `scaleToCrop` and a source that does not already match, with pan and tilt keyframes as the output (digitalproduction.com, 2026-10-06; tryuncle.com). All of this is UNTESTED (`timeline-smartreframe-preconditions`).
- Until a re-test in a scratch project the user names shows a changed render (status polling, a duplicated 9:16 timeline, `scaleToCrop`, a landscape clip), SmartReframe is not used. A shot is reframed with the item's own `Pan`, `Tilt` and `ZoomX`/`ZoomY`, and a rendered frame is checked.

## Sync, alignment and multicam

`timeline-sync-needs-constants-and-tracks`. `AutoSyncAudio` ran on a camera clip (150 frames, scratch sound) and a recorder file 18 frames off. The settings dict was keyed by the module constants. The call answered True, the camera clip then read `Synced Audio` equal to the recorder's file name and `Audio Offset` `'18.00'`, and the render showed picture and recorder sound together (offset 0.0 s against a tolerance of 0.06 s, the recorder's 200 Hz hum measured in it).

- The constants are numbers (`AUDIO_SYNC_MODE` 0.0, `AUDIO_SYNC_WAVEFORM` 0.0, `AUDIO_SYNC_CHANNEL_AUTOMATIC` -1.0), so the dict is keyed by numbers and not by names.
- The stub declares string keys (`syncMode`, `channelNumber`, `retainEmbeddedAudio`, `retainVideoMetadata`). The sweep would have tried them only after a failure of the first call, and the first call answered True, so they never ran: UNTESTED. The sweep shows that the constants work, not that the string keys fail.
- The list needs at least one video clip and one audio clip (stub).

`AutoAlignClips` ran on two cameras: camera A at frame 150 on V1 and A1, camera B at frame 0 on V2 and A2, B's event 0.5 s later inside its own clip:

| Items passed, options                                                    | Answer | What moved                                                                        |
| ------------------------------------------------------------------------ | ------ | --------------------------------------------------------------------------------- |
| the audio items of both cameras, waveform, `UseTrack` 1 or no `UseTrack` | True   | audio B went from 0 to 136, the bursts within 1 frame; the video of B stayed at 0 |
| the video items, waveform, `UseTrack` 1                                  | False  | nothing                                                                           |
| the video items, default options (timecode)                              | True   | video B went to 150; audio B stayed at 0                                          |

Only the items passed move; the linked partner of each stays where it was. After an alignment both halves of every camera are read back, and a render proves the result (`resolve-verify`).

Multicam:

- `pool.CreateMulticamClip([a, b], {"name": ..., "angleSyncMode": ..., "channelConfig": 1})` made a multicam clip of 5.5 s with audio sync and of 5.0 s with timecode sync. Appended, the item type reads `Multicam`.
- `FlattenMulticam(resolve.FLATTEN_MULTICAM_COPY_GRADE)` answered True and left one `Video + Audio` item.
- `PerformMulticamSmartSwitch` never produced a cut (`timeline-multicam-smart-switch-inert`): None without an argument, False for each of six settings dicts (empty, audio only, wide-angle detection, no analysis, two quality levels), and the video item count stayed 1.
- The 21.1.1.10 stub has three multicam calls (`CreateMulticamClip`, `PerformMulticamSmartSwitch`, `FlattenMulticam`) and none that picks an angle for a range (searched 2026-10-19). The ledger advises cutting by item ranges. How a script chooses the angle of a range is UNTESTED, and until it is shown the angle cut is the user's job on the Edit page.

## Markers

`timeline.AddMarker(frameId, color, name, note, duration, customData)`. `frameId` counts from the timeline start, and `GetMarkers()` keys a marker at the frame it was given (`timeline-marker-frame-is-relative`, `placement-and-frames.md`).

- Refused with False, on a timeline, a clip and a timeline item alike (`timeline-marker-refusals`): a second marker on a taken frame, an invalid colour, a duration of 0.
- The stub's `MarkerColor` lists 16 colours: Blue, Cyan, Green, Yellow, Red, Pink, Purple, Fuchsia, Rose, Lavender, Sky, Mint, Lemon, Sand, Cocoa, Cream. Blue, Red and Cyan ran; `Magenta` is not one of them and was refused.
- A name and a note in Russian with a line break read back unchanged. Custom data round-trips: after `UpdateMarkerCustomData`, `GetMarkerByCustomData` returned the marker with its `customData`.
- A frame past the end is accepted: an absolute frame 108010 became a marker at key 108010.
- Removing a marker is a `Delete*` call, which the guard denies (G1). The user removes it on the Edit page.
- The reel adds its beat markers and compares `set(timeline.GetMarkers())` with the planned frames.

## The module: sync_and_marks.py

Three functions for a session script: `sync_recorder` syncs a recorder file to a camera clip and reads the link back, `align_on_waveform` aligns the sound of several cameras and returns the new starts, and `add_marker` refuses an absolute frame and reads the marker back.

Checked offline on 2026-10-19 as a module: it loads with only the plugin `src` on the path, `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and the guard scanner reports no finding and the write names `AddMarker`, `AutoAlignClips`, `AutoSyncAudio`. It was not run against Resolve.

```python
"""Recorder sync, waveform alignment and checked markers; imported by a session script."""

from __future__ import annotations  # the Resolve stub types exist only under TYPE_CHECKING

from collections.abc import Sequence
from typing import TYPE_CHECKING, cast

from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import (
        AudioSyncSettings,
        AutoAlignOptions,
        MarkerColor,
        MediaPoolItem,
        Timeline,
    )


def sync_recorder(session: ResolveSession, camera: MediaPoolItem, recorder: MediaPoolItem) -> None:
    """Waveform-syncs separate sound to a camera clip, then reads the link and the offset back."""
    resolve = session.resolve
    # Only the module constants as keys were ever run; the stub's string keys are UNTESTED.
    settings = {
        resolve.AUDIO_SYNC_MODE: resolve.AUDIO_SYNC_WAVEFORM,
        resolve.AUDIO_SYNC_CHANNEL_NUMBER: resolve.AUDIO_SYNC_CHANNEL_AUTOMATIC,
        resolve.AUDIO_SYNC_RETAIN_EMBEDDED_AUDIO: False,
        resolve.AUDIO_SYNC_RETAIN_VIDEO_METADATA: False,
    }
    wrapped = cast("AudioSyncSettings", settings)
    require(session.pool.AutoSyncAudio([camera, recorder], wrapped), "sync the recorder")
    linked = camera.GetClipProperty("Synced Audio")
    if linked != recorder.GetName():
        raise ResolveError(f"the camera clip reports Synced Audio {linked!r}, not the recorder")


def align_on_waveform(
    session: ResolveSession, timeline: Timeline, audio_tracks: Sequence[int]
) -> list[float]:
    """Aligns the audio items of two or more audio tracks, one camera per track; returns starts."""
    if len(set(audio_tracks)) < 2:
        raise ValueError("alignment needs the audio of at least two cameras on separate tracks")
    items = [item for track in audio_tracks for item in items_in_track(timeline, "audio", track)]
    # Audio items on separate tracks aligned; video items were refused.
    options: AutoAlignOptions = {
        "SyncUsing": session.resolve.AUTO_ALIGN_CLIPS_USING_WAVEFORM,
        "UseTrack": 1,  # the value that ran
    }
    require(timeline.AutoAlignClips(items, options), "align the clips on their waveform")
    # The item handles may be stale after the call, so the starts come from a fresh listing.
    origin = timeline.GetStartFrame()
    return [
        item.GetStart() - origin
        for track in audio_tracks
        for item in items_in_track(timeline, "audio", track)
    ]


def add_marker(
    timeline: Timeline, at: int, color: MarkerColor, name: str, note: str = "", custom: str = ""
) -> None:
    """Adds a one-frame marker at a frame counted from the timeline start, then reads it back."""
    length = timeline.GetEndFrame() - timeline.GetStartFrame()
    if not 0 <= at <= length:
        # An absolute frame is accepted by Resolve and lands far past the end.
        raise ValueError(f"marker frame {at} is not inside the {length}-frame timeline")
    require(timeline.AddMarker(at, color, name, note, 1, custom), f"add the marker {name!r}")
    stored = timeline.GetMarkers().get(at)
    if stored is None or stored.get("name") != name or stored.get("customData") != custom:
        raise ResolveError(f"marker {name!r} did not read back at frame {at}: {stored}")
```

Each call ran live on other scripts: `AutoSyncAudio` with these four keys and `GetClipProperty("Synced Audio")`, `AutoAlignClips` with `SyncUsing` and `UseTrack` on audio items, `AddMarker` with six arguments and `GetMarkers` (also in the reel). The functions and their read-backs together: not run. The `cast` calls only satisfy the stub types: the sweep's string-key dicts were never sent, and `AudioSyncSettings` declares string keys while the constants are numbers.
