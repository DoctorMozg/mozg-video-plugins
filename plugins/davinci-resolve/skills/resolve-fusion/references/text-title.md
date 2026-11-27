# A Text+ title on a copy of the cut

<!-- toc:start -->

## Contents

- The script
- What it does, in order
- Running it
- Reading the result
- Direct insert
- Not covered

<!-- toc:end -->

Provenance: Resolve Studio 21.1.1.10, Linux. The Resolve calls of the script ran live in two films, both real builds of the author, cited as such: the phone-footage reel (built 2026-10-18) and a short film. Both make the copy, the empty carrier timeline, the marks, `InsertFusionTitleIntoTimeline('Text+')`, the element switches, the Text+ inputs, the Merge fade and the nesting with `AppendToTimeline`. The sandbox sweep of 2026-10-17 adds one run (a Text+ title inserted at the playhead, `SetInput` answering None, `StyledText` read back).

The script strings those calls together for one title and was not run on Resolve. Checked offline on 2026-10-19: it imports with only `<plugin>/src` on the path (the Resolve stub is loaded for the type checker alone, hence `from __future__ import annotations`), `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and 30 tests against the plugin's in-memory fakes pass (the tests are not shipped; each of four injected defects failed at least one of them). The plugin's guard scanner finds no rule violation and lists these write calls: `AddTrack`, `AppendToTimeline`, `ClearMarkInOut`, `CreateEmptyTimeline`, `DuplicateTimeline`, `InsertFusionTitleIntoTimeline`, `SetMarkInOut`. The guard engine denied the run command with G7 while the backup folder was empty and let it through with a fresh `.drp` in it.

## The script

Save as `add_title.py`. One title per run. Edit `PROJECT`, `SOURCE`, `RUN` and the `TitleSpec(...)` call in `main` first. `SOURCE` is the timeline to copy and stays untouched.

```python
"""A Text+ title on a copy of a timeline: carrier, nesting, read-back (dvr-backup first)."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from dvrkit import fusion
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.track_items import items_in_track

if TYPE_CHECKING:
    from DaVinciResolveScript import AppendClipInfo, Project, Timeline, TimelineItem, TrackType

logger = logging.getLogger("add_title")

PROJECT = "SandboxProject"  # the only project this run may change; another needs the user's word
SOURCE = "dvr r1019a cut"  # the timeline to copy; it stays untouched
RUN = "r1019a"  # 1 to 12 lower-case letters or digits; names the two new timelines

TITLE_KIND = "Text+"  # InsertTitleIntoTimeline answered None for it, so the Fusion call is used
TEMPLATE_TOOL = "Template"  # the text tool a Text+ title comp starts with
VIDEO_ONLY = 1  # mediaType of AppendToTimeline
SHADOW_OPACITY, SHADOW_BLUR, SHADOW_OFFSET_PX = 0.55, 4.0, (4.0, -7.0)
# Offset3 moves a shadow this many frame widths per unit of Size and of offset (reel's calibration).
SHADOW_PX_PER_WIDTH_SIZE = 1.05
KINDS: tuple[TrackType, ...] = ("video", "audio", "subtitle")

Layout = dict[tuple[str, int], list[tuple[object, ...]]]


@dataclass(frozen=True)
class TitleSpec:
    """Where the title sits and how it looks; frames count from the start of the copy."""

    text: str = "Hello"
    font: str = "Ubuntu"
    style: str = "Bold"
    start: int = 30
    length: int = 90
    track: int = 2  # V1 holds the cut
    size: float = 0.07  # Text+ Size: a first guess, corrected from the measured still
    center: tuple[float, float] = (0.5, 0.2)  # fractions of the frame, y counted from the bottom
    fill: tuple[float, float, float] = (1.0, 1.0, 1.0)  # 1.0 is white on davinciYRGB only
    fade: int = 8  # frames of fade in and out; 0 for none

    def __post_init__(self) -> None:
        if not (self.text.strip() and self.font.strip() and self.style.strip()):
            raise ValueError("text, font and style must not be empty")
        if self.start < 0 or self.length < 2 or self.track < 2:
            raise ValueError(
                "start must be 0 or more, length 2 or more, track 2 or more (V1 is the cut)"
            )
        if self.size <= 0 or not all(0.0 <= part <= 1.0 for part in self.center):
            raise ValueError("size must be positive and center two fractions of the frame")
        if min(self.fill) < 0 or self.fade < 0 or (self.fade and self.length <= 2 * self.fade + 1):
            raise ValueError(
                "fill must not be negative, and the fade must fit twice into the length"
            )


def comp_of(item: TimelineItem) -> fusion.FusionComp:
    comp = item.GetFusionCompByIndex(1)
    if comp is None:
        raise ResolveError(f"{item.GetName()!r} has no Fusion composition")
    # The scripting stub leaves Fusion's types empty, so dvrkit.fusion declares the calls used here.
    return cast("fusion.FusionComp", comp)


def frame_format(timeline: Timeline) -> tuple[int, int, float]:
    settings = timeline.GetSettings()
    try:
        width, height = settings["timelineResolutionWidth"], settings["timelineResolutionHeight"]
        return int(width), int(height), float(settings["timelineFrameRate"])
    except (KeyError, TypeError, ValueError) as error:
        raise ResolveError(
            f"the format of {timeline.GetName()!r} is unreadable: {error!r}"
        ) from error


def colour_science(project: Project) -> str:
    """Decides what a fill value means: display values on davinciYRGB, scene-linear when managed."""
    try:
        return project.GetSettings()["colorScienceMode"]
    except KeyError as error:
        raise ResolveError("the project settings hold no colorScienceMode") from error


def layout(timeline: Timeline) -> Layout:
    """Every item per kind and track, positions counted from the timeline start."""
    origin = timeline.GetStartFrame()
    return {
        (kind, track): [
            (item.GetType(), item.GetName(), item.GetStart() - origin, item.GetEnd() - origin)
            for item in items_in_track(timeline, kind, track)
        ]
        for kind in KINDS
        for track in range(1, timeline.GetTrackCount(kind) + 1)
    }


class TitleBuilder:
    """Copy, carrier, title, fade, nesting; `made` names what a failed run leaves in the project."""

    def __init__(self, session: ResolveSession, spec: TitleSpec, names: RunNames) -> None:
        self._session = session
        self._spec = spec
        self.copy_name = names.timeline("titled")
        self.carrier_name = names.timeline("title card")
        self.made: list[str] = []

    def build(self, source_name: str) -> list[str]:
        science = colour_science(self._session.project)
        self._session.assert_timelines_free([self.copy_name, self.carrier_name])
        copy = self._copy(self._session.require_timeline(source_name))
        carrier, title = self._carrier(copy)
        comp = comp_of(title)
        text, report = self._style(comp, frame_format(copy)[0])
        self._fade(comp, text)
        report.insert(0, f"colour science: {science}")
        report.append(self._nest(copy, carrier))
        return report

    def _copy(self, source: Timeline) -> Timeline:
        copy = source.DuplicateTimeline(self.copy_name)
        require(copy, f"duplicate {source.GetName()!r} as {self.copy_name!r}")
        self.made.append(self.copy_name)
        if layout(copy) != layout(source):
            raise ResolveError(f"{self.copy_name!r} does not hold the same items as its source")
        logger.info("copied %r as %r", source.GetName(), self.copy_name)
        return copy

    def _carrier(self, copy: Timeline) -> tuple[Timeline, TimelineItem]:
        spec, session = self._spec, self._session
        carrier = session.pool.CreateEmptyTimeline(self.carrier_name)
        require(carrier, f"create timeline {self.carrier_name!r}")
        self.made.append(self.carrier_name)
        if frame_format(carrier) != frame_format(copy):
            raise ResolveError(
                f"the carrier is {frame_format(carrier)}, the copy {frame_format(copy)}: "
                "give the carrier the format of the copy first (resolve-timeline, format step)"
            )
        session.activate(carrier)
        # A title inserted into an empty timeline takes its length from the marks.
        require(carrier.SetMarkInOut(0, spec.length - 1), "mark the length of the carrier")
        require(carrier.SetCurrentTimecode(carrier.GetStartTimecode()), "move the playhead")
        title = carrier.InsertFusionTitleIntoTimeline(TITLE_KIND)
        if not carrier.ClearMarkInOut():
            logger.warning("could not clear the marks of %r", self.carrier_name)
        require(title, f"insert a {TITLE_KIND} title into {self.carrier_name!r}")
        if title.GetDuration() != spec.length or title.GetStart() != carrier.GetStartFrame():
            raise ResolveError(
                f"the title is {title.GetDuration():g} frames from {title.GetStart():g}, "
                f"not {spec.length} from {carrier.GetStartFrame()}"
            )
        return carrier, title

    def _style(
        self, comp: fusion.FusionComp, frame_width: int
    ) -> tuple[fusion.FusionTool, list[str]]:
        spec = self._spec
        tool = fusion.prepare_tool(fusion.find_tool(comp, TEMPLATE_TOOL), "TextPlus", "TitleText")
        # Enabling an element makes its inputs appear, so all three are set before anything else.
        for index, on in enumerate((1, 0, 1), start=1):
            fusion.put(tool, f"Enabled{index}", on)
        shadow = [
            px / (SHADOW_PX_PER_WIDTH_SIZE * frame_width * spec.size) for px in SHADOW_OFFSET_PX
        ]
        red, green, blue = spec.fill
        inputs: dict[str, object] = {
            "StyledText": spec.text,
            "Font": spec.font,
            "Style": spec.style,
            "Size": spec.size,
            "Center": list(spec.center),
            "Red1": red,
            "Green1": green,
            "Blue1": blue,
            "ElementShape3": 0,
            "Red3": 0,
            "Green3": 0,
            "Blue3": 0,
            "Opacity3": SHADOW_OPACITY,
            "Offset3": shadow,
            "SoftnessX3": SHADOW_BLUR,
            "SoftnessY3": SHADOW_BLUR,
        }
        fusion.put_all(tool, inputs)
        return tool, [f"TitleText.{name} = {tool.GetInput(name)!r}" for name in inputs]

    def _fade(self, comp: fusion.FusionComp, text: fusion.FusionTool) -> None:
        fade, last = self._spec.fade, self._spec.length - 1
        if fade == 0:
            return
        base = fusion.add_tool(comp, "Background", "FadeBase")
        fusion.paint_background(base, (0.0, 0.0, 0.0), 0.0)
        merge = fusion.add_tool(comp, "Merge", "FadeMerge")
        fusion.connect(merge, "Background", base)
        fusion.connect(merge, "Foreground", text)
        fusion.connect(fusion.find_tool(comp, "MediaOut1"), "Input", merge)
        keys = [(0, 0.0), (fade, 1.0), (last - fade, 1.0), (last, 0.0)]
        fusion.animate(merge, "Blend", keys, within=(0.0, 1.0))

    def _ensure_track(self, copy: Timeline) -> None:
        for _ in range(self._spec.track):  # bounded; the count is read back on every pass
            if copy.GetTrackCount("video") >= self._spec.track:
                return
            copy.AddTrack("video")
        raise ResolveError(f"V{self._spec.track} is still missing after AddTrack")

    def _nest(self, copy: Timeline, carrier: Timeline) -> str:
        spec = self._spec
        self._session.activate(copy)
        first = copy.GetStartFrame() + spec.start
        if first + spec.length > copy.GetEndFrame():
            raise ResolveError(f"frames {spec.start} to {spec.start + spec.length} pass the end")
        self._ensure_track(copy)
        busy = [
            item.GetName()
            for item in items_in_track(copy, "video", spec.track)
            if item.GetStart() < first + spec.length
            and item.GetStart() + item.GetDuration() > first
        ]
        if busy:
            raise ResolveError(f"V{spec.track} is occupied in that range by {busy}: pick a track")
        before = layout(copy)
        media = carrier.GetMediaPoolItem()
        if media is None:
            raise ResolveError(f"{self.carrier_name!r} has no pool item to nest")
        info: AppendClipInfo = {
            "mediaPoolItem": media,
            "mediaType": VIDEO_ONLY,
            "trackIndex": spec.track,
            "recordFrame": first,
        }
        placed = self._session.pool.AppendToTimeline([info])
        if len(placed) != 1 or placed[0] is None:
            raise ResolveError(f"AppendToTimeline answered {placed!r} for the carrier")
        # The returned handle may be stale, so the item is found again on the track.
        items = items_in_track(copy, "video", spec.track)
        found = [item for item in items if item.GetName() == self.carrier_name]
        if len(found) != 1:
            raise ResolveError(
                f"V{spec.track} holds {len(found)} items named {self.carrier_name!r}"
            )
        got = (found[0].GetStart(), found[0].GetDuration(), found[0].GetTrackTypeAndIndex())
        if got != (first, spec.length, ["video", spec.track]):
            raise ResolveError(
                f"nested item reads {got}, wanted {(first, spec.length)} on V{spec.track}"
            )
        after = layout(copy)
        moved = [key for key, rows in before.items() if any(row not in after[key] for row in rows)]
        if moved:
            raise ResolveError(f"nesting changed the items on {moved}")
        return f"nested {self.carrier_name!r} on V{spec.track}: start {got[0]:g}, {got[1]:g} frames"


def main() -> int:
    spec = TitleSpec()  # change the fields here: text, font, start, length, track, size, fill
    names = RunNames(RUN)  # a bad spec or run name stops here, before Resolve is touched
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    builder = TitleBuilder(session, spec, names)
    with dialog_watchdog(session.dialogs):
        session.open_page("edit")
        try:
            report = builder.build(SOURCE)
        except ResolveError:
            print(f"new timelines left in the project: {builder.made or 'none'}", file=sys.stderr)
            raise
        session.save()
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        sys.exit(main())
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(2)
    except ResolveError as error:
        cause = f" (cause: {error.__cause__!r})" if error.__cause__ else ""
        print(f"failed: {error}{cause}", file=sys.stderr)
        sys.exit(1)
```

## What it does, in order

1. Reads `colorScienceMode` before any write, and refuses names for the two new timelines that already exist (timeline-duplicate-name-dialog).
1. `DuplicateTimeline` of `SOURCE` as `dvr <run> titled`, then compares the items of copy and source (type, name, start, end, per track). The copy carries the grade of the source (timeline-duplicate-carries-grade).
1. `CreateEmptyTimeline` as `dvr <run> title card`. Width, height and rate must equal the copy's, or the script stops; the carrier is then made current.
1. Marks frames `0` to `length - 1` of the carrier, moves the playhead to its start, inserts the title, clears the marks, and checks start and length. The marks set the length in an empty timeline.
1. Takes comp 1 of the title (the tool `Template` and `MediaOut1`), renames the tool `TitleText`, sets float depth, switches elements 1 and 3 on and 2 off, then writes text, font, style, size, centre, fill and a black shadow, reading each value back (fusion-setinput-returns-none).
1. Fade: a transparent `Background` named `FadeBase` and a `Merge` named `FadeMerge` take the text and feed `MediaOut1`. `Blend` is keyed 0, 1, 1, 0 and each key and each frame between is read back inside 0..1.
1. Activates the copy, refuses a title that passes its end, adds video tracks until `track` exists (the count is read back on every pass), and refuses a busy range of that track.
1. `AppendToTimeline` of the carrier's pool item with `mediaType` 1, `trackIndex` and `recordFrame`. The item is found again by the carrier's name, its start, duration and `['video', n]` are compared, and every other item is compared before and after (timeline-append-missing-track-lands-on-v1, timeline-append-overlap-trimmed).
1. Saves. A `ResolveError` during the build prints `new timelines left in the project: [...]` on stderr ('none' when nothing was made yet). Nothing is deleted.

## Running it

```bash
dvr-doctor status
dvr-backup --label fusion-title
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B add_title.py
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. `RUN` is 1 to 12 lower-case letters or digits and is never reused. The report reads `colour science: <mode>`, then `TitleText.<input> = <read-back>` per input, then `nested '<carrier>' on V<n>: start <absolute frame>, <n> frames`. Exit status 0 done, 1 with a `failed:` line, 2 for a bad `TitleSpec` or run name (raised before Resolve is contacted), 86 dialog watchdog, 124 timeout.

## Reading the result

- Colour: on `davinciYRGB` a fill is a display value, and 0.5 showed as half grey in the short film. On the reel's `davinciYRGBColorManagedv2` setup (DaVinci Intermediate timeline, Rec.709 Gamma 2.2 output with the DaVinci tone-mapping DRT) a fill is scene-linear: 1.0 showed as a diffuse white card at about 72 percent, so the reel set text white to 12. Another colour-managed setup is UNTESTED. The script prints `colour science: <mode>` first, and the median colour that `measure_overlay.py ink` prints (`references/prove-overlay.md`) settles a white fill.
- Size: `0.07` is a first guess. Ink width is linear in Size, so one measured pass gives the factor. A corrected pass is a new `RUN`; the first pair of timelines stays for the user to remove.
- Position: `Center` counts x from the left and y from the bottom, as fractions of the frame. A point reads back as a table `{1: 0.5, 2: 0.2}`.
- Fonts: the script does not check them. The short film used Ubuntu Bold, Lato Black and URW Bookman Demi. `fc-list "Ubuntu:style=Bold" family` printing nothing means the face is missing; what Text+ does then is UNTESTED.
- Defaults: an untouched Text+ title holds `Template = TextPlus` with the text `Custom Title`, Open Sans Semibold and Size 0.09 (the reel's grain comp, where the placeholder was never touched). The script writes every one of them.
- Frames: comp time starts at 0 on the item's first frame; the comp of an item appended for 60 frames read `COMPN_RenderStart` 0.0 and `COMPN_RenderEnd` 59.0. The nested item's start is absolute: a title at frame 10 of a timeline starting at 01:00:00:00 and 30 fps read 108010.
- Leftovers: the copy `dvr <run> titled`, the carrier `dvr <run> title card` and the carrier's pool item. The script never deletes; the user removes them (media pool, right-click, Delete).

## Direct insert

`InsertFusionTitleIntoTimeline('Text+')` on the open timeline put the title on V1 at the playhead (frame 10), 150 frames long, while a clip appended for 90 frames was on V1 from frame 0 (the same 150 frames in another run). The clip beneath was not read afterwards, so whether the insert split, shortened or overwrote it is UNTESTED. The carrier route above avoids the question: V1 of the copy is compared before and after.

## Not covered

- Several timed cards. The reel and the short film put one Text+ per card in one full-length carrier, each under a `Merge` over a transparent `Background`, with `animate(merge, "Blend", keys, within=(0, peak))`. This script writes one title.
- A cut whose format differs from the project default: the carrier is refused. Giving the carrier the cut's format first (`resolve-timeline`) and then running this script is UNTESTED.
- The `Text` title from `InsertTitleIntoTimeline` is a `generator` item whose Fusion comp count read 0, so it cannot be styled this way.
- Non-ASCII `StyledText` such as Cyrillic: both films used ASCII text, UNTESTED.
- Composite mode and opacity of the nested item (`SetProperties`) ran in both films and are not in this script. A sandbox run of 2026-10-17 read back Normal, Multiply and Screen and matched the pixels to gamma-space maths within 30 levels per channel.
- The comp time of an item that starts in the middle of its source: UNTESTED.
- A title with an outline (element 2) or a different shadow shape: the reel used `ElementShape3` 1, the short film 0; both ran.
