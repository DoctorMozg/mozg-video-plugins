"""Where in a take the judge says a fault is: cells of the sheet's pictures, and the first frame."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from falkit.judge_layout import LAST_REF, Layout
from falkit.judge_sheet import Sheet, SheetQuestion
from falkit.text import quoted


@dataclass(frozen=True)
class Placed:
    """The cells an entry names and the seconds they lie at; `to_s` only for a span."""

    cells: tuple[str, ...] = ()
    from_s: float | None = None
    to_s: float | None = None
    in_first_frame: bool = False


def _cells(layout: Layout, name: str, value: object) -> tuple[Placed, list[str]]:
    if not isinstance(value, list) or not value or not all(isinstance(ref, str) for ref in value):
        return Placed(), [
            f'{name} cells must be a non-empty list of texts like "2.5", picture.cell as the '
            f"legend lists them, got {quoted(value)}"
        ]
    refs = tuple(dict.fromkeys(str(ref) for ref in value))
    found = [layout.locate(ref) for ref in refs]
    missing = [ref for ref, cell in zip(refs, found, strict=True) if cell is None]
    if missing:
        return Placed(), [
            f"{name} cells names {', '.join(quoted(ref) for ref in missing)}, which is not a cell "
            f"of this sheet: write picture.cell as the legend lists them (pictures 1 to "
            f"{len(layout.pictures)}, cells 1 to 12), or {LAST_REF} for the large last frame"
        ]
    seconds = [cell.seconds for cell in found if cell is not None]
    first, last = min(seconds), max(seconds)
    return Placed(refs, first, None if first == last else last), []


def _first_frame(sheet: Sheet, name: str, flag: object, result: str) -> tuple[bool, list[str]]:
    if flag is None:
        return False, []
    if not isinstance(flag, bool):
        return False, [f"{name} in_first_frame must be true or false, got {quoted(flag)}"]
    if not flag:
        return False, []
    if sheet.layout is None:
        return False, [
            f"{name} in_first_frame is for the questions of a take: a picture has no first frame, "
            "so write false or leave it out"
        ]
    if result != "fail":
        return False, [
            f"{name} in_first_frame goes only with a failed question; this one is {result}"
        ]
    if sheet.sent.first is None:
        return False, [
            f"{name} in_first_frame: no first frame was sent with this take, so there is none "
            "that shows the fault; write false or leave it out"
        ]
    return flag, []


def read_placed(
    sheet: Sheet, question: SheetQuestion, raw: Mapping[str, object], result: str
) -> tuple[Placed, list[str]]:
    """The cells and the first-frame flag of one entry, with every fault named by what to write."""
    name = question.id
    problems: list[str] = []
    placed = Placed()
    value = raw.get("cells")
    layout = sheet.layout
    if value is not None and layout is None:
        problems.append(
            f"{name} names cells, but only the sheet of a take has them: leave cells out"
        )
    elif value is not None and layout is not None:
        placed, found = _cells(layout, name, value)
        problems += found
    flag, found = _first_frame(sheet, name, raw.get("in_first_frame"), result)
    problems += found
    return Placed(placed.cells, placed.from_s, placed.to_s, flag), problems
