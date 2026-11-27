# The apply script

<!-- toc:start -->

## Contents

- How it was checked
- The script

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Reel" and "short film" are two real builds of the author (a phone-footage reel and a short film), cited as such.

## How it was checked

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass. The plugin's guard scanner reports the write calls `AddVersion`, `ApplyGradeFromDRX`, `SetCDL` and `SetLUT`; the real `GuardEngine` denied the run command with G7 while no backup existed and let it pass once a non-empty `.drp` younger than 30 minutes did. The script ran against a throwaway fake of project, timeline, clips, versions and graphs in 113 checks: a CDL on all clips and on a subset, a cube by absolute path and by library name (`.cube` and `.dctl`), a LUT with a CDL, a DRX, `--stops` in and out of DaVinci Intermediate, and every refusal in the table below. Fakes that answered `True` and stored nothing for `SetCDL` or `SetLUT`, that leaked the grade onto other clips, or that kept answering `None` for the node graph all made the read-back fail. It was not run against Resolve. The calls ran live in the sweep: `AddVersion`, `SetCDL`, `RefreshLUTList`, `SetLUT`, `GetLUT`, `LoadVersionByName` and `ApplyGradeFromDRX`. The reel and the short film ran the EDL read-back and the LUT library live; `dvrkit.cdl_edl` and `dvrkit.lut_library` are their ports, tested against fakes only. The combination here, one new version per clip with a read-back after all of them, never ran against Resolve. Grading every video track, not V1 alone, ran against the plugin's fake only (`tests/test_apply_grade_script.py`: V1, V2 and V3 clips, one picked by label, a LUT that did not take on V2); `GetNodeGraph`, `AddVersion` and `SetLUT` on a clip above V1 were never called in Resolve (UNTESTED). The EDL carries V1 only and `SetCDL` has no getter, so a CDL is read back on V1 clips alone; a clip on V2 or above is read back by its version name and node 1's LUT.

## The script

Save it as `apply_grade.py` in a scratch folder; running it, its report and its failures are `apply-grade.md`.

```python
"""Grades chosen clips with a CDL and a LUT, or with a DRX file, each into a new colour version."""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.cdl_edl import Cdl, CdlReader, Rgb
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.lut_library import LutLibrary
from dvrkit.make_look import DI_C
from dvrkit.session import ResolveSession
from dvrkit.track_items import clips_on

if TYPE_CHECKING:
    from DaVinciResolveScript import Graph, Timeline, TimelineItem

PROJECT = "SandboxProject"  # the only project this run may change
LUT_ROOT = Path("/opt/resolve/LUT")
LUT_FOLDER = "claude_looks"  # SetLUT only sees files under LUT_ROOT, so a cube is copied here
LIBRARY_SUFFIXES = (".cube", ".dctl")
LOCAL_VERSION = 0  # AddVersion type: 0 local, 1 remote
GRADE_MODE = 0  # ApplyGradeFromDRX: 0 no keyframes, the only mode that ran in the sweep
COLOUR_PAGE = "color"  # one run made its colour calls here; the other colour runs recorded none
READ_PAGE = "edit"  # the EDL is read here: the runs started here, the export page is unrecorded
SETTLE_S = 1.0
GRAPH_POLLS = 6
DI_SPACE = "DaVinci WG/Intermediate"
VERSION_NAME = re.compile(r"[A-Za-z0-9 _.-]{1,40}")


@dataclass(frozen=True)
class Grade:
    cdl: Cdl | None
    lut: Path | None
    version: str
    stops: float | None
    drx: Path | None


@dataclass(frozen=True)
class Placed:
    """A clip with its video track and its position on that track, both counted from 1."""

    track: int
    number: int
    item: TimelineItem

    @property
    def label(self) -> str:
        return f"V{self.track}:{self.number}"


@dataclass(frozen=True)
class Look:
    """What a clip shows in its current version: the version, node 1's LUT and the CDL.
    The CDL is None above V1: SetCDL has no getter and the EDL export carries V1 only."""

    version: str
    lut: str
    cdl: Cdl | None

    def text(self) -> str:
        head = f"version {self.version!r}, LUT {self.lut!r}"
        if self.cdl is None:
            return head + ", CDL not read back"
        sop = self.cdl.as_resolve(1)
        return (
            f"{head}, slope {sop['Slope']}, offset {sop['Offset']}, "
            f"power {sop['Power']}, saturation {sop['Saturation']}"
        )


@dataclass(frozen=True)
class Plan:
    timeline: Timeline
    clips: list[Placed]
    chosen: list[int]
    grade: Grade
    cdl_before: list[Cdl]


def triple(values: Sequence[float]) -> Rgb:
    red, green, blue = values
    return red, green, blue


def build_cdl(args: argparse.Namespace) -> Cdl | None:
    asked = (args.slope, args.offset, args.power, args.saturation, args.stops)
    if all(value is None for value in asked):
        return None
    base = Cdl.shifted_by(args.stops * DI_C) if args.stops is not None else Cdl()
    cdl = Cdl(
        slope=triple(args.slope) if args.slope else base.slope,
        offset=triple(args.offset) if args.offset else base.offset,
        power=triple(args.power) if args.power else base.power,
        saturation=base.saturation if args.saturation is None else args.saturation,
    )
    if min(cdl.slope) < 0 or min(cdl.power) <= 0 or cdl.saturation < 0:
        raise ValueError("slope and saturation must not be negative and power must be positive")
    return cdl


def require_drx(path: Path) -> None:
    """A grade file that Resolve wrote: absolute, readable, with a gallery still inside."""
    if not path.is_absolute() or path.suffix != ".drx" or not path.is_file():
        raise ValueError(f"--drx takes the absolute path of an existing .drx file, got {path}")
    try:
        head = path.read_bytes()[:2000].decode("utf-8", errors="replace")
    except OSError as error:
        raise ValueError(f"cannot read {path}: {error}") from error
    if "<Gallery::GyStill" not in head:
        raise ValueError(f"{path.name} is not a DRX that Resolve wrote: it holds no gallery still")


def build_grade(args: argparse.Namespace) -> Grade:
    if args.stops is not None and args.offset is not None:
        raise ValueError("--stops and --offset both set the offset; give one")
    if not VERSION_NAME.fullmatch(args.version):
        raise ValueError(f"a version name is 1-40 letters, digits, spaces, . - _: {args.version!r}")
    cdl = build_cdl(args)
    if args.drx is not None:
        if cdl is not None or args.lut is not None:
            raise ValueError("--drx is a whole grade: give it alone")
        require_drx(args.drx)
    elif cdl is None and args.lut is None:
        raise ValueError(
            "nothing to apply: give --lut, --drx, --slope, --offset, --power or --saturation"
        )
    return Grade(cdl, args.lut, args.version, args.stops, args.drx)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Grade clips of one timeline into a new version.")
    parser.add_argument("timeline")
    parser.add_argument(
        "clips", help="all (every video track), or numbers on V1 and labels such as 1,3,V2:1"
    )
    parser.add_argument("--version", required=True, help="name of the new colour version")
    parser.add_argument("--lut", type=Path, help="absolute .cube to install, or a library name")
    parser.add_argument("--drx", type=Path, help="absolute .drx grade file; a whole grade, alone")
    for name in ("slope", "offset", "power"):
        parser.add_argument(f"--{name}", type=float, nargs=3, metavar=("R", "G", "B"))
    parser.add_argument("--saturation", type=float)
    parser.add_argument("--stops", type=float, help="exposure in stops; DaVinci Intermediate only")
    return parser.parse_args(argv)


def video_clips(timeline: Timeline) -> list[Placed]:
    """Every clip of every video track, V1 first, so the first entries are the EDL's events."""
    return [
        Placed(track, number, item)
        for track in range(1, timeline.GetTrackCount("video") + 1)
        for number, item in enumerate(clips_on(timeline, "video", track), start=1)
    ]


def pick_clips(clips: Sequence[Placed], spec: str) -> list[int]:
    """Positions in the clip list from 'all' or labels: '1,3' counts on V1, 'V2:1' names a track."""
    if spec == "all":
        return list(range(len(clips)))
    by_label = {placed.label: index for index, placed in enumerate(clips)}
    labels = [f"V1:{part}" if part.isdigit() else part.upper() for part in spec.split(",")]
    if missing := [label for label in labels if label not in by_label]:
        raise ValueError(f"no clip {missing}; the timeline has {', '.join(by_label)}")
    chosen = [by_label[label] for label in labels]
    if len(set(chosen)) != len(chosen):
        raise ValueError(f"clips are listed once, got {spec!r}")
    return chosen


def show(session: ResolveSession, page: str) -> None:
    if session.resolve.GetCurrentPage() != page:
        session.open_page(page)
        time.sleep(SETTLE_S)


def fresh_graph(item: TimelineItem) -> Graph:
    """A handle belongs to the version it was fetched under; None means Resolve is not ready."""
    for _ in range(GRAPH_POLLS):
        graph = item.GetNodeGraph()
        if graph is not None:
            return graph
        time.sleep(SETTLE_S / 2)
    raise ResolveError(f"{item.GetName()}: GetNodeGraph answered None {GRAPH_POLLS} times")


def require_one_node(item: TimelineItem) -> None:
    nodes = fresh_graph(item).GetNumNodes()
    if nodes != 1:
        raise ResolveError(
            f"{item.GetName()} has {nodes} nodes: a script cannot build or edit a node tree, "
            "so the user grades this clip"
        )


def timeline_space(session: ResolveSession, timeline: Timeline) -> object:
    """The timeline's own colour space while it has custom settings, else the project's."""
    own = timeline.GetSettings()
    settings = own if own.get("useCustomSettings") == "1" else session.project.GetSettings()
    return settings.get("colorSpaceTimeline")


def lut_name_for(spec: Path) -> str:
    """An absolute .cube is copied into the own folder; a relative name must be in the library."""
    if not spec.is_absolute():
        inside = (LUT_ROOT / spec).resolve()
        if LUT_ROOT.resolve() not in inside.parents or not inside.is_file():
            raise ValueError(f"{spec} is not a file inside {LUT_ROOT}")
        if inside.suffix not in LIBRARY_SUFFIXES:
            raise ValueError(f"the library name must end in one of {LIBRARY_SUFFIXES}, got {spec}")
        return spec.as_posix()
    if spec.suffix != ".cube":
        raise ValueError(f"an absolute LUT must be a .cube file, got {spec}")
    try:
        text = spec.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"cannot read the cube {spec}: {error}") from error
    stem = re.sub(r"[^A-Za-z0-9_]", "_", spec.stem)[:40]
    # One copy only: the library file is also the record, nothing is written beside the source.
    return LutLibrary(LUT_FOLDER, LUT_ROOT / LUT_FOLDER, LUT_ROOT).install(stem, text)


def plan_grade(session: ResolveSession, name: str, spec: str, grade: Grade) -> Plan:
    timeline = session.require_timeline(name)
    session.activate(timeline)
    clips = video_clips(timeline)
    chosen = pick_clips(clips, spec)
    on_v1 = sum(placed.track == 1 for placed in clips)
    show(session, READ_PAGE)
    cdl_before = CdlReader(session).read(timeline)
    if len(cdl_before) != on_v1:
        raise ResolveError(f"the EDL lists {len(cdl_before)} decisions for {on_v1} clips on V1")
    if grade.stops is not None and timeline_space(session, timeline) != DI_SPACE:
        raise ResolveError(f"--stops is exposure only in {DI_SPACE}, not in this timeline's space")
    names = [(clips[i].label, clips[i].item.GetVersionNameList(LOCAL_VERSION)) for i in chosen]
    taken = [label for label, versions in names if grade.version in versions]
    if taken:
        raise ResolveError(f"version {grade.version!r} already exists on clip(s) {taken}")
    return Plan(timeline, clips, chosen, grade, cdl_before)


def read_versions(clips: Sequence[Placed]) -> list[tuple[str, str]]:
    """The current version name and node 1's LUT of every clip."""
    found = []
    for placed in clips:
        item = placed.item
        version = item.GetCurrentVersion().get("versionName")
        if not isinstance(version, str):
            raise ResolveError(f"{item.GetName()}: GetCurrentVersion gave no version name")
        found.append((version, fresh_graph(item).GetLUT(1)))
    return found


def apply_to_clip(item: TimelineItem, grade: Grade, lut_name: str | None) -> None:
    require(item.AddVersion(grade.version, LOCAL_VERSION), f"add the version {grade.version!r}")
    # The handle fetched before AddVersion belongs to the old version, so it is fetched again.
    graph = fresh_graph(item)
    if lut_name is not None:
        require(graph.SetLUT(1, lut_name), f"set the LUT {lut_name!r}")
    if grade.drx is not None:
        applied = graph.ApplyGradeFromDRX(str(grade.drx), GRADE_MODE)
        require(applied, f"apply the DRX {grade.drx.name}")
    if grade.cdl is not None:
        require(item.SetCDL(grade.cdl.as_resolve(1)), "set the CDL")


def apply_all(plan: Plan, lut_name: str | None) -> None:
    for position in plan.chosen:
        require_one_node(plan.clips[position].item)
    done: list[str] = []
    for position in plan.chosen:
        placed = plan.clips[position]
        try:
            apply_to_clip(placed.item, plan.grade, lut_name)
        except ResolveError as error:
            raise ResolveError(
                f"clip {placed.label}: {error}; clips already graded: {done}"
            ) from error
        done.append(placed.label)


def judge(plan: Plan, lut_name: str | None, was: list[Look], now: list[Look]) -> list[str]:
    """The grade asked for on the chosen clips, and no change on the others.
    A DRX has no expected CDL, so only its version is judged here; stills judge the picture.
    Above V1 the CDL is not judged at all, only the version and the LUT."""
    problems = []
    for position, (old, new) in enumerate(zip(was, now, strict=True)):
        found = []
        if position not in plan.chosen:
            if (old.version, old.lut) != (new.version, new.lut):
                found.append(f"version or LUT moved from {old.text()} to {new.text()}")
            if old.cdl is not None and new.cdl is not None:
                found += [f"CDL {text}" for text in old.cdl.differences(new.cdl)]
        else:
            if new.version != plan.grade.version:
                found.append(f"version is {new.version!r}")
            if lut_name is not None and new.lut != lut_name:
                found.append(f"LUT is {new.lut!r}, not {lut_name!r}")
            if plan.grade.cdl is not None and new.cdl is not None:
                found += [f"CDL {text}" for text in plan.grade.cdl.differences(new.cdl)]
        problems += [f"clip {plan.clips[position].label}: {text}" for text in found]
    return problems


def looks(read: list[tuple[str, str]], cdls: list[Cdl]) -> list[Look]:
    """The EDL's decisions belong to the first clips, which are V1's; the rest have none."""
    padded: list[Cdl | None] = [*cdls, *[None] * (len(read) - len(cdls))]
    return [Look(version, lut, cdl) for (version, lut), cdl in zip(read, padded, strict=True)]


def apply_and_read(
    session: ResolveSession, plan: Plan, lut_name: str | None
) -> tuple[list[Look], list[Look]]:
    show(session, COLOUR_PAGE)
    if lut_name is not None:
        require(session.project.RefreshLUTList(), "refresh the LUT list")
        # The sweep paused 1 s here; a run without the pause was never tried.
        time.sleep(SETTLE_S)
    before = read_versions(plan.clips)
    apply_all(plan, lut_name)
    after = read_versions(plan.clips)
    show(session, READ_PAGE)
    cdl_after = CdlReader(session).read(plan.timeline)
    if len(cdl_after) != len(plan.cdl_before):
        raise ResolveError(f"the EDL lists {len(cdl_after)} decisions, was {len(plan.cdl_before)}")
    return looks(before, plan.cdl_before), looks(after, cdl_after)


def describe(plan: Plan, was: list[Look], now: list[Look]) -> list[str]:
    lines = []
    for position in plan.chosen:
        lines += [
            f"clip {plan.clips[position].label} {plan.clips[position].item.GetName()!r}",
            f"  before: {was[position].text()}",
            f"  after:  {now[position].text()}",
        ]
    return lines


def run_grade(session: ResolveSession, name: str, spec: str, grade: Grade) -> list[str]:
    plan = plan_grade(session, name, spec, grade)
    lut_name = lut_name_for(grade.lut) if grade.lut is not None else None
    was, now = apply_and_read(session, plan, lut_name)
    report = describe(plan, was, now)
    problems = judge(plan, lut_name, was, now)
    if problems:
        raise ResolveError("read-back differs: " + "; ".join(problems) + "\n" + "\n".join(report))
    session.save()
    return report


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    grade = build_grade(args)
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        print("\n".join(run_grade(session, args.timeline, args.clips, grade)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```
