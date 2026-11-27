"""The held props' window sheet of a take, and its answer added to the take's record."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from falkit.fetch_process import ProcessRunner
from falkit.judge_answer import Answer
from falkit.judge_contact import prepare_folder, render_windows
from falkit.judge_held import HELD_KEY, state_lines
from falkit.judge_held_window import (
    WINDOW_KEY,
    HeldWindow,
    HeldWindows,
    plan_windows,
    read_window,
    with_window,
)
from falkit.ledger_cli_write import Refusal

LOG = logging.getLogger(__name__)


def held_windows(answer: Answer) -> HeldWindows:
    """The windows of a take's answer, refused where the answer has no held track."""
    if answer.sheet.take is None or not answer.held:
        raise Refusal(
            f"the window sheet follows the {HELD_KEY} of a take's answer, and this answer has none"
        )
    return plan_windows(answer.sheet, answer.held)


def _picture_lines(each: HeldWindow, path: Path) -> list[str]:
    gap, cells = each.gap, each.picture.cells
    frames = ", ".join(f"{cell.ref} f{cell.frame}" for cell in cells)
    return [
        f"picture {each.picture.number}: {path}",
        f"  {gap.prop}, held by {gap.holder}: held at cell {gap.held_ref}, not in hand at "
        f"{gap.lost_ref}; frames {cells[0].frame} to {cells[-1].frame}, "
        f"{cells[0].seconds:.2f} s to {cells[-1].seconds:.2f} s",
        f"  cells left to right, row by row: {frames}",
    ]


def window_text(windows: HeldWindows, files: tuple[Path, ...], step_id: str) -> str:
    """What the judge reads to say where the prop is in every frame of each window."""
    first = windows.windows[0].picture.cells[0].ref
    example = {"sheet": windows.code, WINDOW_KEY: {first: "held"}, "summary": "..."}
    lines = [
        f"held window sheet {windows.code} of {step_id}",
        "the held-props track lost a prop between two cells; each picture shows every frame "
        "between them, or twelve spread evenly when there are more",
    ]
    for each, path in zip(windows.windows, files, strict=True):
        lines += _picture_lines(each, path)
    if windows.left_out:
        lines.append(f"{windows.left_out} more gap(s) are past the most windows a sheet holds")
    lines += [
        "for every cell of every picture, one of:",
        *state_lines("  "),
        "judge each frame on its own, by what that frame shows; a hand blurred by motion is "
        "unseen, and a cell is never filled in from the cells around it",
        f"answer with the JSON object only, every cell named: {json.dumps(example)}",
    ]
    return "\n".join(lines) + "\n"


def window_sheet(video: Path, answer: Answer, folder: Path | None, runner: ProcessRunner) -> str:
    """Draws the windows of the answer's held track, or says that none is needed."""
    windows = held_windows(answer)
    step_id = answer.sheet.step.id
    if not windows.windows:
        LOG.info("%s: the held track loses no prop between cells", step_id)
        return (
            f"no held prop of {step_id} leaves the hand between two cells: record the answer "
            "without --window-answer\n"
        )
    pictures = [each.picture for each in windows.windows]
    files = render_windows(video, pictures, prepare_folder(folder), runner)
    return window_text(windows, files, step_id)


def held_checked(answer: Answer, window: object | None, command: str) -> Answer:
    """The answer with the window's pops added; refused where a window is due and not given."""
    if answer.sheet.take is None or not answer.held:
        if window is not None:
            raise Refusal(f"--window-answer follows a {HELD_KEY}, and this answer has none")
        return answer
    windows = plan_windows(answer.sheet, answer.held)
    if not windows.windows:
        if window is not None:
            raise Refusal(
                "the held track loses no prop between cells, so leave --window-answer out"
            )
        return answer
    if window is None:
        gaps = ", ".join(f"{each.gap.prop} after {each.gap.held_ref}" for each in windows.windows)
        raise Refusal(
            f"the held track loses {gaps}: print the window sheet with `{command}`, have the "
            "judge answer it, and record again with --window-answer FILE"
        )
    return with_window(answer, windows, read_window(windows, window))
