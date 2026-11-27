"""Builders for the speech tests: narration lines, captions and a screenplay of given turns."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.subject import Subject
from issue_docs import paths as paths  # test_speech_captions.py still reads it from here

Json = dict[str, object]
MakeSubject = Callable[..., Subject]


def line(
    text: str,
    *,
    ident: str = "narration_s01",
    shot: str = "s01",
    mode: str = "voice_over",
    speaker: str | None = None,
    plain: bool = False,
) -> Json:
    """A narration line as the package document holds it; `plain` leaves the voice text unset."""
    entry: Json = {"id": ident, "shot_id": shot, "text": text, "delivery_mode": mode}
    if not plain:
        entry["tts_text"] = text
    if speaker is not None:
        entry["speaker_ref"] = speaker
    return entry


def narration(*lines: Json) -> Json:
    """Edits that give the example package exactly these narration lines."""
    return {"narration": list(lines)}


def caption(
    text: str, *, ident: str = "line_s01", shot: str | None = "s01", kind: str = "caption"
) -> Json:
    """An overlay as the package document holds it, on a shot unless `shot` is None."""
    entry: Json = {"id": ident, "kind": kind, "text": text}
    if shot is not None:
        entry["shot_id"] = shot
    return entry


def span(start_s: float, end_s: float) -> Json:
    """A `range_s` value, to be put on an overlay with `{**caption(...), "range_s": span(0, 2)}`."""
    return {"start_s": start_s, "end_s": end_s}


def overlays(*entries: Json) -> Json:
    """Edits that give the example package exactly these overlays."""
    return {"overlays": list(entries)}


def counted(count: int, word: str = "word") -> str:
    """Exactly `count` spoken words, each of them different, such as `word1 word2 word3`."""
    return " ".join(f"{word}{number}" for number in range(1, count + 1))


def screenplay(*turns: tuple[str, str]) -> str:
    """Fountain text with one dialogue block for each (cue, speech) pair, under one heading."""
    blocks = [f"{cue}\n{speech}" for cue, speech in turns]
    return "INT. PIER - DAWN\n\n" + "\n\n".join(blocks) + "\n"
