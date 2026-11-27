"""Where a placement's own interface leaves a frame clear: the area that faces, a product and every
word on screen keep inside, from data/aspect_safe.json."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ffkit.errors import FfkitError
from ffkit.graphics import DATA

LOG = logging.getLogger(__name__)

SAFE_FILE = DATA / "aspect_safe.json"
_EDGES = ("top", "right", "bottom", "left")
# Two frames of one aspect differ by rounding to even pixels, within this share.
_SAME_ASPECT = 0.01
# A frame of an aspect no placement names keeps the broadcast graphics margin (EBU R95).
_FALLBACK = 0.05


@dataclass(frozen=True)
class Insets:
    """The clear margins along each edge, as fractions of the frame's height or width."""

    top: float
    right: float
    bottom: float
    left: float

    def percent(self) -> list[float]:
        """Top, right, bottom and left in percent, as a page template takes them."""
        return [round(getattr(self, edge) * 100, 2) for edge in _EDGES]


@dataclass(frozen=True)
class Placement:
    name: str
    aspect: str
    insets: Insets


@cache
def placements(path: Path = SAFE_FILE) -> tuple[Placement, ...]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        found = tuple(
            Placement(
                str(entry["name"]),
                str(entry["aspect"]),
                Insets(*(float(entry[edge]) for edge in _EDGES)),
            )
            for entry in document["placements"]
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise FfkitError(f"the safe areas in {path} cannot be read: {error}") from error
    LOG.debug("%d placements with safe areas from %s", len(found), path.name)
    return found


def strictest(width: int, height: int, path: Path = SAFE_FILE) -> Insets:
    """The area clear on every placement of the frame's aspect: the widest margin on each edge."""
    if width <= 0 or height <= 0:
        raise ValueError(f"a frame has a positive size, got {width}x{height}")
    ratio = width / height
    matching = [
        each for each in placements(path) if abs(_ratio(each.aspect) / ratio - 1) <= _SAME_ASPECT
    ]
    if not matching:
        LOG.info(
            "no placement names a %dx%d frame; the broadcast margin of 5 %% holds", width, height
        )
        return Insets(_FALLBACK, _FALLBACK, _FALLBACK, _FALLBACK)
    return Insets(*(max(getattr(each.insets, edge) for each in matching) for edge in _EDGES))


def _ratio(aspect: str) -> float:
    across, _, down = aspect.partition(":")
    return float(across) / float(down)
