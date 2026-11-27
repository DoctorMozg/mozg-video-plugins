"""How long a prompt may run, in characters: a soft budget that warns and a ceiling the exporter
trims to."""

from __future__ import annotations

from collections.abc import Mapping
from enum import IntEnum

from dramakit.profile_values import VideoPart

# 814 judged calls of 12+ films (journal, 2026-11-14): with the film and the picture count held,
# length moved the odds of a pass by about x0.8 per 1,000 characters (not significant) and each
# picture by x0.67 to x0.78 (significant); the 3,000 soft budget and 4 pictures are the plugin's.
REFERENCE_TAKE_CHARS = 3000
FRAME_CHARS = 3000
FRAME_REFERENCES = 4
# The exporter trims only past this: under MiniMax's 7,000-character limit for H3, the tightest of
# the generators a package exports to.
PROMPT_CEILING_CHARS = 6000


class Trim(IntEnum):
    """What a prompt over its budget leaves out, one step at a time and in this order. Only words
    the pictures or the package say again go: the identity anchors of a person, the spec of a place
    and the style line are never cut, so a prompt that is still over its budget stays over.
    """

    NONE = 0
    LIGHT = 1
    SCALE = 2
    POSITIONS = 3
    PICTURED = 4
    ROLES = 5


TRIM_STEPS = {
    Trim.LIGHT: "the light",
    Trim.SCALE: "the sizes of props",
    Trim.POSITIONS: "where people stand in the frame",
    Trim.PICTURED: "what a picture sent already shows (the words for a prop, the framing)",
    Trim.ROLES: "what the pictures of a place, a prop or a frame are used for",
}


def char_count(text: str) -> int:
    return len(text)


def trim_note(what: str, was: int, now: int, limit: int, trim: Trim) -> str:
    """What a trimmed prompt says of itself, for the report of the export."""
    left_out = ", ".join(TRIM_STEPS[step] for step in Trim if Trim.NONE < step <= trim)
    fit = "now within it" if now <= limit else "still over it"
    return (
        f"{what} ran {was} characters, over the ceiling of {limit}; it left out {left_out} and "
        f"is {now} characters, {fit}"
    )


# The parts the author of a shot writes in the shot itself; the exporter never cuts them.
SHOT_TEXT_PARTS = frozenset(
    {
        VideoPart.START_STATE,
        VideoPart.ACTION,
        VideoPart.CAMERA,
        VideoPart.AUDIO,
        VideoPart.SINGING,
        VideoPart.END_STATE,
    }
)
# The parts the exporter works out from the staging and the sizes, and is first to give up.
DERIVED_PARTS = frozenset({VideoPart.STAGING, VideoPart.SCALE})


def part_chars(said: Mapping[VideoPart, tuple[str, ...]]) -> dict[VideoPart, int]:
    """The characters each part of a prompt said."""
    return {part: sum(char_count(line) for line in lines) for part, lines in said.items()}


def breakdown(chars: Mapping[VideoPart, int]) -> str:
    """What a prompt is made of, as the author of the shot can act on it: the shot's own text,
    which they can shorten; the parts the exporter works out; and the fixed parts (style, place,
    people, props), which come from the brief and the bible.
    """
    own = {part: count for part, count in chars.items() if part in SHOT_TEXT_PARTS}
    derived = {part: count for part, count in chars.items() if part in DERIVED_PARTS}
    fixed = {part: count for part, count in chars.items() if part not in own | derived}
    return "; ".join(
        [
            _group("the shot's own text", own),
            _group("derived by the exporter", derived),
            _group("fixed", fixed),
        ]
    )


def _group(label: str, chars: Mapping[VideoPart, int]) -> str:
    largest_first = sorted(chars.items(), key=lambda item: -item[1])
    listed = ", ".join(f"{part.value} {count}" for part, count in largest_first if count)
    return f"{label} {sum(chars.values())} ({listed})" if listed else f"{label} 0"
