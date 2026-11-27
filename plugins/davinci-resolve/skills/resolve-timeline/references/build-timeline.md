# Build a timeline

<!-- toc:start -->

## Contents

- Order of one build
- The script
- Settings and the frame rate
- Names and failed builds
- Variants of a finished cut

<!-- toc:end -->

Facts are for Resolve Studio 21.1.1.10 on Linux. "The sweep" is the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "The reel" is a real build of the author (a phone-footage reel, made live on 2026-10-18), cited as such. Trap ids point into `traps.md`.

## Order of one build

1. **Name.** Check that the timeline name is free (`timeline-duplicate-name-dialog`). An existing name opened a blocking "Unable to Create Timeline" dialog on `CreateTimelineFromClips` (the sweep, 2026-10-17); the ledger holds every call that creates a timeline to the same check, so `CreateEmptyTimeline` and `DuplicateTimeline` get it too (the dialog for those two was not provoked: UNTESTED). `session.assert_timelines_free([name])` raises first, and the reply states the name that was checked.
1. **Create.** `CreateEmptyTimeline`, and check the answer is not None.
1. **Format.** One key per call, in this order: `useCustomSettings`, resolution, frame rate (`timeline-settings-order`). Read `GetSettings()` back: the rate is set as `"30"` and comes back as `30.0`, which `same_setting` accepts.
1. **Current.** `AppendToTimeline` works on the current timeline. The sweep and the reel always made the timeline current before the first append.
1. **Tracks.** `AddTrack` for every track the plan needs, then count them (`timeline-append-missing-track-lands-on-v1`).
1. **Place.** Every range with `startFrame`, `endFrame` (last frame plus one), `recordFrame` (absolute) and `trackIndex` (`placement-and-frames.md`).
1. **Audit.** Read every item back and compare it with the plan. The answers of the setters prove nothing.
1. **Save.** `session.save()`, only after the audit passed.

## The script

`build_timeline.py` does the eight steps for a plan of three placements: two ranges on V1 with their sound on A1, and an overlay on V2. Run it in the order of `resolve-python`: `dvr-doctor status`, then `dvr-backup` as its own Bash call (the hook finds `CreateEmptyTimeline`, `AddTrack`, `AppendToTimeline` and `SetSettings` in the text and wants a fresh backup first, G7), then the script under `timeout`.

Checked offline on 2026-10-19: the module loads with only the plugin `src` on the path (the Resolve stub is imported for the type checker alone, hence `from __future__ import annotations`: without it the `def` lines raise NameError on Python 3.11.9), `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and the plugin's own guard scanner reports no finding and the write names `AddTrack`, `AppendToTimeline`, `CreateEmptyTimeline`, `SetSettings`. It was not run against Resolve.

```python
"""Builds one new timeline from a plan: format, tracks, clips at frames, then reads it all back."""

from __future__ import annotations  # the Resolve stub types exist only under TYPE_CHECKING

import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage, same_setting
from dvrkit.track_items import clip_at, clips_on, items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import (
        AppendClipInfo,
        Folder,
        MediaPool,
        MediaPoolItem,
        Timeline,
        TimelineSettings,
    )

PROJECT = ""  # the project the user named; a blank name stops the run
NAMES = RunNames(time.strftime("%m%d%H%M%S"))  # a new run name per run keeps timeline names new
# Order matters: custom settings first, then size and rate, all before the first clip.
FORMAT = (
    ("useCustomSettings", "1"),
    ("timelineResolutionWidth", "1920"),
    ("timelineResolutionHeight", "1080"),
    ("timelineFrameRate", "24"),
)
VIDEO_ONLY = 1  # mediaType of AppendToTimeline: 1 is video only, 2 is audio only


@dataclass(frozen=True)
class Placement:
    """One range of one pool clip, put at a frame counted from the timeline start."""

    clip: str  # name of the pool item
    first: int  # first source frame
    end: int  # one past the last source frame, because endFrame is exclusive
    rec: int  # timeline frame, counted from the timeline start
    track: int = 1  # the video track; picture and sound together always put the sound on A1
    media_type: int | None = None  # None appends picture and sound

    def __post_init__(self) -> None:
        if not self.clip.strip():
            raise ValueError("a placement needs the name of a pool clip")
        if not 0 <= self.first < self.end:
            raise ValueError(f"{self.clip}: source range {self.first}..{self.end} is not a range")
        if self.rec < 0 or self.track < 1:
            raise ValueError(f"{self.clip}: frame {self.rec} on track {self.track} is no position")

    @property
    def length(self) -> int:
        return self.end - self.first


# Names of pool items; replace them with the project's own clips.
PLAN = (
    Placement("interview.mov", first=0, end=48, rec=0),
    Placement("interview.mov", first=100, end=172, rec=48),
    Placement("overlay.mov", first=0, end=24, rec=24, track=2, media_type=VIDEO_ONLY),
)


def find_clip(pool: MediaPool, name: str) -> MediaPoolItem:
    """The one pool item with this name in any bin; two namesakes make the plan a coin toss."""
    found: list[MediaPoolItem] = []

    def walk(folder: Folder) -> None:
        found.extend(
            item
            for item in folder.GetClipList()
            if item.GetName() == name and item.GetClipProperty("Type") != "Timeline"
        )
        for child in folder.GetSubFolderList():
            walk(child)

    walk(pool.GetRootFolder())
    if len(found) != 1:
        raise ResolveError(f"{len(found)} pool items are named {name!r}; the plan needs exactly 1")
    return found[0]


def media_frames(clip: MediaPoolItem) -> int:
    """Frame count of a clip; a blank answer stops the run, since the range could not be checked."""
    frames = clip.GetClipProperty("Frames")
    if not isinstance(frames, str) or not frames.strip():
        raise ResolveError(f"{clip.GetName()!r} reports no frame count; ranges cannot be checked")
    return int(float(frames))


def create_timeline(session: ResolveSession, name: str) -> Timeline:
    session.assert_timelines_free([name])  # a repeated name opens a blocking dialog
    timeline = session.pool.CreateEmptyTimeline(name)
    require(timeline, f"create timeline {name!r}")
    return timeline


def set_format(session: ResolveSession, timeline: Timeline) -> None:
    for key, value in FORMAT:
        # A TypedDict takes no variable key, hence the cast; one key per call keeps the order.
        require(timeline.SetSettings(cast("TimelineSettings", {key: value})), f"set {key}")
    stored: Mapping[str, object] = timeline.GetSettings()
    wrong = [
        f"{key} reads {stored.get(key)!r}, wanted {value!r}"
        for key, value in FORMAT
        if not same_setting(stored.get(key), value)
    ]
    if wrong:
        raise ResolveError("timeline format did not take: " + "; ".join(wrong))
    session.activate(timeline)  # AppendToTimeline works on the current timeline


def add_tracks(timeline: Timeline, video: int, audio: int) -> None:
    """A new timeline has one video and one audio track; the rest are added, then counted."""
    for _ in range(video - 1):
        require(timeline.AddTrack("video"), "add a video track")
    for _ in range(audio - 1):
        require(timeline.AddTrack("audio", "stereo"), "add an audio track")
    counts = (timeline.GetTrackCount("video"), timeline.GetTrackCount("audio"))
    if counts != (video, audio):
        raise ResolveError(
            f"the timeline has {counts} video and audio tracks, wanted {(video, audio)}"
        )


def place(session: ResolveSession, timeline: Timeline, plan: Sequence[Placement]) -> None:
    origin = timeline.GetStartFrame()  # absolute: 86400 at 24 fps, 108000 at 30 fps
    for step in plan:
        clip = find_clip(session.pool, step.clip)
        if step.end > media_frames(clip):
            raise ResolveError(
                f"{step.clip} range {step.first}..{step.end} runs past the media end"
            )
        info: AppendClipInfo = {
            "mediaPoolItem": clip,
            "startFrame": step.first,
            "endFrame": step.end,
            "recordFrame": origin + step.rec,
            "trackIndex": step.track,
        }
        if step.media_type is not None:
            info["mediaType"] = step.media_type
        placed = session.pool.AppendToTimeline([info])
        # A reversed range answers [None], which is truthy.
        if not placed or placed[0] is None:
            raise ResolveError(f"{step.clip} was not placed at frame {step.rec} on V{step.track}")


def audit(timeline: Timeline, plan: Sequence[Placement]) -> list[str]:
    """Reads every placed item back and compares it with the plan; setter answers prove nothing."""
    problems: list[str] = []
    for step in plan:
        where = f"{step.clip} at frame {step.rec} on V{step.track}"
        try:
            item = clip_at(timeline, "video", step.track, step.rec)
        except ResolveError:
            problems.append(f"{where}: no item starts there")
            continue
        if item.GetDuration() != step.length:
            problems.append(f"{where}: lasts {item.GetDuration()} frames, plan {step.length}")
        if item.GetSourceStartFrame() != step.first:
            problems.append(f"{where}: source starts at {item.GetSourceStartFrame()}")
        if item.GetTrackTypeAndIndex() != ["video", step.track]:
            problems.append(f"{where}: sits on {item.GetTrackTypeAndIndex()}")
    for track, count in sorted(Counter(step.track for step in plan).items()):
        found = len(clips_on(timeline, "video", track))
        if found != count:
            problems.append(f"V{track} holds {found} clips, plan {count}")
    # The call returns only video items, so the sound is counted on the track itself.
    voiced = sum(1 for step in plan if step.media_type is None)
    if len(items_in_track(timeline, "audio", 1)) != voiced:
        problems.append(f"A1 does not hold the {voiced} sound items of the plan")
    return problems


def main() -> int:
    session = ResolveSession.connect(PROJECT)  # attaches; switching projects needs open_if_needed
    with dialog_watchdog(session.dialogs):  # ends the script with status 86 on a stuck dialog
        timeline = create_timeline(session, NAMES.timeline("cut"))
        try:
            set_format(session, timeline)
            add_tracks(timeline, video=2, audio=1)
            place(session, timeline, PLAN)
            problems = audit(timeline, PLAN)
            if problems:
                raise ResolveError("plan drift: " + "; ".join(problems))
        except ResolveError:
            # A script cannot delete, so the half-built timeline is renamed to free its name.
            RunStage(session, NAMES, ()).park(timeline)
            raise
        session.save()
    print(f"built {timeline.GetName()!r} with {len(PLAN)} placements")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ResolveError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What each part did live, on other scripts:

- `CreateEmptyTimeline`, `AddTrack`, `AppendToTimeline` with `startFrame`, `endFrame`, `recordFrame`, `trackIndex` and `mediaType`, `GetItemListInTrack`, `GetTrackTypeAndIndex`, `GetDuration` and `GetSourceStartFrame`: the reel (2026-10-18) and the sweep (2026-10-17).
- `SetSettings` with a one-key dict ran once, for `timelineResolutionWidth` with a clip present. With `useCustomSettings` or `timelineFrameRate` the dict form is UNTESTED. The deprecated `SetSetting(key, value)` ran for all four keys on every sweep timeline. If a dict call answers False, the ladder of `resolve-python` applies: `timeline.SetSetting(key, value)` in a sandbox project first, then stop and report.
- `RunStage.park` renamed failed builds to `... (failed HHMMSS)` in the reel's rehearsals.
- `find_clip` and the `Frames` property: `GetClipProperty("Frames")` answers a string such as `'150'`.
- The whole script, `main` included: not run.

## Settings and the frame rate

| What was tried                                                                                                                                        | Answer                                                                                 | Source               |
| ----------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | -------------------- |
| `SetSetting` of `useCustomSettings` "1", width "1080", height "1920" and rate "30" on a new empty timeline, in a project whose default rate read 24.0 | True each time (the sweep's helper raises on False); the timeline read 30.0 afterwards | every sweep timeline |
| width 720 and height 1280 with a clip on the timeline                                                                                                 | True, read back                                                                        | the sweep            |
| `timelineFrameRate` 24 with a clip on the timeline                                                                                                    | False, stays 30.0                                                                      | the sweep            |
| `timelineOutputResolutionWidth` 540 with a clip                                                                                                       | False                                                                                  | the sweep            |
| `timelineFrameRate` 30 on a timeline made by an import                                                                                                | False, stays 24.0                                                                      | the sweep            |
| project rate 30 in a sandbox project, which already held timelines                                                                                    | False, stays 24.0                                                                      | the sweep            |
| project rate 30 in a new empty project (no timeline yet), then a new timeline                                                                         | True; the new timeline inherits 30.0                                                   | the sweep            |
| project rate 24 once that project held a timeline                                                                                                     | False, stays 30.0                                                                      | the sweep            |
| one-key dict `SetSettings({"timelineResolutionWidth": "720"})` with a clip                                                                            | True, read back                                                                        | the sweep            |
| dict form with `useCustomSettings` or `timelineFrameRate`; dicts of several keys                                                                      | UNTESTED                                                                               |                      |

Rules that follow (`timeline-settings-order`, `timeline-frame-rate-fixed`):

- The format belongs to an empty timeline. Resolution still changed with a clip present, the rate and the output resolution did not.
- The project rate is chosen before the first timeline. A project that holds timelines refuses a new rate; the user starts a new project then.
- `GetSettings()` answers with the project's settings while `useCustomSettings` is `'0'` (docstring of the 21.1.1.10 stub), so the read-back is meaningful only after that key took.
- Drop frame is set by a rate string with `DF` (`"29.97 DF"`, docstring of the 21.1.1.10 stub). UNTESTED here; so are 23.976 and 29.97.

## Names and failed builds

- `RunNames(run)` gives the bin `dvr <run>` and the timeline `dvr <run> <role>`. A run is 1 to 12 lower-case letters or digits and is never reused, so one run is found and left alone as a whole.
- A script cannot delete. A half-built timeline is renamed with `RunStage.park(timeline)`, which frees the name. Removing it is the user's job: Media Pool, right-click the timeline, Delete.
- `CreateTimelineFromClips` conforms to the project rate and drops a pool item that appears twice (`timeline-create-from-clips-drops-repeats`). Repeated clips go in with `CreateEmptyTimeline` and `AppendToTimeline` with explicit ranges, and the item count is compared with the plan.
- Only the sandbox project is changed without the user naming another one. The name is compared by `session.project` on every access.

## Variants of a finished cut

`DuplicateTimeline(name)` carries the LUT, the CDL, volumes, fades and markers into the copy (`timeline-duplicate-carries-grade`). A variant of a finished cut (with and without music, a slowed clip, a dissolve) is a copy, and the copy is the one that is edited. The original stays as built, and a layout taken before and after proves it. `retime-and-transitions.md` holds `variant_cut.py`, which does exactly that.

The name of the copy is checked like any other (`timeline-duplicate-name-dialog`). Whether the copy becomes the current timeline is UNTESTED, so the script activates it.
