"""The shots as the plan checks read them: with comparable camera words."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.package import Package
from dramakit.plan_shots import movement_of, size_of

MakePackage = Callable[..., Package]


class TestSizeOf:
    @pytest.mark.parametrize(
        ("edits", "size"),
        [
            ({}, "wide"),
            ({"shots[0].camera.size": " Close-Up "}, "close-up"),
            ({"shots[0].camera.size": None}, None),
            ({"shots[0].camera.size": "  "}, None),
            ({"shots[0].camera": None}, None),
        ],
    )
    def test_the_size_of_a_shot_is_read_in_lower_case_or_not_at_all(
        self, make_package: MakePackage, edits: dict[str, object], size: str | None
    ) -> None:
        shot = make_package(edits).shots[0]

        assert size_of(shot) == size


class TestMovementOf:
    @pytest.mark.parametrize(
        ("edits", "movement"),
        [
            ({}, "push in"),
            ({"shots[0].camera.movement": " STATIC "}, "static"),
            ({"shots[0].camera.movement": None}, None),
            ({"shots[0].camera.movement": "  "}, None),
            ({"shots[0].camera": None}, None),
        ],
    )
    def test_the_movement_of_a_shot_is_read_in_lower_case_or_not_at_all(
        self, make_package: MakePackage, edits: dict[str, object], movement: str | None
    ) -> None:
        shot = make_package(edits).shots[0]

        assert movement_of(shot) == movement

    def test_the_movement_is_not_the_size(self, make_package: MakePackage) -> None:
        shot = make_package().shots[0]

        assert (size_of(shot), movement_of(shot)) == ("wide", "push in")
