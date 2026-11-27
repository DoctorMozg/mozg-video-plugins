"""Size pairs: which are asked, how far off a drawn ratio is, and how the repair says it."""

from __future__ import annotations

import math
import re

import pytest
from falkit.judge_scale import (
    CRITICAL_OFF,
    MAJOR_OFF,
    MAX_SCALE_PAIRS,
    PairScope,
    ScalePair,
    Sized,
    frame_span_cm,
    off_by,
    pairs_of,
    repair_sentence,
    require_ratio,
    severity_of,
    share_words,
    times_words,
)
from falkit.plan_shows import Axis, RequestShows, ShownPerson, ShownProp

MARA = ShownPerson("Mara", height_cm=170)
SHARD = ShownProp("tall mirror shard", size_cm=60, size_axis="height")
BAT = ShownProp("bat", size_cm=84, size_axis="length")
LAMP = ShownProp("lamp", size_cm=40, size_axis="height")
UNSIZED = ShownProp("rope")
BIG = ShownProp("sedan", size_cm=520, size_axis="length")
LUNCHBOX = ShownProp("lunchbox", size_cm=25, size_axis="length")


def shows(
    *, people: tuple[ShownPerson, ...] = (), props: tuple[ShownProp, ...] = ()
) -> RequestShows:
    return RequestShows(people=people, props=props)


def pair_names(found: object) -> list[tuple[str, str]]:
    assert hasattr(found, "pairs")
    return [(p.target.name, p.anchor.name) for p in found.pairs]


class TestWhichPairsAreAsked:
    def test_each_sized_prop_is_set_against_the_first_person_with_a_height(self) -> None:
        found = pairs_of(shows(people=(MARA,), props=(SHARD,)))

        [pair] = found.pairs
        assert (pair.target.name, pair.anchor.name) == ("tall mirror shard", "Mara")
        assert pair.anchor.person
        assert pair.expected == pytest.approx(60 / 170)

    def test_a_person_without_a_height_is_passed_over_for_the_next(self) -> None:
        found = pairs_of(shows(people=(ShownPerson("Ilya"), MARA), props=(SHARD,)))

        assert pair_names(found) == [("tall mirror shard", "Mara")]

    def test_the_smaller_of_two_props_is_the_target(self) -> None:
        found = pairs_of(shows(props=(BAT, SHARD)))

        [pair] = found.pairs
        assert (pair.target.name, pair.anchor.name) == ("tall mirror shard", "bat")
        assert pair.expected == pytest.approx(60 / 84)

    def test_props_of_the_same_size_keep_the_order_they_were_listed_in(self) -> None:
        twin = ShownProp("twin", size_cm=60, size_axis="length")

        found = pairs_of(shows(props=(SHARD, twin)))

        assert pair_names(found) == [("tall mirror shard", "twin")]

    def test_props_bound_to_a_person_are_not_also_set_against_each_other(self) -> None:
        found = pairs_of(shows(people=(MARA,), props=(SHARD, BAT)))

        assert pair_names(found) == [("tall mirror shard", "Mara"), ("bat", "Mara")]

    def test_a_person_without_a_height_binds_nothing_so_the_props_are_paired(self) -> None:
        found = pairs_of(shows(people=(ShownPerson("Ilya"),), props=(SHARD, BAT)))

        assert pair_names(found) == [("tall mirror shard", "bat")]

    def test_a_prop_without_a_size_is_in_no_pair_beside_a_person(self) -> None:
        found = pairs_of(shows(people=(MARA,), props=(SHARD, UNSIZED, BAT)))

        assert pair_names(found) == [("tall mirror shard", "Mara"), ("bat", "Mara")]

    def test_with_no_person_only_the_props_are_paired(self) -> None:
        found = pairs_of(shows(props=(SHARD, BAT, LAMP)))

        assert pair_names(found) == [
            ("tall mirror shard", "bat"),
            ("lamp", "tall mirror shard"),
            ("lamp", "bat"),
        ]

    @pytest.mark.parametrize(
        "given",
        [
            shows(),
            shows(people=(MARA,)),
            shows(props=(SHARD,)),
            shows(people=(ShownPerson("Ilya"),), props=(SHARD,)),
            shows(people=(MARA,), props=(UNSIZED,)),
        ],
        ids=["nothing", "one person", "one prop", "no height", "no size"],
    )
    def test_nothing_is_asked_when_no_two_things_have_sizes(self, given: RequestShows) -> None:
        assert pairs_of(given).pairs == ()

    def test_a_shows_with_no_people_key_asks_nothing_of_people(self) -> None:
        found = pairs_of(RequestShows(props=(SHARD, BAT)))

        assert len(found.pairs) == 1

    def test_the_cap_cuts_the_list_and_says_how_many_it_left_out(self) -> None:
        props = tuple(ShownProp(f"p{n}", size_cm=10 + n, size_axis="height") for n in range(5))

        found = pairs_of(shows(props=props), limit=4)

        assert len(found.pairs) == 4
        assert found.left_out == 10 - 4

    def test_a_person_gives_one_pair_to_each_prop_and_the_cap_cuts_them_too(self) -> None:
        props = tuple(ShownProp(f"p{n}", size_cm=10 + n, size_axis="height") for n in range(5))

        found = pairs_of(shows(people=(MARA,), props=props), limit=4)

        assert {p.anchor.name for p in found.pairs} == {"Mara"}
        assert (len(found.pairs), found.left_out) == (4, 1)

    def test_a_list_exactly_as_long_as_the_cap_leaves_nothing_out(self) -> None:
        props = tuple(ShownProp(f"p{n}", size_cm=10 + n, size_axis="height") for n in range(4))

        found = pairs_of(shows(props=props), limit=6)

        assert (len(found.pairs), found.left_out) == (6, 0)

    def test_the_default_cap_is_the_shipped_one(self) -> None:
        props = tuple(ShownProp(f"p{n}", size_cm=10 + n, size_axis="height") for n in range(9))

        assert len(pairs_of(shows(people=(MARA,), props=props)).pairs) == MAX_SCALE_PAIRS

    @pytest.mark.parametrize("limit", [0, -1])
    def test_a_cap_below_one_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match="limit must be at least 1"):
            pairs_of(shows(), limit=limit)

    def test_something_that_is_not_a_shows_is_refused(self) -> None:
        with pytest.raises(ValueError, match="shows must be RequestShows"):
            pairs_of({"props": []})  # type: ignore[arg-type]


class TestWhereBothOfAPairCanBeSeen:
    @pytest.mark.parametrize(
        ("size", "insert", "cut"),
        [
            ("extreme close-up", False, True),
            ("medium close-up", False, True),
            ("wide", False, False),
            ("medium", False, False),
            (None, False, False),
            (None, True, True),
            ("wide", True, False),
        ],
    )
    def test_the_stated_size_tells_whether_a_big_prop_is_cut_off(
        self, size: str | None, insert: bool, cut: bool
    ) -> None:
        span = frame_span_cm(size, insert)

        assert BIG.size_cm is not None
        assert (span is not None and BIG.size_cm > span) is cut

    def test_a_pair_is_left_out_with_the_reason_when_the_framing_cuts_the_prop_off(self) -> None:
        found = pairs_of(shows(people=(MARA,), props=(BIG,)), scope=PairScope(60, "close-up"))

        assert found.pairs == ()
        assert found.unasked == (
            "no size question for the sedan against Mara: "
            "the planned framing, a close-up shot, cuts the sedan off",
        )

    @pytest.mark.parametrize("span", [30, 60, 120])
    def test_a_person_is_never_cut_off_so_a_small_prop_keeps_its_pair(self, span: float) -> None:
        found = pairs_of(shows(people=(MARA,), props=(LUNCHBOX,)), scope=PairScope(span, "close"))

        assert pair_names(found) == [("lunchbox", "Mara")]
        assert found.unasked == ()

    def test_the_cap_counts_only_the_pairs_that_are_asked(self) -> None:
        props = tuple(ShownProp(f"p{n}", size_cm=10 + n, size_axis="length") for n in range(8))
        found = pairs_of(shows(props=props), limit=2, scope=PairScope(plate_prompt="p0 p1 p2"))

        assert [(p.target.name, p.anchor.name) for p in found.pairs] == [("p0", "p1"), ("p0", "p2")]
        assert found.left_out == 1


class TestHowFarADrawnRatioIsOff:
    @pytest.mark.parametrize(
        ("expected", "observed", "off"),
        [(0.5, 0.5, 1.0), (0.5, 1.0, 2.0), (1.0, 0.5, 2.0), (0.6, 0.9, 1.5), (0.6, 0.75, 1.25)],
    )
    def test_it_is_the_larger_of_the_two_quotients_whichever_way_the_error_goes(
        self, expected: float, observed: float, off: float
    ) -> None:
        assert off_by(expected, observed) == off

    def test_a_ratio_of_exactly_one_and_a_half_off_is_critical_despite_float_noise(self) -> None:
        observed = 0.7 * 1.5
        assert observed / 0.7 < CRITICAL_OFF
        assert severity_of(off_by(0.7, observed)) == "critical"

    @pytest.mark.parametrize(
        ("off", "severity"),
        [
            (1.0, None),
            (1.2499, None),
            (MAJOR_OFF, "major"),
            (1.4999, "major"),
            (CRITICAL_OFF, "critical"),
            (4.0, "critical"),
        ],
    )
    def test_the_boundaries_belong_to_the_heavier_side(
        self, off: float, severity: str | None
    ) -> None:
        assert severity_of(off) == severity

    def test_the_thresholds_are_the_chosen_ones(self) -> None:
        assert (MAJOR_OFF, CRITICAL_OFF) == (1.25, 1.5)

    @pytest.mark.parametrize("bad", [0, -1.0, math.nan, math.inf, True, "2", None, 1000.5])
    def test_a_ratio_a_picture_cannot_show_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="must be a number above 0 and at most 1000"):
            require_ratio(bad)

    def test_the_largest_ratio_allowed_is_a_thousand(self) -> None:
        assert require_ratio(1000) == 1000.0

    def test_the_expected_ratio_is_checked_too(self) -> None:
        with pytest.raises(ValueError, match="expected must be a number"):
            off_by(0, 1.0)


class TestSayingItInWords:
    @pytest.mark.parametrize(
        ("factor", "words"),
        [
            (1.25, "one and a half times"),
            (1.6, "one and a half times"),
            (2.0, "twice"),
            (2.2, "twice"),
            (2.6, "2.5 times"),
            (3.1, "3 times"),
            (4.9, "5 times"),
            (7.4, "7 times"),
            (1.1, "1.1 times"),
        ],
    )
    def test_a_factor_is_rounded_to_the_nearest_half(self, factor: float, words: str) -> None:
        assert times_words(factor) == words

    @pytest.mark.parametrize(
        ("ratio", "words"),
        [
            (1 / 3, "about a third of"),
            (0.5, "about a half of"),
            (0.26, "about a quarter of"),
            (0.1, "about a tenth of"),
            (60 / 84, "about 71 percent of"),
            (0.04, "about 4 percent of"),
            (0.95, "about the same as"),
            (1.0, "about the same as"),
            (1.1, "about the same as"),
            (2.0, "about twice"),
            (1.5, "about one and a half times"),
        ],
    )
    def test_a_ratio_is_said_before_the_anchor(self, ratio: float, words: str) -> None:
        assert share_words(ratio) == words


TALL_MARA = Sized("Mara", 170, "height", person=True)
SIZED_BAT = Sized("bat", 92, "length")


class TestTheRepairSentence:
    def test_a_prop_drawn_too_large_is_compared_with_the_other_prop_in_words(self) -> None:
        pair = ScalePair(Sized("tall mirror shard", 60, "height"), Sized("bat", 180, "length"))

        text = repair_sentence(pair, observed=2 / 3)

        assert text == (
            "The tall mirror shard is drawn too large: make it shorter, so that it is about a "
            "third of the bat's length, keeping its shape and place."
        )

    @pytest.mark.parametrize("observed", [0.31, 0.35, 0.43])
    def test_a_bat_drawn_too_small_is_to_reach_the_hip_of_the_person(self, observed: float) -> None:
        text = repair_sentence(ScalePair(SIZED_BAT, TALL_MARA), observed)

        assert text == (
            "The bat is drawn too small: make it longer, so that it spans from the floor to "
            "Mara's hip, keeping its shape and place."
        )

    @pytest.mark.parametrize("observed", [0.7, 1.1, 2.2])
    def test_a_bat_drawn_too_large_is_told_shorter_by_the_same_hip(self, observed: float) -> None:
        text = repair_sentence(ScalePair(SIZED_BAT, TALL_MARA), observed)

        assert text.startswith("The bat is drawn too large: make it shorter, so that")
        assert "Mara's hip" in text

    @pytest.mark.parametrize("observed", [0.2, 0.31, 0.43, 0.7, 1.1, 2.2, 4.0])
    def test_no_repair_of_a_person_anchor_holds_a_number_or_a_unit(self, observed: float) -> None:
        sizes: list[tuple[float, Axis]] = [(92, "length"), (2.4, "width"), (60, "height")]
        for size, axis in [*sizes, (250, "height")]:
            text = repair_sentence(ScalePair(Sized("thing", size, axis), TALL_MARA), observed)

            assert not re.search(r"\d|\bcm\b|\btimes\b|\btwice\b|percent|oversized", text)

    @pytest.mark.parametrize(
        ("size", "axis", "place"),
        [
            (2.4, "width", "about as wide as Mara's fingertip"),
            (9, "height", "about as tall as Mara's fist"),
            (18, "length", "about as long as Mara's hand"),
            (45, "height", "its top reaches Mara's knee"),
            (65, "height", "its top reaches Mara's mid-thigh"),
            (76, "height", "its top reaches Mara's hip"),
            (30, "length", "about as long as Mara's forearm"),
            (180, "height", "its top reaches the top of Mara's head"),
            (100, "height", "its top reaches Mara's waist"),
            (170, "height", "its top reaches the top of Mara's head"),
            (250, "height", "its top rises clearly above Mara's head"),
            (200, "width", "clearly wider than Mara is tall"),
            (150, "length", "spans from the floor to Mara's chin"),
            (168, "length", "spans from the floor to the top of Mara's head"),
        ],
    )
    def test_the_place_on_the_body_is_the_nearest_to_the_stated_size(
        self, size: float, axis: Axis, place: str
    ) -> None:
        text = repair_sentence(ScalePair(Sized("thing", size, axis), TALL_MARA), observed=0.1)

        assert place in text

    def test_the_direction_follows_the_axis(self) -> None:
        small: dict[Axis, str] = {"height": "taller", "length": "longer", "width": "wider"}
        for axis, word in small.items():
            text = repair_sentence(ScalePair(Sized("thing", 50, axis), TALL_MARA), observed=0.01)

            assert f"make it {word}," in text

        large: dict[Axis, str] = {"height": "shorter", "length": "shorter", "width": "narrower"}
        for axis, word in large.items():
            text = repair_sentence(ScalePair(Sized("thing", 50, axis), TALL_MARA), observed=9.0)

            assert f"make it {word}," in text

    def test_an_article_in_the_name_is_not_said_twice(self) -> None:
        pair = ScalePair(Sized("the lamp", 40, "height"), Sized("The bat", 84, "length"))

        text = repair_sentence(pair, observed=1.0)

        assert text.startswith("The lamp is drawn")
        assert "the bat's length" in text
        assert "the the" not in text.lower()

    def test_a_plural_name_takes_the_apostrophe_alone(self) -> None:
        dancers = Sized("The dancers", 170, "height", person=True)

        text = repair_sentence(ScalePair(Sized("thing", 45, "height"), dancers), observed=0.1)

        assert "its top reaches dancers' knee" in text
        assert "dancers's" not in text

    def test_a_plural_prop_name_is_possessive_too(self) -> None:
        pair = ScalePair(Sized("the lamp", 40, "height"), Sized("The bats", 84, "length"))

        assert "the bats' length" in repair_sentence(pair, observed=1.0)

    def test_a_ratio_that_is_right_has_nothing_to_repair(self) -> None:
        pair = ScalePair(Sized("thing", 85, "height"), TALL_MARA)

        with pytest.raises(ValueError, match="nothing to repair"):
            repair_sentence(pair, observed=0.5)

    def test_the_sentence_ends_with_the_shape_and_place_to_keep(self) -> None:
        assert repair_sentence(ScalePair(SIZED_BAT, TALL_MARA), 0.4).endswith(
            "keeping its shape and place."
        )


class TestWhatASizedThingMustBe:
    @pytest.mark.parametrize("size", [0, -5, math.nan])
    def test_a_size_that_is_no_length_is_refused(self, size: float) -> None:
        with pytest.raises(ValueError, match="size_cm must be a positive number"):
            Sized("bat", size, "length")

    def test_a_blank_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="needs a name"):
            Sized("  ", 10, "length")
