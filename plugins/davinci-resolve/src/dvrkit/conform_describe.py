"""A conform plan as text for the approval gate: what the timeline will hold, and what stops it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePath
from typing import TYPE_CHECKING

from dvrkit.manifest_checks import Finding
from dvrkit.planned_layout import Span, duck_windows
from dvrkit.report import capped, clipped, quoted
from dvrkit.timecode import to_timecode

if TYPE_CHECKING:
    from dvrkit.conform_model import ConformPlan
    from dvrkit.conform_values import InsertPlacement, Segment, StemPlacement

CAPTION_PREVIEW = 60
# A code raised on every shot of a long film would bury the rest, so its places are cut short.
PLACES_SHOWN = 5


def by_code(findings: Sequence[Finding]) -> list[tuple[Finding, ...]]:
    """The findings that share a level and a code, each group in the order its first one came."""
    if isinstance(findings, str) or not isinstance(findings, Sequence):
        raise ValueError(f"findings must be a sequence of findings, got {quoted(findings)}")
    groups: dict[tuple[str, str], list[Finding]] = {}
    for finding in findings:
        if not isinstance(finding, Finding):
            raise ValueError(f"findings must hold only findings, got {quoted(finding)}")
        groups.setdefault((finding.level, finding.code), []).append(finding)
    return [tuple(group) for group in groups.values()]


def _finding_lines(findings: Sequence[Finding]) -> list[str]:
    """One line per code: the first finding as it reads, then the count and the other places."""
    lines: list[str] = []
    for group in by_code(findings):
        first = group[0]
        place = first.path or "(plan)"
        if len(group) == 1:
            lines.append(f"  {first.level} {first.code} {place}: {first.message}")
            continue
        others = list(dict.fromkeys(item.path or "(plan)" for item in group))
        others.remove(place)
        also = f"; also at {capped(others, PLACES_SHOWN)}" if others else ""
        lines.append(f"  {first.level} {first.code} ({len(group)}) {place}: {first.message}{also}")
    return lines


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _head(plan: ConformPlan) -> list[str]:
    project = plan.project
    prepared = "none" if plan.prepared is None else plan.prepared.path
    fit = "" if project.fit is None else f", pictures of another size: {project.fit}"
    take = "" if project.take_sound is None else f", take sound: {project.take_sound}"
    return [
        f"Conform plan: {project.name or '(unnamed)'}, {project.width}x{project.height} at "
        f"{project.timeline_fps} fps, audio {project.audio_rate} Hz{fit}{take}",
        f"Manifest: {plan.manifest.manifest_id} ({plan.manifest.path})",
        f"Prepare report: {prepared}",
        f"Made {plan.created_at}; times count from the start of the timeline.",
    ]


def _verdict(plan: ConformPlan) -> list[str]:
    if not plan.blocked:
        return ["READY: nothing blocks this plan."]
    lines = [f"BLOCKED by {_count(len(plan.blockers), 'problem')}; apply refuses it until fixed:"]
    return lines + _finding_lines(plan.blockers)


def _picture_line(plan: ConformPlan, number: int) -> str:
    segment = plan.segments[number]
    fps = plan.project.timeline_fps
    start = to_timecode(segment.start_frame, fps)
    prefix = f"  {start}  {segment.shot_id}  {segment.frames} frames"
    if segment.kind == "gap":
        wanted = segment.wanted_fallback
        note = "" if wanted == "black" else f", wanted {wanted}, planned as black"
        return f"{prefix}  GAP {segment.reason}{note}"
    item = next(item for item in plan.media if item.key == segment.media_key)
    shown = clipped(PurePath(item.path).name)
    notes = f"{_dissolve(segment)}{_own_sound(segment)}"
    return f"{prefix}  {shown} frames {segment.source_in}-{segment.source_out}{notes}"


def _dissolve(segment: Segment) -> str:
    frames = segment.dissolve_in
    return "" if frames is None else f"  dissolves in over {frames} frames"


def _own_sound(segment: Segment) -> str:
    """Named only where it differs from a take that plays as its shot says."""
    if segment.muted:
        return "  own sound muted"
    if segment.audio_unstated:
        return "  audio content not stated: own sound kept"
    return ""


def _pictures(plan: ConformPlan) -> list[str]:
    totals = plan.totals
    duration = to_timecode(totals.frames, plan.project.timeline_fps)
    lines = [
        f"Pictures: {duration} ({totals.frames} frames), {_count(totals.placed, 'shot')} placed, "
        f"{_count(totals.gaps, 'gap')}, {totals.skipped} skipped"
    ]
    lines += [_picture_line(plan, number) for number in range(len(plan.segments))]
    lines += [
        f"  skipped {item.shot_id}: {item.reason}" for item in plan.skipped if not item.insert
    ]
    return lines


def _insert_line(plan: ConformPlan, insert: InsertPlacement) -> str:
    start = to_timecode(insert.start_frame, plan.project.timeline_fps)
    item = next(item for item in plan.media if item.key == insert.media_key)
    shown = clipped(PurePath(item.path).name)
    prefix = f"  {start}  {insert.shot_id}  V{insert.track}  {insert.frames} frames"
    note = _sound_note(insert, _lowered(plan, insert))
    return f"{prefix}  {shown} frames {insert.source_in}-{insert.source_out}  {note}"


def _lowered(plan: ConformPlan, insert: InsertPlacement) -> str:
    """How the stems that dip under an insert are lowered: by the ducked beds the conform placed,
    else carried and not applied. A stem without a duck_priority never dips."""
    if not insert.ducks_stems:
        return ""
    under = [
        stem
        for stem in plan.stems
        if stem.duck_priority is not None
        and stem.start_frame < insert.end_frame
        and insert.start_frame < stem.end_frame
    ]
    plain = [stem.stem_id for stem in under if not stem.ducked]
    if len(plain) == len(under):
        return ", stems under it to be lowered (carried, not applied)"
    if not plain:
        return ", stems under it lowered by their ducked beds"
    named = ", ".join(plain)
    return f", stems under it lowered by their ducked beds but {named} (carried, not applied)"


def _sound_note(insert: InsertPlacement, ducked: str) -> str:
    """What the insert does to the sound, in words a person approves."""
    if insert.sound == "under":
        return "the sound under it plays"
    if insert.on_lane:
        if insert.sound_track is None:
            return f"its file has no sound, so nothing is added{ducked}"
        return f"its sound is added on A{insert.sound_track}{ducked}"
    if insert.sound_track is None:
        return f"the sound under it is cut and stays silent: its file has no sound{ducked}"
    return f"its sound plays instead of the sound under it{ducked}"


def _inserts(plan: ConformPlan) -> list[str]:
    """The inserts and the ones left out; no section for a plan that has none."""
    totals = plan.totals
    if not totals.inserts and not totals.inserts_skipped:
        return []
    lines = [
        f"Inserts: {totals.inserts} placed over the pictures, {totals.inserts_skipped} left out"
    ]
    lines += [_insert_line(plan, insert) for insert in plan.inserts]
    lines += [f"  left out {item.shot_id}: {item.reason}" for item in plan.skipped if item.insert]
    return lines


def _under_stems(plan: ConformPlan) -> dict[str, tuple[Span, ...]]:
    """The windows each stem dips in under a stem of a higher duck_priority; the insert lines
    speak for the dips under inserts."""
    priorities = {stem.stem_id: stem.duck_priority for stem in plan.stems}
    spans: dict[str, list[Span]] = {}
    for stem in plan.stems:
        spans.setdefault(stem.stem_id, []).append(Span(stem.start_frame, stem.end_frame))
    return duck_windows(priorities, spans, ())


def _over(stem: StemPlacement, dips: tuple[Span, ...]) -> tuple[Span, ...]:
    """The dips of a stem that fall on this one placement of it; a bed of scenes has several."""
    placed = Span(stem.start_frame, stem.end_frame)
    return tuple(dip for dip in dips if dip.overlaps(placed))


def _stem_note(stem: StemPlacement, dips: tuple[Span, ...], fps: int) -> str:
    """A placed bed, or the windows a stem without one should dip in and does not."""
    if stem.ducked:
        return "  ducked bed"
    if not dips:
        return ""
    shown = [f"{to_timecode(dip.start, fps)}-{to_timecode(dip.end, fps)}" for dip in dips]
    return f"  dips under a higher stem at {capped(shown, PLACES_SHOWN)} (carried, not applied)"


def _tracks(plan: ConformPlan) -> list[str]:
    fps = plan.project.timeline_fps
    cut = [insert.shot_id for insert in plan.inserts if insert.sound == "own"]
    note = f", cut under {', '.join(cut)}" if cut else ""
    lines = ["Audio tracks", f"  A1  the sound of the pictures{note}"]
    dips = _under_stems(plan)
    for track in plan.audio_tracks:
        lines.append(f"  A{track.index}  {track.kind} {track.lane + 1}")
        sounds = [
            (
                stem.stem_id,
                stem.start_frame,
                stem.end_frame,
                _stem_note(stem, _over(stem, dips.get(stem.stem_id, ())), fps),
            )
            for stem in plan.stems
            if stem.track == track.index
        ] + [
            (insert.shot_id, insert.start_frame, insert.end_frame, "")
            for insert in plan.inserts
            if insert.on_lane and insert.sound_track == track.index
        ]
        for name, first, last, note in sounds:
            span = f"{to_timecode(first, fps)}-{to_timecode(last, fps)}"
            lines.append(f"      {name}  {span}{note}")
    return lines


def _captions(plan: ConformPlan) -> list[str]:
    fps = plan.project.timeline_fps
    lines = [f"Captions: {len(plan.captions)}"]
    for caption in plan.captions:
        span = f"{to_timecode(caption.start_frame, fps)}-{to_timecode(caption.end_frame, fps)}"
        lines.append(f"  {span}  {clipped(caption.text, CAPTION_PREVIEW)}")
    return lines


def _markers(plan: ConformPlan) -> list[str]:
    fps = plan.project.timeline_fps
    lines = [f"Markers: {len(plan.markers)}"]
    lines += [
        f"  {to_timecode(marker.frame, fps)}  {marker.color}  {clipped(marker.name)}"
        for marker in plan.markers
    ]
    return lines


def _graphics(plan: ConformPlan) -> list[str]:
    """The logos and titles over the pictures; no section for a plan that has none."""
    if not plan.logos and not plan.titles:
        return []
    fps = plan.project.timeline_fps
    lines = [f"Graphics: {len(plan.logos)} logo(s), {len(plan.titles)} title(s)"]
    for logo in plan.logos:
        span = f"{to_timecode(logo.start_frame, fps)}-{to_timecode(logo.end_frame, fps)}"
        fades = (
            f", fades {logo.fade_in}/{logo.fade_out} frames" if logo.fade_in + logo.fade_out else ""
        )
        lines.append(
            f"  V{logo.track}  {span}  logo {logo.cue_id}: {logo.position}, "
            f"{logo.size:.0%} of the width{fades}"
        )
    for title in plan.titles:
        span = f"{to_timecode(title.start_frame, fps)}-{to_timecode(title.end_frame, fps)}"
        text = clipped(title.text, CAPTION_PREVIEW)
        lines.append(f"  V{title.track}  {span}  title {title.cue_id}: {text}")
    return lines


def _warnings(plan: ConformPlan) -> list[str]:
    notes = [item for item in plan.findings if item.level == "warn"]
    return [f"Warnings: {len(notes)}", *_finding_lines(notes)]


def describe_plan(plan: ConformPlan) -> str:
    """The text of a plan, blockers right after the heading and warnings last."""
    sections = [
        _head(plan),
        _verdict(plan),
        _pictures(plan),
        _inserts(plan),
        _graphics(plan),
        _tracks(plan),
        _captions(plan),
        _markers(plan),
        _warnings(plan),
    ]
    return "\n\n".join("\n".join(lines) for lines in sections if lines) + "\n"
