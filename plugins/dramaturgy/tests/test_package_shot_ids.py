"""SHT-029: each scene and each shot has an id of its own, and each shot an order of its own."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_shot_ids import shot_ids
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject

NOTHING = "the package lists no scene and no shot"


def again(section: str) -> dict[str, object]:
    """The edit that appends a copy of the first record of a list, which defines its id twice."""
    return {section: lambda old: [*old, old[0]]}


class TestIdsAndOrdersThatAreOwnToTheirRecord:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_give_every_scene_and_shot_an_id_and_an_order_of_its_own(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert shot_ids(make_subject(base=base)) == []

    def test_a_package_with_no_scene_and_no_shot_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: shot_ids(make_subject(BARE))) == NOTHING

    def test_one_shot_is_enough_to_be_checked(self, make_subject: MakeSubject) -> None:
        assert shot_ids(make_subject(BARE | {"shots": lambda old: old[:1]})) == []

    def test_orders_need_not_follow_one_another(self, make_subject: MakeSubject) -> None:
        assert shot_ids(make_subject({"shots[3].order": 9, "shots[2].order": 5})) == []

    def test_a_scene_and_a_shot_may_share_an_id(self, make_subject: MakeSubject) -> None:
        assert shot_ids(make_subject({"scenes[0].id": "s01"})) == []


class TestAnIdTakenTwice:
    @pytest.mark.parametrize(
        ("edits", "path"),
        [
            pytest.param({"scenes[1].id": "sc1"}, "scenes[1].id", id="a scene"),
            pytest.param({"shots[3].id": "s02"}, "shots[3].id", id="a shot"),
        ],
    )
    def test_the_second_definition_is_the_finding(
        self, make_subject: MakeSubject, edits: Json, path: str
    ) -> None:
        assert paths(shot_ids(make_subject(edits))) == [path]

    def test_it_says_where_the_id_was_first_defined(self, make_subject: MakeSubject) -> None:
        issue = one(shot_ids(make_subject({"shots[3].id": "s02"})))

        assert (issue.message, issue.quote) == (
            "The shot id 's02' is already the id of shots[1].",
            "shots[3].id is 's02', as shots[1].id is; an id names one record of its list",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(shot_ids(make_subject({"scenes[1].id": "sc1"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give one of the two scenes another id, and point what names it at the right one.",
        )

    def test_a_third_definition_is_reported_against_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        issues = shot_ids(make_subject({"shots[2].id": "s01", "shots[3].id": "s01"}))

        assert [issue.message for issue in issues] == [
            "The shot id 's01' is already the id of shots[0].",
            "The shot id 's01' is already the id of shots[0].",
        ]

    def test_a_copy_of_a_shot_repeats_its_id_and_its_order(self, make_subject: MakeSubject) -> None:
        assert paths(shot_ids(make_subject(again("shots")))) == ["shots[4].id", "shots[4].order"]

    def test_a_scene_and_a_shot_fault_are_both_reported_scenes_first(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[3].id": "s02", "scenes[1].id": "sc1"})

        assert paths(shot_ids(subject)) == ["scenes[1].id", "shots[3].id"]

    def test_a_repeated_id_makes_a_reference_to_it_no_worse(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[3].id": "s02", "narration[0].shot_id": "s02"})

        assert paths(shot_ids(subject)) == ["shots[3].id"]


class TestAnOrderTakenTwice:
    def test_the_second_shot_with_the_order_is_the_finding(self, make_subject: MakeSubject) -> None:
        issue = one(shot_ids(make_subject({"shots[1].order": 1})))

        assert (issue.path, issue.message) == (
            "shots[1].order",
            "Shot 's02' has the order 1, which is also the order of shot 's01'.",
        )

    def test_the_quote_gives_both_places_and_why_the_order_is_one_of_a_kind(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_ids(make_subject({"shots[1].order": 1})))

        assert issue.quote == (
            "shots[1].order is 1, as shots[0].order is; "
            "the shots play by this number, so each shot has one of its own"
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(shot_ids(make_subject({"shots[1].order": 1})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Number the shots again so that each order is used once, in the order they play.",
        )

    def test_a_third_shot_with_the_order_is_reported_against_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        issues = shot_ids(make_subject({"shots[2].order": 1, "shots[3].order": 1}))

        assert [issue.message for issue in issues] == [
            "Shot 's03' has the order 1, which is also the order of shot 's01'.",
            "Shot 's04' has the order 1, which is also the order of shot 's01'.",
        ]

    def test_the_order_counts_across_scenes(self, make_subject: MakeSubject) -> None:
        issue = one(shot_ids(make_subject({"shots[2].order": 2})))

        assert issue.path == "shots[2].order"

    def test_two_shots_swapped_in_the_list_keep_their_orders_apart(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_ids(make_subject({"shots": lambda old: [old[1], old[0], *old[2:]]})) == []
