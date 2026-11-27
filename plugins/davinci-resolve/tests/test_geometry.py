"""A pixel box: its edges, the sizes derived from them and what it holds."""

from __future__ import annotations

import math
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace

import pytest
from dvrkit.geometry import Rect


@pytest.fixture
def outer() -> Rect:
    return Rect(0, 0, 100, 100)


class TestConstruction:
    def test_the_edges_are_left_top_right_bottom_in_that_order(self) -> None:
        box = Rect(1, 2, 3, 4)
        assert (box.x0, box.y0, box.x1, box.y1) == (1, 2, 3, 4)

    def test_the_edges_can_be_given_by_name(self) -> None:
        assert Rect(y1=4, x1=3, y0=2, x0=1) == Rect(1, 2, 3, 4)

    def test_boxes_are_equal_when_their_edges_are_whatever_the_number_type(self) -> None:
        assert Rect(1, 2, 3, 4) == Rect(1.0, 2.0, 3.0, 4.0)
        assert hash(Rect(1, 2, 3, 4)) == hash(Rect(1.0, 2.0, 3.0, 4.0))

    @pytest.mark.parametrize("edge", ["x0", "y0", "x1", "y1"])
    def test_a_box_differs_from_another_in_any_single_edge(self, edge: str) -> None:
        box = Rect(1, 2, 3, 4)
        assert replace(box, **{edge: getattr(box, edge) + 1}) != box

    def test_a_box_cannot_be_changed_once_made(self) -> None:
        box = Rect(1, 2, 3, 4)
        with pytest.raises(FrozenInstanceError):
            box.x0 = 9  # type: ignore[misc]
        assert box == Rect(1, 2, 3, 4)

    def test_a_box_can_be_a_set_member_and_a_dict_key(self) -> None:
        seen = {Rect(1, 2, 3, 4): "line", Rect(1, 2, 3, 5): "other"}
        assert seen[Rect(1.0, 2.0, 3.0, 4.0)] == "line"
        assert len({Rect(1, 2, 3, 4), Rect(1, 2, 3, 4)}) == 1

    def test_edges_are_kept_as_given_even_when_they_run_backwards(self) -> None:
        box = Rect(10, 8, 2, 4)
        assert (box.x0, box.y0, box.x1, box.y1) == (10, 8, 2, 4)


class TestSizeAndCenter:
    @pytest.mark.parametrize(
        ("box", "width", "height", "center"),
        [
            pytest.param(Rect(10, 20, 50, 100), 40, 80, (30.0, 60.0), id="wider-than-it-starts"),
            pytest.param(Rect(0, 0, 10, 2), 10, 2, (5.0, 1.0), id="not-square"),
            pytest.param(Rect(0, 0, 3, 3), 3, 3, (1.5, 1.5), id="odd-sides-center-on-a-half"),
            pytest.param(Rect(0, 0, 1, 1), 1, 1, (0.5, 0.5), id="one-pixel"),
            pytest.param(Rect(-10, -20, 10, 20), 20, 40, (0.0, 0.0), id="around-the-origin"),
            pytest.param(Rect(0.5, 1.5, 2.5, 5.5), 2.0, 4.0, (1.5, 3.5), id="fractional"),
            pytest.param(Rect(5, 5, 5, 10), 0, 5, (5.0, 7.5), id="no-width"),
            pytest.param(Rect(5, 5, 9, 5), 4, 0, (7.0, 5.0), id="no-height"),
            pytest.param(Rect(3, 4, 3, 4), 0, 0, (3.0, 4.0), id="a-point"),
            pytest.param(Rect(10, 8, 2, 4), -8, -4, (6.0, 6.0), id="backwards"),
        ],
    )
    def test_width_height_and_center_follow_from_the_edges(
        self, box: Rect, width: float, height: float, center: tuple[float, float]
    ) -> None:
        assert box.width == width
        assert box.height == height
        assert box.center == center

    def test_the_center_is_x_then_y(self) -> None:
        x, y = Rect(0, 0, 10, 2).center
        assert (x, y) == (5.0, 1.0)

    def test_the_center_is_not_rounded_to_whole_pixels(self) -> None:
        assert Rect(0, 0, 1, 1).center == (0.5, 0.5)

    def test_a_box_of_nan_edges_has_a_nan_size(self) -> None:
        box = Rect(math.nan, 0, 10, 10)
        assert math.isnan(box.width)
        assert box.height == 10


# Each case keeps the other three edges well inside `outer`, so one comparison decides.
EDGE_CASES = [
    pytest.param(Rect(0, 10, 90, 90), True, id="touches-left"),
    pytest.param(Rect(-1, 10, 90, 90), False, id="one-past-left"),
    pytest.param(Rect(10, 0, 90, 90), True, id="touches-top"),
    pytest.param(Rect(10, -1, 90, 90), False, id="one-past-top"),
    pytest.param(Rect(10, 10, 100, 90), True, id="touches-right"),
    pytest.param(Rect(10, 10, 101, 90), False, id="one-past-right"),
    pytest.param(Rect(10, 10, 90, 100), True, id="touches-bottom"),
    pytest.param(Rect(10, 10, 90, 101), False, id="one-past-bottom"),
    pytest.param(Rect(0.5, 0.5, 99.5, 99.5), True, id="fractional-inside"),
    pytest.param(Rect(-0.5, 10, 90, 90), False, id="half-a-pixel-past-left"),
]


class TestContains:
    def test_a_box_holds_itself(self, outer: Rect) -> None:
        assert outer.contains(outer)

    def test_a_box_holds_one_well_inside_it(self, outer: Rect) -> None:
        assert outer.contains(Rect(10, 10, 90, 90))

    @pytest.mark.parametrize(("inner", "expected"), EDGE_CASES)
    def test_a_shared_edge_is_inside_and_one_pixel_past_it_is_not(
        self, outer: Rect, inner: Rect, expected: bool
    ) -> None:
        assert outer.contains(inner) is expected

    def test_a_bigger_box_is_not_held_by_a_smaller_one(self, outer: Rect) -> None:
        inner = Rect(10, 10, 90, 90)
        assert not inner.contains(outer)

    def test_holding_is_a_one_way_relation(self, outer: Rect) -> None:
        inner = Rect(10, 10, 90, 90)
        assert outer.contains(inner)
        assert not inner.contains(outer)

    @pytest.mark.parametrize(
        "other",
        [
            pytest.param(Rect(100, 0, 200, 100), id="touching-on-the-right"),
            pytest.param(Rect(0, 100, 100, 200), id="touching-below"),
            pytest.param(Rect(-100, 0, 0, 100), id="touching-on-the-left"),
            pytest.param(Rect(0, -100, 100, 0), id="touching-above"),
            pytest.param(Rect(150, 150, 250, 250), id="far-away"),
            pytest.param(Rect(-100, -100, -10, -10), id="far-before-the-origin"),
        ],
    )
    def test_a_box_that_only_touches_or_misses_is_not_held(self, outer: Rect, other: Rect) -> None:
        assert not outer.contains(other)
        assert not other.contains(outer)

    @pytest.mark.parametrize(
        "other",
        [
            pytest.param(Rect(50, 50, 150, 150), id="over-a-corner"),
            pytest.param(Rect(-50, 25, 50, 75), id="over-the-left-side"),
            pytest.param(Rect(25, 50, 75, 150), id="over-the-bottom-side"),
        ],
    )
    def test_boxes_that_overlap_without_nesting_hold_neither_the_other(
        self, outer: Rect, other: Rect
    ) -> None:
        assert not outer.contains(other)
        assert not other.contains(outer)

    @pytest.mark.parametrize(
        ("holder", "held", "expected"),
        [
            pytest.param(Rect(0, 0, 10, 10), Rect(5, 5, 5, 5), True, id="point-inside"),
            pytest.param(Rect(0, 0, 10, 10), Rect(10, 10, 10, 10), True, id="point-on-the-corner"),
            pytest.param(Rect(0, 0, 10, 10), Rect(11, 5, 11, 5), False, id="point-outside"),
            pytest.param(Rect(5, 0, 5, 10), Rect(5, 2, 5, 8), True, id="line-holds-a-line"),
            pytest.param(Rect(5, 0, 5, 10), Rect(4, 2, 5, 8), False, id="line-holds-no-width"),
            pytest.param(Rect(5, 5, 5, 5), Rect(5, 5, 5, 5), True, id="point-holds-itself"),
            pytest.param(Rect(5, 5, 5, 5), Rect(5, 5, 6, 6), False, id="point-holds-no-area"),
            pytest.param(Rect(10, 0, 0, 10), Rect(5, 2, 5, 8), False, id="backwards-holds-none"),
            pytest.param(Rect(10, 0, 0, 10), Rect(10, 0, 0, 10), True, id="backwards-holds-itself"),
            pytest.param(Rect(0, 0, 10, 10), Rect(8, 0, 2, 10), True, id="holds-a-backwards-one"),
        ],
    )
    def test_boxes_without_area_are_compared_by_their_edges_alone(
        self, holder: Rect, held: Rect, expected: bool
    ) -> None:
        assert holder.contains(held) is expected

    @pytest.mark.parametrize(
        "other",
        [
            pytest.param(None, id="none-as-the-bounds-of-an-empty-mask-would-be"),
            pytest.param((10, 10, 90, 90), id="the-four-edges-in-a-tuple"),
            pytest.param(SimpleNamespace(x0=10, y0=10, x1=90, y1=90), id="a-look-alike"),
            pytest.param(5, id="a-number"),
        ],
    )
    def test_anything_but_a_rect_is_refused_and_its_type_named(
        self, outer: Rect, other: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"another Rect, got {type(other).__name__}$"):
            outer.contains(other)  # type: ignore[arg-type]

    def test_a_subclass_of_rect_is_a_rect_too(self, outer: Rect) -> None:
        class Frame(Rect):
            pass

        assert outer.contains(Frame(10, 10, 90, 90))

    @pytest.mark.parametrize("edge", ["x0", "y0", "x1", "y1"])
    def test_a_box_with_a_nan_edge_is_held_by_nothing(self, outer: Rect, edge: str) -> None:
        assert not outer.contains(replace(Rect(10, 10, 90, 90), **{edge: math.nan}))

    def test_a_box_with_a_nan_edge_holds_nothing(self, outer: Rect) -> None:
        assert not Rect(math.nan, 0, 100, 100).contains(outer)

    def test_holding_does_not_change_either_box(self, outer: Rect) -> None:
        inner = Rect(10, 10, 90, 90)
        outer.contains(inner)
        assert outer == Rect(0, 0, 100, 100)
        assert inner == Rect(10, 10, 90, 90)
