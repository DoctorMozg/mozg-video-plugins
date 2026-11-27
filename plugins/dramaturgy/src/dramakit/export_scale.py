"""The size sentences of a picture: the size of a prop in centimetres, and then in the body of a
person beside it and in the other props that share the picture.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from types import MappingProxyType

from dramakit.export_text import capitalised, mid_sentence, possessive, prop_called
from dramakit.list_words import and_list
from dramakit.package import Character, Prop
from dramakit.package_terms import SizeAxis

LOG = logging.getLogger(__name__)

_ADJECTIVES = MappingProxyType(
    {SizeAxis.HEIGHT: "tall", SizeAxis.LENGTH: "long", SizeAxis.WIDTH: "wide"}
)
_COMPARATIVES = MappingProxyType(
    {SizeAxis.HEIGHT: "taller", SizeAxis.LENGTH: "longer", SizeAxis.WIDTH: "wider"}
)
# A size from here up is told in metres, which reads better than 1250 cm.
METRES_FROM_CM = 1000


@dataclass(frozen=True)
class Landmark:
    """A place on a standing body, as a fraction of its height and the words that name it."""

    fraction: float
    before: str
    after: str

    def of(self, who: str) -> str:
        return f"{self.before}{possessive(who)}{self.after}"


# Fractions of the standing height after Drillis and Contini (1966) as textbooks reproduce them;
# the table was not re-read on 2026-11-01, so they are UNTESTED.
_LANDMARKS = (
    Landmark(0.28, "", " knee"),
    Landmark(0.40, "", " mid-thigh"),
    Landmark(0.52, "", " hip"),
    Landmark(0.62, "", " waist"),
    Landmark(0.72, "", " chest"),
    Landmark(0.82, "", " shoulder"),
    Landmark(0.87, "", " chin"),
    Landmark(1.00, "the top of ", " head"),
)
# The hand as a fraction of the height, from the same table (UNTESTED); a size under HANDS_BELOW
# heights is too small for a landmark of the body, so it is read against the hand.
HAND_FRACTION = 0.11
HANDS_BELOW = 0.2
# Up to this many heights a size is named by a landmark; past it the body is outgrown.
LANDMARKS_UP_TO = 1.1
# A name that starts so already says whose or which it is, and takes no article.
# From this many heights a size is counted in heights; before it, it is only taller.
COUNTED_FROM = 1.5

# The parts of the height that a length or a width is told in; the nearest one is named.
_FRACTIONS = (
    (0.25, "a quarter"),
    (1 / 3, "a third"),
    (0.5, "half"),
    (2 / 3, "two thirds"),
    (0.75, "three quarters"),
)
# Where "about as long as the height" starts: halfway from three quarters to a whole height.
AS_TALL_FROM = 0.875
# The ratio of two sizes under which the first is told smaller, and over which larger.
SMALLER_BELOW = 0.87
LARGER_ABOVE = 1.15
# How many of the props that follow it one prop is measured against.
COMPARED_WITH = 2


def scale_sentences(props: Sequence[Prop], measure: Character | None) -> list[str]:
    """One sentence for each sized prop: its size, where it reaches on the body of `measure`, and
    how it compares with the props after it in the list, so that a pair is compared once.
    """
    if measure is not None and not measure.has_height:
        raise ValueError(f"{measure.name} has no height, so no size can be measured against them")
    sized = [each for each in props if each.has_size]
    for prop in props:
        if not prop.has_size:
            LOG.debug("prop %s has no size, so the prompt states none", prop.id)
    return [
        _sentence_of(prop, measure, sized[place + 1 : place + 1 + COMPARED_WITH])
        for place, prop in enumerate(sized)
    ]


def _sentence_of(prop: Prop, measure: Character | None, later: Sequence[Prop]) -> str:
    axis, _ = _sized(prop)
    head = (
        f"{capitalised(prop_called(prop.name))} is about {_size_in_words(prop)} {_ADJECTIVES[axis]}"
    )
    tail = [*_against_body(prop, measure), *_against_props(prop, later)]
    return f"{head}, {and_list(tail)}." if tail else f"{head}."


def _sized(prop: Prop) -> tuple[SizeAxis, float]:
    if prop.size_axis is None or prop.size_cm is None:
        raise ValueError(f"the prop {prop.id} has no size")
    return prop.size_axis, prop.size_cm


def _size_in_words(prop: Prop) -> str:
    """`60 cm`, or `12.5 m` from 1000 cm up; a size under a centimetre keeps its decimal."""
    _, size = _sized(prop)
    whole = round(size)
    if whole >= METRES_FROM_CM:
        return f"{size / 100:.1f} m"
    return f"{whole} cm" if whole >= 1 else f"{size:.1f} cm"


def _against_body(prop: Prop, measure: Character | None) -> list[str]:
    if measure is None or measure.height_cm is None:
        return []
    axis, size = _sized(prop)
    ratio = size / measure.height_cm
    who = mid_sentence(measure.name)
    if ratio < HANDS_BELOW:
        return [_against_hand(ratio, who)]
    if ratio > LANDMARKS_UP_TO:
        return [_beyond_body(axis, ratio, who)]
    if axis is SizeAxis.HEIGHT:
        return [f"reaching about {_nearest_landmark(ratio).of(who)}"]
    return [_in_heights(axis, ratio, who)]


def _against_hand(ratio: float, who: str) -> str:
    in_hands = ratio / HAND_FRACTION
    if in_hands < SMALLER_BELOW:
        return f"smaller than {possessive(who)} hand"
    if in_hands > LARGER_ABOVE:
        return f"larger than {possessive(who)} hand"
    return f"about the size of {possessive(who)} hand"


def _nearest_landmark(ratio: float) -> Landmark:
    return min(_LANDMARKS, key=lambda each: abs(each.fraction - ratio))


def _beyond_body(axis: SizeAxis, ratio: float, who: str) -> str:
    if ratio < COUNTED_FROM:
        return f"{_COMPARATIVES[axis]} than {who}" + ("" if axis is SizeAxis.HEIGHT else " is tall")
    times = round(ratio) if ratio >= 10 else round(ratio * 2) / 2
    return f"about {times:g} times {possessive(who)} height"


def _in_heights(axis: SizeAxis, ratio: float, who: str) -> str:
    """A length or a width as a part of the height of the person, or as long as they are tall."""
    if ratio >= AS_TALL_FROM:
        return f"about as {_ADJECTIVES[axis]} as {who} is tall"
    _, words = min(_FRACTIONS, key=lambda each: abs(each[0] - ratio))
    return f"about {words} of {possessive(who)} height"


def _against_props(prop: Prop, later: Sequence[Prop]) -> list[str]:
    """`smaller than the plank and the bar`: props in the same relation are told together."""
    grouped: dict[str, list[str]] = {}
    for other in later:
        grouped.setdefault(_relation(prop, other), []).append(prop_called(other.name))
    return [f"{relation} {and_list(names)}" for relation, names in grouped.items()]


def _relation(prop: Prop, other: Prop) -> str:
    _, size = _sized(prop)
    _, other_size = _sized(other)
    ratio = size / other_size
    if ratio < SMALLER_BELOW:
        return "smaller than"
    return "larger than" if ratio > LARGER_ABOVE else "about the size of"
