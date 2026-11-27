# Colour groups and what no call can do

<!-- toc:start -->

## Contents

- Colour groups
- The group script
- Running it
- What no call does
- When the user has to click
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Stub" is `DaVinciResolveScript.pyi` of 21.1.1.10, read 2026-10-19; "stub only" marks a call that the stub declares and no run recorded. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1.

## Colour groups

A group is an object of the project: `Project.AddColorGroup(name)` makes one, `Project.GetColorGroupsList()` lists them, and a clip joins with `item.AssignToColorGroup(group)` and reads its group with `item.GetColorGroup()`. A group has a pre-clip and a post-clip node graph, `GetPreClipNodeGraph()` and `GetPostClipNodeGraph()`: the grade its clips share before and after their own nodes (stub: "a group of clips sharing a pre-clip and a post-clip grade").

| Call                                               | Recorded                                                                                                                                  |
| -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `GetColorGroupsList()` in an untouched project     | `[]`; `GetColorGroup()` of a clip: None                                                                                                   |
| `AddColorGroup(name)`, `AssignToColorGroup(group)` | An object, then True; the clip reads the name back                                                                                        |
| `group.GetClipsInTimeline()`                       | One clip after one assignment                                                                                                             |
| `GetPreClipNodeGraph()`, `GetPostClipNodeGraph()`  | The pre-clip graph of a new group had one node; its post-clip graph was a graph with one node                                             |
| `item.RemoveFromColorGroup()`                      | True; the group stayed in the project: the list of a later run still held the group of the earlier run                                    |
| `Project.DeleteColorGroup(group)`                  | True, the group was gone from the list and the clip read no group. A `Delete*` call: the guard denies it (G1), so the user deletes groups |

So a group made by a script stays until the user deletes it in Resolve. Nothing measured says what a group does to the picture: the groups of the sweep held one empty node each. A clip that joins a group with a grade the user built changes its look at once (UNTESTED), so the stills are taken again after a group is assigned.

## The group script

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass. The plugin's guard scanner reports the write calls `AddColorGroup` and `AssignToColorGroup`, so every run needs a fresh backup, `show` included, because the text of the script is what the guard reads; the real `GuardEngine` denied the run command with G7 while no backup existed and let it pass once a fresh `.drp` did. The script ran against a throwaway fake of project, timeline, clips and groups in 29 checks: `show` on a timeline without groups, `assign` to all clips and to a subset, a clip that is already in a group, a group name that exists, a bad name and bad clip lists, `AddColorGroup` refused, `AssignToColorGroup` answering False on clip 2 and answering True without storing, the free edition, an unknown timeline and another project open. Two mutants of the script, one without the read-back and one without the check for grouped clips, were caught by the cases built for them. It was not run against Resolve. The calls ran in the sweep (above); the combination, and the Color page for the assignment, did not: one run made its group calls on the Color page and another opened no page of its own. `PROJECT` names the one project it may change; the sandbox is `SandboxProject`, and another project only when the user names it.

```python
"""Shows the colour groups of a timeline's V1 clips, or puts ungrouped clips into a new group."""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import clips_on

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

PROJECT = "SandboxProject"  # the only project this run may change
USAGE = """usage:
  group_clips.py TIMELINE show
  group_clips.py TIMELINE assign GROUP CLIPS   (CLIPS: all, or numbers on V1 such as 1,3)"""
ARGUMENT_COUNT = {"show": 2, "assign": 4}  # arguments after the script name, per command
COLOUR_PAGE = "color"  # a sweep run made its group calls on this page
GROUP_NAME = re.compile(r"[A-Za-z0-9 _.-]{1,40}")


def pick_clips(count: int, spec: str) -> list[int]:
    """Zero-based positions on V1 from 'all' or '1,3'."""
    if spec == "all":
        return list(range(count))
    try:
        numbers = [int(part) for part in spec.split(",")]
    except ValueError as error:
        raise ValueError(f"clips are 'all' or numbers such as 1,3, got {spec!r}") from error
    if len(set(numbers)) != len(numbers) or not all(1 <= number <= count for number in numbers):
        raise ValueError(f"clip numbers run from 1 to {count} and are listed once, got {spec!r}")
    return [number - 1 for number in numbers]


def group_of(item: TimelineItem) -> str | None:
    group = item.GetColorGroup()
    return None if group is None else str(group.GetName())


def describe(session: ResolveSession, timeline: Timeline) -> str:
    lines = [
        f"clip {number} {item.GetName()!r}: group {group_of(item)!r}"
        for number, item in enumerate(clips_on(timeline, "video", 1), start=1)
    ]
    for group in session.project.GetColorGroupsList() or []:
        here = len(group.GetClipsInTimeline() or [])
        pre, post = group.GetPreClipNodeGraph(), group.GetPostClipNodeGraph()
        lines.append(
            f"group {group.GetName()!r}: {here} clips here, "
            f"{pre.GetNumNodes()} pre-clip nodes, {post.GetNumNodes()} post-clip nodes"
        )
    return "\n".join(lines)


def assign(session: ResolveSession, timeline: Timeline, name: str, spec: str) -> None:
    if not GROUP_NAME.fullmatch(name):
        raise ValueError(f"a group name is 1-40 letters, digits, spaces, . - _: {name!r}")
    clips = clips_on(timeline, "video", 1)
    chosen = pick_clips(len(clips), spec)
    taken = [f"clip {i + 1} is in {group_of(clips[i])!r}" for i in chosen if group_of(clips[i])]
    if taken:
        raise ResolveError(f"{'; '.join(taken)}: a clip is never moved out of a group")
    if name in [str(group.GetName()) for group in session.project.GetColorGroupsList() or []]:
        raise ResolveError(f"the group {name!r} exists: a script only makes new groups")
    group = session.project.AddColorGroup(name)
    if group is None:
        raise ResolveError(f"Resolve refused to add the group {name!r}")
    done: list[int] = []
    for position in chosen:
        item = clips[position]
        try:
            require(item.AssignToColorGroup(group), "assign the clip to the group")
            if group_of(item) != name:
                raise ResolveError(f"the clip reads back the group {group_of(item)!r}")
        except ResolveError as error:
            raise ResolveError(
                f"clip {position + 1}: {error}; the group {name!r} exists, clips in it: {done}"
            ) from error
        done.append(position + 1)
    session.save()


def main(argv: Sequence[str]) -> int:
    if len(argv) < 2 or ARGUMENT_COUNT.get(argv[1]) != len(argv):
        print(USAGE, file=sys.stderr)
        return 2
    name, command, *rest = argv
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        timeline = session.require_timeline(name)
        session.activate(timeline)
        if command == "assign":
            original_page = session.resolve.GetCurrentPage()
            session.open_page(COLOUR_PAGE)
            try:
                assign(session, timeline, rest[0], rest[1])
            finally:
                session.open_page(original_page)
        print(describe(session, timeline))
    if command == "assign":
        print("the group stays in the project: the user deletes it in Resolve (Delete* is denied)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. `show` prints one line per clip on V1 with the group it reads, then one line per group of the project: the clips of the open timeline in it and the node counts of its pre-clip and post-clip graphs.
1. `assign GROUP CLIPS` checks the name (1 to 40 letters, digits, spaces, `. - _`) and the clip list (`all`, or numbers on V1 such as `1,3`), refuses a clip that is already in a group and a group name that exists (a script only makes new groups; a clip is never moved out of the user's group), and opens the Color page.
1. It runs `AddColorGroup`, then per clip `AssignToColorGroup` and a read-back of the group name, saves the project, puts the original page back and prints the same listing as `show`, followed by a note that the group stays in the project.
1. A failure after the group was made names the clips already in it; the group stays.

## Running it

Each line is its own Bash call. The backup comes first even for `show`, because the text of the script names write calls (G7).

```bash
dvr-doctor status
dvr-backup --label groups
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B group_clips.py grade show
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B group_clips.py grade assign "look A" 1,3
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1; `grade` is the timeline name. Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout.

## What no call does

Every row is a limit of the API on 21.1.1.10. For each the fallback is the same: the user does it in the Color page (next section).

| Wanted                                                                                                 | What the API does                                                                                                                                                                                                                                                                               | Id and status                                                   |
| ------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| Add, delete or wire nodes; windows, masks, qualifiers, curves, trackers; ResolveFX or OpenFX on a clip | No call. A graph answers `GetNumNodes`, `GetNodeLabel`, `GetToolsInNode`, `SetLUT`, `SetNodeEnabled` and the cache modes, and nothing builds a node. The stub has no call for relight, depth map, face refinement, auto colour, colour match or the colour warper either (search of 2026-10-19) | `colour-no-node-building`, UI-ONLY                              |
| Magic Mask                                                                                             | `CreateMagicMask('F')`, `('B')`, `('BI')` and `RegenerateMagicMask` answered False on the Color page in one run; `('X')` joined them in two other runs, which did not record the page                                                                                                           | `colour-magic-mask-false`, QUIRK                                |
| Dolby Vision analysis                                                                                  | `Timeline.AnalyzeDolbyVision([item], DLB_BLEND_SHOTS)` answered False on a sandbox timeline; the cause was not isolated                                                                                                                                                                         | Not in the ledger; measured twice                               |
| The output caches of an item                                                                           | `item.SetColorOutputCache` (True and False) and `item.SetFusionOutputCache` (eight spellings) answered False with `perfRenderCacheMode` at `none` and at `user`. `graph.SetNodeCacheMode(i, mode)` took -1 auto, 0 off, 1 on and read back exactly                                              | `colour-output-cache-setters-dead`, QUIRK                       |
| ARRI and node colour housekeeping                                                                      | `graph.ApplyArriCdlLut()` and `item.ResetAllNodeColors()` answered True on a clip that is not ARRI; the effect was not measured, and the stub only says the second resets the node colour of all nodes in the active version                                                                    | Effect UNTESTED                                                 |
| A grade through the timeline's own graph                                                               | `Timeline.GetNodeGraph()` reads 0 nodes on the Edit and Color pages; `ApplyGradeFromDRX` on it answers True and grades nothing in a render, while the same DRX on a clip's graph does (2026-11-05). A timeline graph a person has graded once was not tried                                     | `colour-timeline-graph-drx-does-nothing`, WORKAROUND            |
| One grain over the whole timeline                                                                      | No call adds ResolveFX Film Grain to a clip or to the timeline, and a DRX on the timeline's graph does nothing. A grain-only DRX on each clip's graph is the scripted route; no grain DRX has been made, since a person adds the grain once (`continuity-at-cuts.md`, 'The grain pass')         | `colour-no-node-building`, UI-ONLY; per-clip DRX route UNTESTED |
| Reading a node graph right after switching to the Color page                                           | `GetNodeGraph` is reported to answer None right after `OpenPage('color')`, with crashes (third-party report). The timeline's graph answered a graph there, not None, with no crash (2026-11-05); a clip's graph at that moment was not tried                                                    | `colour-getnodegraph-none-after-openpage`, UNTESTED             |

Studio's AI colour tools have no call in the stub: treat each as UI-ONLY, none was probed. `TimelineItem.Stabilize()` answered True; its effect was not part of the colour measurements.

## When the user has to click

A grade that needs one of the rows above is the user's to make. The order that keeps the script's work and the user's apart:

1. Script the base grade first: a CDL, a cube or a DRX into a new version (`apply-grade.md`), then the stills and their measurement (`measure-stills.md`).
1. Tell the user exactly what is left: the clips, the node or tool to add and the value to aim at, in the Color page (node graph, right-click, Add Node; the tool in the panel). Nothing is guessed from the picture.
1. Wait. Do not script the same clips again afterwards: `apply_grade.py` refuses a clip with more than one node ("a script cannot build or edit a node tree, so the user grades this clip"), and a clip with one node that the user changed is no longer what the CDL read-back assumes (UNTESTED).
1. After the user is done, read the result: `check_colour_setup.py` prints the node count and tools of every clip, and new stills are compared with the old ones.

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- Grading through a group: `SetLUT` or a DRX on the group's pre-clip or post-clip graph, a group with nodes the user built, `ColorGroup.SetName`.
- `AssignToColorGroup` for a clip that is already in another group (the script never tries it).
- Clips above V1 in a group, and groups across timelines (`GetClipsInTimeline(timeline)` with an argument).
- The cache modes' effect on playback or on a render.

Hand-offs: placing the clips is `resolve-timeline`; the proof of the finished picture is `resolve-verify`.
