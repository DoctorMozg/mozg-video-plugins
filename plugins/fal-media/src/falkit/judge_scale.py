"""Size pairs of a picture: the ratio they should have, how far a drawn ratio is off, the repair."""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass

from falkit.judge_questions import Severity
from falkit.plan_shows import Axis, RequestShows, ShownPerson, ShownProp
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# Thresholds chosen on 2026-11-01: off by half or more is critical, by a quarter major.
CRITICAL_OFF = 1.5
MAJOR_OFF = 1.25
# Chosen, untested: enough pairs to catch the main prop against the main person, not a table.
MAX_SCALE_PAIRS = 6
# A ratio past this is a slip of units in the answer, not something a picture can show.
MAX_RATIO = 1000.0
_OFF_DIGITS = 4
_AXIS_WORD: dict[Axis, str] = {"height": "tall", "length": "long", "width": "wide"}
_UNIT_FRACTIONS = {
    2: "a half",
    3: "a third",
    4: "a quarter",
    5: "a fifth",
    6: "a sixth",
    7: "a seventh",
    8: "an eighth",
    9: "a ninth",
    10: "a tenth",
}
_SAME_BAND = (0.9, 1.1)
_FRACTION_SLACK = 0.1


def _possessive(phrase: str) -> str:
    return f"{phrase}'" if phrase.endswith("s") else f"{phrase}'s"


@dataclass(frozen=True)
class Sized:
    """A person (by height) or a prop (by one dimension) with the size the package states."""

    name: str
    size_cm: float
    axis: Axis
    person: bool = False

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a sized thing needs a name")
        if not is_number(self.size_cm) or self.size_cm <= 0:
            raise ValueError(f"size_cm must be a positive number, got {quoted(self.size_cm)}")

    @property
    def plain_name(self) -> str:
        """The name without a leading article, which the sentences add themselves."""
        words = self.name.strip()
        return words[4:].lstrip() if words.lower().startswith("the ") else words

    @property
    def phrase(self) -> str:
        """How a sentence calls it: a person by name, a prop with its article."""
        return self.plain_name if self.person else f"the {self.plain_name}"

    @property
    def possessive(self) -> str:
        return f"{_possessive(self.phrase)} {self.axis}"


# The names inside a scale key may hold spaces, so a command line takes it by this prefix.
SCALE_PREFIX = "scale:"


@dataclass(frozen=True)
class ScalePair:
    """The target is judged against the anchor: the ratio of their sizes is what must hold."""

    target: Sized
    anchor: Sized

    @property
    def expected(self) -> float:
        return self.target.size_cm / self.anchor.size_cm

    @property
    def key(self) -> str:
        return f"{SCALE_PREFIX}{self.target.name}/{self.anchor.name}"


# What a planned size of shot takes in across its long side, in centimetres; the plan states the
# size in words, so the table reads those and nothing else (chosen, UNTESTED).
_SHOT_SPANS = (
    ("extreme close", 30.0),
    ("macro", 30.0),
    ("detail", 30.0),
    ("insert", 30.0),
    ("medium close", 120.0),
    ("close", 60.0),
)
# An insert whose size the plan does not state is read as a close-up.
_INSERT_SPAN = 60.0


def frame_span_cm(size: str | None, insert: bool = False) -> float | None:
    """How much a planned shot takes in, in centimetres; None for a size that cuts nothing off
    by what the plan states (wide, medium, full, or no size and no insert)."""
    if size is not None:
        words = size.casefold()
        return next((span for word, span in _SHOT_SPANS if word in words), None)
    return _INSERT_SPAN if insert else None


@dataclass(frozen=True)
class PairScope:
    """Where a picture can show both of a pair: what its framing takes in (it cuts off a prop,
    never a person), and, for a plate or reference still, the prompt that names who is on it."""

    span_cm: float | None = None
    shot: str | None = None
    plate_prompt: str | None = None


@dataclass(frozen=True)
class PairList:
    """The pairs that are asked, how many more the cap left out, and why others are not asked."""

    pairs: tuple[ScalePair, ...]
    left_out: int = 0
    unasked: tuple[str, ...] = ()


def _person(shown: ShownPerson) -> Sized | None:
    if shown.height_cm is None:
        return None
    return Sized(shown.name, shown.height_cm, "height", person=True)


def _prop(shown: ShownProp) -> Sized | None:
    if shown.size_cm is None or shown.size_axis is None:
        return None
    return Sized(shown.name, shown.size_cm, shown.size_axis)


def _named_in(sized: Sized, prompt: str) -> bool:
    """Whether a prompt names the thing; a person named only as the owner of a prop is not on it."""
    owner = r"(?!['\u2019]s)" if sized.person else ""
    found = re.search(rf"(?<![\w'])({re.escape(sized.plain_name)}){owner}(?!\w)", prompt, re.I)
    return found is not None


def _why_unseen(pair: ScalePair, scope: PairScope) -> str | None:
    for each in (pair.anchor, pair.target):
        if scope.plate_prompt is not None and not _named_in(each, scope.plate_prompt):
            return f"{each.phrase} is not on this plate"
        # A person in a close shot still shows head and hands, so only a prop is cut off.
        if scope.span_cm is not None and not each.person and each.size_cm > scope.span_cm:
            return f"the planned framing, a {scope.shot} shot, cuts {each.phrase} off"
    return None


def pairs_of(
    shows: RequestShows, limit: int = MAX_SCALE_PAIRS, scope: PairScope | None = None
) -> PairList:
    """Each sized prop against the first person with a height; props among themselves without one.

    A pair is left out where the picture cannot show both: see `PairScope`.

    A prop paired with a person is bound to them, and a pair of two such props would only multiply
    the two errors; so props are paired with each other when the shot has no sized person.
    """
    if not isinstance(shows, RequestShows):
        raise ValueError(f"shows must be RequestShows, got {quoted(shows)}")
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    anchor = next((p for p in map(_person, shows.people or ()) if p is not None), None)
    props = [p for p in map(_prop, shows.props or ()) if p is not None]
    found: list[ScalePair] = []
    if anchor is not None:
        found = [ScalePair(prop, anchor) for prop in props]
    else:
        for index, first in enumerate(props):
            for second in props[index + 1 :]:
                smaller_first = first.size_cm <= second.size_cm
                found.append(ScalePair(*((first, second) if smaller_first else (second, first))))
    unasked: list[str] = []
    if scope is not None:
        seen: list[ScalePair] = []
        for pair in found:
            why = _why_unseen(pair, scope)
            if why is None:
                seen.append(pair)
            else:
                names = f"{pair.target.phrase} against {pair.anchor.phrase}"
                unasked.append(f"no size question for {names}: {why}")
        found = seen
    kept = tuple(found[:limit])
    if len(found) > limit:
        LOG.info("%d size pairs found, the first %d are asked", len(found), limit)
    return PairList(kept, len(found) - len(kept), tuple(unasked))


def require_ratio(value: object, name: str = "observed_ratio") -> float:
    """A ratio a picture can show: finite, above 0, at most MAX_RATIO."""
    if not is_number(value) or not 0 < value <= MAX_RATIO:
        raise ValueError(
            f"{name} must be a number above 0 and at most {MAX_RATIO:g}, got {value!r}"
        )
    return float(value)


def off_by(expected: float, observed: float) -> float:
    """How many times too large or too small the drawn ratio is; 1.0 is exact, never below it."""
    require_ratio(expected, "expected")
    require_ratio(observed, "observed")
    return round(max(observed / expected, expected / observed), _OFF_DIGITS)


def severity_of(off: float) -> Severity | None:
    """The weight of a ratio that is off by `off` times; None where it passes."""
    if off >= CRITICAL_OFF:
        return "critical"
    if off >= MAJOR_OFF:
        return "major"
    return None


def drawn_off_text(observed_ratio: float, off: float) -> str:
    """A wrong size in a few words, for a reason line or a page: drawn 2.4 times off (ratio 3.1)."""
    return f"drawn {off:g} times off (ratio {observed_ratio:g})"


def times_words(factor: float) -> str:
    """A factor above 1 as it is said: twice, one and a half times, 3 times."""
    half = math.floor(factor * 2 + 0.5) / 2
    if half < 1.5:
        return f"{round(factor, 1):g} times"
    if half == 1.5:
        return "one and a half times"
    if half == 2:
        return "twice"
    if half >= 5:
        return f"{round(factor)} times"
    return f"{half:g} times"


def share_words(ratio: float) -> str:
    """A target/anchor ratio said before the anchor: about a third of, about twice."""
    require_ratio(ratio, "ratio")
    low, high = _SAME_BAND
    if low <= ratio <= high:
        return "about the same as"
    if ratio > high:
        return f"about {times_words(ratio)}"
    inverse = 1 / ratio
    nearest = round(inverse)
    if nearest in _UNIT_FRACTIONS and abs(inverse - nearest) <= _FRACTION_SLACK * nearest:
        return f"about {_UNIT_FRACTIONS[nearest]} of"
    return f"about {round(ratio * 100)} percent of"


# What a prop of a given share of a person's height is as long as, or reaches, on the body: a
# repair names a place on the person because a drawn number is hit or missed, a landmark is seen.
_HAND_SCALE = (
    (0.007, "fingernail"),
    (0.012, "fingertip"),
    (0.035, "thumb"),
    (0.055, "fist"),
    (0.11, "hand"),
    (0.15, "foot"),
    (0.18, "forearm"),
)
_LANDMARKS = (
    (0.27, "knee"),
    (0.38, "mid-thigh"),
    (0.52, "hip"),
    (0.6, "waist"),
    (0.72, "chest"),
    (0.82, "shoulder"),
    (0.87, "chin"),
    (1.0, "head"),
)
# How high each body part stands, as a share of the person's height; the feet are on the floor.
BODY_PARTS: dict[str, float] = {name: share for share, name in _LANDMARKS if name != "head"}
BODY_PARTS["feet"] = 0.0
_HAND_LIMIT = 0.22
_TALLER_THAN_HEAD = 1.15
_AXIS_COMPARATIVE: dict[Axis, tuple[str, str]] = {
    "height": ("taller", "shorter"),
    "length": ("longer", "shorter"),
    "width": ("wider", "narrower"),
}


def _nearest(ratio: float, marks: tuple[tuple[float, str], ...]) -> str:
    return min(marks, key=lambda mark: abs(math.log(ratio / mark[0])))[1]


def _body_anchor(target: Sized, person: Sized, ratio: float, subject: str = "it") -> str:
    """Where the prop's size lies on the person: a body part to match or a landmark to reach.

    `subject` is how the sentence calls the prop; "it" reads as a pronoun, anything else as a name.
    """
    who = _possessive(person.plain_name)
    word = _AXIS_WORD[target.axis]
    owned = "its" if subject == "it" else _possessive(subject)
    if ratio <= _HAND_LIMIT:
        return f"{subject} is about as {word} as {who} {_nearest(ratio, _HAND_SCALE)}"
    if ratio > _TALLER_THAN_HEAD:
        if target.axis == "height":
            return f"{owned} top rises clearly above {who} head"
        comparative = _AXIS_COMPARATIVE[target.axis][0]
        return f"{subject} is clearly {comparative} than {person.plain_name} is tall"
    landmark = _nearest(ratio, _LANDMARKS)
    landmark = f"the top of {who} head" if landmark == "head" else f"{who} {landmark}"
    if target.axis == "height":
        return f"{owned} top reaches {landmark}"
    return f"{subject} spans from the floor to {landmark}"


def repair_sentence(pair: ScalePair, observed: float) -> str:
    """The edit instruction for a drawn ratio that is off: a direction and a place to compare.

    No ratio and no centimetres: a person is the anchor of a body part or a landmark of the body,
    a prop is compared with the other prop in words.
    """
    expected = pair.expected
    if require_ratio(observed) == expected:
        raise ValueError(f"a drawn ratio of {observed:g} is the expected one: nothing to repair")
    target, anchor = pair.target, pair.anchor
    larger, smaller = _AXIS_COMPARATIVE[target.axis]
    too_large = observed > expected
    subject = target.plain_name if target.person else f"The {target.plain_name}"
    if anchor.person:
        place = _body_anchor(target, anchor, expected)
    else:
        place = f"it is {share_words(expected)} {anchor.possessive}"
    return (
        f"{subject} is drawn too {'large' if too_large else 'small'}: make it "
        f"{smaller if too_large else larger}, so that {place}, keeping its shape and place."
    )


def person_repair_sentence(pair: ScalePair, observed: float) -> str:
    """The edit instruction for a person drawn too tall or too short against a prop that stays as
    designed: the prop is the fixed measure and the person is what changes."""
    expected = pair.expected
    if require_ratio(observed) == expected:
        raise ValueError(f"a drawn ratio of {observed:g} is the expected one: nothing to repair")
    target, anchor = pair.target, pair.anchor
    if not anchor.person or target.person:
        raise ValueError(f"{pair.key} is not a prop against a person: no person to resize")
    # A prop drawn small against the person means the person was drawn large.
    tall = observed < expected
    place = _body_anchor(target, anchor, expected, target.phrase)
    return (
        f"{anchor.plain_name} is drawn too {'tall' if tall else 'short'} against {target.phrase}: "
        f"make them {'shorter' if tall else 'taller'}, so that {place}, keeping {target.phrase} "
        f"as drawn and {anchor.plain_name}'s outfit, pose and place."
    )
