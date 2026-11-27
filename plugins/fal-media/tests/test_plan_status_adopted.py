"""How a plan reads a ledger that holds adoptions: a held row stands only while its input does."""

from __future__ import annotations

from dataclasses import replace

from fal_adopt_docs import (
    NEW_PLATE,
    NEW_PLATE_VALUES,
    NEW_SHOT_VALUES,
    OLD_PLATE,
    adopted_row,
    film,
    held,
    plate_call,
    reworded,
    sent_upload_shot,
    shot_call,
    upload_shot,
)
from fal_ledger_docs import state_of
from fal_plan_docs import LINK, OTHER_LINK, Call, plan_of, plate
from falkit.plan_input import planned_input

PLATE_ROW = adopted_row("p1", "plate", NEW_PLATE_VALUES)
SHOT_ROW = adopted_row("s1", "shot", NEW_SHOT_VALUES)
BOTH_ROWS = (PLATE_ROW, SHOT_ROW)
TWO_CALLS = (plate_call(), shot_call())


class TestAnAdoptionOnTheLedger:
    def test_a_held_adoption_makes_the_old_call_a_verified_take_of_the_request(self) -> None:
        status = held(reworded(), TWO_CALLS, BOTH_ROWS)

        assert [item.state for item in status.steps] == ["verified", "verified"]
        assert [take.entry.tool_use_id for take in status.steps[0].takes] == ["p1"]
        assert status.steps[0].takes[0].adopted is not None

    def test_the_output_of_an_adopted_request_is_the_link_the_next_one_refers_to(self) -> None:
        status = held(reworded(), TWO_CALLS, BOTH_ROWS)

        assert status.outputs["plate"] == LINK
        assert status.steps[1].waiting_for == ()

    def test_the_adopted_call_is_not_left_among_the_calls_that_match_nothing(self) -> None:
        status = held(reworded(), TWO_CALLS, BOTH_ROWS)

        assert status.ad_hoc == ()

    def test_without_the_row_the_reworded_plan_has_no_take_for_the_old_calls(self) -> None:
        status = held(reworded(), TWO_CALLS)

        assert [item.state for item in status.steps] == ["planned", "planned"]
        assert [entry.tool_use_id for entry in status.ad_hoc] == ["p1"]
        assert [entry.tool_use_id for entry in status.steps[1].altered] == ["s1"]

    def test_a_request_whose_wording_changed_again_is_planned_again(self) -> None:
        later = film("the pier at noon, a gull on the post", "waves lap")

        status = held(later, TWO_CALLS, BOTH_ROWS)

        assert [item.state for item in status.steps] == ["planned", "planned"]

    def test_a_request_whose_field_changed_after_the_adoption_is_planned_again(self) -> None:
        longer = film(NEW_PLATE, shot_input={"duration": "8", "prompt": "slow waves"})

        status = held(longer, TWO_CALLS, BOTH_ROWS)

        assert [item.state for item in status.steps] == ["verified", "planned"]

    def test_an_upstream_that_moved_to_another_link_voids_the_adoption_downstream(self) -> None:
        retaken = plate_call("p2", NEW_PLATE, url=OTHER_LINK, started=200.0)

        status = held(reworded(), [*TWO_CALLS, retaken], BOTH_ROWS)

        assert status.steps[0].chosen is not None
        assert status.steps[0].chosen.entry.tool_use_id == "p2"
        assert status.steps[1].state == "planned"

    def test_an_adoption_for_the_same_input_in_another_plan_does_not_count(self) -> None:
        elsewhere = adopted_row("p1", "plate", NEW_PLATE_VALUES, plan_id="other")

        status = held(reworded(), TWO_CALLS, [elsewhere])

        assert status.steps[0].state == "planned"

    def test_an_adoption_for_another_request_of_the_plan_does_not_count(self) -> None:
        wrong = adopted_row("p1", "shot", NEW_PLATE_VALUES)

        status = held(reworded(), TWO_CALLS, [wrong])

        assert status.steps[0].state == "planned"

    def test_a_call_that_is_not_verified_cannot_stand_for_a_request(self) -> None:
        unfinished = plate_call(state="fetched")

        status = held(reworded(), [unfinished], [PLATE_ROW])

        assert status.steps[0].state == "planned"

    def test_a_row_for_a_call_the_ledger_never_saw_is_noted_and_changes_nothing(self) -> None:
        ghost = adopted_row("toolu_ghost", "plate", NEW_PLATE_VALUES)
        state = state_of(ghost)

        assert state.adoptions_of("demo", "plate") == ()
        assert any("toolu_ghost" in each for each in state.anomalies)

    def test_the_fix_an_adoption_took_its_call_from_is_read_back(self) -> None:
        state = state_of(
            *plate_call().rows(),
            adopted_row("p1", "plate", NEW_PLATE_VALUES, fix_step="plate-fix1"),
        )

        [only] = state.adoptions_of("demo", "plate")
        assert only.fix_step == "plate-fix1"

    def test_the_redraw_an_adoption_took_its_call_from_is_read_back(self) -> None:
        state = state_of(
            *plate_call().rows(),
            adopted_row("p1", "plate", NEW_PLATE_VALUES, redraw_step="plate-redraw1"),
        )

        [only] = state.adoptions_of("demo", "plate")
        assert (only.fix_step, only.redraw_step) == (None, "plate-redraw1")
        assert only.via == "redraw plate-redraw1"

    def test_a_row_of_the_earlier_release_has_no_redraw_and_says_where_it_came_from(self) -> None:
        state = state_of(
            *plate_call().rows(),
            adopted_row("p1", "plate", NEW_PLATE_VALUES, fix_step="plate-fix1"),
        )

        [only] = state.adoptions_of("demo", "plate")
        assert (only.redraw_step, only.via) == (None, "fix plate-fix1")

    def test_an_adoption_without_a_fix_reads_back_with_none(self) -> None:
        state = state_of(*plate_call().rows(), PLATE_ROW)

        [only] = state.adoptions_of("demo", "plate")
        assert (only.fix_step, only.redraw_step, only.via) == (None, None, None)

    def test_the_same_adoption_twice_counts_once(self) -> None:
        state = state_of(*plate_call().rows(), PLATE_ROW, replace(PLATE_ROW, t=950.0))

        [only] = state.adoptions_of("demo", "plate")
        assert only.at == PLATE_ROW.t
        assert any("adopted twice" in each for each in state.anomalies)

    def test_a_later_wording_adopted_again_stands_beside_the_row_of_the_earlier_one(self) -> None:
        later = film("the pier at noon", "waves")
        again = adopted_row("p1", "plate", {"prompt": "the pier at noon"}, t=950.0)

        status = held(later, TWO_CALLS, [PLATE_ROW, again])

        assert status.steps[0].state == "verified"
        assert status.steps[0].takes[0].adopted is not None
        assert status.steps[0].takes[0].adopted.at == again.t

    def test_the_first_of_two_rows_for_one_input_stands(self) -> None:
        state = state_of(
            *plate_call().rows(),
            PLATE_ROW,
            adopted_row("p1", "plate", NEW_PLATE_VALUES, reason="again"),
        )

        [only] = state.adoptions_of("demo", "plate")
        assert only.reason == "wording only"

    def test_a_row_made_for_an_input_that_refers_to_a_request_with_no_result_does_not_stand(
        self,
    ) -> None:
        new = reworded()
        shot = new.step("shot")
        assert shot is not None
        raw = planned_input(shot, {}, None, {})
        row = adopted_row("s1", "shot", {}, input_sha256=raw.sha256)

        status = held(new, [shot_call()], [row])

        assert status.steps[1].state == "planned"

    def test_a_row_made_for_an_input_with_a_file_that_has_no_upload_does_not_stand(self) -> None:
        new = upload_shot("new words")
        step = new.step("shot")
        assert step is not None
        raw = planned_input(step, {}, None, {})
        row = adopted_row("u1", "shot", {}, input_sha256=raw.sha256)

        status = held(new, [sent_upload_shot("old words")], [row])

        assert status.steps[0].state == "planned"

    def test_two_calls_adopted_for_one_request_and_input_are_both_held(self) -> None:
        other = adopted_row("s1", "plate", NEW_PLATE_VALUES, t=950.0)

        state = state_of(*plate_call().rows(), *shot_call().rows(), PLATE_ROW, other)

        assert [each.tool_use_id for each in state.adoptions_of("demo", "plate")] == ["p1", "s1"]

    def test_the_rows_of_a_request_are_listed_in_the_order_they_were_written(self) -> None:
        later = adopted_row("p1", "plate", {"prompt": "later"}, t=950.0)

        state = state_of(*plate_call().rows(), PLATE_ROW, later)

        assert [each.at for each in state.adoptions_of("demo", "plate")] == [900.0, 950.0]

    def test_the_plan_an_adoption_comes_from_is_the_one_the_row_names(self) -> None:
        row = adopted_row("p1", "plate", NEW_PLATE_VALUES, from_plan_id="older")

        status = held(reworded(), TWO_CALLS, [row])

        assert status.steps[0].takes[0].adopted is not None
        assert status.steps[0].takes[0].adopted.from_plan_id == "older"

    def test_a_call_a_request_already_has_by_its_own_input_is_not_taken_twice(self) -> None:
        old = plan_of(plate(input={"prompt": OLD_PLATE}), plate(id="two", input={"prompt": "B"}))
        row = adopted_row("p1", "two", {"prompt": "B"})
        own = plate_call("p1", OLD_PLATE)

        status = held(old, [own], [row])

        assert status.steps[0].state == "verified"
        assert status.steps[1].state == "planned"

    def test_the_try_of_an_adopted_call_is_the_one_its_marker_names_for_the_request(self) -> None:
        marked = shot_call(take=3)

        status = held(reworded(), [plate_call(), marked], BOTH_ROWS)

        assert status.steps[1].chosen is not None
        assert status.steps[1].chosen.attempt == 3
        assert status.steps[1].next_attempt == 4

    def test_a_marker_that_names_another_request_gives_no_try_number(self) -> None:
        other = Call("s1", shot_call().endpoint, {**shot_call().payload, "end_user_id": "x-a2"})
        other = replace(other, url=shot_call().url, file_sha256=shot_call().file_sha256)

        status = held(reworded(), [plate_call(), other], BOTH_ROWS)

        assert status.steps[1].chosen is not None
        assert status.steps[1].chosen.attempt is None

    def test_a_new_take_of_an_adopted_request_is_chosen_when_it_is_newer(self) -> None:
        newer = shot_call("s2", "the new wording", take=2, started=900.0)
        newer = replace(newer, payload={**newer.payload, "prompt": NEW_SHOT_VALUES["prompt"]})

        status = held(reworded(), [*TWO_CALLS, newer], BOTH_ROWS)

        assert status.steps[1].chosen is not None
        assert status.steps[1].chosen.entry.tool_use_id == "s2"
        assert status.steps[1].chosen.adopted is None
        assert [take.entry.tool_use_id for take in status.steps[1].takes] == ["s2", "s1"]
        assert status.steps[1].next_attempt == 3
