# Colour setup and colour management

<!-- toc:start -->

## Contents

- The setup script
- Running it
- Reading the result
- What decides the picture
- An HLG phone clip on an SDR timeline: the reel
- Changing the colour settings
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Stub" is `DaVinciResolveScript.pyi` of 21.1.1.10, read 2026-10-19; "stub only" marks a key or call that the stub declares and no run recorded. "Reel" and "short film" are two real builds of the author (a phone-footage reel and a short film), cited as such; what they say is not a sweep run.

## The setup script

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass, and the plugin's guard scanner finds nothing in the text, because the script names no write call. It ran against a throwaway fake of project, timeline and clips in 16 checks: managed and unmanaged settings, a timeline with its own settings, clips with and without colour tags, a node graph that answers `None`, a matching and a mismatching `KEY=VALUE`, a malformed pair, an unknown timeline, the free edition and another project open. It was not run against Resolve.

Save it in a scratch folder. `PROJECT` names the one project it may read; the sandbox is `SandboxProject`, and another project only when the user names it.

```python
"""Prints what decides the picture before a grade is made; changes nothing."""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession
from dvrkit.stage import same_setting
from dvrkit.track_items import clips_on

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

PROJECT = "SandboxProject"  # the project to read; nothing in it is changed
SETTING_KEYS = (
    "colorScienceMode",
    "isAutoColorManage",
    "rcmPresetMode",
    "separateColorSpaceAndGamma",
    "colorSpaceInput",
    "colorSpaceTimeline",
    "colorSpaceOutput",
    "inputDRT",
    "outputDRT",
    "colorSpaceOutputToneMapping",
    "useInverseDRT",
    "timelineWorkingLuminanceMode",
    "nodeStackLayers",
    "videoDataLevels",
)
CLIP_KEYS = (
    "Input Color Space",
    "Input Gamma",
    "Input LUT",
    "IDT",
    "Data Level",
    "Bit Depth",
    "Video Codec",
    "FPS",
)
USAGE = "usage: check_colour_setup.py TIMELINE [KEY=VALUE ...]  (KEY=VALUE must hold, else exit 1)"


def science_note(settings: Mapping[str, object]) -> str:
    mode = str(settings.get("colorScienceMode"))
    if mode == "davinciYRGB":
        return "unmanaged: the project applies no input or output transform to the source values"
    if str(settings.get("isAutoColorManage")) == "1":
        return f"{mode} with automatic colour management (UNTESTED)"
    if mode.startswith("davinciYRGBColorManaged"):
        return "colour managed: the input, timeline and output spaces and the DRT decide"
    return f"{mode}: never run here (UNTESTED)"


def effective_settings(
    session: ResolveSession, timeline: Timeline
) -> tuple[dict[str, object], bool]:
    """The timeline's own keys replace the project's only while useCustomSettings is '1'."""
    project: Mapping[str, object] = session.project.GetSettings()
    own: Mapping[str, object] = timeline.GetSettings()
    custom = str(own.get("useCustomSettings")) == "1"
    return ({**project, **own} if custom else dict(project)), custom


def clip_line(index: int, item: TimelineItem, origin: int, page: str) -> str:
    pool_item = item.GetMediaPoolItem()
    tags = "no media pool item"
    if pool_item is not None:
        tags = ", ".join(f"{key} {pool_item.GetClipProperty(key)!r}" for key in CLIP_KEYS)
    head = f"clip {index} {item.GetName()!r} at {int(item.GetStart()) - origin}: {tags}"
    graph = item.GetNodeGraph()
    if graph is None:
        return f"{head}; GetNodeGraph answered None on the {page!r} page (UNTESTED: Color needed?)"
    nodes = graph.GetNumNodes()
    group = item.GetColorGroup()
    return (
        f"{head}; {nodes} node(s), LUT {graph.GetLUT(1) if nodes else ''!r}, "
        f"version {item.GetCurrentVersion().get('versionName')!r} of "
        f"{item.GetVersionNameList(0)}, group {group.GetName() if group else None!r}"
    )


def parse_expected(pairs: Sequence[str]) -> dict[str, str]:
    expected: dict[str, str] = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        if not key or not value:
            raise ValueError(f"{pair!r} is not KEY=VALUE")
        expected[key] = value
    return expected


def report(
    session: ResolveSession, name: str, expected: Mapping[str, str]
) -> tuple[list[str], list[str]]:
    timeline = session.require_timeline(name)
    settings, custom = effective_settings(session, timeline)
    lines = [
        f"project {session.project_name!r}, timeline {name!r}, own timeline settings: {custom}, "
        f"page {session.resolve.GetCurrentPage()!r}",
        f"verdict: {science_note(settings)}",
        *(f"{key} = {settings.get(key)!r}" for key in SETTING_KEYS),
    ]
    problems = [
        f"{key} is {settings.get(key)!r}, expected {wanted!r}"
        for key, wanted in expected.items()
        if not same_setting(settings.get(key), wanted)
    ]
    page = session.resolve.GetCurrentPage()
    for index, item in enumerate(clips_on(timeline, "video", 1), start=1):
        lines.append(clip_line(index, item, timeline.GetStartFrame(), page))
    return lines, problems


def main(argv: Sequence[str]) -> int:
    if not argv:
        print(USAGE, file=sys.stderr)
        return 2
    name, *pairs = argv
    expected = parse_expected(pairs)
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        lines, problems = report(session, name, expected)
    print("\n".join(lines))
    if problems:
        raise ResolveError("; ".join(problems))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. Connects to `PROJECT` and refuses the free edition.
1. Reads the project settings and the timeline settings. The timeline's own keys replace the project's only while `useCustomSettings` is `'1'` (stub docstring of `Timeline.GetSettings`; the sweep recorded a timeline with `'1'` and its own frame rate 30.0 beside the project's 24.0).
1. Prints the header: project, timeline, whether the timeline has settings of its own, and the page Resolve shows.
1. Prints a `verdict:` line: unmanaged, colour managed, automatic colour management (UNTESTED) or another mode (never run).
1. Prints the 14 colour settings, `None` for a key the settings lack.
1. Prints one line per clip on V1: the eight colour tags of its media pool item, the node count, the LUT on node 1, the current local version with the version list, and the colour group. A `GetNodeGraph` answer of `None` is noted and does not stop the run.
1. Compares every `KEY=VALUE` argument with the effective setting after everything is printed; numbers compare as numbers. A difference ends with a `failed:` line and status 1.

## Running it

```bash
dvr-doctor status
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B check_colour_setup.py grade "colorScienceMode=davinciYRGBColorManagedv2" "colorSpaceTimeline=DaVinci WG/Intermediate"
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. `grade` is the timeline name; each `KEY=VALUE` is a setting the grade assumes, and one argument per key keeps a space in a value inside its quotes. The script changes nothing, so it needs no backup. Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout.

The timeline should be the open one. Whether `GetNodeGraph` answers for a timeline that is not open was not measured: a clip line that ends `GetNodeGraph answered None` means open the timeline and run again.

## Reading the result

Shape of the output (offline fake, so the values are invented): the header, the verdict, 14 lines `key = value`, then

```text
clip 1 'c1' at 0: Input Color Space 'Rec.2100 HLG', Input Gamma '', Input LUT '', IDT '', Data Level 'Auto', Bit Depth '10', Video Codec 'H.265 Main 10 L4.0', FPS '29.97'; 1 node(s), LUT '', version 'Version 1' of ['Version 1'], group None
```

| Key                                                                                         | Recorded                                                                                                                                 | Reads as                                                                                                                                                                                                                                  |
| ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `colorScienceMode`                                                                          | `davinciYRGB` in the inventory run, in the sandbox and in a fresh project (both in another run); `davinciYRGBColorManagedv2` in the reel | `davinciYRGB`: a project without colour management (the short film's comment in its project setup). The managed value: the spaces and the DRT below decide. The stub also lists `davinciYRGBColorManaged`, `acescc`, `acescct`: never run |
| `isAutoColorManage`                                                                         | `'0'` (inventory run, reel)                                                                                                              | `'1'` is automatic colour management: never run                                                                                                                                                                                           |
| `rcmPresetMode`                                                                             | `'Custom'`                                                                                                                               | Stub: `'SDR'` or `'HDR'` while `isAutoColorManage` is `'1'`, else e.g. `'SDR Rec.709'` or `'Custom'`                                                                                                                                      |
| `colorSpaceInput`                                                                           | `'Rec.709 Gamma 2.4'`; `'Rec.2100 HLG'` (reel)                                                                                           | The project's default input space. A project key only: `Timeline.GetSettings()` had no such key                                                                                                                                           |
| `colorSpaceTimeline`                                                                        | `'Rec.709 (Scene)'`; `'DaVinci WG/Intermediate'` (reel)                                                                                  | The space the grade works in                                                                                                                                                                                                              |
| `colorSpaceOutput`                                                                          | `'Rec.709 (Scene)'`; `'Rec.709 Gamma 2.2'` (reel)                                                                                        | The space the picture is shown and rendered in                                                                                                                                                                                            |
| `inputDRT`, `outputDRT`, `colorSpaceOutputToneMapping`                                      | all `'None'`; `outputDRT` `'DaVinci'` (reel)                                                                                             | Tone mapping. The stub gives all three the values `None`, `Simple`, `Luminance Mapping`, `DaVinci`, `Saturation Preserving`, `RED IPP2`; how they relate was not measured                                                                 |
| `separateColorSpaceAndGamma`, `useInverseDRT`                                               | `'0'`, `'0'`                                                                                                                             | Never changed                                                                                                                                                                                                                             |
| `timelineWorkingLuminanceMode`, `videoDataLevels`                                           | `'HDR 1000'`, `'Video'`                                                                                                                  | Never changed                                                                                                                                                                                                                             |
| `nodeStackLayers`                                                                           | `'1'`                                                                                                                                    | The highest `layerIdx` of `GetNodeGraph(layerIdx)` (stub); only layer 1 was used                                                                                                                                                          |
| `Video Codec`, `FPS` of a clip                                                              | `'H.265 Main 10 L4.0'` and 29.97 for the HLG phone clip (measured 2026-10-17; `media-pool-vfr-phone-clip-rate`)                          | What Resolve decoded; take rate and frame count from here, not from `ffprobe`                                                                                                                                                             |
| `Input Color Space`, `Input Gamma`, `Input LUT`, `IDT`, `Data Level`, `Bit Depth` of a clip | Stub only: declared as media pool keys, no run recorded a value for a video clip                                                         | The per-clip input tags. Print them, never rely on them                                                                                                                                                                                   |
| node count, tools                                                                           | 1 node with the tools `Primary Balance`, `Saturation, Hue & Lum Mix` after a CDL; a node with a LUT adds `LUT: <name>`                   | `GetToolsInNode(i)` shows what a node holds                                                                                                                                                                                               |

The inventory run does not record which project it read; the sandbox read `davinciYRGB` again in another run.

## What decides the picture

Three layers, in the order of their reach:

1. **Project colour science and spaces**: `colorScienceMode`, `colorSpaceInput`, `colorSpaceTimeline`, `colorSpaceOutput` and the DRT. They apply to every clip. A timeline with `useCustomSettings` `'1'` carries its own copy of the timeline and output keys.
1. **Clip input tags**: `Input Color Space` and the other media pool keys. Stub only.
1. **The node grade**: the LUT and the CDL on node 1 of the clip's graph, working in the timeline space. The reel's graph ran the CDL, then the LUT, then the output transform.

What is measured:

- In the sandbox, which read `davinciYRGB` before and after, a CDL slope of `1.3 1.0 0.7` took the mean RGB of the HLG phone clip's frame from (109.9, 103.5, 89.7) to (142.8, 103.5, 62.7): the ratios 1.30, 1.00 and 0.70 of the values the still holds. The source was the phone file with its video stream copied and its sound turned to PCM. No managed frame of this clip was measured in the sweep.
- A grade is data in a space. A `.cube` file names no space. `dvr-make-look` writes cubes for DaVinci Wide Gamut / Intermediate; the reel's cube was one, made for its managed timeline; the short film's 33-point cube was display-referred, made for its unmanaged project (`davinciYRGB`). `SetLUT` takes a name and the file carries no space tag, so no call can check the match; what the other kind of project makes of the same file was not measured (UNTESTED), and only the picture can show it. Put the space into the file name.
- Exposure by offset belongs to DaVinci Intermediate: an offset on all three channels is one stop at 0.07329248 (`dvrkit.make_look.DI_C`). The same offset on an unmanaged display-referred timeline is a lift, not exposure; its effect was not measured, so `apply_grade.py` refuses `--stops` there.

## An HLG phone clip on an SDR timeline: the reel

Source: the phone clip of the reel, HEVC 10-bit HLG, 1080x1920, about 30 fps variable. Resolve reads it as 29.97 fps and 2184 frames (`media-pool-vfr-phone-clip-rate`). The reel's project settings, which `stage.EXPECTED_SETTINGS` checks before every stage and which refuse a project that differs:

| Key                  | Value                       |
| -------------------- | --------------------------- |
| `colorScienceMode`   | `davinciYRGBColorManagedv2` |
| `colorSpaceInput`    | `Rec.2100 HLG`              |
| `colorSpaceTimeline` | `DaVinci WG/Intermediate`   |
| `colorSpaceOutput`   | `Rec.709 Gamma 2.2`         |
| `outputDRT`          | `DaVinci`                   |

Without the DRT about 19 percent of the pixels clip (how that was counted is not recorded). The `clipped` number of `measure_stills.py stats` (the share of pixels with a channel at 250 or more) is the same alarm on a still: a clipped share in the double digits on an ungraded HLG frame is the reel's alarm again, so the settings are read before any grade (the sweep measured no such frame).

The settings were written by an earlier Lua-bridge stage of the reel (dated 2026-10-15, before Studio came on 2026-10-17), in this order, after the size and the frame rate: `colorScienceMode`, `isAutoColorManage` `'0'`, `colorSpaceInput`, `colorSpaceTimeline`, `colorSpaceOutput`, `outputDRT`. The comment in that stage: the colour science has to be switched on before its spaces can be chosen. The reel's Studio stages only read them back.

On top of that project the reel put one 65-point look cube on every clip and a small exposure offset per clip through `SetCDL`. Its look check on the final stills used luma 40 to 150, clipped at most 0.5 percent and a shadow cast of at most 5 levels, and the real run read luma 66 to 112, clipping 0 to 0.06 percent and a shadow cast of 0.6 to 3.6.

A library alternative for an unmanaged project exists on this install (listing of 2026-10-19): `HDR Hybrid Log-Gamma/HLG to Gamma 2.4.cube` and its siblings for gamma 1.0, 2.2 and 2.6. They were never applied. UNTESTED; if tried, measure the result with `measure_stills.py` and keep the project's settings as they are.

## Changing the colour settings

The rule of this skill: read the settings, compare them with what the look assumes, and stop on a difference. Never switch `colorScienceMode` or a colour space on a project that holds grades: the grades would be read in the new space and the cube on node 1 was made for the old one (reasoning; no run changed the colour science of a graded project, UNTESTED). The user changes them in Project Settings, Color Management. The reel and the short film do the same; both refuse a project whose settings differ.

If the user asks for a script that sets them in the sandbox:

- Setting colour keys from Python on Studio was never run (UNTESTED). In an earlier Lua-bridge measurement (2026-10-15) they were set on the free edition, in the order above.
- `SetSettings` applies keys one by one and leaves the earlier ones in place when a later one fails (vendor README; `python-setsettings-partial-apply`, UNTESTED). Read every key back with `GetSettings()` and compare with `same_setting`, which the script above uses.
- On a timeline the single-key `SetSetting` (width 720, read back) and the dict `SetSettings` (read back 720) both took effect, while `SetSetting` of the frame rate answered False (`python-settings-call-forms`). The dict form on the project was never run in the sweep.
- A setter's `True` proves nothing here either (`python-setter-return-values-lie`).
- A project settings preset saved, exported (2,375 bytes) and re-applied the frame rate in the sweep (`SaveCurrentProjectSettingsAsNewPreset`, `ExportProjectSettingsPreset`, `SetProjectSettingsPreset`). Whether a preset carries the colour keys was not read back (UNTESTED).

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- Automatic colour management (`isAutoColorManage` `'1'`, `rcmPresetMode` `'SDR'` or `'HDR'`), the ACES modes with `acesVersion`, HDR output and the `hdrDolby*` keys, `useColorSpaceAwareGradingTools`, `colorUseLegacyLogGrades`.
- Reading or writing a clip's `Input Color Space` and the other input tags, and the values they hold for a video clip.
- Whether `GetNodeGraph` answers for a timeline that is not open.
- Any change of a colour key from Python on Studio.

Hand-offs: placing and cutting the clips before the grade is `resolve-timeline`; proving the delivered file (colour tags, a decoded frame) is `resolve-verify`; the render settings are `resolve-render`, the colour tags of the platform file `resolve-deliver`.
