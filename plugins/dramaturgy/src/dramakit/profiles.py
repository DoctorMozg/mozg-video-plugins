"""Profiles of the models a plan is made for: the limits a generator or a voice documents."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar, TypeVar

from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.profile_base import Profile, ProfileKind
from dramakit.profile_values import (
    ASPECT_RATIO,
    FRAME_ONLY_PARTS,
    REQUEST_TASKS,
    VIDEO_TIER,
    ReferenceCounts,
    RequestShape,
    VideoEndpoints,
    VideoPart,
    require_endpoint,
    require_ordered_subset,
    require_parts,
    require_words,
)
from dramakit.profiles_media import ImageProfile, MusicProfile, SoundProfile
from dramakit.profiles_speech import SpeechRequest
from dramakit.rates import Rate, Unit
from dramakit.validate import require_positive, require_text, require_whole

# The rows that carry a value; the field that holds the value has the name of its row.
GENERATOR_ROWS = (
    "clip_window",
    "speech_audio",
    "lipsync_cap_s",
    "continuation_tail_s",
    "handle_s",
    "scene_limit_s",
    "internal_cut_min_s",
    "beat_price_s",
    "arc_floor_s",
    "arc_link_max_s",
    "characters_in_frame_max",
    "in_frame_text_max_words",
    "camera_slot",
    "endpoints",
    "output_fps",
    "resolutions",
    "aspect_ratios",
    "reference_counts",
    "audio_min_s",
    "target_audio_min_s",
    "audio_needs_reference",
    "voice_reference",
    "prompt_parts",
    "prompt_parts_on_frame",
    "request",
    "output_lengths",
    "output_audio",
    "output_sizes",
)
VOICE_ROWS = (
    "ssml_breaks",
    "tags_per_segment",
    "endpoint",
    "default_voice",
    "takes_speed",
    "speech_request",
)

P = TypeVar("P", bound=Profile)


class CameraSlot(StrEnum):
    """Where a generator is told about the camera: in the prompt text or in a parameter."""

    TEXT = "text"
    PARAMETER = "parameter"


@dataclass(frozen=True)
class OutputLength:
    """How many frames a request of a whole number of seconds returns, as measured on takes."""

    asked_s: int
    frames: int

    def __post_init__(self) -> None:
        require_whole(self.asked_s, "the asked length of an output length", 1)
        require_whole(self.frames, "the frames of an output length", 1)


@dataclass(frozen=True)
class OutputSize:
    """The pixel size a take of one tier and aspect ratio returns, as measured on takes."""

    tier: str
    aspect_ratio: str
    width: int
    height: int

    def __post_init__(self) -> None:
        require_text(self.tier, "the tier of an output size")
        require_text(self.aspect_ratio, "the aspect ratio of an output size")
        require_whole(self.width, "the width of an output size", 1)
        require_whole(self.height, "the height of an output size", 1)
        if f"{min(self.width, self.height)}p" != self.tier:
            raise ValueError(
                f"the output size {self.width}x{self.height} is not of the tier {self.tier}: "
                "a tier names the short side"
            )


@dataclass(frozen=True)
class OutputAudio:
    """The sound track a take comes with, as measured on takes."""

    codec: str
    sample_rate_hz: int
    channels: int

    def __post_init__(self) -> None:
        require_text(self.codec, "the codec of an output audio")
        require_whole(self.sample_rate_hz, "the sample rate of an output audio", 1)
        require_whole(self.channels, "the channels of an output audio", 1)


def _whole_band(band: Band, what: str) -> Band:
    if not (float(band.low).is_integer() and float(band.high).is_integer()):
        raise ValueError(f"{what} must run between whole numbers, got {band}")
    return band


@dataclass(frozen=True, kw_only=True)
class GeneratorProfile(Profile):
    """A video generator: how long a clip may run, what one clip can hold and how it is asked."""

    KIND: ClassVar[ProfileKind] = ProfileKind.GENERATOR
    ROWS: ClassVar[tuple[str, ...]] = GENERATOR_ROWS

    clip_window: Band
    speech_audio: bool
    lipsync_cap_s: float
    continuation_tail_s: float
    # Seconds asked before and after the stretch of a take a shot plans to use; 0 asks for none.
    handle_s: int
    scene_limit_s: float
    internal_cut_min_s: float | None
    beat_price_s: float
    arc_floor_s: float
    arc_link_max_s: float
    characters_in_frame_max: int
    in_frame_text_max_words: int
    camera_slot: CameraSlot
    endpoints: VideoEndpoints
    output_fps: float
    resolutions: tuple[str, ...]
    aspect_ratios: tuple[str, ...]
    reference_counts: ReferenceCounts
    audio_min_s: float
    # The shortest clip an endpoint takes as the target audio of a take; None where none does.
    target_audio_min_s: float | None
    audio_needs_reference: bool
    # Whether a take that keeps its own sound sends a sample of each speaker's voice it shows.
    voice_reference: bool
    prompt_parts: tuple[VideoPart, ...]
    # The parts of the prompt of a shot that opens on a first frame, which already shows the setting
    # and the people; an ordered subset of prompt_parts, but for the parts of FRAME_ONLY_PARTS.
    prompt_parts_on_frame: tuple[VideoPart, ...]
    request: RequestShape
    # What takes measured to come back with; None where no take of the generator was measured.
    output_lengths: tuple[OutputLength, ...] | None
    output_audio: OutputAudio | None
    # The pixel sizes takes came back with; None where no take of the generator was measured.
    output_sizes: tuple[OutputSize, ...] | None
    lipsync_words: Rate

    def __post_init__(self) -> None:
        super().__post_init__()
        window = _whole_band(self.clip_window, f"the clip window of {self.name}")
        if window.low < 1:
            raise ValueError(f"the clip window of {self.name} starts at 1 s or later, got {window}")
        if not isinstance(self.speech_audio, bool):
            raise ValueError(f"speech_audio of {self.name} must be true or false")
        for field in (
            "lipsync_cap_s",
            "continuation_tail_s",
            "scene_limit_s",
            "beat_price_s",
            "arc_floor_s",
            "arc_link_max_s",
        ):
            seconds = require_positive(getattr(self, field), f"{field} of {self.name}")
            object.__setattr__(self, field, seconds)
        object.__setattr__(
            self, "handle_s", require_whole(self.handle_s, f"handle_s of {self.name}", 0)
        )
        self._require_consistent_seconds(window)
        for field, least in (("characters_in_frame_max", 1), ("in_frame_text_max_words", 1)):
            count = require_whole(getattr(self, field), f"{field} of {self.name}", least)
            object.__setattr__(self, field, count)
        object.__setattr__(self, "camera_slot", CameraSlot(self.camera_slot))
        self._require_rate(self.lipsync_words, Unit.WORDS_PER_15_S, "lipsync_words", _band)
        self._require_request_rows()
        self._require_target_audio_floor()
        self._require_output_lengths(window)
        if self.output_audio is not None and not isinstance(self.output_audio, OutputAudio):
            raise ValueError(f"output_audio of {self.name} must be an OutputAudio")
        self._require_output_sizes()

    def parts_of_prompt(self, *, on_frame: bool) -> tuple[VideoPart, ...]:
        """The parts a prompt is made of: the short list for a shot on a first frame."""
        return self.prompt_parts_on_frame if on_frame else self.prompt_parts

    def _require_request_rows(self) -> None:
        """The rows a request is made from: where it goes, what it takes and in what words."""
        if not isinstance(self.endpoints, VideoEndpoints):
            raise ValueError(f"endpoints of {self.name} must be VideoEndpoints")
        if not isinstance(self.reference_counts, ReferenceCounts):
            raise ValueError(f"reference_counts of {self.name} must be ReferenceCounts")
        if not isinstance(self.request, RequestShape):
            raise ValueError(f"request of {self.name} must be a RequestShape")
        if not isinstance(self.audio_needs_reference, bool):
            raise ValueError(f"audio_needs_reference of {self.name} must be true or false")
        if not isinstance(self.voice_reference, bool):
            raise ValueError(f"voice_reference of {self.name} must be true or false")
        fps = require_positive(self.output_fps, f"output_fps of {self.name}")
        object.__setattr__(self, "output_fps", fps)
        floor = require_positive(self.audio_min_s, f"audio_min_s of {self.name}")
        if floor > self.lipsync_cap_s:
            raise ValueError(
                f"audio_min_s of {self.name} is {floor:g} s, above the longest voice of "
                f"{self.lipsync_cap_s:g} s"
            )
        object.__setattr__(self, "audio_min_s", floor)
        tiers = require_words(self.resolutions, VIDEO_TIER, "720p", f"resolutions of {self.name}")
        object.__setattr__(self, "resolutions", tiers)
        ratios = require_words(
            self.aspect_ratios, ASPECT_RATIO, "9:16", f"aspect_ratios of {self.name}"
        )
        object.__setattr__(self, "aspect_ratios", ratios)
        parts = require_parts(self.prompt_parts, VideoPart, f"prompt_parts of {self.name}")
        object.__setattr__(self, "prompt_parts", parts)
        on_frame = require_parts(
            self.prompt_parts_on_frame, VideoPart, f"prompt_parts_on_frame of {self.name}"
        )
        # A frame-only part may stand in the short list alone; named in both it keeps the order.
        shared = tuple(part for part in on_frame if part not in FRAME_ONLY_PARTS or part in parts)
        require_ordered_subset(
            shared, parts, f"prompt_parts_on_frame of {self.name}", "its prompt_parts"
        )
        object.__setattr__(self, "prompt_parts_on_frame", on_frame)

    def _require_target_audio_floor(self) -> None:
        """The shortest target audio is stated where an endpoint takes one, and nowhere else."""
        takes = any(self.request.target_audio.of(task) is not None for task in REQUEST_TASKS)
        floor = self.target_audio_min_s
        if floor is None:
            if takes:
                raise ValueError(
                    f"target_audio_min_s of {self.name} is unset, but its request names a "
                    "target audio field"
                )
            return
        if not takes:
            raise ValueError(
                f"target_audio_min_s of {self.name} is {floor:g} s, but no endpoint of its "
                "request takes a target audio"
            )
        seconds = require_positive(floor, f"target_audio_min_s of {self.name}")
        object.__setattr__(self, "target_audio_min_s", seconds)

    def output_s(self, asked_s: float) -> float | None:
        """The seconds a take asked for `asked_s` measures by its frames; None if not measured."""
        for length in self.output_lengths or ():
            if length.asked_s == asked_s:
                return length.frames / self.output_fps
        return None

    def size_of(self, tier: str, aspect_ratio: str) -> OutputSize | None:
        """The size takes of this tier and ratio came back with; None if none was measured."""
        for size in self.output_sizes or ():
            if (size.tier, size.aspect_ratio) == (tier, aspect_ratio):
                return size
        return None

    def _require_output_sizes(self) -> None:
        """Each measured size is of a tier and a ratio the generator makes, once."""
        if self.output_sizes is None:
            return
        sizes = tuple(self.output_sizes)
        if not sizes:
            raise ValueError(f"output_sizes of {self.name} is empty; leave it null instead")
        if not all(isinstance(size, OutputSize) for size in sizes):
            raise ValueError(f"output_sizes of {self.name} must hold OutputSize values")
        seen = set()
        for size in sizes:
            where = f"output_sizes of {self.name} at {size.tier} {size.aspect_ratio}"
            if (size.tier, size.aspect_ratio) in seen:
                raise ValueError(f"{where} is given twice")
            seen.add((size.tier, size.aspect_ratio))
            if size.tier not in self.resolutions:
                raise ValueError(f"{where} is a tier the generator does not make")
            if size.aspect_ratio not in self.aspect_ratios:
                raise ValueError(f"{where} is a ratio the generator does not make")
        object.__setattr__(self, "output_sizes", sizes)

    def _require_output_lengths(self, window: Band) -> None:
        """Each measured length is of a length the window allows, once, and never shorter than
        the length asked: a window cut from the start of the take must fit inside it.
        """
        if self.output_lengths is None:
            return
        lengths = tuple(self.output_lengths)
        if not lengths:
            raise ValueError(f"output_lengths of {self.name} is empty; leave it null instead")
        if not all(isinstance(length, OutputLength) for length in lengths):
            raise ValueError(f"output_lengths of {self.name} must hold OutputLength values")
        asked = [length.asked_s for length in lengths]
        for length in lengths:
            where = f"output_lengths of {self.name} at {length.asked_s} s"
            if asked.count(length.asked_s) > 1:
                raise ValueError(f"{where} is given twice")
            if not window.contains(length.asked_s):
                raise ValueError(f"{where} is outside its clip window {window}")
            if length.frames / self.output_fps < length.asked_s:
                raise ValueError(
                    f"{where} is {length.frames} frames, shorter than the length asked at "
                    f"{self.output_fps:g} fps"
                )
        object.__setattr__(self, "output_lengths", lengths)

    def _require_consistent_seconds(self, window: Band) -> None:
        if self.internal_cut_min_s is not None:
            cut = require_positive(self.internal_cut_min_s, f"internal_cut_min_s of {self.name}")
            if not window.contains(cut):
                raise ValueError(
                    f"internal_cut_min_s of {self.name} is {cut:g} s, outside its clip window "
                    f"{window}; a profile without internal cuts leaves it unset"
                )
            object.__setattr__(self, "internal_cut_min_s", cut)
        if self.beat_price_s > window.high:
            raise ValueError(
                f"the beat price of {self.name} is {self.beat_price_s:g} s, longer than a clip"
            )
        if self.arc_link_max_s >= self.arc_floor_s:
            raise ValueError(
                f"a short link of {self.arc_link_max_s:g} s of {self.name} reaches the arc floor "
                f"of {self.arc_floor_s:g} s alone; the links must be shorter than the floor"
            )


@dataclass(frozen=True, kw_only=True)
class VoiceProfile(Profile):
    """A speech model: its endpoint, how fast it speaks and the markup it understands."""

    KIND: ClassVar[ProfileKind] = ProfileKind.VOICE
    ROWS: ClassVar[tuple[str, ...]] = VOICE_ROWS

    ssml_breaks: bool
    tags_per_segment: Band
    endpoint: str
    default_voice: str
    # Whether the endpoint has a speed input; the speed rate says what the model allows.
    takes_speed: bool
    speech_request: SpeechRequest
    tempo: Rate
    speed: Rate | None

    def __post_init__(self) -> None:
        super().__post_init__()
        for flag in ("ssml_breaks", "takes_speed"):
            if not isinstance(getattr(self, flag), bool):
                raise ValueError(f"{flag} of {self.name} must be true or false")
        tags = _whole_band(self.tags_per_segment, f"the tags per segment of {self.name}")
        if tags.low < 0:
            raise ValueError(f"the tags per segment of {self.name} cannot start below 0")
        require_endpoint(self.endpoint, f"the endpoint of {self.name}")
        require_text(self.default_voice, f"the default voice of {self.name}")
        self._require_rate(self.tempo, Unit.WORDS_PER_SECOND, "tempo", _value)
        if self.speed is not None:
            self._require_rate(self.speed, Unit.TIMES_NATURAL, "speed", _band)

    @property
    def max_speed(self) -> float | None:
        """The fastest speed the voice documents, as a multiple of its natural tempo."""
        return None if self.speed is None else self.speed.band[1]


def _band(rate: Rate) -> tuple[float, float]:
    return rate.band


def _value(rate: Rate) -> float:
    return rate.number


AnyProfile = GeneratorProfile | VoiceProfile | ImageProfile | MusicProfile | SoundProfile


@dataclass(frozen=True)
class Profiles:
    """Every profile the plugin ships; a name belongs to one profile, at one revision."""

    generators: tuple[GeneratorProfile, ...]
    voices: tuple[VoiceProfile, ...]
    images: tuple[ImageProfile, ...] = ()
    musics: tuple[MusicProfile, ...] = ()
    sounds: tuple[SoundProfile, ...] = ()

    def __post_init__(self) -> None:
        for kind in ("generators", "voices", "images", "musics", "sounds"):
            object.__setattr__(self, kind, tuple(getattr(self, kind)))
        # No brief names a sound profile, so the export takes the one the plugin ships.
        if len(self.sounds) > 1:
            raise ValueError(
                f"the plugin ships one sound profile at most, since no brief names one; got "
                f"{', '.join(profile.ref for profile in self.sounds)}"
            )
        names = [profile.name for profile in self.every()]
        for name in dict.fromkeys(names):
            if names.count(name) > 1:
                raise ValueError(
                    f"the profile name {name!r} is used twice; a reference names a profile "
                    "without its kind or revision, so a new revision replaces the old one"
                )

    def every(self) -> tuple[AnyProfile, ...]:
        """All the profiles, the generators first."""
        return (*self.generators, *self.voices, *self.images, *self.musics, *self.sounds)

    def generator(self, name: str, revision: int) -> GeneratorProfile:
        return _found(self.generators, ProfileKind.GENERATOR, name, revision)

    def voice(self, name: str, revision: int) -> VoiceProfile:
        return _found(self.voices, ProfileKind.VOICE, name, revision)

    def image(self, name: str, revision: int) -> ImageProfile:
        return _found(self.images, ProfileKind.IMAGE, name, revision)

    def music(self, name: str, revision: int) -> MusicProfile:
        return _found(self.musics, ProfileKind.MUSIC, name, revision)

    @property
    def sound(self) -> SoundProfile | None:
        """The sound profile the plugin ships, or None when it ships none."""
        return self.sounds[0] if self.sounds else None

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        """Each row by the id a rule names in rests_on: the profile, a slash and the row."""
        for profile in self.every():
            for row_id, evidence in profile.facts.rows():
                yield f"{profile.name}/{row_id}", evidence


def _found(profiles: tuple[P, ...], kind: ProfileKind, name: str, revision: int) -> P:
    for profile in profiles:
        if profile.name == name:
            if profile.revision != revision:
                raise ValueError(
                    f"the {kind.value} profile {name} is at revision {profile.revision}, "
                    f"not {revision}"
                )
            return profile
    raise ValueError(
        f"there is no {kind.value} profile {name!r}; the {kind.value} profiles are "
        f"{[profile.ref for profile in profiles]}"
    )
