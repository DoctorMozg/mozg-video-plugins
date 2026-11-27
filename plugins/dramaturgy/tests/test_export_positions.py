"""The position in force: a shot that shows a held subject says where it is, in its prompt and in
what the request states for the judge."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

import pytest
from dramakit.export_model import Export
from export_docs import Json, MakeSubject, adding, plan_of, problem_lines, request
from insert_docs import insert_of, with_inserts

# The fisherman gets into the boat in s03, and s04 of the same scene shows him in it.
GETS_IN: Json = {
    "shots[2].positions": [{"id": "fisherman", "at": "sitting in the boat", "by": "boat"}],
    "shots[3].characters": ["fisherman"],
}
SAYS = "The fisherman is sitting in the boat."


def prompt_of(make_subject: MakeSubject, shot_id: str, edits: Json) -> str:
    return str(request(plan_of(make_subject, edits), shot_id)["input"]["prompt"])


class TestAShotThatShowsAHeldSubject:
    def test_its_prompt_says_where_the_subject_is(self, make_subject: MakeSubject) -> None:
        assert SAYS in prompt_of(make_subject, "s04", GETS_IN)

    def test_the_sentence_stands_with_the_staging_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s04", GETS_IN)

        assert "Small blue boat is in the center of the frame, facing left. " + SAYS in prompt

    def test_the_request_states_the_position_for_the_judge(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, GETS_IN)
        shows = request(plan, "s04")["shows"]

        assert problem_lines(plan) == []
        assert shows["people"][0]["placed"] == "sitting in the boat"
        assert "placed" not in shows["props"][0]

    def test_a_held_prop_is_stated_as_a_prop(self, make_subject: MakeSubject) -> None:
        edits = {"shots[2].positions": [{"id": "boat", "at": "moored at the pier end"}]}

        plan = plan_of(make_subject, edits)

        assert (
            "Small blue boat is moored at the pier end." in request(plan, "s04")["input"]["prompt"]
        )
        assert request(plan, "s04")["shows"]["props"][0]["placed"] == "moored at the pier end"

    def test_the_holder_need_not_be_in_the_shot_for_the_subject_to_be_placed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**GETS_IN, "shots[3].props": []}

        assert SAYS in prompt_of(make_subject, "s04", edits)

    def test_the_shot_that_sets_the_position_does_not_say_it_the_move_is_its_action(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, GETS_IN)

        assert SAYS not in request(plan, "s03")["input"]["prompt"]
        assert "placed" not in request(plan, "s03")["shows"]["people"][0]


LANTERN: Json = {
    "id": "lantern",
    "name": "Storm lantern",
    "spec": "a dented brass storm lantern with a wire handle",
    "independent": True,
    "reason": "the fisherman carries it from the pier into the boat",
    "size_cm": 30,
    "size_axis": "height",
}
# The fisherman picks up the lantern in s03 and still holds it in s04.
CARRIES: Json = {
    **adding("props", LANTERN),
    "shots[2].props": ["boat", "lantern"],
    "shots[2].positions": [{"id": "lantern", "at": "in his right hand", "by": "fisherman"}],
    "shots[3].characters": ["fisherman"],
    "shots[3].props": ["boat", "lantern"],
}


def lantern_in(plan: Export, shot_id: str) -> Json:
    shown = request(plan, shot_id)["shows"]["props"]
    return cast(Json, next(each for each in shown if each["name"] == "Storm lantern"))


class TestAPropInAHand:
    def test_the_take_names_the_person_who_holds_it(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, CARRIES)

        assert problem_lines(plan) == []
        assert lantern_in(plan, "s04") == {
            "name": "Storm lantern",
            "size_cm": 30,
            "size_axis": "height",
            "placed": "in his right hand",
            "held_by": "The fisherman",
        }

    def test_the_shot_that_puts_it_in_the_hand_names_no_holder(
        self, make_subject: MakeSubject
    ) -> None:
        assert "held_by" not in lantern_in(plan_of(make_subject, CARRIES), "s03")

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param(
                {"shots[3].positions": [{"id": "lantern", "at": "on the bench of the boat"}]},
                id="the shot puts it down",
            ),
            pytest.param({"shots[3].characters": []}, id="the holder is out of the shot"),
        ],
    )
    def test_a_hand_that_does_not_keep_it_all_through_the_take_names_no_holder(
        self, make_subject: MakeSubject, change: Json
    ) -> None:
        plan = plan_of(make_subject, {**CARRIES, **change})

        assert problem_lines(plan) == []
        assert "held_by" not in lantern_in(plan, "s04")


class TestAShotThatShowsNeither:
    def test_a_shot_that_does_not_list_the_subject_says_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**GETS_IN, "shots[3].characters": []}
        plan = plan_of(make_subject, edits)

        assert "sitting in the boat" not in request(plan, "s04")["input"]["prompt"]
        assert all("placed" not in each for each in request(plan, "s04")["shows"]["people"])

    def test_a_later_scene_says_nothing(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].positions": [{"id": "fisherman", "at": "sitting in the boat"}]}
        plan = plan_of(make_subject, edits)

        assert "sitting in the boat" not in request(plan, "s03")["input"]["prompt"]

    def test_a_package_with_no_position_has_the_prompts_it_had(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {"shots[1].positions": []})

        for shot in ("s01", "s02", "s03", "s04"):
            shows = request(plan, shot)["shows"]
            assert all("placed" not in each for each in (*shows["people"], *shows["props"]))

    @pytest.mark.parametrize("shot_id", ["s01", "s02"])
    def test_a_shot_before_the_position_is_set_says_nothing(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        assert "sitting in the boat" not in prompt_of(make_subject, shot_id, GETS_IN)


def _inserts_after_the_main_line(*inserts: Json) -> Json:
    """The inserts the way a shot list numbers them: after every shot of the main line."""
    added = cast("Callable[[list[Json]], list[Json]]", with_inserts(*inserts)["shots"])

    def shots(old: list[Json]) -> list[Json]:
        listed = added(old)
        main = [each for each in listed if "insert_over" not in each]
        covers = [each for each in listed if "insert_over" in each]
        return [{**each, "order": place} for place, each in enumerate([*main, *covers], 1)]

    return {"shots": shots}


# s03 puts the fisherman in the boat and s04 takes him out again; an insert over s03 plays while he
# is still in it, though its order number comes after s04.
LEAVES = [{"id": "fisherman", "at": "standing on the pier"}]
OVER_S03 = insert_of("s03", 1, scene_id="sc2", characters=["fisherman"], staging=None, planned_s=4)


class TestAnInsert:
    def test_it_is_told_the_position_in_force_at_the_shot_it_covers(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**GETS_IN, "shots[3].positions": LEAVES, **_inserts_after_the_main_line(OVER_S03)}

        prompt = prompt_of(make_subject, "i1", edits)

        assert SAYS in prompt
        assert "standing on the pier" not in prompt

    def test_a_shot_of_the_main_line_after_it_is_not_affected(
        self, make_subject: MakeSubject
    ) -> None:
        moves = {"shots[3].positions": LEAVES, "shots[3].characters": ["fisherman"]}
        edits = {**GETS_IN, **moves, **_inserts_after_the_main_line(OVER_S03)}

        assert SAYS in prompt_of(make_subject, "s04", edits)
        assert prompt_of(make_subject, "s04", edits) == prompt_of(
            make_subject, "s04", {**GETS_IN, **moves}
        )

    def test_it_is_told_the_position_its_covered_shot_sets(self, make_subject: MakeSubject) -> None:
        edits = {**GETS_IN, **_inserts_after_the_main_line(OVER_S03)}

        assert SAYS in prompt_of(make_subject, "i1", edits)

    def test_a_position_it_sets_does_not_reach_the_main_line(
        self, make_subject: MakeSubject
    ) -> None:
        own = {**OVER_S03, "positions": [{"id": "fisherman", "at": "lying on the deck"}]}
        edits = {**GETS_IN, **_inserts_after_the_main_line(own)}

        assert SAYS in prompt_of(make_subject, "s04", edits)
        assert "lying on the deck" not in prompt_of(make_subject, "s04", edits)
