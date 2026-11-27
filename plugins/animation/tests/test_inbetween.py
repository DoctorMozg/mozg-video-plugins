"""In-betweens of two matched drawings: numbers and colours blended, spacing, and refusals."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from animkit import app
from animkit.errors import AnimError
from animkit.inbetween import Inbetweener, InbetweenRequest

UP = '<path d="M0,0 L10,-40" stroke="#000000" stroke-width="4"/><circle cx="10" cy="-40" r="6"/>'
DOWN = '<path d="M0,0 L50,0" stroke="#ff0080" stroke-width="4"/><circle cx="50" cy="0" r="6"/>'


def between(first: str = UP, last: str = DOWN, count: int = 1, spacing: str = "even") -> list[str]:
    return Inbetweener().drawings(InbetweenRequest(first, last, count, spacing))


class TestDrawings:
    def test_the_middle_drawing_blends_every_number_and_colour(self) -> None:
        assert between() == [
            '<path d="M0,0 L30,-20" stroke="#800040" stroke-width="4" />'
            '<circle cx="30" cy="-20" r="6" />'
        ]

    @pytest.mark.parametrize(
        ("spacing", "xs"),
        [("even", [20, 30, 40]), ("first", [12.5, 20, 32.5]), ("last", [27.5, 40, 47.5])],
    )
    def test_the_spacing_bunches_drawings_toward_a_key(self, spacing: str, xs: list[float]) -> None:
        circles = [d.split("<circle ")[1] for d in between(count=3, spacing=spacing)]
        assert [float(c.split('cx="')[1].split('"')[0]) for c in circles] == xs

    def test_eased_spacing_is_symmetric_about_the_middle(self) -> None:
        drawn = between(count=3, spacing="ease")
        xs = [float(d.split('cx="')[1].split('"')[0]) for d in drawn]
        assert xs[1] == 30
        assert xs[0] - 10 == pytest.approx(50 - xs[2])

    @pytest.mark.parametrize(
        ("last", "message"),
        [
            (
                '<path d="M0,0 L50,0" stroke="#ff0080" stroke-width="4"/>',
                "has 2 elements here, the last 1",
            ),
            (
                DOWN.replace("L50,0", "C1,2 3,4 50,0"),
                r"path\[0\] @d: the drawings differ in more than numbers",
            ),
            (DOWN.replace("<circle", "<rect"), "differ in element or attribute names"),
            ("<path", "the last drawing is not well-formed SVG"),
        ],
        ids=["count", "commands", "tag", "broken"],
    )
    def test_unmatched_drawings_are_refused_where_they_part(self, last: str, message: str) -> None:
        with pytest.raises(AnimError, match=message):
            between(last=last)

    def test_the_count_and_spacing_are_checked(self) -> None:
        with pytest.raises(AnimError, match="count must be 1 to 24"):
            between(count=0)
        with pytest.raises(AnimError, match="spacing must be one of even, ease"):
            between(spacing="jerky")


class TestCommand:
    @pytest.fixture
    def arm(self, pendulum: dict[str, Any], tmp_path: Path) -> Path:
        pendulum["parts"].append({"id": "arm2", "swaps": {"up": UP, "down": DOWN}})
        path = tmp_path / "arm.json"
        path.write_text(json.dumps(pendulum))
        return path

    def test_the_new_drawings_are_printed_with_their_names(self, arm: Path) -> None:
        out = io.StringIO()
        argv = [
            "inbetween",
            str(arm),
            "--part",
            "arm2",
            "--from",
            "up",
            "--to",
            "down",
            "--count",
            "2",
        ]
        assert app.main(argv, out, io.StringIO()) == app.EXIT_OK
        assert list(json.loads(out.getvalue())) == ["up_down_1", "up_down_2"]

    def test_a_missing_drawing_is_one_message(self, arm: Path) -> None:
        err = io.StringIO()
        argv = ["inbetween", str(arm), "--part", "arm2", "--from", "up", "--to", "side"]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert err.getvalue() == "animkit: part arm2 has no drawing side\n"
