"""Where a file says it was made: ffprobe tags, and the EXIF, XMP and IPTC blocks of a picture."""

from __future__ import annotations

import io
import struct
import zlib
from dataclasses import replace
from pathlib import Path

import pytest
from fal_exif_docs import (
    LATITUDE,
    LONGITUDE,
    NO_PLACE,
    ExifSpec,
    chunk,
    exif_segment,
    jpeg,
    png,
    segment,
)
from fal_fetch_docs import STILL_PROBE
from fal_plan_docs import MakeFile
from falkit.fetch_probe import Inspection
from falkit.media_places import places_in

LIMIT = 1_000_000
PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE), orientation=1)
GPS_TEXT = "a GPS position in its EXIF block"
XMP_GPS_TEXT = "a GPS position in its XMP block"
XMP_PLACE_TEXT = "a place name in its XMP block"
IPTC_TEXT = "a place name in its IPTC block"
XMP_LABEL = b"http://ns.adobe.com/xap/1.0/\x00"
XMP_GPS_ATTRIBUTE = b'<rdf:Description exif:GPSLatitude="52,0.0N" exif:GPSLongitude="13,0.0E"/>'
XMP_GPS_ELEMENT = b"<exif:GPSLatitude>52,0.0N</exif:GPSLatitude>"
XMP_CITY = b"<photoshop:City>Berlin</photoshop:City>"
XMP_PLAIN = b'<rdf:Description xmp:CreatorTool="paint" exif:GPSLatitude=""/>'


def riff(kind: bytes, data: bytes) -> bytes:
    return kind + struct.pack("<I", len(data)) + data + b"\x00" * (len(data) & 1)


def webp(*chunks: bytes) -> bytes:
    body = b"WEBP" + riff(b"VP8L", b"\x2f\x00\x00\x00\x00") + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def tiff(tag: int, kind: int, payload: bytes) -> bytes:
    """A little-endian TIFF whose IFD0 holds one tag, its payload right behind the IFD."""
    count = len(payload) // {1: 1, 7: 1, 4: 4}[kind]
    entry = struct.pack("<HHII", tag, kind, count, 8 + 2 + 12 + 4)
    return b"II*\x00" + struct.pack("<IH", 8, 1) + entry + struct.pack("<I", 0) + payload


def itxt(text: bytes, compressed: bool = False) -> bytes:
    body = zlib.compress(text) if compressed else text
    return chunk(b"iTXt", b"XML:com.adobe.xmp\x00" + bytes([compressed, 0]) + b"\x00\x00" + body)


def iim(dataset: int, value: bytes) -> bytes:
    return b"\x1c\x02" + bytes([dataset]) + struct.pack(">H", len(value)) + value


def photoshop(records: bytes) -> bytes:
    resource = b"8BIM" + struct.pack(">H", 0x0404) + b"\x00\x00" + struct.pack(">I", len(records))
    return segment(0xED, b"Photoshop 3.0\x00" + resource + records + b"\x00" * (len(records) & 1))


def pillow_picture(form: str) -> bytes:
    from PIL import Image

    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (52.0, 0.0, 0.0), 3: "E", 4: (13.0, 0.0, 0.0)}
    out = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 100, 50)).save(out, form, exif=exif.tobytes())
    return out.getvalue()


def seen(*tags: str) -> Inspection:
    return replace(Inspection(STILL_PROBE), location_tags=tags)


@pytest.fixture
def picture(make_file: MakeFile) -> Path:
    return make_file("plain.png", png())


class TestTagsFromFfprobe:
    def test_a_file_with_no_tags_names_no_place(self, picture: Path) -> None:
        assert places_in(picture, seen(), LIMIT) == ""

    def test_each_tag_is_named_in_the_order_ffprobe_gave_them(self, picture: Path) -> None:
        found = places_in(picture, seen("gpslatitude", "location", "location-eng"), LIMIT)

        assert found == "the tag gpslatitude, the tag location, the tag location-eng"


class TestExifOfPictures:
    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("photo.jpg", jpeg(exif_segment(PLACED.block()))),
            ("photo.png", png(chunk(b"eXIf", PLACED.block()))),
            ("photo.dat", jpeg(exif_segment(PLACED.block()))),
            ("little.jpg", jpeg(exif_segment(ExifSpec(order="II", gps=(LATITUDE,)).block()))),
        ],
        ids=["jpeg", "png", "jpeg under another name", "little-endian jpeg"],
    )
    def test_a_position_in_the_exif_block_is_named(
        self, make_file: MakeFile, name: str, content: bytes
    ) -> None:
        assert places_in(make_file(name, content), seen(), LIMIT) == GPS_TEXT

    @pytest.mark.parametrize(
        "content",
        [
            jpeg(exif_segment(ExifSpec(orientation=6).block())),
            jpeg(exif_segment(ExifSpec(gps=NO_PLACE).block())),
            jpeg(),
            png(),
        ],
        ids=["orientation only", "reference letters only", "plain jpeg", "plain png"],
    )
    def test_a_picture_that_says_nothing_of_a_place_names_none(
        self, make_file: MakeFile, content: bytes
    ) -> None:
        assert places_in(make_file("photo.jpg", content), seen(), LIMIT) == ""

    def test_tags_come_before_the_position(self, make_file: MakeFile) -> None:
        located = make_file("photo.jpg", jpeg(exif_segment(PLACED.block())))

        assert places_in(located, seen("location"), LIMIT) == f"the tag location, {GPS_TEXT}"

    def test_a_file_that_is_no_picture_has_no_exif_to_read(self, make_file: MakeFile) -> None:
        assert places_in(make_file("notes.txt", "GPSLatitude 37.33"), seen(), LIMIT) == ""


class TestOtherFormsAndBlocks:
    @pytest.mark.parametrize(
        ("name", "content", "named"),
        [
            ("photo.webp", webp(riff(b"EXIF", PLACED.block())), GPS_TEXT),
            ("labelled.webp", webp(riff(b"EXIF", b"Exif\x00\x00" + PLACED.block())), GPS_TEXT),
            ("photo.tiff", PLACED.block(), GPS_TEXT),
            ("pillow.webp", pillow_picture("WEBP"), GPS_TEXT),
            ("pillow.tiff", pillow_picture("TIFF"), GPS_TEXT),
            ("attribute.jpg", jpeg(segment(0xE1, XMP_LABEL + XMP_GPS_ATTRIBUTE)), XMP_GPS_TEXT),
            ("element.jpg", jpeg(segment(0xE1, XMP_LABEL + XMP_GPS_ELEMENT)), XMP_GPS_TEXT),
            ("xmp.webp", webp(riff(b"XMP ", XMP_GPS_ELEMENT)), XMP_GPS_TEXT),
            ("xmp.png", png(itxt(XMP_GPS_ELEMENT)), XMP_GPS_TEXT),
            ("packed.png", png(itxt(XMP_GPS_ELEMENT, compressed=True)), XMP_GPS_TEXT),
            ("xmp.tiff", tiff(700, 1, XMP_GPS_ELEMENT), XMP_GPS_TEXT),
            ("city.jpg", jpeg(segment(0xE1, XMP_LABEL + XMP_CITY)), XMP_PLACE_TEXT),
            ("iptc.jpg", jpeg(photoshop(iim(90, b"Berlin") + iim(101, b"Germany"))), IPTC_TEXT),
            ("iptc.tiff", tiff(33723, 4, iim(92, b"Mitte") + b"\x00\x00\x00"), IPTC_TEXT),
        ],
        ids=[
            "webp exif",
            "webp exif with its label",
            "tiff exif",
            "pillow webp",
            "pillow tiff",
            "jpeg xmp attribute",
            "jpeg xmp element",
            "webp xmp",
            "png xmp",
            "png xmp compressed",
            "tiff xmp",
            "jpeg xmp city",
            "jpeg iptc",
            "tiff iptc",
        ],
    )
    def test_a_place_in_any_read_block_is_named(
        self, make_file: MakeFile, name: str, content: bytes, named: str
    ) -> None:
        assert places_in(make_file(name, content), seen(), LIMIT) == named

    def test_every_kind_of_place_is_named_in_one_file(self, make_file: MakeFile) -> None:
        content = jpeg(
            exif_segment(PLACED.block()),
            segment(0xE1, XMP_LABEL + XMP_GPS_ELEMENT + XMP_CITY),
            photoshop(iim(90, b"Berlin")),
        )

        found = places_in(make_file("all.jpg", content), seen(), LIMIT)

        assert found == f"{GPS_TEXT}, {XMP_GPS_TEXT}, {XMP_PLACE_TEXT}, {IPTC_TEXT}"

    @pytest.mark.parametrize(
        "content",
        [
            webp(),
            webp(riff(b"EXIF", ExifSpec(orientation=6).block())),
            ExifSpec(orientation=6).block(),
            jpeg(segment(0xE1, XMP_LABEL + XMP_PLAIN)),
            png(itxt(XMP_PLAIN)),
            jpeg(photoshop(iim(120, b"a caption") + iim(90, b""))),
            tiff(33723, 7, iim(120, b"a caption")),
            webp(riff(b"XMP ", XMP_GPS_ELEMENT))[:-10],
            jpeg(photoshop(b"\x1c\x02\x5a\x80\x04" + b"Berlin")),
            png(chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x01\x00\x00\x00not zlib")),
        ],
        ids=[
            "plain webp",
            "webp orientation only",
            "tiff orientation only",
            "xmp with an empty position",
            "png xmp with an empty position",
            "iptc caption and an empty city",
            "tiff iptc caption",
            "webp chunk that overruns the file",
            "iptc extended length",
            "png xmp that does not inflate",
        ],
    )
    def test_a_block_that_names_no_place_or_cannot_be_read_names_none(
        self, make_file: MakeFile, content: bytes
    ) -> None:
        assert places_in(make_file("picture.bin", content), seen(), LIMIT) == ""


class TestArguments:
    def test_what_ffprobe_found_must_be_an_inspection(self, picture: Path) -> None:
        with pytest.raises(ValueError, match=r"^found must be an Inspection"):
            places_in(picture, STILL_PROBE, LIMIT)  # type: ignore[arg-type]

    def test_the_path_must_be_a_path(self) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path"):
            places_in("photo.jpg", seen(), LIMIT)  # type: ignore[arg-type]
