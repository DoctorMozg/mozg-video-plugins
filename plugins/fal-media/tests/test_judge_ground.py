"""The plain ground of a plate, found from the border inward."""

from __future__ import annotations

import pytest
from falkit.judge_ground import HEIGHT, WIDTH, find_ground

GREY = (128, 128, 128)
ORANGE = (220, 120, 40)


def picture(
    ground: tuple[int, int, int] = GREY,
    subject: tuple[int, int, int] = ORANGE,
    box: tuple[int, int, int, int] = (72, 36, 120, 72),
    fade: float = 0.0,
) -> bytes:
    """A ground that gains `fade` grey levels from the top to the bottom row, a box on it."""
    left, top, right, bottom = box
    rows = bytearray()
    for y in range(HEIGHT):
        shade = round(fade * y / HEIGHT)
        base = tuple(each + shade for each in ground)
        for x in range(WIDTH):
            inside = left <= x < right and top <= y < bottom
            rows += bytes(subject if inside else base)
    return bytes(rows)


def ground_at(found_mask: bytes, x: int, y: int) -> bool:
    return found_mask[y * WIDTH + x] == 255


class TestFindGround:
    def test_the_box_on_a_plain_ground_is_the_subject(self) -> None:
        found = find_ground(picture())

        assert found is not None
        assert ground_at(found.mask, 5, 5)
        assert not ground_at(found.mask, 90, 50)
        assert found.share == pytest.approx(1 - 48 * 36 / (WIDTH * HEIGHT), abs=0.001)

    def test_a_ground_that_fades_from_dark_to_light_is_one_ground(self) -> None:
        found = find_ground(picture(fade=40))

        assert found is not None
        assert ground_at(found.mask, 5, 5)
        assert ground_at(found.mask, 5, HEIGHT - 5)
        assert not ground_at(found.mask, 90, 50)

    def test_a_grey_subject_is_still_a_subject(self) -> None:
        found = find_ground(picture(subject=(60, 60, 60)))

        assert found is not None
        assert not ground_at(found.mask, 90, 50)

    def test_a_subject_that_touches_the_edge_does_not_become_ground(self) -> None:
        found = find_ground(picture(box=(150, 30, WIDTH, 80)))

        assert found is not None
        assert not ground_at(found.mask, WIDTH - 1, 50)
        assert ground_at(found.mask, 5, 5)

    def test_a_picture_that_is_all_subject_has_no_ground(self) -> None:
        assert find_ground(picture(box=(0, 0, WIDTH, HEIGHT))) is None

    def test_a_picture_with_nothing_on_its_ground_has_no_subject(self) -> None:
        assert find_ground(picture(box=(0, 0, 0, 0))) is None

    def test_a_ground_under_three_tenths_of_the_picture_is_no_plain_ground(self) -> None:
        assert find_ground(picture(box=(8, 8, 184, 100))) is None

    def test_a_picture_of_the_wrong_size_is_refused(self) -> None:
        with pytest.raises(ValueError, match="bytes"):
            find_ground(b"\x00" * 30)
