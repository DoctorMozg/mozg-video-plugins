"""Profiles of the models that make the media a video is built from: pictures, music and sound."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from dramakit.band import Band
from dramakit.profile_base import Profile, ProfileKind
from dramakit.profile_values import (
    ASPECT_RATIO,
    IMAGE_TIER,
    ImageEndpoints,
    ImagePart,
    MusicPart,
    require_endpoint,
    require_parts,
    require_word,
    require_words,
)

IMAGE_ROWS = ("endpoints", "aspect_ratios", "plate_resolution", "prompt_parts")
MUSIC_ROWS = ("endpoint", "length_s", "prompt_parts")
SOUND_ROWS = ("endpoint", "length_s")


@dataclass(frozen=True, kw_only=True)
class ImageProfile(Profile):
    """A picture model: its two endpoints, the ratios it draws and how a plate is asked for."""

    KIND: ClassVar[ProfileKind] = ProfileKind.IMAGE
    ROWS: ClassVar[tuple[str, ...]] = IMAGE_ROWS

    endpoints: ImageEndpoints
    aspect_ratios: tuple[str, ...]
    plate_resolution: str
    prompt_parts: tuple[ImagePart, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.endpoints, ImageEndpoints):
            raise ValueError(f"endpoints of {self.name} must be ImageEndpoints")
        ratios = require_words(
            self.aspect_ratios, ASPECT_RATIO, "9:16", f"aspect_ratios of {self.name}"
        )
        object.__setattr__(self, "aspect_ratios", ratios)
        require_word(
            self.plate_resolution,
            IMAGE_TIER,
            "2K",
            f"plate_resolution of {self.name}",
        )
        parts = require_parts(self.prompt_parts, ImagePart, f"prompt_parts of {self.name}")
        object.__setattr__(self, "prompt_parts", parts)


@dataclass(frozen=True, kw_only=True)
class MusicProfile(Profile):
    """A music model: its endpoint, the lengths it composes and how a cue is asked."""

    KIND: ClassVar[ProfileKind] = ProfileKind.MUSIC
    ROWS: ClassVar[tuple[str, ...]] = MUSIC_ROWS

    endpoint: str
    length_s: Band
    prompt_parts: tuple[MusicPart, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        require_endpoint(self.endpoint, f"the endpoint of {self.name}")
        if not isinstance(self.length_s, Band) or self.length_s.low <= 0:
            shown = str(self.length_s) if isinstance(self.length_s, Band) else repr(self.length_s)
            raise ValueError(
                f"length_s of {self.name} is a band of seconds that starts above 0, got {shown}"
            )
        parts = require_parts(self.prompt_parts, MusicPart, f"prompt_parts of {self.name}")
        object.__setattr__(self, "prompt_parts", parts)


@dataclass(frozen=True, kw_only=True)
class SoundProfile(Profile):
    """A sound model, for sound that is neither speech nor music: its endpoint and the lengths
    one call makes.
    """

    KIND: ClassVar[ProfileKind] = ProfileKind.SOUND
    ROWS: ClassVar[tuple[str, ...]] = SOUND_ROWS

    endpoint: str
    length_s: Band

    def __post_init__(self) -> None:
        super().__post_init__()
        require_endpoint(self.endpoint, f"the endpoint of {self.name}")
        if not isinstance(self.length_s, Band) or self.length_s.low <= 0:
            shown = str(self.length_s) if isinstance(self.length_s, Band) else repr(self.length_s)
            raise ValueError(
                f"length_s of {self.name} is a band of seconds that starts above 0, got {shown}"
            )
