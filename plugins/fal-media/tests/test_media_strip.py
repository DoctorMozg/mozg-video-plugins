"""Cutting the metadata out of a JPEG or a PNG, and keeping what the picture needs to look right."""

from __future__ import annotations

import logging
import re
import subprocess
import zlib
from pathlib import Path

import pytest
from fal_exif_docs import (
    EOI,
    IHDR,
    JFIF,
    LATITUDE,
    LONGITUDE,
    PNG_SIGNATURE,
    SCAN,
    SOI,
    TABLES,
    ExifSpec,
    chunk,
    exif_segment,
    jpeg,
    png,
    png_chunks,
    segment,
)
from fal_fetch_docs import media, requires_ffmpeg
from falkit.fetch_probe import inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.media_exif import PictureError, carries_position, strip_metadata
from falkit.media_kinds import PICTURE, kind_of

PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE), orientation=1)
ICC = segment(0xE2, b"ICC_PROFILE\x00\x01\x02" + bytes(20))
ADOBE = segment(0xEE, b"Adobe\x00d\x00\x00\x00\x00\x01")
RESTART_INTERVAL = segment(0xDD, b"\x00\x04")
TABLE_OF_CODES = segment(0xC4, bytes(17))

JPEG_METADATA = {
    "exif with a position": exif_segment(PLACED.block()),
    "xmp": segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>"),
    "extended xmp": segment(0xE1, b"http://ns.adobe.com/xmp/extension/\x00" + bytes(40)),
    "photoshop and iptc": segment(0xED, b"Photoshop 3.0\x00" + b"8BIM" + bytes(20)),
    "comment": segment(0xFE, b"made by SecretCam 9000"),
    "jfxx thumbnail": segment(0xE0, b"JFXX\x00\x10" + bytes(30)),
    "multi-picture index": segment(0xE2, b"MPF\x00" + bytes(30)),
    "flashpix": segment(0xE2, b"FPXR\x00" + bytes(30)),
    "ducky": segment(0xEC, b"Ducky" + bytes(8)),
    "meta": segment(0xE3, b"Meta\x00" + bytes(8)),
    "last application segment": segment(0xEF, b"x"),
    "empty application segment": segment(0xE1, b""),
    "empty comment": segment(0xFE, b""),
    "almost a colour profile": segment(0xE2, b"ICC_PROFILEx" + bytes(10)),
    "almost a jfif header": segment(0xE0, b"JFIX\x00" + bytes(10)),
    "jfif header without its terminator": segment(0xE0, b"JFIFx" + bytes(10)),
    "almost an adobe header": segment(0xEE, b"Adobx" + bytes(8)),
}
PNG_METADATA = {
    "exif": chunk(b"eXIf", PLACED.block()),
    "text": chunk(b"tEXt", b"prompt\x00a secret prompt"),
    "compressed text": chunk(b"zTXt", b"prompt\x00\x00" + zlib.compress(b"a secret prompt")),
    "international text": chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00<x/>"),
    "time": chunk(b"tIME", bytes(7)),
    "private ancillary chunk": chunk(b"prVt", b"x"),
    "content credentials": chunk(b"caBX", b"c2pa"),
    "digital signature": chunk(b"dSIG", b"signature"),
}
PNG_LOOK = {
    "transparency": chunk(b"tRNS", b"\x00\x01"),
    "gamma": chunk(b"gAMA", bytes(4)),
    "chromaticities": chunk(b"cHRM", bytes(32)),
    "rendering intent": chunk(b"sRGB", b"\x00"),
    "colour profile": chunk(b"iCCP", b"profile\x00\x00" + zlib.compress(b"icc")),
    "significant bits": chunk(b"sBIT", b"\x08"),
    "background": chunk(b"bKGD", b"\x00\x00"),
    "pixel size": chunk(b"pHYs", bytes(9)),
    "suggested palette": chunk(b"sPLT", b"name\x00\x08"),
    "coding independent code points": chunk(b"cICP", bytes(4)),
    "animation control": chunk(b"acTL", bytes(8)),
    "frame control": chunk(b"fcTL", bytes(26)),
    "frame data": chunk(b"fdAT", bytes(8)),
    "palette": chunk(b"PLTE", bytes(3)),
    "critical chunk of a private kind": chunk(b"CrIt", b"x"),
}


class TestJpegMetadata:
    @pytest.mark.parametrize("dropped", JPEG_METADATA.values(), ids=JPEG_METADATA)
    def test_a_segment_that_only_describes_the_picture_is_dropped(self, dropped: bytes) -> None:
        assert strip_metadata(jpeg(JFIF, dropped)) == jpeg(JFIF)

    def test_all_of_it_together_leaves_the_bare_picture(self) -> None:
        everything = jpeg(JFIF, *JPEG_METADATA.values())

        assert strip_metadata(everything) == jpeg(JFIF)

    @pytest.mark.parametrize("kept", [JFIF, ICC, ADOBE, RESTART_INTERVAL], ids=str)
    def test_a_segment_the_decoder_needs_stays(self, kept: bytes) -> None:
        assert strip_metadata(jpeg(JFIF, kept)) == jpeg(JFIF, kept)

    def test_the_colour_profile_of_several_segments_stays_whole(self) -> None:
        second = segment(0xE2, b"ICC_PROFILE\x00\x02\x02" + bytes(20))

        assert strip_metadata(jpeg(JFIF, ICC, second)) == jpeg(JFIF, ICC, second)

    def test_what_stays_keeps_its_order_between_what_goes(self) -> None:
        mixed = jpeg(JFIF, JPEG_METADATA["comment"], ICC, JPEG_METADATA["xmp"], ADOBE)

        assert strip_metadata(mixed) == jpeg(JFIF, ICC, ADOBE)

    def test_a_segment_between_the_tables_and_the_scan_goes_too(self) -> None:
        data = SOI + JFIF + TABLES + JPEG_METADATA["comment"] + SCAN + EOI

        assert strip_metadata(data) == jpeg(JFIF)

    def test_the_scan_data_stays_byte_for_byte_with_its_stuffing_and_restart_markers(self) -> None:
        stripped = strip_metadata(jpeg(JFIF, JPEG_METADATA["xmp"]))

        assert stripped is not None
        assert stripped.endswith(TABLES + SCAN + EOI)

    def test_the_scans_of_a_progressive_picture_all_stay_with_what_lies_between(self) -> None:
        between = TABLE_OF_CODES + JPEG_METADATA["comment"] + TABLE_OF_CODES
        data = SOI + JFIF + TABLES + SCAN + between + SCAN + EOI

        assert strip_metadata(data) == (
            SOI + JFIF + TABLES + SCAN + TABLE_OF_CODES + TABLE_OF_CODES + SCAN + EOI
        )

    def test_a_marker_that_stands_alone_has_no_length_to_read(self) -> None:
        data = SOI + JFIF + b"\xff\x01" + TABLES + b"\xff\xd3" + SCAN + EOI

        assert strip_metadata(data) == data

    @pytest.mark.parametrize("marker", range(0xD0, 0xD8))
    def test_every_restart_marker_stands_alone_too(self, marker: int) -> None:
        data = SOI + JFIF + bytes([0xFF, marker]) + TABLES + SCAN + EOI

        assert strip_metadata(data) == data

    def test_a_file_that_ends_right_after_a_segment_is_kept_to_that_byte(self) -> None:
        assert strip_metadata(SOI + JFIF) == SOI + JFIF

    def test_a_file_of_nothing_but_a_comment_is_left_with_its_start_marker(self) -> None:
        assert strip_metadata(SOI + JPEG_METADATA["comment"]) == SOI

    def test_a_fill_byte_goes_with_the_segment_it_stood_before(self) -> None:
        data = SOI + JFIF + b"\xff" + JPEG_METADATA["comment"] + TABLES + SCAN + EOI

        assert strip_metadata(data) == jpeg(JFIF)

    def test_a_fill_byte_before_a_segment_that_stays_stays_too(self) -> None:
        data = SOI + JFIF + b"\xff" + TABLES + SCAN + EOI

        assert strip_metadata(data) == data

    @pytest.mark.parametrize(
        "tail",
        [b"MOTIONPHOTO\x00ftypmp42", SOI + b"\xff\xe2\x00\x04MP" + EOI, b"\x00" * 100],
        ids=["video behind the picture", "second picture", "padding"],
    )
    def test_what_follows_the_end_of_the_picture_goes(self, tail: bytes) -> None:
        assert strip_metadata(jpeg(JFIF, tail=EOI + tail)) == jpeg(JFIF)

    def test_a_file_that_ends_without_its_end_marker_is_kept_to_its_last_byte(self) -> None:
        cut = jpeg(JFIF, JPEG_METADATA["xmp"], tail=b"")

        assert strip_metadata(cut) == jpeg(JFIF, tail=b"")

    def test_a_picture_without_any_metadata_comes_back_as_it_was(self) -> None:
        data = jpeg(JFIF, ICC)

        assert strip_metadata(data) == data

    @pytest.mark.parametrize("data", [jpeg(JFIF), jpeg(JFIF, *JPEG_METADATA.values())])
    def test_stripping_twice_changes_nothing_more(self, data: bytes) -> None:
        once = strip_metadata(data)

        assert once is not None
        assert strip_metadata(once) == once


class TestJpegOrientation:
    @pytest.mark.parametrize("order", ["MM", "II"])
    @pytest.mark.parametrize("orientation", [2, 3, 4, 5, 6, 7, 8])
    def test_an_orientation_other_than_upright_stays_in_an_exif_of_its_own(
        self, order: str, orientation: int
    ) -> None:
        spec = ExifSpec(order=order, orientation=orientation, gps=(LATITUDE, LONGITUDE))

        stripped = strip_metadata(jpeg(JFIF, exif_segment(spec.block())))

        assert stripped == jpeg(JFIF, exif_segment(ExifSpec(orientation=orientation).block()))

    @pytest.mark.parametrize("orientation", [None, 0, 1, 9, 255, 65535])
    def test_an_orientation_that_means_upright_or_nothing_leaves_no_exif(
        self, orientation: int | None
    ) -> None:
        spec = ExifSpec(orientation=orientation, gps=(LATITUDE,))

        assert strip_metadata(jpeg(JFIF, exif_segment(spec.block()))) == jpeg(JFIF)

    def test_an_orientation_of_a_type_the_standard_does_not_give_it_is_not_trusted(self) -> None:
        spec = ExifSpec(orientation=6, orientation_type=4)

        assert strip_metadata(jpeg(JFIF, exif_segment(spec.block()))) == jpeg(JFIF)

    @pytest.mark.parametrize("count", [0, 2])
    def test_an_orientation_that_says_it_has_other_than_one_value_is_not_trusted(
        self, count: int
    ) -> None:
        spec = ExifSpec(orientation=6, orientation_count=count)

        assert strip_metadata(jpeg(JFIF, exif_segment(spec.block()))) == jpeg(JFIF)

    def test_the_orientation_goes_right_after_the_start_when_there_is_no_jfif(self) -> None:
        spec = ExifSpec(orientation=6, gps=(LATITUDE,))

        stripped = strip_metadata(jpeg(exif_segment(spec.block())))

        assert stripped == jpeg(exif_segment(ExifSpec(orientation=6).block()))

    def test_the_orientation_goes_after_a_jfif_segment_that_came_second(self) -> None:
        spec = ExifSpec(orientation=6, gps=(LATITUDE,))

        stripped = strip_metadata(jpeg(exif_segment(spec.block()), JFIF))

        assert stripped == jpeg(JFIF, exif_segment(ExifSpec(orientation=6).block()))

    def test_the_orientation_of_the_first_exif_block_is_the_one_that_counts(self) -> None:
        first, second = ExifSpec(orientation=3), ExifSpec(orientation=8)

        stripped = strip_metadata(
            jpeg(JFIF, exif_segment(first.block()), exif_segment(second.block()))
        )

        assert stripped == jpeg(JFIF, exif_segment(ExifSpec(orientation=3).block()))

    def test_the_exif_that_is_left_holds_no_position_and_nothing_else(self) -> None:
        spec = ExifSpec(orientation=6, gps=(LATITUDE, LONGITUDE))

        stripped = strip_metadata(jpeg(JFIF, exif_segment(spec.block())))

        assert stripped is not None
        assert carries_position(stripped) is False
        assert b"\xff\xe1" in stripped
        assert len(stripped) == len(jpeg(JFIF)) + 4 + len(b"Exif\x00\x00") + len(
            ExifSpec(orientation=6).block()
        )

    def test_an_exif_block_that_cannot_be_read_leaves_the_picture_upright(self) -> None:
        broken = exif_segment(ExifSpec(orientation=6).block()[:12])

        assert strip_metadata(jpeg(JFIF, broken)) == jpeg(JFIF)


class TestJpegThatCannotBeFollowed:
    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (
                SOI + b"\xff\xe1\x00\x01",
                "the JPEG segment at byte 2 says it is 1 bytes long, and its own length takes 2",
            ),
            (
                SOI + b"\xff\xe1\x00\x00" + bytes(8),
                "the JPEG segment at byte 2 says it is 0 bytes long, and its own length takes 2",
            ),
            (
                SOI + b"\xff\xe1\xff\xff" + bytes(8),
                "the JPEG segment at byte 2 says it is 65535 bytes long, "
                "which does not fit the 14 bytes of the file",
            ),
            (
                SOI + b"\xff\xe1\x00\x05ab",
                "the JPEG segment at byte 2 says it is 5 bytes long, "
                "which does not fit the 8 bytes of the file",
            ),
            (
                SOI + b"\xff\xe1\x00",
                "the JPEG ends inside the segment at byte 2",
            ),
            (SOI + b"\xff\xff\xff", "the JPEG ends inside a marker"),
            (
                SOI + JFIF + b"junk" + TABLES + SCAN + EOI,
                f"the JPEG has no marker at byte {2 + len(JFIF)}",
            ),
        ],
        ids=[
            "length of one",
            "length of zero",
            "segment longer than the file",
            "segment longer than the file by one byte",
            "half a length",
            "fill bytes to the end",
            "bytes where a marker belongs",
        ],
    )
    def test_a_structure_that_breaks_is_refused_with_its_place(
        self, data: bytes, message: str
    ) -> None:
        with pytest.raises(PictureError, match=f"^{re.escape(message)}$"):
            strip_metadata(data)

    @pytest.mark.parametrize("marker", range(0xC4, 0xD0))
    def test_a_segment_right_after_the_scan_is_checked_like_any_other(self, marker: int) -> None:
        broken = bytes([0xFF, marker]) + b"\x00\x20ab"
        data = jpeg(JFIF, tail=broken + EOI)
        at = len(SOI + JFIF + TABLES + SCAN)
        message = (
            f"the JPEG segment at byte {at} says it is 32 bytes long, "
            f"which does not fit the {len(data)} bytes of the file"
        )

        with pytest.raises(PictureError, match=f"^{re.escape(message)}$"):
            strip_metadata(data)

    def test_the_fault_is_a_value_error_so_a_command_ends_as_a_bad_call(self) -> None:
        assert issubclass(PictureError, ValueError)


class TestPngMetadata:
    @pytest.mark.parametrize("dropped", PNG_METADATA.values(), ids=PNG_METADATA)
    def test_a_chunk_that_only_describes_the_picture_is_dropped(self, dropped: bytes) -> None:
        assert strip_metadata(png(dropped)) == png()

    def test_all_of_it_together_leaves_the_bare_picture(self) -> None:
        assert strip_metadata(png(*PNG_METADATA.values())) == png()

    @pytest.mark.parametrize("kept", PNG_LOOK.values(), ids=PNG_LOOK)
    def test_a_chunk_that_changes_how_the_pixels_look_stays(self, kept: bytes) -> None:
        assert strip_metadata(png(kept)) == png(kept)

    def test_every_chunk_that_stays_is_copied_whole_with_its_checksum(self) -> None:
        data = png(
            PNG_METADATA["text"], PNG_LOOK["gamma"], PNG_METADATA["exif"], PNG_LOOK["pixel size"]
        )

        stripped = strip_metadata(data)

        assert stripped is not None
        assert [kind for kind, _ in png_chunks(stripped)] == [
            b"IHDR",
            b"gAMA",
            b"pHYs",
            b"IDAT",
            b"IEND",
        ]
        assert dict(png_chunks(stripped))[b"gAMA"] == PNG_LOOK["gamma"]

    def test_what_follows_the_end_chunk_goes(self) -> None:
        assert strip_metadata(png(tail=b"trailing bytes")) == png()

    def test_a_picture_without_any_metadata_comes_back_as_it_was(self) -> None:
        data = png(PNG_LOOK["gamma"])

        assert strip_metadata(data) == data

    @pytest.mark.parametrize("data", [png(), png(*PNG_METADATA.values())])
    def test_stripping_twice_changes_nothing_more(self, data: bytes) -> None:
        once = strip_metadata(data)

        assert once is not None
        assert strip_metadata(once) == once


class TestPngOrientation:
    @pytest.mark.parametrize("order", ["MM", "II"])
    @pytest.mark.parametrize("orientation", [2, 3, 4, 5, 6, 7, 8])
    def test_an_orientation_other_than_upright_stays_in_an_exif_chunk_of_its_own(
        self, order: str, orientation: int
    ) -> None:
        spec = ExifSpec(order=order, orientation=orientation, gps=(LATITUDE, LONGITUDE))

        stripped = strip_metadata(png(chunk(b"eXIf", spec.block())))

        assert stripped == png(chunk(b"eXIf", ExifSpec(orientation=orientation).block()))

    @pytest.mark.parametrize("orientation", [None, 0, 1, 9])
    def test_an_orientation_that_means_upright_or_nothing_leaves_no_chunk(
        self, orientation: int | None
    ) -> None:
        spec = ExifSpec(orientation=orientation, gps=(LATITUDE,))

        assert strip_metadata(png(chunk(b"eXIf", spec.block()))) == png()

    def test_the_new_chunk_goes_right_behind_the_header_before_the_chunks_that_stay(self) -> None:
        exif = chunk(b"eXIf", ExifSpec(orientation=6, gps=(LATITUDE,)).block())

        stripped = strip_metadata(png(PNG_LOOK["gamma"], exif))

        assert stripped == png(chunk(b"eXIf", ExifSpec(orientation=6).block()), PNG_LOOK["gamma"])

    def test_the_new_chunk_has_a_valid_checksum(self) -> None:
        stripped = strip_metadata(png(chunk(b"eXIf", ExifSpec(orientation=6).block())))

        assert stripped is not None
        whole = dict(png_chunks(stripped))[b"eXIf"]
        assert int.from_bytes(whole[-4:], "big") == zlib.crc32(whole[4:-4])

    def test_the_chunk_that_is_left_holds_no_position(self) -> None:
        spec = ExifSpec(orientation=6, gps=(LATITUDE, LONGITUDE))

        stripped = strip_metadata(png(chunk(b"eXIf", spec.block())))

        assert stripped is not None
        assert carries_position(stripped) is False


class TestPngThatCannotBeFollowed:
    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (
                PNG_SIGNATURE + IHDR + b"\x00\x00\xff\xffIDAT" + bytes(20),
                "the PNG chunk 'IDAT' at byte 33 says it holds 65535 bytes, "
                "which does not fit the 61 bytes of the file",
            ),
            (
                PNG_SIGNATURE + IHDR + chunk(b"IDAT", b"abcd")[:-1],
                "the PNG chunk 'IDAT' at byte 33 says it holds 4 bytes, "
                "which does not fit the 48 bytes of the file",
            ),
            (png()[: -len(chunk(b"IEND"))], "the PNG has no IEND chunk"),
            (png()[:-1], "the PNG has no IEND chunk"),
            (PNG_SIGNATURE, "the PNG has no IEND chunk"),
            (PNG_SIGNATURE + b"\x00\x00\x00", "the PNG has no IEND chunk"),
        ],
        ids=[
            "chunk longer than the file",
            "chunk longer than the file by one byte",
            "no end chunk",
            "end chunk missing its last byte",
            "signature only",
            "half a chunk header",
        ],
    )
    def test_a_structure_that_breaks_is_refused_with_its_place(
        self, data: bytes, message: str
    ) -> None:
        with pytest.raises(PictureError, match=f"^{re.escape(message)}$"):
            strip_metadata(data)


class TestWhatIsNotStripped:
    @pytest.mark.parametrize(
        "data",
        [
            b"",
            b"GIF89a\x01\x00",
            b"RIFF\x00\x00\x00\x00WEBPVP8 ",
            b"II*\x00\x08\x00\x00\x00",
            b"text",
        ],
        ids=["empty", "gif", "webp", "tiff", "text"],
    )
    def test_any_other_file_gives_none_so_the_caller_knows_it_was_not_looked_at(
        self, data: bytes
    ) -> None:
        assert strip_metadata(data) is None

    @pytest.mark.parametrize("data", [None, "text", bytearray(b"\xff\xd8\xff"), 5])
    def test_what_is_no_bytes_is_refused(self, data: object) -> None:
        with pytest.raises(ValueError, match=r"^data must be bytes, got "):
            strip_metadata(data)  # type: ignore[arg-type]


class TestLogging:
    def test_the_sizes_are_logged_and_nothing_of_the_content(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.media_exif")
        data = jpeg(JFIF, JPEG_METADATA["comment"])

        strip_metadata(data)

        (record,) = caplog.records
        assert record.getMessage() == (
            f"a jpeg of {len(data)} bytes is {len(jpeg(JFIF))} bytes without its metadata"
        )
        assert "SecretCam" not in caplog.text


def decoded(path: Path) -> bytes:
    """The pixels of a picture as ffmpeg decodes them."""
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    return subprocess.run(command, check=True, capture_output=True, timeout=60).stdout


@requires_ffmpeg
class TestRealPictures:
    @pytest.fixture
    def runner(self) -> SubprocessRunner:
        return SubprocessRunner()

    def test_a_real_jpeg_with_a_position_comes_out_without_it_and_with_the_same_pixels(
        self, tmp_path: Path, runner: SubprocessRunner
    ) -> None:
        original = media().jpeg.read_bytes()
        exif = exif_segment(ExifSpec(orientation=6, gps=(LATITUDE, LONGITUDE)).block())
        located = tmp_path / "located.jpg"
        located.write_bytes(original[:2] + exif + original[2:])
        stripped_file = tmp_path / "stripped.jpg"

        stripped = strip_metadata(located.read_bytes())
        assert stripped is not None
        stripped_file.write_bytes(stripped)

        assert carries_position(located.read_bytes()) is True
        assert carries_position(stripped) is False
        assert kind_of(inspect_file(stripped_file, runner)) == PICTURE
        assert decoded(stripped_file) == decoded(media().jpeg)
        assert stripped.endswith(original[original.index(b"\xff\xda") :])

    def test_a_real_png_with_a_position_and_a_prompt_comes_out_without_them(
        self, tmp_path: Path, runner: SubprocessRunner
    ) -> None:
        original = media().picture.read_bytes()
        header_end = len(PNG_SIGNATURE) + len(IHDR)
        extra = chunk(b"eXIf", ExifSpec(orientation=8, gps=(LATITUDE,)).block())
        extra += chunk(b"tEXt", b"prompt\x00a secret prompt")
        located = tmp_path / "located.png"
        located.write_bytes(original[:header_end] + extra + original[header_end:])
        stripped_file = tmp_path / "stripped.png"

        stripped = strip_metadata(located.read_bytes())
        assert stripped is not None
        stripped_file.write_bytes(stripped)

        assert carries_position(located.read_bytes()) is True
        assert carries_position(stripped) is False
        assert b"secret prompt" not in stripped
        assert kind_of(inspect_file(stripped_file, runner)) == PICTURE
        assert decoded(stripped_file) == decoded(media().picture)
