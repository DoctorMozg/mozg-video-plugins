"""The prompts of a plate and of a music cue, put together in the order their profiles name."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from dramakit.export_budget import Trim, char_count
from dramakit.export_eyeline import eyeline_sentences
from dramakit.export_index import SubjectKind
from dramakit.export_opening import Opening
from dramakit.export_scale import scale_sentences
from dramakit.export_text import (
    mid_sentence,
    optional_sentence,
    possessive,
    sentence,
    text_or_none,
    tokens_phrase,
)
from dramakit.export_video_prompt import lights_phrase
from dramakit.export_wording import (
    ONE_CANVAS,
    PLAIN_GROUND,
    PLAIN_SURFACES,
    STYLE_IS_LOOK_ONLY,
    names_a_ground,
)
from dramakit.family_terms import StyleKind, StyleWords
from dramakit.package import Character, Look, Prop
from dramakit.place_view import PlaceView
from dramakit.plan_sight import out_of_view
from dramakit.profile_values import ImagePart, MusicPart
from dramakit.text import spelling_key
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

# The top of the scale of the intensity of a cue, which the contract fixes at 3.
TOP_INTENSITY = 3

# A character, a look or a prop is drawn once and sent to many shots, so its plate is lit evenly;
# a light of its own would travel into every one of them.
_EVENLY_LIT = (SubjectKind.CHARACTER, SubjectKind.PROP, SubjectKind.LOOK)
_EVEN_LIGHT = (
    "Light the subject evenly with soft, neutral light and faint shadows; "
    "any other lighting in this prompt belongs to the scenes, not to this plate."
)
# A place is drawn once and sent to every shot in it, so its plate holds nothing a scene brings,
# however the style line reads; the first sentence came back clean on four place plates.
_EMPTY_PLACE = (
    "Only the place itself: no people, no props, nothing lying on the ground, no text, captions "
    "or labels. Any object, creature or effect the style names belongs to the scenes, not to "
    "this plate."
)
# How a size asks a frame to be held so that a face in it is large enough to carry over. A wide
# size has no entry: a figure that small cannot hold a face.
_FRAMED = {
    "extreme close up": "with {face} filling it",
    "close up": "on the head and shoulders",
    "medium close up": "from the chest up",
    "medium": "from the waist up",
}
_STYLE_LIGHT_STAYS = "the light of the style falls on the place and the rest of the picture"
# A clause of a style line ends at a comma, a semicolon or a full stop that ends a sentence.
_CLAUSE_END = re.compile(r"[,;]|\.(?=\s|$)")


@dataclass(frozen=True)
class Parent:
    """A picture a plate starts from: the kind of asset it is, and what it shows."""

    kind: str
    subject: str | None = None
    # Whether the role sentence leaves out what the picture is used for.
    bare: bool = False

    @property
    def shown(self) -> str:
        if self.subject is None:
            return f"the {self.kind}"
        return f"the {self.kind} of {mid_sentence(self.subject)}"


@dataclass(frozen=True, kw_only=True)
class PlateView:
    """What a plate prompt says: the brief, its start pictures, the style and the subject shown."""

    brief: str
    parents: tuple[Parent, ...] = ()
    style_line: str | None = None
    shows: SubjectKind | None = None
    # The look this plate puts on the person its start pictures show; any other plate has none.
    look: Look | None = None
    # A frame poses what its start pictures show in one moment, so its brief may change them.
    composed: bool = False
    # A last frame that starts from the first frame of its shot: picture 1 is that frame.
    edits_first_frame: bool = False
    # The shot a frame opens or closes, which sets its framing, its people and the light on faces.
    opening: Opening | None = None
    # The props whose sizes the plate states, and the person they are measured against.
    props: tuple[Prop, ...] = ()
    measure: Character | None = None
    # A frame held close that starts from a picture of its place, which would carry its wide camera.
    backdrop: bool = False
    # The surface nearest the subject, which a frame held at a close size shows of its place.
    close_spec: str | None = None
    # The view of its place this plate draws: it keeps the place of its start picture and moves the
    # camera.
    place_view: PlaceView | None = None
    # A view drawn over the blockout of its plan camera, which the request sends before the
    # parents: the camera and the layout come from it.
    blockout: bool = False
    # The doors and windows the light names that the plan camera of the picture does not see.
    unseen: tuple[str, ...] = ()
    # Which wall of a whole place holds each door, window and stair; none for any other plate.
    walls: str | None = None
    # What a prompt over its word budget leaves out; the steps are cumulative.
    trim: Trim = Trim.NONE
    # A plate of a person, a look or a prop, which stands on a plain ground.
    plain_ground: bool = False
    # Whether the style line could be cleared of the clauses that name a place.
    style_cleared: bool = True
    # An edit asked for a portrait picture from pictures of another shape.
    portrait_edit: bool = False

    def __post_init__(self) -> None:
        require_text(self.brief, "the brief of a plate")


def compose_plate_prompt(view: PlateView, parts: Sequence[ImagePart]) -> str:
    """The sentences of the parts in the order given; a part with nothing to say is left out."""
    # An edit takes its framing and light from picture 1: a sentence of its own could pull the
    # last frame away from the first, and the take would zoom between them.
    framed = None if view.edits_first_frame else view.opening
    made = {
        ImagePart.INPUTS: [*_inputs(view), *([ONE_CANVAS] if view.portrait_edit else [])],
        ImagePart.BRIEF: [sentence(view.brief), *optional_sentence(view.walls)],
        ImagePart.SCALE: []
        if view.trim >= Trim.SCALE
        else scale_sentences(view.props, view.measure),
        ImagePart.FRAMING: [
            *([] if view.trim >= Trim.PICTURED else _framing(framed)),
            *([] if view.opening is None else eyeline_sentences(view.opening.gazes)),
        ],
        ImagePart.BACKDROP: [
            *(_backdrop(framed) if view.backdrop else []),
            *_close_detail(view),
        ],
        ImagePart.IDENTITY: _identity(view.opening),
        ImagePart.STYLE: _style(view),
        ImagePart.LIGHT: (
            []
            if view.trim >= Trim.LIGHT
            else [*_closing(view.shows), *_face_light(framed), *out_of_view(view.unseen)]
        ),
    }
    return " ".join(line for part in parts for line in made[part])


def _style(view: PlateView) -> list[str]:
    """The style line, then the ground a plate of a person or a prop stands on; a style line whose
    place clauses could not be cut out is said to give the look only.
    """
    ground = []
    if view.plain_ground:
        # A brief that names its own ground, such as chroma green for keying, keeps it alone.
        plain = [] if names_a_ground(view.brief) else [PLAIN_GROUND]
        ground = plain if view.style_cleared else [*plain, STYLE_IS_LOOK_ONLY]
    return [*optional_sentence(view.style_line), *ground]


def compose_within(
    view: PlateView, parts: Sequence[ImagePart], limit: int
) -> tuple[str, int, Trim]:
    """The prompt of a plate, leaving out the light and the rest in the order of `Trim`, one step
    at a time until it runs `limit` characters or less; the anchors of its people and its style
    stay. With how many characters it ran before the first step and the last step taken, or 0 and
    NONE when it was said whole.
    """
    whole = compose_plate_prompt(view, parts)
    prompt = whole
    reached = Trim.NONE
    for step in Trim:
        if char_count(prompt) <= limit:
            break
        if step is not Trim.NONE:
            prompt = compose_plate_prompt(replace(view, trim=step), parts)
            reached = step
    if prompt == whole:
        return whole, 0, Trim.NONE
    LOG.info(
        "a plate prompt trimmed from %d to %d characters", char_count(whole), char_count(prompt)
    )
    return prompt, char_count(whole), reached


def _inputs(view: PlateView) -> list[str]:
    parents = view.parents
    if view.trim >= Trim.ROLES:
        parents = tuple(replace(each, bare=True) for each in parents)
    if view.blockout and view.place_view is not None:
        return [_over_blockout(parents, view.place_view)]
    if not parents:
        return []
    if view.look is not None:
        return [_dressing(parents, view.look)]
    if view.place_view is not None:
        return [_redrawing(parents, view.place_view)]
    if view.edits_first_frame:
        return [_editing(parents)]
    if view.composed:
        return [_composing(parents)]
    product = next((n for n, each in enumerate(parents, 1) if each.kind == PRODUCT_PHOTO), None)
    if product is not None:
        return [
            f"{_roles(parents)} Keep the product exactly as Image {product} shows it: its shape, "
            "colours, label and every printed word, letter for letter."
        ]
    return [f"{_roles(parents)} Keep these as the pictures show them. {PLAIN_SURFACES}"]


# The kind a start picture is given when it is the user's photo of an ad's product.
PRODUCT_PHOTO = "product photo"

# What a start picture is used for, by the words its kind holds, first match; each names the
# attributes to keep, since a picture kept "as designed" carries over whatever else it shows.
_USED_FOR = (
    (PRODUCT_PHOTO, "the product, its label and printed words"),
    ("face view", "the face"),
    ("identity master", "the face, hair and build of the person"),
    ("garment", "the cut, colour and material of the clothes"),
    ("first frame", "the framing, place, light and people"),
    ("character", "the face, hair, build and clothes of the person"),
    ("location", "the layout, materials, colours and light of the place"),
    ("prop", "the shape, colour and material of the object"),
)
_USED_FOR_ANYTHING = "what it shows"


def _used_for(parent: Parent) -> str:
    kind = spelling_key(parent.kind)
    return next((used for word, used in _USED_FOR if word in kind), _USED_FOR_ANYTHING)


def _roles(parents: Sequence[Parent], first: int = 1) -> str:
    """One sentence for each start picture, naming it by its position and the one thing it gives."""
    return " ".join(
        f"Image {number} is {each.shown}."
        if each.bare
        else f"Image {number} is {each.shown}, used only for {_used_for(each)}."
        for number, each in enumerate(parents, first)
    )


def _person_at(parents: Sequence[Parent]) -> int:
    """The position of the picture that shows the person: the identity master, else a sheet of
    the character, else the first.
    """
    for word in ("identity master", "character"):
        for number, each in enumerate(parents, 1):
            if word in each.kind.lower():
                return number
    return 1


def _garment_at(parents: Sequence[Parent]) -> int | None:
    return next(
        (number for number, each in enumerate(parents, 1) if "garment" in each.kind.lower()), None
    )


def _dressing(parents: Sequence[Parent], look: Look) -> str:
    """A plate that puts a look on a person keeps the person's features; the brief gives the
    clothes, and the clothes of the picture are not used.
    """
    person = f"Image {_person_at(parents)}"
    hair = "" if text_or_none(look.hair) is None else " and with their hair styled"
    if (garment := _garment_at(parents)) is not None:
        return (
            f"{_roles(parents)} Show the person from {person} wearing the clothes from "
            f"Image {garment}{hair} as this brief says. Ensure the features of the person from "
            f"{person} remain completely unchanged."
        )
    return (
        f"{_roles(parents)} Show the person from {person} dressed{hair} as this brief says; "
        f"their clothing from {person} is not used. Ensure the features of the person from "
        f"{person} remain completely unchanged."
    )


def _redrawing(parents: Sequence[Parent], view: PlaceView) -> str:
    """A view of a place is a new picture told in words, camera first; its start pictures are
    references for the place's materials and light, since an edit keeps the camera of its input.
    """
    kept = "materials, fittings, colours and light"
    own_light = None
    if view.light is not None:
        kept = "materials, fittings and colours"
        own_light = f"The light in this picture is {view.light}."
    lines = [
        view.camera(),
        f"{_roles(parents)} Use Image 1 as the reference for the {kept} of this place; this is a "
        "new picture drawn from the description, with a framing, camera position and distance of "
        "its own.",
        own_light,
        view.swapped_sides(),
    ]
    return " ".join(line for line in lines if line is not None)


def _over_blockout(parents: Sequence[Parent], view: PlaceView) -> str:
    """A view drawn over the grey boxes of its floor plan keeps their camera and layout, and takes
    only its surfaces from its other pictures: the route that held a set in one run, where the
    layout in words did not (one 12-shot ad, 2026-11-14, UNTESTED beyond it).
    """
    kept = (
        "materials, fittings, colours and light"
        if view.light is None
        else "materials, fittings and colours"
    )
    lines = [
        "Image 1 is a grey-box blockout of this place, drawn from its floor plan. Keep its camera, "
        "its framing and the position, size, facing and count of everything in it; change only "
        "the grey surfaces into the real ones.",
        _roles([replace(each, bare=True) for each in parents], first=2) if parents else None,
        f"Use {_after_the_first(len(parents))} only for the {kept} of this place, never for its "
        "layout or camera."
        if parents
        else None,
        None if view.light is None else f"The light in this picture is {view.light}.",
        view.swapped_sides(),
    ]
    return " ".join(line for line in lines if line)


def _after_the_first(count: int) -> str:
    return "Image 2" if count == 1 else f"Images 2 to {count + 1}"


def _composing(parents: Sequence[Parent]) -> str:
    """A first frame keeps who and what its pictures show; the brief sets the pose and the state."""
    return (
        f"{_roles(parents)} Compose what they show into the one moment this brief describes; "
        f"where the brief changes a pose or a state, the brief wins. {PLAIN_SURFACES}"
    )


def _editing(parents: Sequence[Parent]) -> str:
    """A last frame edits the first frame of its shot: the place and the people stay, the brief
    says what moves.
    """
    return (
        f"{_roles(parents)} Keep the place, light, framing and people of Image 1 as they are, and "
        "change only what this brief changes."
    )


def _framing(opening: Opening | None) -> list[str]:
    """How tight the frame is held, for a frame that shows a face; none for a wide size."""
    if opening is None or not opening.faces or opening.size is None:
        return []
    how = _FRAMED.get(spelling_key(opening.size))
    if how is None:
        return []
    many = len(opening.faces) > 1
    held = how.format(face="the faces" if many else "the face")
    return [f"Frame the picture {held}, {'every' if many else 'the whole'} face clearly seen."]


def _backdrop(opening: Opening | None) -> list[str]:
    """The camera of a close frame in words, and its place picture as only the background, since an
    edit keeps the camera of the pictures it starts from.
    """
    if opening is None:
        return []
    names = [mid_sentence(each.name) for each in opening.people]
    fills = "fills" if len(names) <= 1 else "fill"
    who = tokens_phrase(names) or "the subject"
    return [
        f"The camera is close: {who} {fills} the frame, and the place picture is "
        "only the background."
    ]


def _close_detail(view: PlateView) -> list[str]:
    """What a close frame shows of its place; an edit keeps the place of picture 1 as it is."""
    if view.close_spec is None or view.edits_first_frame:
        return []
    return [sentence(f"Of the place, the picture shows only {view.close_spec}")]


def _identity(opening: Opening | None) -> list[str]:
    """The anchors of each person in the frame, dressed by the look they wear in the shot."""
    if opening is None:
        return []
    return [line for each in opening.people for line in each.identity]


def _face_light(opening: Opening | None) -> list[str]:
    """Light on the faces, so that a style of hard or low light does not bury the features."""
    if opening is None or not opening.faces:
        return []
    names = [mid_sentence(each.name) for each in opening.faces]
    if len(names) == 1:
        face, features = f"{possessive(names[0])} face", "its features"
    else:
        face, features = f"the faces of {tokens_phrase(names)}", "their features"
    if opening.lights:
        lit = (
            f"Let the light of the scene, {lights_phrase(opening.lights)}, fall on {face} so "
            f"{features} read"
        )
    elif opening.scene_light:
        lit = f"Let a soft light of the scene fall on {face} so {features} read"
    else:
        lit = f"Light {face} from the front so {features} read"
    return [f"{lit}; {_STYLE_LIGHT_STAYS}."]


def _closing(shows: SubjectKind | None) -> list[str]:
    """The sentence that keeps a plate to its subject: even light, or an empty place."""
    if shows in _EVENLY_LIT:
        return [_EVEN_LIGHT]
    if shows is SubjectKind.LOCATION:
        return [_EMPTY_PLACE]
    return []


def without_words(style_line: str | None, words: StyleWords, kind: StyleKind) -> str | None:
    """The style line less each clause that holds a word of the kind; None when none is left."""
    line = text_or_none(style_line)
    if line is None or not words.said(kind, line):
        return line
    ends = [0, *(found.end() for found in _CLAUSE_END.finditer(line)), len(line)]
    kept: list[str] = []
    for clause in (line[start:end].strip() for start, end in pairwise(ends)):
        if not clause.strip(",;. "):
            continue
        if not words.said(kind, clause):
            opens = not kept or kept[-1].endswith(".")
            kept.append(clause[:1].upper() + clause[1:] if opens else clause)
        elif kept and clause.endswith("."):
            # The clause left out ended a sentence, so the clause before it ends one now.
            kept[-1] = f"{kept[-1].rstrip(',;.')}."
    return text_or_none(" ".join(kept).rstrip(",;"))


def compose_music_prompt(
    intent: str | None, tone: str | None, intensity: int | None, parts: Sequence[MusicPart]
) -> str:
    """The sentences of the parts in the order given; a part with nothing to say is left out."""
    made = {
        MusicPart.INTENT: optional_sentence(intent, "Instrumental music"),
        MusicPart.TONE: optional_sentence(tone, "Mood"),
        MusicPart.INTENSITY: (
            []
            if intensity is None
            else [f"Intensity: {intensity} on a scale from 0 to {TOP_INTENSITY}."]
        ),
    }
    return " ".join(line for part in parts for line in made[part])
