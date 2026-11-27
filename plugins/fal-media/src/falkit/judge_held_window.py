"""Every frame between a cell where a held prop is in hand and the next, where it is not."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from falkit.judge_answer import Answer, QuestionAnswer
from falkit.judge_held import HeldState, HeldTrack, read_states
from falkit.judge_layout import CELLS, MAX_WINDOWS, Cell, LastFrame, Layout, Picture
from falkit.judge_questions import JudgeQuestions, shipped_questions
from falkit.judge_sheet import Sheet, SheetQuestion
from falkit.ledger_cli_write import Refusal
from falkit.text import quoted

LOG = logging.getLogger(__name__)

WINDOW_KEY = "held_window"
POP_KEY = "prop_pops:held"
_QUESTION = "prop_pops"
_TOP_KEYS = ("sheet", WINDOW_KEY, "summary")
# A prop the judge saw in hand, then lost in the next cell: the frames between are worth a look.
_LOST: frozenset[str] = frozenset({"empty", "unseen"})
_CODE_CHARS = 12


@dataclass(frozen=True)
class HeldGap:
    """A held prop in hand at one cell and out of sight or out of the hand at the next."""

    prop: str
    holder: str
    held_ref: str
    held_frame: int
    lost_ref: str
    lost_frame: int


@dataclass(frozen=True)
class HeldWindow:
    gap: HeldGap
    picture: Picture


@dataclass(frozen=True)
class HeldWindows:
    """The window pictures of a take's sheet; the code ties an answer to the frames it saw."""

    sheet_code: str
    windows: tuple[HeldWindow, ...]
    # The gaps past the most windows a sheet may hold, which nobody is asked about.
    left_out: int = 0

    @property
    def code(self) -> str:
        frames = [[w.gap.prop, [cell.frame for cell in w.picture.cells]] for w in self.windows]
        body = json.dumps([self.sheet_code, frames], ensure_ascii=False)
        return hashlib.sha256(body.encode("utf-8")).hexdigest()[:_CODE_CHARS]

    @property
    def refs(self) -> tuple[str, ...]:
        return tuple(cell.ref for each in self.windows for cell in each.picture.cells)


@dataclass(frozen=True)
class HeldPop:
    """A frame of a window where the hand is empty and no earlier frame showed the prop go."""

    gap: HeldGap
    cell: Cell


def _frame_of(layout: Layout, ref: str) -> int:
    found = layout.locate(ref)
    if not isinstance(found, Cell | LastFrame):
        raise ValueError(f"{ref} is no cell of the layout")
    return found.frame


def held_gaps(tracks: Sequence[HeldTrack], layout: Layout) -> tuple[HeldGap, ...]:
    """Each place where a track goes from held to empty or unseen, in the order of the take."""
    found: list[HeldGap] = []
    for track in tracks:
        for (held_ref, before), (lost_ref, after) in pairwise(track.states):
            if before == "held" and after in _LOST:
                held_frame, lost_frame = _frame_of(layout, held_ref), _frame_of(layout, lost_ref)
                found.append(
                    HeldGap(track.prop, track.holder, held_ref, held_frame, lost_ref, lost_frame)
                )
    return tuple(sorted(found, key=lambda gap: gap.held_frame))


def _frames(first: int, last: int) -> list[int]:
    """Every frame from the one to the other, or a grid's worth spread evenly between them."""
    if last - first + 1 <= CELLS:
        return list(range(first, last + 1))
    step = (last - first) / (CELLS - 1)
    return list(dict.fromkeys(first + round(place * step) for place in range(CELLS)))


def plan_windows(sheet: Sheet, tracks: Sequence[HeldTrack]) -> HeldWindows:
    """A picture of consecutive frames for each gap, numbered after the sheet's own pictures."""
    if sheet.take is None:
        raise ValueError(f"{sheet.step.id} is no take, so it has no frames between cells")
    layout, times = sheet.take.layout, sheet.take.scan.times
    gaps = held_gaps(tracks, layout)
    windows: list[HeldWindow] = []
    for number, gap in enumerate(gaps[:MAX_WINDOWS], start=len(layout.pictures) + 1):
        frames = _frames(gap.held_frame, gap.lost_frame)
        cells = tuple(
            Cell(number, place, frame, times[frame - 1])
            for place, frame in enumerate(frames, start=1)
        )
        windows.append(HeldWindow(gap, Picture(number, "window", cells)))
    left_out = max(len(gaps) - MAX_WINDOWS, 0)
    if left_out:
        LOG.warning(
            "%s: %d held gap(s) past %d are not asked", sheet.step.id, left_out, MAX_WINDOWS
        )
    return HeldWindows(sheet.fingerprint, tuple(windows), left_out)


def read_window(
    windows: HeldWindows, document: object
) -> tuple[tuple[tuple[str, HeldState], ...], ...]:
    """The states of every window, in order; a refusal names every fault of the answer."""
    if not isinstance(document, Mapping):
        raise Refusal(f"the window answer must be a JSON object, got {quoted(document)}")
    problems: list[str] = []
    extra = sorted(str(key) for key in document if key not in _TOP_KEYS)
    if extra:
        problems.append(f"the window answer has fields nobody reads: {', '.join(extra)}")
    if document.get("sheet") != windows.code:
        problems.append(
            f"the window answer is for sheet {quoted(document.get('sheet'))}, and this window "
            f"sheet is {windows.code}: print it again from the same answer"
        )
    raw = document.get(WINDOW_KEY)
    found: list[tuple[tuple[str, HeldState], ...]] = []
    if not isinstance(raw, Mapping):
        problems.append(f"{WINDOW_KEY} must be an object of cells and states, got {quoted(raw)}")
    else:
        stray = [str(ref) for ref in raw if ref not in windows.refs]
        if stray:
            problems.append(f"{WINDOW_KEY} names {', '.join(stray)}, which no window shows")
        for each in windows.windows:
            refs = tuple(cell.ref for cell in each.picture.cells)
            mine = {ref: raw[ref] for ref in refs if ref in raw}
            where = f"{WINDOW_KEY} picture {each.picture.number}"
            found.append(read_states(mine, refs, where, problems))
    if problems:
        LOG.warning("the window answer is refused: %d problem(s)", len(problems))
        raise Refusal(f"the window answer is refused: {'; '.join(problems)}")
    return tuple(found)


def held_pops(
    windows: HeldWindows, states: Sequence[tuple[tuple[str, HeldState], ...]]
) -> tuple[HeldPop, ...]:
    """The first empty frame of each window that no frame of letting go comes before."""
    found: list[HeldPop] = []
    for each, seen in zip(windows.windows, states, strict=True):
        cells = {cell.ref: cell for cell in each.picture.cells}
        for ref, state in seen:
            if state == "let_go":
                break
            if state == "empty":
                found.append(HeldPop(each.gap, cells[ref]))
                break
    return tuple(found)


def _pop_question(number: int, pop: HeldPop, questions: JudgeQuestions) -> SheetQuestion:
    shipped = next(each for each in questions.questions if each.id == _QUESTION)
    gap = pop.gap
    return SheetQuestion(
        f"H{number}",
        POP_KEY,
        shipped.severity,
        shipped.tag,
        f"The {gap.prop} leaves {gap.holder}'s hand empty at frame {pop.cell.frame} with no "
        "frame showing it let go",
        "followed frame by frame between the cells where the held-prop track lost it",
        timed=True,
    )


def pop_answers(
    pops: Sequence[HeldPop], questions: JudgeQuestions | None = None
) -> tuple[QuestionAnswer, ...]:
    """Each pop as a failed answer the judge's word cannot clear, placed at its frame."""
    catalogue = shipped_questions() if questions is None else questions
    found: list[QuestionAnswer] = []
    for number, pop in enumerate(pops, start=1):
        question = _pop_question(number, pop, catalogue)
        gap, cell = pop.gap, pop.cell
        evidence = (
            f"{gap.prop} held at {gap.held_ref}; at frame {cell.frame} ({cell.seconds:.2f} s, "
            f"{cell.ref}) {gap.holder}'s hand is empty, and no frame shows it let go"
        )
        fix = f"Keep the {gap.prop} in {gap.holder}'s hand from the first frame to the last."
        found.append(
            QuestionAnswer(
                question,
                "fail",
                question.severity,
                evidence,
                fix,
                cells=(cell.ref,),
                from_s=cell.seconds,
            )
        )
    return tuple(found)


def with_window(
    answer: Answer, windows: HeldWindows, states: Sequence[tuple[tuple[str, HeldState], ...]]
) -> Answer:
    """The answer keeping the window's states, with a failed entry for each pop it shows."""
    pops = held_pops(windows, states)
    LOG.info("%s: %d held prop pop(s) in the windows", answer.sheet.step.id, len(pops))
    seen = tuple(pair for each in states for pair in each)
    return replace(answer, entries=(*answer.entries, *pop_answers(pops)), held_window=seen)
