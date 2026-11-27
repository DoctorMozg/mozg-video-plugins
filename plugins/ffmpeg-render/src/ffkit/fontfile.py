"""Reads the few facts of a font file that libass matches on: its names, weight and characters.

fontTools is a build-time tool of the font roster only, so the run-time checks read the sfnt tables
themselves."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ffkit.errors import FfkitError

FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")
NAME_FAMILY, NAME_FULL, NAME_POSTSCRIPT = 1, 4, 6
_WINDOWS, _MAC = 3, 1


class FontFileError(FfkitError):
    """A font file cannot be read; the message names the file and what is wrong."""


@dataclass(frozen=True)
class FontFace:
    path: Path
    names: frozenset[str]
    full_name: str
    weight: int
    codepoints: frozenset[int]


def _tables(data: bytes, offset: int) -> dict[str, tuple[int, int]]:
    count = struct.unpack_from(">H", data, offset + 4)[0]
    found = {}
    for index in range(count):
        tag, _, start, length = struct.unpack_from(">4sIII", data, offset + 12 + 16 * index)
        found[tag.decode("latin-1")] = (start, length)
    return found


def _names(data: bytes, start: int) -> tuple[set[str], str]:
    count, string_offset = struct.unpack_from(">HH", data, start + 2)
    names = set()
    full = ""
    for index in range(count):
        platform, _, _, name_id, length, offset = struct.unpack_from(
            ">HHHHHH", data, start + 6 + 12 * index
        )
        if name_id not in (NAME_FAMILY, NAME_FULL, NAME_POSTSCRIPT):
            continue
        raw = data[start + string_offset + offset : start + string_offset + offset + length]
        if platform == _WINDOWS:
            text = raw.decode("utf-16-be")
        elif platform == _MAC:
            text = raw.decode("mac-roman")
        else:
            continue
        names.add(text)
        if name_id == NAME_FULL and (platform == _WINDOWS or not full):
            full = text
    return names, full


def _cmap(data: bytes, start: int) -> set[int]:
    count = struct.unpack_from(">H", data, start + 2)[0]
    chosen: dict[int, int] = {}
    for index in range(count):
        platform, encoding, offset = struct.unpack_from(">HHI", data, start + 4 + 8 * index)
        if (platform, encoding) in ((3, 10), (0, 4), (0, 6)):
            chosen[2] = offset
        elif (platform, encoding) in ((3, 1), (0, 3), (0, 2), (0, 1), (0, 0)):
            chosen.setdefault(1, offset)
    points: set[int] = set()
    for offset in chosen.values():
        points |= _subtable(data, start + offset)
    return points


def _subtable(data: bytes, at: int) -> set[int]:
    form = struct.unpack_from(">H", data, at)[0]
    points: set[int] = set()
    if form == 4:
        segments = struct.unpack_from(">H", data, at + 6)[0] // 2
        ends = struct.unpack_from(f">{segments}H", data, at + 14)
        starts = struct.unpack_from(f">{segments}H", data, at + 16 + 2 * segments)
        for first, last in zip(starts, ends, strict=True):
            points.update(range(first, last + 1))
        points.discard(0xFFFF)
    elif form == 12:
        groups = struct.unpack_from(">I", data, at + 12)[0]
        for index in range(groups):
            first, last, _ = struct.unpack_from(">III", data, at + 16 + 12 * index)
            points.update(range(first, last + 1))
    return points


def read_faces(path: Path) -> list[FontFace]:
    """Every face of a font file (a collection holds several); an unreadable file is an error."""
    try:
        return parse_faces(path.read_bytes(), path)
    except OSError as error:
        raise FontFileError(f"cannot read font file {path}: {error!r}") from error


def parse_faces(data: bytes, path: Path) -> list[FontFace]:
    try:
        offsets = [0]
        if data[:4] == b"ttcf":
            total = struct.unpack_from(">I", data, 8)[0]
            offsets = list(struct.unpack_from(f">{total}I", data, 12))
        faces = []
        for offset in offsets:
            tables = _tables(data, offset)
            weight = struct.unpack_from(">H", data, tables["OS/2"][0] + 4)[0]
            names, full = _names(data, tables["name"][0])
            faces.append(
                FontFace(
                    path,
                    frozenset(names),
                    full,
                    weight,
                    frozenset(_cmap(data, tables["cmap"][0])),
                )
            )
        return faces
    except (struct.error, KeyError, UnicodeDecodeError) as error:
        raise FontFileError(f"cannot read font file {path}: {error!r}") from error


def font_files(folder: Path) -> list[Path]:
    """The font files libass would pick up in a fonts folder (it reads the folder flat)."""
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in FONT_SUFFIXES)
