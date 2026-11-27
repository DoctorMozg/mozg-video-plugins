"""SHT-024: a join keeps the camera side and the places of the subjects in the frame."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.ledger_joins import continuous_states
from dramakit.subject import Subject
from issue_docs import one, paths
from ledger_docs import BOAT, FISHERMAN, Edits, Json, at, staging
from ledger_join_docs import joined, same_side

MakeSubject = Callable[..., Subject]


class TestTheStaging:
    def test_the_same_staging_holds(self, make_subject: MakeSubject) -> None:
        edits = same_side((FISHERMAN, BOAT), (FISHERMAN, BOAT))

        assert continuous_states(make_subject(edits)) == []

    def test_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert continuous_states(make_subject()) == []

    def test_a_subject_in_only_one_of_the_shots_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = same_side((FISHERMAN,), (FISHERMAN, BOAT))

        assert continuous_states(make_subject(edits)) == []

    def test_a_reason_for_a_flip_is_not_a_reason_to_differ_at_a_join(
        self, make_subject: MakeSubject
    ) -> None:
        edits = joined(staging("a", FISHERMAN), staging("b", FISHERMAN, reason="The boat swings."))

        assert paths(continuous_states(make_subject(edits))) == ["shots[2].staging.camera_side"]

    @pytest.mark.parametrize(("before", "after"), [("a", "b"), ("b", "a")])
    def test_another_camera_side_is_flagged_at_the_side_of_the_later_shot(
        self, make_subject: MakeSubject, before: str, after: str
    ) -> None:
        edits = joined(staging(before, FISHERMAN), staging(after, FISHERMAN))

        assert paths(continuous_states(make_subject(edits))) == ["shots[2].staging.camera_side"]

    def test_the_subjects_mirrored_by_the_other_side_are_not_flagged_again(
        self, make_subject: MakeSubject
    ) -> None:
        edits = joined(
            staging("a", FISHERMAN, BOAT),
            staging("b", at("fisherman", "right", "left"), at("boat", "left", "right")),
        )

        assert paths(continuous_states(make_subject(edits))) == ["shots[2].staging.camera_side"]

    @pytest.mark.parametrize("screen", ["center", "right"])
    def test_another_place_across_the_frame_is_flagged_at_the_subject_of_the_later_shot(
        self, make_subject: MakeSubject, screen: str
    ) -> None:
        edits = same_side((FISHERMAN,), (at("fisherman", screen, "right"),))

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].staging.subjects[0].screen"
        ]

    @pytest.mark.parametrize("facing", ["left", "camera", "away"])
    def test_another_facing_is_flagged_at_the_subject_of_the_later_shot(
        self, make_subject: MakeSubject, facing: str
    ) -> None:
        edits = same_side((FISHERMAN,), (at("fisherman", "left", facing),))

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].staging.subjects[0].facing"
        ]

    def test_a_subject_that_moves_and_turns_is_flagged_for_both(
        self, make_subject: MakeSubject
    ) -> None:
        edits = same_side((FISHERMAN,), (at("fisherman", "right", "left"),))

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].staging.subjects[0].screen",
            "shots[2].staging.subjects[0].facing",
        ]

    def test_subjects_are_matched_by_id_not_by_their_place_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = same_side((FISHERMAN, BOAT), (BOAT, FISHERMAN))

        assert continuous_states(make_subject(edits)) == []

    def test_the_subjects_are_flagged_in_the_order_the_earlier_shot_lists_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = same_side(
            (FISHERMAN, BOAT), (at("boat", "right", "away"), at("fisherman", "center", "right"))
        )

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].staging.subjects[1].screen",
            "shots[2].staging.subjects[0].facing",
        ]

    @pytest.mark.parametrize(
        ("moved", "field", "was"),
        [
            pytest.param(at("fisherman", "right", "right"), "screen", "left", id="screen"),
            pytest.param(at("fisherman", "left", "left"), "facing", "right", id="facing"),
        ],
    )
    def test_the_path_names_the_place_where_the_later_shot_lists_the_subject(
        self, make_subject: MakeSubject, moved: Json, field: str, was: str
    ) -> None:
        edits = same_side((FISHERMAN, BOAT), (BOAT, moved))

        issue = one(continuous_states(make_subject(edits)))

        assert issue.path == f"shots[2].staging.subjects[1].{field}"
        assert f"shots[1].staging.subjects[0].{field} is '{was}'" in issue.quote

    def test_the_mismatches_come_in_the_order_the_joins_play(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[3].transition": "continuous",
            "shots[2].staging.subjects[0].screen": "right",
        }

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].staging.subjects[0].screen",
            "shots[3].staging.camera_side",
        ]

    def test_a_subject_listed_twice_counts_where_it_is_first_listed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = same_side(
            (FISHERMAN, at("fisherman", "right", "left")),
            (FISHERMAN, at("fisherman", "center", "away")),
        )

        assert continuous_states(make_subject(edits)) == []

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(joined(None, staging("b", FISHERMAN)), id="the earlier shot"),
            pytest.param(joined(staging("a", FISHERMAN), None), id="the later shot"),
        ],
    )
    def test_a_shot_without_staging_is_not_compared(
        self, make_subject: MakeSubject, edits: Edits
    ) -> None:
        assert continuous_states(make_subject(edits)) == []

    def test_each_subject_is_flagged_on_its_own(self, make_subject: MakeSubject) -> None:
        edits = same_side(
            (FISHERMAN, BOAT), (at("fisherman", "center", "right"), at("boat", "right", "away"))
        )

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].staging.subjects[0].screen",
            "shots[2].staging.subjects[1].facing",
        ]
