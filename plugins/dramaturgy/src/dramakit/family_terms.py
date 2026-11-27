"""The small value types of the family table: a deadline, a curve, a placement, word lists."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from dramakit.band import Band
from dramakit.package_terms import Turn
from dramakit.text import is_blank, spelling_key
from dramakit.validate import require_positive, require_text, require_whole


@dataclass(frozen=True)
class Deadline:
    """By when it must have happened: some seconds, a share of the runtime, or the earlier."""

    seconds: float | None = None
    share: float | None = None

    def __post_init__(self) -> None:
        if self.seconds is None and self.share is None:
            raise ValueError("a deadline needs seconds, a share of the runtime, or both")
        if self.seconds is not None:
            object.__setattr__(
                self, "seconds", require_positive(self.seconds, "the seconds of a deadline")
            )
        if self.share is not None:
            share = require_positive(self.share, "the share of a deadline")
            if share > 1:
                raise ValueError(f"the share of a deadline is 1 at most, got {share:g}")
            object.__setattr__(self, "share", share)

    def at(self, runtime_s: float) -> float:
        """The second of the piece by which the thing must have happened."""
        runtime = require_positive(runtime_s, "the runtime")
        limits = [self.seconds] if self.seconds is not None else []
        if self.share is not None:
            limits.append(self.share * runtime)
        return min(limits)


@dataclass(frozen=True)
class CurvePoint:
    """The band that holds for a piece of exactly this runtime."""

    runtime_s: float
    band: Band

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "runtime_s", require_positive(self.runtime_s, "the runtime of a point")
        )


@dataclass(frozen=True)
class Curve:
    """A band that grows with the runtime, given at some runtimes.
    Between two points it is interpolated; outside them it keeps the proportion of the end point.
    """

    points: tuple[CurvePoint, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "points", tuple(self.points))
        if not self.points:
            raise ValueError("a curve needs at least one point")
        for before, after in zip(self.points, self.points[1:], strict=False):
            if before.runtime_s >= after.runtime_s:
                raise ValueError(
                    f"the points of a curve run from the shortest runtime to the longest; "
                    f"{after.runtime_s:g} s comes after {before.runtime_s:g} s"
                )

    def at(self, runtime_s: float) -> Band:
        runtime = require_positive(runtime_s, "the runtime")
        first, last = self.points[0], self.points[-1]
        if runtime <= first.runtime_s:
            return first.band.scaled(runtime / first.runtime_s)
        if runtime >= last.runtime_s:
            return last.band.scaled(runtime / last.runtime_s)
        index = bisect_left([point.runtime_s for point in self.points], runtime)
        return _between(self.points[index - 1], self.points[index], runtime)


def _between(before: CurvePoint, after: CurvePoint, runtime: float) -> Band:
    along = (runtime - before.runtime_s) / (after.runtime_s - before.runtime_s)
    return Band(
        before.band.low * (1 - along) + after.band.low * along,
        before.band.high * (1 - along) + after.band.high * along,
    )


@dataclass(frozen=True)
class SpeakerLimit:
    """At most `speakers` characters speak in a piece of up to `up_to_s` seconds."""

    up_to_s: float
    speakers: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "up_to_s", require_positive(self.up_to_s, "the runtime of a limit")
        )
        object.__setattr__(
            self, "speakers", require_whole(self.speakers, "the speakers of a limit", least=1)
        )


@dataclass(frozen=True)
class SpeakerLimits:
    """How many characters may speak, by runtime; a piece longer than all rows takes the last."""

    rows: tuple[SpeakerLimit, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(self.rows))
        if not self.rows:
            raise ValueError("the speaker limits need at least one row")
        for before, after in zip(self.rows, self.rows[1:], strict=False):
            if before.up_to_s >= after.up_to_s:
                raise ValueError(
                    f"the rows of the speaker limits run from the shortest runtime to the longest; "
                    f"{after.up_to_s:g} s comes after {before.up_to_s:g} s"
                )

    def at(self, runtime_s: float) -> int:
        runtime = require_positive(runtime_s, "the runtime")
        for row in self.rows:
            if runtime <= row.up_to_s:
                return row.speakers
        return self.rows[-1].speakers


@dataclass(frozen=True)
class Placement:
    """A stage of a structure template and the share of the runtime in which it belongs."""

    stage: str
    share: Band

    def __post_init__(self) -> None:
        require_text(self.stage, "the stage of a placement")
        if self.share.low < 0 or self.share.high > 1:
            raise ValueError(f"the share of a placement lies between 0 and 1, got {self.share}")


@dataclass(frozen=True)
class CameraVocabulary:
    """The closed words of the camera fields; the close sizes, the sizes that put people first and
    the still movements are subsets.
    """

    sizes: tuple[str, ...]
    angles: tuple[str, ...]
    movements: tuple[str, ...]
    close_sizes: frozenset[str]
    still_movements: frozenset[str]
    people_first_sizes: frozenset[str]

    def __post_init__(self) -> None:
        for axis, words in (
            ("sizes", self.sizes),
            ("angles", self.angles),
            ("movements", self.movements),
        ):
            object.__setattr__(self, axis, tuple(words))
            if not words:
                raise ValueError(f"the camera vocabulary needs at least one word in {axis}")
            if len(set(words)) != len(words):
                raise ValueError(f"the camera {axis} list a word twice: {list(words)}")
        if not self.close_sizes <= set(self.sizes):
            raise ValueError(f"close_sizes {sorted(self.close_sizes)} are not all among the sizes")
        if not self.still_movements <= set(self.movements):
            raise ValueError(
                f"still_movements {sorted(self.still_movements)} are not all among the movements"
            )
        if not self.people_first_sizes <= set(self.sizes):
            raise ValueError(
                f"people_first_sizes {sorted(self.people_first_sizes)} are not all among the sizes"
            )

    def is_still(self, movement: str | None) -> bool:
        """Whether the movement is one that holds the camera in place, however it is spelled."""
        return _spelled_among(movement, self.still_movements)

    def puts_people_first(self, size: str | None) -> bool:
        """Whether a frame at this size lists the pictures of its people before its place plate,
        however the size is spelled.
        """
        return _spelled_among(size, self.people_first_sizes)


def _spelled_among(term: str | None, words: frozenset[str]) -> bool:
    if term is None:
        return False
    return spelling_key(term) in {spelling_key(word) for word in words}


@dataclass(frozen=True)
class FaceWords:
    """What the face-source rules read: the camera sizes at which a face is too small to carry
    over, and the phrases with which the start state of a take opens a mouth.
    """

    wide_sizes: frozenset[str]
    open_mouth: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "wide_sizes", frozenset(self.wide_sizes))
        object.__setattr__(self, "open_mouth", tuple(self.open_mouth))
        if not self.wide_sizes:
            raise ValueError("the face words need at least one wide size")
        if not self.open_mouth:
            raise ValueError("the face words need at least one phrase that opens the mouth")
        keys = [spelling_key(require_text(each, "a phrase")) for each in self.open_mouth]
        if "" in keys:
            raise ValueError("a phrase that opens the mouth holds no words")
        if len(set(keys)) != len(keys):
            raise ValueError(
                f"the phrases that open the mouth list one twice: {list(self.open_mouth)}"
            )


class StyleKind(StrEnum):
    """What a style line is read for: place, era and object words a generator paints into every
    frame, edit words that cut a clip meant as one take, and colour words.
    """

    SETTING = "setting"
    EDIT = "edit"
    COLOUR = "colour"

    @property
    def row(self) -> str:
        """The id of its row in the family file, as a rule names it after `family:`."""
        return f"style_words.{self.value}"


@dataclass(frozen=True)
class StyleWords:
    """The phrases of each kind; a phrase is of one kind and is matched however it is spelled."""

    phrases: Mapping[StyleKind, tuple[str, ...]]

    def __post_init__(self) -> None:
        missing = [kind.value for kind in StyleKind if kind not in self.phrases]
        unknown = sorted(str(key) for key in self.phrases if key not in set(StyleKind))
        if missing or unknown:
            raise ValueError(
                f"the style words are of the kinds {[kind.value for kind in StyleKind]}; "
                f"missing {missing}, unknown {unknown}"
            )
        owner: dict[str, StyleKind] = {}
        kept: dict[StyleKind, tuple[str, ...]] = {}
        for kind in StyleKind:
            kept[kind] = tuple(self.phrases[kind])
            if not kept[kind]:
                raise ValueError(f"the {kind.value} words of a style line need at least one phrase")
            for phrase in kept[kind]:
                key = spelling_key(require_text(phrase, f"a {kind.value} word"))
                if not key:
                    raise ValueError(f"the {kind.value} word {phrase!r} holds no words")
                if key in owner:
                    raise ValueError(
                        f"{phrase!r} is listed among the {owner[key].value} words "
                        f"and again among the {kind.value} words"
                        if owner[key] is not kind
                        else f"the {kind.value} words list {phrase!r} twice"
                    )
                owner[key] = kind
        object.__setattr__(self, "phrases", MappingProxyType(kept))

    def said(self, kind: StyleKind, text: str | None) -> tuple[str, ...]:
        """The phrases of a kind that the text says as whole words in a row, in the listed order."""
        return phrases_said(self.phrases[kind], text)


def phrases_said(phrases: Sequence[str], text: str | None) -> tuple[str, ...]:
    """The phrases the text says as whole words in a row, however spelled, in the listed order."""
    if text is None or is_blank(text):
        return ()
    padded = f" {spelling_key(text)} "
    return tuple(phrase for phrase in phrases if f" {spelling_key(phrase)} " in padded)


def _phrase_list(values: Sequence[str], what: str) -> tuple[str, ...]:
    """At least one phrase, each with words, none spelled like another."""
    kept = tuple(values)
    if not kept:
        raise ValueError(f"{what} need at least one phrase")
    keys = [spelling_key(require_text(each, f"a phrase of {what}")) for each in kept]
    if "" in keys:
        raise ValueError(f"a phrase of {what} holds no words: {list(kept)}")
    twice = sorted({phrase for phrase, key in zip(kept, keys, strict=True) if keys.count(key) > 1})
    if twice:
        raise ValueError(f"{what} list one phrase twice: {twice}")
    return kept


class ActionRow(StrEnum):
    """The rows of the action words, each a row of facts a rule can rest on."""

    ONE_SHOT = "one_shot"
    STATIC = "static"
    OPPOSITES = "opposites"
    PRE_POSES = "pre_poses"
    TAKE_VERBS = "take_verbs"

    @property
    def row(self) -> str:
        """The id of its row in the family file, as a rule names it after `family:`."""
        return f"actions.{self.value}"


@dataclass(frozen=True)
class PrePose:
    """The pose a take opens on so that its verb can play, as `stands up` opens seated; `turn` is
    the turn of the face that pose gives, which a first frame may then show.
    """

    verb: str
    start: str
    turn: Turn | None = None

    def __post_init__(self) -> None:
        for label, phrase in (("verb", self.verb), ("start pose", self.start)):
            if not spelling_key(require_text(phrase, f"the {label} of a pre-pose")):
                raise ValueError(f"the {label} of a pre-pose holds no words: {phrase!r}")
        if self.turn is not None and not isinstance(self.turn, Turn):
            raise ValueError(f"the turn of the pre-pose of {self.verb!r} must be a Turn")


@dataclass(frozen=True)
class ActionWords:
    """What the take prompt rules read in an action: verbs done in one move, verbs of no move,
    pairs of moves that undo each other, the start pose of a verb and the verbs that take a prop.
    """

    one_shot: tuple[str, ...]
    static: tuple[str, ...]
    opposites: tuple[tuple[str, str], ...]
    pre_poses: tuple[PrePose, ...]
    take_verbs: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "one_shot", _phrase_list(self.one_shot, "the one-shot verbs"))
        object.__setattr__(self, "static", _phrase_list(self.static, "the static verbs"))
        object.__setattr__(self, "take_verbs", _phrase_list(self.take_verbs, "the take verbs"))
        both = sorted(
            {spelling_key(each) for each in self.one_shot}
            & {spelling_key(each) for each in self.static}
        )
        if both:
            raise ValueError(f"a verb is done in one move or in none, not both: {both}")
        object.__setattr__(self, "opposites", _pairs(self.opposites))
        object.__setattr__(self, "pre_poses", tuple(self.pre_poses))
        _phrase_list([pose.verb for pose in self.pre_poses], "the verbs of the pre-poses")


def _pairs(values: Sequence[Sequence[str]]) -> tuple[tuple[str, str], ...]:
    """Two moves that undo each other in each pair, and no pair twice in either order."""
    pairs: list[tuple[str, str]] = []
    seen: set[frozenset[str]] = set()
    for pair in values:
        if len(pair) != 2:
            raise ValueError(f"an opposite pair holds two moves, got {list(pair)}")
        first, second = (require_text(each, "a move of an opposite pair") for each in pair)
        keys = frozenset((spelling_key(first), spelling_key(second)))
        if len(keys) != 2 or "" in keys:
            raise ValueError(f"an opposite pair holds two different moves, got {[first, second]}")
        if keys in seen:
            raise ValueError(f"the opposite pairs list {[first, second]} twice")
        seen.add(keys)
        pairs.append((first, second))
    if not pairs:
        raise ValueError("the opposite pairs need at least one pair")
    return tuple(pairs)
