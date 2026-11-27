from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from ffkit.cube import cube_text, write_cube
from ffkit.errors import FfkitError
from ffkit.looks import LOOKS, LookSpec, get_look

GRID = (0.0, 0.25, 0.5, 0.75, 1.0)


def parse(text: str) -> tuple[list[str], list[tuple[float, ...]]]:
    header = [line for line in text.splitlines() if line and not line[0].isdigit()]
    rows = [tuple(map(float, line.split())) for line in text.splitlines() if line[0].isdigit()]
    return header, rows


class TestCube:
    def test_the_header_names_the_size_and_the_domain(self) -> None:
        header, rows = parse(cube_text("t", lambda c: c, 5))
        assert header == [
            'TITLE "t"',
            "LUT_3D_SIZE 5",
            "DOMAIN_MIN 0.0 0.0 0.0",
            "DOMAIN_MAX 1.0 1.0 1.0",
        ]
        assert len(rows) == 125

    def test_red_changes_fastest_then_green_then_blue(self) -> None:
        _, rows = parse(cube_text("t", lambda c: c, 3))
        assert rows[1] == (0.5, 0.0, 0.0)
        assert rows[3] == (0.0, 0.5, 0.0)
        assert rows[9] == (0.0, 0.0, 0.5)
        assert rows[-1] == (1.0, 1.0, 1.0)

    def test_values_are_clamped_into_the_domain(self) -> None:
        _, rows = parse(cube_text("t", lambda c: (c[0] * 2, c[1] - 1, c[2]), 2))
        assert all(0.0 <= v <= 1.0 for row in rows for v in row)

    def test_a_file_that_exists_is_never_overwritten(self, tmp_path: Path) -> None:
        path = tmp_path / "a.cube"
        write_cube(path, "first")
        with pytest.raises(FfkitError, match="never overwritten"):
            write_cube(path, "second")
        assert path.read_text() == "first"


class TestLooks:
    def test_the_default_spec_is_the_identity(self) -> None:
        identity = LookSpec("id", "nothing")
        for r, g, b in itertools.product(GRID, repeat=3):
            rgb = (r, g, b)
            assert identity.apply(rgb) == pytest.approx(rgb)

    def test_the_library_holds_the_six_looks(self) -> None:
        assert set(LOOKS) == {
            "neutral-cinematic",
            "teal-orange",
            "bleach-bypass",
            "three-strip-1950s",
            "kodachrome",
            "noir",
        }

    @pytest.mark.parametrize("name", list(LOOKS))
    def test_each_look_changes_the_picture_and_stays_in_range(self, name: str) -> None:
        look = get_look(name)
        probe = (0.6, 0.4, 0.3)
        assert look.apply(probe) != pytest.approx(probe, abs=0.01)
        _, rows = parse(look.cube(9))
        assert len(rows) == 729
        assert all(0.0 <= v <= 1.0 for row in rows for v in row)

    def test_noir_has_no_colour_and_teal_orange_pushes_shadows_to_blue(self) -> None:
        red, green, blue = get_look("noir").apply((0.9, 0.3, 0.1))
        assert red == green == blue
        r, _, b = get_look("teal-orange").apply((0.1, 0.1, 0.1))
        assert b > r

    def test_an_unknown_look_names_the_ones_there_are(self) -> None:
        with pytest.raises(FfkitError, match="noir"):
            get_look("sepia")
