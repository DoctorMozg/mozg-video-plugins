"""SHT-091: dance a generator draws badly (routines, spins, lifts, couple dances) and a brief that
asks for it in every shot; the audit of one film found every dance take bad and no judge caught it.
"""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from issue_docs import one, paths, skipped
from vocab_docs import MakeSubject, found

DANCE = "vocab.dance_routine"
NO_GENERATED_SHOT = "no shot of the package is generated"
SMALL_MOVES = "She rolls one shoulder, turns her head and flicks her hair, then holds the pose."


class TestRoutinesAndCoupleDances:
    @pytest.mark.parametrize(
        "action",
        [
            "She dances a full routine across the stage.",
            "He spins her in a pirouette as they dance.",
            "The dancer lifts her partner off the floor and turns.",
            "They waltz around the room.",
            "The couple slow dance in the middle of the floor.",
            "Two friends dance together under the lights.",
            "The choreography builds from footwork to a spin.",
        ],
    )
    def test_a_routine_a_spin_a_lift_or_a_couple_dance_is_a_warning(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        issue = one(found(DANCE, make_subject({"shots[1].action": action})))

        assert issue.path == "shots[1].action"
        assert issue.fix_kind is FixKind.CREATIVE
        assert "shoulder roll" in (issue.suggested_fix or "")

    @pytest.mark.parametrize(
        "action",
        [
            SMALL_MOVES,
            "She dances in place, a small shoulder roll and a head turn.",
            "The boat spins slowly on the water.",
            "He lifts the coil of rope and turns to the pier.",
            "The fisherman steps onto the pier.",
        ],
    )
    def test_small_moves_and_other_spins_are_left_alone(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        assert found(DANCE, make_subject({"shots[1].action": action})) == []

    def test_the_states_and_the_causal_beats_are_read_too(self, make_subject: MakeSubject) -> None:
        edits = {
            "shots[1].end_state": "they waltz",
            "shots[2].causal_beats": ["She spins into a dance routine"],
        }

        assert paths(found(DANCE, make_subject(edits))) == [
            "shots[1].end_state",
            "shots[2].causal_beats[0]",
        ]

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(DANCE, make_subject(base="kitchen"))) == NO_GENERATED_SHOT


class TestABriefThatAsksForDanceInEveryShot:
    @pytest.mark.parametrize(
        "constraint",
        [
            "Every shot holds 1 to 3 distinct dance moves.",
            "Dancing in all shots.",
            "Each clip shows the singer dancing.",
        ],
    )
    def test_dance_in_every_shot_is_a_warning(
        self, make_subject: MakeSubject, constraint: str
    ) -> None:
        issue = one(found(DANCE, make_subject({"brief.constraints": [constraint]})))

        assert issue.path == "brief.constraints[0]"
        assert issue.quote == constraint
        assert "some shots" in (issue.suggested_fix or "")

    @pytest.mark.parametrize(
        "constraint",
        [
            "A dance shot opens the chorus.",
            "Every shot is set in the harbour.",
            "No dancing in the verses.",
        ],
    )
    def test_dance_in_some_shots_or_every_shot_of_something_else_passes(
        self, make_subject: MakeSubject, constraint: str
    ) -> None:
        assert found(DANCE, make_subject({"brief.constraints": [constraint]})) == []
