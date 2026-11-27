"""The medium a style line names, for a brief that predates `style_family`."""

from __future__ import annotations

import pytest
from dramakit.package_terms import StyleFamily
from dramakit.style_family import family_named_by


class TestFamilyNamedBy:
    @pytest.mark.parametrize(
        ("line", "family"),
        [
            ("Near-monochrome night photography.", StyleFamily.LIVE_ACTION),
            ("Watercolour washes on rough paper.", StyleFamily.PAINTERLY),
            ("Flat cel-shaded colour, hand-drawn lines.", StyleFamily.ANIMATION_2D),
            ("A soft computer-animated look.", StyleFamily.ANIMATION_3D),
            ("Stop-motion puppets in felt.", StyleFamily.STOP_MOTION),
        ],
    )
    def test_a_line_that_names_one_medium_gives_its_family(
        self, line: str, family: StyleFamily
    ) -> None:
        assert family_named_by(line) is family

    @pytest.mark.parametrize(
        "line",
        [None, "", "Soft dawn light, warm highlights.", "Photographed, with painted skies."],
    )
    def test_no_medium_or_several_give_none(self, line: str | None) -> None:
        assert family_named_by(line) is None
