"""How `falkit judge sheet` shows a sheet: text for the judge to read, or JSON."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.judge_contact import ContactSheets
from falkit.judge_cover import box_document, box_lines
from falkit.judge_figures import figure_lines, figures_document
from falkit.judge_files import JudgedFile, ReferenceFile
from falkit.judge_held import held_document, held_lines
from falkit.judge_layout import LAST_REF, LargeFrame, Layout, Picture
from falkit.judge_marks import marks_document, marks_lines
from falkit.judge_observed import end_state_document, end_state_lines
from falkit.judge_prior import prior_document, prior_lines
from falkit.judge_scale import CRITICAL_OFF, MAJOR_OFF
from falkit.judge_scan_render import scan_lines, span_text
from falkit.judge_sheet import Sheet, SheetQuestion
from falkit.judge_skeleton import answer_skeleton
from falkit.judge_take_scan import event_document
from falkit.plan_model import Step
from falkit.text import one_line

NOT_JUDGED = (
    "motion physics (weight, speed) and lip-sync are not judged: only the frames are seen, so a "
    "pass says nothing about them; a touch before its effect is asked only where the plan or the "
    "prompt names a hit, push, throw or break"
)
ANSWER_EXAMPLE = "\n".join(
    [
        "{",
        '  "sheet": "<the sheet code above>",',
        '  "answers": {',
        '    "Q1": {"result": "pass"},',
        '    "Q2": {"result": "fail", "evidence": "frame 3, left third: shard on its point",',
        '           "fix": "Make the shard lean against the wall."},',
        '    "Q3": {"observed_ratio": 0.62, "evidence": "shard 130 px tall, Mara 210 px tall"},',
        '    "Q4": {"result": "unverified", "evidence": "her face is turned away"}',
        "  },",
        '  "summary": "one or two sentences"',
        "}",
    ]
)
ANSWER_RULES = (
    "one entry for every question id, and no other id",
    "result is pass, fail or unverified",
    "a fail needs evidence: what is wrong and where (frame number, part of the picture)",
    "a fail of a critical or major question needs fix: one sentence that says what to change "
    "and what to keep (a size question needs none, it is built from the ratio)",
    "only a question marked size question below is answered with observed_ratio, a number, and "
    "evidence, with no result; every other question, scale_everyday included, takes a result",
    "unverified only when nothing can be compared or a file cannot be opened, with the reason",
)


TAKE_ANSWER_EXAMPLE = "\n".join(
    [
        "{",
        '  "sheet": "<the sheet code above>",',
        '  "answers": {',
        '    "Q1": {"result": "pass"},',
        '    "Q2": {"result": "fail", "evidence": "a second person stands at the door from 2.5",',
        '           "fix": "Keep the doorway empty.", "cells": ["2.5", "2.9"],',
        '           "in_first_frame": false},',
        '    "Q3": {"result": "unverified", "evidence": "her face is turned away"}',
        "  },",
        '  "summary": "one or two sentences"',
        "}",
    ]
)
FIRST_FRAME_RULE = (
    "in_first_frame is true when the first frame the take was sent shows the same fault; leave it "
    "out otherwise, and only on a failed question"
)
# Judges given only the general rule marked faults on takes sent no first frame (2026-11-04).
NO_FIRST_FRAME_RULE = "this take was sent no first frame, so no answer has in_first_frame"
TAKE_ANSWER_RULES = (
    "prior comes before answers: law is one sentence, sequence and failures are lists of texts",
    "a fail of a question about movement needs cells: a list of picture.cell texts from the "
    'legend, such as ["2.5", "2.9"], where the fault shows (a large frame by the name it is '
    "cited as, such as L)",
    "any other fail may name cells too, and each cell must be in the legend",
    FIRST_FRAME_RULE,
    "S ids are found by the scan and take no answer",
)


def answer_rules(sheet: Sheet) -> tuple[str, ...]:
    if sheet.layout is None:
        return ANSWER_RULES
    if sheet.sent.first is None:
        rules = (
            NO_FIRST_FRAME_RULE if rule == FIRST_FRAME_RULE else rule for rule in TAKE_ANSWER_RULES
        )
        return (*ANSWER_RULES, *rules)
    return (*ANSWER_RULES, *TAKE_ANSWER_RULES)


@dataclass(frozen=True)
class SheetView:
    """Everything the sheet shows besides the questions."""

    plan_id: str
    step: Step
    judged: JudgedFile
    sheet: Sheet
    prompt: str | None
    references: Sequence[ReferenceFile]
    contact: ContactSheets | None = None


def _scale_line() -> str:
    return (
        f"size question: decided from observed_ratio: {MAJOR_OFF:g} times off is major, "
        f"{CRITICAL_OFF:g} times off is critical"
    )


def _severity(question: SheetQuestion) -> str:
    return _scale_line() if question.severity is None else question.severity


def _lost(view: SheetView, question: SheetQuestion) -> list[str]:
    """The pictures a question compares with that could not be found, each with the reason."""
    lost = {ref.label: ref.problem for ref in view.references if ref.problem}
    return [f"{label} ({lost[label]})" for label in question.labels if label in lost]


def _question_text(view: SheetView, question: SheetQuestion) -> list[str]:
    lines = [
        f"{question.id}  [{_severity(question)}]  {question.key}",
        f"  ask: {question.ask}",
        f"  look for: {question.look_for}",
    ]
    if question.scale is not None:
        lines.append(
            '  answer: {"observed_ratio": 0.62, "evidence": "what was measured"}; '
            "no result, and the ratio is a number"
        )
        lines.append(
            '  cannot be measured: {"result": "unverified", "evidence": "why"}, with no '
            'observed_ratio key at all, never "observed_ratio": null'
        )
    if question.evidence_required:
        lines.append("  evidence is wanted for a pass too: what was seen, and where")
    if question.timed:
        lines.append("  a fail names the cells where it shows (cells: picture.cell)")
    lost = _lost(view, question)
    if lost:
        lines.append(
            f"  NOT FOUND for this question: {'; '.join(lost)}; compare with the others, and "
            "answer unverified when none can be opened"
        )
    return lines


def _origin(judged: JudgedFile) -> str:
    if judged.entry is None:
        return "not from the ledger"
    return f"try {judged.attempt} of the ledger"


def _picture_line(picture: Picture, path: str) -> str:
    first, last = picture.cells[0], picture.cells[-1]
    frames = f"frames {first.frame} to {last.frame} ({first.seconds:.2f} s to {last.seconds:.2f} s)"
    head = f"  Picture {picture.number}  "
    if picture.event is None:
        return f"{head}contact sheet, {len(picture.cells)} cells, {frames}  {path}"
    where = f"the {picture.event.kind} at {span_text(picture.event)}"
    return f"{head}window around {where}, {frames} at the take's own rate  {path}"


def _ending_at(layout: Layout, ref: str) -> str | None:
    """The joints whose window ends on the frame cited as `ref`, named for the judge."""
    joins = [point.join for point in layout.out_points if point.ref == ref]
    if not joins:
        return None
    return f"the out point of the window at joint{'s' if len(joins) > 1 else ''} {', '.join(joins)}"


def _large_line(layout: Layout, large: LargeFrame, path: str) -> str:
    """One frame drawn large: which it is, where it lies and its file."""
    if large.kind == "out_point":
        what = _ending_at(layout, large.ref) or "the out point of a window"
    elif large.frame == large.onset:
        what = "the onset of an impact the scan found"
    else:
        side = "before" if large.onset is not None and large.frame < large.onset else "after"
        what = f"{side} the impact onset at frame {large.onset}"
    where = f"frame {large.frame}, {large.seconds:.2f} s"
    return f"  large frame, cited as {large.ref}: {what}, {where}  {path}"


def _picture_lines(contact: ContactSheets) -> list[str]:
    layout = contact.layout
    lines = [
        "pictures of the take (open each with Read, in order; every grid is read row by row, "
        "left to right, and a cell is cited as picture.cell, for example 2.5):"
    ]
    lines += [
        _picture_line(picture, str(path))
        for picture, path in zip(layout.pictures, contact.pictures, strict=True)
    ]
    last = layout.last
    lines.append(
        f"  large last frame, cited as {LAST_REF}: frame {last.frame}, {last.seconds:.2f} s  "
        f"{contact.last_large}"
    )
    ending = _ending_at(layout, LAST_REF)
    if ending is not None:
        lines.append(f"  {ending} is the large last frame, {LAST_REF}")
    lines += [
        _large_line(layout, large, str(path))
        for large, path in zip(layout.large, contact.large, strict=True)
    ]
    lines.append("legend of the cells:")
    lines += [f"  {entry}" for entry in layout.legend()]
    return lines


def _sent_lines(sheet: Sheet) -> list[str]:
    lines = []
    if sheet.sent.first is not None:
        lines.append(f"first frame the take was sent: {sheet.sent.first}")
    if sheet.sent.last is not None:
        lines.append(f"last frame the take was sent: {sheet.sent.last}")
    return lines


def _told_lines(sheet: Sheet) -> list[str]:
    if not sheet.presets:
        return []
    # The scan of a take and the colour measure of a still both fill it, so it names neither.
    lines = ["found by a measure, told here and not asked (they take no answer):"]
    lines += [f"  {each.id}  [{each.severity}]  {each.key}: {each.ask}" for each in sheet.presets]
    return lines


def _reference_lines(references: Sequence[ReferenceFile]) -> list[str]:
    if not references:
        return ["references: none among the inputs"]
    lines = [
        "references (pictures the request was made from, and those the plan lists for a face; "
        "open each with Read):"
    ]
    for ref in references:
        where = f"request {ref.request}" if ref.request else "local file"
        if ref.frames is not None:
            where = f"{where}, {ref.frames}"
        if ref.problem is not None:
            lines.append(f"  {ref.label}  {ref.source}  ({where})  NOT FOUND: {ref.problem}")
        else:
            lines.append(f"  {ref.label}  {ref.source}  ({where})  {ref.path}")
    return lines


def sheet_notes(view: SheetView) -> tuple[str, ...]:
    notes = list(view.sheet.notes)
    if view.judged.kind == "video":
        notes.append(NOT_JUDGED)
    notes += [f"{ref.label} {ref.source}: {ref.problem}" for ref in view.references if ref.problem]
    return tuple(notes)


def sheet_text(view: SheetView) -> str:
    kind = "video take" if view.judged.kind == "video" else "picture"
    lines = [
        f"judge sheet: {view.step.id} ({kind}), plan {view.plan_id}",
        f"sheet code: {view.sheet.fingerprint}",
        f"file: {view.judged.path} ({_origin(view.judged)})",
    ]
    if view.sheet.take is not None:
        lines += scan_lines("the take", view.sheet.take.scan)
    if view.contact is None:
        lines.append("open the picture with Read")
    else:
        lines += _picture_lines(view.contact)
    prompt = one_line(view.prompt) if view.prompt else "the request has none"
    lines.append(f"prompt: {prompt}")
    expanded = _expanded(view.judged)
    if expanded is not None:
        lines.append(f"expanded prompt (what the endpoint ran): {one_line(expanded)}")
    lines += _reference_lines(view.references)
    lines += _sent_lines(view.sheet)
    notes = sheet_notes(view)
    if notes:
        lines += ["notes:", *(f"  - {note}" for note in notes)]
    lines += _told_lines(view.sheet)
    prior = prior_lines(view.sheet)
    if prior:
        lines += ["", *prior]
    lines += ["", "questions:"]
    for question in view.sheet.questions:
        lines += _question_text(view, question)
    block = end_state_lines(view.sheet) or box_lines(view.step)
    if block:
        lines += ["", *block]
    blocks = (held_lines(view.sheet), marks_lines(view.sheet), figure_lines(view.sheet.figures))
    for block in blocks:
        if block:
            lines += ["", *block]
    example = ANSWER_EXAMPLE if view.sheet.layout is None else TAKE_ANSWER_EXAMPLE
    # The judge can only Read, so the session that dispatched it files the reply.
    lines += ["", "answer with one JSON object (the dispatcher saves it):", example]
    lines += ["every required field of this sheet, to fill in:", answer_skeleton(view.sheet)]
    lines += ["rules:"]
    lines += [f"  - {rule}" for rule in answer_rules(view.sheet)]
    return "\n".join(lines) + "\n"


def question_document(question: SheetQuestion) -> dict[str, object]:
    document: dict[str, object] = {
        "id": question.id,
        "key": question.key,
        "severity": question.severity,
        "tag": question.tag,
        "ask": question.ask,
        "look_for": question.look_for,
    }
    if question.evidence_required:
        document["evidence_required"] = True
    if question.timed:
        document["timed"] = True
    if question.preset is not None:
        document["scan_event"] = event_document(question.preset)
    if question.scale is not None:
        pair = question.scale
        document["scale"] = {
            "target": pair.target.name,
            "target_cm": pair.target.size_cm,
            "target_axis": pair.target.axis,
            "anchor": pair.anchor.name,
            "anchor_cm": pair.anchor.size_cm,
            "anchor_axis": pair.anchor.axis,
            "expected_ratio": pair.expected,
        }
    return document


def _sheet_question(view: SheetView, question: SheetQuestion) -> dict[str, object]:
    document = question_document(question)
    lost = _lost(view, question)
    if lost:
        document["not_found"] = lost
    return document


def _pictures_document(contact: ContactSheets) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    for picture, path in zip(contact.layout.pictures, contact.pictures, strict=True):
        found.append(
            {
                "number": picture.number,
                "kind": picture.kind,
                "path": str(path),
                "event": None if picture.event is None else event_document(picture.event),
                "cells": [
                    {
                        "cell": cell.cell,
                        "row": cell.row,
                        "col": cell.col,
                        "frame": cell.frame,
                        "seconds": cell.seconds,
                    }
                    for cell in picture.cells
                ],
            }
        )
    return found


def _large_document(contact: ContactSheets) -> list[dict[str, object]]:
    return [
        {
            "ref": large.ref,
            "kind": large.kind,
            "frame": large.frame,
            "seconds": large.seconds,
            "onset_frame": large.onset,
            "path": str(path),
        }
        for large, path in zip(contact.layout.large, contact.large, strict=True)
    ]


def _out_points_document(contact: ContactSheets) -> list[dict[str, object]]:
    return [
        {"join": point.join, "at_s": point.at_s, "ref": point.ref, "frame": point.frame}
        for point in contact.layout.out_points
    ]


def _expanded(judged: JudgedFile) -> str | None:
    return None if judged.entry is None else judged.entry.expanded_prompt


def sheet_document(view: SheetView) -> dict[str, object]:
    contact, sheet = view.contact, view.sheet
    last = None if contact is None else contact.layout.last
    return {
        "plan_id": view.plan_id,
        "request": view.step.id,
        "kind": view.judged.kind,
        "file": str(view.judged.path),
        "sha256": view.judged.sha256,
        "attempt": view.judged.attempt,
        "sheet": sheet.fingerprint,
        "prompt": view.prompt,
        "expanded_prompt": _expanded(view.judged),
        "scan": None if sheet.take is None else sheet.take.scan.as_document(with_times=False),
        "pictures": None if contact is None else _pictures_document(contact),
        "last_frame_large": None if contact is None else str(contact.last_large),
        "last_frame": None
        if last is None
        else {"ref": LAST_REF, "frame": last.frame, "seconds": last.seconds},
        "large_frames": None if contact is None else _large_document(contact),
        "out_points": None if contact is None else _out_points_document(contact),
        "sent_frames": {"first": sheet.sent.first, "last": sheet.sent.last},
        "references": [
            {
                "label": ref.label,
                "source": ref.source,
                "request": ref.request,
                "path": None if ref.path is None else str(ref.path),
                "problem": ref.problem,
                "frames": ref.frames,
            }
            for ref in view.references
        ],
        "notes": list(sheet_notes(view)),
        "found_by_scan": [question_document(each) for each in sheet.presets],
        "prior": prior_document(sheet),
        "questions": [_sheet_question(view, question) for question in sheet.questions],
        "end_state": end_state_document(sheet),
        "held_props": held_document(sheet),
        "subject_box": box_document(view.step),
        "scale_marks": marks_document(sheet),
        "figure_boxes": figures_document(sheet.figures),
        "answer_skeleton": json.loads(answer_skeleton(sheet)),
        "answer_rules": list(answer_rules(sheet)),
    }
