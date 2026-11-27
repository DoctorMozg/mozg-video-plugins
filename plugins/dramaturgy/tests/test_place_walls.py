"""CHR-029: the doors, windows and stairs of a place spec and the wall each is set in; the audit of
one film found a double door standing in a wall stub in the middle of a room.
"""

from __future__ import annotations

import pytest
from dramakit.place_walls import FixedElement, fixed_elements, walls_sentence


class TestFixedElements:
    @pytest.mark.parametrize(
        ("spec", "expected"),
        [
            (
                "A tall cream double door in the left wall.",
                [FixedElement("door", "left wall")],
            ),
            (
                "Windows along the far wall, a door in the right wall.",
                [FixedElement("windows", "far wall"), FixedElement("door", "right wall")],
            ),
            (
                "A door and a window in the north wall.",
                [FixedElement("door", "north wall"), FixedElement("window", "north wall")],
            ),
            (
                "A staircase rises along the wall behind the bed.",
                [FixedElement("staircase", "wall behind the bed")],
            ),
            (
                "Tall windows, a cream door.",
                [FixedElement("windows", None), FixedElement("door", None)],
            ),
            (
                "A suite with a double door between the windows.",
                [FixedElement("door", None), FixedElement("windows", None)],
            ),
            ("A stone harbour with a wooden pier.", []),
        ],
    )
    def test_each_element_with_the_wall_its_sentence_names(
        self, spec: str, expected: list[FixedElement]
    ) -> None:
        assert fixed_elements(spec) == expected

    def test_a_wall_named_in_another_sentence_is_not_borrowed(self) -> None:
        spec = "The far wall is panelled. A door stands open."

        assert fixed_elements(spec) == [FixedElement("door", None)]

    def test_the_same_word_twice_in_one_sentence_counts_once(self) -> None:
        spec = "A door in the left wall, and the same door again."

        assert fixed_elements(spec) == [FixedElement("door", "left wall")]


class TestTheWallsSentence:
    def test_it_names_each_element_with_its_wall(self) -> None:
        spec = "A tall cream double door in the left wall, windows in the far wall."

        assert walls_sentence(spec) == (
            "Each door, window and stair is set in a wall and none stands free in the room: "
            "the door in the left wall, the windows in the far wall."
        )

    def test_elements_with_no_wall_get_the_rule_alone(self) -> None:
        assert walls_sentence("A cream door.") == (
            "Each door, window and stair is set in a wall and none stands free in the room."
        )

    def test_a_spec_with_none_of_them_says_nothing(self) -> None:
        assert walls_sentence("A stone harbour with a wooden pier.") is None

    def test_two_elements_in_one_wall_share_it(self) -> None:
        assert walls_sentence("A door and a window in the north wall.") == (
            "Each door, window and stair is set in a wall and none stands free in the room: "
            "the door and the window in the north wall."
        )
