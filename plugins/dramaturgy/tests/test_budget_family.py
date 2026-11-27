"""The family checks: the runtime range, the beats a minute and the changes of place."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, a_to_b_to_a, beats_at, beats_numbered, runner, scenes_at
from catalog_edits import with_params
from dramakit.band import Band
from dramakit.budget_family import location_changes
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from issue_docs import one
from stage_docs import MakeDocument, cut, subject_at


@pytest.fixture
def in_range(make_subject: MakeSubject) -> Run:
    return runner("budget.runtime_range", make_subject)


@pytest.fixture
def pace(make_subject: MakeSubject) -> Run:
    return runner("budget.beats_per_minute", make_subject)


@pytest.fixture
def places(make_subject: MakeSubject) -> Run:
    return runner("budget.location_changes", make_subject)


class TestRuntimeRange:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_example_runtimes_lie_in_the_range_of_the_social_family(
        self, in_range: Run, base: str
    ) -> None:
        assert in_range(base=base) == []

    @pytest.mark.parametrize("runtime", [10, 120, 10.0000001, 119.9999999, 120.0000001])
    def test_both_ends_of_the_range_belong_to_it(self, in_range: Run, runtime: float) -> None:
        assert in_range({"brief.runtime_s": runtime}) == []

    def test_a_runtime_under_the_range_is_named_with_the_range(self, in_range: Run) -> None:
        issue = one(in_range({"brief.runtime_s": 8}))

        assert issue == Issue(
            "brief.runtime_s",
            "The runtime is 8 s, below the 10 s to 120 s of the social family",
            "brief.runtime_s is 8; the social family runs from 10 to 120 s",
            FixKind.CREATIVE,
            "Choose a runtime from 10 to 120 s, or a family that suits 8 s.",
        )

    def test_a_runtime_over_the_range_is_named_the_same_way(self, in_range: Run) -> None:
        issue = one(in_range({"brief.runtime_s": 150.5}))

        assert (
            issue.message == "The runtime is 150.5 s, above the 10 s to 120 s of the social family"
        )

    @pytest.mark.parametrize("runtime", [9.99, 120.01, 0, -4])
    def test_a_runtime_just_outside_is_outside_and_a_nonsense_one_is_too(
        self, in_range: Run, runtime: float
    ) -> None:
        assert len(in_range({"brief.runtime_s": runtime})) == 1

    @pytest.mark.parametrize(("runtime", "faults"), [(14, 1), (15, 0), (60, 0), (61, 1)])
    def test_another_family_has_its_own_range(
        self, in_range: Run, runtime: float, faults: int
    ) -> None:
        edits = {"brief.family": "ad", "brief.runtime_s": runtime}

        assert len(in_range(edits)) == faults

    def test_the_range_comes_from_the_data_not_from_the_code(
        self, in_range: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_params(shipped_catalog, "social", runtime_s=Band(20, 40))

        issue = one(in_range(catalog=catalog))

        assert issue.message == "The runtime is 16 s, below the 20 s to 40 s of the social family"


class TestBeatsPerMinute:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_example_beats_fit_the_social_band(self, pace: Run, base: str) -> None:
        assert pace(base=base) == []

    @pytest.mark.parametrize(
        ("runtime", "count", "faults"),
        [
            (30, 1, 0),
            (30, 5, 0),
            (30, 6, 1),
            (60, 2, 0),
            (60, 10, 0),
            (60, 1, 1),
            (60, 11, 1),
            (16, 3, 0),
            (16, 4, 1),
            (18.2, 4, 0),
        ],
    )
    def test_the_count_may_reach_the_band_scaled_to_the_runtime_and_rounded_outward(
        self, pace: Run, runtime: float, count: int, faults: int
    ) -> None:
        edits = {"brief.runtime_s": runtime, "script.beats": beats_numbered(count)}

        assert len(pace(edits)) == faults

    @pytest.mark.parametrize("runtime", [16, 23.8, 30])
    def test_a_script_map_without_beats_is_skipped_whatever_the_band_allows_of_zero(
        self, pace: Run, runtime: float
    ) -> None:
        with pytest.raises(Unavailable, match="the script map has no beat to count"):
            pace({"brief.runtime_s": runtime, "script.beats": []})

    def test_too_many_beats_are_named_with_the_pace_and_the_count_that_fits(
        self, pace: Run
    ) -> None:
        issue = one(pace({"script.beats": beats_numbered(4)}))

        assert issue == Issue(
            "script.beats",
            "The script map has 4 beats in 16 s, 15 a minute; the social family holds 2.5 to 10 "
            "a minute, which is 0 to 3 beats at this runtime",
            "script.beats lists 4; the social family holds 0 to 3 at brief.runtime_s 16",
            FixKind.CREATIVE,
            "Keep between 0 and 3 beats, or change the runtime of the brief.",
        )

    def test_a_single_beat_is_counted_in_the_singular(self, pace: Run) -> None:
        edits = {"brief.runtime_s": 60, "script.beats": beats_numbered(1)}

        assert one(pace(edits)).message.startswith("The script map has 1 beat in 60 s, 1 a minute;")

    @pytest.mark.parametrize(
        ("runtime", "count", "faults"), [(200, 16, 1), (200, 17, 0), (225, 33, 0), (225, 34, 1)]
    )
    def test_a_product_that_floats_land_a_hair_off_is_still_the_whole_number(
        self, pace: Run, shipped_catalog: Catalog, runtime: float, count: int, faults: int
    ) -> None:
        # 5.1 * 200 / 60 is 16.999999999999996 and 8.8 * 225 / 60 is 33.00000000000001.
        catalog = with_params(shipped_catalog, "social", beats_per_minute=Band(5.1, 8.8))
        edits = {"brief.runtime_s": runtime, "script.beats": beats_numbered(count)}

        assert len(pace(edits, catalog=catalog)) == faults

    @pytest.mark.parametrize("runtime", [0, -30])
    def test_a_runtime_that_cannot_be_divided_by_skips_the_check(
        self, pace: Run, runtime: float
    ) -> None:
        with pytest.raises(Unavailable, match="needs a runtime above 0"):
            pace({"brief.runtime_s": runtime})


class TestLocationChanges:
    def test_the_harbour_example_stays_in_one_place(self, places: Run) -> None:
        assert places() == []

    def test_the_kitchen_example_names_no_place_and_is_skipped_not_passed(
        self, places: Run
    ) -> None:
        with pytest.raises(Unavailable) as skipped:
            places(base="kitchen")

        assert str(skipped.value) == (
            "the 2 scenes and 2 beats of the package name no location, "
            "so no change of place can be counted"
        )

    @pytest.mark.parametrize(
        ("edits", "counted"),
        [
            (
                {"scenes": scenes_at(None, None, None), "script.beats": beats_at(None)},
                "3 scenes and 1 beat",
            ),
            (
                {"scenes": scenes_at(None), "script.beats": beats_at(None, None)},
                "1 scene and 2 beats",
            ),
            ({"scenes": [], "script.beats": []}, "0 scenes and 0 beats"),
        ],
    )
    def test_a_piece_whose_scenes_and_beats_name_no_place_says_how_many_it_looked_at(
        self, places: Run, edits: dict[str, object], counted: str
    ) -> None:
        with pytest.raises(Unavailable) as skipped:
            places(edits)

        assert str(skipped.value) == (
            f"the {counted} of the package name no location, so no change of place can be counted"
        )

    def test_a_short_piece_may_still_turn_once(self, places: Run) -> None:
        assert places({"scenes": scenes_at("harbour", "market")}) == []

    @pytest.mark.parametrize(
        ("runtime", "changes", "faults"),
        [
            (16, 1, 0),
            (16, 2, 1),
            (60, 1, 0),
            (60, 2, 1),
            (61, 2, 0),
            (61, 3, 1),
            (120, 2, 0),
            (120, 3, 1),
            (121, 3, 0),
        ],
    )
    def test_a_runtime_pays_for_as_many_changes_as_fit_a_minute_apart_inside_it(
        self, places: Run, runtime: float, changes: int, faults: int
    ) -> None:
        edits = {"brief.runtime_s": runtime, "scenes": a_to_b_to_a(changes)}

        assert len(places(edits)) == faults

    def test_too_many_changes_are_listed_with_what_the_runtime_pays_for(self, places: Run) -> None:
        issue = one(places({"scenes": scenes_at("harbour", "market", "harbour")}))

        assert issue == Issue(
            "scenes",
            "The scenes change location 2 times (harbour to market at sc2, market to harbour at "
            "sc3); 16 s at 1 a minute pays for 1",
            "scenes[].location_id changes 2 times; at 1 a minute brief.runtime_s 16 pays for 1",
            FixKind.CREATIVE,
            "Keep at most 1 change of location, or give the piece more than 60 s.",
        )

    def test_a_scene_that_names_no_place_does_not_break_the_run(self, places: Run) -> None:
        assert places({"scenes": scenes_at("harbour", None, "harbour", None, "market")}) == []

    def test_a_place_after_a_scene_without_one_is_still_a_change(self, places: Run) -> None:
        edits = {"scenes": scenes_at("harbour", None, "market", None, "harbour")}

        assert one(places(edits)).quote.startswith("scenes[].location_id changes 2 times")

    def test_a_long_list_of_changes_is_cut_in_the_message(self, places: Run) -> None:
        issue = one(places({"brief.runtime_s": 30, "scenes": a_to_b_to_a(12)}))

        assert issue.message == (
            "The scenes change location 12 times (harbour to market at sc2, market to harbour at "
            "sc3, harbour to market at sc4, market to harbour at sc5, harbour to ma...); "
            "30 s at 1 a minute pays for 1"
        )

    @pytest.mark.parametrize(
        ("rate", "runtime", "changes", "faults"),
        [
            (2, 60, 2, 0),
            (2, 60, 3, 1),
            (2, 61, 3, 0),
            (2, 61, 4, 1),
            (0.5, 60, 1, 0),
            (0.5, 60, 2, 1),
            (0.5, 121, 2, 0),
            (0.5, 121, 3, 1),
        ],
    )
    def test_the_rate_comes_from_the_data(
        self,
        places: Run,
        shipped_catalog: Catalog,
        rate: float,
        runtime: float,
        changes: int,
        faults: int,
    ) -> None:
        catalog = with_params(shipped_catalog, "social", location_changes_per_minute=rate)
        edits = {"brief.runtime_s": runtime, "scenes": a_to_b_to_a(changes)}

        assert len(places(edits, catalog=catalog)) == faults

    def test_a_slower_rate_asks_for_a_longer_piece(
        self, places: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_params(shipped_catalog, "social", location_changes_per_minute=0.5)

        issue = one(places({"scenes": a_to_b_to_a(2)}, catalog=catalog))

        assert issue.suggested_fix == (
            "Keep at most 1 change of location, or give the piece more than 120 s."
        )

    @pytest.mark.parametrize("runtime", [0, -1])
    def test_a_runtime_that_cannot_be_divided_by_skips_the_check(
        self, places: Run, runtime: float
    ) -> None:
        with pytest.raises(Unavailable, match="needs a runtime above 0"):
            places({"brief.runtime_s": runtime})


class TestLocationChangesOfTheBeats:
    def test_the_beats_tell_the_places_when_the_scenes_name_none(self, places: Run) -> None:
        edits = {
            "scenes": scenes_at(None, None),
            "script.beats": beats_at("harbour", "market", "harbour"),
        }

        issue = one(places(edits))

        assert issue == Issue(
            "script.beats",
            "The beats change location 2 times (harbour to market at b2, market to harbour at "
            "b3); 16 s at 1 a minute pays for 1",
            "script.beats[].location_id changes 2 times; at 1 a minute brief.runtime_s 16 pays "
            "for 1",
            FixKind.CREATIVE,
            "Keep at most 1 change of location, or give the piece more than 60 s.",
        )

    def test_a_short_piece_may_turn_once_by_its_beats_too(self, places: Run) -> None:
        edits = {"scenes": scenes_at(None, None), "script.beats": beats_at("harbour", "market")}

        assert places(edits) == []

    def test_the_scenes_decide_once_they_name_a_place_whatever_the_beats_say(
        self, places: Run
    ) -> None:
        edits = {
            "scenes": scenes_at("harbour", "harbour"),
            "script.beats": beats_at("harbour", "market", "harbour"),
        }

        assert places(edits) == []

    def test_the_beats_say_nothing_more_once_the_scenes_name_a_place(self, places: Run) -> None:
        edits = {
            "scenes": scenes_at("harbour", "market", "harbour"),
            "script.beats": beats_at("harbour", "harbour"),
        }

        assert one(places(edits)).path == "scenes"

    def test_the_beats_are_taken_in_the_order_they_happen_not_the_order_they_are_listed(
        self, places: Run
    ) -> None:
        edits = {
            "scenes": scenes_at(None),
            "script.beats": beats_at("harbour", "market", "harbour"),
            "script.beats[0].start_s": 4,
            "script.beats[0].end_s": 5,
        }

        assert places(edits) == []

    def test_a_beat_that_names_no_place_does_not_break_the_run(self, places: Run) -> None:
        edits = {
            "scenes": scenes_at(None),
            "script.beats": beats_at("harbour", None, "harbour", None, "market"),
        }

        assert places(edits) == []

    def test_before_the_scenes_are_written_the_beats_are_judged(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        document = make_document({"script.beats": beats_at("harbour", "market", "harbour")})

        issue = one(location_changes(subject_at(cut(document, "story"), "story", shipped_catalog)))

        assert issue.path == "script.beats"

    def test_before_the_scenes_are_written_a_piece_whose_beats_stay_in_one_place_holds(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        subject = subject_at(cut(make_document(), "story"), "story", shipped_catalog)

        assert location_changes(subject) == []

    def test_before_the_scenes_are_written_beats_that_name_no_place_leave_the_check_skipped(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        kitchen = cut(make_document(base="kitchen"), "story")
        subject = subject_at(kitchen, "story", shipped_catalog)

        with pytest.raises(Unavailable, match="scenes is not written yet"):
            location_changes(subject)
