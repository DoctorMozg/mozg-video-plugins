"""The arithmetic of a clip plan: the fewest clips that hold some beats in some whole seconds."""

from __future__ import annotations

from itertools import product

import pytest
from dramakit.clip_plan_split import (
    SplitClip,
    SplitLimits,
    Stretch,
    shares,
    split_stretch,
)

SEEDANCE = SplitLimits(shortest_s=4, longest_s=30, beat_price_s=4)


def lengths(beats: int, seconds: int, limits: SplitLimits = SEEDANCE) -> list[int]:
    return [clip.length_s for clip in split_stretch(beats, seconds, limits).clips]


def beat_counts(beats: int, seconds: int, limits: SplitLimits = SEEDANCE) -> list[int]:
    return [clip.beats for clip in split_stretch(beats, seconds, limits).clips]


def broken_rules(stretch: Stretch, beats: int, seconds: int, limits: SplitLimits) -> list[str]:
    """The rules of a plan that this stretch breaks, named; none when it keeps them all."""
    clips = stretch.clips
    counts = [clip.beats for clip in clips]
    fewer = len(clips) - 1
    checks = {
        "a clip outside the window": all(
            limits.shortest_s <= clip.length_s <= limits.longest_s for clip in clips
        ),
        "a clip with more beats than its length holds": all(
            clip.beats * limits.beat_price_s <= clip.length_s + 1e-9 for clip in clips
        ),
        "beats lost or made up": sum(counts) == beats,
        "beats shared unevenly": max(counts, default=0) - min(counts, default=0) <= 1,
        "seconds neither filled nor short": stretch.length_s == max(seconds, stretch.needed_s),
        "more clips than the fewest": not clips
        or fewer * limits.longest_s < seconds
        or fewer * limits.beats_per_clip < beats,
    }
    return [rule for rule, kept in checks.items() if not kept]


class TestLimits:
    def test_the_longest_clip_holds_its_length_divided_by_the_price_rounded_down(self) -> None:
        assert SEEDANCE.beats_per_clip == 7

    def test_a_division_that_lands_a_hair_under_a_whole_number_still_gives_it(self) -> None:
        assert SplitLimits(4, 33, 1.1).beats_per_clip == 30

    @pytest.mark.parametrize(
        ("shortest", "longest", "price", "why"),
        [
            (0, 30, 4, "the shortest clip must be a whole number, 1 or more, got 0"),
            (4.5, 30, 4, "the shortest clip must be a whole number, 1 or more, got 4.5"),
            (4, 3, 4, "the longest clip must be a whole number, 4 or more, got 3"),
            (4, 30.5, 4, "the longest clip must be a whole number, 4 or more, got 30.5"),
            (4, 30, 0, "the beat price must be a positive number, got 0"),
            (4, 30, -1, "the beat price must be a positive number, got -1"),
            (4, 30, 31, "a beat costs 31 s, more than the longest clip of 30 s"),
        ],
    )
    def test_limits_that_make_no_plan_are_refused(
        self, shortest: float, longest: float, price: float, why: str
    ) -> None:
        with pytest.raises(ValueError, match=why):
            SplitLimits(shortest, longest, price)  # type: ignore[arg-type]

    def test_a_beat_may_cost_as_much_as_the_longest_clip(self) -> None:
        assert SplitLimits(4, 30, 30).beats_per_clip == 1


class TestFewestClips:
    @pytest.mark.parametrize(
        ("beats", "seconds", "expected"),
        [
            (0, 0, 1),
            (1, 4, 1),
            (7, 30, 1),
            (8, 30, 2),
            (7, 31, 2),
            (0, 60, 2),
            (0, 61, 3),
            (14, 10, 2),
            (15, 10, 3),
            (7000, 60, 1000),
            (7001, 60, 1001),
        ],
    )
    def test_the_clips_are_as_many_as_the_beats_or_the_seconds_call_for(
        self, beats: int, seconds: int, expected: int
    ) -> None:
        assert SEEDANCE.fewest_clips(beats, seconds) == expected

    @pytest.mark.parametrize(
        ("beats", "seconds", "why"),
        [
            (-1, 10, "beats must be a whole number, 0 or more, got -1"),
            (2.5, 10, "beats must be a whole number, 0 or more, got 2.5"),
            (3, -1, "seconds must be a whole number, 0 or more, got -1"),
            (3, True, "seconds must be a whole number, 0 or more, got True"),
        ],
    )
    def test_beats_or_seconds_that_are_not_counts_are_refused(
        self, beats: object, seconds: object, why: str
    ) -> None:
        with pytest.raises(ValueError, match=why):
            SEEDANCE.fewest_clips(beats, seconds)  # type: ignore[arg-type]

    @pytest.mark.parametrize(("beats", "seconds"), [(3, 12), (9, 40), (0, 61), (22, 15)])
    def test_a_split_has_exactly_that_many_clips(self, beats: int, seconds: int) -> None:
        assert len(split_stretch(beats, seconds, SEEDANCE).clips) == SEEDANCE.fewest_clips(
            beats, seconds
        )


class TestSplit:
    @pytest.mark.parametrize(
        ("beats", "seconds", "expected"),
        [
            (3, 12, [12]),
            (1, 4, [4]),
            (0, 10, [10]),
            (0, 4, [4]),
            (0, 30, [30]),
            (7, 30, [30]),
            (7, 28, [28]),
            (2, 29, [29]),
        ],
    )
    def test_a_stretch_that_fits_one_clip_is_one_clip(
        self, beats: int, seconds: int, expected: list[int]
    ) -> None:
        assert lengths(beats, seconds) == expected

    @pytest.mark.parametrize(
        ("beats", "seconds", "expected"),
        [
            (0, 31, [16, 15]),
            (0, 61, [21, 20, 20]),
            (0, 90, [30, 30, 30]),
            (0, 60, [30, 30]),
            (8, 32, [16, 16]),
            (8, 40, [20, 20]),
            (9, 40, [20, 20]),
            (9, 37, [20, 17]),
            (10, 100, [25, 25, 25, 25]),
        ],
    )
    def test_a_longer_stretch_is_cut_into_the_fewest_clips_as_even_as_the_beats_allow(
        self, beats: int, seconds: int, expected: list[int]
    ) -> None:
        assert lengths(beats, seconds) == expected

    def test_beats_that_two_clips_cannot_hold_make_a_third_though_the_time_fits_two(self) -> None:
        assert (lengths(15, 60), beat_counts(15, 60)) == ([20, 20, 20], [5, 5, 5])

    def test_the_beats_are_shared_as_evenly_as_whole_beats_can_be_with_the_larger_share_first(
        self,
    ) -> None:
        assert beat_counts(9, 40) == [5, 4]

    def test_a_clip_never_has_fewer_seconds_than_its_beats_cost(self) -> None:
        assert (lengths(9, 37), beat_counts(9, 37)) == ([20, 17], [5, 4])

    def test_no_beats_and_no_seconds_need_no_clip(self) -> None:
        assert split_stretch(0, 0, SEEDANCE) == Stretch((), 0, 0)

    def test_seconds_with_no_beats_are_still_covered_by_clips(self) -> None:
        stretch = split_stretch(0, 10, SEEDANCE)

        assert stretch.clips == (SplitClip(10, 0),)

    def test_beats_with_no_seconds_take_the_seconds_they_cost(self) -> None:
        stretch = split_stretch(2, 0, SEEDANCE)

        assert (stretch.clips, stretch.short_s) == ((SplitClip(8, 2),), 8)


class TestShort:
    @pytest.mark.parametrize(
        ("beats", "seconds", "length", "short"),
        [
            (1, 3, 4, 1),
            (0, 3, 4, 1),
            (3, 7, 12, 5),
            (20, 40, 80, 40),
            (1, 4, 4, 0),
            (3, 12, 12, 0),
            (3, 13, 13, 0),
        ],
    )
    def test_a_stretch_too_short_for_its_beats_takes_what_they_cost_and_says_by_how_much(
        self, beats: int, seconds: int, length: int, short: int
    ) -> None:
        stretch = split_stretch(beats, seconds, SEEDANCE)

        assert (stretch.length_s, stretch.short_s) == (length, short)

    def test_the_least_lengths_are_kept_when_there_is_no_time_to_spare(self) -> None:
        assert lengths(20, 40) == [28, 28, 24]

    def test_a_stretch_with_exactly_enough_seconds_lacks_none(self) -> None:
        stretch = split_stretch(8, 32, SEEDANCE)

        assert (stretch.needed_s, stretch.short_s) == (32, 0)


class TestPrices:
    def test_a_price_that_is_not_whole_rounds_each_clip_up_to_a_whole_second(self) -> None:
        limits = SplitLimits(4, 30, 2.5)

        assert (lengths(5, 12, limits), lengths(5, 13, limits)) == ([13], [13])

    def test_a_price_below_a_second_allows_many_beats_to_a_clip(self) -> None:
        limits = SplitLimits(1, 10, 0.5)

        assert (limits.beats_per_clip, lengths(20, 10, limits)) == (20, [10])

    def test_a_product_that_lands_a_hair_over_a_whole_number_is_not_rounded_up(self) -> None:
        limits = SplitLimits(4, 60, 2.2)

        assert lengths(25, 55, limits) == [55]

    def test_a_shortest_clip_of_one_second_is_allowed(self) -> None:
        limits = SplitLimits(1, 5, 1)

        assert lengths(0, 11, limits) == [4, 4, 3]


class TestRules:
    @pytest.mark.parametrize(
        ("beats", "seconds"),
        list(
            product(
                (0, 1, 2, 3, 5, 7, 8, 9, 14, 15, 21),
                (0, 1, 3, 4, 5, 11, 12, 28, 30, 31, 33, 60, 61, 90, 91, 120),
            )
        ),
    )
    def test_every_stretch_keeps_the_rules_of_the_window_and_the_price(
        self, beats: int, seconds: int
    ) -> None:
        assert broken_rules(split_stretch(beats, seconds, SEEDANCE), beats, seconds, SEEDANCE) == []

    @pytest.mark.parametrize(
        ("beats", "seconds"), list(product((0, 1, 4, 7, 10, 25), (0, 3, 9, 10, 25, 50, 64, 100)))
    )
    def test_the_rules_hold_for_another_window_and_a_price_that_is_not_whole(
        self, beats: int, seconds: int
    ) -> None:
        limits = SplitLimits(shortest_s=2, longest_s=12, beat_price_s=2.5)

        assert broken_rules(split_stretch(beats, seconds, limits), beats, seconds, limits) == []

    def test_the_same_stretch_gives_the_same_plan(self) -> None:
        assert split_stretch(9, 41, SEEDANCE) == split_stretch(9, 41, SEEDANCE)


class TestInput:
    @pytest.mark.parametrize(
        ("beats", "seconds", "why"),
        [
            (-1, 10, "beats must be a whole number, 0 or more, got -1"),
            (1.5, 10, "beats must be a whole number, 0 or more, got 1.5"),
            (True, 10, "beats must be a whole number, 0 or more, got True"),
            (3, -1, "seconds must be a whole number, 0 or more, got -1"),
            (3, 10.5, "seconds must be a whole number, 0 or more, got 10.5"),
            (3, "10", "seconds must be a whole number, 0 or more, got '10'"),
        ],
    )
    def test_beats_or_seconds_that_are_not_counts_are_refused(
        self, beats: object, seconds: object, why: str
    ) -> None:
        with pytest.raises(ValueError, match=why):
            split_stretch(beats, seconds, SEEDANCE)  # type: ignore[arg-type]


class TestShares:
    @pytest.mark.parametrize(
        ("total", "count", "expected"),
        [
            (10, 3, [4, 3, 3]),
            (9, 3, [3, 3, 3]),
            (0, 3, [0, 0, 0]),
            (2, 5, [1, 1, 0, 0, 0]),
            (7, 1, [7]),
        ],
    )
    def test_a_total_is_shared_with_the_larger_parts_first(
        self, total: int, count: int, expected: list[int]
    ) -> None:
        assert shares(total, count) == expected

    @pytest.mark.parametrize(
        ("total", "count", "why"),
        [
            (-1, 3, "total must be a whole number, 0 or more, got -1"),
            (1.5, 3, "total must be a whole number, 0 or more, got 1.5"),
            (4, 0, "count must be a whole number, 1 or more, got 0"),
        ],
    )
    def test_a_total_or_count_that_cannot_be_shared_is_refused(
        self, total: float, count: int, why: str
    ) -> None:
        with pytest.raises(ValueError, match=why):
            shares(total, count)  # type: ignore[arg-type]
