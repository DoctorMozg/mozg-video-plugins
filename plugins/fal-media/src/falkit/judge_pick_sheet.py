"""The pick sheet: two passed takes of a key request side by side, asked which serves the shot
better. The same two takes go out in both orders, so a pick that follows the order shows."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from falkit.judge_contact import ContactSheets
from falkit.judge_files import JudgedFile
from falkit.judge_sheet import prompt_of
from falkit.plan_model import Step
from falkit.text import one_line, quoted

LOG = logging.getLogger(__name__)

Pick = Literal["first", "second", "either"]
PICKS: tuple[Pick, ...] = get_args(Pick)
# Order 1 shows the earlier try first, order 2 the later one.
ORDERS = (1, 2)
_CODE_CHARS = 12
_KEY_MEANS = {
    "opening": "the shot that opens the piece",
    "turn": "the shot the piece turns on",
    "ending": "the shot that ends the piece",
}
ASK = (
    "Both takes passed the physical judge, so faults are not the question here. Which take "
    "serves this shot better: the one that shows what the prompt asks more fully and more "
    "clearly, with the stronger frame and the more telling movement? Answer either when neither "
    "is clearly better."
)
PICK_ANSWER_EXAMPLE = "\n".join(
    [
        "{",
        '  "sheet": "<the sheet code above>",',
        '  "pick": "first",',
        '  "why": "one sentence: what the picked take shows that the other does not"',
        "}",
    ]
)
PICK_ANSWER_RULES = (
    "pick is first, second or either",
    "either when neither take serves the shot clearly better, or when a picture cannot be opened",
    "why is one sentence that names what tells the two takes apart; either gives one too",
)


@dataclass(frozen=True)
class PickTake:
    """A passed take of the request, with the pictures drawn of it."""

    judged: JudgedFile
    pictures: ContactSheets

    @property
    def paths(self) -> tuple[Path, ...]:
        """Its grids and windows, its large frames, then its last frame, as they are opened."""
        drawn = self.pictures
        return (*drawn.pictures, *drawn.large, drawn.last_large)


@dataclass(frozen=True)
class PickSheet:
    """One order of the two takes: `first` is shown before `second`."""

    plan_id: str
    step: Step
    order: int
    first: PickTake
    second: PickTake

    @property
    def shot(self) -> str:
        return self.step.links.shot_id or self.step.id

    @property
    def code(self) -> str:
        takes = [(each.judged.sha256, each.judged.attempt) for each in (self.first, self.second)]
        return sheet_code(self.plan_id, self.step, self.order, takes)


def sheet_code(
    plan_id: str, step: Step, order: int, takes: Sequence[tuple[str, int | None]]
) -> str:
    """Changes with the request, its prompt, the question and which take, by its bytes and its
    try, is shown first; an answer is checked against it without drawing the pictures again."""
    shot = step.links.shot_id or step.id
    parts = [plan_id, step.id, shot, step.key, prompt_of(step), ASK, order]
    digest = hashlib.sha256(json.dumps([*parts, [list(take) for take in takes]]).encode("utf-8"))
    return digest.hexdigest()[:_CODE_CHARS]


def pick_sheets(
    plan_id: str, step: Step, takes: tuple[PickTake, PickTake]
) -> tuple[PickSheet, ...]:
    """The two orders of the takes: the earlier try first, then the later one first."""
    if not isinstance(step, Step) or step.key is None:
        raise ValueError(f"step must be a key request, got {quoted(step)}")
    if len(takes) != 2 or not all(isinstance(each, PickTake) for each in takes):
        raise ValueError(f"takes must be two PickTakes, got {quoted(takes)}")
    if takes[0].judged.sha256 == takes[1].judged.sha256:
        raise ValueError("the two takes are the same file, so there is nothing to pick between")
    earlier, later = sorted(takes, key=lambda each: each.judged.attempt or 0)
    sheets = (
        PickSheet(plan_id, step, ORDERS[0], earlier, later),
        PickSheet(plan_id, step, ORDERS[1], later, earlier),
    )
    LOG.debug("pick sheets %s and %s for %s", sheets[0].code, sheets[1].code, step.id)
    return sheets


def premise_lines(step: Step) -> list[str]:
    """What the shot is to show, in the plan's own words."""
    key = step.key or ""
    lines = [
        f"  key: {key}, {_KEY_MEANS.get(key, 'a key shot')}",
        f"  prompt: {one_line(prompt_of(step) or 'the request has none')}",
    ]
    if step.premise:
        lines.append(f"  what generators get wrong in it: {', '.join(step.premise)}")
    return lines


def _take_lines(name: str, take: PickTake) -> list[str]:
    length = take.judged.duration_s
    lasts = "" if length is None else f", {length:.2f} s"
    return [f"{name} take{lasts}:", *(f"  {path}" for path in take.paths)]


def pick_sheet_text(sheet: PickSheet) -> str:
    lines = [
        f"pick sheet {sheet.order} of {len(ORDERS)}: shot {one_line(sheet.shot)}, "
        f"request {sheet.step.id}, plan {sheet.plan_id}",
        f"sheet code: {sheet.code}",
        "the shot (the plan's own words):",
        *premise_lines(sheet.step),
        "open every picture with Read: grids of frames read row by row, windows around a cut or "
        "a flash, the frames drawn large, and the last frame large",
        *_take_lines("first", sheet.first),
        *_take_lines("second", sheet.second),
        "",
        f"question: {ASK}",
        "",
        "answer with one JSON object (the dispatcher saves it):",
        PICK_ANSWER_EXAMPLE,
        "rules:",
        *(f"  - {rule}" for rule in PICK_ANSWER_RULES),
    ]
    return "\n".join(lines) + "\n"


def _take_document(take: PickTake) -> dict[str, object]:
    judged = take.judged
    return {
        "attempt": judged.attempt,
        "tool_use_id": None if judged.entry is None else judged.entry.tool_use_id,
        "file": str(judged.path),
        "sha256": judged.sha256,
        "seconds": judged.duration_s,
        "pictures": [str(path) for path in take.paths],
    }


def pick_sheet_document(sheet: PickSheet) -> dict[str, object]:
    return {
        "sheet": sheet.code,
        "order": sheet.order,
        "plan_id": sheet.plan_id,
        "request": sheet.step.id,
        "shot": sheet.shot,
        "key": sheet.step.key,
        "prompt": prompt_of(sheet.step),
        "premise": list(sheet.step.premise),
        "first": _take_document(sheet.first),
        "second": _take_document(sheet.second),
        "ask": ASK,
        "answer_rules": list(PICK_ANSWER_RULES),
    }
