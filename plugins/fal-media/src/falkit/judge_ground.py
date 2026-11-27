"""The plain ground of a plate: where it lies in a picture, found from the border inward."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from statistics import median

LOG = logging.getLogger(__name__)

# The picture is read at this size: enough to follow a subject's outline, cheap in plain Python.
WIDTH, HEIGHT = 192, 108
# The most a border pixel may differ from the border's median colour (one channel, 0 to 255) and
# still start the ground; a subject that touches the edge does not.
SEED_TOLERANCE = 30
# The most a ground pixel may differ from the neighbour it was reached from; a floor that fades
# into a wall steps by less, a subject's outline by more.
STEP_TOLERANCE = 6
# A ground under this share of the picture is no plain ground; a subject under it is not one.
MIN_GROUND = 0.3
MIN_SUBJECT = 0.01


@dataclass(frozen=True)
class Ground:
    """`mask` holds one byte for each pixel of WIDTH x HEIGHT: 255 on the ground, 0 elsewhere."""

    mask: bytes
    share: float


def _near(first: tuple[int, int, int], second: tuple[int, int, int], tolerance: int) -> bool:
    return max(abs(a - b) for a, b in zip(first, second, strict=True)) <= tolerance


def find_ground(rgb: bytes) -> Ground | None:
    """The ground of a WIDTH x HEIGHT picture in raw rgb24; None where it has no plain ground,
    or nothing else on it."""
    if len(rgb) != WIDTH * HEIGHT * 3:
        raise ValueError(f"rgb must hold {WIDTH}x{HEIGHT} pixels of 3 bytes, got {len(rgb)} bytes")
    pixels = [(rgb[i], rgb[i + 1], rgb[i + 2]) for i in range(0, len(rgb), 3)]
    border = [
        y * WIDTH + x
        for y in range(HEIGHT)
        for x in range(WIDTH)
        if y in (0, HEIGHT - 1) or x in (0, WIDTH - 1)
    ]
    typical = tuple(int(median(pixels[at][channel] for at in border)) for channel in range(3))
    grown = bytearray(WIDTH * HEIGHT)
    queue: deque[int] = deque()
    for at in border:
        if _near(pixels[at], typical, SEED_TOLERANCE):  # type: ignore[arg-type]
            grown[at] = 255
            queue.append(at)
    while queue:
        at = queue.popleft()
        y, x = divmod(at, WIDTH)
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if not (0 <= ny < HEIGHT and 0 <= nx < WIDTH):
                continue
            there = ny * WIDTH + nx
            if not grown[there] and _near(pixels[at], pixels[there], STEP_TOLERANCE):
                grown[there] = 255
                queue.append(there)
    share = sum(1 for each in grown if each) / len(grown)
    if not MIN_GROUND <= share <= 1 - MIN_SUBJECT:
        LOG.info("no plain ground to cut away: it covers %.0f %% of the picture", share * 100)
        return None
    return Ground(bytes(grown), share)
