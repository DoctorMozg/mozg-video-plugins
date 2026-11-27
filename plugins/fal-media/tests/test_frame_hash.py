"""The difference hash: the cells it compares, the bits it gives, and how far two hashes are."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from falkit.frame_hash import HASH_BITS, dhash, distance, mean_picture, shrunk

WIDTH, HEIGHT = 18, 8


def picture(shade: Callable[[int, int], int]) -> bytes:
    return bytes(shade(x, y) for y in range(HEIGHT) for x in range(WIDTH))


DARKER_TO_THE_RIGHT = picture(lambda x, y: 250 - 10 * x)
BRIGHTER_TO_THE_RIGHT = picture(lambda x, y: 10 * x)


class TestTheHash:
    def test_each_cell_is_the_mean_of_the_pixels_it_covers(self) -> None:
        rows = shrunk(DARKER_TO_THE_RIGHT, WIDTH, HEIGHT)

        assert len(rows) == 8
        assert rows[0] == [245.0 - 20 * column for column in range(9)]

    def test_a_cell_brighter_than_its_right_neighbour_is_a_one(self) -> None:
        assert dhash(DARKER_TO_THE_RIGHT, WIDTH, HEIGHT) == "f" * 16
        assert dhash(BRIGHTER_TO_THE_RIGHT, WIDTH, HEIGHT) == "0" * 16

    def test_a_flat_picture_has_no_bit_set(self) -> None:
        assert dhash(picture(lambda x, y: 128), WIDTH, HEIGHT) == "0" * 16

    def test_the_first_row_gives_the_highest_bits(self) -> None:
        top_only = picture(lambda x, y: 250 - 10 * x if y == 0 else 0)

        assert dhash(top_only, WIDTH, HEIGHT) == "ff" + "0" * 14

    @pytest.mark.parametrize(
        ("pixels", "width", "height", "message"),
        [
            (b"\x00" * 64, 8, 8, "width must be a whole number, 9 or more"),
            (b"\x00" * 63, 9, 7, "height must be a whole number, 8 or more"),
            (b"\x00" * 10, 9, 8, "has 72 bytes, not 10"),
        ],
    )
    def test_a_picture_too_small_or_of_the_wrong_size_is_refused(
        self, pixels: bytes, width: int, height: int, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            dhash(pixels, width, height)


class TestTheDistance:
    def test_one_picture_is_0_and_opposite_ones_are_every_bit(self) -> None:
        first = dhash(DARKER_TO_THE_RIGHT, WIDTH, HEIGHT)

        assert distance(first, first) == 0
        assert distance(first, dhash(BRIGHTER_TO_THE_RIGHT, WIDTH, HEIGHT)) == HASH_BITS

    @pytest.mark.parametrize("other", ["f" * 15, "0x" + "f" * 14, "F" * 16, "g" * 16])
    def test_anything_but_16_lowercase_hex_digits_is_refused(self, other: str) -> None:
        with pytest.raises(ValueError, match="two hashes of 16 hex digits"):
            distance("0" * 16, other)


class TestTheMeanPicture:
    def test_each_pixel_is_the_rounded_mean(self) -> None:
        assert mean_picture([bytes([0, 10, 255]), bytes([1, 20, 255])]) == bytes([0, 15, 255])

    @pytest.mark.parametrize("pictures", [[], [b"\x00", b"\x00\x00"]], ids=["none", "two sizes"])
    def test_no_picture_or_two_sizes_are_refused(self, pictures: list[bytes]) -> None:
        with pytest.raises(ValueError, match="all of one size"):
            mean_picture(pictures)
