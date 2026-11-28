"""What a plan request says its picture is to show; the physical judge asks from it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, TypeGuard, get_args

from falkit.plan_motion import ShownMotion
from falkit.shows_reading import (
    TEXT,
    ShowsError,
    each,
    held,
    is_flag,
    is_text,
    member,
    object_of,
    refused,
    required,
    written,
)
from falkit.validate import is_number

Face = Literal["out_of_frame", "hidden", "in_frame"]
FACES: tuple[str, ...] = get_args(Face)
Eyes = Literal["lens", "off_lens"]
EYES: tuple[str, ...] = get_args(Eyes)
Axis = Literal["height", "length", "width"]
AXES: tuple[str, ...] = get_args(Axis)
Palette = Literal["colour", "monochrome"]
PALETTES: tuple[str, ...] = get_args(Palette)
LightSide = Literal["left", "right", "front", "back", "above"]
LIGHT_SIDES: tuple[str, ...] = get_args(LightSide)
ViewSide = Literal["a", "b"]
VIEW_SIDES: tuple[str, ...] = get_args(ViewSide)
ViewSize = Literal["wide", "medium", "close"]
VIEW_SIZES: tuple[str, ...] = get_args(ViewSize)
ViewAngle = Literal["eye", "high", "low"]
VIEW_ANGLES: tuple[str, ...] = get_args(ViewAngle)
Family = Literal["live_action", "animation_2d", "animation_3d", "stop_motion", "painterly", "mixed"]
FAMILIES: tuple[str, ...] = get_args(Family)
# The schema's bound on a size in centimetres; a number past it is a unit slip, not a size.
MAX_CM = 100000
MAX_EXTRAS = 200
FIELDS = ("people", "extras", "props", "place", "motion", "palette", "light", "medium", "cover")
PERSON_FIELDS = (
    "name",
    "height_cm",
    "wears",
    "face",
    "eyes",
    "references",
    "identity",
    "seen_in",
    "speaks",
    "voice",
    "placed",
    "build",
)
EXTRAS_FIELDS = ("count", "where", "who")
PROP_FIELDS = ("name", "size_cm", "size_axis", "placed", "held_by")
PLACE_FIELDS = ("name", "spec", "time_of_day", "lighting", "view", "blockouts")
BLOCKOUT_FIELDS = ("iso", "camera")
VIEW_FIELDS = ("side", "size", "angle")
LIGHT_FIELDS = ("source", "side")
MEDIUM_FIELDS = ("family",)
COVER_FIELDS = ("title",)

_SIZE = f"a number above 0 and at most {MAX_CM}"
_COUNT = f"a whole number from 1 to {MAX_EXTRAS}"
_FACE = f"one of {', '.join(FACES)}"
_EYES = f"one of {', '.join(EYES)}"
_AXIS = f"one of {', '.join(AXES)}"
_PALETTE = f"one of {', '.join(PALETTES)}"
_VIEW_SIDE = f"one of {', '.join(VIEW_SIDES)}"
_VIEW_SIZE = f"one of {', '.join(VIEW_SIZES)}"
_VIEW_ANGLE = f"one of {', '.join(VIEW_ANGLES)}"
_LIGHT_SIDE = f"one of {', '.join(LIGHT_SIDES)}"
_FAMILY = f"one of {', '.join(FAMILIES)}"
_REFERENCES = "a list of non-empty texts that all differ"
_FLAG = "true or false"


def _is_size(value: object) -> TypeGuard[float]:
    return is_number(value) and 0 < value <= MAX_CM


def _is_count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_EXTRAS


def _is_face(value: object) -> TypeGuard[Face]:
    return isinstance(value, str) and value in FACES


def _is_eyes(value: object) -> TypeGuard[Eyes]:
    return isinstance(value, str) and value in EYES


def _is_axis(value: object) -> TypeGuard[Axis]:
    return isinstance(value, str) and value in AXES


def _is_palette(value: object) -> TypeGuard[Palette]:
    return isinstance(value, str) and value in PALETTES


def _is_light_side(value: object) -> TypeGuard[LightSide]:
    return isinstance(value, str) and value in LIGHT_SIDES


def _is_view_side(value: object) -> TypeGuard[ViewSide]:
    return isinstance(value, str) and value in VIEW_SIDES


def _is_view_size(value: object) -> TypeGuard[ViewSize]:
    return isinstance(value, str) and value in VIEW_SIZES


def _is_view_angle(value: object) -> TypeGuard[ViewAngle]:
    return isinstance(value, str) and value in VIEW_ANGLES


def _is_family(value: object) -> TypeGuard[Family]:
    return isinstance(value, str) and value in FAMILIES


def _is_references(value: object) -> TypeGuard[tuple[str, ...]]:
    return (
        isinstance(value, tuple)
        and all(is_text(item) for item in value)
        and len(set(value)) == len(value)
    )


def _name(body: Mapping[str, object], where: str) -> str:
    return required(body, "name", where, is_text, TEXT)


def _references(body: Mapping[str, object], where: str) -> tuple[str, ...] | None:
    """The reference strings of a person; the contract wants them to differ, as a set would."""
    if "references" not in body:
        return None
    value = body["references"]
    listed = tuple(value) if isinstance(value, list) else value
    if _is_references(listed):
        return listed
    raise refused(f"{where}/references", _REFERENCES, value)


@dataclass(frozen=True)
class ShownPerson:
    """A person of the picture; height and outfit are stated only where the package has them."""

    name: str
    height_cm: float | None = None
    wears: str | None = None
    # Absent or in_frame, the face is seen.
    face: Face | None = None
    # Where the eyes of a seen face go: into the lens on purpose, or anywhere but; None: unsaid.
    eyes: Eyes | None = None
    # The input strings that show this person, as the input holds them; None says nothing of them.
    references: tuple[str, ...] | None = None
    # The one picture that fixes this person's face, as an input holds it; None when none is set.
    identity: str | None = None
    # The mirror, glass or screen the person is shown in on purpose; None, the person is in view.
    seen_in: str | None = None
    # Whether the person speaks in the take; None says nothing of it.
    speaks: bool | None = None
    # Their voice as an input holds a sound, such as `@ref:<id>`; None when they have no line.
    voice: str | None = None
    # Where the package places the person in this picture, such as inside the booth.
    placed: str | None = None
    # The body build the package gives the person, as the identity anchors word it.
    build: str | None = None

    def __post_init__(self) -> None:
        held(self.name, is_text, "name", TEXT)
        held(self.height_cm, _is_size, "height_cm", _SIZE)
        held(self.wears, is_text, "wears", TEXT)
        held(self.face, _is_face, "face", _FACE)
        held(self.eyes, _is_eyes, "eyes", _EYES)
        held(self.references, _is_references, "references", _REFERENCES)
        held(self.identity, is_text, "identity", TEXT)
        held(self.seen_in, is_text, "seen_in", TEXT)
        held(self.speaks, is_flag, "speaks", _FLAG)
        held(self.voice, is_text, "voice", TEXT)
        held(self.placed, is_text, "placed", TEXT)
        held(self.build, is_text, "build", TEXT)

    @property
    def face_seen(self) -> bool:
        return self.face is None or self.face == "in_frame"

    @classmethod
    def read(cls, raw: object, where: str) -> ShownPerson:
        body = object_of(raw, where, PERSON_FIELDS)
        return cls(
            name=_name(body, where),
            height_cm=member(body, "height_cm", where, _is_size, _SIZE),
            wears=member(body, "wears", where, is_text, TEXT),
            face=member(body, "face", where, _is_face, _FACE),
            eyes=member(body, "eyes", where, _is_eyes, _EYES),
            references=_references(body, where),
            identity=member(body, "identity", where, is_text, TEXT),
            seen_in=member(body, "seen_in", where, is_text, TEXT),
            speaks=member(body, "speaks", where, is_flag, _FLAG),
            voice=member(body, "voice", where, is_text, TEXT),
            placed=member(body, "placed", where, is_text, TEXT),
            build=member(body, "build", where, is_text, TEXT),
        )

    def as_dict(self) -> dict[str, object]:
        found = written(self, PERSON_FIELDS)
        if self.references is not None:
            found["references"] = list(self.references)
        return found


@dataclass(frozen=True)
class ShownExtras:
    """People the prompt asks for beyond the named ones: at most `count`, found `where` said."""

    count: int
    where: str
    who: str | None = None

    def __post_init__(self) -> None:
        held(self.count, _is_count, "count", _COUNT)
        held(self.where, is_text, "where", TEXT)
        held(self.who, is_text, "who", TEXT)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownExtras:
        body = object_of(raw, where, EXTRAS_FIELDS)
        return cls(
            count=required(body, "count", where, _is_count, _COUNT),
            where=required(body, "where", where, is_text, TEXT),
            who=member(body, "who", where, is_text, TEXT),
        )

    def as_dict(self) -> dict[str, object]:
        return written(self, EXTRAS_FIELDS)


@dataclass(frozen=True)
class ShownProp:
    """A prop of the picture; a size comes with the axis it is measured along, or not at all."""

    name: str
    size_cm: float | None = None
    size_axis: Axis | None = None
    # Where the package places the prop in this picture, such as on the desk.
    placed: str | None = None
    # The person of the same shows who holds the prop in a hand.
    held_by: str | None = None

    def __post_init__(self) -> None:
        held(self.name, is_text, "name", TEXT)
        held(self.size_cm, _is_size, "size_cm", _SIZE)
        held(self.size_axis, _is_axis, "size_axis", _AXIS)
        held(self.placed, is_text, "placed", TEXT)
        held(self.held_by, is_text, "held_by", TEXT)
        if (self.size_cm is None) != (self.size_axis is None):
            raise ShowsError("size_cm and size_axis must be stated together, or both left out")

    @classmethod
    def read(cls, raw: object, where: str) -> ShownProp:
        body = object_of(raw, where, PROP_FIELDS)
        size = member(body, "size_cm", where, _is_size, _SIZE)
        axis = member(body, "size_axis", where, _is_axis, _AXIS)
        if (size is None) != (axis is None):
            raise ShowsError(f"{where} must state size_cm and size_axis together, or neither")
        placed = member(body, "placed", where, is_text, TEXT)
        holder = member(body, "held_by", where, is_text, TEXT)
        return cls(_name(body, where), size, axis, placed, holder)

    def as_dict(self) -> dict[str, object]:
        return written(self, PROP_FIELDS)


def _stray_holder(
    people: tuple[ShownPerson, ...] | None, props: tuple[ShownProp, ...] | None
) -> str | None:
    """Why a prop's holder is no person of the same picture; None when every holder is one."""
    names = {person.name for person in people or ()}
    for prop in props or ():
        if prop.held_by is not None and prop.held_by not in names:
            listed = ", ".join(sorted(names)) if names else "nobody"
            return (
                f"{prop.name} is held_by {prop.held_by!r}, who is not among the people of the "
                f"picture ({listed})"
            )
    return None


@dataclass(frozen=True)
class ShownView:
    """The view of the place the picture is drawn from or staged from."""

    side: ViewSide
    size: ViewSize
    angle: ViewAngle

    def __post_init__(self) -> None:
        held(self.side, _is_view_side, "side", _VIEW_SIDE)
        held(self.size, _is_view_size, "size", _VIEW_SIZE)
        held(self.angle, _is_view_angle, "angle", _VIEW_ANGLE)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownView:
        body = object_of(raw, where, VIEW_FIELDS)
        return cls(
            side=required(body, "side", where, _is_view_side, _VIEW_SIDE),
            size=required(body, "size", where, _is_view_size, _VIEW_SIZE),
            angle=required(body, "angle", where, _is_view_angle, _VIEW_ANGLE),
        )

    def as_dict(self) -> dict[str, object]:
        return written(self, VIEW_FIELDS)


@dataclass(frozen=True)
class ShownBlockouts:
    """The grey-box pictures of the set, as an input holds them: from above, and from the camera."""

    iso: str | None = None
    camera: str | None = None

    def __post_init__(self) -> None:
        held(self.iso, is_text, "iso", TEXT)
        held(self.camera, is_text, "camera", TEXT)
        if self.iso is None and self.camera is None:
            raise ShowsError("blockouts must name iso, camera or both")

    @classmethod
    def read(cls, raw: object, where: str) -> ShownBlockouts:
        body = object_of(raw, where, BLOCKOUT_FIELDS)
        if not body:
            raise refused(where, "an object naming iso, camera or both", raw)
        return cls(
            iso=member(body, "iso", where, is_text, TEXT),
            camera=member(body, "camera", where, is_text, TEXT),
        )

    def as_dict(self) -> dict[str, object]:
        return written(self, BLOCKOUT_FIELDS)


@dataclass(frozen=True)
class ShownPlace:
    """The place of the picture as the package describes it."""

    name: str
    spec: str | None = None
    time_of_day: str | None = None
    lighting: str | None = None
    # Set when the picture is a view of the place, or the shot is staged from one.
    view: ShownView | None = None
    # The floor plan drawn as grey boxes, which the judge holds the set against.
    blockouts: ShownBlockouts | None = None

    def __post_init__(self) -> None:
        held(self.name, is_text, "name", TEXT)
        for key in PLACE_FIELDS[1:4]:
            held(getattr(self, key), is_text, key, TEXT)
        if self.view is not None and not isinstance(self.view, ShownView):
            raise ShowsError(f"view must be a ShownView, got {self.view!r}")
        if self.blockouts is not None and not isinstance(self.blockouts, ShownBlockouts):
            raise ShowsError(f"blockouts must be ShownBlockouts, got {self.blockouts!r}")

    @classmethod
    def read(cls, raw: object, where: str) -> ShownPlace:
        body = object_of(raw, where, PLACE_FIELDS)
        return cls(
            name=_name(body, where),
            spec=member(body, "spec", where, is_text, TEXT),
            time_of_day=member(body, "time_of_day", where, is_text, TEXT),
            lighting=member(body, "lighting", where, is_text, TEXT),
            view=None if "view" not in body else ShownView.read(body["view"], f"{where}/view"),
            blockouts=(
                None
                if "blockouts" not in body
                else ShownBlockouts.read(body["blockouts"], f"{where}/blockouts")
            ),
        )

    def as_dict(self) -> dict[str, object]:
        found = written(self, PLACE_FIELDS)
        if self.view is not None:
            found["view"] = self.view.as_dict()
        if self.blockouts is not None:
            found["blockouts"] = self.blockouts.as_dict()
        return found


@dataclass(frozen=True)
class ShownLight:
    """A source of light and its side, as the camera of the request sees it."""

    source: str
    side: LightSide

    def __post_init__(self) -> None:
        held(self.source, is_text, "source", TEXT)
        held(self.side, _is_light_side, "side", _LIGHT_SIDE)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownLight:
        body = object_of(raw, where, LIGHT_FIELDS)
        return cls(
            source=required(body, "source", where, is_text, TEXT),
            side=required(body, "side", where, _is_light_side, _LIGHT_SIDE),
        )

    def as_dict(self) -> dict[str, object]:
        return written(self, LIGHT_FIELDS)


def read_lights(body: Mapping[str, object], where: str) -> tuple[ShownLight, ...] | None:
    """The `light` list of an object; the contract wants at least one source when it is there."""
    found = each(body, "light", where, ShownLight.read)
    if found == ():
        raise refused(f"{where}/light", "a list of at least one source", [])
    return found


@dataclass(frozen=True)
class ShownMedium:
    """The medium of the film, as the brief names its style family."""

    family: Family

    def __post_init__(self) -> None:
        held(self.family, _is_family, "family", _FAMILY)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownMedium:
        body = object_of(raw, where, MEDIUM_FIELDS)
        return cls(family=required(body, "family", where, _is_family, _FAMILY))

    def as_dict(self) -> dict[str, object]:
        return written(self, MEDIUM_FIELDS)


@dataclass(frozen=True)
class ShownCover:
    """A picture made as the cover of the film; `title` is the text it must carry, if any."""

    title: str | None = None

    def __post_init__(self) -> None:
        held(self.title, is_text, "title", TEXT)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownCover:
        body = object_of(raw, where, COVER_FIELDS)
        return cls(title=member(body, "title", where, is_text, TEXT))

    def as_dict(self) -> dict[str, object]:
        return written(self, COVER_FIELDS)


@dataclass(frozen=True)
class RequestShows:
    """A key the exporter left out is None; an empty list of people says that nobody is shown."""

    people: tuple[ShownPerson, ...] | None = None
    extras: tuple[ShownExtras, ...] | None = None
    props: tuple[ShownProp, ...] | None = None
    place: ShownPlace | None = None
    motion: ShownMotion | None = None
    # None says nothing, which the contract reads as colour.
    palette: Palette | None = None
    # None leaves the free-text lighting of the place as the only word on the light.
    light: tuple[ShownLight, ...] | None = None
    medium: ShownMedium | None = None
    cover: ShownCover | None = None

    def __post_init__(self) -> None:
        held(self.palette, _is_palette, "palette", _PALETTE)
        if self.light == ():
            raise ShowsError("light must hold at least one source, or be left out")
        if self.extras == ():
            raise ShowsError("extras must hold at least one group, or be left out")
        stray = _stray_holder(self.people, self.props)
        if stray is not None:
            raise ShowsError(stray)

    @property
    def held_props(self) -> tuple[ShownProp, ...]:
        return tuple(prop for prop in self.props or () if prop.held_by is not None)

    @classmethod
    def read(cls, raw: object, where: str) -> RequestShows:
        """The `shows` of one request; `where` names its place, such as `requests[2]/shows`."""
        body = object_of(raw, where, FIELDS)
        people = each(body, "people", where, ShownPerson.read)
        props = each(body, "props", where, ShownProp.read)
        stray = _stray_holder(people, props)
        if stray is not None:
            raise ShowsError(f"{where}/props: {stray}")
        return cls(
            people=people,
            extras=each(body, "extras", where, ShownExtras.read),
            props=props,
            place=ShownPlace.read(body["place"], f"{where}/place") if "place" in body else None,
            motion=ShownMotion.read(body["motion"], f"{where}/motion")
            if "motion" in body
            else None,
            palette=member(body, "palette", where, _is_palette, _PALETTE),
            light=read_lights(body, where),
            medium=ShownMedium.read(body["medium"], f"{where}/medium")
            if "medium" in body
            else None,
            cover=ShownCover.read(body["cover"], f"{where}/cover") if "cover" in body else None,
        )

    def as_dict(self) -> dict[str, object]:
        """The keys that are set, as the plan writes them, in the order of the contract."""
        found: dict[str, object] = {}
        if self.people is not None:
            found["people"] = [person.as_dict() for person in self.people]
        if self.extras is not None:
            found["extras"] = [group.as_dict() for group in self.extras]
        if self.props is not None:
            found["props"] = [prop.as_dict() for prop in self.props]
        if self.place is not None:
            found["place"] = self.place.as_dict()
        if self.motion is not None:
            found["motion"] = self.motion.as_dict()
        if self.palette is not None:
            found["palette"] = self.palette
        if self.light is not None:
            found["light"] = [light.as_dict() for light in self.light]
        if self.medium is not None:
            found["medium"] = self.medium.as_dict()
        if self.cover is not None:
            found["cover"] = self.cover.as_dict()
        return found
