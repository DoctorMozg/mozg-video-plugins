"""Finding text on a dark plate, so a render can be held against its design."""

from __future__ import annotations

import io
import logging
import math
import os
import re
import struct
import zlib
from collections.abc import Callable
from dataclasses import FrozenInstanceError, fields, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol

import numpy as np
import pytest
from dvrkit import ink
from dvrkit.geometry import Rect
from numpy.typing import NDArray
from PIL import Image

FRAME_W, FRAME_H = 160, 240
FRAME = (FRAME_W, FRAME_H)
Color = tuple[int, int, int]
WHITE: Color = (255, 255, 255)
TEXT_YELLOW: Color = (255, 211, 33)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def plate(*boxes: tuple[Rect, Color]) -> ink.Pixels:
    """A black frame with solid rectangles standing in for text."""
    pixels = np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint8)
    for box, color in boxes:
        pixels[int(box.y0) : int(box.y1), int(box.x0) : int(box.x1)] = color
    return pixels


def pixel(color: Color) -> ink.Pixels:
    return np.array([[color]], dtype=np.uint8)


def ink_rows(*spans: tuple[int, int], cols: tuple[int, int] = (10, 30)) -> ink.Mask:
    """A mask with ink in the given row spans (start, stop), all over the same columns."""
    mask = np.zeros((FRAME_H, FRAME_W), dtype=np.bool_)
    for start, stop in spans:
        mask[start:stop, cols[0] : cols[1]] = True
    return mask


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def header(width: int, height: int, depth: int = 8, color_type: int = 2) -> bytes:
    return chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color_type, 0, 0, 0))


def write_png16(path: Path, samples: NDArray[np.uint16]) -> Path:
    """A 16-bit RGB PNG, which Pillow cannot write itself."""
    height, width, _ = samples.shape
    scanlines = b"".join(b"\x00" + row.astype(">u2").tobytes() for row in samples)
    path.write_bytes(
        PNG_SIGNATURE
        + header(width, height, depth=16)
        + chunk(b"IDAT", zlib.compress(scanlines))
        + chunk(b"IEND", b"")
    )
    return path


def write_noise_png(path: Path) -> bytes:
    """A small valid PNG of seeded noise, so cutting or damaging it cannot go unnoticed."""
    noise = np.random.default_rng(7).integers(0, 256, (60, 80, 3), dtype=np.uint8)
    Image.fromarray(noise).save(path)
    return path.read_bytes()


def damaged(data: bytes) -> bytes:
    start = data.index(b"IDAT") + 8
    return (
        data[:start] + bytes(byte ^ 0xFF for byte in data[start : start + 40]) + data[start + 40 :]
    )


OPEN_FILES = Path("/proc/self/fd")


def is_held_open(path: Path) -> bool:
    """Whether this process has the file open; /proc makes that a Linux-only question."""
    for descriptor in OPEN_FILES.iterdir():
        try:
            if Path(os.readlink(descriptor)) == path.resolve():
                return True
        except OSError:
            continue
    return False


class StillWriter(Protocol):
    def __call__(self, image: Image.Image | ink.Pixels, name: str = ...) -> Path: ...


@pytest.fixture
def save(tmp_path: Path) -> StillWriter:
    def write(image: Image.Image | ink.Pixels, name: str = "still.png") -> Path:
        path = tmp_path / name
        (image if isinstance(image, Image.Image) else Image.fromarray(image)).save(path)
        return path

    return write


@pytest.fixture
def box_still(save: StillWriter) -> Path:
    return save(plate((Rect(10, 20, 50, 60), TEXT_YELLOW)))


class TestLoadRgb:
    def test_a_whole_frame_comes_back_as_the_rgb_pixels_it_was_saved_from(
        self, save: StillWriter
    ) -> None:
        pixels = plate((Rect(10, 20, 50, 60), TEXT_YELLOW), (Rect(70, 100, 90, 120), WHITE))
        loaded = ink.load_rgb(save(pixels), FRAME)
        assert loaded.dtype == np.uint8
        assert np.array_equal(loaded, pixels)

    def test_the_array_is_rows_by_columns_while_the_size_is_width_by_height(
        self, box_still: Path
    ) -> None:
        loaded = ink.load_rgb(box_still, FRAME)
        assert loaded.shape == (FRAME_H, FRAME_W, 3)
        assert tuple(loaded[30, 12]) == TEXT_YELLOW
        assert tuple(loaded[12, 30]) == (0, 0, 0)

    def test_the_size_is_the_callers_and_nothing_is_assumed_about_a_frame(
        self, save: StillWriter
    ) -> None:
        small = save(Image.new("RGB", (7, 5), (1, 2, 3)))
        assert ink.load_rgb(small, (7, 5)).shape == (5, 7, 3)

    def test_the_size_has_to_be_given(self, box_still: Path) -> None:
        with pytest.raises(TypeError):
            ink.load_rgb(box_still)  # type: ignore[call-arg]

    def test_the_pixels_of_a_second_load_are_the_same(self, box_still: Path) -> None:
        assert np.array_equal(ink.load_rgb(box_still, FRAME), ink.load_rgb(box_still, FRAME))

    @pytest.mark.parametrize("suffix", ["png", "tif", "bmp"])
    def test_lossless_formats_give_the_same_pixels(self, save: StillWriter, suffix: str) -> None:
        pixels = plate((Rect(10, 20, 50, 60), TEXT_YELLOW), (Rect(70, 100, 90, 120), (9, 8, 7)))
        assert np.array_equal(ink.load_rgb(save(pixels, f"still.{suffix}"), FRAME), pixels)

    def test_a_jpeg_is_read_with_its_compression_noise(self, tmp_path: Path) -> None:
        path = tmp_path / "still.jpg"
        Image.new("RGB", FRAME, (200, 100, 50)).save(path, quality=95)
        loaded = ink.load_rgb(path, FRAME)
        assert np.abs(loaded.astype(int) - (200, 100, 50)).max() <= 3

    @pytest.mark.parametrize(
        "name",
        [
            "frame 001.png",
            "кадр № 1.png",
            "still ü ñ 日本.png",
            "tab\there.png",
            "new\nline.png",
            " lead and trail .png",
            "..dots...png",
            "-dash.png",
        ],
    )
    def test_a_name_with_spaces_or_foreign_letters_is_a_name_like_any_other(
        self, save: StillWriter, name: str
    ) -> None:
        pixels = plate((Rect(10, 20, 50, 60), TEXT_YELLOW))
        assert np.array_equal(ink.load_rgb(save(pixels, name), FRAME), pixels)

    @pytest.mark.parametrize("name", ["ends with a space.png ", "ends with a newline.png\n"])
    def test_whitespace_at_the_very_end_of_a_name_belongs_to_the_name(
        self, tmp_path: Path, name: str
    ) -> None:
        path = tmp_path / name
        Image.new("RGB", FRAME, TEXT_YELLOW).save(path, format="PNG")
        assert ink.load_rgb(path, FRAME)[0, 0].tolist() == list(TEXT_YELLOW)


class TestLoadRgbPath:
    def test_a_path_given_as_text_is_a_path_too(self, box_still: Path) -> None:
        assert np.array_equal(ink.load_rgb(str(box_still), FRAME), ink.load_rgb(box_still, FRAME))

    def test_a_directory_entry_is_a_path_too(self, box_still: Path) -> None:
        with os.scandir(box_still.parent) as entries:
            entry = next(entries)
        assert ink.load_rgb(entry, FRAME).shape == (FRAME_H, FRAME_W, 3)

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(None, id="none"),
            pytest.param(5, id="a-number"),
            pytest.param(b"still.png", id="bytes"),
            pytest.param(["still.png"], id="a-list"),
            pytest.param(object(), id="an-object"),
        ],
    )
    def test_anything_that_is_not_a_path_is_refused_and_its_type_named(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=rf"path must be a str or a Path, got {type(value).__name__}$"
        ):
            ink.load_rgb(value, FRAME)  # type: ignore[arg-type]

    def test_a_file_object_is_not_a_path_even_when_it_holds_a_good_still(
        self, box_still: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"got BytesIO$"):
            ink.load_rgb(io.BytesIO(box_still.read_bytes()), FRAME)  # type: ignore[arg-type]

    def test_an_empty_path_is_an_unreadable_file_and_not_a_wrong_type(self) -> None:
        with pytest.raises(ValueError, match="cannot read the still"):
            ink.load_rgb("", FRAME)


# Each case is (mode, what the image is filled with, the RGB it must come back as).
MODE_CASES = [
    pytest.param("RGB", (12, 34, 56), (12, 34, 56), id="rgb"),
    pytest.param("RGBA", (12, 34, 56, 255), (12, 34, 56), id="rgba-opaque"),
    pytest.param("RGBA", (12, 34, 56, 128), (12, 34, 56), id="rgba-half-clear"),
    pytest.param("RGBA", (12, 34, 56, 0), (12, 34, 56), id="rgba-fully-clear"),
    pytest.param("LA", (77, 5), (77, 77, 77), id="gray-with-alpha"),
    pytest.param("L", 77, (77, 77, 77), id="gray"),
    pytest.param("L", 0, (0, 0, 0), id="gray-black"),
    pytest.param("L", 255, (255, 255, 255), id="gray-white"),
    pytest.param("1", 1, (255, 255, 255), id="bilevel-set"),
    pytest.param("1", 0, (0, 0, 0), id="bilevel-clear"),
    pytest.param("CMYK", (0, 0, 0, 0), (255, 255, 255), id="cmyk-no-ink-is-white"),
    pytest.param("CMYK", (0, 0, 0, 255), (0, 0, 0), id="cmyk-black-ink-is-black"),
    pytest.param("CMYK", (255, 0, 0, 0), (0, 255, 255), id="cmyk-cyan-ink-is-cyan"),
]


class TestLoadRgbModes:
    @pytest.mark.parametrize(("mode", "fill", "expected"), MODE_CASES)
    def test_every_mode_comes_back_as_8_bit_rgb(
        self, save: StillWriter, mode: str, fill: int | tuple[int, ...], expected: Color
    ) -> None:
        suffix = "tif" if mode == "CMYK" else "png"
        loaded = ink.load_rgb(save(Image.new(mode, FRAME, fill), f"still.{suffix}"), FRAME)
        assert loaded.shape == (FRAME_H, FRAME_W, 3)
        assert loaded.dtype == np.uint8
        assert {tuple(row) for row in loaded.reshape(-1, 3).tolist()} == {expected}

    def test_an_alpha_channel_is_dropped_and_not_composited_over_black(
        self, save: StillWriter
    ) -> None:
        image = Image.new("RGBA", FRAME, (255, 255, 255, 0))
        loaded = ink.load_rgb(save(image), FRAME)
        assert loaded.shape == (FRAME_H, FRAME_W, 3)
        assert tuple(loaded[0, 0]) == WHITE

    def test_a_palette_still_comes_back_as_the_colors_of_its_palette(
        self, save: StillWriter
    ) -> None:
        image = Image.new("P", FRAME, 1)
        image.putpalette([0, 0, 0, 200, 100, 50])
        assert tuple(ink.load_rgb(save(image), FRAME)[5, 5]) == (200, 100, 50)

    def test_a_palette_entry_marked_transparent_keeps_its_color(self, tmp_path: Path) -> None:
        image = Image.new("P", FRAME, 1)
        image.putpalette([0, 0, 0, 200, 100, 50])
        path = tmp_path / "transparent.png"
        image.save(path, transparency=1)
        assert tuple(ink.load_rgb(path, FRAME)[5, 5]) == (200, 100, 50)

    @pytest.mark.parametrize(
        ("samples", "expected"),
        [
            pytest.param((0x1234, 0x00FF, 0xFFFF), (0x12, 0, 255), id="high-byte-wins"),
            pytest.param((0, 0x7FFF, 0x8000), (0, 127, 128), id="halves"),
            pytest.param((255, 256, 257), (0, 1, 1), id="around-one-byte"),
        ],
    )
    def test_16_bit_rgb_is_cut_to_the_high_byte_of_every_channel(
        self, tmp_path: Path, samples: tuple[int, int, int], expected: Color
    ) -> None:
        wide = np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint16)
        wide[:] = samples
        loaded = ink.load_rgb(write_png16(tmp_path / "wide.png", wide), FRAME)
        assert {tuple(row) for row in loaded.reshape(-1, 3).tolist()} == {expected}

    @pytest.mark.parametrize(
        ("build", "suffix", "mode"),
        [
            pytest.param(
                lambda: Image.fromarray(np.full((FRAME_H, FRAME_W), 40000, dtype=np.uint16)),
                "png",
                "I;16",
                id="16-bit-gray-png",
            ),
            pytest.param(
                lambda: Image.fromarray(np.full((FRAME_H, FRAME_W), 40000, dtype=np.uint16)),
                "tif",
                "I;16",
                id="16-bit-gray-tiff",
            ),
            pytest.param(
                lambda: Image.frombytes("I;16B", FRAME, bytes(FRAME_W * FRAME_H * 2)),
                "tif",
                "I;16B",
                id="16-bit-gray-big-endian-tiff",
            ),
            pytest.param(lambda: Image.new("I", FRAME, 70000), "tif", "I", id="32-bit-integer"),
            pytest.param(lambda: Image.new("F", FRAME, 0.5), "tif", "F", id="float"),
        ],
    )
    def test_samples_wider_than_8_bits_are_refused_because_pillow_clips_them(
        self, save: StillWriter, build: Callable[[], Image.Image], suffix: str, mode: str
    ) -> None:
        path = save(build(), f"wide.{suffix}")
        shown = re.escape(str(path))
        with pytest.raises(ValueError, match=rf"{shown}.*holds {mode} samples.*wider than 8 bits"):
            ink.load_rgb(path, FRAME)

    def test_the_refusal_of_wide_samples_tells_what_to_export(self, save: StillWriter) -> None:
        path = save(Image.fromarray(np.zeros((FRAME_H, FRAME_W), dtype=np.uint16)))
        with pytest.raises(ValueError, match="export an 8-bit RGB still"):
            ink.load_rgb(path, FRAME)


def write_broken(kind: str, path: Path) -> None:
    """Writes a file at `path` that looks like a still and cannot be read as one."""
    if kind == "not-an-image":
        path.write_text("not a picture")
    elif kind == "empty":
        path.write_bytes(b"")
    elif kind == "signature-only":
        path.write_bytes(PNG_SIGNATURE)
    elif kind == "truncated":
        valid = write_noise_png(path)
        path.write_bytes(valid[: len(valid) // 2])
    elif kind == "damaged-data":
        path.write_bytes(damaged(write_noise_png(path)))
    elif kind == "no-image-data":
        path.write_bytes(PNG_SIGNATURE + header(4, 3) + chunk(b"IEND", b""))
    elif kind == "decompression-bomb":
        path.write_bytes(PNG_SIGNATURE + header(100_000, 100_000) + chunk(b"IEND", b""))
    else:
        raise AssertionError(f"unknown kind of broken still: {kind}")


BROKEN_KINDS = [
    "not-an-image",
    "empty",
    "signature-only",
    "truncated",
    "damaged-data",
    "no-image-data",
    "decompression-bomb",
]


class TestLoadRgbUnreadable:
    @pytest.mark.parametrize("kind", BROKEN_KINDS)
    def test_a_file_that_cannot_be_decoded_is_refused_with_its_path(
        self, tmp_path: Path, kind: str
    ) -> None:
        path = tmp_path / "broken.png"
        write_broken(kind, path)
        with pytest.raises(ValueError, match="cannot read the still") as raised:
            ink.load_rgb(path, FRAME)
        assert str(path) in str(raised.value)

    @pytest.mark.parametrize("kind", BROKEN_KINDS)
    def test_the_reason_the_library_gave_is_kept_as_the_cause(
        self, tmp_path: Path, kind: str
    ) -> None:
        path = tmp_path / "broken.png"
        write_broken(kind, path)
        with pytest.raises(ValueError, match="cannot read") as raised:
            ink.load_rgb(path, FRAME)
        assert raised.value.__cause__ is not None
        assert str(raised.value.__cause__) in str(raised.value)

    def test_a_missing_file_is_refused_with_its_path(self, tmp_path: Path) -> None:
        path = tmp_path / "nowhere.png"
        with pytest.raises(ValueError, match=r"cannot read the still .*nowhere\.png"):
            ink.load_rgb(path, FRAME)

    def test_a_folder_is_refused_with_its_path(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot read the still") as raised:
            ink.load_rgb(tmp_path, FRAME)
        assert str(tmp_path) in str(raised.value)

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads files whatever their mode")
    def test_a_file_that_may_not_be_read_is_refused_with_its_path(self, box_still: Path) -> None:
        box_still.chmod(0o000)
        with pytest.raises(ValueError, match="cannot read the still") as raised:
            ink.load_rgb(box_still, FRAME)
        assert str(box_still) in str(raised.value)

    def test_a_path_with_a_null_byte_is_refused_with_the_path(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot read the still") as raised:
            ink.load_rgb(tmp_path / "bad\0name.png", FRAME)
        assert "embedded null byte" in str(raised.value)

    @pytest.mark.skipif(not OPEN_FILES.is_dir(), reason="open files can only be listed via /proc")
    def test_a_file_that_fails_while_decoding_is_not_left_open(self, tmp_path: Path) -> None:
        path = tmp_path / "broken.png"
        write_broken("truncated", path)
        with pytest.raises(ValueError, match="cannot read") as raised:
            ink.load_rgb(path, FRAME)
        # `raised` keeps the failed call's frames alive, so only a close can have freed the file.
        assert not is_held_open(path), f"left open after: {raised.value}"


class TestLoadRgbSize:
    @pytest.mark.parametrize(
        ("wrong_w", "wrong_h"),
        [
            pytest.param(FRAME_W + 1, FRAME_H, id="one-too-wide"),
            pytest.param(FRAME_W - 1, FRAME_H, id="one-too-narrow"),
            pytest.param(FRAME_W, FRAME_H + 1, id="one-too-tall"),
            pytest.param(FRAME_W, FRAME_H - 1, id="one-too-short"),
            pytest.param(FRAME_H, FRAME_W, id="turned-on-its-side"),
            pytest.param(1, 1, id="a-single-pixel"),
            pytest.param(FRAME_W * 2, FRAME_H * 2, id="twice-the-size"),
        ],
    )
    def test_a_still_of_another_size_names_both_sizes(
        self, save: StillWriter, wrong_w: int, wrong_h: int
    ) -> None:
        path = save(Image.new("RGB", (wrong_w, wrong_h)))
        with pytest.raises(ValueError, match=rf"is {wrong_w}x{wrong_h}, not {FRAME_W}x{FRAME_H}$"):
            ink.load_rgb(path, FRAME)

    def test_the_message_starts_with_the_path_of_the_still(self, save: StillWriter) -> None:
        path = save(Image.new("RGB", (10, 10)))
        with pytest.raises(ValueError, match="not 160x240") as raised:
            ink.load_rgb(path, FRAME)
        assert str(raised.value).startswith(f"{path} is ")

    def test_a_frame_of_a_single_pixel_is_a_frame(self, save: StillWriter) -> None:
        loaded = ink.load_rgb(save(Image.new("RGB", (1, 1), (5, 6, 7))), (1, 1))
        assert loaded.tolist() == [[[5, 6, 7]]]

    def test_the_size_that_matches_is_accepted_whatever_its_aspect(self, save: StillWriter) -> None:
        wide = save(Image.new("RGB", (FRAME_H, FRAME_W)))
        assert ink.load_rgb(wide, (FRAME_H, FRAME_W)).shape == (FRAME_W, FRAME_H, 3)

    def test_a_wide_sample_is_refused_before_its_size_is_compared(self, save: StillWriter) -> None:
        path = save(Image.fromarray(np.zeros((5, 5), dtype=np.uint16)))
        with pytest.raises(ValueError, match="wider than 8 bits"):
            ink.load_rgb(path, FRAME)

    @pytest.mark.parametrize(
        "size",
        [
            pytest.param((0, FRAME_H), id="no-width"),
            pytest.param((FRAME_W, 0), id="no-height"),
            pytest.param((-FRAME_W, FRAME_H), id="negative-width"),
            pytest.param((FRAME_W, -FRAME_H), id="negative-height"),
            pytest.param((float(FRAME_W), FRAME_H), id="float-width"),
            pytest.param((FRAME_W, FRAME_H + 0.5), id="fractional-height"),
            pytest.param((math.nan, FRAME_H), id="nan"),
            pytest.param(("160", "240"), id="text"),
            pytest.param((FRAME_W,), id="one-number"),
            pytest.param((FRAME_W, FRAME_H, 3), id="three-numbers"),
            pytest.param((), id="nothing"),
            pytest.param(None, id="none"),
            pytest.param(FRAME_W, id="a-bare-number"),
            pytest.param("160x240", id="a-string"),
            pytest.param(True, id="a-flag"),
            pytest.param((True, True), id="two-flags"),
            pytest.param((FRAME_W, True), id="a-flag-for-the-height"),
        ],
    )
    def test_a_size_that_is_not_two_whole_positive_pixel_counts_is_refused(
        self, box_still: Path, size: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^size\b"):
            ink.load_rgb(box_still, size)  # type: ignore[arg-type]

    def test_a_bad_size_is_named_in_the_message(self, box_still: Path) -> None:
        with pytest.raises(ValueError, match=r"got \(0, 240\)"):
            ink.load_rgb(box_still, (0, FRAME_H))

    def test_a_text_size_is_quoted_so_it_is_not_taken_for_numbers(self, box_still: Path) -> None:
        with pytest.raises(ValueError, match=r"got '160x240'$"):
            ink.load_rgb(box_still, "160x240")  # type: ignore[arg-type]

    def test_a_bad_size_is_refused_before_the_file_is_touched(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="size must be"):
            ink.load_rgb(tmp_path / "nowhere.png", (0, 0))

    def test_sizes_that_are_numpy_integers_are_whole_numbers_too(self, box_still: Path) -> None:
        size = (np.int64(FRAME_W), np.int64(FRAME_H))
        assert ink.load_rgb(box_still, size).shape == (FRAME_H, FRAME_W, 3)  # type: ignore[arg-type]

    def test_a_size_given_as_a_list_is_taken_like_a_tuple(self, box_still: Path) -> None:
        size: tuple[int, int] = [FRAME_W, FRAME_H]  # type: ignore[assignment]
        assert ink.load_rgb(box_still, size).shape == (FRAME_H, FRAME_W, 3)


@pytest.fixture(params=["unreadable", "wide-samples", "another-size"])
def refused_still(request: pytest.FixtureRequest, tmp_path: Path, save: StillWriter) -> Path:
    """One still for each way `load_rgb` can refuse a file that exists."""
    if request.param == "unreadable":
        path = tmp_path / "broken.png"
        write_broken("not-an-image", path)
        return path
    if request.param == "wide-samples":
        return save(Image.fromarray(np.zeros((FRAME_H, FRAME_W), dtype=np.uint16)))
    return save(Image.new("RGB", (10, 10)))


class TestLoadRgbLogging:
    def test_the_mode_and_size_of_what_was_read_are_logged_for_debugging(
        self, box_still: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dvrkit.ink"):
            ink.load_rgb(box_still, FRAME)
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.DEBUG, f"read the still {box_still}: RGB, {FRAME_W}x{FRAME_H}")
        ]

    def test_a_refused_still_leaves_one_error_that_carries_the_reason(
        self, refused_still: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            caplog.at_level(logging.DEBUG, logger="dvrkit.ink"),
            pytest.raises(ValueError, match=re.escape(str(refused_still))) as raised,
        ):
            ink.load_rgb(refused_still, FRAME)
        assert [record.levelno for record in caplog.records] == [logging.ERROR]
        assert str(raised.value) in caplog.records[0].getMessage()

    @pytest.mark.parametrize(
        ("path", "size"),
        [
            pytest.param(None, FRAME, id="a-path-of-the-wrong-type"),
            pytest.param(Path("never-opened.png"), (0, 0), id="a-size-that-is-no-size"),
        ],
    )
    def test_a_bad_argument_is_a_mistake_of_the_caller_and_is_not_logged(
        self, path: object, size: tuple[int, int], caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            caplog.at_level(logging.DEBUG, logger="dvrkit.ink"),
            pytest.raises(ValueError, match="must be"),
        ):
            ink.load_rgb(path, size)  # type: ignore[arg-type]
        assert caplog.records == []


class TestRequireStill:
    @pytest.mark.parametrize(
        "shape", [(1, 1, 3), (5, 3, 3), (3, 5, 3), (FRAME_H, FRAME_W, 3)], ids=str
    )
    def test_a_non_empty_height_width_3_array_of_bytes_passes(self, shape: tuple[int, ...]) -> None:
        ink.require_still(np.zeros(shape, dtype=np.uint8))

    def test_a_strided_view_and_a_read_only_array_pass_too(self) -> None:
        pixels = np.zeros((10, 10, 3), dtype=np.uint8)
        pixels.setflags(write=False)
        ink.require_still(pixels[::2, ::3])

    @pytest.mark.parametrize(
        "shape",
        [
            pytest.param((10, 10), id="gray"),
            pytest.param((10, 10, 1), id="one-channel"),
            pytest.param((10, 10, 2), id="two-channels"),
            pytest.param((10, 10, 4), id="with-alpha"),
            pytest.param((3, 10, 10), id="channels-first"),
            pytest.param((2, 10, 10, 3), id="a-stack-of-pictures"),
            pytest.param((10, 10, 3, 2), id="an-extra-axis-behind-the-channels"),
            pytest.param((10,), id="a-row"),
            pytest.param((), id="a-scalar"),
            pytest.param((0, 10, 3), id="no-rows"),
            pytest.param((10, 0, 3), id="no-columns"),
            pytest.param((0, 0, 3), id="nothing-at-all"),
        ],
    )
    def test_anything_but_a_non_empty_height_width_3_array_is_refused(
        self, shape: tuple[int, ...]
    ) -> None:
        with pytest.raises(ValueError, match="a still is a uint8 array of height x width x 3"):
            ink.require_still(np.zeros(shape, dtype=np.uint8))

    @pytest.mark.parametrize(
        "dtype", [np.float64, np.float32, np.int64, np.int16, np.int8, np.uint16, np.bool_]
    )
    def test_values_that_are_not_bytes_are_refused_and_the_dtype_is_named(
        self, dtype: type
    ) -> None:
        with pytest.raises(ValueError, match=rf"got {np.dtype(dtype)} array of shape \(4, 4, 3\)"):
            ink.require_still(np.zeros((4, 4, 3), dtype=dtype))

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param([[[0, 0, 0]]], id="list"),
            pytest.param(((0, 0, 0),), id="tuple"),
            pytest.param(None, id="none"),
            pytest.param("pixels", id="text"),
            pytest.param(b"\x00\x00\x00", id="bytes"),
            pytest.param(Image.new("RGB", (2, 2)), id="pillow-image"),
        ],
    )
    def test_something_that_is_not_an_array_is_refused_and_its_type_named(
        self, value: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"got {type(value).__name__}$"):
            ink.require_still(value)  # type: ignore[arg-type]

    def test_the_shape_is_named_in_the_message(self) -> None:
        with pytest.raises(ValueError, match=r"got uint8 array of shape \(10, 10, 4\)$"):
            ink.require_still(np.zeros((10, 10, 4), dtype=np.uint8))


class TestBright:
    @pytest.mark.parametrize(
        "color", [WHITE, TEXT_YELLOW, (255, 0, 0), (0, 255, 0), (0, 0, 255), (201, 201, 201)]
    )
    def test_solid_white_and_yellow_and_other_light_colors_are_ink(self, color: Color) -> None:
        box = Rect(100, 100, 120, 130)
        assert ink.bright(plate((box, color))).sum() == 20 * 30

    @pytest.mark.parametrize("color", [(0, 0, 0), (60, 60, 60), (199, 199, 199), (200, 200, 200)])
    def test_the_dark_outline_and_the_antialiased_fringe_are_not_ink(self, color: Color) -> None:
        assert ink.bright(plate((Rect(100, 100, 120, 130), color))).sum() == 0

    @pytest.mark.parametrize("channel", [0, 1, 2], ids=["red", "green", "blue"])
    def test_a_channel_has_to_pass_200_and_any_one_channel_will_do(self, channel: int) -> None:
        at, over = [0, 0, 0], [0, 0, 0]
        at[channel], over[channel] = 200, 201
        assert not ink.bright(pixel((at[0], at[1], at[2]))).any()
        assert ink.bright(pixel((over[0], over[1], over[2]))).all()

    def test_the_brightest_channel_decides_and_not_their_mean(self) -> None:
        assert ink.bright(pixel((201, 0, 0))).all()
        assert not ink.bright(pixel((190, 190, 190))).any()

    def test_the_mask_is_a_boolean_picture_without_the_channels(self) -> None:
        mask = ink.bright(plate((Rect(10, 20, 50, 60), WHITE)))
        assert mask.dtype == np.bool_
        assert mask.shape == (FRAME_H, FRAME_W)

    def test_the_picture_itself_is_left_alone(self) -> None:
        pixels = plate((Rect(10, 20, 50, 60), WHITE))
        before = pixels.copy()
        ink.bright(pixels)
        assert np.array_equal(pixels, before)

    @pytest.mark.parametrize("shape", [(10, 10), (10, 10, 4)])
    def test_something_that_is_not_a_picture_is_refused(self, shape: tuple[int, ...]) -> None:
        with pytest.raises(ValueError, match="a still is a uint8 array"):
            ink.bright(np.zeros(shape, dtype=np.uint8))


def key_with(name: str, value: object) -> ink.ColorKey:
    """The text yellow's key with one threshold set to anything, to try what the key accepts."""
    return replace(ink.YELLOW, **{name: value})  # type: ignore[arg-type]


class TestColorKey:
    GOOD = ink.ColorKey(red_min=200, green_min=100, blue_max=120, red_over_blue=140)

    def test_the_thresholds_are_kept_under_their_names(self) -> None:
        key = ink.ColorKey(1, 2, 3, 4)
        assert (key.red_min, key.green_min, key.blue_max, key.red_over_blue) == (1, 2, 3, 4)

    def test_a_key_cannot_be_changed_once_made(self) -> None:
        with pytest.raises(FrozenInstanceError):
            self.GOOD.red_min = 0  # type: ignore[misc]

    def test_keys_with_the_same_thresholds_are_equal(self) -> None:
        assert ink.ColorKey(200, 100, 120, 140) == self.GOOD

    @pytest.mark.parametrize("name", [spec.name for spec in fields(ink.ColorKey)])
    @pytest.mark.parametrize("value", [-256, -1, 0, 255, 256, np.int64(7)])
    def test_every_threshold_takes_the_whole_numbers_that_can_matter_to_8_bit_channels(
        self, name: str, value: int
    ) -> None:
        assert getattr(key_with(name, value), name) == value

    @pytest.mark.parametrize("name", [spec.name for spec in fields(ink.ColorKey)])
    @pytest.mark.parametrize(
        "value",
        [-257, 257, 1000, 51200, 1.5, 200.0, "200", None, math.nan, math.inf, True, False],
    )
    def test_a_threshold_that_cannot_be_one_is_refused_with_its_name_and_value(
        self, name: str, value: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"color key {name} must be a whole number") as raised:
            key_with(name, value)
        assert repr(value) in str(raised.value)

    def test_the_message_names_the_limits(self) -> None:
        with pytest.raises(ValueError, match=r"from -256 to 256"):
            ink.ColorKey(300, 0, 0, 0)

    def test_a_key_with_a_bad_threshold_is_never_made(self) -> None:
        with pytest.raises(ValueError, match="red_over_blue"):
            ink.ColorKey(red_min=0, green_min=0, blue_max=0, red_over_blue=999)


# Wide apart on purpose, so that each of the four thresholds can be the one that decides.
KEY = ink.ColorKey(red_min=150, green_min=60, blue_max=100, red_over_blue=100)
INSIDE_KEY: Color = (255, 200, 20)


def passes(key: ink.ColorKey, color: Color) -> bool:
    return bool(ink.key_mask(pixel(color), key)[0, 0])


class TestKeyMask:
    def test_a_color_that_clears_all_four_thresholds_is_picked(self) -> None:
        assert passes(KEY, INSIDE_KEY)

    @pytest.mark.parametrize(
        ("color", "picked"),
        [
            pytest.param((150, 200, 0), False, id="red-at-its-minimum"),
            pytest.param((151, 200, 0), True, id="red-one-over"),
            pytest.param((255, 60, 20), False, id="green-at-its-minimum"),
            pytest.param((255, 61, 20), True, id="green-one-over"),
            pytest.param((255, 200, 100), False, id="blue-at-its-maximum"),
            pytest.param((255, 200, 99), True, id="blue-one-under"),
            pytest.param((199, 200, 99), False, id="red-over-blue-at-its-minimum"),
            pytest.param((200, 200, 99), True, id="red-over-blue-one-over"),
        ],
    )
    def test_every_comparison_is_strict_so_a_threshold_itself_is_out(
        self, color: Color, picked: bool
    ) -> None:
        assert passes(KEY, color) is picked

    @pytest.mark.parametrize(
        "color",
        [
            pytest.param((0, 200, 20), id="red-fails"),
            pytest.param((255, 0, 20), id="green-fails"),
            pytest.param((255, 200, 255), id="blue-fails"),
            pytest.param((255, 255, 255), id="white"),
            pytest.param((0, 0, 0), id="black"),
        ],
    )
    def test_failing_one_threshold_is_enough_to_be_left_out(self, color: Color) -> None:
        assert not passes(KEY, color)

    def test_a_key_that_asks_for_nothing_picks_every_pixel(self) -> None:
        anything = ink.ColorKey(red_min=-1, green_min=-1, blue_max=256, red_over_blue=-256)
        for color in [(0, 0, 0), (255, 255, 255), (0, 255, 0), (10, 0, 250)]:
            assert passes(anything, color)

    def test_a_key_that_cannot_be_met_picks_no_pixel(self) -> None:
        never = ink.ColorKey(red_min=255, green_min=0, blue_max=0, red_over_blue=0)
        for color in [(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)]:
            assert not passes(never, color)

    def test_red_below_blue_is_a_negative_difference_and_never_wraps_around(self) -> None:
        key = ink.ColorKey(red_min=5, green_min=-1, blue_max=256, red_over_blue=40)
        assert not passes(key, (10, 0, 200))

    def test_the_pixels_are_picked_one_by_one_across_the_picture(self) -> None:
        pixels = plate((Rect(10, 20, 50, 60), INSIDE_KEY), (Rect(70, 100, 90, 120), (0, 0, 255)))
        assert ink.bounds(ink.key_mask(pixels, KEY)) == Rect(10, 20, 50, 60)

    def test_the_mask_is_a_boolean_picture_without_the_channels(self) -> None:
        mask = ink.key_mask(plate((Rect(10, 20, 50, 60), INSIDE_KEY)), KEY)
        assert mask.dtype == np.bool_
        assert mask.shape == (FRAME_H, FRAME_W)

    def test_the_picture_itself_is_left_alone(self) -> None:
        pixels = plate((Rect(10, 20, 50, 60), INSIDE_KEY))
        before = pixels.copy()
        ink.key_mask(pixels, KEY)
        assert np.array_equal(pixels, before)

    def test_every_pixel_of_a_noisy_picture_is_judged_by_the_four_rules_alone(self) -> None:
        noise = np.random.default_rng(3).integers(0, 256, (30, 30, 3), dtype=np.uint8)
        expected = np.array(
            [
                [
                    r > KEY.red_min
                    and g > KEY.green_min
                    and b < KEY.blue_max
                    and int(r) - int(b) > KEY.red_over_blue
                    for r, g, b in row
                ]
                for row in noise.tolist()
            ]
        )
        assert np.array_equal(ink.key_mask(noise, KEY), expected)

    @pytest.mark.parametrize("shape", [(10, 10), (10, 10, 4), (0, 4, 3)])
    def test_something_that_is_not_a_picture_is_refused(self, shape: tuple[int, ...]) -> None:
        with pytest.raises(ValueError, match="a still is a uint8 array"):
            ink.key_mask(np.zeros(shape, dtype=np.uint8), KEY)

    def test_a_picture_of_floats_is_refused_rather_than_read_on_another_scale(self) -> None:
        with pytest.raises(ValueError, match="got float64 array"):
            ink.key_mask(np.ones((4, 4, 3)), KEY)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "key",
        [
            pytest.param(None, id="none"),
            pytest.param((200, 100, 120, 140), id="the-four-numbers-in-a-tuple"),
            pytest.param({"red_min": 200}, id="a-dict"),
            pytest.param(
                SimpleNamespace(red_min=1, green_min=1, blue_max=1, red_over_blue=1),
                id="a-look-alike-whose-thresholds-nobody-checked",
            ),
        ],
    )
    def test_anything_but_a_color_key_is_refused_and_its_type_named(self, key: object) -> None:
        with pytest.raises(ValueError, match=rf"key must be a ColorKey, got {type(key).__name__}$"):
            ink.key_mask(plate(), key)  # type: ignore[arg-type]


class TestYellow:
    BOX = Rect(100, 100, 120, 130)

    def test_the_thresholds_are_the_ones_measured_on_the_yellow_text_of_a_render(self) -> None:
        # The blue ceiling cannot be told apart by any pixel, so it is pinned by value.
        assert (
            ink.ColorKey(red_min=200, green_min=100, blue_max=120, red_over_blue=140) == ink.YELLOW
        )

    def test_the_yellow_of_the_text_is_yellow_and_white_is_not(self) -> None:
        pixels = plate((self.BOX, TEXT_YELLOW), (Rect(10, 100, 30, 130), WHITE))
        assert ink.bounds(ink.yellow(pixels)) == self.BOX

    @pytest.mark.parametrize(
        "color",
        [
            pytest.param((255, 0, 0), id="red"),
            pytest.param((0, 255, 0), id="green"),
            pytest.param((30, 60, 255), id="blue"),
            pytest.param((128, 128, 128), id="gray"),
            pytest.param((255, 255, 255), id="white"),
            pytest.param((0, 0, 0), id="black"),
            pytest.param((255, 90, 0), id="orange-red-with-too-little-green"),
            pytest.param((255, 255, 119), id="pale-yellow-barely-over-white"),
            pytest.param((0, 255, 255), id="cyan"),
            pytest.param((200, 211, 33), id="red-at-its-minimum"),
        ],
    )
    def test_other_colors_are_not_yellow(self, color: Color) -> None:
        assert ink.yellow(plate((self.BOX, color))).sum() == 0

    @pytest.mark.parametrize(
        "color",
        [
            pytest.param(TEXT_YELLOW, id="the-text"),
            pytest.param((204, 169, 26), id="edge-with-80-percent-coverage"),
            pytest.param((255, 255, 0), id="pure-yellow"),
            pytest.param((255, 230, 100), id="paler-yellow"),
            pytest.param((255, 140, 0), id="orange-since-green-has-no-ceiling"),
            pytest.param((201, 101, 0), id="just-over-red-and-green"),
        ],
    )
    def test_the_solid_yellow_and_its_strong_edges_are_yellow(self, color: Color) -> None:
        assert ink.yellow(plate((self.BOX, color))).sum() == 20 * 30

    def test_an_edge_with_weaker_coverage_has_lost_too_much_red_to_count(self) -> None:
        assert ink.yellow(plate((self.BOX, (199, 164, 25)))).sum() == 0

    @pytest.mark.parametrize(
        ("color", "picked"),
        [
            pytest.param((200, 211, 33), False, id="red-at-its-minimum"),
            pytest.param((201, 211, 33), True, id="red-one-over"),
            pytest.param((255, 100, 33), False, id="green-at-its-minimum"),
            pytest.param((255, 101, 33), True, id="green-one-over"),
            pytest.param((255, 211, 115), False, id="red-over-blue-at-its-minimum"),
            pytest.param((255, 211, 114), True, id="red-over-blue-one-over"),
            pytest.param(
                (255, 211, 119), False, id="blue-under-its-ceiling-is-cut-by-red-over-blue"
            ),
            pytest.param((255, 211, 120), False, id="blue-at-its-ceiling-is-cut-by-both"),
        ],
    )
    def test_each_threshold_of_the_yellow_has_its_edge_at_the_value_it_was_set_to(
        self, color: Color, picked: bool
    ) -> None:
        assert bool(ink.yellow(pixel(color))[0, 0]) is picked

    def test_yellow_is_the_color_key_of_the_text_yellow(self) -> None:
        noise = np.random.default_rng(5).integers(0, 256, (40, 40, 3), dtype=np.uint8)
        assert np.array_equal(ink.yellow(noise), ink.key_mask(noise, ink.YELLOW))

    @pytest.mark.parametrize("shape", [(10, 10), (10, 10, 4)])
    def test_something_that_is_not_a_picture_is_refused(self, shape: tuple[int, ...]) -> None:
        with pytest.raises(ValueError, match="a still is a uint8 array"):
            ink.yellow(np.zeros(shape, dtype=np.uint8))


class TestBounds:
    def test_the_box_is_exactly_the_set_pixels(self) -> None:
        box = Rect(100, 150, 140, 180)
        assert ink.bounds(ink.bright(plate((box, WHITE)))) == box

    def test_nothing_set_means_no_box(self) -> None:
        assert ink.bounds(ink.bright(plate())) is None

    def test_a_single_pixel_has_a_box_one_pixel_wide(self) -> None:
        pixels = plate()
        pixels[7, 11] = WHITE
        assert ink.bounds(ink.bright(pixels)) == Rect(11, 7, 12, 8)

    def test_the_origin_pixel_is_reachable(self) -> None:
        pixels = plate()
        pixels[0, 0] = WHITE
        assert ink.bounds(ink.bright(pixels)) == Rect(0, 0, 1, 1)

    def test_the_far_corner_of_the_frame_is_reachable(self) -> None:
        pixels = plate()
        pixels[FRAME_H - 1, FRAME_W - 1] = WHITE
        assert ink.bounds(ink.bright(pixels)) == Rect(FRAME_W - 1, FRAME_H - 1, FRAME_W, FRAME_H)

    def test_a_full_mask_has_the_whole_frame_as_its_box(self) -> None:
        full = np.ones((FRAME_H, FRAME_W), dtype=np.bool_)
        assert ink.bounds(full) == Rect(0, 0, FRAME_W, FRAME_H)

    def test_one_row_across_the_frame_is_a_box_one_pixel_high(self) -> None:
        row = np.zeros((FRAME_H, FRAME_W), dtype=np.bool_)
        row[100] = True
        assert ink.bounds(row) == Rect(0, 100, FRAME_W, 101)

    def test_one_column_down_the_frame_is_a_box_one_pixel_wide(self) -> None:
        column = np.zeros((FRAME_H, FRAME_W), dtype=np.bool_)
        column[:, 50] = True
        assert ink.bounds(column) == Rect(50, 0, 51, FRAME_H)

    def test_two_blobs_are_wrapped_in_one_box(self) -> None:
        pixels = plate((Rect(10, 20, 30, 40), WHITE), (Rect(100, 200, 120, 230), WHITE))
        assert ink.bounds(ink.bright(pixels)) == Rect(10, 20, 120, 230)

    def test_ink_on_all_four_edges_gives_the_whole_frame(self) -> None:
        mask = np.zeros((FRAME_H, FRAME_W), dtype=np.bool_)
        mask[0, 70] = mask[FRAME_H - 1, 80] = mask[100, 0] = mask[110, FRAME_W - 1] = True
        assert ink.bounds(mask) == Rect(0, 0, FRAME_W, FRAME_H)

    def test_x_comes_from_the_columns_and_y_from_the_rows(self) -> None:
        mask = np.zeros((FRAME_H, FRAME_W), dtype=np.bool_)
        mask[200, 5] = True
        assert ink.bounds(mask) == Rect(5, 200, 6, 201)

    def test_the_edges_are_floats(self) -> None:
        box = ink.bounds(ink.bright(plate((Rect(10, 20, 30, 40), WHITE))))
        assert box is not None
        assert all(isinstance(edge, float) for edge in (box.x0, box.y0, box.x1, box.y1))

    @pytest.mark.parametrize("dtype", [np.uint8, np.int64, np.float64])
    def test_any_nonzero_value_counts_as_set(self, dtype: type) -> None:
        mask: NDArray[np.generic] = np.zeros((FRAME_H, FRAME_W), dtype=dtype)
        mask[20:40, 10:30] = 1
        assert ink.bounds(mask) == Rect(10, 20, 30, 40)  # type: ignore[arg-type]

    @pytest.mark.parametrize("shape", [(0, 0), (0, 5), (5, 0)])
    def test_a_mask_without_pixels_has_no_box(self, shape: tuple[int, int]) -> None:
        assert ink.bounds(np.zeros(shape, dtype=np.bool_)) is None

    @pytest.mark.parametrize(
        "shape", [pytest.param((5,), id="a-row"), pytest.param((5, 5, 3), id="a-picture")]
    )
    def test_something_that_is_not_height_by_width_is_refused(self, shape: tuple[int, ...]) -> None:
        with pytest.raises(ValueError, match="a mask is a height x width array"):
            ink.bounds(np.ones(shape, dtype=np.bool_))

    @pytest.mark.parametrize("value", [[[True]], None, 1])
    def test_something_that_is_not_an_array_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match=rf"got {type(value).__name__}$"):
            ink.bounds(value)  # type: ignore[arg-type]

    def test_the_mask_is_left_alone(self) -> None:
        mask = ink.bright(plate((Rect(10, 20, 30, 40), WHITE)))
        before = mask.copy()
        ink.bounds(mask)
        assert np.array_equal(mask, before)


class TestLines:
    def test_two_lines_far_apart_are_two_boxes_top_to_bottom(self) -> None:
        upper, lower = Rect(10, 100, 90, 120), Rect(15, 150, 80, 170)
        found = ink.lines(ink.bright(plate((lower, WHITE), (upper, WHITE))))
        assert found == [upper, lower]

    def test_rows_closer_than_the_gap_belong_to_one_line(self) -> None:
        top, bottom = Rect(10, 50, 40, 54), Rect(30, 60, 70, 64)
        (one,) = ink.lines(ink.bright(plate((top, WHITE), (bottom, WHITE))))
        assert one == Rect(10, 50, 70, 64)

    def test_the_gap_is_adjustable(self) -> None:
        top, bottom = Rect(10, 50, 40, 54), Rect(30, 60, 70, 64)
        pair = ink.lines(ink.bright(plate((top, WHITE), (bottom, WHITE))), gap=5)
        assert pair == [top, bottom]

    def test_an_empty_frame_has_no_lines(self) -> None:
        assert ink.lines(ink.bright(plate())) == []

    def test_the_width_of_a_line_comes_from_its_own_rows_only(self) -> None:
        narrow, wide = Rect(40, 10, 60, 18), Rect(5, 100, 150, 108)
        found = ink.lines(ink.bright(plate((narrow, WHITE), (wide, WHITE))))
        assert [(line.x0, line.x1) for line in found] == [(40, 60), (5, 150)]

    def test_a_line_runs_from_its_leftmost_to_its_rightmost_ink_across_a_hole(self) -> None:
        mask = ink_rows((10, 20), cols=(5, 10)) | ink_rows((10, 20), cols=(100, 110))
        assert ink.lines(mask) == [Rect(5, 10, 110, 20)]

    def test_the_lines_come_top_to_bottom_whatever_the_order_they_were_drawn_in(self) -> None:
        spans = [(200, 210), (20, 30), (150, 160), (80, 90), (115, 125)]
        found = ink.lines(ink_rows(*spans))
        assert [line.y0 for line in found] == [20, 80, 115, 150, 200]
        assert [line.y1 for line in found] == [30, 90, 125, 160, 210]

    def test_a_single_pixel_is_a_line_one_pixel_high(self) -> None:
        mask = np.zeros((FRAME_H, FRAME_W), dtype=np.bool_)
        mask[50, 60] = True
        assert ink.lines(mask) == [Rect(60, 50, 61, 51)]

    def test_the_edges_are_floats(self) -> None:
        # numpy integers would compare equal to these yet fail a JSON dump, which floats survive.
        (line,) = ink.lines(ink_rows((10, 20)))
        assert all(isinstance(edge, float) for edge in (line.x0, line.y0, line.x1, line.y1))

    def test_a_full_mask_is_one_line_over_the_whole_frame(self) -> None:
        full = np.ones((FRAME_H, FRAME_W), dtype=np.bool_)
        assert ink.lines(full) == [Rect(0, 0, FRAME_W, FRAME_H)]

    def test_ink_in_the_last_column_is_reached(self) -> None:
        mask = ink_rows((10, 20), cols=(FRAME_W - 1, FRAME_W))
        assert ink.lines(mask) == [Rect(FRAME_W - 1, 10, FRAME_W, 20)]

    def test_lines_touching_the_top_and_bottom_of_the_frame_are_whole(self) -> None:
        found = ink.lines(ink_rows((0, 5), (FRAME_H - 5, FRAME_H)))
        assert found == [Rect(10, 0, 30, 5), Rect(10, FRAME_H - 5, 30, FRAME_H)]

    def test_a_line_one_row_high_at_the_very_top_is_found(self) -> None:
        assert ink.lines(ink_rows((0, 1))) == [Rect(10, 0, 30, 1)]

    def test_a_line_one_row_high_at_the_very_bottom_is_found(self) -> None:
        assert ink.lines(ink_rows((FRAME_H - 1, FRAME_H))) == [Rect(10, FRAME_H - 1, 30, FRAME_H)]

    def test_a_mask_without_rows_has_no_lines(self) -> None:
        assert ink.lines(np.zeros((0, 5), dtype=np.bool_)) == []

    def test_a_mask_without_columns_has_no_lines(self) -> None:
        assert ink.lines(np.zeros((5, 0), dtype=np.bool_)) == []

    @pytest.mark.parametrize("dtype", [np.uint8, np.int64, np.float64])
    def test_any_nonzero_value_counts_as_ink(self, dtype: type) -> None:
        mask: NDArray[np.generic] = ink_rows((10, 20), (100, 110)).astype(dtype)
        assert ink.lines(mask) == ink.lines(mask.astype(np.bool_))  # type: ignore[arg-type]

    def test_the_mask_is_left_alone(self) -> None:
        mask = ink_rows((10, 20), (100, 110))
        before = mask.copy()
        ink.lines(mask)
        assert np.array_equal(mask, before)


class TestLineGap:
    """A gap is the number of empty rows a line may hold: more than that and the line ends."""

    @pytest.mark.parametrize("gap", [0, 1, 2, 5, 20, 100])
    def test_two_bands_exactly_the_gap_apart_are_one_line(self, gap: int) -> None:
        mask = ink_rows((10, 20), (20 + gap, 30 + gap))
        assert ink.lines(mask, gap=gap) == [Rect(10, 10, 30, 30 + gap)]

    @pytest.mark.parametrize("gap", [0, 1, 2, 5, 20, 100])
    def test_one_empty_row_more_than_the_gap_splits_them(self, gap: int) -> None:
        mask = ink_rows((10, 20), (21 + gap, 31 + gap))
        assert ink.lines(mask, gap=gap) == [Rect(10, 10, 30, 20), Rect(10, 21 + gap, 30, 31 + gap)]

    def test_with_no_gap_given_20_empty_rows_still_hold_a_line_together(self) -> None:
        assert ink.lines(ink_rows((10, 20), (40, 50))) == [Rect(10, 10, 30, 50)]

    def test_with_no_gap_given_21_empty_rows_end_the_line(self) -> None:
        assert len(ink.lines(ink_rows((10, 20), (41, 51)))) == 2

    def test_the_default_gap_is_what_the_module_names(self) -> None:
        assert ink.LINE_GAP_PX == 20

    def test_with_no_gap_at_all_touching_rows_are_one_line_and_one_empty_row_splits(self) -> None:
        assert ink.lines(ink_rows((10, 20), (20, 30)), gap=0) == [Rect(10, 10, 30, 30)]
        assert ink.lines(ink_rows((10, 20), (21, 30)), gap=0) == [
            Rect(10, 10, 30, 20),
            Rect(10, 21, 30, 30),
        ]

    def test_with_no_gap_every_separate_row_of_ink_is_a_line_of_its_own(self) -> None:
        mask = ink_rows((10, 11), (12, 13), (14, 15))
        assert len(ink.lines(mask, gap=0)) == 3

    @pytest.mark.parametrize("gap", [FRAME_H, FRAME_H * 1000, 10**9, 2**70])
    def test_a_gap_larger_than_the_frame_joins_everything_into_one_line(self, gap: int) -> None:
        mask = ink_rows((0, 5), (100, 105), (FRAME_H - 5, FRAME_H))
        assert ink.lines(mask, gap=gap) == [Rect(10, 0, 30, FRAME_H)]

    def test_a_gap_of_the_frame_height_less_the_ink_still_joins_the_top_and_bottom_lines(
        self,
    ) -> None:
        mask = ink_rows((0, 1), (FRAME_H - 1, FRAME_H))
        empty_between = FRAME_H - 2
        assert len(ink.lines(mask, gap=empty_between)) == 1
        assert len(ink.lines(mask, gap=empty_between - 1)) == 2

    def test_a_numpy_integer_is_a_gap_too(self) -> None:
        mask = ink_rows((10, 20), (25, 35))
        numpy_gap: int = np.int64(4)  # type: ignore[assignment]
        assert ink.lines(mask, gap=numpy_gap) == ink.lines(mask, gap=4)
        assert len(ink.lines(mask, gap=numpy_gap)) == 2

    @pytest.mark.parametrize(
        "gap", [np.int8(127), np.uint8(255), np.int16(32767), np.int64(2**62)], ids=str
    )
    def test_a_numpy_gap_at_the_top_of_its_type_does_not_wrap_around(self, gap: int) -> None:
        mask = ink_rows((10, 20), (100, 110), (200, 210))
        assert ink.lines(mask, gap=gap) == [Rect(10, 10, 30, 210)]

    @pytest.mark.parametrize(
        "gap",
        [
            pytest.param(-1, id="negative"),
            pytest.param(-(10**9), id="very-negative"),
            pytest.param(2.5, id="fractional"),
            pytest.param(5.0, id="float"),
            pytest.param(math.nan, id="nan"),
            pytest.param(math.inf, id="infinite"),
            pytest.param("5", id="text"),
            pytest.param(None, id="none"),
            pytest.param(True, id="true-is-a-flag-and-not-a-row"),
            pytest.param(False, id="false-is-a-flag-and-not-no-rows"),
            pytest.param(np.True_, id="numpy-true"),
        ],
    )
    def test_a_gap_that_is_not_a_count_of_rows_is_refused(self, gap: object) -> None:
        with pytest.raises(ValueError, match="gap must be a whole number of rows") as raised:
            ink.lines(ink_rows((10, 20)), gap=gap)  # type: ignore[arg-type]
        assert repr(gap) in str(raised.value)

    def test_a_negative_gap_is_refused_even_when_there_is_nothing_to_split(self) -> None:
        with pytest.raises(ValueError, match="gap"):
            ink.lines(ink.bright(plate()), gap=-1)

    @pytest.mark.parametrize("shape", [(5,), (5, 5, 3)])
    def test_something_that_is_not_height_by_width_is_refused(self, shape: tuple[int, ...]) -> None:
        with pytest.raises(ValueError, match="a mask is a height x width array"):
            ink.lines(np.ones(shape, dtype=np.bool_))

    @pytest.mark.parametrize("value", [[[True]], None])
    def test_something_that_is_not_an_array_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match=rf"got {type(value).__name__}$"):
            ink.lines(value)  # type: ignore[arg-type]
