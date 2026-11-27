"""Stand-ins and pixel readers for the contact sheet tests."""

from __future__ import annotations

import struct
import subprocess
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
from dvrkit.testmedia_sheet import (
    BACKGROUND,
    LABEL_H,
    MARGIN,
    PICTURE_H,
    PICTURE_W,
    TILE_H,
    TILE_W,
    Grid,
)
from PIL import Image
from testmedia_fakes import Document, FakePrograms

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
BACKGROUND_RGB = tuple(int(BACKGROUND[index : index + 2], 16) for index in (2, 4, 6))


def png_header(size: tuple[int, int]) -> bytes:
    """The first 33 bytes of a PNG file of that size: enough for a reader of the header."""
    width, height = size
    body = b"IHDR" + struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return PNG_SIGNATURE + struct.pack(">I", 13) + body + struct.pack(">I", zlib.crc32(body))


class SheetPrograms(FakePrograms):
    """FakePrograms for a folder of clips: ffprobe answers with a document for each file name."""

    def __init__(self, root: Path, documents: Mapping[str, Document]) -> None:
        super().__init__(root)
        self.documents = dict(documents)

    def _ffprobe(self, command: tuple[str, ...]) -> subprocess.CompletedProcess[bytes]:
        self.document = self.documents[Path(command[-1]).name]
        return super()._ffprobe(command)


def folder_of(parent: Path, names: Sequence[str], folder: str = "clips") -> Path:
    """A folder holding an empty file for each name; the fakes decide what the files are."""
    path = parent / folder
    path.mkdir()
    for name in names:
        (path / name).write_bytes(b"")
    return path


def read_pixels(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB")).copy()


def tile_pixels(pixels: np.ndarray, grid: Grid, index: int) -> np.ndarray:
    """The cell of tile `index`, margins included."""
    left, top = grid.position(index)
    return pixels[top : top + TILE_H, left : left + TILE_W]


def picture_box(tile: np.ndarray) -> np.ndarray:
    return tile[MARGIN : MARGIN + PICTURE_H, MARGIN : MARGIN + PICTURE_W]


def label_box(tile: np.ndarray) -> np.ndarray:
    return tile[MARGIN + PICTURE_H : MARGIN + PICTURE_H + LABEL_H]


def ink_pixels(region: np.ndarray) -> int:
    """How many pixels of the region differ from the background of the sheet."""
    return int(np.count_nonzero(np.any(region != np.array(BACKGROUND_RGB), axis=2)))


def pixels_near(region: np.ndarray, colour: str, tolerance: int = 60) -> int:
    """How many pixels of the region lie within `tolerance` of a colour given as 0xRRGGBB."""
    wanted = np.array([int(colour[index : index + 2], 16) for index in (2, 4, 6)])
    distance = np.abs(region.astype(int) - wanted).sum(axis=2)
    return int(np.count_nonzero(distance <= tolerance))
