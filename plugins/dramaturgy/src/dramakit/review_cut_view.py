"""What a judge of the bound cut reads beside the view: the cut shot by shot against the plan, the
contact sheets of its frames, the scripted cut checks and the motion measured in each window."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from pathlib import Path

from dramakit.atomic_write import write_text_atomically
from dramakit.budget_common import num, seconds
from dramakit.check_cut import EVALUATORS as CUT_CHECKS
from dramakit.cut_checks import CutFacts
from dramakit.cut_frames import FFMPEG_FRAME_TOOLS, FrameTools, Sheets, write_sheets
from dramakit.cut_manifest import BoundCut, BoundShot
from dramakit.cut_motion import (
    GreyReader,
    Motion,
    MotionData,
    ffmpeg_grey,
    load_motion_data,
    measure_cut,
)
from dramakit.package import Package
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted

LOG = logging.getLogger(__name__)

CUT_FILE = "cut.txt"
# Only a line that failed the speech check has a record, so silence proves nothing either way.
NO_SPEECH_RECORD = "  speech: no record: said as written, or not checked"
CHECKS_FILE = "cut_checks.txt"
MOTION_FILE = "motion.txt"


@dataclass(frozen=True)
class CutTools:
    """What the frames and the motion need from outside, so a test can stand in for ffmpeg."""

    frames: FrameTools = FFMPEG_FRAME_TOOLS
    grey: GreyReader = ffmpeg_grey
    motion_data: MotionData = field(default_factory=load_motion_data)


@dataclass(frozen=True)
class CutReport:
    """What `write_cut_view` wrote, for the lines the command prints."""

    folder: Path
    manifest_id: str
    shots: int
    sheets: Sheets
    findings: int
    near_static: int
    measured: int

    def text(self) -> str:
        shots = counted(self.shots, "shot")
        sheets = counted(len(self.sheets.sheets), "contact sheet")
        cells = counted(self.sheets.cells, "frame")
        found = counted(self.findings, "finding")
        return (
            f"cut: {shots} of {self.manifest_id} in {self.folder / CUT_FILE}\n"
            f"sheets: {sheets} of {cells}, mapped in {self.sheets.map_path}\n"
            f"checks: {found} of the scripted cut checks in {self.folder / CHECKS_FILE}\n"
            f"motion: {self.near_static} of {self.measured} windows near-static in "
            f"{self.folder / MOTION_FILE}\n"
        )


def write_cut_view(
    subject: Subject, cut: BoundCut, folder: Path, tools: CutTools | None = None
) -> CutReport:
    """Writes cut.txt, the sheets and their map, the scripted cut checks and the motion into the
    round folder. The sheets go first, since they name every take that cannot be found."""
    used = tools or CutTools()
    cut_text = cut_lines(subject, cut)
    sheets = write_sheets(cut, folder, used.frames)
    motion = measure_cut(cut, used.motion_data, used.grey)
    checks, findings = checks_text(replace(subject, cut=CutFacts(cut, motion, used.motion_data)))
    write_text_atomically(folder / CUT_FILE, cut_text)
    write_text_atomically(folder / CHECKS_FILE, checks)
    write_text_atomically(folder / MOTION_FILE, motion_text(motion, used.motion_data))
    LOG.info("wrote the cut %s for the judge to %s", cut.manifest_id, folder)
    return CutReport(
        folder,
        cut.manifest_id,
        len(cut.shots),
        sheets,
        findings,
        sum(each.near_static for each in motion),
        len(motion),
    )


def cut_lines(subject: Subject, cut: BoundCut) -> str:
    """The head lines, then each shot in play order with where it plays, its bound and planned
    length, its scene, beat, key and song section, and its speech records."""
    package = subject.package
    starts = cut.starts()
    main = cut.timeline
    inserts = [each for each in cut.shots if each.insert_over is not None]
    bound = sum(each.bound_s for each in main)
    planned = sum(each.planned_s for each in cut.shots if each.insert_over is None)
    lines = [
        f"cut {cut.manifest_id}: {counted(len(main), 'shot')} on the main line and "
        f"{counted(len(inserts), 'insert')}, {seconds(bound)} bound against {seconds(planned)} "
        "planned",
        _hook_line(subject, cut, starts),
    ]
    for shot in cut.shots:
        lines.append(_shot_line(package, shot, starts.get(shot.shot_id)))
        lines.extend(
            f"  speech {record.code} ({record.disposition})"
            + (f": {record.evidence}" if record.evidence else "")
            for record in shot.speech
        )
        if shot.placed and not shot.speech:
            lines.append(NO_SPEECH_RECORD)
    return "".join(f"{line}\n" for line in lines)


def _hook_line(subject: Subject, cut: BoundCut, starts: dict[str, float]) -> str:
    brief = subject.brief
    try:
        deadline = subject.params.hook_deadline.at(brief.runtime_s)
    except Unavailable as reason:
        return f"hook deadline: none read ({reason})"
    shown = [
        f"{each.shot_id} ({num(starts[each.shot_id])} to "
        f"{num(min(starts[each.shot_id] + each.bound_s, deadline))} s)"
        for each in cut.timeline
        if starts[each.shot_id] < deadline
    ]
    return (
        f"hook deadline: {seconds(deadline)} for the {brief.family} family at a runtime of "
        f"{seconds(brief.runtime_s)}; by then the cut plays {', '.join(shown) or 'nothing'}"
    )


def _shot_line(package: Package, shot: BoundShot, start: float | None) -> str:
    planned = package.shot(shot.shot_id)
    beat = None if planned is None else planned.beat_id
    head = (
        f"insert {shot.shot_id} over {shot.insert_over} at {num(shot.at_s or 0)} s"
        if shot.insert_over is not None
        else f"shot {shot.shot_id}"
    )
    parts = [head, f"scene {shot.scene_id}"]
    if beat is not None:
        parts.append(f"beat {beat}")
    if shot.key is not None:
        parts.append(f"key {shot.key}")
    if (section := _section(package, start)) is not None:
        parts.append(f"section {section}")
    if shot.skipped:
        parts.append(f"skipped ({shot.status}): plays no time")
    elif start is not None:
        parts.append(f"plays {num(start)} to {num(start + shot.bound_s)} s")
    if not shot.placed and not shot.skipped:
        parts.append(f"no take ({shot.status}): a gap")
    parts.append(f"bound {seconds(shot.bound_s)}, planned {seconds(shot.planned_s)}")
    return "  ".join(parts)


def _section(package: Package, start: float | None) -> str | None:
    song = package.brief.song
    if song is None or start is None:
        return None
    reached = [each for each in song.sections if each.start_s <= start]
    return reached[-1].name if reached else None


def checks_text(subject: Subject) -> tuple[str, int]:
    """Each cut check with what it found, or why it did not run; and the count of findings."""
    lines: list[str] = []
    found = 0
    for name, check in sorted(CUT_CHECKS.items()):
        try:
            issues = check(subject)
        except Unavailable as reason:
            lines.append(f"{name}: not run: {reason}")
            continue
        found += len(issues)
        lines.append(f"{name}: {counted(len(issues), 'finding')}")
        for issue in issues:
            lines.append(f"  {issue.path}: {issue.message}")
            lines.append(f"      {issue.quote}")
    return "".join(f"{line}\n" for line in lines), found


def motion_text(motion: tuple[Motion, ...], data: MotionData) -> str:
    """The motion of each window with a take, against the near-static value and its standing."""
    untested = all(entry.verified_on is None for entry in data.evidence)
    head = f"motion: {data.unit}; near-static under {num(data.near_static)}" + (
        " (UNTESTED as a threshold)" if untested else ""
    )
    lines = [head]
    for each in motion:
        if each.value is None:
            lines.append(f"{each.shot_id}  unmeasured: fewer than two frames in the window")
        else:
            flag = "  near-static" if each.near_static else ""
            lines.append(f"{each.shot_id}  {each.value:.2f}{flag}")
    return "".join(f"{line}\n" for line in lines)
