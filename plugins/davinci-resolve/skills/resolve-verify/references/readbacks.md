# Read-backs: which getter confirms which setter

<!-- toc:start -->

## Contents

- Rules for a read-back
- Render and queue
- Timeline, items and tracks
- Colour and Fusion
- Media pool and project
- Audio
- Interchange files
- Calls with no read-back
- Still export, step by step
- After a render: wait, then check the file

<!-- toc:end -->

## Rules for a read-back

- A read-back is rung 1 of the ladder: it shows what Resolve stored, never what came out. `SetRenderSettings` with `mp3` returned `True`, the job record said `mp3`, the file held `pcm_s24be` (`render-audio-codec-true-but-pcm`).
- Every Resolve getter below is `read` class in `data/api_classes.json` (checked 2026-10-19): no backup is needed to call it. The Fusion tool methods `GetInput` and `GetAttrs` are outside that table. Write the getter's answer into the evidence cell, next to the value that was asked for.
- Compare as the getter spells the value, with a tolerance for floats. The reel used 0.01 dB for volumes and 1e-6 for CDL values read from an EDL.
- Fetch again after a change of state: a graph handle belongs to the version it was fetched under (sandbox sweep, 2026-10-17).
- A getter can move the screen. `GetCurrentRenderMode` switches Resolve to the Deliver page, `RevealInStorage` to Media. A still then fails (see "Still export").
- A `None`, `''` or `[]` answer is a finding, not a pass. A truthy string from an AI call is a refusal (`python-missing-ai-package-string`).
- Names were checked against `/opt/resolve/Developer/Scripting/DaVinciResolveScript.pyi` on 2026-10-19 (`grep -n "def GetLUT" ...`). The Fusion tool methods are not in that file; the reel declares them.

## Render and queue

| Setter or action                                | Read-back                                                                       | Notes                                                                                                                                                        |
| ----------------------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `SetCurrentRenderFormatAndCodec(format, codec)` | `GetCurrentRenderFormatAndCodec()`                                              | Presets whose codec is outside the API's table read back blank (`render-preset-blank-codec`). The file decides.                                              |
| `SetRenderSettings({...})`                      | none: the stubs have no `GetRenderSettings`. Queue the job and read its record. | Answers `True` or `False` only, never which key (`render-settings-true-false-only`). Settings persist in the project (`render-settings-persist-in-project`). |
| `AddRenderJob()`                                | `GetRenderJobList()`, the record of the new job                                 | Compare before `StartRendering` (table below). The record echoes the request, not the encoder.                                                               |
| `StartRendering([job], False)`                  | `IsRenderingInProgress()`, and the raw `GetRenderJobStatus(job)` for the log    | A job still `Ready` after the start did not start. Do not branch on the status text (`render-jobstatus-follows-ui-language`, UNTESTED).                      |
| Finished job                                    | the file                                                                        | `references/ffmpeg-recipes.md`, sections 1 to 7.                                                                                                             |
| `SetCurrentRenderMode(mode)`                    | `GetCurrentRenderMode()`                                                        | 0 individual clips, 1 single clip. The getter also switches to Deliver.                                                                                      |
| `SaveAsNewRenderPreset`, `LoadRenderPreset`     | `GetRenderPresetList()` lists names only                                        | A just-saved preset can block format changes; load another preset, then retry (sandbox sweep, 2026-10-17).                                                   |

The job record against the request for a ProRes master, as ledger entry `render-job-record-check` gives it:

| Asked                                   | Record key                    | Reads as                                                                                                 |
| --------------------------------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------- |
| `FormatWidth` 1080, `FormatHeight` 1920 | same keys                     | `1080`, `1920`                                                                                           |
| `FrameRate` 30.0                        | `FrameRate`                   | the string `"30"`                                                                                        |
| `PixelAspectRatio` `"square"`           | `PixelAspectRatio`            | `1.0`                                                                                                    |
| format `mov`                            | `VideoFormat`                 | `QuickTime`                                                                                              |
| codec `ProRes422HQ`                     | `VideoCodec`                  | `Apple ProRes 422 HQ`                                                                                    |
| `AudioCodec` `lpcm`, 24 bit, 48000      | same keys                     | `lpcm`, `24`, `48000`                                                                                    |
| `TargetDir`, `CustomName`               | `TargetDir`, `OutputFilename` | the folder; the file name with its extension                                                             |
| the whole timeline                      | `MarkIn`, `MarkOut`           | `GetStartFrame()` and `GetEndFrame() - 1`, since `MarkOut` is the last frame (`render-job-record-check`) |

`JobStatus` is one of `Ready`, `Ready for background render`, `Rendering`, `Complete`, `Cancelled`, `Background Render Cancelled`, `Failed`, `Ready to remotely render`, `Remote Render Cancelled` per the stubs. A third-party report says the text follows the UI language (UNTESTED).

## Timeline, items and tracks

| Setter or action                                 | Read-back                                                                                                                         | Notes                                                                                                                                                               |
| ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `CreateEmptyTimeline`, `CreateTimelineFromClips` | `GetTimelineCount()`, `GetTimelineByIndex(i).GetName()`                                                                           | A duplicate name opens a blocking dialog: check the names first.                                                                                                    |
| `SetCurrentTimeline`                             | `Project.GetCurrentTimeline().GetName()`                                                                                          | A render job renders the current timeline.                                                                                                                          |
| `Timeline.SetSetting`, `SetSettings({...})`      | `Timeline.GetSettings()`, a dict (the project's when `useCustomSettings` is `'0'`)                                                | `README.md` also lists `GetSetting(name)`, absent from the stubs: UNTESTED here. The reel reads `GetSettings()`.                                                    |
| `AppendToTimeline([...])`                        | `GetItemListInTrack(type, index)`, then `GetStart()`, `GetEnd()`, `GetDuration()`, `GetSourceStartFrame()`, `GetSourceEndFrame()` | The call returns video items only. `endFrame` is exclusive and unchecked. A missing track lands on V1. A 300 percent retime reports its source end one frame short. |
| `AddTrack`                                       | `GetTrackCount(type)`, `GetTrackSubType(type, index)`, `item.GetTrackTypeAndIndex()`                                              |                                                                                                                                                                     |
| `SetStartTimecode`                               | `GetStartTimecode()`                                                                                                              | Shifts the items with it.                                                                                                                                           |
| `SetCurrentTimecode`                             | `GetCurrentTimecode()`                                                                                                            | Right on the first read in 23 of 23 moves (sandbox sweep, 2026-10-17). Still compare, every time.                                                                   |
| `OpenPage(page)`                                 | `Resolve.GetCurrentPage()`                                                                                                        |                                                                                                                                                                     |
| `AddMarker`                                      | `GetMarkers()`                                                                                                                    | `frameId` counts from the timeline start. A second marker on one frame is refused.                                                                                  |
| `item.SetProperties({...})`                      | `item.GetProperties()`                                                                                                            | One unknown key makes the whole call `False`; values clip silently. A picture item always reports the dynamic-zoom and retime keys.                                 |
| `item.SetSpeed`                                  | `item.GetSpeed()`                                                                                                                 | Does not round-trip: judge the rendered length (sandbox sweep, 2026-10-17).                                                                                         |
| `item.SetClipEnabled`, `item.SetFades`           | `GetClipEnabled()`, `GetFades()`                                                                                                  | The reel reads `GetFades()` after every `SetFades` and fails on a mismatch.                                                                                         |
| `SetClipColor`                                   | `GetClipColor()`                                                                                                                  | `''` means no colour.                                                                                                                                               |

## Colour and Fusion

| Setter or action                   | Read-back                                      | Notes                                                                                                                                                                      |
| ---------------------------------- | ---------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `graph.SetLUT(node, path)`         | `graph.GetLUT(node)`                           | The LUT must lie under `/opt/resolve/LUT`, named relative to it; refresh the list and wait about a second (`colour-lut-must-be-in-library`). The look still needs a frame. |
| `SetNodeCacheMode`                 | `GetNodeCacheMode(node)`                       | Exact (sandbox sweep, 2026-10-17).                                                                                                                                         |
| `AddVersion`, `LoadVersionByName`  | `GetVersionNameList(0)`, `GetCurrentVersion()` | Fetch the graph again after a version change.                                                                                                                              |
| `tool.SetInput(name, value, time)` | `tool.GetInput(name, time)`                    | `SetInput` returns `None` whether or not it worked (`fusion-setinput-returns-none`). Read every key and frame.                                                             |
| `tool.SetAttrs({...})` rename      | `tool.GetAttrs()` key `TOOLS_Name`             | `SetAttrs` answers nothing.                                                                                                                                                |

## Media pool and project

| Setter or action                       | Read-back                                                                                                  | Notes                                                                                                                                                                                                                                |
| -------------------------------------- | ---------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `ImportMedia([paths])`                 | the returned items, then `GetClipProperty('Type')`, `'Video Codec'`, `'FPS'`, `'Resolution'`, `'Duration'` | `[]` means nothing imported; the `{"FilePath": p}` form returns `None`. `Type` shows what decoded. An AAC source imports and renders silent: `Audio Codec` reading `AAC` is the warning, only a render proves the sound (see below). |
| `SetClipProperty(name, value)`         | `GetClipProperty(name)`                                                                                    | `'Clip Name'` returns `False` although the name changed (`media-pool-clip-name-returns-false`).                                                                                                                                      |
| `SetMetadata`, `SetThirdPartyMetadata` | `GetMetadata(type)`, `GetThirdPartyMetadata(type)`                                                         | An unknown key is refused.                                                                                                                                                                                                           |
| `Project.SetSettings`                  | `Project.GetSettings()`                                                                                    | The reel compares a list of expected keys at the start of every stage.                                                                                                                                                               |
| `MediaPoolItem.SetAudioMapping`        | `MediaPoolItem.GetAudioMapping()`                                                                          | Applies at once to items added afterwards (`audio-item-channel-mapping-needs-reload`).                                                                                                                                               |
| `LoadProject(name)`                    | `GetCurrentProject().GetName()`                                                                            | Compare to the project that was meant.                                                                                                                                                                                               |
| `ExportProject` (backup)               | a non-empty `.drp` at the new path                                                                         | `dvr-backup` checks this itself.                                                                                                                                                                                                     |

Rates and counts for placement come from Resolve's clip properties, not from ffprobe: a 30/1 variable-rate phone clip reads 29.97 fps and 2184 frames in Resolve (`media-pool-vfr-phone-clip-rate`).

## Audio

| Setter or action                                | Read-back                                 | Notes                                                                                                                                                                                                                                                                                     |
| ----------------------------------------------- | ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `item.SetProperties({"AudioVolume": dB})`       | `item.GetProperties().get("AudioVolume")` | Exact. The reel allowed 0.01 dB.                                                                                                                                                                                                                                                          |
| `NormalizeAudioLevel([...], options)`           | the same getter on every item             | A silent no-op on a timeline that is not the open one: activate it first, and treat 0 dB afterwards as "changed nothing". It lands near the target (peak -2.9 for -3.0, -23.5 LUFS for -23.0), so measure the render when the target is a contract (`audio-normalize-lands-near-target`). |
| `item.SetSourceAudioChannelMapping`             | `GetSourceAudioChannelMapping()`          | Reads back at once and is not heard until the project is saved and reloaded (`audio-item-channel-mapping-needs-reload`). Measure a render.                                                                                                                                                |
| `Timeline.SetVoiceIsolationState(track, state)` | `Timeline.GetVoiceIsolationState(track)`  | The item-level pair takes no track. The sandbox sweep of 2026-10-17 measured the effect in a render (noise fell 30.6 LU); the getter's read-back is UNTESTED.                                                                                                                             |

## Interchange files

| Setter or action                                   | Read-back                                                                                                                   | Notes                                                                                                                                                                                                                                           |
| -------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Timeline.Export(path, type, subtype)`             | the file at `path`: it exists, is not empty, and reads as its format (EDL text, XML, OTIO JSON)                             | Write class: a fresh `dvr-backup` first, and a path that does not exist yet. FCPXML 1.10 writes a package directory with `Info.fcpxml`.                                                                                                         |
| What an export keeps                               | compare the file with the timeline                                                                                          | An EDL loses markers and turns 200 % into 250 %. FCP7 XML writes 1920x1080 for a vertical timeline. Only DRT re-imports losslessly (sandbox sweep, 2026-10-17).                                                                                 |
| `MediaPool.ImportTimelineFromFile(path, options)`  | the returned timeline: name, `GetStartFrame()`, item count, each item's `GetStart()` and `GetEnd()` against the file's cuts | OTIO media is offline unless `importSourceClips` is `True`, the file's frame rate is ignored, and the in-point is one frame early at non-zero starts on 29.97 media. DRT import ignores `timelineName`. How to read "offline" back is UNTESTED. |
| `Timeline.ImportIntoTimeline(path, options)` (AAF) | the same item read-back                                                                                                     | The cuts land on V2 and A2 unless `insertAdditionalTracks` is `False`; `insertWithOffset` adds to the start timecode (sandbox sweep, 2026-10-17).                                                                                               |

## Calls with no read-back

The file or the picture is the only evidence for these.

| Call                                          | What stands in for a read-back                                                                                                                                                                                                                                                                                                                     |
| --------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SetCDL`                                      | No getter (`colour-setcdl-no-readback`). An EDL export with CDL shows the stored values to six decimals (`timeline.Export(path, resolve.EXPORT_EDL, resolve.EXPORT_CDL)`, write class, so a fresh `dvr-backup` and a path that does not exist yet; the reel parses it). The effect on the picture is a rendered frame against the ungraded source. |
| `ApplyGradeFromDRX`                           | A rendered frame.                                                                                                                                                                                                                                                                                                                                  |
| `ValidateDCTL`                                | Only checks that a main transform exists (`colour-validate-dctl-shallow`). Render a frame.                                                                                                                                                                                                                                                         |
| `SetRenderSettings`, the audio codec choice   | The queued job's record, then `ffprobe` of the file.                                                                                                                                                                                                                                                                                               |
| AAC input audio                               | Decodes as silence behind a normal clip (`media-pool-aac-input-silent`). `Audio Codec` reads `AAC` before any render: a warning, not a measurement. Render, then measure the sound (`ffmpeg-recipes.md`, section 7).                                                                                                                               |
| `SetColorOutputCache`, `SetFusionOutputCache` | Return `False` in every state: nothing to verify, do not use.                                                                                                                                                                                                                                                                                      |
| Anything audible                              | A rendered master, measured. Audio-only starts are refused with no cause found (`render-audio-only-start-refused`), so the master is the video render.                                                                                                                                                                                             |

## Still export, step by step

A still is the only way to look at a grade or a title from Python. Four facts decide the procedure.

- `ExportCurrentFrameAsStill` is write class: the guard (G7) denies the script until `dvr-backup` has written a fresh backup. Compare the project name first.
- It takes the frame under the playhead and reports nothing for a wrong one (`verify-still-takes-the-playhead-frame`).
- It returns `True` and writes a black frame when the playhead has no video (`verify-still-black-without-video`). `Timeline.GetCurrentVideoItem()` is declared in the stubs; its behaviour is UNTESTED, so the pixels judge.
- It is refused on the Deliver page, where every render leaves Resolve (`verify-still-needs-edit-page`).

Run it as `resolve-python` describes. The timecode is the timeline start plus the frame, so `01:00:00:00` plus 60 frames at 30 fps is `01:00:02:00`.

```python
import time
from pathlib import Path

from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession

PROJECT, TIMELINE = "PROJECT NAME", "TIMELINE NAME"
TIMECODE = "01:00:02:00"
TARGET = Path("/abs/scratch/still_0060.png")  # a new name: an existing file is never replaced

if TARGET.exists():
    raise ResolveError(f"{TARGET} already exists")
session = ResolveSession.connect(PROJECT)  # compares the project name on every access
timeline = session.require_timeline(TIMELINE)
session.activate(timeline)
session.open_page("edit")  # reads the page back
require(timeline.SetCurrentTimecode(TIMECODE), f"move the playhead to {TIMECODE}")
time.sleep(0.4)  # the reel settled 0.4 s before reading the playhead
shown = timeline.GetCurrentTimecode()
if shown != TIMECODE:
    raise ResolveError(f"playhead at {shown}, not {TIMECODE}: the still would show another frame")
require(session.project.ExportCurrentFrameAsStill(str(TARGET)), "export the still")
for _ in range(40):  # the file appears after the call returns
    if TARGET.is_file() and TARGET.stat().st_size > 0:
        break
    time.sleep(0.1)
else:
    raise ResolveError(f"no still was written to {TARGET}")
print(f"still written: {TARGET} ({TARGET.stat().st_size} bytes)")
```

Then judge the PNG: luma of the frame (`ffmpeg-recipes.md`, section 6), a look with the Read tool, and for a grade the comparison against the ungraded frame. The export takes 35 to 70 ms (sandbox sweep, 2026-10-17).

## After a render: wait, then check the file

Wait on the boolean, log the raw status, and let the file decide. A render that never started leaves no file, and the wait ends with a timeout error, which is the finding.

```python
import subprocess
from pathlib import Path

from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession

PROJECT, JOB = "PROJECT NAME", "JOB-ID-FROM-AddRenderJob"
OUTPUT = Path("/abs/render/folder/name.mov")  # TargetDir, CustomName and the extension
TIMEOUT_S = 120  # the reel took 6.4 and 6.8 s for 26 s of ProRes; allow a multiple

session = ResolveSession.connect(PROJECT)
project = session.project
session.wait_until(
    lambda: OUTPUT.is_file() and not project.IsRenderingInProgress(),
    TIMEOUT_S,
    f"the render file {OUTPUT.name}",
)
print("raw job status:", project.GetRenderJobStatus(JOB))  # logged, never compared with a word
if OUTPUT.stat().st_size == 0:
    raise ResolveError(f"{OUTPUT} is empty")
facts = [
    "ffprobe",
    "-v",
    "error",
    "-show_entries",
    "stream=codec_name,width,height,r_frame_rate",
    "-of",
    "compact",
    str(OUTPUT),
]
print(subprocess.run(facts, capture_output=True, text=True, timeout=60, check=True).stdout)
```

`wait_until` also ends when a dialog stays open. The rest of the checks are in `references/ffmpeg-recipes.md`.
