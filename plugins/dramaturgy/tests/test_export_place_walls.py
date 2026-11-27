"""The plate prompt of a place says which wall holds each of its doors, windows and stairs, so a
plate does not stand a door free in the room (CHR-029).
"""

from __future__ import annotations

from export_docs import EMPTY_PLACE, Json, MakeSubject, adding, plan_of, request
from test_export_place_views import view_plate

SUITE = "A hall with a tall cream double door in the left wall and windows in the far wall."
RULE = "Each door, window and stair is set in a wall and none stands free in the room"
CLAUSE = f"{RULE}: the door in the left wall, the windows in the far wall."
WITH_DOOR: Json = {"locations[0].spec": SUITE}


def plate(make_subject: MakeSubject, edits: Json, plate_id: str = "harbour-plate") -> str:
    return str(request(plan_of(make_subject, edits), plate_id)["input"]["prompt"])


class TestThePlateOfAPlace:
    def test_it_names_the_wall_of_each_element_after_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = plate(make_subject, WITH_DOOR)

        brief = "Wide view of the empty harbour at dawn"
        assert prompt.index(brief) < prompt.index(CLAUSE) < prompt.index(EMPTY_PLACE)

    def test_a_spec_with_no_wall_gets_the_rule_alone(self, make_subject: MakeSubject) -> None:
        prompt = plate(make_subject, {"locations[0].spec": "A hall with a cream door."})

        assert f"{RULE}. " in prompt
        assert f"{RULE}:" not in prompt

    def test_a_spec_with_no_element_adds_nothing(self, make_subject: MakeSubject) -> None:
        assert RULE not in plate(make_subject, {})

    def test_a_view_of_the_place_does_not_name_walls_its_camera_moved_from(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WITH_DOOR, **adding("assets", view_plate())}

        assert RULE not in plate(make_subject, edits, "harbour-view-b")

    def test_the_plate_of_a_prop_does_not_say_it(self, make_subject: MakeSubject) -> None:
        edits = {
            **WITH_DOOR,
            **adding(
                "assets",
                {
                    "id": "boat-plate",
                    "kind": "prop plate",
                    "subject_id": "boat",
                    "brief": "The boat.",
                    "source": "generate",
                },
            ),
        }

        assert RULE not in plate(make_subject, edits, "boat-plate")
