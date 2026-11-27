"""The colour inside each box the judge drew around a person, against that person's reference
pictures: a figure that lost its colour is a failed finding the judge's word cannot clear.

The box holds the whole figure, garment and skin, so a figure with no face in view is measured
too. A reference with too little colour of its own is not compared with: the figure is not
measured, and the answer says so. UNTESTED: the share, and how a box that holds background or
only part of a figure moves it.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from falkit.face_frames import ColourFrame, FrameError, face_frames
from falkit.face_identity import shipped_identity_rules
from falkit.fetch_process import ProcessRunner, ToolError
from falkit.judge_answer import Answer, QuestionAnswer
from falkit.judge_colour import ColourCheck, Region, shipped_colour_check
from falkit.judge_context import JudgeContext
from falkit.judge_figures import Figure
from falkit.judge_files import JudgedFile, reference_files
from falkit.judge_sheet import SheetQuestion, person_references
from falkit.judge_skin import COLOUR_TAG
from falkit.judge_take_colour import MIN_SOURCE, TakeColour
from falkit.media_kinds import PICTURE
from falkit.plan_model import Step

LOG = logging.getLogger(__name__)

KEY = "figure_colour"
MEASURE = "figure colour not measured"


@dataclass(frozen=True)
class FigureLoss:
    """A figure whose colour is a small share of the colour of the picture that shows them."""

    person: str
    label: str
    share: float
    figure: float
    plate: float
    min_share: float

    @property
    def fix(self) -> str:
        return (
            f"Bring back the colours of {self.person}'s figure as in {self.label}: skin, hair "
            "and clothes as saturated as there, not grey or washed out; keep the picture's own "
            "scene and layout"
        )

    @property
    def evidence(self) -> str:
        return (
            f"measured inside the box drawn around {self.person}: the figure holds "
            f"{self.share:.0%} of the colour of {self.label} (mean saturation "
            f"{self.figure:.2f} against {self.plate:.2f}); under {self.min_share:.0%} the colour "
            "counts as lost (a share not yet calibrated)"
        )


@dataclass(frozen=True)
class FigureReport:
    lost: tuple[FigureLoss, ...] = ()
    notes: tuple[str, ...] = ()


class FigureColours:
    """Compares each boxed figure with the most colourful picture the person has."""

    def __init__(self, colour: TakeColour, check: ColourCheck) -> None:
        self._colour = colour
        self._check = check

    def report(
        self,
        frame: ColourFrame,
        figures: Sequence[Figure],
        plates: Mapping[str, Sequence[tuple[str, ColourFrame]]],
    ) -> FigureReport:
        lost: list[FigureLoss] = []
        notes: list[str] = []
        for figure in figures:
            pictures = plates.get(figure.person, ())
            if not pictures:
                notes.append(f"{MEASURE} for {figure.person}: no reference picture of them opens")
                continue
            label, plate = max(
                ((name, self._colour.saturation(each)) for name, each in pictures),
                key=lambda found: found[1],
            )
            if plate <= MIN_SOURCE:
                notes.append(
                    f"{MEASURE} for {figure.person}: {label} has too little colour to compare "
                    f"with (mean saturation {plate:.3f}), so the figure's colour rests on the "
                    "judge's own questions"
                )
                continue
            box = figure.box
            inside = self._colour.saturation(frame, Region(box.x, box.y, box.w, box.h))
            share = inside / plate
            if share < self._check.min_share:
                least = self._check.min_share
                lost.append(FigureLoss(figure.person, label, share, inside, plate, least))
        return FigureReport(tuple(lost), tuple(notes))


def _question(number: int, loss: FigureLoss) -> SheetQuestion:
    return SheetQuestion(
        f"M{number}",
        f"{KEY}:{loss.person}",
        "major",
        COLOUR_TAG,
        f"Does the figure of {loss.person} hold the colour of {loss.label}?",
        "measured inside the box the judge drew",
        fix=loss.fix,
    )


def _picture(path: Path, runner: ProcessRunner) -> ColourFrame | None:
    frames = face_frames(path, runner)
    try:
        return next(frames, None)
    finally:
        frames.close()


def _plates(
    ctx: JudgeContext, step: Step, judged: JudgedFile, names: Sequence[str]
) -> dict[str, list[tuple[str, ColourFrame]]]:
    runner = ctx.sources.runner()
    labels = person_references(ctx.plan, step)
    files = {ref.label: ref for ref in reference_files(ctx.status, step, judged.sent, ctx.uploads)}
    found: dict[str, list[tuple[str, ColourFrame]]] = {}
    for name in names:
        for label in labels.get(name.strip().casefold(), ()):
            ref = files.get(label)
            if ref is None or ref.path is None or ref.problem is not None:
                continue
            frame = _picture(ref.path, runner)
            if frame is not None:
                found.setdefault(name, []).append((label, frame))
    return found


def with_figure_colour(ctx: JudgeContext, judged: JudgedFile, answer: Answer) -> Answer:
    """The answer with a failed finding for each figure that lost its colour, and a note for each
    that could not be measured; unchanged where its sheet asks for no boxes."""
    sheet = answer.sheet
    if not sheet.figures or judged.kind != PICTURE:
        return answer
    if not answer.figures:
        said = "figure boxes were left out, so the colour of the figures was not measured"
        return replace(answer, notes=(*answer.notes, said))
    try:
        frame = _picture(judged.path, ctx.sources.runner())
        plates = _plates(ctx, sheet.step, judged, [each.person for each in answer.figures])
        if frame is None:
            raise FrameError(f"{judged.path.name} gave no frame")
        measure = FigureColours(
            TakeColour(None, shipped_identity_rules(), shipped_colour_check()),
            shipped_colour_check(),
        )
        report = measure.report(frame, answer.figures, plates)
    except (FrameError, ToolError) as error:
        LOG.warning("the figures of %s are not measured: %s", judged.path.name, error)
        unread = f"{MEASURE}: the frames could not be read: {error}"
        return replace(answer, notes=(*answer.notes, unread))
    taken = sum(each.question.id.startswith("M") for each in answer.entries)
    entries = tuple(
        QuestionAnswer(
            _question(taken + number, loss),
            "fail",
            "major",
            loss.evidence,
            loss.fix,
        )
        for number, loss in enumerate(report.lost, start=1)
    )
    LOG.info("%d figure(s) of %s lost their colour", len(entries), judged.path.name)
    return replace(
        answer, entries=(*answer.entries, *entries), notes=(*answer.notes, *report.notes)
    )
