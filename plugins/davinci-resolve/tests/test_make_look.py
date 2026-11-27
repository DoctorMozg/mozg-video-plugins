"""make_look: the Intermediate curve, what each look value does to a colour, and the .cube file."""

from __future__ import annotations

import itertools
import logging
import math
import os
import re
import warnings
from collections.abc import Callable, Iterator
from dataclasses import FrozenInstanceError, asdict, fields, replace
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from dvrkit.make_look import (
    DEFAULT_SIZE,
    LOOK_RANGES,
    MAX_SIZE,
    MID_GREY,
    MIN_SIZE,
    Grid,
    Look,
    LookCube,
    di_to_linear,
    linear_to_di,
)
from numpy.typing import ArrayLike

LOGGER = "dvrkit.make_look"
NO_BREAK_SPACE = chr(0xA0)
ZERO_WIDTH_SPACE = chr(0x200B)
FULL_WIDTH_QUOTE = chr(0xFF02)

# Numbers the library is checked against are written out here, not imported, so a changed
# constant in the library cannot move the expectation along with it.
PIVOT = 0.336
FADE_START, FADE_END = 0.17, 0.30
CURVE_STOP = 0.07329248
LUMA = np.array([0.2627, 0.6780, 0.0593])

# The neutral look strays 2.2e-16 from an identity LUT on lattices of 2 to 65 points: that is the
# rounding of the linear round trip. Between the curve's two cut constants it strays 3.4e-10.
IDENTITY_TOLERANCE = 1e-9
FLOAT_NOISE = 1e-12
# A cube file keeps six decimals, so a value read back is off by half of the last one.
FILE_PRECISION = 5e-7 + FLOAT_NOISE

NEUTRAL = Look()
ROLL = {"shoulder_knee": 3.0, "shoulder_ceiling": 9.0, "shoulder_hold": 0.8}
# The biggest code apply() takes. Past about 37 the strongest look overflows into NaN.
LARGEST_CODE = 16.0
REFUSED_CODE = (
    "rgb codes must lie within -16..16, the largest has magnitude {}: "
    "Intermediate codes run from 0 to 1, not 0 to 255"
)
# Every range at its end, to see that nothing overflows at the largest codes.
STRONGEST = {
    "warm": Look(
        contrast=2.0,
        shadow_extra=0.6,
        saturation=1.5,
        warmth=0.2,
        shadow_desat=1.0,
        shadow_cool=0.05,
        shoulder_knee=0.2,
        shoulder_ceiling=0.5,
        shoulder_hold=1.0,
    ),
    "cool": Look(
        contrast=2.0,
        shadow_extra=0.6,
        saturation=1.5,
        warmth=-0.2,
        shadow_desat=1.0,
        shadow_cool=0.05,
        shoulder_knee=50.0,
        shoulder_ceiling=100.0,
        shoulder_hold=1.0,
    ),
    "flat": Look(contrast=0.5, saturation=0.0, warmth=0.2, shoulder_knee=0.2, shoulder_ceiling=0.5),
}
# Complete grades, so that what must hold for every grade is checked on realistic settings.
GRADES = {
    "warm": Look(contrast=1.16, shadow_extra=0.12, saturation=0.88, warmth=0.035),
    "clean": Look(
        contrast=1.15,
        shadow_extra=0.06,
        saturation=0.92,
        warmth=-0.015,
        shadow_desat=0.6,
        shadow_cool=0.008,
        **ROLL,
    ),
    "punchy": Look(
        contrast=1.25,
        shadow_extra=0.10,
        saturation=0.85,
        warmth=-0.015,
        shadow_desat=0.7,
        shadow_cool=0.010,
        **ROLL,
    ),
    "full hold": Look(
        contrast=1.3, shadow_extra=0.2, shoulder_knee=3.0, shoulder_ceiling=9.0, shoulder_hold=1.0
    ),
}
# Written out apart from LOOK_RANGES, so the ranges are judged against numbers and not themselves.
RANGES = {
    "contrast": (0.5, 2.0),
    "shadow_extra": (0.0, 0.6),
    "saturation": (0.0, 1.5),
    "warmth": (-0.2, 0.2),
    "shadow_desat": (0.0, 1.0),
    "shadow_cool": (0.0, 0.05),
    "shoulder_knee": (0.2, 50.0),
    "shoulder_ceiling": (0.5, 100.0),
    "shoulder_hold": (0.0, 1.0),
}
NEUTRAL_VALUES = {
    "contrast": 1.0,
    "shadow_extra": 0.0,
    "saturation": 1.0,
    "warmth": 0.0,
    "shadow_desat": 0.0,
    "shadow_cool": 0.0,
    "shoulder_knee": None,
    "shoulder_ceiling": 0.99,
    "shoulder_hold": 0.0,
}
NOT_NUMBERS = [
    pytest.param(math.nan, id="nan"),
    pytest.param(math.inf, id="inf"),
    pytest.param(-math.inf, id="-inf"),
    pytest.param(True, id="True"),
    pytest.param(False, id="False"),
    pytest.param("1.0", id="text"),
    pytest.param([1.0], id="list"),
    pytest.param(10**400, id="huge int"),
]
SIZES = [2, 3, 17, 33]
# (linear, code) pairs from the published formula worked out with plain math. Points sit on both
# sides of each cut constant, a digit of the constant apart, so a changed digit is noticed.
CURVE_ENCODED = [
    (0.0, 0.0),
    (0.001, 0.01044426855),
    (0.002624085, 0.02740664843802675),
    (0.00262409, 0.0274067006593695),
    (0.002624095, 0.027406752537130423),
    (0.18, 0.33604327238485526),
    (1.0, 0.5138374411162252),
    (10.0, 0.7565989827548953),
    (100.0, 0.9999999870168722),
    (-0.001, -0.01044426855),
]
CURVE_DECODED = [
    (0.0, 0.0),
    (0.01, 0.0009574629331031516),
    (0.027406675, 0.0026240875432104816),
    (0.02740668, 0.002624088021941948),
    (0.027406685, 0.0026240885335679087),
    (0.027406695, 0.0026240894910309048),
    (0.336, 0.17992328341099903),
    (0.5, 0.8764166757579556),
    (1.0, 100.00001227942333),
    (-0.01, -0.0009574629331031516),
]
PROBES = np.array(
    [
        (0.00, 0.00, 0.00),
        (0.14, 0.12, 0.05),
        (0.10, 0.18, 0.22),
        (0.336, 0.336, 0.336),
        (0.52, 0.40, 0.33),
        (0.35, 0.50, 0.75),
        (0.90, 0.80, 0.65),
        (0.97, 0.97, 0.95),
        (0.85, 0.25, 0.15),
        (1.00, 1.00, 1.00),
    ]
)
# What the grades made of the probes when this module was ported, to the tenth decimal.
PINNED = {
    "warm": (
        (0.0000000000, 0.0000000000, 0.0000000000),
        (0.0849886070, 0.0604552274, 0.0000000000),
        (0.0449655380, 0.1347433858, 0.1774327752),
        (0.3391594939, 0.3360844409, 0.3329042823),
        (0.5408722296, 0.4160574352, 0.3393679364),
        (0.3736510911, 0.5240810088, 0.7749543247),
        (0.9820357940, 0.8767715226, 0.7204952472),
        (1.0000000000, 1.0000000000, 1.0000000000),
        (0.8723146950, 0.2492910916, 0.1336968631),
        (1.0000000000, 1.0000000000, 1.0000000000),
    ),
    "clean": (
        (0.0000000000, 0.0000000000, 0.0000000000),
        (0.0805097097, 0.0756182530, 0.0516803505),
        (0.0937950351, 0.1334730578, 0.1592229953),
        (0.3345639541, 0.3359749399, 0.3373657525),
        (0.5381045597, 0.4130593499, 0.3393077685),
        (0.2995406667, 0.4575518256, 0.6987696417),
        (0.7351861547, 0.6591383398, 0.5623383246),
        (0.7419093113, 0.7430891270, 0.7275569804),
        (0.6968784937, 0.1510632430, 0.0718482284),
        (0.7413932811, 0.7425678997, 0.7437283705),
    ),
    "punchy": (
        (0.0000000000, 0.0000000000, 0.0000000000),
        (0.0482592331, 0.0457960970, 0.0299229215),
        (0.0755013864, 0.1075191477, 0.1302201588),
        (0.3346493841, 0.3359530124, 0.3372380022),
        (0.5481230938, 0.4226721142, 0.3479174410),
        (0.2940235584, 0.4518995123, 0.6836403073),
        (0.7320482167, 0.6578517816, 0.5743667851),
        (0.7429161522, 0.7440035554, 0.7283945810),
        (0.6436162204, 0.1491869476, 0.0818544398),
        (0.7422212910, 0.7433045077, 0.7443747581),
    ),
    "full hold": (
        (0.0000000000, 0.0000000000, 0.0000000000),
        (0.0434399176, 0.0131489901, 0.0000000000),
        (0.0000000000, 0.1041571187, 0.1649320645),
        (0.3360000000, 0.3360000000, 0.3360000000),
        (0.5768377235, 0.4224772801, 0.3275700250),
        (0.2226551668, 0.4104166718, 0.7320120934),
        (0.7432822737, 0.6135207686, 0.4203544611),
        (0.7445403575, 0.7445403575, 0.7185657749),
        (0.7414446370, 0.0420572550, 0.0053023958),
        (0.7448257849, 0.7448257849, 0.7448257849),
    ),
}


def colour(red: float, green: float, blue: float) -> Grid:
    return np.array([[red, green, blue]])


def grey(code: float) -> Grid:
    return colour(code, code, code)


def graded(look: Look, rgb: ArrayLike) -> Grid:
    return LookCube(look).apply(rgb)


def chroma(rgb: Grid) -> float:
    return float(rgb.max() - rgb.min())


def linear_of(code: float) -> float:
    return float(di_to_linear(np.array([code]))[0])


def grey_ramp(points: int, first: float = 0.0, last: float = 1.0) -> Grid:
    codes = np.linspace(first, last, points)
    return np.stack([codes, codes, codes], axis=-1)


def axis_lattice(points: int) -> Grid:
    """The colours a cube of this size is asked about: red changes fastest, blue slowest."""
    axis = np.linspace(0.0, 1.0, points)
    blue, green, red = np.meshgrid(axis, axis, axis, indexing="ij")
    return np.stack([red, green, blue], axis=-1).reshape(-1, 3)


def body_rows(text: str) -> Grid:
    return np.array([[float(value) for value in line.split()] for line in text.splitlines()[4:]])


def look_with(field: str, value: object) -> Look:
    # A knee is only valid under the ceiling, so its edges are tried under the highest one.
    given: dict[str, Any] = {field: value}
    if field == "shoulder_knee":
        given["shoulder_ceiling"] = 100.0
    return Look(**given)


def cube_of(size: object) -> LookCube:
    return LookCube(NEUTRAL, cast("int", size))


def graded_linear(look: Look, *linear: float) -> Grid:
    """What one colour, given in linear light, comes out as in linear light."""
    out: Grid = di_to_linear(graded(look, linear_to_di(np.array([linear]))))[0]
    return out


def expected_contrast(code: float, contrast: float, extra: float) -> float:
    """The contrast stage for one grey in plain math: the extra gain fades out above mid grey."""
    offset = code - PIVOT
    moved = PIVOT + offset * (contrast + extra / (1.0 + math.exp(offset / 0.06)))
    return min(max(moved, 0.0), 1.0)


def expected_roll_off(linear: float, knee: float, ceiling: float) -> float:
    """The shoulder for one level: unit slope at the knee, flattening towards the ceiling."""
    if linear <= knee:
        return linear
    room = ceiling - knee
    over = (linear - knee) / room
    return knee + room * over / (1.0 + over)


def expected_fade(luma: float) -> float:
    """The share of the shadow treatment left at this luma: all under 0.17, none over 0.30."""
    ratio = min(max((luma - FADE_START) / (FADE_END - FADE_START), 0.0), 1.0)
    return 1.0 - ratio * ratio * (3.0 - 2.0 * ratio)


def says(call: Callable[[], object], message: str) -> None:
    """The call is refused with exactly this message."""
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        call()


@pytest.fixture
def everything() -> Grid:
    """A coarse lattice of colours across the whole Intermediate range."""
    return axis_lattice(9)


@pytest.fixture
def scatter() -> Grid:
    """Two thousand colours spread over the cube, the same on every run."""
    return np.random.default_rng(20261019).uniform(0.0, 1.0, size=(2000, 3))


@pytest.fixture
def read_only_folder(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("this account can write into a read-only folder, as root can")
        yield folder
    finally:
        folder.chmod(0o755)


class TestIntermediateCurve:
    @pytest.mark.parametrize(("linear", "code"), CURVE_ENCODED)
    def test_encoding_follows_the_published_formula_on_both_segments(
        self, linear: float, code: float
    ) -> None:
        assert linear_to_di(np.array([linear]))[0] == pytest.approx(code, rel=1e-12, abs=1e-15)

    @pytest.mark.parametrize(("code", "linear"), CURVE_DECODED)
    def test_decoding_follows_the_published_formula_on_both_segments(
        self, code: float, linear: float
    ) -> None:
        assert di_to_linear(np.array([code]))[0] == pytest.approx(linear, rel=1e-12, abs=1e-15)

    def test_encoding_then_decoding_gives_the_value_back_on_both_segments(self) -> None:
        linear = np.concatenate([np.linspace(-0.01, 0.01, 90), np.geomspace(0.01, 90, 200)])

        np.testing.assert_allclose(di_to_linear(linear_to_di(linear)), linear, atol=1e-9)

    def test_decoding_then_encoding_gives_the_code_back(self) -> None:
        codes = np.linspace(-0.05, 1.0, 2000)

        np.testing.assert_allclose(linear_to_di(di_to_linear(codes)), codes, atol=1e-9)

    def test_the_two_segments_meet_within_the_precision_of_the_published_constants(self) -> None:
        # The constants hold eight digits, so the join is not seamless but is closer than 1e-9.
        join = 0.00262409
        low, high = linear_to_di(np.array([math.nextafter(join, 0.0), math.nextafter(join, 1.0)]))

        assert abs(high - low) < IDENTITY_TOLERANCE

    def test_the_pivot_of_the_contrast_is_the_code_of_mid_grey(self) -> None:
        # Linear 0.18 encodes to 0.336043; the library pivots on that rounded to 0.336.
        assert MID_GREY == PIVOT
        assert linear_to_di(np.array([0.18]))[0] == pytest.approx(PIVOT, abs=5e-5)

    def test_one_stop_in_the_highlights_is_one_curve_constant(self) -> None:
        # Near black the curve's offset makes a stop a little shorter, so this holds above grey.
        stop = linear_to_di(np.array([8.0])) - linear_to_di(np.array([4.0]))
        assert stop[0] == pytest.approx(CURVE_STOP, abs=1e-3)

    def test_brighter_light_always_gets_a_higher_code(self) -> None:
        codes = linear_to_di(np.linspace(-0.01, 50, 5000))
        assert np.all(np.diff(codes) > 0)

    def test_a_higher_code_always_decodes_to_brighter_light(self) -> None:
        assert np.all(np.diff(di_to_linear(np.linspace(-0.05, 1.2, 5000))) > 0)

    def test_black_is_black_both_ways_and_below_black_stays_below(self) -> None:
        assert linear_to_di(0.0) == 0.0
        assert di_to_linear(0.0) == 0.0
        assert linear_to_di(-0.5) < 0.0
        assert di_to_linear(-0.5) < 0.0

    def test_a_code_beyond_the_reach_of_a_float_decodes_to_infinity_without_a_warning(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert di_to_linear(100.0) == math.inf

    @pytest.mark.parametrize("convert", [linear_to_di, di_to_linear])
    def test_a_list_a_number_or_a_table_is_converted_with_its_shape(
        self, convert: Callable[[ArrayLike], Grid]
    ) -> None:
        assert convert([0.1, 0.2]).shape == (2,)
        assert convert(0.1).shape == ()
        assert convert(np.full((4, 5, 3), 0.1)).shape == (4, 5, 3)
        assert convert(np.array([1, 2], dtype=np.int32)).dtype == np.float64
        assert convert(np.array([1, 2], dtype=np.uint8)).dtype == np.float64
        assert convert([]).shape == (0,)

    @pytest.mark.parametrize(
        ("convert", "name"), [(linear_to_di, "linear"), (di_to_linear, "encoded")]
    )
    @pytest.mark.parametrize(
        "junk",
        [
            pytest.param("0.5", id="text"),
            pytest.param(None, id="None"),
            pytest.param([1, "a"], id="mixed list"),
            pytest.param([[1, 2], [3]], id="ragged list"),
            pytest.param({"a": 1}, id="dict"),
            pytest.param([True, False], id="bools"),
            pytest.param(np.array([1 + 2j]), id="complex"),
            pytest.param(10**400, id="huge int"),
        ],
    )
    def test_what_is_no_array_of_numbers_is_refused_and_named(
        self, convert: Callable[[ArrayLike], Grid], name: str, junk: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"^{name} must be an array of numbers, got "):
            convert(cast("ArrayLike", junk))

    @pytest.mark.parametrize("convert", [linear_to_di, di_to_linear])
    def test_a_ragged_table_keeps_the_complaint_of_numpy_as_the_cause(
        self, convert: Callable[[ArrayLike], Grid]
    ) -> None:
        with pytest.raises(ValueError, match="must be an array of numbers") as caught:
            convert([[1, 2], [3]])

        assert isinstance(caught.value.__cause__, ValueError)

    @pytest.mark.parametrize(
        ("convert", "name"), [(linear_to_di, "linear"), (di_to_linear, "encoded")]
    )
    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_a_nan_or_an_infinity_anywhere_in_the_array_is_refused(
        self, convert: Callable[[ArrayLike], Grid], name: str, bad: float
    ) -> None:
        with pytest.raises(ValueError, match=rf"^{name} must hold finite numbers only, got "):
            convert([0.1, bad, 0.2])


class TestLookDefaults:
    def test_every_default_is_the_value_that_changes_nothing(self) -> None:
        assert asdict(Look()) == NEUTRAL_VALUES

    def test_the_fields_are_the_ranged_ones_in_the_same_order(self) -> None:
        assert [field.name for field in fields(Look)] == list(RANGES) == list(LOOK_RANGES)

    def test_the_library_ranges_are_the_ones_written_out_here(self) -> None:
        assert dict(LOOK_RANGES) == RANGES

    def test_a_look_takes_keywords_only(self) -> None:
        with pytest.raises(TypeError, match="positional"):
            Look(1.2)  # type: ignore[misc]

    def test_a_value_the_look_has_no_field_for_is_refused(self) -> None:
        with pytest.raises(TypeError, match="exposure"):
            Look(exposure=1.0)  # type: ignore[call-arg]

    def test_a_look_cannot_be_changed_afterwards(self) -> None:
        with pytest.raises(FrozenInstanceError):
            NEUTRAL.contrast = 1.5  # type: ignore[misc]

    def test_a_copy_with_one_value_changed_is_checked_again(self) -> None:
        assert replace(NEUTRAL, contrast=1.5).contrast == 1.5
        with pytest.raises(ValueError, match=r"^contrast must be within"):
            replace(NEUTRAL, contrast=3.0)

    def test_looks_with_the_same_values_are_equal_and_hash_alike(self) -> None:
        first = Look(contrast=1.2, warmth=0.1, shoulder_knee=3.0, shoulder_ceiling=9.0)
        second = Look(contrast=1.2, warmth=0.1, shoulder_knee=3.0, shoulder_ceiling=9.0)

        assert first == second
        assert hash(first) == hash(second)
        assert first != replace(first, warmth=0.11)

    def test_whole_numbers_and_numpy_scalars_are_kept_as_plain_floats(self) -> None:
        look = Look(
            contrast=1,
            warmth=cast("float", np.float32(0.5) / 10),
            shadow_extra=cast("float", np.int64(0)),
            shoulder_knee=np.float64(3),
            shoulder_ceiling=9,
        )

        values = [look.contrast, look.warmth, look.shadow_extra, look.shoulder_knee]
        assert [type(value) for value in values] == [float] * 4
        assert type(look.shoulder_ceiling) is float


class TestLookValidation:
    @pytest.mark.parametrize(
        ("field", "edge"), [(field, edge) for field, bounds in RANGES.items() for edge in bounds]
    )
    def test_the_value_exactly_at_the_edge_of_a_range_is_accepted(
        self, field: str, edge: float
    ) -> None:
        assert getattr(look_with(field, edge), field) == edge

    @pytest.mark.parametrize(
        ("field", "outside"),
        [
            *[(field, math.nextafter(low, -math.inf)) for field, (low, _) in RANGES.items()],
            *[(field, math.nextafter(high, math.inf)) for field, (_, high) in RANGES.items()],
        ],
    )
    def test_the_next_float_beyond_the_edge_is_refused_by_name(
        self, field: str, outside: float
    ) -> None:
        low, high = RANGES[field]
        message = f"{field} must be within {low:g}..{high:g}, got {outside!r}"

        says(lambda: look_with(field, outside), message)

    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("contrast", 2.1, "contrast must be within 0.5..2, got 2.1"),
            ("contrast", 0.4, "contrast must be within 0.5..2, got 0.4"),
            ("shadow_extra", 0.7, "shadow_extra must be within 0..0.6, got 0.7"),
            ("saturation", -0.1, "saturation must be within 0..1.5, got -0.1"),
            ("warmth", -0.3, "warmth must be within -0.2..0.2, got -0.3"),
            ("shadow_desat", 1.1, "shadow_desat must be within 0..1, got 1.1"),
            ("shadow_cool", 0.06, "shadow_cool must be within 0..0.05, got 0.06"),
            ("shoulder_knee", 0.1, "shoulder_knee must be within 0.2..50, got 0.1"),
            ("shoulder_ceiling", 101.0, "shoulder_ceiling must be within 0.5..100, got 101.0"),
            ("shoulder_hold", -0.1, "shoulder_hold must be within 0..1, got -0.1"),
        ],
    )
    def test_the_refusal_names_the_field_the_range_and_the_value(
        self, field: str, value: float, message: str
    ) -> None:
        says(lambda: look_with(field, value), message)

    def test_the_refusal_shows_the_value_the_way_it_was_given(self) -> None:
        says(lambda: Look(contrast=3), "contrast must be within 0.5..2, got 3")

    @pytest.mark.parametrize("value", NOT_NUMBERS)
    @pytest.mark.parametrize("field", RANGES)
    def test_what_is_no_number_is_refused_before_the_range_is_looked_at(
        self, field: str, value: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"^{field} must be ") as caught:
            look_with(field, value)

        assert "within" not in str(caught.value)

    @pytest.mark.parametrize("field", [field for field in RANGES if field != "shoulder_knee"])
    def test_only_the_knee_may_be_left_out(self, field: str) -> None:
        with pytest.raises(ValueError, match=rf"^{field} must be ") as caught:
            look_with(field, None)

        assert "within" not in str(caught.value)

    def test_without_a_knee_there_is_no_shoulder(self) -> None:
        assert Look(shoulder_knee=None).shoulder_knee is None

    def test_the_knee_range_ends_at_fifty_even_when_the_ceiling_leaves_room(self) -> None:
        assert Look(shoulder_knee=50.0, shoulder_ceiling=100.0).shoulder_knee == 50.0
        with pytest.raises(ValueError, match="shoulder_knee must be within"):
            Look(shoulder_knee=60.0, shoulder_ceiling=100.0)

    @pytest.mark.parametrize(
        ("knee", "ceiling"), [(0.99, 0.99), (3.0, 0.99), (9.0, 9.0), (12.0, 9.0), (0.5, 0.5)]
    )
    def test_the_knee_has_to_sit_below_the_ceiling(self, knee: float, ceiling: float) -> None:
        says(
            lambda: Look(shoulder_knee=knee, shoulder_ceiling=ceiling),
            f"shoulder_knee {knee} must stay below shoulder_ceiling {ceiling}",
        )

    def test_a_knee_one_float_under_the_ceiling_is_allowed(self) -> None:
        knee = math.nextafter(9.0, 0.0)

        assert Look(shoulder_knee=knee, shoulder_ceiling=9.0).shoulder_knee == knee

    @pytest.mark.parametrize("value", [np.float32(1.5), np.float64(1.5), np.int64(1), 2], ids=repr)
    def test_numpy_scalars_and_plain_numbers_count_as_numbers(self, value: object) -> None:
        contrast = Look(contrast=cast("float", value)).contrast

        assert contrast == float(cast("float", value))
        assert type(contrast) is float


class TestNeutralLook:
    @pytest.mark.parametrize("size", [*SIZES, 65])
    def test_a_neutral_cube_is_an_identity_lut_up_to_float_rounding(self, size: int) -> None:
        # The clip to 0..1 can only trim a last-bit overshoot at the ends of the cube.
        rows = LookCube(NEUTRAL, size).lattice()

        assert np.abs(rows - axis_lattice(size)).max() <= FLOAT_NOISE

    def test_the_whole_grey_axis_comes_back_except_between_the_cut_constants(self) -> None:
        ramp = grey_ramp(200_001)

        assert np.abs(graded(NEUTRAL, ramp) - ramp).max() <= FLOAT_NOISE

    def test_codes_between_the_two_cut_constants_stray_by_less_than_the_tolerance(self) -> None:
        # Decoding switches at code 0.02740668, encoding at 0.00262409 x 10.44426855 = 0.0274067007.
        sliver = grey_ramp(20_001, 0.02740668, 0.0274067007)

        assert np.abs(graded(NEUTRAL, sliver) - sliver).max() <= IDENTITY_TOLERANCE

    def test_an_arbitrary_colour_comes_back_within_the_tolerance(self, scatter: Grid) -> None:
        assert np.abs(graded(NEUTRAL, scatter) - scatter).max() <= IDENTITY_TOLERANCE

    def test_the_neutral_cube_text_is_the_identity_ramp_to_the_last_digit(self) -> None:
        expected = [
            f"{red / 2:.6f} {green / 2:.6f} {blue / 2:.6f}"
            for blue in range(3)
            for green in range(3)
            for red in range(3)
        ]

        assert LookCube(NEUTRAL, 3).render("neutral").splitlines()[4:] == expected

    def test_a_look_gives_the_same_cube_when_only_some_of_its_values_are_named(
        self, everything: Grid
    ) -> None:
        short = Look(contrast=1.3, shadow_extra=0.2, saturation=0.9, warmth=0.05)
        written_out = replace(
            short,
            shadow_desat=0.0,
            shadow_cool=0.0,
            shoulder_knee=None,
            shoulder_ceiling=0.99,
            shoulder_hold=0.0,
        )

        np.testing.assert_array_equal(graded(short, everything), graded(written_out, everything))

    def test_a_ceiling_and_a_hold_do_nothing_while_there_is_no_knee(self, everything: Grid) -> None:
        np.testing.assert_array_equal(
            graded(Look(shoulder_ceiling=9.0, shoulder_hold=1.0), everything),
            graded(NEUTRAL, everything),
        )


class TestContrast:
    @pytest.mark.parametrize("extra", [0.0, 0.3, 0.6])
    @pytest.mark.parametrize("contrast", [0.5, 0.7, 1.0, 1.4, 2.0])
    def test_mid_grey_is_a_fixed_point_whatever_the_gain(
        self, contrast: float, extra: float
    ) -> None:
        look = Look(contrast=contrast, shadow_extra=extra)

        assert graded(look, grey(PIVOT))[0, 0] == pytest.approx(PIVOT, abs=1e-9)

    @pytest.mark.parametrize("name", GRADES)
    def test_mid_grey_stays_put_in_every_grade_that_does_not_warm_it(self, name: str) -> None:
        look = replace(GRADES[name], warmth=0.0)

        np.testing.assert_allclose(graded(look, grey(PIVOT)), grey(PIVOT), atol=1e-9)

    @pytest.mark.parametrize("code", [0.05, 0.2, 0.3, 0.45, 0.6, 0.75, 0.95])
    @pytest.mark.parametrize(("contrast", "extra"), [(1.4, 0.0), (1.16, 0.12), (0.7, 0.3)])
    def test_a_grey_moves_by_the_gain_times_its_distance_from_mid_grey(
        self, code: float, contrast: float, extra: float
    ) -> None:
        out = graded(Look(contrast=contrast, shadow_extra=extra), grey(code))

        assert out[0, 0] == pytest.approx(expected_contrast(code, contrast, extra), abs=1e-9)

    def test_more_contrast_spreads_the_tones_apart(self) -> None:
        def spread(look: Look) -> float:
            return float(graded(look, grey(0.45))[0, 0] - graded(look, grey(0.25))[0, 0])

        assert spread(Look(contrast=1.4)) > spread(Look()) > spread(Look(contrast=0.7))

    def test_less_contrast_pulls_every_tone_towards_mid_grey_without_crossing_it(self) -> None:
        codes = np.array([0.05, 0.2, 0.3, 0.4, 0.6, 0.9])
        out = graded(Look(contrast=0.5), np.stack([codes] * 3, axis=-1))[:, 0]

        assert np.all(np.abs(out - PIVOT) < np.abs(codes - PIVOT))
        assert np.all(np.sign(out - PIVOT) == np.sign(codes - PIVOT))

    def test_extra_shadow_gain_darkens_the_blacks_more_than_it_brightens_the_whites(self) -> None:
        look = Look(shadow_extra=0.3)
        dark_move = PIVOT - 0.14 - graded(look, grey(PIVOT - 0.14))[0, 0]
        bright_move = graded(look, grey(PIVOT + 0.14))[0, 0] - (PIVOT + 0.14)

        assert dark_move > 3 * bright_move

    @pytest.mark.parametrize(
        ("contrast", "extra"), [(1.0001, 0.0), (1.16, 0.12), (1.5, 0.3), (2.0, 0.6), (1.01, 0.6)]
    )
    def test_the_grey_axis_stays_in_order_when_contrast_is_above_one(
        self, contrast: float, extra: float
    ) -> None:
        out = graded(Look(contrast=contrast, shadow_extra=extra), grey_ramp(4001))
        inside = out[(out > 0.0).all(axis=1) & (out < 1.0).all(axis=1)]

        assert np.all(np.diff(out, axis=0) >= 0)
        assert np.all(np.diff(inside, axis=0) > 0)
        assert len(inside) > 1000

    def test_a_harsh_contrast_clips_the_ends_of_the_axis_instead_of_leaving_the_cube(self) -> None:
        out = graded(Look(contrast=2.0, shadow_extra=0.6), grey_ramp(401))

        assert out[0, 0] == 0.0
        assert out[-1, 0] == 1.0
        assert out.min() >= 0.0
        assert out.max() <= 1.0


class TestWarmth:
    CODES = (0.05, 0.2, 0.4, 0.6, 0.8, 0.9)

    @pytest.mark.parametrize("code", CODES)
    @pytest.mark.parametrize("warmth", [0.01, 0.1, 0.2])
    def test_positive_warmth_raises_red_and_lowers_blue_leaving_green(
        self, code: float, warmth: float
    ) -> None:
        out = graded(Look(warmth=warmth), grey(code))[0]

        assert out[0] > code > out[2]
        assert out[1] == pytest.approx(code, abs=1e-9)

    @pytest.mark.parametrize("code", CODES)
    @pytest.mark.parametrize("warmth", [-0.01, -0.1, -0.2])
    def test_negative_warmth_does_the_opposite(self, code: float, warmth: float) -> None:
        out = graded(Look(warmth=warmth), grey(code))[0]

        assert out[0] < code < out[2]
        assert out[1] == pytest.approx(code, abs=1e-9)

    @pytest.mark.parametrize("code", [0.2, 0.5, 0.8])
    def test_more_warmth_means_more_red_and_less_blue(self, code: float) -> None:
        out = np.array([graded(Look(warmth=w), grey(code))[0] for w in np.linspace(-0.2, 0.2, 21)])

        assert np.all(np.diff(out[:, 0]) > 0)
        assert np.all(np.diff(out[:, 2]) < 0)
        np.testing.assert_allclose(out[:, 1], code, atol=1e-9)

    @pytest.mark.parametrize("code", CODES)
    def test_the_tilt_is_a_gain_on_red_and_blue_in_linear_light(self, code: float) -> None:
        out = graded(Look(warmth=0.15), grey(code))

        np.testing.assert_allclose(
            di_to_linear(out)[0], linear_of(code) * np.array([1.15, 1.0, 0.85]), rtol=1e-9
        )

    def test_black_stays_black_whatever_the_warmth(self) -> None:
        for warmth in (-0.2, 0.2):
            np.testing.assert_array_equal(graded(Look(warmth=warmth), grey(0.0)), grey(0.0))

    def test_white_is_not_pushed_out_of_the_cube(self) -> None:
        out = graded(Look(warmth=0.2), grey(1.0))

        assert out[0, 0] == 1.0
        assert out.max() <= 1.0
        assert out[0, 2] < 1.0


class TestSaturation:
    def test_none_turns_any_colour_to_a_grey(self) -> None:
        out = graded(Look(saturation=0.0), colour(0.6, 0.3, 0.2))

        assert chroma(out) == pytest.approx(0.0, abs=1e-9)

    @pytest.mark.parametrize("name", GRADES)
    def test_none_leaves_equal_channels_in_every_grade_everywhere(
        self, name: str, scatter: Grid
    ) -> None:
        out = graded(replace(GRADES[name], saturation=0.0), scatter)

        assert np.ptp(out, axis=1).max() < FLOAT_NOISE

    def test_the_grey_that_is_left_is_the_rec2020_luma_of_the_colour(
        self, everything: Grid
    ) -> None:
        out = graded(Look(saturation=0.0), everything)

        np.testing.assert_allclose(out[:, 0], everything @ LUMA, atol=FLOAT_NOISE)

    def test_a_boost_widens_the_colour(self) -> None:
        source = colour(0.5, 0.4, 0.3)

        assert chroma(graded(Look(saturation=1.3), source)) > chroma(source)

    @pytest.mark.parametrize("saturation", [0.25, 0.5, 1.5])
    def test_the_colour_is_scaled_by_exactly_the_saturation(self, saturation: float) -> None:
        source = colour(0.5, 0.4, 0.3)

        out = graded(Look(saturation=saturation), source)

        assert chroma(out) == pytest.approx(saturation * chroma(source), rel=1e-9)

    @pytest.mark.parametrize("saturation", [0.0, 0.5, 1.5])
    def test_the_brightness_of_the_colour_is_kept(self, saturation: float) -> None:
        source = colour(0.5, 0.4, 0.3)

        out = graded(Look(saturation=saturation), source)

        assert (out @ LUMA)[0] == pytest.approx((source @ LUMA)[0], abs=1e-9)

    @pytest.mark.parametrize("saturation", [0.0, 0.5, 1.5])
    def test_a_grey_has_no_colour_to_scale(self, saturation: float) -> None:
        np.testing.assert_allclose(graded(Look(saturation=saturation), grey(0.4)), grey(0.4))


class TestShoulder:
    KNEE = 0.6
    LOOK = Look(shoulder_knee=KNEE)

    def roll(self, linear: float) -> float:
        return float(graded_linear(self.LOOK, linear, linear, linear)[0])

    @pytest.mark.parametrize("linear", [0.001, 0.05, 0.18, 0.4, 0.6])
    def test_tones_up_to_the_knee_are_left_alone(self, linear: float) -> None:
        assert self.roll(linear) == pytest.approx(linear, rel=1e-6)

    @pytest.mark.parametrize("linear", [0.7, 1.0, 2.0, 5.0, 20.0, 90.0])
    def test_tones_over_the_knee_follow_the_roll_off_curve(self, linear: float) -> None:
        expected = expected_roll_off(linear, self.KNEE, 0.99)

        assert self.roll(linear) == pytest.approx(expected, rel=1e-6)

    def test_light_far_above_white_still_comes_out_under_white(self) -> None:
        # The output transform clips at 1.0, so anything the shoulder lets reach it would be lost.
        for linear in (1.0, 2.0, 5.0, 20.0, 90.0):
            assert self.roll(linear) <= 0.99

    def test_the_brightest_light_is_taken_up_close_to_the_ceiling_not_squashed_far_below_it(
        self,
    ) -> None:
        assert self.roll(90.0) > 0.97

    def test_contrast_cannot_push_the_rolled_off_highlights_back_over_white(self) -> None:
        # The shoulder runs after the contrast, which alone would stretch bright tones past white.
        punchy = Look(contrast=1.4, shadow_extra=0.2, shoulder_knee=self.KNEE)
        for linear in (1.0, 2.0, 5.0, 90.0):
            assert graded_linear(punchy, linear, linear, linear)[0] < 1.0

    def test_brighter_light_always_comes_out_brighter_so_highlight_detail_survives(self) -> None:
        rolled = [self.roll(linear) for linear in np.geomspace(0.5, 50, 120)]
        assert np.all(np.diff(rolled) > 0)

    def test_the_curve_leaves_the_knee_without_a_kink(self) -> None:
        step = 1e-4
        below = (self.roll(self.KNEE) - self.roll(self.KNEE - step)) / step
        above = (self.roll(self.KNEE + step) - self.roll(self.KNEE)) / step
        assert below == pytest.approx(1.0, abs=1e-3)
        assert above == pytest.approx(1.0, abs=2e-3)

    def test_white_comes_out_below_white_so_the_output_transform_never_clips_it(self) -> None:
        assert self.roll(1.0) < 0.9

    def test_without_a_knee_light_above_white_is_left_for_the_output_to_clip(self) -> None:
        assert graded_linear(Look(), 4.0, 4.0, 4.0)[0] == pytest.approx(4.0, rel=1e-6)

    @pytest.mark.parametrize("hold", [0.0, 0.5, 1.0])
    @pytest.mark.parametrize(
        ("knee", "ceiling"), [(0.6, 0.99), (3.0, 9.0), (0.2, 0.5), (9.0, 40.0), (50.0, 100.0)]
    )
    def test_no_channel_ever_comes_out_above_the_ceiling(
        self, knee: float, ceiling: float, hold: float
    ) -> None:
        look = Look(shoulder_knee=knee, shoulder_ceiling=ceiling, shoulder_hold=hold)
        bases = np.array([[14.0, 8.0, 5.0], [1.0, 1.0, 1.0], [5.0, 0.2, 0.01], [0.01, 3.0, 30.0]])
        strengths = np.geomspace(0.01, 1000, 60)

        for base in bases:
            out = di_to_linear(graded(look, linear_to_di(strengths[:, None] * base)))
            assert out.max() <= ceiling * (1 + 1e-9)

    @pytest.mark.parametrize("hold", [0.0, 0.5, 1.0])
    def test_the_same_colour_at_growing_strength_keeps_rising_in_every_channel(
        self, hold: float
    ) -> None:
        look = Look(shoulder_knee=3.0, shoulder_ceiling=9.0, shoulder_hold=hold)
        codes = linear_to_di(np.geomspace(0.05, 6.0, 150)[:, None] * np.array([14.0, 8.0, 5.0]))

        assert np.all(np.diff(di_to_linear(graded(look, codes)), axis=0) > 0)

    def test_a_saturation_boost_runs_after_the_shoulder_and_can_lift_a_highlight_over_it(
        self,
    ) -> None:
        # Documented limit: the boost is the last stage, so the ceiling holds up to saturation 1.
        flat = Look(shoulder_knee=3.0, shoulder_ceiling=9.0, shoulder_hold=1.0)

        assert graded_linear(flat, 100.0, 20.0, 3.0).max() < 9.0
        assert graded_linear(replace(flat, saturation=1.2), 100.0, 20.0, 3.0).max() > 9.0

    @pytest.mark.parametrize("hold", [0.0, 1.0])
    @pytest.mark.parametrize("knee", [0.25, 0.5, 1.0, 10.0])
    def test_black_goes_through_a_shoulder_without_a_numpy_warning(
        self, knee: float, hold: float
    ) -> None:
        # A ceiling of twice the knee puts black on the one level where the curve divides by zero.
        look = Look(shoulder_knee=knee, shoulder_ceiling=2 * knee, shoulder_hold=hold)

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            out = graded(look, grey(0.0))

        np.testing.assert_array_equal(out, grey(0.0))


class TestShoulderOnTheOutputTransformScale:
    """The DaVinci output transform reaches white near 10, so a real look rolls off from 3 to 9."""

    KNEE, CEILING = 3.0, 9.0

    def look(self, hold: float) -> Look:
        return Look(shoulder_knee=self.KNEE, shoulder_ceiling=self.CEILING, shoulder_hold=hold)

    def roll(self, hold: float, *linear: float) -> Grid:
        return graded_linear(self.look(hold), *linear)

    def red_to_blue(self, hold: float) -> float:
        out = self.roll(hold, 14.0, 8.0, 5.0)
        return float(out[0] / out[2])

    @pytest.mark.parametrize("hold", [0.0, 0.5, 1.0])
    def test_tones_up_to_the_knee_are_left_alone_whatever_the_hold(self, hold: float) -> None:
        np.testing.assert_allclose(self.roll(hold, 2.5, 1.2, 0.4), [2.5, 1.2, 0.4], rtol=1e-6)

    @pytest.mark.parametrize("hold", [0.0, 1.0])
    def test_the_brightest_light_ends_just_under_the_ceiling(self, hold: float) -> None:
        out = self.roll(hold, 1000.0, 1000.0, 1000.0)
        assert out.max() < self.CEILING
        assert out.min() > self.CEILING - 0.1

    def test_holding_the_hue_keeps_the_ratios_between_the_channels(self) -> None:
        out = self.roll(1.0, 14.0, 8.0, 5.0)

        np.testing.assert_allclose(out / out[0], np.array([14.0, 8.0, 5.0]) / 14.0, rtol=1e-6)

    def test_holding_the_hue_gives_the_brightest_channel_what_a_grey_of_that_level_gets(
        self,
    ) -> None:
        held = self.roll(1.0, 14.0, 8.0, 5.0)
        flat = self.roll(1.0, 14.0, 14.0, 14.0)

        assert held[0] == pytest.approx(flat[0], rel=1e-6)

    def test_without_the_hold_each_channel_rolls_off_alone(self) -> None:
        out = self.roll(0.0, 14.0, 8.0, 5.0)

        expected = [expected_roll_off(level, self.KNEE, self.CEILING) for level in (14.0, 8.0, 5.0)]
        np.testing.assert_allclose(out, expected, rtol=1e-6)

    def test_without_the_hold_the_colour_goes_pale(self) -> None:
        alone = self.roll(0.0, 14.0, 8.0, 5.0)

        assert alone[0] / alone[2] < 14.0 / 5.0

    def test_a_partial_hold_lands_between_the_two(self) -> None:
        assert self.red_to_blue(0.0) < self.red_to_blue(0.5) < self.red_to_blue(1.0)

    def test_half_a_hold_is_the_middle_of_the_two_in_linear_light(self) -> None:
        held, alone = self.roll(1.0, 14.0, 8.0, 5.0), self.roll(0.0, 14.0, 8.0, 5.0)

        np.testing.assert_allclose(self.roll(0.5, 14.0, 8.0, 5.0), (held + alone) / 2, rtol=1e-6)

    @pytest.mark.parametrize("hold", [0.0, 1.0])
    def test_pure_black_stays_black_and_does_not_turn_into_a_nan(self, hold: float) -> None:
        out = graded(self.look(hold), np.zeros((1, 3)))

        np.testing.assert_array_equal(out, np.zeros((1, 3)))

    @pytest.mark.parametrize("hold", [0.0, 0.5, 1.0])
    def test_a_colour_with_a_dark_peak_is_not_divided_by_it(self, hold: float) -> None:
        # Only a peak over the knee is divided by; a dark one must neither blow up nor change.
        out = graded(self.look(hold), np.array([[0.0, 0.0, 0.0], [0.05, 0.02, 0.01]]))

        assert np.isfinite(out).all()
        np.testing.assert_allclose(out[1], graded(NEUTRAL, [0.05, 0.02, 0.01]), atol=1e-9)


class TestShadowTone:
    DEEP = colour(0.14, 0.12, 0.05)
    BRIGHT = colour(0.50, 0.45, 0.38)

    def test_desaturation_takes_most_of_the_colour_out_of_the_darks(self) -> None:
        look = Look(shadow_desat=0.7)

        assert chroma(graded(look, self.DEEP)) < 0.4 * chroma(self.DEEP)

    def test_full_desaturation_leaves_the_deepest_darks_grey(self) -> None:
        assert chroma(graded(Look(shadow_desat=1.0), self.DEEP)) < FLOAT_NOISE

    def test_tones_above_the_fade_out_are_untouched(self) -> None:
        look = Look(shadow_desat=0.7, shadow_cool=0.03)

        assert (self.BRIGHT @ LUMA)[0] > FADE_END
        np.testing.assert_allclose(graded(look, self.BRIGHT), self.BRIGHT, atol=1e-9)

    def test_the_cool_tint_adds_blue_and_takes_half_as_much_red_from_the_darks(self) -> None:
        out = graded(Look(shadow_cool=0.03), self.DEEP)[0]

        np.testing.assert_allclose(out, [0.14 - 0.015, 0.12, 0.05 + 0.03], atol=1e-9)

    def test_the_two_treatments_add_up_in_the_darks(self) -> None:
        both = graded(Look(shadow_desat=0.5, shadow_cool=0.03), self.DEEP)
        desat_only = graded(Look(shadow_desat=0.5), self.DEEP)

        np.testing.assert_allclose(both - desat_only, [[-0.015, 0.0, 0.03]], atol=1e-9)

    @pytest.mark.parametrize("code", [0.10, 0.17, 0.20, 0.235, 0.27, 0.30, 0.40])
    def test_the_cool_tint_follows_a_smooth_fade_from_luma_017_to_030(self, code: float) -> None:
        shift = graded(Look(shadow_cool=0.04), grey(code)) - grey(code)

        assert shift[0, 2] == pytest.approx(0.04 * expected_fade(code), abs=1e-9)

    @pytest.mark.parametrize("code", [0.10, 0.17, 0.20, 0.235, 0.27, 0.30, 0.40])
    def test_the_desaturation_follows_the_same_fade(self, code: float) -> None:
        source = colour(code + 0.04, code, code - 0.04)
        luma = (source @ LUMA)[0]

        out = graded(Look(shadow_desat=0.8), source)

        assert chroma(out) / chroma(source) == pytest.approx(
            1.0 - 0.8 * expected_fade(luma), abs=1e-9
        )

    def test_the_effect_only_ever_fades_out_with_brightness(self) -> None:
        codes = np.linspace(0.03, 0.60, 58)
        source = np.stack([codes] * 3, axis=-1)

        shift = graded(Look(shadow_cool=0.04), source) - source

        assert np.all(np.diff(shift[:, 2]) <= FLOAT_NOISE)
        np.testing.assert_allclose(shift[codes <= FADE_START, 2], 0.04, atol=1e-9)
        np.testing.assert_allclose(shift[codes >= FADE_END], 0.0, atol=1e-9)
        np.testing.assert_allclose(shift[:, 0], -0.5 * shift[:, 2], atol=FLOAT_NOISE)
        np.testing.assert_allclose(shift[:, 1], 0.0, atol=FLOAT_NOISE)

    def test_cooling_leaves_every_highlight_of_the_scatter_alone(self, scatter: Grid) -> None:
        bright = scatter[(scatter @ LUMA) > FADE_END]

        assert len(bright) > 500
        np.testing.assert_allclose(graded(Look(shadow_cool=0.05), bright), bright, atol=1e-9)

    def test_cooling_tints_every_dark_of_the_scatter_by_the_full_amount(
        self, scatter: Grid
    ) -> None:
        dark = scatter[(scatter @ LUMA) < FADE_START - 0.05]
        # Only colours the tint cannot push out of the cube are compared, the rest are clipped.
        free = (dark[:, 0] > 0.025) & (dark[:, 2] < 0.95)
        shift = graded(Look(shadow_cool=0.05), dark[free]) - dark[free]

        assert free.sum() > 20
        np.testing.assert_allclose(shift[:, 2], 0.05, atol=1e-9)
        np.testing.assert_allclose(shift[:, 0], -0.025, atol=1e-9)
        np.testing.assert_allclose(shift[:, 1], 0.0, atol=1e-9)


class TestLattice:
    def test_it_holds_every_point_of_the_cube_with_red_running_fastest(self) -> None:
        rows = LookCube(NEUTRAL, size=3).lattice()

        assert rows.shape == (27, 3)
        np.testing.assert_allclose(rows[1], [0.5, 0.0, 0.0], atol=1e-9)
        np.testing.assert_allclose(rows[3], [0.0, 0.5, 0.0], atol=1e-9)
        np.testing.assert_allclose(rows[9], [0.0, 0.0, 0.5], atol=1e-9)

    def test_the_smallest_neutral_cube_is_its_eight_corners_in_file_order(self) -> None:
        corners = [(r, g, b) for b in (0.0, 1.0) for g in (0.0, 1.0) for r in (0.0, 1.0)]

        np.testing.assert_allclose(LookCube(NEUTRAL, size=2).lattice(), corners, atol=FLOAT_NOISE)

    def test_the_corners_of_a_neutral_cube_are_black_and_white(self) -> None:
        rows = LookCube(NEUTRAL, size=5).lattice()

        np.testing.assert_allclose(rows[0], [0.0, 0.0, 0.0], atol=1e-9)
        np.testing.assert_allclose(rows[-1], [1.0, 1.0, 1.0], atol=1e-9)

    @pytest.mark.parametrize("size", SIZES)
    def test_it_holds_size_cubed_rows_of_three_values(self, size: int) -> None:
        assert LookCube(GRADES["clean"], size).lattice().shape == (size**3, 3)

    def test_a_cube_of_sixty_five_points_a_side_is_a_quarter_of_a_million_rows(self) -> None:
        cube = LookCube(GRADES["clean"], 65)

        assert cube.lattice().shape == (274_625, 3)
        assert cube.render("big").count("\n") == 4 + 274_625

    def test_the_grey_diagonal_of_a_neutral_cube_is_the_ramp_from_black_to_white(self) -> None:
        size = 5
        diagonal = LookCube(NEUTRAL, size).lattice()[:: 1 + size + size * size]

        np.testing.assert_allclose(diagonal, grey_ramp(size), atol=FLOAT_NOISE)

    def test_every_row_is_the_look_applied_to_its_own_colour(self) -> None:
        cube = LookCube(GRADES["clean"], 5)
        rows, colours = cube.lattice(), axis_lattice(5)

        for index in (0, 1, 5, 6, 25, 31, 62, 124):
            np.testing.assert_allclose(
                rows[index], cube.apply(colours[index]), atol=FLOAT_NOISE, rtol=0
            )

    def test_the_lattice_is_handed_out_fresh_each_time(self) -> None:
        cube = LookCube(GRADES["punchy"], 4)
        first = cube.lattice()
        first[:] = 7.0

        np.testing.assert_array_equal(cube.lattice(), LookCube(GRADES["punchy"], 4).lattice())

    def test_every_value_stays_inside_the_cube_domain_even_for_a_harsh_look(self) -> None:
        harsh = Look(
            contrast=2.0,
            shadow_extra=0.6,
            saturation=1.5,
            warmth=0.2,
            shadow_desat=1.0,
            shadow_cool=0.05,
            shoulder_knee=0.3,
        )
        rows = LookCube(harsh, size=9).lattice()

        assert rows.min() >= 0.0
        assert rows.max() <= 1.0

    @pytest.mark.parametrize("hold", [0.0, 0.5, 1.0])
    def test_black_stays_black_when_contrast_pushes_it_below_zero_first(self, hold: float) -> None:
        # Contrast takes black under zero before the shoulder; the hue hold must not flip it.
        punchy = Look(
            contrast=1.3,
            shadow_extra=0.2,
            shoulder_knee=3.0,
            shoulder_ceiling=9.0,
            shoulder_hold=hold,
        )
        rows = LookCube(punchy, size=5).lattice()

        np.testing.assert_array_equal(rows[0], [0.0, 0.0, 0.0])

    @pytest.mark.parametrize("name", GRADES)
    def test_nothing_under_mid_grey_comes_out_above_it(self, name: str) -> None:
        axis = np.linspace(0.0, PIVOT - 0.05, 9)
        dark = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), axis=-1)

        assert LookCube(GRADES[name]).apply(dark.reshape(-1, 3)).max() < PIVOT


class TestApply:
    def test_the_shape_of_the_input_is_the_shape_of_the_output(self) -> None:
        look = GRADES["clean"]

        assert graded(look, [0.2, 0.3, 0.4]).shape == (3,)
        assert graded(look, np.full((7, 3), 0.3)).shape == (7, 3)
        assert graded(look, np.full((2, 5, 3), 0.3)).shape == (2, 5, 3)
        assert graded(look, np.empty((0, 3))).shape == (0, 3)

    def test_one_colour_alone_is_graded_like_the_same_colour_in_a_table(self) -> None:
        alone = graded(GRADES["punchy"], [0.2, 0.5, 0.7])
        in_table = graded(GRADES["punchy"], [[0.9, 0.9, 0.9], [0.2, 0.5, 0.7]])[1]

        np.testing.assert_allclose(alone, in_table, atol=FLOAT_NOISE, rtol=0)

    def test_integers_and_single_precision_are_taken(self) -> None:
        in_ints = graded(GRADES["clean"], np.array([[0, 1, 1]], dtype=np.int64))
        in_bytes = graded(GRADES["clean"], np.array([[0, 1, 1]], dtype=np.uint8))
        in_floats = graded(GRADES["clean"], np.array([[0.0, 1.0, 1.0]]))
        single = graded(GRADES["clean"], np.array([[0.25, 0.5, 0.75]], dtype=np.float32))

        np.testing.assert_array_equal(in_ints, in_floats)
        np.testing.assert_array_equal(in_bytes, in_floats)
        assert single.dtype == np.float64

    def test_the_input_is_never_modified(self, scatter: Grid) -> None:
        before = scatter.copy()

        for look in GRADES.values():
            graded(look, scatter)

        np.testing.assert_array_equal(scatter, before)

    @pytest.mark.parametrize(
        "shape", [(), (1,), (2,), (4,), (5, 2), (5, 4), (3, 3, 4), (0,)], ids=repr
    )
    def test_anything_that_does_not_end_in_three_channels_is_refused_with_its_shape(
        self, shape: tuple[int, ...]
    ) -> None:
        says(
            lambda: graded(NEUTRAL, np.zeros(shape)),
            f"rgb must end in three channels, got shape {shape}",
        )

    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_a_nan_or_an_infinity_in_a_colour_is_refused(self, bad: float) -> None:
        with pytest.raises(ValueError, match=r"^rgb must hold finite numbers only, got "):
            graded(NEUTRAL, [[0.1, bad, 0.3]])

    @pytest.mark.parametrize(
        "junk", [None, "abc", [["a", "b", "c"]], [[True, False, True]], [[0.1, 0.2], [0.3]]]
    )
    def test_what_is_no_table_of_numbers_is_refused(self, junk: object) -> None:
        with pytest.raises(ValueError, match=r"^rgb must be an array of numbers, got "):
            graded(NEUTRAL, cast("ArrayLike", junk))

    @pytest.mark.parametrize("code", [-LARGEST_CODE, -5.0, -0.3, 1.3, 5.0, LARGEST_CODE])
    @pytest.mark.parametrize("name", GRADES)
    def test_codes_far_outside_the_cube_are_graded_without_a_warning_and_clipped(
        self, name: str, code: float
    ) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            out = graded(GRADES[name], colour(code, code, code))

        assert np.isfinite(out).all()
        assert out.min() >= 0.0
        assert out.max() <= 1.0

    @pytest.mark.parametrize("name", STRONGEST)
    def test_the_harshest_looks_stay_finite_at_every_corner_of_the_largest_codes(
        self, name: str
    ) -> None:
        corners = np.array(list(itertools.product([-LARGEST_CODE, LARGEST_CODE], repeat=3)))

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            out = graded(STRONGEST[name], corners)

        assert np.isfinite(out).all()
        assert out.min() >= 0.0
        assert out.max() <= 1.0

    @pytest.mark.parametrize("code", [16.001, -16.001, 50.0, 255.0, -255.0, 1e300, -1e300])
    def test_a_code_beyond_the_limit_is_refused_naming_the_largest_one(self, code: float) -> None:
        says(
            lambda: graded(NEUTRAL, colour(0.5, code, 0.2)),
            REFUSED_CODE.format(f"{abs(code):g}"),
        )

    def test_the_largest_code_of_a_whole_table_is_the_one_named(self) -> None:
        table = np.array([[0.1, 0.2, 0.3], [40.0, -90.0, 7.0], [0.5, 0.5, 20.0]])

        says(lambda: graded(NEUTRAL, table), REFUSED_CODE.format("90"))

    def test_picture_data_in_bytes_is_refused_and_not_graded_to_white(self) -> None:
        picture = np.array([[[0, 128, 255]]], dtype=np.uint8)

        says(lambda: graded(NEUTRAL, picture), REFUSED_CODE.format("255"))

    def test_the_look_that_was_given_is_the_look_that_is_applied(self) -> None:
        brighter = Look(contrast=1.5)

        assert LookCube(brighter).look is brighter


class TestLookCubeValidation:
    def test_the_default_size_is_thirty_three_points_a_side(self) -> None:
        assert DEFAULT_SIZE == 33
        assert LookCube(NEUTRAL).size == 33

    def test_the_limits_of_the_size_are_two_and_two_hundred_fifty_six(self) -> None:
        assert (MIN_SIZE, MAX_SIZE) == (2, 256)

    @pytest.mark.parametrize("size", [2, 3, 17, 33, 65, 129, 256])
    def test_a_size_inside_the_limits_is_accepted(self, size: int) -> None:
        assert LookCube(NEUTRAL, size).size == size

    @pytest.mark.parametrize("size", [1, 0, -1, -33])
    def test_a_cube_needs_at_least_two_points_a_side(self, size: int) -> None:
        with pytest.raises(ValueError, match=r"^size must be "):
            cube_of(size)

    def test_one_point_more_than_the_limit_is_refused_as_too_big(self) -> None:
        says(lambda: cube_of(257), "size must be at most 256, got 257")

    def test_a_size_that_would_need_petabytes_is_refused_before_anything_is_built(self) -> None:
        says(lambda: cube_of(10**9), "size must be at most 256, got 1000000000")

    def test_a_numpy_integer_over_the_limit_is_reported_as_a_plain_number(self) -> None:
        says(lambda: cube_of(np.int64(300)), "size must be at most 256, got 300")

    @pytest.mark.parametrize(
        "size", [2.0, 3.5, True, False, "33", None, [33], math.nan, math.inf], ids=repr
    )
    def test_a_size_that_is_not_a_whole_number_is_refused_and_named(self, size: object) -> None:
        with pytest.raises(ValueError, match=r"^size must be "):
            cube_of(size)

    def test_numpy_integers_are_taken_and_kept_as_plain_ints(self) -> None:
        cube = cube_of(np.int64(17))

        assert cube.size == 17
        assert type(cube.size) is int

    @pytest.mark.parametrize("look", [None, "contrast", {"contrast": 1.2}, 1.0], ids=repr)
    def test_the_look_has_to_be_a_look(self, look: object) -> None:
        says(lambda: LookCube(cast("Look", look)), f"look must be a Look, got {look!r}")

    def test_a_cube_cannot_be_changed_afterwards(self) -> None:
        with pytest.raises(FrozenInstanceError):
            LookCube(NEUTRAL, 5).size = 1  # type: ignore[misc]

    def test_a_copy_with_a_new_size_is_checked_again(self) -> None:
        assert replace(LookCube(NEUTRAL, 5), size=9).size == 9
        with pytest.raises(ValueError, match=r"^size must be "):
            replace(LookCube(NEUTRAL, 5), size=1)

    def test_cubes_with_the_same_look_and_size_are_equal(self) -> None:
        assert LookCube(GRADES["clean"], 5) == LookCube(GRADES["clean"], 5)
        assert LookCube(GRADES["clean"], 5) != LookCube(GRADES["clean"], 6)
        assert LookCube(GRADES["clean"], 5) != LookCube(GRADES["punchy"], 5)


class TestRender:
    # Red, green and blue are treated differently, so a swapped axis cannot go unseen.
    CHANNEL_LOOK = Look(contrast=1.3, warmth=0.2, saturation=1.5)

    def test_the_header_is_the_four_lines_resolve_reads(self) -> None:
        lines = LookCube(NEUTRAL, 4).render("a title").splitlines()

        assert lines[:4] == [
            'TITLE "a title"',
            "LUT_3D_SIZE 4",
            "DOMAIN_MIN 0 0 0",
            "DOMAIN_MAX 1 1 1",
        ]

    @pytest.mark.parametrize("size", SIZES)
    def test_there_is_one_line_per_point_after_the_header(self, size: int) -> None:
        lines = LookCube(GRADES["clean"], size).render("t").splitlines()

        assert len(lines) == 4 + size**3
        assert all(re.fullmatch(r"[01]\.\d{6}( [01]\.\d{6}){2}", row) for row in lines[4:])

    def test_the_text_ends_in_one_newline_and_has_no_carriage_return(self) -> None:
        text = LookCube(GRADES["clean"], 3).render("t")

        assert text.endswith("\n")
        assert not text.endswith("\n\n")
        assert "\r" not in text

    def test_no_value_is_written_as_a_negative_zero_or_with_an_exponent(self) -> None:
        for look in (*GRADES.values(), NEUTRAL, Look(contrast=2.0, shadow_extra=0.6)):
            body = "\n".join(LookCube(look, 9).render("t").splitlines()[4:])
            assert "-" not in body
            assert "e" not in body

    def test_the_numbers_are_the_lattice_rounded_to_six_decimals(self) -> None:
        cube = LookCube(GRADES["punchy"], 6)

        np.testing.assert_allclose(
            body_rows(cube.render("t")), cube.lattice(), atol=FILE_PRECISION, rtol=0
        )

    def test_the_red_index_changes_fastest_in_the_file(self) -> None:
        size, last = 4, 3
        cube = LookCube(self.CHANNEL_LOOK, size)
        rows = body_rows(cube.render("t"))

        for index in range(size**3):
            red, green, blue = index % size, index // size % size, index // size**2
            expected = cube.apply([red / last, green / last, blue / last])
            np.testing.assert_allclose(rows[index], expected, atol=FILE_PRECISION, rtol=0)
        assert not np.allclose(rows[1], rows[size**2][::-1], atol=1e-3)

    def test_the_same_look_renders_the_same_text_and_a_different_look_another(self) -> None:
        clean, punchy = GRADES["clean"], GRADES["punchy"]

        assert LookCube(clean, 5).render("t") == LookCube(clean, 5).render("t")
        assert LookCube(clean, 5).render("t") != LookCube(punchy, 5).render("t")

    def test_the_title_alone_decides_the_first_line(self) -> None:
        cube = LookCube(GRADES["clean"], 3)
        first, second = cube.render("one").splitlines(), cube.render("two").splitlines()

        assert first[0] != second[0]
        assert first[1:] == second[1:]

    def test_rendering_touches_no_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        LookCube(NEUTRAL, 3).render("t")

        assert list(tmp_path.iterdir()) == []


class TestTitle:
    @pytest.mark.parametrize(
        "title",
        ["look", "a title", " padded ", "0", "Look 2 (warm) - v1.2", "it's", "back\\slash", "#1"],
    )
    def test_a_plain_ascii_title_goes_into_the_first_line_as_it_is(self, title: str) -> None:
        assert LookCube(NEUTRAL, 2).render(title).splitlines()[0] == f'TITLE "{title}"'

    def test_a_long_title_is_no_problem(self) -> None:
        assert LookCube(NEUTRAL, 2).render("x" * 500).startswith(f'TITLE "{"x" * 500}"\n')

    @pytest.mark.parametrize(
        "title", ["", " ", "\t", "\n \t", NO_BREAK_SPACE, None, 3, b"x", ["a"]], ids=repr
    )
    def test_a_blank_title_or_one_that_is_no_text_is_refused_and_named(self, title: object) -> None:
        with pytest.raises(ValueError, match=r"^title must be "):
            LookCube(NEUTRAL, 2).render(cast("str", title))

    @pytest.mark.parametrize(
        "title",
        [
            "é",
            "взгляд",
            f"look{ZERO_WIDTH_SPACE}",
            f"look{NO_BREAK_SPACE}x",
            "日本語",
            "look \U0001f3ac",
            FULL_WIDTH_QUOTE,
        ],
        ids=repr,
    )
    def test_a_title_with_a_character_beyond_ascii_is_refused_and_named(self, title: str) -> None:
        says(
            lambda: LookCube(NEUTRAL, 2).render(title),
            f"title must be ASCII, as the file is written in ASCII, got {title!r}",
        )

    @pytest.mark.parametrize("title", ['"', 'a"b', '"quoted"', 'end"'])
    def test_a_double_quote_would_end_the_title_early_so_it_is_refused(self, title: str) -> None:
        says(
            lambda: LookCube(NEUTRAL, 2).render(title),
            f"title must not contain a double quote, got {title!r}",
        )

    @pytest.mark.parametrize(
        "title",
        [
            "a\nb",
            "a\rb",
            "a\r\nb",
            "line\n",
            "\nline",
            "a\x00b",
            "a\tb",
            "a\x0bb",
            "a\x0cb",
            "a\x1cb",
            "a\x7fb",
        ],
        ids=repr,
    )
    def test_a_line_break_or_control_character_would_corrupt_the_line_so_it_is_refused(
        self, title: str
    ) -> None:
        says(
            lambda: LookCube(NEUTRAL, 2).render(title),
            f"title must not contain a line break or control character, got {title!r}",
        )

    @pytest.mark.parametrize("title", ['bad "title"', "café", "two\nlines"], ids=repr)
    def test_a_refused_title_never_reaches_the_disk(self, tmp_path: Path, title: str) -> None:
        # The file is made exclusively and only after the title passed, so no empty file is left.
        with pytest.raises(ValueError, match=r"^title must "):
            LookCube(NEUTRAL, 2).write(tmp_path / "look.cube", title)

        assert list(tmp_path.iterdir()) == []


class TestWrite:
    def test_the_file_has_the_cube_header_and_one_row_per_lattice_point(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "look.cube"

        LookCube(NEUTRAL, size=4).write(target, "a title")

        lines = target.read_text(encoding="ascii").splitlines()
        assert lines[:4] == [
            'TITLE "a title"',
            "LUT_3D_SIZE 4",
            "DOMAIN_MIN 0 0 0",
            "DOMAIN_MAX 1 1 1",
        ]
        assert len(lines) == 4 + 4**3
        assert all(len(row.split()) == 3 for row in lines[4:])

    def test_the_text_a_cube_renders_is_exactly_what_it_writes(self, tmp_path: Path) -> None:
        cube = LookCube(GRADES["clean"], size=5)
        target = tmp_path / "look.cube"

        cube.write(target, "a title")

        assert target.read_bytes() == cube.render("a title").encode("ascii")

    def test_the_bytes_are_ascii_with_unix_line_ends_on_every_platform(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "look.cube"

        LookCube(GRADES["punchy"], 3).write(target, "t")

        data = target.read_bytes()
        assert data.isascii()
        assert b"\r" not in data
        assert data.count(b"\n") == 4 + 27

    def test_the_file_written_reads_back_to_the_lattice_of_the_cube(self, tmp_path: Path) -> None:
        cube = LookCube(GRADES["punchy"], 6)
        target = tmp_path / "look.cube"

        cube.write(target, "t")

        np.testing.assert_allclose(
            body_rows(target.read_text(encoding="ascii")),
            cube.lattice(),
            atol=FILE_PRECISION,
            rtol=0,
        )

    def test_a_name_with_spaces_or_beyond_ascii_is_fine_while_the_title_is_plain(
        self, tmp_path: Path
    ) -> None:
        names = ["my look.cube", "взгляд.cube", "look"]
        for name in names:
            LookCube(NEUTRAL, 2).write(tmp_path / name, "look")

        assert sorted(path.name for path in tmp_path.iterdir()) == sorted(names)

    def test_a_relative_path_is_written_in_the_working_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        LookCube(NEUTRAL, 2).write(Path("here.cube"), "t")

        assert (tmp_path / "here.cube").is_file()

    def test_one_log_line_says_what_was_written(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        target = tmp_path / "look.cube"

        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            LookCube(NEUTRAL, 4).write(target, "t")

        records = [record for record in caplog.records if record.name == LOGGER]
        assert [(r.levelno, r.getMessage()) for r in records] == [
            (logging.INFO, f"wrote {target} (4 points per side)")
        ]


class TestWriteRefusals:
    def test_an_existing_file_is_never_overwritten_and_the_refusal_says_so(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "look.cube"
        target.write_text("keep me")

        message = re.escape(f"{target} already exists and was not touched")
        with pytest.raises(FileExistsError, match=f"^{message}$"):
            LookCube(NEUTRAL, size=3).write(target, "x")

        assert target.read_text() == "keep me"

    def test_an_empty_file_that_exists_is_just_as_untouchable(self, tmp_path: Path) -> None:
        target = tmp_path / "look.cube"
        target.touch()

        with pytest.raises(FileExistsError):
            LookCube(NEUTRAL, 3).write(target, "x")

        assert target.read_bytes() == b""

    def test_the_refusal_is_chained_to_the_error_of_the_operating_system(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "look.cube"
        target.touch()

        with pytest.raises(FileExistsError) as caught:
            LookCube(NEUTRAL, 3).write(target, "x")

        assert isinstance(caught.value.__cause__, FileExistsError)

    def test_a_second_write_to_the_same_path_is_refused_and_the_first_stays(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "look.cube"
        LookCube(GRADES["clean"], 3).write(target, "first")

        with pytest.raises(FileExistsError):
            LookCube(GRADES["punchy"], 3).write(target, "second")

        assert target.read_text().startswith('TITLE "first"')

    def test_a_folder_in_the_way_is_refused_and_left_as_it_is(self, tmp_path: Path) -> None:
        target = tmp_path / "look.cube"
        target.mkdir()
        (target / "inside.txt").write_text("keep me")

        with pytest.raises(FileExistsError, match="already exists and was not touched"):
            LookCube(NEUTRAL, 3).write(target, "x")

        assert (target / "inside.txt").read_text() == "keep me"

    def test_a_dangling_link_counts_as_existing_and_its_target_is_not_created(
        self, tmp_path: Path
    ) -> None:
        target, behind = tmp_path / "look.cube", tmp_path / "nowhere.cube"
        target.symlink_to(behind)

        with pytest.raises(FileExistsError):
            LookCube(NEUTRAL, 3).write(target, "x")

        assert not behind.exists()

    def test_a_file_that_appears_while_the_cube_is_computed_is_not_overwritten(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A check made before the work would pass here; only creating the file exclusively holds.
        target = tmp_path / "look.cube"
        real_render = LookCube.render

        def render_while_another_run_writes(cube: LookCube, title: str) -> str:
            text = real_render(cube, title)
            target.write_text("another run was here first")
            return text

        monkeypatch.setattr(LookCube, "render", render_while_another_run_writes)

        with pytest.raises(FileExistsError, match="was not touched"):
            LookCube(NEUTRAL, 3).write(target, "x")

        assert target.read_text() == "another run was here first"

    def test_a_missing_folder_is_named_and_not_created(self, tmp_path: Path) -> None:
        missing = tmp_path / "no" / "such"

        with pytest.raises(FileNotFoundError) as caught:
            LookCube(NEUTRAL, 3).write(missing / "look.cube", "x")

        assert str(caught.value) == (
            f"{missing} is not an existing folder, so look.cube cannot be written there"
        )
        assert not (tmp_path / "no").exists()

    def test_a_file_where_the_folder_should_be_is_refused_like_a_missing_folder(
        self, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("keep me")

        with pytest.raises(FileNotFoundError, match="is not an existing folder"):
            LookCube(NEUTRAL, 3).write(blocker / "look.cube", "x")

        assert blocker.read_text() == "keep me"

    def test_a_read_only_folder_is_refused_by_the_system_and_stays_empty(
        self, read_only_folder: Path
    ) -> None:
        with pytest.raises(PermissionError):
            LookCube(NEUTRAL, 3).write(read_only_folder / "look.cube", "x")

        assert list(read_only_folder.iterdir()) == []

    @pytest.mark.parametrize("path", ["look.cube", None, 3, ["look.cube"]], ids=repr)
    def test_a_path_that_is_not_a_path_is_refused_and_named(self, path: object) -> None:
        says(
            lambda: LookCube(NEUTRAL, 3).write(cast("Path", path), "x"),
            f"path must be a pathlib.Path, got {path!r}",
        )

    def test_nothing_is_logged_for_a_file_that_was_not_written(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        target = tmp_path / "look.cube"
        target.touch()

        with caplog.at_level(logging.DEBUG, logger=LOGGER), pytest.raises(FileExistsError):
            LookCube(NEUTRAL, 3).write(target, "x")

        assert [record for record in caplog.records if record.name == LOGGER] == []


class TestPinnedGrades:
    """The first version of these formulas made these colours; a refactor must not move them."""

    @pytest.mark.parametrize("name", PINNED)
    def test_ten_probe_colours_come_out_as_they_always_did(self, name: str) -> None:
        np.testing.assert_allclose(graded(GRADES[name], PROBES), PINNED[name], atol=2e-10, rtol=0)
