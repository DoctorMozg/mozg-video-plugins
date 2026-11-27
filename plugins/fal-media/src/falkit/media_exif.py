"""Picture metadata: EXIF, XMP and IPTC found in JPEG, PNG, WebP and TIFF; cut from JPEG and PNG.

ffmpeg keeps EXIF (measured 2026-10-25). Every length is checked; a block not followed holds none.
"""

from __future__ import annotations

import logging
import re
import struct
import zlib
from collections.abc import Iterable, Iterator
from typing import Final, Literal, NamedTuple

LOG = logging.getLogger(__name__)

PictureFormat = Literal["jpeg", "png"]
MetadataFormat = Literal["jpeg", "png", "webp", "tiff"]
BlockKind = Literal["exif", "xmp", "iptc"]

_JPEG_MAGIC: Final = b"\xff\xd8\xff"
_PNG_MAGIC: Final = b"\x89PNG\r\n\x1a\n"
_TIFF_MAGICS: Final = (b"II*\x00", b"MM\x00*")
_WEBP_HEADER_BYTES: Final = 12

_EOI, _SOS = 0xD9, 0xDA
_APP0, _APP1, _APP2, _APP13, _APP14, _COM = 0xE0, 0xE1, 0xE2, 0xED, 0xEE, 0xFE
_XMP_LABELS: Final = (
    b"http://ns.adobe.com/xap/1.0/\x00",
    b"http://ns.adobe.com/xmp/extension/\x00",
)
_PHOTOSHOP_LABEL: Final = b"Photoshop 3.0\x00"
_IPTC_RESOURCE: Final = 0x0404
# Markers with no length behind them: TEM, the restart markers and both ends of the file.
_ALONE: Final = frozenset({0x01, *range(0xD0, 0xDA)})
# The marker that ends a scan: not a stuffed 0xFF00, a restart marker or a fill byte.
_AFTER_SCAN: Final = re.compile(rb"\xff(?=[\x01-\xcf\xd8-\xfe])")
# The application segments a decoder needs to show the picture as it was made, by their header.
_JPEG_KEPT: Final = {_APP0: b"JFIF\x00", _APP2: b"ICC_PROFILE\x00", _APP14: b"Adobe"}

_PNG_HEADER_BYTES: Final = 12
_PNG_XMP_KEYWORD: Final = b"XML:com.adobe.xmp"
# An XMP packet is a few kilobytes of text; inflating stops here so a crafted chunk stays small.
_XMP_MAX_BYTES: Final = 1 << 22
# Ancillary chunks that change how the pixels look; every other ancillary chunk may carry text.
_PNG_KEPT: Final = frozenset(
    b"tRNS gAMA cHRM sRGB iCCP sBIT bKGD hIST pHYs sPLT cICP mDCV cLLI acTL fcTL fdAT".split()
)

_ORIENTATION, _GPS_IFD = 0x0112, 0x8825
_SHORT, _LONG = 3, 4
# GPS tags that hold a place: latitude and longitude of the picture, and of its destination.
_POSITION_TAGS: Final = (0x0002, 0x0004, 0x0014, 0x0016)
_SIZES: Final = {"H": 2, "I": 4}
# TIFF keeps XMP and IPTC as IFD0 tags; IPTC often comes typed as LONG, so sizes go by type.
_TIFF_XMP, _TIFF_IPTC = 700, 33723
_TYPE_BYTES: Final = {1: 1, 2: 1, 7: 1, 3: 2, 4: 4}


class PictureError(ValueError):
    """A JPEG or PNG whose structure cannot be followed, so its metadata cannot be cut away."""


class _Truncated(Exception):
    """A read that left the block it was made in."""


class _Part(NamedTuple):
    marker: int
    raw: memoryview
    body: memoryview


class _Chunk(NamedTuple):
    kind: bytes
    raw: memoryview
    body: memoryview


class Block(NamedTuple):
    """One metadata block of a picture: EXIF in TIFF form, XMP text or IPTC records."""

    kind: BlockKind
    body: memoryview


def picture_format(data: bytes) -> PictureFormat | None:
    """The format the first bytes of a file say it has; None for any other."""
    if not isinstance(data, bytes):
        raise ValueError(f"data must be bytes, got {type(data).__name__}")
    if data.startswith(_JPEG_MAGIC):
        return "jpeg"
    if data.startswith(_PNG_MAGIC):
        return "png"
    return None


def metadata_format(data: bytes) -> MetadataFormat | None:
    """The format of a picture whose metadata blocks are read here; None for any other."""
    kind = picture_format(data)
    if kind is not None:
        return kind
    if data[:4] == b"RIFF" and data[8:_WEBP_HEADER_BYTES] == b"WEBP":
        return "webp"
    if data[:4] in _TIFF_MAGICS:
        return "tiff"
    return None


class _Exif:
    """The first IFD and the GPS IFD of an EXIF block, read with every offset checked."""

    def __init__(self, block: memoryview, endian: str) -> None:
        self._block = block
        self._endian = endian

    @classmethod
    def read(cls, block: memoryview) -> _Exif | None:
        """The reader of a block that begins like EXIF (with or without its `Exif` label)."""
        if bytes(block[:5]) == b"Exif\x00":
            block = block[6:]
        endian = {b"II": "<", b"MM": ">"}.get(bytes(block[:2]))
        if endian is None or len(block) < 8:
            return None
        if struct.unpack_from(endian + "H", block, 2)[0] != 42:
            return None
        return cls(block, endian)

    def _unpack(self, code: str, at: int) -> int:
        if at < 0 or at + _SIZES[code] > len(self._block):
            raise _Truncated
        return int(struct.unpack_from(self._endian + code, self._block, at)[0])

    def _tags(self, ifd_at: int) -> dict[int, tuple[int, int, int]]:
        """Each tag of an IFD as (type, count, where its 4-byte value field lies)."""
        found: dict[int, tuple[int, int, int]] = {}
        for index in range(self._unpack("H", ifd_at)):
            at = ifd_at + 2 + 12 * index
            kind, count = self._unpack("H", at + 2), self._unpack("I", at + 4)
            found[self._unpack("H", at)] = (kind, count, at + 8)
        return found

    def orientation(self) -> int:
        """The Orientation of the picture, 2 to 8; 1 (upright) when it is absent or unreadable."""
        try:
            entry = self._tags(self._unpack("I", 4)).get(_ORIENTATION)
            if entry is None or entry[:2] != (_SHORT, 1):
                return 1
            value = self._unpack("H", entry[2])
        except _Truncated:
            return 1
        return value if 1 <= value <= 8 else 1

    def has_position(self) -> bool:
        """Whether the GPS IFD names a latitude or a longitude."""
        try:
            pointer = self._tags(self._unpack("I", 4)).get(_GPS_IFD)
            if pointer is None or pointer[:2] != (_LONG, 1):
                return False
            gps = self._tags(self._unpack("I", pointer[2]))
        except _Truncated:
            return False
        return any(gps.get(tag, (0, 0, 0))[1] > 0 for tag in _POSITION_TAGS)

    def blob(self, tag: int) -> memoryview | None:
        """The bytes an IFD0 tag holds; None when it is absent, numeric or out of reach."""
        try:
            entry = self._tags(self._unpack("I", 4)).get(tag)
            if entry is None or entry[0] not in _TYPE_BYTES:
                return None
            size = entry[1] * _TYPE_BYTES[entry[0]]
            start = entry[2] if size <= 4 else self._unpack("I", entry[2])
        except _Truncated:
            return None
        if start + size > len(self._block):
            return None
        return self._block[start : start + size]


def _jpeg_parts(data: bytes) -> Iterator[_Part]:
    """The segments of a JPEG in file order, the scan data with its SOS; it stops at the EOI."""
    view, size, at = memoryview(data), len(data), 0
    while at < size:
        start = at
        if data[at] != 0xFF:
            raise PictureError(f"the JPEG has no marker at byte {at}")
        while at < size and data[at] == 0xFF:
            at += 1
        if at >= size:
            raise PictureError("the JPEG ends inside a marker")
        marker = data[at]
        at += 1
        if marker in _ALONE:
            yield _Part(marker, view[start:at], view[at:at])
            if marker == _EOI:
                return
            continue
        if at + 2 > size:
            raise PictureError(f"the JPEG ends inside the segment at byte {start}")
        length = (data[at] << 8) | data[at + 1]
        if length < 2:
            raise PictureError(
                f"the JPEG segment at byte {start} says it is {length} bytes long, "
                "and its own length takes 2"
            )
        if at + length > size:
            raise PictureError(
                f"the JPEG segment at byte {start} says it is {length} bytes long, "
                f"which does not fit the {size} bytes of the file"
            )
        body, end = view[at + 2 : at + length], at + length
        if marker == _SOS:
            found = _AFTER_SCAN.search(data, end)
            end = found.start() if found else size
        yield _Part(marker, view[start:end], body)
        at = end


def _png_chunks(data: bytes) -> Iterator[_Chunk]:
    """The chunks of a PNG in file order, up to and with its IEND."""
    view, size, at = memoryview(data), len(data), len(_PNG_MAGIC)
    while at + _PNG_HEADER_BYTES <= size:
        length = struct.unpack_from(">I", data, at)[0]
        end = at + _PNG_HEADER_BYTES + length
        kind = bytes(view[at + 4 : at + 8])
        if end > size:
            raise PictureError(
                f"the PNG chunk {kind.decode('latin-1')!r} at byte {at} says it holds {length} "
                f"bytes, which does not fit the {size} bytes of the file"
            )
        yield _Chunk(kind, view[at:end], view[at + 8 : end - 4])
        if kind == b"IEND":
            return
        at = end
    raise PictureError("the PNG has no IEND chunk")


def _jpeg_blocks(parts: Iterable[_Part]) -> Iterator[Block]:
    """EXIF and XMP from APP1 and IPTC from Photoshop's APP13, all in front of the scan."""
    for part in parts:
        if part.marker == _SOS:
            return
        if part.marker == _APP1:
            label = next((x for x in _XMP_LABELS if bytes(part.body[: len(x)]) == x), None)
            if label is None:
                yield Block("exif", part.body)
            else:
                yield Block("xmp", part.body[len(label) :])
        elif part.marker == _APP13 and bytes(part.body[:14]) == _PHOTOSHOP_LABEL:
            for records in _photoshop_iptc(part.body[len(_PHOTOSHOP_LABEL) :]):
                yield Block("iptc", records)


def _photoshop_iptc(body: memoryview) -> Iterator[memoryview]:
    """The IPTC records among Photoshop's image resources; an overrunning resource ends the walk."""
    at, size = 0, len(body)
    while at + 7 <= size and bytes(body[at : at + 4]) == b"8BIM":
        resource = struct.unpack_from(">H", body, at + 4)[0]
        # A Pascal-string name, its length byte included, padded to an even length.
        at += 6 + ((body[at + 6] + 2) & ~1)
        if at + 4 > size:
            return
        length = struct.unpack_from(">I", body, at)[0]
        at += 4
        if at + length > size:
            return
        if resource == _IPTC_RESOURCE:
            yield body[at : at + length]
        at += length + (length & 1)


def _png_xmp(body: memoryview) -> memoryview | None:
    """The text of an iTXt chunk that holds XMP, inflated when it is compressed."""
    keyword, _, rest = bytes(body).partition(b"\x00")
    if keyword != _PNG_XMP_KEYWORD or len(rest) < 2:
        return None
    compressed = rest[0] == 1
    _language, _, rest = rest[2:].partition(b"\x00")
    _translated, _, text = rest.partition(b"\x00")
    if not compressed:
        return memoryview(text)
    try:
        return memoryview(zlib.decompressobj().decompress(text, _XMP_MAX_BYTES))
    except zlib.error as error:
        LOG.debug("the XMP chunk of a PNG cannot be inflated, so it is not read: %s", error)
        return None


def _png_blocks(chunks: Iterable[_Chunk]) -> Iterator[Block]:
    for chunk in chunks:
        if chunk.kind == b"eXIf":
            yield Block("exif", chunk.body)
        elif chunk.kind == b"iTXt":
            text = _png_xmp(chunk.body)
            if text is not None:
                yield Block("xmp", text)


def _webp_blocks(data: bytes) -> Iterator[Block]:
    """The EXIF and XMP chunks of a WebP: RIFF chunks, each padded to an even length."""
    view, size, at = memoryview(data), len(data), _WEBP_HEADER_BYTES
    while at + 8 <= size:
        kind = bytes(view[at : at + 4])
        length = struct.unpack_from("<I", data, at + 4)[0]
        end = at + 8 + length
        if end > size:
            raise PictureError(
                f"the WebP chunk {kind.decode('latin-1')!r} at byte {at} says it holds {length} "
                f"bytes, which does not fit the {size} bytes of the file"
            )
        if kind == b"EXIF":
            yield Block("exif", view[at + 8 : end])
        elif kind == b"XMP ":
            yield Block("xmp", view[at + 8 : end])
        at = end + (length & 1)


def _tiff_blocks(data: bytes) -> Iterator[Block]:
    """A TIFF is itself laid out as EXIF; its XMP and IPTC hang off IFD0."""
    view = memoryview(data)
    yield Block("exif", view)
    exif = _Exif.read(view)
    if exif is None:
        return
    tagged: tuple[tuple[int, BlockKind], ...] = ((_TIFF_XMP, "xmp"), (_TIFF_IPTC, "iptc"))
    for tag, kind in tagged:
        found = exif.blob(tag)
        if found is not None:
            yield Block(kind, found)


def _blocks(data: bytes, kind: MetadataFormat | None) -> Iterator[Block]:
    try:
        if kind == "jpeg":
            yield from _jpeg_blocks(_jpeg_parts(data))
        elif kind == "png":
            yield from _png_blocks(_png_chunks(data))
        elif kind == "webp":
            yield from _webp_blocks(data)
        elif kind == "tiff":
            yield from _tiff_blocks(data)
    except PictureError as error:
        LOG.debug(
            "the %s breaks off before its metadata ends, so no position is reported: %s",
            kind,
            error,
        )


def metadata_blocks(data: bytes) -> Iterator[Block]:
    """The EXIF, XMP and IPTC blocks of a JPEG, PNG, WebP or TIFF in file order; none for others.

    Blocks past a break in the structure are not found, and the break never raises.
    """
    return _blocks(data, metadata_format(data))


def _exif_of(blocks: Iterable[Block]) -> Iterator[memoryview]:
    return (block.body for block in blocks if block.kind == "exif")


def _has_position(blocks: Iterable[memoryview]) -> bool:
    return any(exif is not None and exif.has_position() for exif in map(_Exif.read, blocks))


def _orientation_of(blocks: Iterable[memoryview]) -> int:
    """The orientation the first EXIF block gives; 1, which is upright, when there is none."""
    for exif in map(_Exif.read, blocks):
        if exif is not None:
            return exif.orientation()
    return 1


def carries_position(data: bytes) -> bool:
    """Whether a JPEG, PNG, WebP or TIFF holds a GPS latitude or longitude in an EXIF block.

    XMP and IPTC are read by media_places; a structure that breaks off before the block holds none.
    """
    return _has_position(_exif_of(metadata_blocks(data)))


def _jpeg_kept(part: _Part) -> bool:
    if not (_APP0 <= part.marker <= _APP0 + 15 or part.marker == _COM):
        return True
    header = _JPEG_KEPT.get(part.marker)
    return header is not None and bytes(part.body[: len(header)]) == header


def _orientation_block(orientation: int) -> bytes:
    """An EXIF block that says nothing but the orientation, so a picture still shows upright."""
    entry = struct.pack(">HHIHH", _ORIENTATION, _SHORT, 1, orientation, 0)
    return b"MM\x00\x2a\x00\x00\x00\x08" + struct.pack(">H", 1) + entry + b"\x00\x00\x00\x00"


def _orientation_segment(orientation: int) -> bytes:
    body = b"Exif\x00\x00" + _orientation_block(orientation)
    return bytes([0xFF, _APP1]) + struct.pack(">H", len(body) + 2) + body


def _orientation_chunk(orientation: int) -> bytes:
    block = _orientation_block(orientation)
    crc = zlib.crc32(b"eXIf" + block)
    return struct.pack(">I", len(block)) + b"eXIf" + block + struct.pack(">I", crc)


def _joined(kept: list[memoryview], at: int, added: bytes) -> bytes:
    """The kept pieces of a file with `added`, which may be empty, put before piece number `at`."""
    return b"".join(kept[:at]) + added + b"".join(kept[at:])


def _strip_jpeg(data: bytes) -> bytes:
    parts = list(_jpeg_parts(data))
    orientation = _orientation_of(_exif_of(_jpeg_blocks(parts)))
    kept = [part for part in parts if _jpeg_kept(part)]
    # The label of EXIF goes after SOI and a leading JFIF segment, where readers look for it.
    after = 1 + (len(kept) > 1 and kept[1].marker == _APP0)
    added = _orientation_segment(orientation) if orientation > 1 else b""
    return _joined([part.raw for part in kept], after, added)


def _png_kept(kind: bytes) -> bool:
    # A capital first letter marks a chunk the decoder cannot do without.
    return kind[0:1].isupper() or kind in _PNG_KEPT


def _strip_png(data: bytes) -> bytes:
    chunks = list(_png_chunks(data))
    orientation = _orientation_of(_exif_of(_png_blocks(chunks)))
    kept = [chunk.raw for chunk in chunks if _png_kept(chunk.kind)]
    added = _orientation_chunk(orientation) if orientation > 1 else b""
    # Right behind IHDR, which a PNG must open with.
    return _PNG_MAGIC + _joined(kept, 1, added)


def strip_metadata(data: bytes) -> bytes | None:
    """A JPEG or PNG without text, EXIF, XMP, thumbnails or trailing data; None for any other file.

    Pixels, profile and orientation stay; a broken structure raises PictureError, not a bad copy.
    """
    kind = picture_format(data)
    if kind == "jpeg":
        stripped = _strip_jpeg(data)
    elif kind == "png":
        stripped = _strip_png(data)
    else:
        return None
    LOG.debug("a %s of %d bytes is %d bytes without its metadata", kind, len(data), len(stripped))
    return stripped
