"""The voice of a lip-sync shot against the length of the shot and the lip-sync cap."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.pacing import speaking_seconds, spoken_words
from dramakit.package import NarrationLine, Package, Shot
from dramakit.package_terms import DeliveryMode, Origin
from dramakit.profiles import GeneratorProfile
from dramakit.subject import Subject, Unavailable
from dramakit.text import clipped, counted
from dramakit.tolerance import EPSILON, whole_above

LOG = logging.getLogger(__name__)

# How much of the list of lines a quote spells out.
_LIST_LIMIT = 120

# A line of the narration with the place it has in the list.
_Placed = tuple[int, NarrationLine]


class _Spoken(NamedTuple):
    """One lip-sync line, the seconds it takes and where that number comes from."""

    place: int
    length_s: float
    basis: str

    def listed(self) -> str:
        return f"narration[{self.place}] {seconds(self.length_s)} ({self.basis})"


class Sitting(NamedTuple):
    """A generated shot with the lip-sync lines of the narration that sit in it."""

    place: int
    shot: Shot
    lines: list[_Placed]


class _Bound(NamedTuple):
    """The tighter of the two limits on the voice of a shot: the shot itself or the cap."""

    length_s: float
    text: str


def lipsync_cap(subject: Subject) -> list[Issue]:
    """The lip-sync voice of a generated shot fits inside the shot and the lip-sync cap.
    The continuation tail is a video reference, not audio, so it does not shorten the voice.
    """
    generator = subject.generator
    issues: list[Issue] = []
    for index, shot, lines in sitting_voices(subject.package):
        spoken = [_spoken(subject, placed) for placed in lines]
        issue = _issue(generator, index, shot, spoken)
        if issue is not None:
            issues.append(issue)
    return issues


def sitting_voices(package: Package) -> list[Sitting]:
    """The generated shots that hold a lip-sync line, in list order; with none there is no voice
    to judge, and the check that asked is skipped.
    """
    by_shot = _lip_sync_lines(package.narration)
    sitting = [
        Sitting(index, shot, by_shot[shot.id])
        for index, shot in enumerate(package.shots)
        if shot.origin is Origin.GENERATED and shot.id in by_shot
    ]
    if not sitting:
        raise Unavailable(
            "no lip-sync line sits in a generated shot of the package, so no voice can be judged"
        )
    return sitting


def _lip_sync_lines(narration: Sequence[NarrationLine]) -> dict[str, list[_Placed]]:
    by_shot: dict[str, list[_Placed]] = defaultdict(list)
    for index, line in enumerate(narration):
        if line.delivery_mode is DeliveryMode.LIP_SYNC:
            by_shot[line.shot_id].append((index, line))
    return by_shot


def _spoken(subject: Subject, placed: _Placed) -> _Spoken:
    index, line = placed
    if line.measured_duration_s is not None:
        return _Spoken(index, line.measured_duration_s, "measured_duration_s")
    if line.est_duration_s is not None:
        return _Spoken(index, line.est_duration_s, "est_duration_s")
    try:
        tempo = subject.voice.tempo.number
    except Unavailable as reason:
        raise Unavailable(f"narration[{index}] has no est_duration_s, and {reason}") from reason
    words = spoken_words(line.tts_text or line.text)
    LOG.debug("budget.lipsync_cap: narration[%d] has no est_duration_s, timed by its words", index)
    basis = f"{counted(words, 'word')} at {num(tempo)} words per second"
    return _Spoken(index, speaking_seconds(words, tempo), basis)


def _issue(
    generator: GeneratorProfile, index: int, shot: Shot, spoken: Sequence[_Spoken]
) -> Issue | None:
    voice = sum(each.length_s for each in spoken)
    bound = _bound(generator, shot)
    if voice <= bound.length_s + EPSILON:
        return None
    path = f"shots[{index}].planned_s"
    listing = clipped("; ".join(each.listed() for each in spoken), _LIST_LIMIT)
    return Issue(
        path,
        f"The lip-sync voice of shot {shot.id} runs {seconds(voice)}, past the {bound.text}",
        f"{path} is {num(shot.planned_s)} and the lip-sync cap of {generator.ref} is "
        f"{num(generator.lipsync_cap_s)}; the lip-sync lines of {shot.id} run {num(voice)} s: "
        f"{listing}",
        FixKind.CREATIVE,
        _advice(generator, shot, voice, bound),
    )


def _bound(generator: GeneratorProfile, shot: Shot) -> _Bound:
    cap = generator.lipsync_cap_s
    if shot.planned_s <= cap:
        return _Bound(shot.planned_s, f"{seconds(shot.planned_s)} of the shot")
    return _Bound(cap, f"{seconds(cap)} lip-sync cap of {generator.ref}")


def _advice(generator: GeneratorProfile, shot: Shot, voice: float, bound: _Bound) -> str:
    cut = f"Cut the lip-sync voice of {shot.id} to {seconds(bound.length_s)} or less"
    needed = whole_above(voice)
    # A longer shot may pass the cap itself: only the voice has to stay under it.
    if voice <= generator.lipsync_cap_s + EPSILON and needed <= generator.clip_window.high:
        return f"{cut}, or plan the shot at {needed} s."
    return f"{cut}, or give part of it to another shot."
