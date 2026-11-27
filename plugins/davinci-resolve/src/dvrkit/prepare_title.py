"""The title card dvr-prepare makes, in the house look of the `dvr-testmedia` cards: DejaVu Sans
Bold in warm white on black, centred, wrapped to the middle 80 percent and shrunk until it fits."""

from __future__ import annotations

import logging

from dvrkit.prepare_model import Made
from dvrkit.probe import Rate
from dvrkit.testmedia_kinds import require_instance
from dvrkit.testmedia_recipe import (
    ADVANCE_BOLD,
    DEFAULT_FONTS,
    MIN_FONT_PX,
    SAFE_FRACTION,
    SHRINK_LIMIT,
    SHRINK_STEP,
    TITLE_COLOUR,
    TITLE_EM,
    TITLE_LEADING,
    FontPaths,
    TextLine,
    drawtext_filter,
    wrap_text,
)
from dvrkit.validate import require_size, require_text

LOG = logging.getLogger(__name__)

# H.264 in 4:2:0, which every player and Resolve read; the plan asks for it.
TITLE_CODEC = "libx264"
TITLE_PIX_FMT = "yuv420p"


def _paragraphs(text: str) -> list[str]:
    """The lines the text asks for; a character that cannot be drawn, such as a tab, is a space."""
    drawn = "".join(char if char.isprintable() or char == "\n" else " " for char in text)
    return [line for line in drawn.split("\n") if line.strip()]


def title_lines(text: str, size: tuple[int, int]) -> tuple[TextLine, ...]:
    """The lines of a card of `size`, centred as a block; a long text is set smaller."""
    width, height = require_size(size)
    paragraphs = _paragraphs(require_text(text, "text"))
    if not paragraphs:
        raise ValueError("a title card needs a text that is not blank")
    unit = min(width, 1.3 * height)
    for _ in range(SHRINK_LIMIT):
        font_px = max(MIN_FONT_PX, round(TITLE_EM * unit))
        chars = max(1, int(SAFE_FRACTION * width // (font_px * ADVANCE_BOLD)))
        lines = [line for paragraph in paragraphs for line in wrap_text(paragraph, chars)]
        step = round(font_px * TITLE_LEADING)
        block = len(lines) * step
        if block <= SAFE_FRACTION * height:
            top = round((height - block) / 2)
            return tuple(
                TextLine(line, True, font_px, top + index * step, TITLE_COLOUR, 1.0)
                for index, line in enumerate(lines)
            )
        unit *= SHRINK_STEP
    LOG.warning("a title of %d characters does not fit a %dx%d card", len(text), width, height)
    raise ValueError(f"the title does not fit a {width}x{height} card: {len(text)} characters")


def _require_title(made: object) -> tuple[str, tuple[int, int]]:
    title = require_instance(made, Made, "made")
    if title.kind != "title" or title.text is None or title.size is None:
        raise ValueError(f"a title card is drawn for a made title, got a made {title.kind}")
    return title.text, title.size


def title_source(made: Made, fps: Rate) -> str:
    """The black picture the text is drawn on, as an ffmpeg lavfi source at the clip's rate."""
    _, (width, height) = _require_title(made)
    require_instance(fps, Rate, "fps")
    return f"color=c=black:s={width}x{height}:r={fps.text}"


def title_filter(made: Made, fonts: FontPaths = DEFAULT_FONTS) -> str:
    """The filter that sets the lines on the black picture and writes 4:2:0."""
    text, size = _require_title(made)
    require_instance(fonts, FontPaths, "fonts")
    drawn = [drawtext_filter(line, fonts) for line in title_lines(text, size)]
    return ",".join([*drawn, f"format={TITLE_PIX_FMT}"])
