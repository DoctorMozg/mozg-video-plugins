"""A 64-bit difference hash of a grey picture, so that files repeating one picture are found."""

from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import pairwise

from falkit.validate import require_whole

# Nine columns give eight left-to-right comparisons in each of eight rows: 64 bits.
HASH_COLUMNS, HASH_ROWS = 9, 8
HASH_BITS = (HASH_COLUMNS - 1) * HASH_ROWS
_HEX_DIGITS = HASH_BITS // 4
_HASH = re.compile(f"[0-9a-f]{{{_HEX_DIGITS}}}")


def _require_picture(pixels: bytes, width: int, height: int) -> None:
    require_whole(width, "width", least=HASH_COLUMNS)
    require_whole(height, "height", least=HASH_ROWS)
    if len(pixels) != width * height:
        raise ValueError(
            f"a {width}x{height} grey picture has {width * height} bytes, not {len(pixels)}"
        )


def _bounds(cells: int, size: int) -> list[tuple[int, int]]:
    return [(cell * size // cells, (cell + 1) * size // cells) for cell in range(cells)]


def shrunk(pixels: bytes, width: int, height: int) -> list[list[float]]:
    """The picture as HASH_ROWS rows of HASH_COLUMNS means, each over the pixels its cell covers."""
    _require_picture(pixels, width, height)
    rows = []
    for top, bottom in _bounds(HASH_ROWS, height):
        row = []
        for left, right in _bounds(HASH_COLUMNS, width):
            cell = [pixels[y * width + x] for y in range(top, bottom) for x in range(left, right)]
            row.append(sum(cell) / len(cell))
        rows.append(row)
    return rows


def dhash(pixels: bytes, width: int, height: int) -> str:
    """Each bit says whether a cell is brighter than the one on its right, as 16 hex digits."""
    value = 0
    for row in shrunk(pixels, width, height):
        for left, right in pairwise(row):
            value = value << 1 | (left > right)
    return f"{value:0{_HEX_DIGITS}x}"


def distance(first: str, second: str) -> int:
    """How many of the 64 bits differ: 0 for one picture, about 32 for two unrelated ones."""
    if not all(isinstance(text, str) and _HASH.fullmatch(text) for text in (first, second)):
        raise ValueError(f"two hashes of {_HEX_DIGITS} hex digits, got {first!r} and {second!r}")
    return (int(first, 16) ^ int(second, 16)).bit_count()


def mean_picture(pictures: Sequence[bytes]) -> bytes:
    """Each pixel's mean over the pictures, all of one size: a take's frames seen as one."""
    if not pictures or len({len(picture) for picture in pictures}) != 1:
        raise ValueError("one picture or more, all of one size, is needed")
    count = len(pictures)
    return bytes(round(sum(values) / count) for values in zip(*pictures, strict=True))
