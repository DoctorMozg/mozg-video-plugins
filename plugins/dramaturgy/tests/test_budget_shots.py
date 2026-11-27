"""The shot checks: the clip window, the beat price and the arc floor of the generator."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, runner, shots_made
from catalog_edits import with_generator
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import one, paths, skipped
from take_docs import reuse_of, windowed

FISHERMAN = ["fisherman"]
NO_GENERATED_SHOT = "no shot of the package is generated"
NO_GENERATED_JOIN = "no two generated shots of one scene join continuously"


def chain(*lengths: int, characters: list[str] | None = None) -> dict[str, object]:
    """A first shot, then one continuous shot of each length after it, in one scene."""
    shots = [
        {"planned_s": length, "transition": "continuous" if n else "cut", "characters": characters}
        for n, length in enumerate(lengths)
    ]
    return {"shots": shots_made(*shots)}


@pytest.fixture
def clip_window(make_subject: MakeSubject) -> Run:
    return runner("budget.window", make_subject)


@pytest.fixture
def beats(make_subject: MakeSubject) -> Run:
    return runner("budget.causal_beats", make_subject)


@pytest.fixture
def arcs(make_subject: MakeSubject) -> Run:
    return runner("budget.arc_floor", make_subject)


@pytest.fixture(params=["clip_window", "beats", "arcs"])
def shot_check(request: pytest.FixtureRequest) -> Run:
    return request.getfixturevalue(request.param)  # type: ignore[no-any-return]


@pytest.fixture(params=["clip_window", "beats"])
def single_shot_check(request: pytest.FixtureRequest) -> Run:
    return request.getfixturevalue(request.param)  # type: ignore[no-any-return]


def drawn_by_nobody() -> dict[str, object]:
    """An edit that leaves no shot of the example for the generator to make."""
    return {"shots": lambda old: [{**shot, "origin": "footage"} for shot in old]}


class TestWhatAllThreeChecksNeed:
    def test_the_generated_example_passes_the_checks_of_single_shots(
        self, single_shot_check: Run
    ) -> None:
        assert single_shot_check() == []

    def test_a_package_with_no_generated_shot_is_skipped_not_passed(
        self, single_shot_check: Run
    ) -> None:
        assert skipped(lambda: single_shot_check(drawn_by_nobody())) == NO_GENERATED_SHOT

    def test_a_brief_without_a_generator_profile_skips_the_check(self, shot_check: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            shot_check({"brief.generator_profile": None})

    def test_a_footage_brief_names_no_generator_and_skips_the_check(self, shot_check: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            shot_check(base="kitchen")

    def test_a_profile_the_plugin_does_not_ship_skips_the_check(self, shot_check: Run) -> None:
        with pytest.raises(Unavailable, match="no-such"):
            shot_check({"brief.generator_profile": "no-such@1"})


class TestClipWindow:
    @pytest.mark.parametrize(
        ("planned", "faults"),
        [
            (4, 0),
            (5, 0),
            (17, 0),
            (29, 0),
            (30, 0),
            (3, 1),
            (1, 1),
            (0, 1),
            (31, 1),
            (60, 1),
            (-4, 1),
        ],
    )
    def test_a_generated_shot_may_run_from_the_low_to_the_high_end_of_the_window(
        self, clip_window: Run, planned: int, faults: int
    ) -> None:
        assert len(clip_window({"shots[1].planned_s": planned})) == faults

    def test_a_short_shot_is_named_with_the_window_and_what_to_do(self, clip_window: Run) -> None:
        issue = one(clip_window({"shots[2].planned_s": 3}))

        assert issue == Issue(
            "shots[2].planned_s",
            "Shot s03 is planned at 3 s, below the 4 s to 30 s clip window of seedance-2.5@1",
            "shots[2].planned_s is 3; the clip window of seedance-2.5@1 is 4 to 30 s",
            FixKind.CREATIVE,
            "Plan s03 at 4 s or more, or fold it into the shot beside it.",
        )

    def test_a_long_shot_is_named_the_same_way(self, clip_window: Run) -> None:
        issue = one(clip_window({"shots[0].planned_s": 31}))

        assert issue.message == (
            "Shot s01 is planned at 31 s, above the 4 s to 30 s clip window of seedance-2.5@1"
        )
        assert issue.suggested_fix == "Plan s01 at 30 s or less, or cut it into shorter shots."

    def test_every_shot_outside_the_window_is_named_by_its_place_in_the_package(
        self, clip_window: Run
    ) -> None:
        edits = {"shots[3].planned_s": 2, "shots[1].planned_s": 40}

        assert paths(clip_window(edits)) == ["shots[1].planned_s", "shots[3].planned_s"]

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_has_no_clip_window(
        self, clip_window: Run, origin: str
    ) -> None:
        assert clip_window({"shots[0].planned_s": 2, "shots[0].origin": origin}) == []

    @pytest.mark.parametrize(("planned", "faults"), [(3, 0), (10, 0), (2, 1), (11, 1)])
    def test_the_window_comes_from_the_generator_profile(
        self, clip_window: Run, shipped_catalog: Catalog, planned: int, faults: int
    ) -> None:
        catalog = with_generator(shipped_catalog, clip_window=Band(3, 10), internal_cut_min_s=None)

        assert len(clip_window({"shots[0].planned_s": planned}, catalog=catalog)) == faults

    def test_a_part_of_a_second_is_told_with_the_whole_seconds_beside_it(
        self, clip_window: Run
    ) -> None:
        issue = one(clip_window({"shots[0].planned_s": 4.5}))

        assert issue == Issue(
            "shots[0].planned_s",
            "Shot s01 is planned at 4.5 s, which is not a whole number of seconds, and a "
            "generator is asked for whole seconds",
            "shots[0].planned_s is 4.5; a take is asked of the generator in whole seconds",
            FixKind.CREATIVE,
            "Plan s01 at 4 s or 5 s.",
        )

    def test_a_part_of_a_second_is_told_once_even_when_it_is_also_outside_the_window(
        self, clip_window: Run
    ) -> None:
        assert paths(clip_window({"shots[0].planned_s": 2.5})) == ["shots[0].planned_s"]


class TestTakesAndWindows:
    """The generator is asked for take_s, else for planned_s; a window plays a part of that."""

    OWNER = windowed(0, 2.5, take_s=6)

    def test_a_window_of_part_seconds_is_planned_at_any_length_when_the_take_is_whole(
        self, clip_window: Run
    ) -> None:
        assert clip_window({"shots": shots_made(self.OWNER, {}, {}, {})}) == []

    def test_a_reuse_makes_no_request_so_its_own_length_is_not_held_to_the_window(
        self, clip_window: Run
    ) -> None:
        shots = shots_made(self.OWNER, reuse_of("s01", 3, 5), {}, {})

        assert clip_window({"shots": shots}) == []

    def test_a_part_second_window_with_no_take_asks_for_that_part_second(
        self, clip_window: Run
    ) -> None:
        shots = shots_made(windowed(0, 4.5), {}, {}, {})

        assert paths(clip_window({"shots": shots})) == ["shots[0].planned_s"]

    def test_a_take_below_the_window_is_told_at_take_s_with_the_advice_for_that_field(
        self, clip_window: Run
    ) -> None:
        issue = one(clip_window({"shots": shots_made(windowed(0, 2, take_s=3), {}, {}, {})}))

        assert issue == Issue(
            "shots[0].take_s",
            "Shot s01 asks a take of 3 s, below the 4 s to 30 s clip window of seedance-2.5@1",
            "shots[0].take_s is 3; the clip window of seedance-2.5@1 is 4 to 30 s",
            FixKind.CREATIVE,
            "Ask a take of 4 s or more with take_s on s01, or fold it into the shot beside it.",
        )

    def test_a_take_above_the_window_is_told_at_take_s(self, clip_window: Run) -> None:
        issue = one(clip_window({"shots": shots_made(windowed(0, 4, take_s=31), {}, {}, {})}))

        assert issue.message.startswith("Shot s01 asks a take of 31 s, above the 4 s to 30 s")
        assert issue.suggested_fix == (
            "Ask a take of 30 s or less with take_s on s01, or cut it into shorter shots."
        )

    def test_a_planned_length_in_the_window_does_not_excuse_a_take_outside_it(
        self, clip_window: Run
    ) -> None:
        issue = one(clip_window({"shots": shots_made(windowed(0, 5, take_s=2), {}, {}, {})}))

        assert issue.path == "shots[0].take_s"

    def test_the_take_of_a_reused_shot_is_held_to_the_window_once(self, clip_window: Run) -> None:
        shots = shots_made(windowed(0, 4, take_s=2), reuse_of("s01", 0, 2), reuse_of("s01", 2, 4))

        assert paths(clip_window({"shots": shots})) == ["shots[0].take_s"]

    def test_the_beats_of_a_take_are_paid_by_the_seconds_of_the_take_not_of_the_window(
        self, beats: Run
    ) -> None:
        two = ["he coils the rope", "he turns to the boat"]
        long_take = shots_made(windowed(0, 4, take_s=8, causal_beats=two), {}, {}, {})
        plain = shots_made(windowed(0, 4, causal_beats=two), {}, {}, {})

        assert beats({"shots": long_take}) == []
        assert paths(beats({"shots": plain})) == ["shots[0].causal_beats"]

    def test_an_overloaded_take_says_which_field_to_lengthen(self, beats: Run) -> None:
        many = ["a", "b", "c"]
        shots = shots_made(windowed(0, 4, take_s=4, causal_beats=many), {}, {}, {})

        issue = one(beats({"shots": shots}))

        assert issue.suggested_fix == (
            "Hold s01 to 1 causal beat and give the rest to another shot, or ask a take of "
            "12 s with take_s."
        )
        assert issue.quote == (
            "shots[0].causal_beats lists 3; take_s 4 divided by the beat_price_s 4 of "
            "seedance-2.5@1 allows 1"
        )

    def test_a_reuse_holds_no_beats_to_price(self, beats: Run) -> None:
        shots = shots_made(windowed(0, 4, take_s=4), reuse_of("s01", 0, 4), {}, {})

        assert beats({"shots": shots}) == []


class TestCausalBeats:
    @pytest.mark.parametrize(
        ("planned", "beat_count", "faults"),
        [
            (4, 0, 0),
            (4, 1, 0),
            (4, 2, 1),
            (7, 1, 0),
            (7, 2, 1),
            (8, 2, 0),
            (8, 3, 1),
            (10, 2, 0),
            (12, 3, 0),
            (12, 4, 1),
            (20, 5, 0),
            (20, 6, 1),
            (30, 7, 0),
            (30, 8, 1),
        ],
    )
    def test_a_shot_holds_its_seconds_over_the_beat_price_rounded_down(
        self, beats: Run, planned: int, beat_count: int, faults: int
    ) -> None:
        edits = {"shots[0].planned_s": planned, "shots[0].causal_beats": ["beat"] * beat_count}

        assert len(beats(edits)) == faults

    def test_an_overloaded_shot_is_named_with_the_count_and_the_ways_out(self, beats: Run) -> None:
        edits = {"shots[1].causal_beats": ["he coils the rope", "he turns to the boat"]}

        issue = one(beats(edits))

        assert issue == Issue(
            "shots[1].causal_beats",
            "Shot s02 holds 2 causal beats, more than the 1 that 4 s pays for at 4 s a beat",
            "shots[1].causal_beats lists 2; planned_s 4 divided by the beat_price_s 4 of "
            "seedance-2.5@1 allows 1",
            FixKind.CREATIVE,
            "Hold s02 to 1 causal beat and give the rest to another shot, or plan it at 8 s.",
        )

    def test_the_longer_shot_is_left_out_of_the_advice_when_the_window_cannot_take_it(
        self, beats: Run
    ) -> None:
        edits = {"shots[0].planned_s": 30, "shots[0].causal_beats": ["beat"] * 8}

        issue = one(beats(edits))

        assert (
            issue.suggested_fix == "Hold s01 to 7 causal beats and give the rest to another shot."
        )

    def test_the_longer_shot_in_the_advice_is_rounded_up_to_whole_seconds(
        self, beats: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, beat_price_s=3.5)
        edits = {"shots[0].causal_beats": ["beat"] * 3}

        issue = one(beats(edits, catalog=catalog))

        assert issue.suggested_fix == (
            "Hold s01 to 1 causal beat and give the rest to another shot, or plan it at 11 s."
        )

    def test_a_shot_shorter_than_the_price_may_still_hold_one_beat(
        self, beats: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, beat_price_s=8)

        assert beats({"shots[0].causal_beats": ["beat"]}, catalog=catalog) == []

    def test_a_shot_shorter_than_the_price_is_told_of_its_second_beat(
        self, beats: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, beat_price_s=8)
        edits = {"shots[0].causal_beats": ["he coils the rope", "he turns to the boat"]}

        issue = one(beats(edits, catalog=catalog))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "Shot s01 holds 2 causal beats, more than the 1 every shot may hold, as 4 s pays "
            "for none at 8 s a beat",
            "shots[0].causal_beats lists 2; planned_s 4 divided by the beat_price_s 8 of "
            "seedance-2.5@1 allows 0, and every shot may hold 1",
            "Hold s01 to 1 causal beat and give the rest to another shot, or plan it at 16 s.",
        )

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_has_no_beat_price(self, beats: Run, origin: str) -> None:
        edits = {"shots[0].causal_beats": ["beat"] * 9, "shots[0].origin": origin}

        assert beats(edits) == []

    @pytest.mark.parametrize(
        ("price", "beat_count", "faults"), [(2, 2, 0), (2, 3, 1), (1, 4, 0), (1, 5, 1)]
    )
    def test_the_price_comes_from_the_generator_profile(
        self, beats: Run, shipped_catalog: Catalog, price: float, beat_count: int, faults: int
    ) -> None:
        catalog = with_generator(shipped_catalog, beat_price_s=price)
        edits = {"shots[0].causal_beats": ["beat"] * beat_count}

        assert len(beats(edits, catalog=catalog)) == faults

    @pytest.mark.parametrize(("beat_count", "faults"), [(25, 0), (26, 1)])
    def test_a_quotient_a_hair_under_a_whole_number_is_that_number(
        self, beats: Run, shipped_catalog: Catalog, beat_count: int, faults: int
    ) -> None:
        # 7 / 0.28 is 24.999999999999996.
        catalog = with_generator(shipped_catalog, beat_price_s=0.28)
        edits = {"shots[0].planned_s": 7, "shots[0].causal_beats": ["beat"] * beat_count}

        assert len(beats(edits, catalog=catalog)) == faults


class TestArcFloor:
    @pytest.mark.parametrize(
        ("lengths", "faults"),
        [
            ((6, 7), 1),
            ((10, 3), 1),
            ((3, 10), 1),
            ((10, 10), 1),
            ((6, 6), 0),
            ((5, 7), 0),
            ((11, 4), 0),
            ((4, 11), 0),
            ((10, 2), 0),
            ((12, 12), 0),
            ((7, 7, 7), 2),
            ((5, 5, 5), 0),
            ((8, 8, 4), 1),
        ],
    )
    def test_a_pair_of_short_links_reaching_the_floor_together_is_offered_for_merging(
        self, arcs: Run, lengths: tuple[int, ...], faults: int
    ) -> None:
        assert len(arcs(chain(*lengths, characters=FISHERMAN))) == faults

    def test_a_pair_is_named_at_the_junction_with_both_shots_and_the_condition_left_open(
        self, arcs: Run
    ) -> None:
        issue = one(arcs(chain(6, 8, characters=FISHERMAN)))

        assert issue == Issue(
            "shots[1].transition",
            "Shots s01 and s02 join continuously at 6 s and 8 s, 14 s in all, with fisherman in "
            "both; one arc cut in two if s02 is caused by s01",
            "shots[1].transition is continuous; planned_s 6 and 8 are each within arc_link_max_s "
            "10 and together reach arc_floor_s 13 of seedance-2.5@1",
            FixKind.CREATIVE,
            "If s02 follows from s01, merge them into one shot of 14 s; if not, make the "
            "junction a cut.",
        )

    def test_a_pair_is_named_by_the_place_of_its_second_shot_in_the_package(
        self, arcs: Run
    ) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 4},
                {"planned_s": 6, "characters": FISHERMAN},
                {"planned_s": 8, "transition": "continuous", "characters": FISHERMAN},
            )
        }

        assert paths(arcs(edits)) == ["shots[2].transition"]

    def test_the_generated_example_joins_no_generated_shots_and_is_skipped_not_passed(
        self, arcs: Run
    ) -> None:
        assert skipped(lambda: arcs()) == NO_GENERATED_JOIN

    def test_a_package_with_no_generated_shot_has_no_chain_to_judge(self, arcs: Run) -> None:
        assert skipped(lambda: arcs(drawn_by_nobody())) == NO_GENERATED_JOIN

    def test_a_cut_between_the_shots_is_no_chain(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": FISHERMAN}, {"planned_s": 7, "characters": FISHERMAN}
            )
        }

        assert skipped(lambda: arcs(edits)) == NO_GENERATED_JOIN

    def test_a_shot_that_states_no_transition_is_a_cut(self, arcs: Run) -> None:
        edits = chain(7, 7, characters=FISHERMAN)
        edits["shots[1].transition"] = None

        assert skipped(lambda: arcs(edits)) == NO_GENERATED_JOIN

    def test_the_pair_must_share_a_subject(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": FISHERMAN},
                {"planned_s": 7, "transition": "continuous", "characters": ["child"]},
            )
        }

        assert arcs(edits) == []

    def test_one_shared_character_among_several_is_a_shared_subject(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": ["fisherman", "child"]},
                {"planned_s": 7, "transition": "continuous", "characters": ["child", "dog"]},
            )
        }

        assert "with child in both" in one(arcs(edits)).message

    def test_shots_without_a_character_share_their_props(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": None, "props": ["boat"]},
                {
                    "planned_s": 7,
                    "transition": "continuous",
                    "characters": None,
                    "props": ["boat", "rope"],
                },
            )
        }

        assert "with boat in both" in one(arcs(edits)).message

    def test_a_prop_alone_does_not_make_two_characters_one_subject(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": FISHERMAN, "props": ["boat"]},
                {
                    "planned_s": 7,
                    "transition": "continuous",
                    "characters": ["child"],
                    "props": ["boat"],
                },
            )
        }

        assert arcs(edits) == []

    def test_a_shot_with_a_character_and_one_with_none_share_no_subject(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": FISHERMAN, "props": ["boat"]},
                {"planned_s": 7, "transition": "continuous", "characters": None, "props": ["boat"]},
            )
        }

        assert arcs(edits) == []

    def test_shots_about_nothing_in_particular_share_no_subject(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": None, "props": None},
                {"planned_s": 7, "transition": "continuous", "characters": None, "props": None},
            )
        }

        assert arcs(edits) == []

    def test_a_pair_across_a_scene_boundary_cannot_be_merged_and_is_left_alone(
        self, arcs: Run
    ) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "characters": FISHERMAN},
                {
                    "planned_s": 7,
                    "transition": "continuous",
                    "characters": FISHERMAN,
                    "scene_id": "sc2",
                },
            )
        }

        assert skipped(lambda: arcs(edits)) == NO_GENERATED_JOIN

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_pair_with_a_shot_that_is_not_generated_is_left_alone(
        self, arcs: Run, origin: str
    ) -> None:
        edits = chain(7, 7, characters=FISHERMAN)
        edits["shots[1].origin"] = origin

        assert skipped(lambda: arcs(edits)) == NO_GENERATED_JOIN

    def test_the_pair_is_read_in_play_order_not_in_list_order(self, arcs: Run) -> None:
        edits = {
            "shots": shots_made(
                {"planned_s": 7, "transition": "continuous", "characters": FISHERMAN, "order": 2},
                {"planned_s": 7, "characters": FISHERMAN, "order": 1},
            )
        }

        assert paths(arcs(edits)) == ["shots[0].transition"]

    @pytest.mark.parametrize(
        ("floor", "link", "faults"),
        [
            (14 + EPSILON, 10, 1),
            (14 + 2 * EPSILON, 10, 0),
            (13, 7 - EPSILON, 1),
            (13, 7 - 2 * EPSILON, 0),
        ],
    )
    def test_the_floor_and_the_link_are_kept_to_the_tolerance(
        self, arcs: Run, shipped_catalog: Catalog, floor: float, link: float, faults: int
    ) -> None:
        catalog = with_generator(shipped_catalog, arc_floor_s=floor, arc_link_max_s=link)

        assert len(arcs(chain(7, 7, characters=FISHERMAN), catalog=catalog)) == faults

    def test_the_shared_subjects_are_listed_in_alphabetical_order(self, arcs: Run) -> None:
        cast = ["rose", "ada", "mo", "ben"]

        issue = one(arcs(chain(7, 7, characters=cast)))

        assert "with ada, ben, mo, rose in both" in issue.message

    @pytest.mark.parametrize(
        ("floor", "link", "faults"), [(12, 10, 1), (14, 10, 1), (15, 10, 0), (13, 7, 1), (13, 6, 0)]
    )
    def test_the_floor_and_the_link_come_from_the_generator_profile(
        self, arcs: Run, shipped_catalog: Catalog, floor: float, link: float, faults: int
    ) -> None:
        catalog = with_generator(shipped_catalog, arc_floor_s=floor, arc_link_max_s=link)

        assert len(arcs(chain(7, 7, characters=FISHERMAN), catalog=catalog)) == faults

    def test_a_pair_that_one_clip_cannot_hold_is_not_offered(
        self, arcs: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, clip_window=Band(4, 13))

        assert len(arcs(chain(6, 7, characters=FISHERMAN), catalog=catalog)) == 1
        assert arcs(chain(7, 7, characters=FISHERMAN), catalog=catalog) == []

    def test_a_window_that_ends_under_the_floor_makes_the_floor_silent(
        self, arcs: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, clip_window=Band(4, 12), internal_cut_min_s=None)

        assert arcs(chain(6, 6, characters=FISHERMAN), catalog=catalog) == []
