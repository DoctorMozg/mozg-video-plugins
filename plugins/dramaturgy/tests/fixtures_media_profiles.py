"""Fixtures of the picture and music profiles; a test module takes them with `pytest_plugins`."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.profile_values import ImageEndpoints, ImagePart, MusicPart
from dramakit.profiles_media import IMAGE_ROWS, MUSIC_ROWS, ImageProfile, MusicProfile
from profile_docs import media_documents


@pytest.fixture
def make_image(make_evidence: Callable[..., Evidence]) -> Callable[..., ImageProfile]:
    """A valid picture profile called image-a."""

    def make(**changes: object) -> ImageProfile:
        rows = {row: Fact(f"What {row} says.", (make_evidence(),)) for row in IMAGE_ROWS}
        fields: dict[str, object] = {
            "name": "image-a",
            "revision": 1,
            "what": "A picture model.",
            "facts": FactTable(rows),
            "endpoints": ImageEndpoints("vendor/image-a", "vendor/image-a/edit"),
            "aspect_ratios": ("16:9", "9:16", "1:1"),
            "plate_resolution": "2K",
            "prompt_parts": (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE),
        }
        return ImageProfile(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_music(make_evidence: Callable[..., Evidence]) -> Callable[..., MusicProfile]:
    """A valid music profile called music-a."""

    def make(**changes: object) -> MusicProfile:
        rows = {row: Fact(f"What {row} says.", (make_evidence(),)) for row in MUSIC_ROWS}
        fields: dict[str, object] = {
            "name": "music-a",
            "revision": 1,
            "what": "A music model.",
            "facts": FactTable(rows),
            "endpoint": "vendor/music-a",
            "length_s": Band(3, 600),
            "prompt_parts": (MusicPart.INTENT, MusicPart.TONE, MusicPart.INTENSITY),
        }
        return MusicProfile(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def media_files() -> Callable[[], tuple[Json, Json]]:
    return media_documents
