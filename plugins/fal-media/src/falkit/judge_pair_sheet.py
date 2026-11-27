"""The pair sheet: the two takes of a joint side by side, the earlier one's frames at its out point
and the later one's at its in point, with what the plan says carries across and the questions."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.judge_files import JudgedFile, ReferenceFile
from falkit.judge_pair_frames import PAIR_GAP_S, PairFrame, PairFrames, pair_frames
from falkit.judge_pairs import PairSide, TakePair
from falkit.judge_questions import PairQuestion, Severity, shipped_questions
from falkit.judge_render import question_document
from falkit.judge_sheet import SheetQuestion, prompt_of
from falkit.judge_skeleton import pair_answer_skeleton
from falkit.judge_take_scan import TakeScan
from falkit.plan_model import Step
from falkit.text import one_line, quoted

LOG = logging.getLogger(__name__)

PAIR_PREFIX = "P"
_ORDER: dict[Severity, int] = {"critical": 0, "major": 1, "minor": 2}
_FINGERPRINT_CHARS = 12
_FROM = {
    "left": "from the left",
    "right": "from the right",
    "front": "from the front",
    "back": "from the back",
    "above": "from above",
}
PAIR_ANSWER_EXAMPLE = "\n".join(
    [
        "{",
        '  "sheet": "<the sheet code above>",',
        '  "answers": {',
        '    "P1": {"evidence": "A: two people, one rope; B: two people, one rope",',
        '           "result": "pass"},',
        '    "P2": {"evidence": "A2: the rope in his right hand; B1: the rope in his left hand",',
        '           "result": "fail", "fix": "The rope stays in his right hand.",',
        '           "frames": ["A2", "B1"]},',
        '    "P3": {"evidence": "B1, B2: his hands are out of the frame", "result": "unverified"}',
        "  },",
        '  "summary": "one or two sentences"',
        "}",
    ]
)
PAIR_ANSWER_RULES = (
    "one entry for every question id, and no other id",
    "every answer gives evidence first, a pass included: what the A frames show, then what the "
    "B frames show",
    "result is pass, fail or unverified",
    'a fail names frames: a list of the refs where it shows, such as ["A2", "B1"]',
    "a fail of a critical or major question needs fix: one sentence that says what both takes "
    "must show, as a positive statement",
    "unverified only when one side cannot show it (out of the frame, hidden) or a file cannot be "
    "opened, with the reason",
)


@dataclass(frozen=True)
class ShownTake:
    """The take that stands for one side: its file, its kept scan, its request as sent, and the
    pictures it was made from."""

    judged: JudgedFile
    scan: TakeScan
    step: Step
    references: tuple[ReferenceFile, ...]


@dataclass(frozen=True)
class PairSheet:
    """The questions a joint is asked, with the two takes and the frames that show it."""

    pair: TakePair
    earlier: ShownTake
    later: ShownTake
    frames: PairFrames
    questions: tuple[SheetQuestion, ...]

    @property
    def fingerprint(self) -> str:
        """Changes with the joint, the two takes' prompts, the questions and the frames."""
        sides = [[each.step.id, prompt_of(each.step) or ""] for each in (self.earlier, self.later)]
        questions = [[q.id, q.key, q.ask] for q in self.questions]
        frames = [[each.ref, each.frame] for each in self.frames.all]
        parts = [self.pair.id, self.pair.kind, sides, list(self.pair.carried), questions, frames]
        digest = hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8"))
        return digest.hexdigest()[:_FINGERPRINT_CHARS]

    def by_id(self, question_id: str) -> SheetQuestion | None:
        return next((q for q in self.questions if q.id == question_id), None)


def _numbered(questions: Sequence[PairQuestion], kind: str) -> tuple[SheetQuestion, ...]:
    """Critical first, then major, then minor; the file's order within each weight."""
    ordered = sorted(questions, key=lambda question: _ORDER[question.severity_for(kind)])
    return tuple(
        SheetQuestion(
            id=f"{PAIR_PREFIX}{number}",
            key=question.id,
            severity=question.severity_for(kind),
            tag=question.tag,
            ask=question.ask,
            look_for=question.look_for,
            evidence_required=True,
        )
        for number, question in enumerate(ordered, start=1)
    )


def build_pair_sheet(
    pair: TakePair,
    earlier: ShownTake,
    later: ShownTake,
    questions: Sequence[PairQuestion] | None = None,
) -> PairSheet:
    """The sheet of a joint: its frames from the two kept scans, its questions by the joint kind."""
    if not isinstance(pair, TakePair):
        raise ValueError(f"pair must be a TakePair, got {quoted(pair)}")
    for name, shown in (("earlier", earlier), ("later", later)):
        if not isinstance(shown, ShownTake):
            raise ValueError(f"{name} must be a ShownTake, got {quoted(shown)}")
    asked = shipped_questions().pair if questions is None else tuple(questions)
    if not asked:
        raise ValueError("a pair sheet needs at least one pair question")
    frames = pair_frames(earlier.scan, pair.earlier.at_s, later.scan, pair.later.at_s)
    sheet = PairSheet(pair, earlier, later, frames, _numbered(asked, pair.kind))
    LOG.debug("pair sheet %s for joint %s: %d question(s)", sheet.fingerprint, pair.id, len(asked))
    return sheet


@dataclass(frozen=True)
class PairSheetView:
    """A pair sheet with the paths its frames were drawn to, in the order of `frames.all`."""

    plan_id: str
    sheet: PairSheet
    drawn: tuple[Path, ...]

    def __post_init__(self) -> None:
        shown, given = len(self.sheet.frames.all), len(self.drawn)
        if shown != given:
            raise ValueError(f"the sheet shows {shown} frame(s), but {given} path(s) are given")

    def path_of(self, frame: PairFrame) -> Path:
        return dict(zip(self.sheet.frames.all, self.drawn, strict=True))[frame]


def _role(frame: PairFrame, side: PairSide) -> str:
    point = "out point" if frame.side == "earlier" else "in point"
    if frame.asked_s == side.at_s:
        return f"the {point}"
    way = "before" if frame.side == "earlier" else "after"
    return f"{PAIR_GAP_S:g} s {way} the {point}"


def _side_lines(view: PairSheetView, letter: str, side: PairSide, shown: ShownTake) -> list[str]:
    sheet = view.sheet
    where = "before" if letter == "A" else "after"
    point = "out point" if letter == "A" else "in point"
    request = shown.step.id
    if side.current.id != side.named.id:
        request += f" (drawn again for {side.named.id}, which carries the joint)"
    origin = "not from the ledger" if shown.judged.entry is None else f"try {shown.judged.attempt}"
    lines = [
        f"{where} the joint, take {letter}: request {request}, shot {one_line(side.join.shot)}, "
        f"{point} {side.at_s:.2f} s",
        f"  file: {shown.judged.path} ({origin})",
        f"  prompt: {one_line(prompt_of(shown.step) or 'the request has none')}",
    ]
    frames = sheet.frames.earlier if letter == "A" else sheet.frames.later
    for frame in frames:
        lines.append(
            f"  {frame.ref}  frame {frame.frame}, {frame.seconds:.2f} s: {_role(frame, side)}  "
            f"{view.path_of(frame)}"
        )
    return lines


def _light(side: PairSide) -> str:
    found = side.join.light
    if not found:
        return "not named"
    return "; ".join(f"{one_line(each.source)} {_FROM[each.side]}" for each in found)


def _plan_lines(pair: TakePair) -> list[str]:
    before, after = pair.earlier.join, pair.later.join
    lines = ["the plan at the joint (its own words):"]
    if before.scene == after.scene and before.scene:
        lines.append(f"  scene: {one_line(before.scene)}")
    elif before.scene or after.scene:
        # A continuous joint can carry over into the next scene.
        lines.append(
            f"  scene: A {one_line(before.scene or 'not named')}, "
            f"B {one_line(after.scene or 'not named')}"
        )
    if before.axis or after.axis:
        lines.append(
            "  camera side of the line of action: "
            f"A {before.axis or 'not named'}, B {after.axis or 'not named'}"
        )
    if before.light or after.light:
        lines.append(
            f"  light, as each take's camera sees it: A {_light(pair.earlier)}; "
            f"B {_light(pair.later)}"
        )
    if pair.carried:
        lines += ["  carried across the joint:", *(f"    - {one_line(c)}" for c in pair.carried)]
    if len(lines) == 1:
        lines.append("  nothing besides the two shots")
    return lines


def _reference_lines(letter: str, references: Sequence[ReferenceFile]) -> list[str]:
    if not references:
        return [f"references of take {letter}: none among the inputs"]
    lines = [f"references of take {letter} (pictures it was made from; open each with Read):"]
    for ref in references:
        where = f"request {ref.request}" if ref.request else "local file"
        found = f"NOT FOUND: {ref.problem}" if ref.problem is not None else str(ref.path)
        lines.append(f"  {ref.label}  {ref.source}  ({where})  {found}")
    return lines


def pair_notes(sheet: PairSheet) -> tuple[str, ...]:
    notes: list[str] = []
    if sheet.earlier.judged.path == sheet.later.judged.path:
        notes.append("A and B are two windows of one take, so both sides come from the same file")
    notes += [
        f"take {letter} {ref.label} {ref.source}: {ref.problem}"
        for letter, shown in (("A", sheet.earlier), ("B", sheet.later))
        for ref in shown.references
        if ref.problem
    ]
    return tuple(notes)


def _question_lines(question: SheetQuestion) -> list[str]:
    return [
        f"{question.id}  [{question.severity}]  {question.key}",
        f"  ask: {question.ask}",
        f"  look for: {question.look_for}",
    ]


def _skeleton(sheet: PairSheet) -> str:
    return pair_answer_skeleton(sheet.fingerprint, sheet.questions)


def pair_sheet_text(view: PairSheetView) -> str:
    sheet, pair = view.sheet, view.sheet.pair
    lines = [
        f"pair sheet: joint {pair.id} ({pair.kind}), plan {view.plan_id}",
        f"sheet code: {sheet.fingerprint}",
        *_side_lines(view, "A", pair.earlier, sheet.earlier),
        *_side_lines(view, "B", pair.later, sheet.later),
        "open each frame with Read: the A frames before the joint, then the B frames after it",
        *_plan_lines(pair),
        *_reference_lines("A", sheet.earlier.references),
        *_reference_lines("B", sheet.later.references),
    ]
    notes = pair_notes(sheet)
    if notes:
        lines += ["notes:", *(f"  - {note}" for note in notes)]
    lines += ["", "questions (name what each side shows first, then judge):"]
    for question in sheet.questions:
        lines += _question_lines(question)
    # The judge can only Read, so the session that dispatched it files the reply.
    lines += ["", "answer with one JSON object (the dispatcher saves it):", PAIR_ANSWER_EXAMPLE]
    lines += ["every required field of this sheet, to fill in:", _skeleton(sheet)]
    lines += ["rules:", *(f"  - {rule}" for rule in PAIR_ANSWER_RULES)]
    return "\n".join(lines) + "\n"


def _side_document(view: PairSheetView, side: PairSide, shown: ShownTake) -> dict[str, object]:
    join = side.join
    frames = view.sheet.frames.earlier if join.side == "before" else view.sheet.frames.later
    return {
        "request": shown.step.id,
        "joint_on": side.named.id,
        "shot": join.shot,
        "at_s": join.at_s,
        "scene": join.scene,
        "axis": join.axis,
        "light": None
        if join.light is None
        else [{"source": each.source, "side": each.side} for each in join.light],
        "file": str(shown.judged.path),
        "sha256": shown.judged.sha256,
        "attempt": shown.judged.attempt,
        "prompt": prompt_of(shown.step),
        "frames": [
            {
                "ref": frame.ref,
                "frame": frame.frame,
                "seconds": frame.seconds,
                "role": _role(frame, side),
                "path": str(view.path_of(frame)),
            }
            for frame in frames
        ],
        "references": [
            {
                "label": ref.label,
                "source": ref.source,
                "request": ref.request,
                "path": None if ref.path is None else str(ref.path),
                "problem": ref.problem,
            }
            for ref in shown.references
        ],
    }


def pair_sheet_document(view: PairSheetView) -> dict[str, object]:
    sheet, pair = view.sheet, view.sheet.pair
    return {
        "plan_id": view.plan_id,
        "joint": pair.id,
        "kind": pair.kind,
        "sheet": sheet.fingerprint,
        "earlier": _side_document(view, pair.earlier, sheet.earlier),
        "later": _side_document(view, pair.later, sheet.later),
        "carried": list(pair.carried),
        "notes": list(pair_notes(sheet)),
        "questions": [question_document(question) for question in sheet.questions],
        "answer_skeleton": json.loads(_skeleton(sheet)),
        "answer_rules": list(PAIR_ANSWER_RULES),
    }
