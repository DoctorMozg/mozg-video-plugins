"""Generated shots against the generator profile: the clip window, the beat price, the arc floor."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot
from dramakit.package_terms import Transition
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted
from dramakit.tolerance import EPSILON, whole_above, whole_below


def window(subject: Subject) -> list[Issue]:
    """A take is asked of the generator in whole seconds inside the clip window; the shot that
    plays a stretch of a longer take is planned at any length.
    """
    generator = subject.generator
    issues: list[Issue] = []
    for index, shot in _generated(subject.package):
        ask = _Ask.of(index, shot)
        if not float(ask.seconds).is_integer():
            issues.append(_part_seconds(ask))
        elif not generator.clip_window.contains(ask.seconds):
            issues.append(_outside(ask, generator))
    return issues


def causal_beats(subject: Subject) -> list[Issue]:
    """A generated shot holds no more causal beats than its seconds pay for at the beat price."""
    generator = subject.generator
    issues: list[Issue] = []
    for index, shot in _generated(subject.package):
        paid = whole_below(shot.asked_s / generator.beat_price_s)
        # A take shorter than the price still holds one beat, as SHT-046 asks every shot for one.
        if len(shot.causal_beats) > max(1, paid):
            issues.append(_overloaded(index, shot, paid, generator))
    return issues


def arc_floor(subject: Subject) -> list[Issue]:
    """Two short generated shots joined continuously, close in subject, that one shot could be.
    Whether the second beat is caused by the first is for the reviewer; the check offers the pair.
    """
    generator = subject.generator
    package = subject.package
    places = {shot.id: index for index, shot in enumerate(package.shots)}
    joins = [
        (first, second)
        for first, second in pairwise(package.timeline.main_line)
        if _is_generated_join(first, second)
    ]
    if not joins:
        raise Unavailable("no two generated shots of one scene join continuously")
    return [
        _cut_arc(places[second.id], first, second, generator)
        for first, second in joins
        if _could_be_one_shot(first, second, generator)
    ]


def _generated(package: Package) -> list[tuple[int, Shot]]:
    return [(listed.position, listed.shot) for listed in generated_shots(package)]


def _subjects(shot: Shot) -> frozenset[str]:
    """Who or what the shot is about: its characters, or its props when it has no character."""
    return frozenset(shot.characters) or frozenset(shot.props)


def _is_generated_join(first: Shot, second: Shot) -> bool:
    joined = second.transition is Transition.CONTINUOUS and first.scene_id == second.scene_id
    return joined and first.makes_request and second.makes_request


def _could_be_one_shot(first: Shot, second: Shot, generator: GeneratorProfile) -> bool:
    together = first.asked_s + second.asked_s
    both_short = max(first.asked_s, second.asked_s) <= generator.arc_link_max_s + EPSILON
    fits = generator.arc_floor_s - EPSILON <= together <= generator.clip_window.high
    return both_short and fits and bool(_subjects(first) & _subjects(second))


@dataclass(frozen=True)
class _Ask:
    """What a generator is asked for a shot: the length, and the field that says it."""

    index: int
    shot: Shot
    seconds: float
    field: str

    @classmethod
    def of(cls, index: int, shot: Shot) -> _Ask:
        field = "planned_s" if shot.take_s is None else "take_s"
        return cls(index, shot, shot.asked_s, field)

    @property
    def path(self) -> str:
        return f"shots[{self.index}].{self.field}"

    @property
    def verb(self) -> str:
        """How the message says the shot asks for its length."""
        return "is planned at" if self.field == "planned_s" else "asks a take of"

    def advice(self, amount: str) -> str:
        """The advice to ask for `amount`, worded for the field that holds the length."""
        if self.field == "take_s":
            return f"Ask a take of {amount} with take_s on {self.shot.id}"
        return f"Plan {self.shot.id} at {amount}"


def _outside(ask: _Ask, generator: GeneratorProfile) -> Issue:
    shot, clip = ask.shot, generator.clip_window
    below = ask.seconds < clip.low
    if below:
        fix = f"{ask.advice(f'{seconds(clip.low)} or more')}, or fold it into the shot beside it."
    else:
        fix = f"{ask.advice(f'{seconds(clip.high)} or less')}, or cut it into shorter shots."
    return Issue(
        ask.path,
        f"Shot {shot.id} {ask.verb} {seconds(ask.seconds)}, {'below' if below else 'above'} "
        f"the {seconds(clip.low)} to {seconds(clip.high)} clip window of {generator.ref}",
        f"{ask.path} is {ask.seconds}; the clip window of {generator.ref} is {num(clip.low)} to "
        f"{num(clip.high)} s",
        FixKind.CREATIVE,
        fix,
    )


def _part_seconds(ask: _Ask) -> Issue:
    below, above = math.floor(ask.seconds), math.ceil(ask.seconds)
    return Issue(
        ask.path,
        f"Shot {ask.shot.id} {ask.verb} {seconds(ask.seconds)}, which is not a whole number of "
        "seconds, and a generator is asked for whole seconds",
        f"{ask.path} is {num(ask.seconds)}; a take is asked of the generator in whole seconds",
        FixKind.CREATIVE,
        f"{ask.advice(f'{seconds(below)} or {seconds(above)}')}.",
    )


def _overloaded(index: int, shot: Shot, paid: int, generator: GeneratorProfile) -> Issue:
    path = f"shots[{index}].causal_beats"
    held = len(shot.causal_beats)
    price = generator.beat_price_s
    ask = _Ask.of(index, shot)
    allowed = max(1, paid)
    longer = whole_above(held * price)
    options = (
        f"Hold {shot.id} to {counted(allowed, 'causal beat')} and give the rest to another shot"
    )
    if generator.clip_window.contains(longer):
        options += (
            f", or ask a take of {seconds(longer)} with take_s"
            if ask.field == "take_s"
            else f", or plan it at {seconds(longer)}"
        )
    length, cost = seconds(ask.seconds), seconds(price)
    quote = (
        f"{path} lists {held}; {ask.field} {ask.seconds} divided by the beat_price_s "
        f"{num(price)} of {generator.ref} allows {paid}"
    )
    if paid < 1:
        limit = f"the 1 every shot may hold, as {length} pays for none at {cost} a beat"
        quote += ", and every shot may hold 1"
    else:
        limit = f"the {paid} that {length} pays for at {cost} a beat"
    return Issue(
        path,
        f"Shot {shot.id} holds {counted(held, 'causal beat')}, more than {limit}",
        quote,
        FixKind.CREATIVE,
        options + ".",
    )


def _cut_arc(index: int, first: Shot, second: Shot, generator: GeneratorProfile) -> Issue:
    path = f"shots[{index}].transition"
    together = first.asked_s + second.asked_s
    shared = ", ".join(sorted(_subjects(first) & _subjects(second)))
    return Issue(
        path,
        f"Shots {first.id} and {second.id} join continuously at {seconds(first.asked_s)} and "
        f"{seconds(second.asked_s)}, {seconds(together)} in all, with {shared} in both; one "
        f"arc cut in two if {second.id} is caused by {first.id}",
        f"{path} is continuous; planned_s {first.asked_s} and {second.asked_s} are each "
        f"within arc_link_max_s {num(generator.arc_link_max_s)} and together reach arc_floor_s "
        f"{num(generator.arc_floor_s)} of {generator.ref}",
        FixKind.CREATIVE,
        f"If {second.id} follows from {first.id}, merge them into one shot of {seconds(together)}; "
        f"if not, make the junction a cut.",
    )
