"""Reads data/profiles/*.json into the profiles and reports every faulty part of a file."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from pathlib import Path

from dramakit.band import Band
from dramakit.errors import DataFileError
from dramakit.facts import FactTable
from dramakit.jsondata import (
    as_choice,
    as_choices,
    as_flag,
    as_list,
    as_number,
    as_object,
    as_text,
    as_texts,
    as_whole,
    broken,
    read_band,
)
from dramakit.profile_base import ProfileKind
from dramakit.profile_reading import Reading, optional
from dramakit.profile_values import (
    AspectFields,
    DurationForm,
    ImageEndpoints,
    ImagePart,
    MusicPart,
    ReferenceCounts,
    ReferenceFields,
    RequestShape,
    VideoEndpoints,
    VideoPart,
    read_image_endpoints,
    read_reference_counts,
    read_request_shape,
    read_video_endpoints,
)
from dramakit.profiles import (
    GENERATOR_ROWS,
    VOICE_ROWS,
    AnyProfile,
    CameraSlot,
    GeneratorProfile,
    OutputAudio,
    OutputLength,
    OutputSize,
    Profiles,
    VoiceProfile,
)
from dramakit.profiles_media import (
    IMAGE_ROWS,
    MUSIC_ROWS,
    SOUND_ROWS,
    ImageProfile,
    MusicProfile,
    SoundProfile,
)
from dramakit.profiles_speech import SpeechRequest, read_speech_request
from dramakit.rates import RatePack
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "profiles"

# A profile links rates of the pack, so the profiles are read with the rates in hand.
ProfilesSource = Callable[[RatePack], Profiles]

_TOP_KEYS = ("kind", "name", "revision", "what", "facts")

# What stands in for a row that could not be read; a profile with a faulty row is never built.
_NO_VIDEO_ENDPOINTS = VideoEndpoints("none/none", "none/none", "none/none")
_NO_IMAGE_ENDPOINTS = ImageEndpoints("none/none", "none/none")
_NO_REFERENCES = ReferenceCounts(1, 1, 1, 1)
_NO_REQUEST = RequestShape(
    ReferenceFields("images", "videos", "audios"),
    "{kind}{n}",
    DurationForm.TEXT,
    "{short}p",
    AspectFields(None, None, None),
    None,
    {},
)
_NO_SPEECH_REQUEST = SpeechRequest("voice", None, "language", None, None)
_NO_WORDS: tuple[str, ...] = ()
_NO_VIDEO_PARTS: tuple[VideoPart, ...] = ()
_NO_IMAGE_PARTS: tuple[ImagePart, ...] = ()
_NO_MUSIC_PARTS: tuple[MusicPart, ...] = ()


def load_profiles(rates: RatePack, directory: Path | None = None) -> Profiles:
    """Loads the shipped profiles, or those in `directory`; a broken file raises DataFileError."""
    target = DEFAULT_DIRECTORY if directory is None else directory
    try:
        paths = sorted(target.glob("*.json"))
    except OSError as error:
        raise DataFileError(f"the profiles folder {target} cannot be read: {error}") from error
    if not paths:
        raise DataFileError(f"the profiles folder {target} holds no profile file")
    parsed: list[AnyProfile] = []
    for path in paths:
        try:
            data = read_json_file(path, "a profile file")
        except (OSError, ValueError) as error:
            raise DataFileError(str(error)) from error
        parsed.append(parse_profile(data, str(path), rates))
    try:
        profiles = Profiles(
            tuple(profile for profile in parsed if isinstance(profile, GeneratorProfile)),
            tuple(profile for profile in parsed if isinstance(profile, VoiceProfile)),
            tuple(profile for profile in parsed if isinstance(profile, ImageProfile)),
            tuple(profile for profile in parsed if isinstance(profile, MusicProfile)),
            tuple(profile for profile in parsed if isinstance(profile, SoundProfile)),
        )
    except ValueError as error:
        raise DataFileError(f"the profiles in {target} clash: {error}") from error
    LOG.info(
        "loaded %d generator, %d voice, %d image, %d music and %d sound profiles",
        len(profiles.generators),
        len(profiles.voices),
        len(profiles.images),
        len(profiles.musics),
        len(profiles.sounds),
    )
    return profiles


def parse_profile(data: object, source: str, rates: RatePack) -> AnyProfile:
    """Builds one profile from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", _TOP_KEYS, ("notes", "rates"))
        kind = as_choice(top["kind"], "kind", ProfileKind)
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    row_ids, build = _KINDS[kind]
    reading = Reading(top, row_ids, rates)
    profile = build(reading)
    if reading.problems or profile is None:
        raise broken(source, reading.problems)
    return profile


def _camera_slot(value: object, what: str) -> CameraSlot:
    return as_choice(value, what, CameraSlot)


def _video_parts(value: object, what: str) -> tuple[VideoPart, ...]:
    return as_choices(value, what, VideoPart)


def _output_lengths(value: object, what: str) -> tuple[OutputLength, ...]:
    lengths = []
    for index, item in enumerate(as_list(value, what)):
        where = f"{what}[{index}]"
        obj = as_object(item, where, ("asked_s", "frames"))
        lengths.append(
            OutputLength(
                as_whole(obj["asked_s"], f"{where}.asked_s"),
                as_whole(obj["frames"], f"{where}.frames"),
            )
        )
    return tuple(lengths)


def _output_sizes(value: object, what: str) -> tuple[OutputSize, ...]:
    sizes = []
    for index, item in enumerate(as_list(value, what)):
        where = f"{what}[{index}]"
        obj = as_object(item, where, ("tier", "aspect_ratio", "width", "height"))
        sizes.append(
            OutputSize(
                as_text(obj["tier"], f"{where}.tier"),
                as_text(obj["aspect_ratio"], f"{where}.aspect_ratio"),
                as_whole(obj["width"], f"{where}.width"),
                as_whole(obj["height"], f"{where}.height"),
            )
        )
    return tuple(sizes)


def _output_audio(value: object, what: str) -> OutputAudio:
    obj = as_object(value, what, ("codec", "sample_rate_hz", "channels"))
    return OutputAudio(
        as_text(obj["codec"], f"{what}.codec"),
        as_whole(obj["sample_rate_hz"], f"{what}.sample_rate_hz"),
        as_whole(obj["channels"], f"{what}.channels"),
    )


def _image_parts(value: object, what: str) -> tuple[ImagePart, ...]:
    return as_choices(value, what, ImagePart)


def _music_parts(value: object, what: str) -> tuple[MusicPart, ...]:
    return as_choices(value, what, MusicPart)


def _generator(reading: Reading) -> GeneratorProfile | None:
    name, revision, what = reading.header()
    window = reading.value("clip_window", read_band, Band(1, 1))
    speech_audio = reading.value("speech_audio", as_flag, False)
    lipsync_cap = reading.value("lipsync_cap_s", as_number, 1.0)
    tail = reading.value("continuation_tail_s", as_number, 1.0)
    handle = reading.value("handle_s", as_whole, 0)
    scene_limit = reading.value("scene_limit_s", as_number, 1.0)
    cut_min = reading.value("internal_cut_min_s", optional(as_number), None)
    beat_price = reading.value("beat_price_s", as_number, 1.0)
    arc_floor = reading.value("arc_floor_s", as_number, 1.0)
    arc_link = reading.value("arc_link_max_s", as_number, 1.0)
    characters = reading.value("characters_in_frame_max", as_whole, 1)
    text_words = reading.value("in_frame_text_max_words", as_whole, 1)
    slot = reading.value("camera_slot", _camera_slot, CameraSlot.TEXT)
    endpoints = reading.value("endpoints", read_video_endpoints, _NO_VIDEO_ENDPOINTS)
    fps = reading.value("output_fps", as_number, 1.0)
    resolutions = reading.value("resolutions", as_texts, _NO_WORDS)
    ratios = reading.value("aspect_ratios", as_texts, _NO_WORDS)
    counts = reading.value("reference_counts", read_reference_counts, _NO_REFERENCES)
    audio_min = reading.value("audio_min_s", as_number, 1.0)
    target_audio_min = reading.value("target_audio_min_s", optional(as_number), None)
    audio_needs_reference = reading.value("audio_needs_reference", as_flag, False)
    voice_reference = reading.value("voice_reference", as_flag, False)
    parts = reading.value("prompt_parts", _video_parts, _NO_VIDEO_PARTS)
    parts_on_frame = reading.value("prompt_parts_on_frame", _video_parts, _NO_VIDEO_PARTS)
    request = reading.value("request", read_request_shape, _NO_REQUEST)
    output_lengths = reading.value("output_lengths", optional(_output_lengths), None)
    output_audio = reading.value("output_audio", optional(_output_audio), None)
    output_sizes = reading.value("output_sizes", optional(_output_sizes), None)
    reading.notes()
    lipsync_words = reading.links(("lipsync_words",)).get("lipsync_words")
    if reading.problems or lipsync_words is None:
        return None
    return reading.built(
        lambda: GeneratorProfile(
            name=name,
            revision=revision,
            what=what,
            facts=FactTable(reading.facts),
            clip_window=window,
            speech_audio=speech_audio,
            lipsync_cap_s=lipsync_cap,
            continuation_tail_s=tail,
            handle_s=handle,
            scene_limit_s=scene_limit,
            internal_cut_min_s=cut_min,
            beat_price_s=beat_price,
            arc_floor_s=arc_floor,
            arc_link_max_s=arc_link,
            characters_in_frame_max=characters,
            in_frame_text_max_words=text_words,
            camera_slot=slot,
            endpoints=endpoints,
            output_fps=fps,
            resolutions=resolutions,
            aspect_ratios=ratios,
            reference_counts=counts,
            audio_min_s=audio_min,
            target_audio_min_s=target_audio_min,
            audio_needs_reference=audio_needs_reference,
            voice_reference=voice_reference,
            prompt_parts=parts,
            prompt_parts_on_frame=parts_on_frame,
            request=request,
            output_lengths=output_lengths,
            output_audio=output_audio,
            output_sizes=output_sizes,
            lipsync_words=lipsync_words,
        )
    )


def _voice(reading: Reading) -> VoiceProfile | None:
    name, revision, what = reading.header()
    ssml_breaks = reading.value("ssml_breaks", as_flag, False)
    tags = reading.value("tags_per_segment", read_band, Band(0, 0))
    endpoint = reading.value("endpoint", as_text, "")
    default_voice = reading.value("default_voice", as_text, "")
    takes_speed = reading.value("takes_speed", as_flag, False)
    speech_request = reading.value("speech_request", read_speech_request, _NO_SPEECH_REQUEST)
    reading.notes()
    links = reading.links(("tempo",), ("speed",))
    tempo = links.get("tempo")
    if reading.problems or tempo is None:
        return None
    return reading.built(
        lambda: VoiceProfile(
            name=name,
            revision=revision,
            what=what,
            facts=FactTable(reading.facts),
            ssml_breaks=ssml_breaks,
            tags_per_segment=tags,
            endpoint=endpoint,
            default_voice=default_voice,
            takes_speed=takes_speed,
            speech_request=speech_request,
            tempo=tempo,
            speed=links.get("speed"),
        )
    )


def _image(reading: Reading) -> ImageProfile | None:
    name, revision, what = reading.header()
    endpoints = reading.value("endpoints", read_image_endpoints, _NO_IMAGE_ENDPOINTS)
    ratios = reading.value("aspect_ratios", as_texts, _NO_WORDS)
    resolution = reading.value("plate_resolution", as_text, "")
    parts = reading.value("prompt_parts", _image_parts, _NO_IMAGE_PARTS)
    reading.notes()
    reading.links(())
    if reading.problems:
        return None
    return reading.built(
        lambda: ImageProfile(
            name=name,
            revision=revision,
            what=what,
            facts=FactTable(reading.facts),
            endpoints=endpoints,
            aspect_ratios=ratios,
            plate_resolution=resolution,
            prompt_parts=parts,
        )
    )


def _music(reading: Reading) -> MusicProfile | None:
    name, revision, what = reading.header()
    endpoint = reading.value("endpoint", as_text, "")
    length = reading.value("length_s", read_band, Band(1, 1))
    parts = reading.value("prompt_parts", _music_parts, _NO_MUSIC_PARTS)
    reading.notes()
    reading.links(())
    if reading.problems:
        return None
    return reading.built(
        lambda: MusicProfile(
            name=name,
            revision=revision,
            what=what,
            facts=FactTable(reading.facts),
            endpoint=endpoint,
            length_s=length,
            prompt_parts=parts,
        )
    )


def _sound(reading: Reading) -> SoundProfile | None:
    name, revision, what = reading.header()
    endpoint = reading.value("endpoint", as_text, "")
    length = reading.value("length_s", read_band, Band(1, 1))
    reading.notes()
    reading.links(())
    if reading.problems:
        return None
    return reading.built(
        lambda: SoundProfile(
            name=name,
            revision=revision,
            what=what,
            facts=FactTable(reading.facts),
            endpoint=endpoint,
            length_s=length,
        )
    )


# For each kind of file: the rows that carry a value, and the function that reads the file.
_KINDS: Mapping[ProfileKind, tuple[tuple[str, ...], Callable[[Reading], AnyProfile | None]]] = {
    ProfileKind.GENERATOR: (GENERATOR_ROWS, _generator),
    ProfileKind.VOICE: (VOICE_ROWS, _voice),
    ProfileKind.IMAGE: (IMAGE_ROWS, _image),
    ProfileKind.MUSIC: (MUSIC_ROWS, _music),
    ProfileKind.SOUND: (SOUND_ROWS, _sound),
}
