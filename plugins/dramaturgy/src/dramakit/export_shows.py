"""What the picture of a request is to show, and what a take is to do, as the package says it, for
the judges of the generation plan.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field
from types import MappingProxyType

from dramakit.export_anchors import outfit_worn
from dramakit.export_index import PackageIndex, SubjectKind
from dramakit.export_model import JsonObject
from dramakit.export_text import text_or_none, tidy_number
from dramakit.package import Camera, Character, Light, Location, Look, Package, Prop, Shot
from dramakit.package_terms import AudioContent, CameraSide, Face, LightSide, Palette, StyleFamily
from dramakit.place_view import PlaceView
from dramakit.shot_picture import ShotPicture

LOG = logging.getLogger(__name__)

# The markers of the pictures in a request's input that show a character, by the character's id.
PersonPictures = Mapping[str, Sequence[str]]
# The markers of the pictures that fix a character's face, by the character's id.
Identities = Mapping[str, str]
_FROM_REQUEST = "@ref:"
# The package names light sides from camera side a; from side b the frame is turned round.
_SEEN_FROM_B: Mapping[LightSide, LightSide] = MappingProxyType(
    {
        LightSide.LEFT: LightSide.RIGHT,
        LightSide.RIGHT: LightSide.LEFT,
        LightSide.FRONT: LightSide.BACK,
        LightSide.BACK: LightSide.FRONT,
        LightSide.ABOVE: LightSide.ABOVE,
    }
)


def _no_voices() -> Mapping[str, str]:
    return MappingProxyType({})


@dataclass(frozen=True)
class Voices:
    """Who is heard in a take: the speech request of each character's first line, by character
    id, and the characters whose line the take speaks.
    """

    first_lines: Mapping[str, str] = field(default_factory=_no_voices)
    speaking: frozenset[str] = frozenset()

    def heard(self, picture: ShotPicture) -> tuple[str, ...]:
        """The speech requests of the people in the picture, which a take of it waits for."""
        found = (self.first_lines.get(each.character.id) for each in picture.people)
        return tuple(dict.fromkeys(each for each in found if each is not None))


def first_lines(index: PackageIndex, voiced: frozenset[str]) -> Mapping[str, str]:
    """The speech request of each character's first line that has one, in package order."""
    found: dict[str, str] = {}
    for line in index.lines:
        speaker = line.part.speaker_ref
        if speaker is not None and line.part.id in voiced:
            found.setdefault(speaker, line.part.id)
    return MappingProxyType(found)


def speakers_in(index: PackageIndex, shot: Shot) -> frozenset[str]:
    """The characters whose line a lip-sync shot speaks, to a voice or in its own sound."""
    if shot.audio_content is not AudioContent.SPEECH_LIPSYNC:
        return frozenset()
    lines = index.lip_sync_lines_in(shot.id)
    return frozenset(each for line in lines if (each := line.part.speaker_ref) is not None)


@dataclass(frozen=True)
class Placed:
    """A subject the shot shows that an earlier shot of its scene put somewhere, and where."""

    name: str
    at: str
    # The name of the person whose hand holds the subject all through the shot, if one does.
    held_by: str | None = None


def shows_of_picture(
    picture: ShotPicture,
    pictures: PersonPictures,
    voices: Voices | None = None,
    view: PlaceView | None = None,
    placed: Mapping[str, Placed] | None = None,
    identities: Identities | None = None,
) -> JsonObject:
    """The people, props, place and light of a first frame, a last frame or a take of one shot, as
    the picture of that kind names them; the light is turned round for a camera on side b. Only
    a take is heard, so only a take has `voices`.
    """
    held = placed or {}
    masters = identities or {}
    names = {each.character.name for each in picture.people}
    shows: JsonObject = {
        "people": [
            _person(
                each.character,
                each.look,
                each.face,
                pictures,
                voices,
                _at(held.get(each.character.id)),
                masters.get(each.character.id),
                each.seen_in,
            )
            for each in picture.people
        ],
        "props": [_prop(each, held.get(each.id), names) for each in picture.props],
    }
    if picture.place is not None:
        shows["place"] = _place(picture.place, view)
    if lights := lights_seen(picture.place, picture.camera_side, view):
        shows["light"] = light_entries(lights)
    return shows


def identity_needs(shows: JsonObject) -> tuple[str, ...]:
    """The requests that make the pictures `shows` names as the face masters of its people."""
    people = shows.get("people")
    found = (
        each["identity"]
        for each in (people if isinstance(people, list) else [])
        if isinstance(each, dict) and isinstance(each.get("identity"), str)
    )
    return tuple(
        dict.fromkeys(m.removeprefix(_FROM_REQUEST) for m in found if m.startswith(_FROM_REQUEST))
    )


def lights_seen(
    place: Location | None, side: CameraSide | None, view: PlaceView | None = None
) -> tuple[Light, ...]:
    """The lights of a place as a camera on `side` sees them; with no side, from side a. A view
    that says its own light has none of the place's sources.
    """
    if place is None or (view is not None and view.light is not None):
        return ()
    if side is not CameraSide.B:
        return place.light
    return tuple(Light(source=each.source, side=_SEEN_FROM_B[each.side]) for each in place.light)


def light_entries(lights: Sequence[Light]) -> list[JsonObject]:
    """The lights as the generation-plan contract writes them."""
    return [{"source": each.source, "side": each.side.value} for each in lights]


def with_look(shows: JsonObject, palette: Palette, family: StyleFamily | None) -> JsonObject:
    """What a picture or a take shows, with the palette of the film where it is monochrome (the
    contract reads a palette left out as colour) and the medium where the brief names one.
    """
    found = dict(shows)
    if palette is not Palette.COLOUR:
        found["palette"] = palette.value
    if family is not None:
        found["medium"] = {"family": family.value}
    return found


def motion_of(shot: Shot, *, still: bool, hold_required: bool) -> JsonObject:
    """What the shot says its take does, from its first frame to its last, and the camera it
    asks for; empty when it says none of it. `still` is the decision of the camera vocabulary and
    `hold_required` says whether the cut depends on the framing holding.
    """
    motion: JsonObject = {}
    for key, value in (
        ("start_state", shot.start_state),
        ("action", shot.action),
        ("end_state", shot.end_state),
    ):
        if (said := text_or_none(value)) is not None:
            motion[key] = said
    if camera := _camera_words(shot.camera):
        motion["camera"] = camera
    # Written only when true: an absent key means the camera may move.
    if still:
        motion["static"] = True
        # False is written too: a plan that does not say leaves the hold a requirement.
        motion["hold_required"] = hold_required
    if not motion:
        LOG.debug("shot %s says nothing of its motion, so its take states none", shot.id)
    return motion


def shows_of_plate(
    package: Package,
    index: PackageIndex,
    subject_id: str | None,
    pictures: PersonPictures,
    view: PlaceView | None = None,
    identities: Identities | None = None,
) -> JsonObject:
    """A character plate shows that character, a look plate its wearer in it, a prop plate that
    prop and nobody, and a place plate that place with nobody and nothing in it. A plate is lit
    evenly, so it states no light.
    """
    kind = index.kind_of(subject_id)
    masters = identities or {}
    if kind is SubjectKind.CHARACTER and (character := package.character(subject_id or "")):
        return {
            "people": [_person(character, None, None, pictures, identity=masters.get(character.id))]
        }
    if kind is SubjectKind.LOOK and (wearer := package.wearer(subject_id or "")):
        look = next(each for each in wearer.looks if each.id == subject_id)
        return {"people": [_person(wearer, look, None, pictures, identity=masters.get(wearer.id))]}
    if kind is SubjectKind.PROP and (prop := package.prop(subject_id or "")):
        return {"people": [], "props": [_prop(prop)]}
    if kind is SubjectKind.LOCATION and (place := package.location(subject_id or "")):
        return {"people": [], "props": [], "place": _place(place, view)}
    LOG.debug(
        "the plate of %r shows a subject the package does not declare, so it states none",
        subject_id,
    )
    return {}


def _person(
    character: Character,
    look: Look | None,
    face: Face | None,
    pictures: PersonPictures,
    voices: Voices | None = None,
    placed: str | None = None,
    identity: str | None = None,
    seen_in: str | None = None,
) -> JsonObject:
    person: JsonObject = {"name": character.name}
    if character.has_height and character.height_cm is not None:
        person["height_cm"] = tidy_number(character.height_cm)
    if (wears := outfit_worn(character, look)) is not None:
        person["wears"] = wears
    if (build := _build_of(character)) is not None:
        person["build"] = build
    if face is not None:
        person["face"] = face.value
    if references := list(dict.fromkeys(pictures.get(character.id, ()))):
        person["references"] = references
    if identity is not None:
        person["identity"] = identity
    if voices is not None:
        if character.id in voices.speaking:
            person["speaks"] = True
        if (line := voices.first_lines.get(character.id)) is not None:
            person["voice"] = f"@ref:{line}"
    if seen_in is not None:
        person["seen_in"] = seen_in
    if placed is not None:
        person["placed"] = placed
    return person


def _build_of(character: Character) -> str | None:
    anchors = character.identity_anchors
    return None if anchors is None else text_or_none(anchors.build)


def _at(placed: Placed | None) -> str | None:
    return None if placed is None else placed.at


def _prop(prop: Prop, placed: Placed | None = None, people: Set[str] = frozenset()) -> JsonObject:
    """A prop as the picture shows it; a holder only where the picture shows that person too."""
    shown: JsonObject = {"name": prop.name}
    if prop.has_size and prop.size_cm is not None and prop.size_axis is not None:
        shown["size_cm"] = tidy_number(prop.size_cm)
        shown["size_axis"] = prop.size_axis.value
    if placed is not None:
        shown["placed"] = placed.at
        if placed.held_by is not None and placed.held_by in people:
            shown["held_by"] = placed.held_by
    return shown


def _place(place: Location, view: PlaceView | None = None) -> JsonObject:
    shown: JsonObject = {"name": place.name}
    for key, value in (
        ("spec", place.spec),
        ("time_of_day", place.time_of_day),
        ("lighting", place.lighting if view is None or view.light is None else view.light),
    ):
        if (said := text_or_none(value)) is not None:
            shown[key] = said
    if view is not None:
        shown["view"] = {
            "side": view.side.value,
            "size": view.size.value,
            "angle": view.angle.value,
        }
    return shown


def _camera_words(camera: Camera | None) -> JsonObject:
    """The size, angle and movement the camera names; its note is a direction, not a fact."""
    if camera is None:
        return {}
    words = {"size": camera.size, "angle": camera.angle, "movement": camera.movement}
    return {key: said for key, value in words.items() if (said := text_or_none(value)) is not None}
