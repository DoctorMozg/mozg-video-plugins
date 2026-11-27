"""What names a place in a media file: ffprobe's location tags, and EXIF, XMP and IPTC blocks."""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Final

from falkit.fetch_probe import Inspection
from falkit.media_exif import Block, carries_position, metadata_blocks
from falkit.media_files import read_tagged
from falkit.text import quoted

# A property with a value, as an attribute (name="v") or an element (<name>v<); empty says nothing.
_VALUED: Final = rb"(?:\s*=\s*[\"'][^\"']|>[^<\s])"
_XMP_POSITION: Final = re.compile(rb"\bexif(?:EX)?:GPS(?:Dest)?L(?:atitude|ongitude)" + _VALUED)
_XMP_PLACE: Final = re.compile(
    rb"\b(?:photoshop:(?:City|State|Country)|Iptc4xmpCore:(?:Location|CountryCode)"
    rb"|Iptc4xmpExt:(?:City|Sublocation|ProvinceState|CountryName|CountryCode))" + _VALUED
)
# IPTC IIM record 2: location code and name, city, sublocation, state, country code and name.
_IPTC_PLACES: Final = frozenset({26, 27, 90, 92, 95, 100, 101})
_IIM_TAG: Final = 0x1C
_IIM_HEADER_BYTES: Final = 5


def _iptc_names_place(records: memoryview) -> bool:
    """Whether IIM records hold a place dataset with a value; an extended length ends the walk."""
    at, size = 0, len(records)
    while at + _IIM_HEADER_BYTES <= size and records[at] == _IIM_TAG:
        record, dataset = records[at + 1], records[at + 2]
        length = struct.unpack_from(">H", records, at + 3)[0]
        # The top bit marks an extended length, used only for blocks far larger than a name.
        if length & 0x8000:
            return False
        if record == 2 and dataset in _IPTC_PLACES and length > 0:
            return True
        at += _IIM_HEADER_BYTES + length
    return False


def _named_in(blocks: list[Block]) -> list[str]:
    xmp = [bytes(block.body) for block in blocks if block.kind == "xmp"]
    named = []
    if any(_XMP_POSITION.search(text) for text in xmp):
        named.append("a GPS position in its XMP block")
    if any(_XMP_PLACE.search(text) for text in xmp):
        named.append("a place name in its XMP block")
    if any(_iptc_names_place(block.body) for block in blocks if block.kind == "iptc"):
        named.append("a place name in its IPTC block")
    return named


def places_in(path: Path, found: Inspection, max_bytes: int) -> str:
    """What names a place in the file, by name only: the place itself is never shown."""
    if not isinstance(found, Inspection):
        raise ValueError(f"found must be an Inspection, got {quoted(found)}")
    places = [f"the tag {name}" for name in found.location_tags]
    picture = read_tagged(path, max_bytes)
    if picture is not None:
        if carries_position(picture):
            places.append("a GPS position in its EXIF block")
        places.extend(_named_in(list(metadata_blocks(picture))))
    return ", ".join(places)
