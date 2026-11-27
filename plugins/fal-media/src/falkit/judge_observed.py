"""What a take shows where each of its windows ends: the frames asked, and the judge's words."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast, get_args

from falkit.judge_layout import LAST_REF, Layout
from falkit.judge_sheet import Sheet
from falkit.plan_shows import ShownPerson, ShownProp
from falkit.text import quoted

LOG = logging.getLogger(__name__)

OBSERVED_KEY = "observed"
ObservedFrom = Literal["join", "last_frame"]
Screen = Literal["left", "center", "right"]
SCREENS: tuple[str, ...] = get_args(Screen)
# A group that stands on both sides of the frame has no one side; the ledger holds none for it.
SPREAD = "spread"
# The contract has no centre facing; a face turned to the middle of the frame reads as the lens.
CENTER_FACING = "center"
Facing = Literal["left", "right", "camera", "away"]
FACINGS: tuple[str, ...] = get_args(Facing)
SEEN_FIELDS = ("subjects", "props", "light", "time_of_day")
SUBJECT_FIELDS = ("name", "wears", "holds", "state", "position")
PROP_FIELDS = ("name", "state", "where")
HANDS = ("left", "right")
POSITION_FIELDS = ("screen", "facing")


@dataclass(frozen=True)
class EndPoint:
    """A frame the end-state block asks about: where one or more windows of the take end."""

    ref: str
    frame: int
    seconds: float
    # Each joint whose window ends on this frame, with the seconds the plan gives; none at all
    # when the take has no joint to end at and its last frame stands in.
    joins: tuple[tuple[str, float], ...] = ()


def end_points(layout: Layout) -> tuple[EndPoint, ...]:
    """The out points of the take's windows, one per frame drawn; the last frame without any."""
    if not layout.out_points:
        return (EndPoint(LAST_REF, layout.last.frame, layout.last.seconds),)
    found: dict[str, EndPoint] = {}
    for point in layout.out_points:
        frame = layout.locate(point.ref)
        if frame is None:
            raise ValueError(f"out point {point.join} cites {point.ref}, which the layout lacks")
        held = found.get(point.ref, EndPoint(point.ref, point.frame, frame.seconds))
        found[point.ref] = EndPoint(
            held.ref, held.frame, held.seconds, (*held.joins, (point.join, point.at_s))
        )
    return tuple(found.values())


@dataclass(frozen=True)
class Position:
    """Where a subject is in the frame, in the staging words of the production package."""

    screen: Screen
    facing: Facing | None = None

    def as_document(self) -> dict[str, object]:
        return {"screen": self.screen} | ({} if self.facing is None else {"facing": self.facing})


@dataclass(frozen=True)
class ObservedSubject:
    """A tracked person as the frame shows them; a field left out was not seen."""

    name: str
    wears: str | None = None
    # What the subject's own left and right hands hold, by hand.
    holds: tuple[tuple[str, str], ...] = ()
    state: str | None = None
    position: Position | None = None

    def as_document(self) -> dict[str, object]:
        body: dict[str, object] = {"name": self.name}
        if self.wears is not None:
            body["wears"] = self.wears
        if self.holds:
            body["holds"] = dict(self.holds)
        if self.state is not None:
            body["state"] = self.state
        if self.position is not None:
            body["position"] = self.position.as_document()
        return body


@dataclass(frozen=True)
class ObservedProp:
    name: str
    state: str | None = None
    where: str | None = None

    def as_document(self) -> dict[str, object]:
        body: dict[str, object] = {"name": self.name}
        for key, value in (("state", self.state), ("where", self.where)):
            if value is not None:
                body[key] = value
        return body


@dataclass(frozen=True)
class Seen:
    """The judge's words on one frame; None was not described, an empty list shows none."""

    subjects: tuple[ObservedSubject, ...] | None = None
    props: tuple[ObservedProp, ...] | None = None
    light: str | None = None
    time_of_day: str | None = None

    def as_document(self) -> dict[str, object]:
        body: dict[str, object] = {}
        if self.subjects is not None:
            body["subjects"] = [each.as_document() for each in self.subjects]
        if self.props is not None:
            body["props"] = [each.as_document() for each in self.props]
        if self.light is not None:
            body["light"] = self.light
        if self.time_of_day is not None:
            body["time_of_day"] = self.time_of_day
        return body


@dataclass(frozen=True)
class Observation:
    """What the take shows where one window ends, at the seconds the plan gives that end."""

    at_s: float
    source: ObservedFrom
    ref: str
    frame: int
    seen: Seen
    join: str | None = None

    def as_document(self) -> dict[str, object]:
        body: dict[str, object] = {"at_s": self.at_s, "from": self.source}
        if self.join is not None:
            body["join"] = self.join
        return body | {"ref": self.ref, "frame": self.frame} | self.seen.as_document()


def _names(shown: tuple[ShownPerson, ...] | tuple[ShownProp, ...] | None) -> tuple[str, ...] | None:
    return None if shown is None else tuple(each.name for each in shown)


class _Reader:
    """Reads the `observed` of an answer, noting every fault instead of stopping at the first."""

    def __init__(self, people: tuple[str, ...] | None, props: tuple[str, ...] | None) -> None:
        self.problems: list[str] = []
        # What was kept though the plan's shows does not list it.
        self.notes: list[str] = []
        self._people, self._props = people, props

    def _text(self, body: Mapping[str, object], key: str, where: str) -> str | None:
        if key not in body:
            return None
        value = body[key]
        if isinstance(value, str) and value.strip():
            return value.strip()
        self.problems.append(f"{where} {key} must be a non-empty text, got {quoted(value)}")
        return None

    def _object(self, value: object, where: str, fields: tuple[str, ...]) -> Mapping[str, object]:
        if not isinstance(value, Mapping):
            self.problems.append(f"{where} must be an object, got {quoted(value)}")
            return {}
        unknown = sorted(str(key) for key in value if key not in fields)
        if unknown:
            self.problems.append(f"{where} has fields nobody reads: {', '.join(unknown)}")
        return value

    def seen(self, raw: object, where: str) -> Seen:
        body = self._object(raw, where, SEEN_FIELDS)
        if isinstance(raw, Mapping) and not any(key in body for key in SEEN_FIELDS):
            self.problems.append(f"{where} describes nothing: give {', '.join(SEEN_FIELDS)}")
        subjects = self._listed(body, "subjects", where, self._people, SUBJECT_FIELDS)
        props = self._listed(body, "props", where, self._props, PROP_FIELDS, unlisted_ok=True)
        return Seen(
            None if subjects is None else tuple(self._subject(*each) for each in subjects),
            None if props is None else tuple(self._prop(*each) for each in props),
            self._text(body, "light", where),
            self._text(body, "time_of_day", where),
        )

    def _listed(
        self,
        body: Mapping[str, object],
        key: str,
        where: str,
        known: tuple[str, ...] | None,
        fields: tuple[str, ...],
        *,
        unlisted_ok: bool = False,
    ) -> list[tuple[str, Mapping[str, object], str]] | None:
        """Each entry of a list of named things, with its name and where it stands.

        A name the plan does not list is a fault, or with `unlisted_ok` a note: what a frame shows
        is described as it is drawn, and a prop the plan left out is still there.
        """
        if key not in body:
            return None
        raw = body[key]
        if not isinstance(raw, list):
            self.problems.append(f"{where} {key} must be a list, got {quoted(raw)}")
            return None
        found: list[tuple[str, Mapping[str, object], str]] = []
        for place, value in enumerate(raw, start=1):
            entry = self._object(value, f"{where} {key}[{place}]", fields)
            name = entry.get("name")
            if not isinstance(name, str) or not name.strip():
                if isinstance(value, Mapping):
                    self.problems.append(f"{where} {key}[{place}] needs a name")
                continue
            name = name.strip()
            if any(name == seen for seen, _, _ in found):
                self.problems.append(f"{where} {key} names {quoted(name)} twice")
            elif known is not None and name not in known:
                listed = ", ".join(known) if known else "none"
                told = f"{where} {key} names {quoted(name)}, and the plan's shows lists {listed}"
                if unlisted_ok:
                    self.notes.append(f"{told}; kept as seen")
                    found.append((name, entry, f"{where} {name}"))
                else:
                    self.problems.append(told)
            else:
                found.append((name, entry, f"{where} {name}"))
        return found

    def _subject(self, name: str, body: Mapping[str, object], where: str) -> ObservedSubject:
        return ObservedSubject(
            name,
            self._text(body, "wears", where),
            self._holds(body, where),
            self._text(body, "state", where),
            self._position(body, where),
        )

    def _holds(self, body: Mapping[str, object], where: str) -> tuple[tuple[str, str], ...]:
        if "holds" not in body:
            return ()
        hands = self._object(body["holds"], f"{where} holds", HANDS)
        held = tuple(
            (hand, text)
            for hand in HANDS
            if (text := self._text(hands, hand, f"{where} holds")) is not None
        )
        if isinstance(body["holds"], Mapping) and not any(hand in hands for hand in HANDS):
            self.problems.append(
                f"{where} holds names no hand: give left or right (the subject's own hands), "
                "or leave holds out"
            )
        return held

    def _position(self, body: Mapping[str, object], where: str) -> Position | None:
        if "position" not in body:
            return None
        place = self._object(body["position"], f"{where} position", POSITION_FIELDS)
        screen, facing = place.get("screen"), place.get("facing")
        if screen == SPREAD:
            self.notes.append(
                f"{where} position is spread, which the ledger has no screen side for; it is "
                "left out, so say in state where they stand"
            )
            return None
        if screen not in SCREENS:
            self.problems.append(
                f"{where} position screen must be one of {', '.join(SCREENS)} (or {SPREAD} for a "
                f"group on both sides), got {quoted(screen)}"
            )
            return None
        if facing == CENTER_FACING:
            self.notes.append(
                f"{where} position facing center is recorded as camera, the ledger's nearest word"
            )
            facing = "camera"
        if facing is not None and facing not in FACINGS:
            self.problems.append(
                f"{where} position facing must be one of {', '.join(FACINGS)}, got {quoted(facing)}"
            )
            return None
        return Position(cast("Screen", screen), cast("Facing | None", facing))

    def _prop(self, name: str, body: Mapping[str, object], where: str) -> ObservedProp:
        return ObservedProp(
            name, self._text(body, "state", where), self._text(body, "where", where)
        )


def _point_line(point: EndPoint) -> str:
    where = f"frame {point.frame}, {point.seconds:.2f} s"
    if not point.joins:
        return f"  {point.ref}  {where}: the last frame, as no window of the take ends at a joint"
    joints = "joints" if len(point.joins) > 1 else "joint"
    joins = ", ".join(join for join, _ in point.joins)
    return f"  {point.ref}  {where}: where the window at {joints} {joins} ends"


def _shown_names(sheet: Sheet) -> tuple[tuple[str, ...] | None, tuple[str, ...] | None]:
    """The names of the plan's people and props; None where the plan does not list them."""
    shows = sheet.step.shows
    if shows is None:
        return None, None
    return _names(shows.people), _names(shows.props)


def _listed(names: tuple[str, ...] | None, what: str) -> str:
    if names is None:
        return f"the plan does not list its {what}: name each as seen"
    if not names:
        return f"the plan lists no {what}, so write an empty list"
    return f"the plan lists {', '.join(names)}"


def end_state_lines(sheet: Sheet) -> list[str]:
    """The block of a take's sheet that asks for the state each window ends in."""
    layout = sheet.layout
    if layout is None:
        return []
    points = end_points(layout)
    people, props = _shown_names(sheet)
    example = (
        f'"{OBSERVED_KEY}": {{"{points[0].ref}": {{"subjects": [{{"name": "<a person>", '
        '"wears": "...", "holds": {"left": "nothing", "right": "..."}, "state": "...", '
        '"position": {"screen": "left", "facing": "right"}}], "props": [{"name": "<a prop>", '
        '"state": "...", "where": "..."}], "light": "...", "time_of_day": "..."}}'
    )
    return [
        "end state: what each frame below shows, for the next shot to start from; give it as "
        f'"{OBSERVED_KEY}" in the answer, one entry per frame, or leave {OBSERVED_KEY} out',
        *(_point_line(point) for point in points),
        f"  subjects: every person of the plan the frame shows ({_listed(people, 'people')}), "
        "each with name, wears, holds, state and position",
        '  holds: the subject\'s own left or right hand, as {"left": ...} or {"right": ...} '
        "or both; when no hand can be named, leave holds out, and never write it as {}",
        "  position has screen (left, center "
        "or right, or spread for a group on both sides, kept out of the ledger: say where they "
        "stand in state) and facing (left, right, camera or away; center is read as camera), "
        "both as seen on the screen",
        "  a figure in a mirror or in glass that copies someone in view is a reflection, "
        "not a subject",
        f"  props: every prop of the plan the frame shows ({_listed(props, 'props')}), "
        "each with name, state and where",
        "  light: where the light comes from and how it falls; time_of_day: the time of day the "
        "frame reads as",
        "  a field left out was not seen; an empty list says the frame shows none",
        f"  for example {example}",
    ]


def end_state_document(sheet: Sheet) -> dict[str, object] | None:
    """The frames the end-state block asks about and the names it takes, for the JSON sheet."""
    layout = sheet.layout
    if layout is None:
        return None
    frames = [
        {
            "ref": point.ref,
            "frame": point.frame,
            "seconds": point.seconds,
            "joins": [{"join": join, "at_s": at_s} for join, at_s in point.joins],
        }
        for point in end_points(layout)
    ]
    people, props = _shown_names(sheet)
    return {
        "key": OBSERVED_KEY,
        "frames": frames,
        "people": None if people is None else list(people),
        "props": None if props is None else list(props),
    }


def _placed(point: EndPoint, seen: Seen) -> tuple[Observation, ...]:
    """One observation for each window that ends on the frame, at the seconds the plan gives."""
    if not point.joins:
        return (Observation(point.seconds, "last_frame", point.ref, point.frame, seen),)
    return tuple(
        Observation(at_s, "join", point.ref, point.frame, seen, join) for join, at_s in point.joins
    )


def read_observed(
    sheet: Sheet, raw: object
) -> tuple[tuple[Observation, ...], list[str], list[str]]:
    """The judge's end states placed at the out points of the sheet, every fault in them, and the
    notes on what was kept though the plan does not list it."""
    layout = sheet.layout
    if layout is None:
        return (
            (),
            [f"{OBSERVED_KEY} is the end state of a take, and a picture has none: leave it out"],
            [],
        )
    points = end_points(layout)
    refs = ", ".join(point.ref for point in points)
    if not isinstance(raw, Mapping):
        return (
            (),
            [
                f"{OBSERVED_KEY} must be an object with one entry for each frame of the end-state "
                f"block ({refs}), got {quoted(raw)}"
            ],
            [],
        )
    reader = _Reader(*_shown_names(sheet))
    for name in raw:
        if name not in {point.ref for point in points}:
            reader.problems.append(
                f"{OBSERVED_KEY} names {quoted(name)}, which is no frame of the end-state block "
                f"({refs})"
            )
    found: list[Observation] = []
    for point in points:
        if point.ref not in raw:
            reader.problems.append(f"{OBSERVED_KEY} has no entry for {point.ref}")
            continue
        found += _placed(point, reader.seen(raw[point.ref], f"{OBSERVED_KEY} {point.ref}"))
    LOG.debug("%s: %d end state(s) read for %s", sheet.step.id, len(found), refs)
    return tuple(sorted(found, key=lambda each: each.at_s)), reader.problems, reader.notes
