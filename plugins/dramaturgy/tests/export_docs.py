"""Helpers the export tests share: exports of edited examples, and small readers of them."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.export_manifest import build_manifest
from dramakit.export_model import Export
from dramakit.export_plan import build_plan
from dramakit.export_refs import Folders
from dramakit.profile_values import AspectFields, DurationForm, ReferenceFields, RequestShape
from dramakit.subject import Subject

Json = dict[str, Any]
MakeSubject = Callable[..., Subject]

NOW = "2026-10-25T09:30:00Z"

# The request shape of the Seedance profile, for tests that build references without a profile.
REQUEST_SHAPE = RequestShape(
    references=ReferenceFields("image_urls", "video_urls", "audio_urls"),
    token="@{kind}{n}",
    duration=DurationForm.TEXT,
    tier="{short}p",
    aspects=AspectFields("aspect_ratio", None, "aspect_ratio"),
    audio_flag="generate_audio",
    fixed={},
)

# The fisherman speaks to the camera in shot s02 of the harbour package, with the narrator's line.
LIP_SYNC: Json = {
    "characters[0].voice": {"profile": "eleven_v3@1", "voice_id": "Rachel"},
    "narration[0].speaker_ref": "fisherman",
    "narration[0].shot_id": "s02",
    "narration[0].delivery_mode": "lip_sync",
    "shots[1].audio_content": "speech_lipsync",
}


# The harbour plate is a photograph that the user supplies, so no request draws it.
SUPPLIED_PLATE: Json = {
    "assets[0].source": "user",
    "assets[0].file": "plates/harbour.jpg",
}

# A sound effect left to the video model of shot s02.
VIDEO_SOUND: Json = {
    "audio_cues[0].kind": "sfx",
    "audio_cues[0].shot_id": "s02",
    "audio_cues[0].range_s": None,
}

# Shots whose video cannot make that sound, with what a document says of the cue it leaves out.
NOT_CARRIED = [
    pytest.param(
        {"shots[1].audio_content": "none"},
        "shot s02 is written without sound, and its video request asks for none, "
        "so nothing makes the sound",
        id="a shot written without sound",
    ),
    pytest.param(
        LIP_SYNC,
        "shot s02 is a lip-sync shot, and its Audio sentence holds the voice and no other sound, "
        "so nothing makes the sound",
        id="a lip-sync shot",
    ),
    pytest.param(
        {"shots[1].engine": "animated", "shots[1].animation": {"technique": "cutout"}},
        "shot s02 is animated, and animkit renders its take without sound, "
        "so nothing makes the sound",
        id="an animated shot",
    ),
]

# A text that holds no words: empty, or only whitespace; NO_WORDS adds the text that is missing.
BLANK_TEXTS = [
    pytest.param("", id="empty"),
    pytest.param("   ", id="spaces"),
    pytest.param(" \n\t ", id="whitespace"),
]
NO_WORDS = [pytest.param(None, id="missing"), *BLANK_TEXTS]

# What the prompt of a plate of a character, a look or a prop says of its light.
EVEN_LIGHT = (
    "Light the subject evenly with soft, neutral light and faint shadows; "
    "any other lighting in this prompt belongs to the scenes, not to this plate."
)

# What the prompt of a location plate says to keep the place empty.
EMPTY_PLACE = (
    "Only the place itself: no people, no props, nothing lying on the ground, no text, captions "
    "or labels. Any object, creature or effect the style names belongs to the scenes, not to "
    "this plate."
)

# The build of the fisherman in the tests that give him one.
BUILD = "a head taller than the harbour bollards"

# Mara, the harbourmaster, has a plate and a look of her own; WITH_MARA puts her in shot s02.
MARA: Json = {
    "id": "mara",
    "name": "Mara",
    "role": "harbourmaster",
    "identity_anchors": {
        "sex": "female",
        "age_range": "early 40s",
        "hair": "black hair in a braid",
        "outfit": "navy uniform coat",
        "base_expression": "alert",
    },
    "looks": [{"id": "mara-oilskin", "outfit": "yellow oilskin coat over the uniform"}],
}
MARA_PLATE: Json = {
    "id": "mara-ref",
    "kind": "character reference",
    "subject_id": "mara",
    "brief": "Mara on the same pier, full figure: navy uniform coat, black hair in a braid.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
}


# The second episode of the fiction example's series; its bible lies in series/ of the package.
SERIES_BIBLE = "series/bible.json"
IN_A_SERIES: Json = {
    "brief.series": {
        "series_id": "last-ferry",
        "episode": 2,
        "bible": SERIES_BIBLE,
        "story_time": {"start": {"day": 3}, "end": {"day": 3}},
        "bible_sha": "0" * 64,
    }
}


def adding(section: str, *parts: Json) -> Json:
    """Edits that put parts after those the example lists in a section, such as the assets."""
    return {section: lambda old: [*old, *parts]}


WITH_MARA: Json = {**adding("characters", MARA), "shots[1].characters": ["fisherman", "mara"]}


def plan_of(
    make_subject: MakeSubject,
    edits: Mapping[str, object] | None = None,
    *,
    base: str = "harbour",
    folders: Folders | None = None,
    catalog: Catalog | None = None,
) -> Export:
    return build_plan(make_subject(edits, base=base, catalog=catalog), folders)


def manifest_of(
    make_subject: MakeSubject,
    edits: Mapping[str, object] | None = None,
    *,
    base: str = "harbour",
    has_plan: bool = True,
    folders: Folders | None = None,
    catalog: Catalog | None = None,
) -> Export:
    subject = make_subject(edits, base=base, catalog=catalog)
    return build_manifest(subject, NOW, has_plan, folders)


def as_footage(*places: int, fps: float | None = 30) -> Json:
    """Edits that make the shots at `places` of the harbour package stretches of one clip."""
    clip: Json = {"id": "A001_C001", "file": "A001_C001.mov", "duration_s": 20}
    if fps is not None:
        clip["fps"] = fps
    edits: Json = {"footage": [clip]}
    for place in places:
        edits.update(
            {
                f"shots[{place}].origin": "footage",
                f"shots[{place}].clip_id": "A001_C001",
                f"shots[{place}].in_s": 2,
                f"shots[{place}].out_s": 6,
            }
        )
    return edits


def requests(export: Export) -> list[Json]:
    found = export.document["requests"]
    assert isinstance(found, list)
    return found


def request(export: Export, request_id: str) -> Json:
    matching = [each for each in requests(export) if each["id"] == request_id]
    assert len(matching) == 1, f"expected one request {request_id}, got {len(matching)}"
    return matching[0]


def ids(export: Export) -> list[str]:
    return [each["id"] for each in requests(export)]


def problem_lines(export: Export) -> list[str]:
    return [problem.line for problem in export.problems]


def problems_at(export: Export, place: str) -> list[str]:
    """The problems of one part of the package: the lines whose place is `place` or inside it."""
    return [
        problem.line
        for problem in export.problems
        if problem.path == place or problem.path.startswith((f"{place}.", f"{place}["))
    ]


def problem_paths(export: Export) -> list[str]:
    return [problem.path for problem in export.problems]


def left_out_paths(export: Export) -> list[str]:
    return [part.path for part in export.left_out]


def block(export: Export, name: str) -> Json:
    found = export.document[name]
    assert isinstance(found, dict)
    return found


def section(export: Export, name: str) -> list[Json]:
    found = export.document[name]
    assert isinstance(found, list)
    return found


def entry(export: Export, name: str, key: str, value: str) -> Json:
    matching = [each for each in section(export, name) if each[key] == value]
    assert len(matching) == 1, f"expected one {name} entry with {key} {value}, got {len(matching)}"
    return matching[0]


def with_profile(catalog: Catalog, kind: str, **changes: object) -> Catalog:
    """The catalog with some limits of the first profile of a kind changed.
    The kind is the name of the list in `Profiles`: generators, voices, images or musics.
    The generators and the images are the exception: the Seedance and the Nano Banana Pro profiles
    are the ones the fixtures name, and so the ones that change.
    """
    if kind == "generators":
        return with_generator(catalog, **changes)
    profiles = catalog.profiles
    if kind == "images":
        edits: dict[str, Any] = changes
        kept = tuple(
            replace(each, **edits) if each.name == "nano-banana-pro" else each
            for each in profiles.images
        )
        return replace(catalog, profiles=replace(profiles, images=kept))
    first, *rest = getattr(profiles, kind)
    changed = replace(first, **changes)
    return replace(catalog, profiles=replace(profiles, **{kind: (changed, *rest)}))


MARKER = re.compile(r"@(?:ref|tail|part):([A-Za-z0-9][A-Za-z0-9_.-]*)")


def targets_of(value: object) -> list[str]:
    """The ids of the requests that the `@ref:`, `@tail:` and `@part:` markers of a value name."""
    if isinstance(value, str):
        return MARKER.findall(value)
    if isinstance(value, dict):
        return [target for each in value.values() for target in targets_of(each)]
    if isinstance(value, list):
        return [target for each in value for target in targets_of(each)]
    return []


TOKEN = re.compile(r"@(Image|Video|Audio)(\d+)")
SENT_AS = {"Image": "image_urls", "Video": "video_urls", "Audio": "audio_urls"}


def unsent_tokens(shot: Json) -> list[str]:
    """The reference tokens a video prompt names that its request does not send."""
    sent = shot["input"]
    return [
        f"@{kind}{number}"
        for kind, number in TOKEN.findall(sent["prompt"])
        if int(number) > len(sent.get(SENT_AS[kind], []))
    ]


def expectation_keys(export: Export) -> set[str]:
    """Every key that any request of a plan expects of its result."""
    return {key for each in requests(export) for key in each.get("expect", {})}


def waits_wrongly(export: Export) -> list[str]:
    """The ids of requests whose depends_on is not exactly what their input and the voices of
    their people point at.
    """
    return [
        each["id"]
        for each in requests(export)
        if sorted(set(targets_of(each["input"])) | set(targets_of(voices_of(each))))
        != sorted(each.get("depends_on", []))
    ]


def voices_of(sent: Json) -> list[str]:
    """The voices of the people a request shows, as their markers."""
    return [each["voice"] for each in sent.get("shows", {}).get("people", []) if "voice" in each]


def waits_for_later(export: Export) -> list[str]:
    """The ids of requests that wait for one that is not listed before them."""
    seen: set[str] = set()
    late = []
    for each in requests(export):
        if not set(each.get("depends_on", [])) <= seen:
            late.append(each["id"])
        seen.add(each["id"])
    return late
