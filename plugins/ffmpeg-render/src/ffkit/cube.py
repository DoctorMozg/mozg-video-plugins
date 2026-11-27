"""The .cube 3D LUT text: written from a function of colour, red index changing fastest. The same
file is read by ffmpeg's lut3d and by Resolve's SetLUT."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from ffkit.colour import Rgb
from ffkit.errors import FfkitError

LOG = logging.getLogger(__name__)

DEFAULT_SIZE = 33


def cube_text(title: str, transform: Callable[[Rgb], Rgb], size: int = DEFAULT_SIZE) -> str:
    """A .cube of `size` points a side holding `transform` of each lattice colour, clamped to 0..1.
    Red varies fastest, then green, then blue, as the format requires."""
    if size < 2:
        raise ValueError(f"a 3D LUT needs at least 2 points a side, got {size}")
    if "\n" in title or '"' in title:
        raise ValueError(f"the title must be one line without quotes, got {title!r}")
    last = size - 1
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0"]
    lines.append("DOMAIN_MAX 1.0 1.0 1.0")
    for blue in range(size):
        for green in range(size):
            for red in range(size):
                out = transform((red / last, green / last, blue / last))
                lines.append(" ".join(f"{min(1.0, max(0.0, each)):.6f}" for each in out))
    return "\n".join(lines) + "\n"


def write_cube(path: Path, text: str) -> None:
    """Writes the file, refusing to replace one that exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError as error:
        raise FfkitError(f"{path} exists already and is never overwritten") from error
    LOG.info("wrote %s", path)
