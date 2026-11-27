"""A view of a place may light itself: a take staged from it and the plate of the view say the
view's light and not the light the whole place has, such as the lamps of a cabin in an apron view.
"""

from __future__ import annotations

from export_docs import Json, MakeSubject, adding, plan_of, request

CABIN: Json = {
    "locations[0].lighting": "warm cabin lamps over dark wood",
    "locations[0].light": [{"source": "cabin lamps", "side": "above"}],
}
DAYLIGHT = "flat overcast daylight"


def apron(**view: object) -> Json:
    return {
        "id": "harbour-apron",
        "kind": "location view",
        "subject_id": "harbour",
        "brief": "The apron in front of the cabin, empty.",
        "depends_on": ["harbour-plate"],
        "source": "generate",
        "place_view": {
            "side": "a",
            "size": "medium",
            "angle": "eye",
            "faces": "the apron",
            **view,
        },
    }


def staged_from(**view: object) -> Json:
    return {
        **CABIN,
        **adding("assets", apron(**view)),
        "shots[1].place_view": "harbour-apron",
    }


class TestATakeStagedFromAView:
    def test_the_light_of_the_view_replaces_the_light_of_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        take = request(plan_of(make_subject, staged_from(light=DAYLIGHT)), "s02")
        prompt = str(take["input"]["prompt"])

        assert DAYLIGHT in prompt.split("Setting: ")[1].split(". ")[0]
        assert "cabin lamps" not in prompt
        assert "Light the fisherman as the setting is lit." in prompt

    def test_what_the_take_shows_carries_the_light_of_the_view(
        self, make_subject: MakeSubject
    ) -> None:
        shows = request(plan_of(make_subject, staged_from(light=DAYLIGHT)), "s02")["shows"]

        assert shows["place"]["lighting"] == DAYLIGHT
        assert "light" not in shows

    def test_a_view_with_no_light_of_its_own_keeps_the_light_of_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        take = request(plan_of(make_subject, staged_from()), "s02")

        assert "by cabin lamps from above" in take["input"]["prompt"]
        assert take["shows"]["light"] == [{"source": "cabin lamps", "side": "above"}]


class TestThePlateOfAView:
    def test_it_says_the_light_of_the_view_and_does_not_borrow_that_of_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, staged_from(light=DAYLIGHT)), "harbour-apron")
        prompt = str(plate["input"]["prompt"])

        assert f"The light in this picture is {DAYLIGHT}." in prompt
        assert "light of this place" not in prompt
        assert "materials, fittings and colours of this place" in prompt

    def test_without_a_light_of_its_own_the_place_is_the_reference_for_light(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, staged_from()), "harbour-apron")

        assert "colours and light of this place" in plate["input"]["prompt"]
