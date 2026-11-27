"""A take of a set refused when nothing it sends shows the set."""

from __future__ import annotations

from fal_judge_docs import place, shows
from fal_plan_docs import Json, pinned_checker, plan_of, plate, request
from falkit.plan_set_plates import set_plate_problems

PIER = shows(place=place("the pier"))
PIER_PLATE = plate(id="pier-plate", shows=PIER)
REFUSED = "shows.place is 'the pier', but no request it is built on shows that place"


def take(**changes: object) -> Json:
    return request(**({"id": "s01", "shows": PIER, "links": {"shot_id": "s01"}} | changes))


def problems(*requests: Json) -> list[str]:
    plan = plan_of(*requests)
    step = plan.step("s01")
    assert step is not None
    return set_plate_problems(plan, step)


class TestATakeOfASet:
    def test_a_take_drawn_from_words_alone_is_refused(self) -> None:
        found = problems(take())

        assert len(found) == 1
        assert found[0].startswith(REFUSED)
        assert "send the plate or a view of 'the pier'" in found[0]

    def test_a_take_built_on_the_plate_of_its_place_passes(self) -> None:
        assert problems(PIER_PLATE, take(depends_on=["pier-plate"])) == []

    def test_a_take_built_only_on_a_picture_of_another_place_is_refused(self) -> None:
        street = plate(id="street-plate", shows=shows(place=place("the street")))

        found = problems(street, take(depends_on=["street-plate"]))

        assert [each[: len(REFUSED)] for each in found] == [REFUSED]

    def test_a_take_built_on_its_place_at_another_hour_passes(self) -> None:
        # The floor plan stays; only the name, the time and the light change between the two.
        plan_text = "a wooden pier with a rail on the left and a lamp at the far end"
        dawn = plate(id="dawn-plate", shows=shows(place=place("the pier at dawn", spec=plan_text)))
        night = shows(place=place("the pier at night", spec=plan_text))

        assert problems(dawn, take(shows=night, depends_on=["dawn-plate"])) == []

    def test_a_take_built_on_another_floor_plan_under_another_name_is_refused(self) -> None:
        dawn = plate(id="dawn-plate", shows=shows(place=place("the pier at dawn", spec="a pier")))
        night = shows(place=place("the pier at night", spec="a pier with a boathouse"))

        found = problems(dawn, take(shows=night, depends_on=["dawn-plate"]))

        assert [each[:44] for each in found] == ["shows.place is 'the pier at night', but no r"]

    def test_a_take_that_sends_a_file_of_its_own_passes(self) -> None:
        own_file = {"duration": "4", "image_url": "@file:plates/pier.png"}

        assert problems(take(input=own_file)) == []

    def test_a_take_that_names_no_place_is_left_alone(self) -> None:
        assert problems(request(id="s01")) == []


class TestInTheCheck:
    def test_the_refusal_stops_only_the_take_it_is_about(self) -> None:
        described = take(input={"duration": "4", "prompt": "the tide comes in"})
        review = pinned_checker().review(plan_of(PIER_PLATE, described, film_folder="."))

        assert [each[: len(REFUSED)] for each in review.input_problems["s01"]] == [REFUSED]
        assert not any(REFUSED in each for each in review.plan_problems)
