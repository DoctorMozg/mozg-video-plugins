"""A display-referred cube: the look applied to Rec.709 pictures of an unmanaged project, where an
Intermediate cube would read the picture's codes as Intermediate ones."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from dvrkit.make_look import DISPLAY_GAMMA, Grid, Look, LookCube
from dvrkit.make_look_cli import main

# A series look as a pilot grades it: a firm S-curve, a little extra colour and warm highlights.
SERIES_LOOK = Look(contrast=1.25, shadow_extra=0.15, saturation=1.1, warmth=0.04)
MID_GREY_CODE = 0.18 ** (1 / 2.4)
GREYS = np.linspace(0.0, 1.0, 21)[:, None] * np.ones(3)


def display(look: Look = SERIES_LOOK) -> LookCube:
    return LookCube(look, 5, display=True)


def grey_axis(cube: LookCube, rgb: Grid = GREYS) -> Grid:
    out: Grid = cube.apply_display(rgb) if cube.display else cube.apply(rgb)
    return out[:, 0]


class TestDisplayCube:
    def test_the_gamma_is_the_one_resolve_names_for_rec709(self) -> None:
        assert DISPLAY_GAMMA == 2.4

    def test_a_neutral_look_leaves_every_picture_as_it_is(self) -> None:
        lattice = display(Look()).lattice()
        axis = np.linspace(0.0, 1.0, 5)
        blue, green, red = np.meshgrid(axis, axis, axis, indexing="ij")
        expected = np.stack([red, green, blue], axis=-1).reshape(-1, 3)
        assert np.allclose(lattice, expected, atol=1e-9)

    @pytest.mark.parametrize("contrast", [0.6, 1.25, 2.0])
    def test_mid_grey_of_the_display_stays_where_it_is(self, contrast: float) -> None:
        cube = display(Look(contrast=contrast))
        # The pivot is Intermediate's mid grey to five digits, so the display lands within 1e-3.
        assert grey_axis(cube, np.full((1, 3), MID_GREY_CODE))[0] == pytest.approx(
            MID_GREY_CODE, abs=1e-3
        )

    def test_a_firm_look_spreads_the_tones_of_the_picture_apart(self) -> None:
        out = grey_axis(display())
        dark, light = out[6], out[14]  # codes 0.3 and 0.7
        assert light - dark > 0.4 + 0.05

    def test_it_is_not_the_intermediate_cube_read_as_display_codes(self) -> None:
        shown = grey_axis(display())
        misread = grey_axis(LookCube(SERIES_LOOK, 5))
        assert np.abs(shown - misread).max() > 0.03

    def test_black_and_white_stay_inside_the_cube(self) -> None:
        out = display().apply_display(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))
        assert out.min() >= 0.0
        assert out.max() <= 1.0
        assert out[0].tolist() == [0.0, 0.0, 0.0]

    def test_a_grey_ramp_stays_in_order(self) -> None:
        assert np.all(np.diff(grey_axis(display())) >= 0)

    def test_the_warmth_of_a_look_warms_the_picture(self) -> None:
        red, _, blue = display().apply_display(np.full((1, 3), 0.5))[0]
        assert red > blue

    @pytest.mark.parametrize("bad", [-0.1, 1.5])
    def test_a_code_outside_the_display_range_is_refused(self, bad: float) -> None:
        with pytest.raises(ValueError, match=r"display codes must lie within 0\.\.1"):
            display().apply_display(np.full((1, 3), bad))

    def test_the_file_has_the_same_layout_as_an_intermediate_cube(self) -> None:
        shown, plain = display().render("look"), LookCube(SERIES_LOOK, 5).render("look")
        assert shown.splitlines()[:4] == plain.splitlines()[:4]
        assert len(shown.splitlines()) == len(plain.splitlines())
        assert shown != plain


class TestCommand:
    def test_display_writes_the_display_cube(self, tmp_path: Path) -> None:
        target = tmp_path / "look.cube"
        assert main([str(target), "--size", "5", "--contrast", "1.25", "--display"]) == 0
        expected = LookCube(Look(contrast=1.25), 5, display=True).render("look")
        assert target.read_text(encoding="ascii") == expected

    def test_without_it_the_cube_stays_an_intermediate_one(self, tmp_path: Path) -> None:
        target = tmp_path / "look.cube"
        assert main([str(target), "--size", "5", "--contrast", "1.25"]) == 0
        assert target.read_text(encoding="ascii") == LookCube(Look(contrast=1.25), 5).render("look")
