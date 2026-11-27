"""Edits that give the harbour example a lip-sync shot and the lines that are spoken in it."""

from __future__ import annotations

from package_docs import Json


def lip_sync_shot(place: int, ref: str | None = None) -> Json:
    """The edit that makes shots[place] a lip-sync shot that names the line `ref`."""
    return {f"shots[{place}].audio_content": "speech_lipsync", f"shots[{place}].speech_ref": ref}


def spoken(
    shot: str,
    line_id: str = "line_fisherman",
    *,
    delivery: str = "lip_sync",
    seconds: float | None = 2.4,
    **more: object,
) -> Json:
    """A narration line of the fisherman set in `shot`; with no `seconds` it has no estimate."""
    line: Json = {
        "id": line_id,
        "shot_id": shot,
        "scene_id": "sc1",
        "speaker_ref": "fisherman",
        "text": "Same tide, same rope, again.",
        "tts_text": "[calm] Same tide, same rope, again.",
        "delivery_mode": delivery,
        **more,
    }
    return line if seconds is None else {**line, "est_duration_s": seconds}


def lines_added(*lines: Json) -> Json:
    """The edit that puts these lines after the ones the example has."""
    return {"narration": lambda old: [*old, *lines]}


# The fisherman of the harbour example gets a voice, so that a line of his can be made as speech.
FISHERMAN_SPEAKS: Json = {"characters[0].voice": {"profile": "eleven_v3@1", "voice_id": "Callum"}}
