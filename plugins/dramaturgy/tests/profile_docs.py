"""Helpers of the profile tests: the edits of the small files and the refusal of a file."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pytest
from dramakit.errors import DataFileError
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.profiles import GeneratorProfile, VoiceProfile
from dramakit.profiles_loader import parse_profile
from dramakit.profiles_media import ImageProfile, MusicProfile
from dramakit.rates import RatePack

Json = dict[str, Any]

SOURCE = "profile.json"


# The request rows of two generators that differ in every spelling a request is written in.
SEEDANCE_REQUEST = {
    "references": {"image": "image_urls", "video": "video_urls", "audio": "audio_urls"},
    "token": "@{kind}{n}",
    "duration": "text",
    "tier": "{short}p",
    "aspects": {
        "text_to_video": "aspect_ratio",
        "image_to_video": None,
        "reference_to_video": "aspect_ratio",
    },
    "audio_flag": "generate_audio",
    "fixed": {},
    "target_audio": {"text_to_video": None, "image_to_video": None, "reference_to_video": None},
    "first_frame": "image_url",
    "last_frame": "end_image_url",
}
H3_REQUEST = {
    "references": {
        "image": "reference_image_urls",
        "video": "reference_video_urls",
        "audio": "reference_audio_urls",
    },
    "token": "{kind} {n}",
    "duration": "number",
    "tier": "{short}P",
    "aspects": {
        "text_to_video": "aspect_ratio",
        "image_to_video": None,
        "reference_to_video": "aspect_ratio",
    },
    "audio_flag": None,
    "fixed": {"prompt_expansion_mode": "disabled"},
    "target_audio": {
        "text_to_video": "target_audio_url",
        "image_to_video": "target_audio_url",
        "reference_to_video": None,
    },
    "first_frame": "image_url",
    "last_frame": "end_image_url",
}


def fact(data: Json, row_id: str) -> Json:
    return cast(Json, data["facts"][row_id])


def with_values(data: Json, values: Mapping[str, object]) -> Json:
    """Sets the value of each named row and gives the file back, so a test reads in one line."""
    for row_id, value in values.items():
        fact(data, row_id)["value"] = value
    return data


def refused(data: object, pack: RatePack) -> str:
    with pytest.raises(DataFileError) as caught:
        parse_profile(data, SOURCE, pack)
    return str(caught.value)


def generator_of(data: object, pack: RatePack) -> GeneratorProfile:
    return cast(GeneratorProfile, parse_profile(data, SOURCE, pack))


def voice_of(data: object, pack: RatePack) -> VoiceProfile:
    return cast(VoiceProfile, parse_profile(data, SOURCE, pack))


def image_of(data: object, pack: RatePack) -> ImageProfile:
    return cast(ImageProfile, parse_profile(data, SOURCE, pack))


def music_of(data: object, pack: RatePack) -> MusicProfile:
    return cast(MusicProfile, parse_profile(data, SOURCE, pack))


def media_documents() -> tuple[Json, Json]:
    """Decoded JSON of a small valid picture file and music file; a test edits its copies."""
    proof: list[Json] = [
        {
            "kind": "definition",
            "source": "the design",
            "population": "every piece",
            "n": None,
            "verified_on": "2026-10-19",
        }
    ]

    def row(value: object) -> Json:
        return {"what": "A value the exports need.", "value": value, "evidence": list(proof)}

    image: Json = {
        "kind": "image",
        "name": "image-a",
        "revision": 1,
        "what": "A picture model.",
        "facts": {
            "endpoints": row({"generate": "vendor/image-a", "edit": "vendor/image-a/edit"}),
            "aspect_ratios": row(["16:9", "9:16", "1:1"]),
            "plate_resolution": row("2K"),
            "prompt_parts": row(["inputs", "brief", "style"]),
        },
        "notes": {
            "reference_images": {
                "what": "How many pictures an edit takes.",
                "evidence": list(proof),
            }
        },
    }
    music: Json = {
        "kind": "music",
        "name": "music-a",
        "revision": 1,
        "what": "A music model.",
        "facts": {
            "endpoint": row("vendor/music-a"),
            "length_s": row({"low": 3, "high": 600}),
            "prompt_parts": row(["intent", "tone", "intensity"]),
        },
    }
    return image, music


def rows_without(row_ids: tuple[str, ...], missing: str, evidence: Evidence) -> FactTable:
    return FactTable(
        {row: Fact(f"What {row} says.", (evidence,)) for row in row_ids if row != missing}
    )
