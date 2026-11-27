"""The beat list against the script and the runtime: where each beat is anchored, how they tile."""

from __future__ import annotations

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.fountain import NOT_PRINTED, Element, Script
from dramakit.package import Beat
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded, shown
from dramakit.tolerance import EPSILON, same_second

# Curly double quotes, dashes and the ellipsis are folded to plain ones, and emphasis marks are
# dropped because they are markup, not words; `folded` does the same for single quotes.
_FOLDED = str.maketrans(
    {
        chr(0x201C): '"',
        chr(0x201D): '"',
        chr(0x2013): "-",
        chr(0x2014): "-",
        chr(0x2026): "...",
        "*": "",
        "_": "",
    }
)


def beats_covered(subject: Subject) -> list[Issue]:
    """Each beat names words of the script, and those words come in the order of the beats."""
    text = _printed_text(subject.script)
    file = subject.package.script.file
    beats = subject.package.script.beats
    if not beats:
        raise Unavailable("the script map has no beat to find in the script")
    issues: list[Issue] = []
    cursor = 0
    last_placed: Beat | None = None
    for index, beat in enumerate(beats):
        anchor = _fold(beat.anchor or "")
        if not anchor:
            issues.append(_unanchored(index, beat, file))
            continue
        at = text.find(anchor, cursor)
        if at >= 0:
            cursor, last_placed = at + len(anchor), beat
        elif last_placed is not None and anchor in text:
            issues.append(_out_of_order(index, beat, last_placed, file))
        else:
            issues.append(_not_found(index, beat, file))
    return issues


def words_by_beat(subject: Subject) -> list[tuple[Beat, int]] | None:
    """The words printed from each beat's anchor to the next one's; None when the anchors do not
    all sit in the script in beat order, since the words of a beat are then not known.
    """
    text = _printed_text(subject.script)
    beats = subject.package.script.beats
    starts: list[int] = []
    cursor = 0
    for beat in beats:
        anchor = _fold(beat.anchor or "")
        at = text.find(anchor, cursor) if anchor else -1
        if at < 0:
            return None
        starts.append(at)
        cursor = at + len(anchor)
    ends = [*starts[1:], len(text)]
    return [(beat, len(text[a:b].split())) for beat, a, b in zip(beats, starts, ends, strict=True)]


def beats_cover_runtime(subject: Subject) -> list[Issue]:
    """The beats run from 0 to the runtime in list order, each one ending where the next begins."""
    beats = subject.package.script.beats
    runtime = subject.brief.runtime_s
    if not beats:
        return [_no_beats(runtime)]
    issues: list[Issue] = []
    reached = 0.0
    previous: Beat | None = None
    for index, beat in enumerate(beats):
        if not same_second(beat.start_s, reached):
            issues.append(_seam(index, beat, previous))
        if beat.end_s - beat.start_s <= EPSILON:
            issues.append(_without_length(index, beat))
        reached, previous = beat.end_s, beat
    if not same_second(reached, runtime):
        issues.append(_runtime_end(len(beats) - 1, beats[-1], runtime))
    return issues


def _fold(text: str) -> str:
    return folded(text.translate(_FOLDED))


def _printed_text(script: Script) -> str:
    """What the script prints, folded to one line; the sections and synopses are not in it."""
    printed = (_fold(_as_written(e)) for e in script.elements if e.kind not in NOT_PRINTED)
    return " ".join(part for part in printed if part)


def _as_written(element: Element) -> str:
    return f"{element.text} {element.extension}" if element.extension else element.text


def _unanchored(index: int, beat: Beat, file: str) -> Issue:
    return Issue(
        f"script.beats[{index}].anchor",
        f"Beat {beat.id} has no anchor words, so nothing ties it to a place in the script",
        f"script.beats[{index}].anchor has no words; each beat has an anchor found in {file}",
        FixKind.CREATIVE,
        f"Set the anchor of {beat.id} to the first words of the script where the beat begins.",
    )


def _not_found(index: int, beat: Beat, file: str) -> Issue:
    anchor = shown(beat.anchor or "")
    return Issue(
        f"script.beats[{index}].anchor",
        f"The anchor of beat {beat.id}, {anchor}, is not in the script",
        f"script.beats[{index}].anchor is {anchor}, which is not found in {file}",
        FixKind.CREATIVE,
        f"Copy the words where {beat.id} begins from the script into its anchor.",
    )


def _out_of_order(index: int, beat: Beat, placed: Beat, file: str) -> Issue:
    anchor = shown(beat.anchor or "")
    return Issue(
        f"script.beats[{index}].anchor",
        f"The anchor of beat {beat.id}, {anchor}, is not further on in the script than the "
        f"anchor of beat {placed.id}",
        f"script.beats[{index}].anchor is {anchor}, found in {file} only at or before the "
        f"anchor of {placed.id}; the anchors follow the beat order",
        FixKind.CREATIVE,
        f"Move {beat.id} after {placed.id}, or anchor it on the words where it really begins.",
    )


def _no_beats(runtime: float) -> Issue:
    return Issue(
        "script.beats",
        f"The script map lists no beats, so nothing covers the runtime of {seconds(runtime)}",
        f"script.beats is empty; the beats run from 0 to brief.runtime_s, {num(runtime)}",
        FixKind.CREATIVE,
        "List the beats of the piece, from the first second to the last.",
    )


def _seam(index: int, beat: Beat, previous: Beat | None) -> Issue:
    path = f"script.beats[{index}].start_s"
    if previous is None:
        return Issue(
            path,
            f"The first beat {beat.id} starts at {seconds(beat.start_s)}, not at 0",
            f"{path} is {num(beat.start_s)}; the beats begin at 0",
            FixKind.CREATIVE,
            f"Start {beat.id} at 0, or add a beat for the seconds before it.",
        )
    drift = beat.start_s - previous.end_s
    how = (
        f"a gap of {seconds(drift)} after" if drift > 0 else f"{seconds(-drift)} before the end of"
    )
    return Issue(
        path,
        f"Beat {beat.id} starts at {seconds(beat.start_s)}, {how} beat {previous.id}, "
        f"which ends at {seconds(previous.end_s)}",
        f"{path} is {num(beat.start_s)} but script.beats[{index - 1}].end_s is "
        f"{num(previous.end_s)}; a beat starts where the one before it ends",
        FixKind.CREATIVE,
        f"Make {beat.id} start where {previous.id} ends, at {seconds(previous.end_s)}, "
        f"or move the end of {previous.id}.",
    )


def _without_length(index: int, beat: Beat) -> Issue:
    path = f"script.beats[{index}].end_s"
    return Issue(
        path,
        f"Beat {beat.id} ends at {seconds(beat.end_s)}, which is not after its start at "
        f"{seconds(beat.start_s)}",
        f"{path} is {num(beat.end_s)} and script.beats[{index}].start_s is "
        f"{num(beat.start_s)}; a beat ends after it starts",
        FixKind.CREATIVE,
        f"Give {beat.id} an end after its start, or remove the beat.",
    )


def _runtime_end(index: int, last: Beat, runtime: float) -> Issue:
    path = f"script.beats[{index}].end_s"
    gap = runtime - last.end_s
    how = f"{seconds(gap)} before" if gap > 0 else f"{seconds(-gap)} after"
    return Issue(
        path,
        f"The last beat {last.id} ends at {seconds(last.end_s)}, {how} the runtime of "
        f"{seconds(runtime)}",
        f"{path} is {num(last.end_s)}; the beats end at brief.runtime_s, {num(runtime)}",
        FixKind.CREATIVE,
        f"End {last.id} at {seconds(runtime)}, or change the runtime of the brief.",
    )
