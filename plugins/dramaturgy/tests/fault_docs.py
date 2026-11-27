"""Single mistakes in an example, each one a finding that a skill once looked for by hand."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from document_edits import Json
from dramakit.cli import EXIT_FAILED, EXIT_OK

Finding = tuple[str, str, str]

STYLE_LINE = (
    "Soft dawn light and low mist, muted blues with one yellow accent, "
    "photographed like a calm documentary."
)
OUTFIT = "yellow oilskin coat, dark trousers, rubber boots"
WOUNDED_OUTFIT = "yellow oilskin coat, bleeding from the arm"

_STEP = re.compile(r"[A-Za-z_]\w*|\[\d+\]")


@dataclass(frozen=True)
class Fault:
    """A mistake made in one example and the findings the check of its stage gives for it.

    `expect` lists every finding that the edit brings and no other: a fault is told once, and a
    second finding stands here only where the edit cannot be made without it. `later` lists what a
    rule of a later stage adds to the whole package, since the edit cannot avoid that either.
    """

    summary: str
    stage: str
    expect: tuple[Finding, ...]
    edits: Mapping[str, object] = field(default_factory=dict)
    unset: tuple[str, ...] = ()
    base: str = "harbour"
    flags: tuple[str, ...] = ()
    later: tuple[Finding, ...] = ()

    @property
    def status(self) -> int:
        """The exit status of the command: an error blocks, a warning does not."""
        told = (*self.expect, *self.later)
        return EXIT_FAILED if any(each[2] == "error" for each in told) else EXIT_OK


def left_out(path: Path, *members: str) -> Path:
    """Takes the members (`shots[3].beat_id`) out of the package file at `path`; one that is not
    there, as the provenance is not at an early stage, is left alone. Gives the path.
    """
    document: Json = json.loads(path.read_text(encoding="utf-8"))
    for member in members:
        *parents, last = _STEP.findall(member)
        owner = _owner(document, parents)
        if owner is not None:
            owner.pop(last, None)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


def _owner(document: Json, steps: list[str]) -> Json | None:
    node: Any = document
    for step in steps:
        try:
            node = node[int(step[1:-1])] if step.startswith("[") else node[step]
        except (KeyError, IndexError):
            return None
    return node  # type: ignore[no-any-return]


def error(rule: str, *paths: str) -> tuple[Finding, ...]:
    return tuple((rule, path, "error") for path in paths)


def warning(rule: str, *paths: str) -> tuple[Finding, ...]:
    return tuple((rule, path, "warning") for path in paths)


def with_speech(**changes: object) -> Json:
    """The harbour edits that make shot s02 a lip-sync shot with a line of its own."""
    own_line: Json = {
        "characters[0].voice": {"profile": "eleven_v3@1", "voice_id": "Rachel"},
        "narration[0].speaker_ref": "fisherman",
        "narration[0].shot_id": "s02",
        "narration[0].delivery_mode": "lip_sync",
        "narration[0].text": "The harbour wakes.",
        "narration[0].tts_text": "[calm] The harbour wakes.",
        "shots[1].audio_content": "speech_lipsync",
        "shots[1].speech_ref": "narration_s01",
    }
    return {**own_line, **changes}


def painted(old: str) -> str:
    return old.replace(OUTFIT, WOUNDED_OUTFIT)


# What the story stage had no hand check for: a payoff that points at nothing, an id used twice.
STORY = [
    Fault(
        "a payoff that names a beat nobody defined",
        "story",
        error("SCR-036", "script.beats[1].pays_off[0]"),
        edits={"script.beats[1].pays_off": ["b9"]},
    ),
    Fault(
        "a beat that takes the id of the one before it",
        "story",
        error("SCR-038", "script.beats[1].id"),
        edits={
            "script.beats[1].id": "b1",
            "script.facts[1].beat_id": "b1",
            "script.facts[2].beat_id": "b1",
            "scenes[1].beat_ids": ["b1"],
            "shots[2].beat_id": "b1",
            "shots[3].beat_id": "b1",
        },
    ),
]

# What drama-bible checked by hand, with its tally script, at the bible stage.
BIBLE = [
    Fault(
        "an identity anchor missing from a character that has some",
        "bible",
        error("CHR-002", "characters[0].identity_anchors"),
        unset=("characters[0].identity_anchors.hair",),
    ),
    Fault(
        "anchors and no silhouette hook",
        "bible",
        warning("CHR-004", "characters[0].silhouette_hook"),
        unset=("characters[0].silhouette_hook",),
    ),
    Fault(
        "a voice with no voice_id",
        "bible",
        error("CHR-015", "characters[1].voice.voice_id"),
        unset=("characters[1].voice.voice_id",),
    ),
    Fault(
        "a voice of another profile than the brief names",
        "bible",
        error("CHR-015", "characters[1].voice.profile"),
        edits={"characters[1].voice.profile": "other@1"},
    ),
    Fault(
        "a location with no spec",
        "bible",
        warning("CHR-020", "locations[0].spec"),
        unset=("locations[0].spec",),
    ),
    Fault(
        "an id that a character and a prop share",
        "bible",
        error("CHR-012", "props[1].id"),
        edits={"props": lambda old: [*old, {**old[0], "id": "fisherman"}]},
    ),
    Fault(
        "two assets with one id",
        "bible",
        error("CHR-012", "assets[1].id"),
        edits={"assets[1].id": "harbour-plate"},
        unset=("assets[1].depends_on",),
    ),
    Fault(
        "an asset that shows nobody the bible has",
        "bible",
        error("CHR-013", "assets[1].subject_id"),
        edits={"assets[1].subject_id": "ghost"},
    ),
    Fault(
        "an asset that starts from an asset nobody defined",
        "bible",
        error("CHR-013", "assets[1].depends_on[0]"),
        edits={"assets[1].depends_on": ["ghost"]},
    ),
    Fault(
        "an asset that starts from itself",
        "bible",
        error("CHR-013", "assets[0].depends_on", "assets[1].depends_on"),
        edits={"assets[0].depends_on": ["harbour-plate"]},
    ),
    Fault(
        "two assets that wait for one another",
        "bible",
        error("CHR-013", "assets[0].depends_on", "assets[1].depends_on"),
        edits={"assets[0].depends_on": ["fisherman-ref"]},
    ),
    Fault(
        "an asset from the user that names no file",
        "bible",
        error("CHR-014", "assets[0].file"),
        edits={"assets[0].source": "user"},
    ),
    Fault(
        "a file named by an asset that is not on disk",
        "bible",
        error("CHR-014", "assets[0].file"),
        edits={"assets[0].source": "library", "assets[0].file": "plate.png"},
        flags=("--files",),
    ),
    Fault(
        "an asset to generate with no brief",
        "bible",
        error("CHR-014", "assets[0].brief"),
        unset=("assets[0].brief",),
    ),
    Fault(
        "an asset to generate with a brief of blanks",
        "bible",
        error("CHR-014", "assets[0].brief"),
        edits={"assets[0].brief": "   "},
    ),
    Fault(
        "an asset to generate that names a file",
        "bible",
        error("CHR-014", "assets[0].file"),
        edits={"assets[0].file": "plate.png"},
    ),
    Fault(
        "the style line inside a plate brief",
        "bible",
        warning("CHR-017", "assets[0].brief"),
        edits={"assets[0].brief": lambda old: f"{old} {STYLE_LINE}"},
    ),
    Fault(
        "a plate that no shot can reach",
        "bible",
        warning("CHR-016", "assets[0].subject_id"),
        unset=("assets[0].subject_id", "assets[1].depends_on"),
    ),
    Fault(
        "no image profile in the brief",
        "bible",
        error("CHR-021", "brief.image_profile"),
        unset=("brief.image_profile", "tail.provenance.profile_revs.image_profile"),
    ),
    Fault(
        "an image profile the plugin does not ship",
        "bible",
        error("CHR-021", "brief.image_profile"),
        edits={
            "brief.image_profile": "nano-banana-pro@9",
            "tail.provenance.profile_revs.image_profile": "nano-banana-pro@9",
        },
    ),
    Fault(
        "a plate brief that words the place another way than its spec",
        "bible",
        warning("CHR-018", "assets[0].brief"),
        edits={"assets[0].brief": "Wide view of the harbour."},
    ),
    Fault(
        "a wound in an identity anchor",
        "bible",
        warning("CHR-019", "characters[0].identity_anchors.outfit"),
        edits={
            "characters[0].identity_anchors.outfit": WOUNDED_OUTFIT,
            "assets[1].brief": painted,
        },
    ),
]

# What drama-shots checked by hand, with its reference pass, at the shots stage.
SHOTS = [
    Fault(
        "a shot id used twice",
        "shots",
        error("SHT-029", "shots[3].id"),
        edits={"shots[3].id": "s02"},
    ),
    Fault(
        "an order used twice",
        "shots",
        error("SHT-029", "shots[1].order"),
        edits={"shots[1].order": 1},
    ),
    Fault(
        "a lip-sync shot that names no line",
        "shots",
        error("SHT-032", "shots[1].speech_ref"),
        edits={"shots[1].audio_content": "speech_lipsync"},
    ),
    Fault(
        "a line named by a shot that is not a lip-sync shot",
        "shots",
        error("SHT-032", "shots[1].speech_ref"),
        edits={"shots[1].speech_ref": "narration_s01"},
    ),
    Fault(
        "a line named by two lip-sync shots",
        "shots",
        error("SHT-032", "shots[2].speech_ref"),
        edits=with_speech(
            **{"shots[2].audio_content": "speech_lipsync", "shots[2].speech_ref": "narration_s01"}
        ),
        # A lip-sync window takes only a few words, so the line is cut short of the script.
        later=warning("SND-014", "narration[0].text"),
    ),
    Fault(
        "a scene set in a location nobody defined",
        "shots",
        error("SHT-030", "scenes[1].location_id"),
        edits={"scenes[1].location_id": "marina"},
        unset=("script.beats[1].location_id",),
    ),
    Fault(
        "a scene that lists a beat nobody defined",
        "shots",
        error("SHT-030", "scenes[0].beat_ids[1]"),
        edits={"scenes[0].beat_ids": ["b1", "b9"]},
    ),
    Fault(
        "a shot in a scene nobody defined",
        "shots",
        error("SHT-030", "shots[1].scene_id"),
        edits={"shots[1].scene_id": "sc9", "scenes[0].duration_s": 4},
    ),
    Fault(
        "a shot that names no beat",
        "shots",
        error("SHT-031", "shots[3].beat_id"),
        unset=("shots[3].beat_id",),
    ),
    Fault(
        "a shot that serves a beat nobody defined",
        "shots",
        error("SHT-030", "shots[1].beat_id"),
        edits={"shots[1].beat_id": "b7"},
    ),
    Fault(
        "a shot that continues from a shot nobody defined",
        "shots",
        error("SHT-030", "shots[2].continuity_from"),
        edits={"shots[2].continuity_from": "s99"},
    ),
    Fault(
        "a shot with a character the bible lacks",
        "shots",
        error("CHR-001", "shots[1].characters[1]"),
        edits={"shots[1].characters": ["fisherman", "ghost"]},
    ),
    Fault(
        "a shot with a prop the bible lacks",
        "shots",
        error("SHT-030", "shots[3].props[1]"),
        edits={"shots[3].props": ["boat", "anchor"]},
    ),
    Fault(
        "a staged subject who is not in the shot",
        "shots",
        error("SHT-030", "shots[1].staging.subjects[0].id"),
        edits={"shots[1].staging.subjects[0].id": "cat"},
    ),
    Fault(
        "a tracked state of nothing the package has",
        "shots",
        error("SHT-030", "shots[2].tracked[0].id"),
        edits={"shots[2].tracked[0].id": "ghost"},
    ),
    Fault(
        "a beat that no shot serves",
        "shots",
        error("SHT-031", "script.beats[1].id"),
        edits={"shots[2].beat_id": "b1", "shots[3].beat_id": "b1"},
    ),
    Fault(
        "shots that add up to more than the runtime",
        "shots",
        error("TIM-013", "brief.runtime_s"),
        edits={"brief.runtime_s": 14, "script.beats[1].end_s": 14},
    ),
    Fault(
        "shots that fall short of the runtime",
        "shots",
        error("TIM-013", "brief.runtime_s"),
        edits={"brief.runtime_s": 20, "script.beats[1].end_s": 20},
    ),
    Fault(
        "a cut named by the second inside a shot too short for one",
        "shots",
        # The shot plays 8 s, which the uncut rule tells as well; no shorter shot can name a cut.
        (*error("TIM-020", "shots[3].planned_s"), *error("SHT-018", "shots[3].action")),
        edits={
            "shots[3].planned_s": 8,
            "scenes[1].duration_s": 12,
            "brief.runtime_s": 20,
            "script.beats[1].end_s": 20,
            "shots[3].causal_beats": ["the boat reaches the harbour mouth", "the mist closes"],
            "shots[3].action": "The boat drifts to the harbour mouth. Cut at 4 s to the mist.",
        },
    ),
    Fault(
        "a stretch of footage shorter than the shot",
        "shots",
        error("SHT-023", "shots[0].out_s"),
        edits={"shots[0].out_s": 15},
        base="kitchen",
    ),
    Fault(
        "a stretch of footage longer than the shot",
        "shots",
        error("SHT-023", "shots[0].out_s"),
        edits={"shots[0].out_s": 20},
        base="kitchen",
    ),
    Fault(
        "sound claimed from a clip that has none",
        "shots",
        error("SHT-023", "shots[1].audio_content"),
        edits={"shots[1].audio_content": "ambience"},
        base="kitchen",
    ),
    Fault(
        "two footage shots cutting the same moment of one clip",
        "shots",
        warning("SHT-044", "shots[1].in_s"),
        edits={"shots[1].clip_id": "A001_C003", "shots[1].in_s": 14, "shots[1].out_s": 19},
        base="kitchen",
    ),
]
