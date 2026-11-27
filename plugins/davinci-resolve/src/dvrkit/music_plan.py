"""The request for a text-to-music model that plans by sections, one chunk of whole bars each."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TypedDict

from dvrkit.bars import chunk_durations_ms, require_count, require_list
from dvrkit.validate import require_positive, require_text, require_whole

logger = logging.getLogger("dvrkit.music_plan")

# Chunk length limits of the music service as they were when this was written; not re-checked live.
MIN_CHUNK_MS = 3_000
MAX_CHUNK_MS = 120_000
# A music bed sits under speech, so a voice in it would fight the words.
INSTRUMENTAL: tuple[str, ...] = ("vocals", "singing", "lyrics", "rap", "spoken words", "choir")
DEFAULT_OUTPUT_FORMAT = "mp3_48000_192"
DEFAULT_ADHERENCE = "high"


class Chunk(TypedDict):
    text: str
    duration_ms: int
    positive_styles: list[str]
    negative_styles: list[str]
    context_adherence: str


class Plan(TypedDict):
    chunks: list[Chunk]


class Request(TypedDict):
    composition_plan: Plan
    seed: int
    output_format: str


def _require_bracketed(value: object, what: str, marks: str) -> None:
    text = require_text(value, what)
    # splitlines knows every line break (U+2028 and the like), so any of them changes the text.
    if "".join(text.splitlines()) != text or any(mark in text for mark in marks):
        raise ValueError(f"{what} must be one line without {' or '.join(marks)}, got {text!r}")


@dataclass(frozen=True)
class Section:
    """One part of the piece: `bars` whole bars played as `direction`, in the given `styles`."""

    name: str
    bars: int
    direction: str
    styles: tuple[str, ...]
    adherence: str = DEFAULT_ADHERENCE

    def __post_init__(self) -> None:
        # The name sits in [brackets] and the direction in {braces}; a stray mark or a second line
        # would put part of the text outside them, where the model may sing it.
        _require_bracketed(self.name, "Section.name", "[]")
        require_count(self.bars, "Section.bars")
        _require_bracketed(self.direction, "Section.direction", "{}")
        if not isinstance(self.styles, tuple):
            raise ValueError(f"Section.styles must be a tuple of text, got {self.styles!r}")
        for position, style in enumerate(self.styles):
            require_text(style, f"Section.styles[{position}]")
        require_text(self.adherence, "Section.adherence")


def _require_sections(sections: Sequence[Section]) -> list[Section]:
    listed = require_list(sections, "sections")
    if not listed:
        raise ValueError("a music plan needs at least one section")
    parts: list[Section] = []
    for index, section in enumerate(listed):
        if not isinstance(section, Section):
            raise ValueError(f"sections[{index}] must be a Section, got {section!r}")
        parts.append(section)
    return parts


def _require_styles(styles: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        require_text(style, f"negative_styles[{position}]")
        for position, style in enumerate(require_list(styles, "negative_styles"))
    )


def _chunk(section: Section, length: int, negative_styles: tuple[str, ...]) -> Chunk:
    return {
        # Braces keep the direction from being sung as lyrics.
        "text": f"[{section.name}]\n{{{section.direction}}}",
        "duration_ms": length,
        "positive_styles": list(section.styles),
        "negative_styles": list(negative_styles),
        "context_adherence": section.adherence,
    }


def build_plan(
    sections: Sequence[Section], bpm: float, negative_styles: Sequence[str] = INSTRUMENTAL
) -> Plan:
    """The composition plan for the music model; each chunk length is checked against its limits."""
    parts = _require_sections(sections)
    tempo = require_positive(bpm, "bpm")
    avoided = _require_styles(negative_styles)
    lengths = chunk_durations_ms([part.bars for part in parts], tempo)
    chunks: list[Chunk] = []
    for index, (part, length) in enumerate(zip(parts, lengths, strict=True)):
        if not MIN_CHUNK_MS <= length <= MAX_CHUNK_MS:
            raise ValueError(
                f"sections[{index}] ({part.name!r}) would last {length} ms at {tempo} bpm, "
                f"outside {MIN_CHUNK_MS}-{MAX_CHUNK_MS} ms; change its bars or the tempo"
            )
        chunks.append(_chunk(part, length, avoided))
    logger.info(
        "music plan of %d chunks, %d ms in all, at %s bpm", len(chunks), sum(lengths), tempo
    )
    return {"chunks": chunks}


def request_for(
    sections: Sequence[Section],
    seed: int,
    bpm: float,
    output_format: str = DEFAULT_OUTPUT_FORMAT,
) -> Request:
    """The request body for the music model: the plan, the seed and the audio format."""
    checked_seed = require_whole(seed, "seed")
    checked_format = require_text(output_format, "output_format")
    return {
        "composition_plan": build_plan(sections, bpm),
        "seed": checked_seed,
        "output_format": checked_format,
    }


def _duration_ms(chunk: object, position: int) -> int:
    where = f"chunks[{position}]"
    if not isinstance(chunk, Mapping):
        raise ValueError(f"{where} must be a chunk with a duration_ms, got {chunk!r}")
    return require_whole(chunk.get("duration_ms"), f"{where}.duration_ms", least=1)


def total_minutes(plan: Mapping[str, object]) -> float:
    """The minutes of music in a plan, the unit the service bills in."""
    chunks = plan.get("chunks") if isinstance(plan, Mapping) else None
    if not isinstance(chunks, list | tuple) or not chunks:
        raise ValueError(f"plan must hold a list of chunks under 'chunks', got {plan!r}")
    milliseconds = sum(_duration_ms(chunk, position) for position, chunk in enumerate(chunks))
    return milliseconds / 60_000
