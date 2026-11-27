"""Pictures built byte by byte: JPEG and PNG files with the EXIF blocks and chunks a test wants."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

SOI, EOI = b"\xff\xd8", b"\xff\xd9"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

VERSION_ID, LATITUDE, LONGITUDE = 0x0000, 0x0002, 0x0004
DESTINATION_LATITUDE, DESTINATION_LONGITUDE = 0x0014, 0x0016
# Reference letters, the time stamp and the date stamp say when and which side, not where.
NO_PLACE = (0x0001, 0x0003, 0x0007, 0x001D)


@dataclass(frozen=True)
class ExifSpec:
    """An EXIF block in the making: IFD0 holds an orientation and a pointer to a GPS IFD."""

    order: str = "MM"
    orientation: int | None = None
    orientation_type: int = 3
    orientation_count: int = 1
    gps: tuple[int, ...] | None = None
    pointer_type: int = 4
    pointer_count: int = 1
    # Where the pointer leads; None puts the GPS IFD right behind IFD0.
    gps_at: int | None = None
    # How many values each GPS tag says it holds.
    tag_count: int = 3

    def block(self) -> bytes:
        endian = ">" if self.order == "MM" else "<"
        rows = (self.orientation is not None) + (self.gps is not None)
        entries = b""
        if self.orientation is not None:
            orientation = (
                0x0112,
                self.orientation_type,
                self.orientation_count,
                self.orientation,
                0,
            )
            entries += struct.pack(endian + "HHIHH", *orientation)
        if self.gps is not None:
            at = 8 + 2 + 12 * rows + 4 if self.gps_at is None else self.gps_at
            pointer = (0x8825, self.pointer_type, self.pointer_count, at)
            entries += struct.pack(endian + "HHII", *pointer)
        block = self.order.encode() + struct.pack(endian + "HI", 42, 8)
        block += struct.pack(endian + "H", rows) + entries + struct.pack(endian + "I", 0)
        if self.gps is not None:
            tags = b"".join(
                struct.pack(endian + "HHII", tag, 5, self.tag_count, 0) for tag in self.gps
            )
            block += struct.pack(endian + "H", len(self.gps)) + tags + struct.pack(endian + "I", 0)
        return block


def segment(marker: int, body: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


def exif_segment(block: bytes) -> bytes:
    return segment(0xE1, b"Exif\x00\x00" + block)


JFIF = segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
TABLES = segment(0xDB, bytes(65)) + segment(0xC0, b"\x08\x00\x08\x00\x08\x01\x01\x11\x00")
# Entropy-coded data with a stuffed 0xFF, a restart marker and a fill byte before the end.
SCAN = segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56\xff\x00\xff"


def jpeg(*segments: bytes, scan: bytes = SCAN, tail: bytes = EOI) -> bytes:
    """A JPEG with the given segments in front of the tables and the scan."""
    return SOI + b"".join(segments) + TABLES + scan + tail


def chunk(kind: bytes, data: bytes = b"") -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


IHDR = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
IDAT = chunk(b"IDAT", zlib.compress(b"\x00\x7f"))
IEND = chunk(b"IEND")


def png(*chunks: bytes, tail: bytes = b"") -> bytes:
    """A PNG with the given chunks between its header and its pixels."""
    return PNG_SIGNATURE + IHDR + b"".join(chunks) + IDAT + IEND + tail


def png_chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    """The (type, whole chunk) pairs of a PNG, read the plain way a test can trust."""
    found: list[tuple[bytes, bytes]] = []
    at = len(PNG_SIGNATURE)
    while at < len(data):
        (length,) = struct.unpack_from(">I", data, at)
        end = at + 12 + length
        found.append((data[at + 4 : at + 8], data[at:end]))
        at = end
    return found
