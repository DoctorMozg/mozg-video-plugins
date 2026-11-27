"""CHR-009 and CHR-019 on the brief of a plate that shows a state the episode starts: the state
record the package carries is read by both, so they agree on the wording."""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.ledger_anchors import anchors_verbatim
from dramakit.vocab_states import passing_states
from package_docs import MakeSubject

SOAKED_OUTFIT = "yellow oilskin coat soaked through, dark trousers, rubber boots"
# The plate edits the sheet of the fisherman for one change, as drama-bible words it.
STATE_PLATE: Json = {
    "id": "fisherman-soaked",
    "kind": "character reference",
    "subject_id": "fisherman",
    "depends_on": ["fisherman-ref"],
    "source": "generate",
    "brief": (
        "The fisherman on the same plain ground, the sheet edited for one change only: male, "
        f"late 50s, short grey hair under a dark wool cap, {SOAKED_OUTFIT}, calm and weathered."
    ),
}
STARTS_SOAKED: Json = {
    "series_delta": {
        "states_started": [
            {
                "subject": "fisherman",
                "state": "soaked",
                "parent": "base",
                "changes": {"outfit": SOAKED_OUTFIT},
                "reason": "The storm broke over the pier and soaked him through.",
                "at": "s02",
            }
        ]
    }
}
WITH_PLATE: Json = {"assets": lambda old: [*old, STATE_PLATE]}
PLATE_PATH = "assets[2].brief"


def edits(*parts: Json) -> Json:
    merged: Json = {}
    for part in parts:
        merged.update(part)
    return merged


class TestAPlateOfAStateTheEpisodeStarts:
    def test_without_the_state_record_both_rules_hold_the_wording_against_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(WITH_PLATE)

        assert [each.path for each in anchors_verbatim(subject)] == [PLATE_PATH]
        assert PLATE_PATH in [each.path for each in passing_states(subject)]

    def test_the_outfit_the_state_gives_stands_in_place_of_the_anchor_outfit(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(edits(WITH_PLATE, STARTS_SOAKED))

        assert anchors_verbatim(subject) == []

    def test_a_state_the_record_names_is_not_told_again_in_the_plate(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(edits(WITH_PLATE, STARTS_SOAKED))

        assert PLATE_PATH not in [each.path for each in passing_states(subject)]

    def test_the_other_anchors_are_still_asked_for(self, make_subject: MakeSubject) -> None:
        plate = {**STATE_PLATE, "brief": f"The fisherman, {SOAKED_OUTFIT}, calm and weathered."}
        subject = make_subject(edits({"assets": lambda old: [*old, plate]}, STARTS_SOAKED))

        found = anchors_verbatim(subject)

        assert [each.path for each in found] == [PLATE_PATH]
        assert "hair" in found[0].message

    def test_a_state_of_another_subject_covers_nothing(self, make_subject: MakeSubject) -> None:
        other = {
            "series_delta": {
                "states_started": [
                    {**STARTS_SOAKED["series_delta"]["states_started"][0], "subject": "boat"}
                ]
            }
        }
        subject = make_subject(edits(WITH_PLATE, other))

        assert [each.path for each in anchors_verbatim(subject)] == [PLATE_PATH]
        assert PLATE_PATH in [each.path for each in passing_states(subject)]


@pytest.mark.parametrize(
    ("field", "given", "anchor"),
    [
        ("hair", "hair plastered flat", "short grey hair under a dark wool cap"),
        ("base_expression", "shivering and grim", "calm and weathered"),
    ],
)
def test_a_state_that_changes_another_anchor_gives_that_one(
    make_subject: MakeSubject, field: str, given: str, anchor: str
) -> None:
    started = STARTS_SOAKED["series_delta"]["states_started"][0]
    state = {"series_delta": {"states_started": [{**started, "changes": {field: given}}]}}
    brief = str(STATE_PLATE["brief"]).replace(
        SOAKED_OUTFIT, "yellow oilskin coat, dark trousers, rubber boots"
    )
    plate = {**STATE_PLATE, "brief": brief.replace(anchor, given)}

    subject = make_subject(edits({"assets": lambda old: [*old, plate]}, state))

    assert anchors_verbatim(subject) == []
