"""SHT-092: a big vehicle that moves inside a take, and a gangway or airstair given no size; the
audit of one film found a yacht that drove away like a car, a gangway of about 50 m and a taxiing
jet that every judge passed.
"""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from issue_docs import one, paths, skipped
from vocab_docs import MakeSubject, found

VEHICLES = "vocab.vehicle_motion"
NO_GENERATED_SHOT = "no shot of the package is generated"
GANGWAY = {"props[0].name": "Boarding gangway", "props[0].spec": "steel gangway to the deck"}


class TestAVehicleThatMoves:
    @pytest.mark.parametrize(
        "action",
        [
            "The yacht drives away from the quay.",
            "A jet taxis along the apron.",
            "The train pulls out of the station.",
            "The plane takes off over the sea.",
            "The black car speeds past the pier.",
            "She watches the yacht sailing out of the bay.",
            "The airliner lands and rolls to a stop.",
            "The car launches from the curb.",
            "The car roars past the lens.",
            "The car lurches toward the lens.",
            "He rolls the car slowly forward.",
            "The car creeps along the kerb.",
            "The car eases to a halt.",
        ],
    )
    def test_a_big_vehicle_in_motion_is_a_warning(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        issue = one(found(VEHICLES, make_subject({"shots[1].action": action})))

        assert issue.path == "shots[1].action"
        assert issue.fix_kind is FixKind.CREATIVE
        assert "two shots" in (issue.suggested_fix or "")

    @pytest.mark.parametrize(
        "action",
        [
            "The yacht lies at the quay and its flag stirs.",
            "She steps off the train onto the platform.",
            "The car door opens and she steps out.",
            "The small blue boat drifts out through the harbour mouth.",
            "The fisherman drives a nail into the pier.",
            "The parked car's engine roars.",
            "She eases her grip on the car door.",
        ],
    )
    def test_a_vehicle_at_rest_a_small_boat_or_another_verb_is_left_alone(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        assert found(VEHICLES, make_subject({"shots[1].action": action})) == []

    def test_the_states_and_the_causal_beats_are_read_too(self, make_subject: MakeSubject) -> None:
        edits = {
            "shots[1].end_state": "the yacht sails away",
            "shots[2].causal_beats": ["the jet takes off"],
        }

        assert paths(found(VEHICLES, make_subject(edits))) == [
            "shots[1].end_state",
            "shots[2].causal_beats[0]",
        ]


class TestAGangwayWithoutASize:
    def test_a_gangway_with_no_size_is_a_warning(self, make_subject: MakeSubject) -> None:
        edits = {**GANGWAY, "props[0].size_cm": None}

        issue = one(found(VEHICLES, make_subject(edits)))

        assert issue.path == "props[0].size_cm"
        assert "gangway" in issue.message
        assert "length" in (issue.suggested_fix or "")

    @pytest.mark.parametrize("name", ["Airstair", "Air stair of the jet", "Boarding ramp"])
    def test_an_airstair_is_one_too(self, make_subject: MakeSubject, name: str) -> None:
        edits = {"props[0].name": name, "props[0].spec": "it", "props[0].size_cm": None}

        assert paths(found(VEHICLES, make_subject(edits))) == ["props[0].size_cm"]

    def test_a_gangway_with_a_size_passes(self, make_subject: MakeSubject) -> None:
        assert found(VEHICLES, make_subject(GANGWAY)) == []

    def test_a_size_with_no_axis_is_no_size(self, make_subject: MakeSubject) -> None:
        edits = {**GANGWAY, "props[0].size_axis": None}

        assert paths(found(VEHICLES, make_subject(edits))) == ["props[0].size_cm"]

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(VEHICLES, make_subject(base="kitchen"))) == NO_GENERATED_SHOT
