"""The runs in a shot plan: of one camera size (any size for SHT-008, the close sizes for
SHT-009) and of one length (SHT-072)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Final

from dramakit.findings import FixKind, Issue
from dramakit.package import Shot
from dramakit.plan_shots import size_of
from dramakit.shot_list import ListedShot, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.text import counted, folded, shown
from dramakit.tolerance import EPSILON
from dramakit.validate import require_positive, require_whole

LOG = logging.getLogger(__name__)

# Two shots of one length are a pair; a third in a row makes the cut tick at one beat. UNTESTED
# as the point where a viewer hears the beat.
SAME_LENGTH_RUN: Final = 2

# Names the class of shots a run is made of; a shot of no class (None) ends the run before it.
RunClass = Callable[[Shot], str | None]


@dataclass(frozen=True)
class Run:
    """Shots that follow each other in play order and belong to one class; there are more than
    `limit` of them.
    """

    members: tuple[ListedShot, ...]
    limit: int

    @property
    def over(self) -> ListedShot:
        """The first shot that makes the run longer than the limit."""
        return self.members[self.limit]

    @property
    def span(self) -> str:
        first, last = self.members[0].shot.id, self.members[-1].shot.id
        return f"from {shown(first)} to {shown(last)} in play order"

    @property
    def sizes(self) -> tuple[str, ...]:
        named = (size_of(member.picture.shot) for member in self.members)
        return tuple(dict.fromkeys(size for size in named if size is not None))


@dataclass(frozen=True)
class Wording:
    """What an issue says about a run: the message, the condition that was checked, the advice."""

    message: str
    condition: str
    advice: str


def runs_over(played: Sequence[ListedShot], run_class: RunClass, limit: int) -> list[Run]:
    """The runs longer than `limit`; a shot the class does not name is not part of any run."""
    require_whole(limit, "the limit of a run", least=1)
    classed = (
        (name, tuple(group)) for name, group in groupby(played, lambda p: run_class(p.picture.shot))
    )
    runs = [members for name, members in classed if name is not None]
    long = [Run(members, limit) for members in runs if len(members) > limit]
    LOG.debug("%d of %d runs in %d shots exceed %d", len(long), len(runs), len(played), limit)
    return long


def same_size_runs(subject: Subject) -> list[Issue]:
    """SHT-008: no more shots in a row than the family allows keep the same camera size."""
    played = _sized_plan(subject)
    limit = subject.params.same_size_run
    family = subject.brief.family
    return [
        _issue(
            run,
            Wording(
                message=f"{counted(len(run.members), 'shot')} in a row keep the size "
                f"{shown(run.sizes[0])}; the {family} family allows {limit}.",
                condition=f"is {shown(run.sizes[0])}",
                advice=f"a size other than {shown(run.sizes[0])}",
            ),
        )
        for run in runs_over(played, size_of, limit)
    ]


def close_up_runs(subject: Subject) -> list[Issue]:
    """SHT-009: no more close-ups in a row than the family allows; a medium close-up is not one."""
    played = _sized_plan(subject)
    limit = subject.params.close_up_run
    family = subject.brief.family
    close = frozenset(folded(word) for word in subject.catalog.families.camera.close_sizes)
    close_words = ", ".join(map(shown, sorted(close)))

    def run_class(shot: Shot) -> str | None:
        return "close" if size_of(shot) in close else None

    return [
        _issue(
            run,
            Wording(
                message=f"{counted(len(run.members), 'close-up')} in a row "
                f"({', '.join(map(shown, run.sizes))}); the {family} family allows {limit}.",
                condition=f"is a close size ({close_words})",
                advice="a size that is not a close one",
            ),
        )
        for run in runs_over(played, run_class, limit)
    ]


def length_runs(played: Sequence[ListedShot], frame: float, limit: int) -> list[Run]:
    """The stretches of more than `limit` shots in a row whose planned lengths lie within one
    `frame` of each other, since a cut lands on a frame and finer differences are not on screen.
    Each stretch goes on as far as it can, and the next one starts after it.
    """
    require_positive(frame, "the frame of a length run")
    require_whole(limit, "the limit of a run", least=1)
    runs: list[Run] = []
    start = 0
    for end in range(len(played)):
        while _spread(played[start : end + 1]) > frame + EPSILON:
            start += 1
        goes_on = end + 1 < len(played) and _spread(played[start : end + 2]) <= frame + EPSILON
        if end - start + 1 > limit and not goes_on:
            runs.append(Run(tuple(played[start : end + 1]), limit))
            start = end + 1
    LOG.debug("%d runs of one length over %d in %d shots", len(runs), limit, len(played))
    return runs


def same_length_run(subject: Subject) -> list[Issue]:
    """SHT-072: no more than two shots in a row last the same, to one frame of the generator."""
    played = main_line(subject.package)
    if len(played) <= SAME_LENGTH_RUN:
        raise Unavailable(
            f"the main line holds {counted(len(played), 'shot')}, too few for a run of "
            f"{SAME_LENGTH_RUN + 1}"
        )
    frame = frame_s(subject)
    return [_length_issue(run, frame) for run in length_runs(played, frame, SAME_LENGTH_RUN)]


def _length_issue(run: Run, frame: float) -> Issue:
    lengths = ", ".join(f"{member.shot.planned_s:g} s" for member in run.members)
    over = run.over
    return Issue(
        path=f"{over.path}.planned_s",
        message=f"{counted(len(run.members), 'shot')} in a row last the same to one frame "
        f"({lengths}), so the cut ticks at one beat.",
        quote=f"shots[].planned_s is {lengths} {run.span}; lengths within one frame "
        f"({frame:.4g} s) count as one, and at most {run.limit} in a row",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Give {shown(over.shot.id)} the length its beat needs, longer or shorter, "
        f"so the run stops at {run.limit}.",
    )


def _spread(members: Sequence[ListedShot]) -> float:
    lengths = [member.shot.planned_s for member in members]
    return max(lengths) - min(lengths)


def _sized_plan(subject: Subject) -> list[ListedShot]:
    played = main_line(subject.package)
    if not any(size_of(each.picture.shot) for each in played):
        raise Unavailable("no shot of the plan names a camera size")
    return played


def _issue(run: Run, wording: Wording) -> Issue:
    # A shot that shows a window of a take has the size of the shot that makes the take.
    picture = run.over.picture
    over = shown(picture.shot.id)
    if picture is not run.over:
        over += f", which {shown(run.over.shot.id)} shows again,"
    return Issue(
        path=f"shots[{picture.position}].camera.size",
        message=wording.message,
        quote=f"shots[].camera.size {wording.condition} {run.span}; at most {run.limit} in a row",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Give {over} {wording.advice}, so the run stops at {run.limit}.",
    )
