"""The prompt of a video request, put together from the package in the order the profile names."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType

from dramakit.export_anchors import identity_sentences, look_sentences
from dramakit.export_budget import Trim, char_count
from dramakit.export_eyeline import Gaze, eyeline_sentences
from dramakit.export_h3_words import camera_lines, sound_fields, soundscape
from dramakit.export_refs import MediaRef
from dramakit.export_scale import scale_sentences
from dramakit.export_shows import Placed, lights_seen
from dramakit.export_text import (
    capitalised,
    comma_list,
    mid_sentence,
    optional_sentence,
    possessive,
    pronoun,
    sentence,
    text_or_none,
    tidy_number,
    tokens_phrase,
)
from dramakit.export_wording import NOBODY_SPEAKS
from dramakit.face_views import shows_face
from dramakit.package import Character, Light, Location, Look, Prop, Shot
from dramakit.package_terms import AudioContent, Face, Facing, LightSide, Screen, Turn
from dramakit.place_view import PlaceView
from dramakit.plan_sight import out_of_view
from dramakit.profile_values import VideoPart
from dramakit.shot_cuts import first_cut
from dramakit.shot_picture import Pictured, ShotPicture

LOG = logging.getLogger(__name__)

# The plugin's own words; no clip was made with and without them, so their effect is unmeasured.
ONE_TAKE = "One continuous shot, no cuts."
# Said after the camera of a static shot, which a generator may otherwise drift out of or push into.
FRAMING_HOLDS = "The camera stays locked off and the framing holds."
# Said of a take made against the vocal stem, so the generator adds nothing to the voice it hears.
VOCALS_ONLY = (
    "Audio: only the supplied singing voice, with no music, ambience, sound effects or other "
    "voices."
)


class Reach(StrEnum):
    """How far the camera of a shot stands from its people: at one of the wide sizes, or nearer."""

    NEAR = "near"
    WIDE = "wide"


@dataclass(frozen=True)
class VoiceRef:
    """A voice sent along with a lip-sync shot, and who speaks in it. A voice sent as the target
    audio of the request is no reference, so it has no token.
    """

    speaker: str | None
    ref: MediaRef | None
    # A sample gives the speaker's voice from another line, so its words are not to be spoken.
    sample: bool = False


@dataclass(frozen=True)
class Wearing:
    """A look a character wears in a shot, and whether a plate of that look goes with the shot."""

    look: Look
    has_plate: bool


def _no_refs() -> Mapping[str, tuple[MediaRef, ...]]:
    return MappingProxyType({})


@dataclass(frozen=True, kw_only=True)
class ShotView:
    """What a video prompt says of a shot: the shot, its subjects and the references of each."""

    shot: Shot
    style_line: str | None = None
    location: Location | None = None
    location_refs: tuple[MediaRef, ...] = ()
    # The view of the place the setting reference is, when the shot is staged from one.
    place_view: PlaceView | None = None
    characters: tuple[Character, ...] = ()
    props: tuple[Prop, ...] = ()
    subject_refs: Mapping[str, tuple[MediaRef, ...]] = field(default_factory=_no_refs)
    tail: MediaRef | None = None
    voices: tuple[VoiceRef, ...] = ()
    sounds: tuple[str, ...] = ()
    names: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    # Whether the camera of the shot is one of the still movements of the vocabulary.
    still_camera: bool = False
    # Whether the cut depends on that stillness; a still shot without it asks for a gentle move.
    hold_required: bool = False
    # Whether the shot is held at a close size, which shows the close detail of its place.
    close_camera: bool = False
    # Whether the picture shows a part of a figure: a close size, an insert or no face. What lies
    # out of that frame is left out of the prompt.
    tight: bool = False
    # What a prompt over its word budget leaves out; the steps are cumulative.
    trim: Trim = Trim.NONE
    # None when the shot names no size of the vocabulary.
    reach: Reach | None = None
    # Whether the take is made against the vocal stem of the song, not the full mix.
    vocals_only: bool = False
    # By character id; a character the shot gives no look is not here, and wears the anchors.
    wearing: Mapping[str, Wearing] = field(default_factory=lambda: MappingProxyType({}))
    # By character name, what the shot changes about them for the shots after it.
    becoming: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    # By subject id, the shown subjects that are held where an earlier shot of the scene put them.
    placed: Mapping[str, Placed] = field(default_factory=lambda: MappingProxyType({}))
    # Who the picture shows: the cast line names them, and the first with a height measures props.
    picture: ShotPicture = field(default_factory=lambda: ShotPicture((), (), None))
    # Where the eyes of each face turned to the camera go; said even of a tight shot.
    gazes: tuple[Gaze, ...] = ()
    # The doors and windows the light names that the plan camera of the shot's view does not see.
    unseen: tuple[str, ...] = ()
    # Whether an H3 endpoint makes the take, so the prompt follows the vendor's guide: a role for
    # each picture, the vendor's camera words and the two sound fields.
    h3_words: bool = False
    # The seconds the take is asked for, which an event sound is timed inside; None where unknown.
    asked_s: float | None = None
    # By character id, the picture that fixes the person's face when the plan names one.
    identity: Mapping[str, MediaRef] = field(default_factory=lambda: MappingProxyType({}))


Part = Callable[[ShotView], list[str]]

_FIELDS = ("overall_soundscape:", "non_diegetic_music:")

# A picture of a character in other clothes lends the person, and not what they wear in the shot.
_NOT_COPIED = "the pose, background or lighting"
_NOT_COPIED_IN_OTHER_CLOTHES = "the clothes, pose, background or lighting"
_PLACES = {
    Screen.LEFT: "on the left of the frame",
    Screen.CENTER: "in the center of the frame",
    Screen.RIGHT: "on the right of the frame",
}
_FACINGS = {
    Facing.LEFT: "facing left",
    Facing.RIGHT: "facing right",
    Facing.CAMERA: "facing the camera",
    Facing.AWAY: "facing away from the camera",
}
# A size that already ends this way is not followed by the word shot.
_COMPLETE_SIZES = ("shot", "close-up")
# Where a light comes from, as the camera of the shot sees it.
_FROM = {
    LightSide.LEFT: "from the left",
    LightSide.RIGHT: "from the right",
    LightSide.FRONT: "from the front",
    LightSide.BACK: "from behind",
    LightSide.ABOVE: "from above",
}


@dataclass(frozen=True)
class ComposedPrompt:
    """The prompt of a shot, the parts that said something in it in the order they stand, and the
    sentences each of those parts said.
    """

    text: str
    parts: tuple[VideoPart, ...]
    said: Mapping[VideoPart, tuple[str, ...]] = field(default_factory=lambda: MappingProxyType({}))
    # The last step of the trim this prompt was made with, and how many characters it ran before
    # it; NONE and 0 when it was said whole.
    trimmed: Trim = Trim.NONE
    chars_before: int = 0


def compose_video_prompt(view: ShotView, parts: Sequence[VideoPart]) -> ComposedPrompt:
    """The sentences of the parts in the order given; a part with nothing to say is left out."""
    said = [(part, _PARTS[part](view)) for part in parts]
    spoken = [(part, lines) for part, lines in said if lines]
    return ComposedPrompt(
        _joined([line for _, lines in spoken for line in lines]),
        tuple(part for part, _ in spoken),
        MappingProxyType({part: tuple(lines) for part, lines in spoken}),
    )


def _joined(lines: Sequence[str]) -> str:
    """The sentences in one paragraph; the sound fields of an H3 prompt go last, a line each."""
    body = [line for line in lines if not line.startswith(_FIELDS)]
    fields = [line for line in lines if line.startswith(_FIELDS)]
    return "\n".join([" ".join(body), *fields])


def compose_within(view: ShotView, parts: Sequence[VideoPart], limit: int) -> ComposedPrompt:
    """The prompt of the parts, leaving out the light and the rest in the order of `Trim`, one
    step at a time until it runs `limit` characters or less. One that still runs over keeps every
    identity anchor, the place, the style and every word of the story.
    """
    whole = compose_video_prompt(view, parts)
    composed = whole
    trimmed = Trim.NONE
    for step in Trim:
        if char_count(composed.text) <= limit:
            break
        if step is Trim.NONE:
            continue
        composed = compose_video_prompt(replace(view, trim=step), parts)
        trimmed = step
    if composed.text == whole.text:
        return whole
    before = char_count(whole.text)
    LOG.info(
        "shot %s: prompt trimmed from %d to %d characters (ceiling %d)",
        view.shot.id,
        before,
        char_count(composed.text),
        limit,
    )
    return replace(composed, trimmed=trimmed, chars_before=before)


def _continuation(view: ShotView) -> list[str]:
    if view.tail is None:
        return []
    return [
        f"Continue after the final moment of {view.tail.token}; preserve its velocity, camera "
        "direction, spatial state and momentum, and do not replay, restart, loop or summarize it."
    ]


def _style(view: ShotView) -> list[str]:
    return optional_sentence(view.style_line)


def _only_from(subject: str, refs: Sequence[MediaRef], what: str, ignored: str) -> str:
    tokens = [ref.token for ref in refs]
    return (
        f"{subject}{what} comes only from {tokens_phrase(tokens)}; "
        f"do not copy {ignored} from {pronoun(len(tokens))}."
    )


def _location(view: ShotView) -> list[str]:
    """The place in the words of the package: the whole of it, or at a close size the surface
    nearest the subject, when the place names one.
    """
    place = view.location
    if place is None:
        return []
    detail = place.spec
    seen_from = view.place_view if view.location_refs else None
    close = text_or_none(place.close_spec) if view.close_camera or view.tight else None
    if seen_from is not None:
        LOG.debug(
            "shot %s is staged from a view, so it names that view of %s", view.shot.id, place.id
        )
        detail = seen_from.setting_words()
    elif close is not None:
        LOG.debug(
            "shot %s is held close, so it shows the close detail of %s", view.shot.id, place.id
        )
        detail = close
    elif view.tight:
        LOG.debug(
            "shot %s is held tight, so it is told none of the room of %s", view.shot.id, place.id
        )
        detail = ""
    lit = None if view.trim >= Trim.LIGHT else _lighting_of(place, seen_from)
    lines = [sentence("Setting: " + comma_list([place.name, detail, place.time_of_day, lit]))]
    if lit is not None:
        lines.extend(out_of_view(view.unseen))
    if view.location_refs and view.h3_words:
        lines.extend(_place_roles(view, place))
    elif view.location_refs and view.place_view is not None:
        tokens = tokens_phrase([ref.token for ref in view.location_refs])
        lines.append(
            f"The setting comes only from {tokens}, a view of the place from the camera of this "
            f"shot; do not copy people from {pronoun(len(view.location_refs))}."
        )
    elif view.location_refs:
        lines.append(
            _only_from("The setting", view.location_refs, "", "people or the camera angle")
        )
    return lines


def _lighting_of(place: Location, seen_from: PlaceView | None) -> str | None:
    """The words for how the place is lit, or for how the view of it is when it says so."""
    if seen_from is not None and seen_from.light is not None:
        return seen_from.light
    return place.lighting


def _place_roles(view: ShotView, place: Location) -> list[str]:
    """One sentence for each picture of the place, naming the one job it has."""
    what = "a view of the place from the camera of this shot" if view.place_view else "the place"
    used = ""
    if view.trim < Trim.ROLES:
        used = (
            f", used only for {mid_sentence(place.name)}, its fittings, materials, colours "
            "and light"
        )
    return [sentence(f"{ref.token} is {what}{used}") for ref in view.location_refs]


def lights_phrase(lights: Sequence[Light]) -> str:
    """`low sun from the left and paraffin lamp from above`, in the words of the package."""
    return tokens_phrase([f"{each.source} {_FROM[each.side]}" for each in lights])


def _setting_light(view: ShotView, names: Sequence[str]) -> list[str]:
    """A plate is lit evenly, so a character drawn from one is lit as the setting is: by each
    source from its side when the place names them, else as its words say.
    """
    place = view.location
    if place is None or not names or view.trim >= Trim.LIGHT:
        return []
    staging = view.shot.staging
    seen_from = view.place_view if view.location_refs else None
    lights = lights_seen(place, None if staging is None else staging.camera_side, seen_from)
    who = tokens_phrase([mid_sentence(name) for name in names])
    if lights:
        return [
            f"Light {who} as the setting is lit, by {lights_phrase(lights)}, not by the even "
            "light of the reference pictures."
        ]
    if text_or_none(_lighting_of(place, seen_from)) is None:
        return []
    return [f"Light {who} as the setting is lit."]


def _characters(view: ShotView) -> list[str]:
    lines: list[str] = []
    with_plate: list[str] = []
    faces = {each.character.id: each.face for each in view.picture.people}
    for character in view.characters:
        wearing = view.wearing.get(character.id)
        refs = view.subject_refs.get(character.id, ())
        look = None if wearing is None else wearing.look
        lines.extend(
            identity_sentences(
                character,
                look,
                tight=view.tight,
                face=faces.get(character.id),
            )
        )
        if refs and view.h3_words:
            with_plate.append(character.name)
            lines.extend(_person_roles(view, character, refs, wearing))
        elif refs:
            with_plate.append(character.name)
            lines.append(
                _only_from(possessive(character.name), refs, " identity", _not_copied(wearing))
            )
    lines.extend(_head_and_shoulders(view))
    lines.extend(_setting_light(view, with_plate))
    return lines


def _person_roles(
    view: ShotView, character: Character, refs: Sequence[MediaRef], wearing: Wearing | None
) -> list[str]:
    """One short line for each picture of a person, naming what it gives when that is not all of
    them. Where the plan names a picture that fixes the face, only it gives the face and every
    other picture the clothes alone.
    """
    who = mid_sentence(character.name)
    own = possessive(who)
    master = view.identity.get(character.id)
    in_words = wearing is not None and not wearing.has_plate
    lines = []
    for ref in refs:
        if master is None:
            # A picture that gives the whole person needs no list of what it gives.
            used = f"{own} face, hair and build" if in_words else who
            lines.append(sentence(f"{ref.token}: {used}"))
        elif ref == master:
            lines.append(sentence(f"{ref.token}: {own} face, hair and build"))
        else:
            lines.append(sentence(f"{ref.token}: {own} clothes in this shot, not the face"))
    if in_words:
        lines.append(sentence(f"{capitalised(own)} clothes are the ones this prompt names"))
    return lines


def _head_and_shoulders(view: ShotView) -> list[str]:
    """At a close size the picture holds a face and little else, whatever the references show."""
    if not view.close_camera:
        return []
    seen = [each for each in view.picture.people if each.face is None and each.staged is not None]
    return [
        sentence(
            f"Only the head and shoulders of {mid_sentence(each.character.name)} are in the frame"
        )
        for each in seen
    ]


def _not_copied(wearing: Wearing | None) -> str:
    in_other_clothes = wearing is not None and not wearing.has_plate
    return _NOT_COPIED_IN_OTHER_CLOTHES if in_other_clothes else _NOT_COPIED


def _props(view: ShotView) -> list[str]:
    lines: list[str] = []
    for prop in view.props:
        refs = view.subject_refs.get(prop.id, ())
        if not (refs and view.trim >= Trim.PICTURED):
            lines.extend(optional_sentence(prop.spec, prop.name))
        if refs and view.h3_words:
            used = (
                "" if view.trim >= Trim.ROLES else ", used only for its shape, colour and material"
            )
            lines.extend(
                sentence(f"{ref.token} is {mid_sentence(prop.name)}{used}") for ref in refs
            )
        elif refs:
            lines.append(
                _only_from(possessive(prop.name), refs, " design", "the background or lighting")
            )
    return lines


def _scale(view: ShotView) -> list[str]:
    if view.trim >= Trim.SCALE:
        return []
    return scale_sentences(view.props, view.picture.measure)


def _cast(view: ShotView) -> list[str]:
    """A look line for each person of the picture, so that a person who comes into view or turns
    to the lens has a face to be drawn from; a prompt on a first frame has no other.
    """
    return [
        line
        for each in view.picture.people
        for line in look_sentences(each.character, each.look, each.face)
    ]


def _staging(view: ShotView) -> list[str]:
    staging = view.shot.staging
    held = [sentence(f"{capitalised(each.name)} is {each.at}") for each in view.placed.values()]
    if staging is None:
        return held
    if not staging.subjects:
        return ["Nobody is in the frame."]
    eyeline = eyeline_sentences(view.gazes)
    if view.tight or view.trim >= Trim.POSITIONS:
        return [*held, *eyeline]
    return [
        *(
            f"{capitalised(view.names.get(each.id, each.id))} is {_PLACES[each.screen]}, "
            f"{_FACINGS[each.facing]}."
            for each in staging.subjects
        ),
        *held,
        *eyeline,
    ]


def _start_state(view: ShotView) -> list[str]:
    return optional_sentence(view.shot.start_state, "Starting state")


def _action(view: ShotView) -> list[str]:
    return optional_sentence(view.shot.action)


def _camera(view: ShotView) -> list[str]:
    camera = view.shot.camera
    if camera is None:
        return []
    size = camera.size
    if size is not None and not size.endswith(_COMPLETE_SIZES):
        size = f"{size} shot"
    moves = comma_list([size, camera.angle, camera.movement])
    note = text_or_none(camera.note)
    if note:
        moves = f"{moves}; {note}" if moves else note
    return [sentence(f"Camera: {moves}")] if moves else []


def _one_take(view: ShotView) -> list[str]:
    """Asks for one shot, unless the words of the shot name a cut of their own."""
    shot = view.shot
    note = None if shot.camera is None else shot.camera.note
    cut = first_cut(shot.action, shot.start_state, shot.end_state, note)
    if cut is None:
        return [ONE_TAKE]
    LOG.debug("shot %s names a cut (%r), so its prompt does not ask for one shot", shot.id, cut)
    return []


def _framing_holds(view: ShotView) -> list[str]:
    return [FRAMING_HOLDS] if view.still_camera and view.hold_required else []


def _camera_and_take(view: ShotView) -> list[str]:
    if view.h3_words:
        return _h3_camera(view)
    return [*_camera(view), *_framing_holds(view), *_one_take(view)]


def _h3_camera(view: ShotView) -> list[str]:
    """The size and angle, then one move in the vendor's words; a close shot with no move of its
    own is held still, so that nothing in it reads as a new space that asks for a cut.
    """
    camera = view.shot.camera
    framed: list[str] = []
    if camera is not None:
        size = camera.size
        if size is not None and not size.endswith(_COMPLETE_SIZES):
            size = f"{size} shot"
        framing = comma_list([size, camera.angle])
        note = text_or_none(camera.note)
        framing = f"{framing}; {note}" if framing and note else framing or note or ""
        framed = [sentence(f"Camera: {framing}")] if framing else []
    still = view.close_camera or view.tight
    return [*framed, *camera_lines(view.shot, hold_still=still, with_note=False)]


def _h3_sound(view: ShotView) -> list[str]:
    heard = soundscape(
        view.shot,
        sounds=view.sounds,
        voice=voice_statement(view),
        vocals_only=view.vocals_only,
        duration_s=view.asked_s,
    )
    return sound_fields(heard)


def _audio(view: ShotView) -> list[str]:
    if view.h3_words:
        return _h3_sound(view)
    content = view.shot.audio_content
    if content is AudioContent.SPEECH_LIPSYNC:
        return _voices(view)
    if content is AudioContent.AMBIENCE:
        heard = "; ".join(view.sounds) or "the natural ambience of the setting"
        return [sentence(f"Audio: {heard}, no music; {NOBODY_SPEAKS}")]
    if content is AudioContent.SYNC_SFX:
        return [_event_sound(view)]
    return []


def _event_sound(view: ShotView) -> str:
    """The sound of the event on screen, at the second of the take where it sounds."""
    heard = "; ".join(view.sounds) or "the sound of the event on screen"
    at = view.shot.event_s
    when = "" if at is None else f" at {tidy_number(at)} s"
    # The plugin's own words; whether a generator lands the sound on that second is UNTESTED.
    return sentence(f"Audio: {heard}, in sync with the picture{when}, no music; {NOBODY_SPEAKS}")


def _voice_clause(view: ShotView) -> str | None:
    """Whose voice the take carries and that its lips and timing follow it; None where the shot
    speaks no line.
    """
    spoken = [voice for voice in view.voices if not voice.sample]
    if not spoken:
        return None
    carried = " and ".join(_carries(voice) for voice in spoken)
    own = "its" if len(spoken) == 1 else "their"
    return (
        f"{carried}; preserve {own} spoken voice and timing, with precise lip articulation and "
        "continuous natural micro-expressions"
    )


def _sample_sentences(view: ShotView) -> list[str]:
    return [_sample(voice) for voice in view.voices if voice.sample]


def _two_shot(view: ShotView) -> list[str]:
    """Beside a speaker whose face shares the frame, the speaker's lips shape every syllable and
    the others' stay shut. The plugin's own words after two smiling H3 Max two-shots whose mouths
    did not follow the speech (a field report); their effect is UNTESTED."""
    speaking = {voice.speaker for voice in view.voices if not voice.sample and voice.speaker}
    faces = [each for each in view.picture.people if each.face is None]
    names = {each.character.name for each in faces}
    speakers = sorted(speaking & names)
    listeners = [
        mid_sentence(each.character.name) for each in faces if each.character.name not in speaking
    ]
    if not speakers or not listeners:
        return []
    who = tokens_phrase([mid_sentence(name) for name in speakers])
    verb = "keeps" if len(listeners) == 1 else "keep"
    return [
        sentence(
            f"{capitalised(who)} shape{'s' if len(speakers) == 1 else ''} every syllable with the "
            f"lips, even through a smile, and {tokens_phrase(listeners)} {verb} the mouth closed "
            f"while {who} speak{'s' if len(speakers) == 1 else ''}"
        )
    ]


def voice_statement(view: ShotView) -> str | None:
    """What a take is told of its voice and of the samples it is sent, as a run of sentences."""
    clause = _voice_clause(view)
    if clause is None:
        return None
    return " ".join([f"{clause}.", *_sample_sentences(view), *_two_shot(view)])


def _voices(view: ShotView) -> list[str]:
    clause = _voice_clause(view)
    if clause is None:
        return []
    return [f"Audio: {clause}. Add no music.", *_sample_sentences(view), *_two_shot(view)]


def _carries(voice: VoiceRef) -> str:
    # The plugin's own words for a voice sent as target audio; their effect is unmeasured.
    return f"{_holder(voice)} carries the voice of {_speaker(voice)}"


def _sample(voice: VoiceRef) -> str:
    # The plugin's own words; whether a sample keeps the voice from take to take is UNTESTED.
    return sentence(
        f"{_holder(voice)} is a sample of the voice of {_speaker(voice)}, for its timbre only; "
        "do not speak its words"
    )


def _holder(voice: VoiceRef) -> str:
    return "the supplied audio" if voice.ref is None else voice.ref.token


def _speaker(voice: VoiceRef) -> str:
    return mid_sentence(voice.speaker) if voice.speaker else "the speaker"


def _singing(view: ShotView) -> list[str]:
    """How the faces of a take made against the song sing and are framed, and, when the take is
    made against the vocal stem, that the voice is all it hears. The plugin's own words after a
    singing recipe of another pipeline; their effect on a take is UNTESTED.
    """
    if not view.shot.song_sync:
        return []
    singers = [each for each in view.picture.people if each.face is not Face.OUT_OF_FRAME]
    lines = []
    if singers:
        lines.append(_mouth(singers))
        lines.extend(_framing_of_singers(view, singers))
    if view.vocals_only:
        lines.append(VOCALS_ONLY)
    return lines


def _singer_names(singers: Sequence[Pictured]) -> str:
    return tokens_phrase([mid_sentence(each.character.name) for each in singers])


def _mouth(singers: Sequence[Pictured]) -> str:
    verb = "sings" if len(singers) == 1 else "sing"
    return (
        f"{capitalised(_singer_names(singers))} {verb} only while the voice of the supplied "
        "audio is heard, on the start, the syllables and the breaths of each phrase; a held note "
        "keeps one open vowel shape, and the lips close between phrases."
    )


def _framing_of_singers(view: ShotView, singers: Sequence[Pictured]) -> list[str]:
    """Near, a head big enough for the mouth to read; wide, a face the take need not draw small."""
    if view.reach is Reach.NEAR:
        if len(singers) == 1:
            head = f"The head of {_singer_names(singers)} fills"
        else:
            head = f"The head of each of {_singer_names(singers)} fills"
        return [f"{head} at least a third of the frame height."]
    if view.reach is Reach.WIDE:
        return [line for each in singers if (line := _sung_wide(view, each)) is not None]
    return []


def _sung_wide(view: ShotView, singer: Pictured) -> str | None:
    """A singer seen wide sings from behind, in profile or in silhouette, as the staging has it."""
    staged = singer.staged
    name = capitalised(mid_sentence(singer.character.name))
    if staged is None:
        return None
    if staged.face is Face.HIDDEN:
        return f"{name} sings in silhouette, the face kept in shadow."
    if not shows_face(staged):
        return f"{name} sings seen from behind, and the face does not turn to the lens."
    if staged.turned is Turn.PROFILE:
        return f"{name} sings in profile, and the face does not turn to the lens."
    LOG.debug(
        "shot %s is wide and %s faces the lens, so the prompt asks for no turn",
        view.shot.id,
        singer.character.id,
    )
    return None


def _end_state(view: ShotView) -> list[str]:
    changes = [
        sentence(f"By the end of the shot, {_lower_the(name)} is shown as: {text}")
        for name, text in view.becoming.items()
    ]
    return [*optional_sentence(view.shot.end_state, "Ending state"), *changes]


def _lower_the(name: str) -> str:
    return "the" + name[3:] if name.startswith("The ") else name


_PARTS: Mapping[VideoPart, Part] = MappingProxyType(
    {
        VideoPart.CONTINUATION: _continuation,
        VideoPart.STYLE: _style,
        VideoPart.LOCATION: _location,
        VideoPart.CHARACTERS: _characters,
        VideoPart.PROPS: _props,
        VideoPart.SCALE: _scale,
        VideoPart.STAGING: _staging,
        VideoPart.CAST: _cast,
        VideoPart.START_STATE: _start_state,
        VideoPart.ACTION: _action,
        VideoPart.CAMERA: _camera_and_take,
        VideoPart.AUDIO: _audio,
        VideoPart.SINGING: _singing,
        VideoPart.END_STATE: _end_state,
    }
)
