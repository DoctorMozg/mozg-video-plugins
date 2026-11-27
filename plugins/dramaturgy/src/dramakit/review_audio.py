"""What the judges of the sound plan read of a package: the facts of the brief, the voices, the
beats, the shots and the three arrays of sound, one line each.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping

from dramakit.review_text import field_text, objects_of

# The brief fields that tell a judge what the sound is for.
BRIEF_KEYS = ("mode", "runtime_s", "tone", "text_mode", "wordless", "claims", "youngest_viewer_age")
SOUND_PARTS = ("narration", "audio_cues", "overlays")


def audio_text(view: Mapping[str, object]) -> str:
    """The lines for the sound judges. A part that the package does not hold yet leaves none."""
    return "".join(f"{line}\n" for line in _lines(view))


def _lines(view: Mapping[str, object]) -> Iterator[str]:
    brief = view.get("brief")
    if isinstance(brief, Mapping):
        for key in BRIEF_KEYS:
            if key in brief:
                yield f"{key}: {field_text(brief[key])}"
    for character in objects_of(view.get("characters")):
        voice = character.get("voice")
        if isinstance(voice, Mapping):
            description = voice.get("description", "no description")
            yield f"voice {field_text(character.get('id'))} {field_text(description)}"
    script = view.get("script")
    for beat in objects_of(script.get("beats") if isinstance(script, Mapping) else None):
        fields = ("id", "start_s", "end_s", "carried_by", "state_change")
        yield "beat " + " ".join(field_text(beat.get(key)) for key in fields)
    for shot in objects_of(view.get("shots")):
        yield "shot " + " ".join(
            field_text(shot.get(key)) for key in ("id", "planned_s", "audio_content")
        )
    for part in SOUND_PARTS:
        for item in objects_of(view.get(part)):
            yield f"{part} {json.dumps(item, ensure_ascii=False)}"
