"""Title cards: warm white bold text, centred on black, wrapped to the middle 80 percent of the
frame and set smaller until it fits. Same look as the title cards of the Resolve route."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass
from pathlib import Path

from ffkit.errors import PlanError

DEFAULT_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
TITLE_COLOUR = "0xF6F2E9"
# Average glyph advance of DejaVu Sans Bold in ems, with a margin.
ADVANCE = 0.66
TITLE_EM = 0.075
LEADING = 1.2
SAFE_FRACTION = 0.8
SHRINK_STEP = 0.9
SHRINK_LIMIT = 12
MIN_FONT_PX = 2
_OPTION_SPECIAL = "\\':"
_GRAPH_SPECIAL = "\\',;[]"


@dataclass(frozen=True)
class TextLine:
    text: str
    size: int
    y: int


def _backslash(text: str, special: str) -> str:
    return "".join(f"\\{char}" if char in special else char for char in text)


def escape_option(text: str) -> str:
    """Escapes a value for a filter option in the two layers ffmpeg undoes: the option list, then
    the graph. Quoting instead of escaping breaks on an apostrophe, a colon or a backslash."""
    return _backslash(_backslash(text, _OPTION_SPECIAL), _GRAPH_SPECIAL)


def title_lines(text: str, size: tuple[int, int]) -> tuple[TextLine, ...]:
    """The lines of a card of `size`, centred as a block; a long text is set smaller."""
    width, height = size
    drawn = "".join(char if char.isprintable() or char == "\n" else " " for char in text)
    paragraphs = [line for line in drawn.split("\n") if line.strip()]
    if not paragraphs:
        raise PlanError("a title card needs a text that is not blank")
    unit = min(width, 1.3 * height)
    for _ in range(SHRINK_LIMIT):
        font_px = max(MIN_FONT_PX, round(TITLE_EM * unit))
        chars = max(1, int(SAFE_FRACTION * width // (font_px * ADVANCE)))
        lines = [
            wrapped
            for paragraph in paragraphs
            for wrapped in textwrap.wrap(paragraph, chars, break_long_words=True) or [""]
        ]
        step = round(font_px * LEADING)
        block = len(lines) * step
        if block <= SAFE_FRACTION * height:
            top = round((height - block) / 2)
            return tuple(TextLine(line, font_px, top + n * step) for n, line in enumerate(lines))
        unit *= SHRINK_STEP
    raise PlanError(f"the title does not fit a {width}x{height} card: {len(text)} characters")


def drawtext(line: TextLine, font: Path) -> str:
    """One drawtext filter that sets the line across the middle of the frame."""
    return (
        f"drawtext=fontfile={escape_option(str(font))}:text={escape_option(line.text)}"
        f":expansion=none:fontsize={line.size}:fontcolor={TITLE_COLOUR}"
        f":x=(w-text_w)/2:y={line.y}:shadowx=1:shadowy=1:shadowcolor=black@0.35"
    )
