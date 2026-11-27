"""Finding a GPS position in the EXIF block of a JPEG or a PNG, by hand and without raising."""

from __future__ import annotations

import logging

import pytest
from fal_exif_docs import (
    DESTINATION_LATITUDE,
    DESTINATION_LONGITUDE,
    EOI,
    JFIF,
    LATITUDE,
    LONGITUDE,
    NO_PLACE,
    PNG_SIGNATURE,
    SCAN,
    SOI,
    VERSION_ID,
    ExifSpec,
    chunk,
    exif_segment,
    jpeg,
    png,
    segment,
)
from falkit.media_exif import PictureFormat, carries_position, picture_format

PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE))
# The value field of the last entry and the pointer to a next IFD, 8 bytes, are never read.
READ_BYTES = len(PLACED.block()) - 8


def in_jpeg(spec: ExifSpec) -> bytes:
    return jpeg(JFIF, exif_segment(spec.block()))


def in_png(spec: ExifSpec) -> bytes:
    return png(chunk(b"eXIf", spec.block()))


class TestTheFormatOfAFile:
    @pytest.mark.parametrize(
        ("data", "kind"),
        [
            (jpeg(), "jpeg"),
            (png(), "png"),
            (b"\xff\xd8\xff", "jpeg"),
            (PNG_SIGNATURE, "png"),
            (b"", None),
            (b"\xff\xd8", None),
            (PNG_SIGNATURE[:7], None),
            (b"GIF89a", None),
            (b"RIFF\x00\x00\x00\x00WEBPVP8 ", None),
            (b"%PDF-1.4", None),
            (b" \xff\xd8\xff", None),
        ],
        ids=[
            "jpeg",
            "png",
            "bare jpeg magic",
            "bare png signature",
            "empty",
            "two bytes of jpeg",
            "seven bytes of png",
            "gif",
            "webp",
            "pdf",
            "magic that does not start the file",
        ],
    )
    def test_the_first_bytes_say_the_format(self, data: bytes, kind: PictureFormat | None) -> None:
        assert picture_format(data) == kind

    @pytest.mark.parametrize(
        "data", [None, "text", bytearray(b"\xff\xd8\xff"), memoryview(b"\xff\xd8\xff"), 5]
    )
    def test_what_is_no_bytes_is_refused(self, data: object) -> None:
        with pytest.raises(ValueError, match=r"^data must be bytes, got "):
            picture_format(data)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=r"^data must be bytes, got "):
            carries_position(data)  # type: ignore[arg-type]


class TestAPositionInAJpeg:
    @pytest.mark.parametrize("order", ["MM", "II"])
    @pytest.mark.parametrize(
        "tags",
        [
            (LATITUDE,),
            (LONGITUDE,),
            (LATITUDE, LONGITUDE),
            (VERSION_ID, LONGITUDE),
            (DESTINATION_LATITUDE,),
            (DESTINATION_LONGITUDE,),
        ],
        ids=["latitude", "longitude", "both", "after a version", "to latitude", "to longitude"],
    )
    def test_a_latitude_or_a_longitude_in_the_gps_block_is_a_position(
        self, order: str, tags: tuple[int, ...]
    ) -> None:
        assert carries_position(in_jpeg(ExifSpec(order=order, gps=tags))) is True

    @pytest.mark.parametrize("order", ["MM", "II"])
    @pytest.mark.parametrize(
        "tags",
        [(), (VERSION_ID,), NO_PLACE, (VERSION_ID, *NO_PLACE)],
        ids=["no tags", "version only", "references and stamps", "everything but a place"],
    )
    def test_a_gps_block_that_names_no_place_is_none(
        self, order: str, tags: tuple[int, ...]
    ) -> None:
        assert carries_position(in_jpeg(ExifSpec(order=order, gps=tags))) is False

    @pytest.mark.parametrize("order", ["MM", "II"])
    def test_an_orientation_alone_is_no_position(self, order: str) -> None:
        assert carries_position(in_jpeg(ExifSpec(order=order, orientation=6))) is False

    @pytest.mark.parametrize("order", ["MM", "II"])
    def test_a_position_next_to_an_orientation_is_found(self, order: str) -> None:
        spec = ExifSpec(order=order, orientation=8, gps=(LATITUDE,))

        assert carries_position(in_jpeg(spec)) is True

    @pytest.mark.parametrize(
        "spec",
        [
            ExifSpec(gps=(LATITUDE,), pointer_type=3),
            ExifSpec(gps=(LATITUDE,), pointer_type=5),
            ExifSpec(gps=(LATITUDE,), pointer_count=0),
            ExifSpec(gps=(LATITUDE,), pointer_count=2),
            ExifSpec(gps=(LATITUDE,), gps_at=10_000),
            ExifSpec(gps=(LATITUDE,), gps_at=0xFFFFFFFF),
            ExifSpec(gps=(LATITUDE,), tag_count=0),
            ExifSpec(order="II", gps=(LATITUDE,), gps_at=0xFFFFFFFF),
        ],
        ids=[
            "pointer of short type",
            "pointer of rational type",
            "pointer to no value",
            "pointer to two values",
            "pointer past the block",
            "pointer at the end of the address space",
            "tag with no values",
            "little-endian pointer at the end of the address space",
        ],
    )
    def test_a_block_that_does_not_lead_to_a_position_is_none(self, spec: ExifSpec) -> None:
        assert carries_position(in_jpeg(spec)) is False

    @pytest.mark.parametrize("cut", range(READ_BYTES))
    def test_a_block_cut_short_before_its_last_entry_is_none_and_never_raises(
        self, cut: int
    ) -> None:
        block = PLACED.block()[:cut]

        assert carries_position(jpeg(exif_segment(block))) is False

    def test_a_block_cut_short_after_its_last_entry_is_still_found(self) -> None:
        block = PLACED.block()[:READ_BYTES]

        assert carries_position(jpeg(exif_segment(block))) is True

    @pytest.mark.parametrize("order", ["MM", "II"])
    def test_an_entry_count_larger_than_the_block_is_none(self, order: str) -> None:
        block = bytearray(ExifSpec(order=order, gps=(LATITUDE,)).block())
        block[8:10] = b"\xff\xff"

        assert carries_position(jpeg(exif_segment(bytes(block)))) is False

    def test_an_ifd_that_points_at_itself_is_read_once(self) -> None:
        block = bytearray(ExifSpec(gps=(VERSION_ID,)).block())
        block[22:26] = (8).to_bytes(4, "big")

        assert carries_position(jpeg(exif_segment(bytes(block)))) is False

    @pytest.mark.parametrize(
        "label", [b"Exif\x00\x00", b"Exif\x00\xff", b"Exif\x00 "], ids=["zero", "padding", "space"]
    )
    def test_the_byte_after_the_label_is_not_looked_at(self, label: bytes) -> None:
        data = jpeg(segment(0xE1, label + PLACED.block()))

        assert carries_position(data) is True

    @pytest.mark.parametrize(
        "label", [b"Exif\x00", b"Exif", b"EXIF\x00\x00", b"Exiff\x00", b"JFIF\x00\x00"]
    )
    def test_a_segment_with_another_label_is_not_exif(self, label: bytes) -> None:
        assert carries_position(jpeg(segment(0xE1, label + PLACED.block()))) is False

    @pytest.mark.parametrize("magic", [b"\x00\x2b", b"\x00\x00", b"\x2a\x00", b"\x00\x2c"])
    def test_a_block_whose_magic_number_is_not_42_is_not_exif(self, magic: bytes) -> None:
        block = PLACED.block()

        assert carries_position(jpeg(exif_segment(block[:2] + magic + block[4:]))) is False

    def test_a_block_with_no_label_at_all_is_read_all_the_same(self) -> None:
        assert carries_position(jpeg(segment(0xE1, PLACED.block()))) is True

    @pytest.mark.parametrize("marker", [0xE0, 0xE2, 0xE3, 0xED, 0xEE, 0xEF, 0xFE])
    @pytest.mark.parametrize("label", [b"Exif\x00\x00", b""], ids=["with a label", "without one"])
    def test_a_block_in_a_segment_other_than_app1_is_not_read(
        self, marker: int, label: bytes
    ) -> None:
        assert carries_position(jpeg(segment(marker, label + PLACED.block()))) is False

    def test_xmp_that_names_a_position_in_words_is_not_read(self) -> None:
        xmp = b"http://ns.adobe.com/xap/1.0/\x00<exif:GPSLatitude>37,20.08N</exif:GPSLatitude>"

        assert carries_position(jpeg(segment(0xE1, xmp))) is False

    def test_the_exif_block_may_come_after_other_application_segments(self) -> None:
        xmp = segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x/>")
        data = jpeg(
            JFIF, xmp, segment(0xE2, b"ICC_PROFILE\x00\x01\x01"), exif_segment(PLACED.block())
        )

        assert carries_position(data) is True

    def test_a_second_exif_block_is_looked_at_too(self) -> None:
        first = exif_segment(ExifSpec(orientation=6).block())

        assert carries_position(jpeg(first, exif_segment(PLACED.block()))) is True

    def test_a_block_behind_the_start_of_the_scan_is_not_looked_at(self) -> None:
        late = exif_segment(PLACED.block())

        assert carries_position(jpeg(scan=SCAN + late)) is False

    @pytest.mark.parametrize(
        "data",
        [
            b"\xff\xd8\xff",
            SOI + b"\xff\xe1",
            SOI + b"\xff\xe1\x00",
            SOI + b"\xff\xe1\x00\x00",
            SOI + b"\xff\xe1\x00\x01",
            SOI + b"\xff\xe1\xff\xff" + b"Exif\x00\x00",
            SOI + b"junk",
            SOI + b"\xff\xff\xff",
            SOI + b"\xff\xd8" + EOI,
        ],
        ids=[
            "magic only",
            "marker without a length",
            "half a length",
            "length of zero",
            "length of one",
            "segment longer than the file",
            "bytes where a marker belongs",
            "fill bytes to the end",
            "a start where a segment belongs",
        ],
    )
    def test_a_file_that_breaks_off_is_none_and_never_raises(self, data: bytes) -> None:
        assert carries_position(data) is False

    def test_a_break_is_logged_for_debugging_without_the_content(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.media_exif")

        carries_position(SOI + b"\xff\xe1\xff\xff" + b"Exif\x00\x00")

        (record,) = caplog.records
        assert record.getMessage() == (
            "the jpeg breaks off before its metadata ends, so no position is reported: "
            "the JPEG segment at byte 2 says it is 65535 bytes long, "
            "which does not fit the 12 bytes of the file"
        )

    def test_a_file_without_any_exif_is_none(self) -> None:
        assert carries_position(jpeg(JFIF)) is False
        assert carries_position(jpeg()) is False


class TestAPositionInAPng:
    @pytest.mark.parametrize("order", ["MM", "II"])
    def test_a_latitude_or_a_longitude_in_the_exif_chunk_is_a_position(self, order: str) -> None:
        assert carries_position(in_png(ExifSpec(order=order, gps=(LONGITUDE,)))) is True

    @pytest.mark.parametrize("order", ["MM", "II"])
    def test_a_gps_block_that_names_no_place_is_none(self, order: str) -> None:
        assert carries_position(in_png(ExifSpec(order=order, gps=NO_PLACE))) is False

    def test_a_chunk_without_a_gps_block_is_none(self) -> None:
        assert carries_position(in_png(ExifSpec(orientation=6))) is False

    def test_the_label_some_writers_put_in_front_of_the_block_is_tolerated(self) -> None:
        data = png(chunk(b"eXIf", b"Exif\x00\x00" + PLACED.block()))

        assert carries_position(data) is True

    def test_the_chunk_may_come_after_the_pixels(self) -> None:
        data = PNG_SIGNATURE + png()[len(PNG_SIGNATURE) :].replace(
            chunk(b"IEND"), chunk(b"eXIf", PLACED.block()) + chunk(b"IEND")
        )

        assert carries_position(data) is True

    def test_a_chunk_behind_the_end_of_the_image_is_not_looked_at(self) -> None:
        assert carries_position(png(tail=chunk(b"eXIf", PLACED.block()))) is False

    @pytest.mark.parametrize("kind", [b"tEXt", b"zTXt", b"iTXt", b"prVt", b"caBX", b"tIME"])
    def test_a_block_in_any_chunk_but_the_exif_chunk_is_not_read(self, kind: bytes) -> None:
        assert carries_position(png(chunk(kind, PLACED.block()))) is False

    @pytest.mark.parametrize("kind", [b"tEXt", b"zTXt", b"iTXt"])
    def test_text_that_names_a_position_is_not_read(self, kind: bytes) -> None:
        text = b"Raw profile type exif\x00GPSLatitude 37.33"

        assert carries_position(png(chunk(kind, text))) is False

    @pytest.mark.parametrize("cut", range(READ_BYTES))
    def test_a_chunk_cut_short_before_its_last_entry_is_none_and_never_raises(
        self, cut: int
    ) -> None:
        assert carries_position(png(chunk(b"eXIf", PLACED.block()[:cut]))) is False

    @pytest.mark.parametrize(
        "data",
        [
            PNG_SIGNATURE,
            PNG_SIGNATURE + b"\x00\x00\x00",
            PNG_SIGNATURE + chunk(b"IHDR", bytes(13))[:-1],
            PNG_SIGNATURE + b"\xff\xff\xff\xffeXIf",
            png()[: -len(chunk(b"IEND"))],
        ],
        ids=[
            "signature only",
            "half a chunk header",
            "chunk missing its last byte",
            "chunk longer than the file",
            "no end chunk",
        ],
    )
    def test_a_file_that_breaks_off_is_none_and_never_raises(self, data: bytes) -> None:
        assert carries_position(data) is False

    def test_a_break_is_logged_for_debugging_without_the_content(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.media_exif")

        carries_position(PNG_SIGNATURE + b"\x00\x00\x01\x00eXIf")

        (record,) = caplog.records
        assert record.getMessage() == (
            "the png breaks off before its metadata ends, so no position is reported: "
            "the PNG has no IEND chunk"
        )

    def test_a_png_without_any_exif_is_none(self) -> None:
        assert carries_position(png()) is False
