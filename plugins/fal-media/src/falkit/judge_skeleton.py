"""The answer a sheet asks for with every required field of its questions already written out."""

from __future__ import annotations

import json
from collections.abc import Sequence

from falkit.judge_held import HELD_KEY, missing_held
from falkit.judge_prior import ARCHITECTURE_FIELD, CONTACT_FIELD, PRIOR_KEY, fields_of
from falkit.judge_sheet import Sheet, SheetQuestion

_RESULT = "<pass, fail or unverified>"
_EVIDENCE = "<what was seen and where; needed for a fail or unverified>"
_FIX = "<one sentence: what to change, what to keep; needed on a critical or major fail>"
_SIZE = {"observed_ratio": "<a number above 0>", "evidence": "<what was measured>"}
_PRIOR_FIELDS: dict[str, object] = {
    "law": "<one sentence>",
    "sequence": ["<step>"],
    "failures": ["<fault a frame can show>"],
    ARCHITECTURE_FIELD: ["<fixed part with its size>"],
    CONTACT_FIELD: "<cell or large frame of the first touch, or none>",
}


def _entry(question: SheetQuestion, take: bool) -> dict[str, object]:
    if question.scale is not None:
        return dict(_SIZE)
    entry: dict[str, object] = {"result": _RESULT, "evidence": _EVIDENCE, "fix": _FIX}
    if take:
        entry["cells"] = ["<picture.cell, for a fail about movement>"]
    return entry


def skeleton_text(code: str, head: dict[str, object], entries: dict[str, dict[str, object]]) -> str:
    """One JSON object: the sheet code, the `head` blocks, one line for each answer, the summary."""
    lines = ["{", f'  "sheet": {json.dumps(code)},']
    lines += [f"  {json.dumps(key)}: {json.dumps(value)}," for key, value in head.items()]
    lines.append('  "answers": {')
    rows = [f"    {json.dumps(key)}: {json.dumps(value)}" for key, value in entries.items()]
    lines += [f"{row}," for row in rows[:-1]] + rows[-1:]
    lines += ["  },", '  "summary": "<one or two sentences>"', "}"]
    return "\n".join(lines)


def pair_answer_skeleton(code: str, questions: Sequence[SheetQuestion]) -> str:
    """The same for a joint's sheet: evidence first, and the frames a fail shows in."""
    entry: dict[str, object] = {
        "evidence": "<what the A frames show, then what the B frames show>",
        "result": _RESULT,
        "fix": _FIX,
        "frames": ["<A2>", "<B1>"],
    }
    return skeleton_text(code, {}, {question.id: dict(entry) for question in questions})


def answer_skeleton(sheet: Sheet) -> str:
    """The JSON the judge fills in: this sheet's code, its prior fields and one entry for each
    question the judge answers, so no field is guessed from the example."""
    if not isinstance(sheet, Sheet):
        raise ValueError(f"sheet must be a Sheet, got {type(sheet).__name__}")
    take = sheet.layout is not None
    head: dict[str, object] = {}
    if take:
        head[PRIOR_KEY] = {name: _PRIOR_FIELDS[name] for name in fields_of(sheet)}
    if missing_held(sheet) is not None:
        head[HELD_KEY] = "<the state of each held prop in every cell, as the block above asks>"
    entries = {question.id: _entry(question, take) for question in sheet.questions}
    return skeleton_text(sheet.fingerprint, head, entries)
