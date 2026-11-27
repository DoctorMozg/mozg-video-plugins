"""A take that opens on the plate of its place: the view of the place offered in its stead."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import answered, fixable, place, shows
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import scan_of
from fal_plan_docs import clip_from, parsed, plan, plate
from falkit.command import EXIT_OK
from falkit.judge_answer import QuestionAnswer
from falkit.judge_place_view import PlateOpening, plate_opening
from falkit.judge_redraw_report import offered_restagings
from falkit.judge_sheet import SheetQuestion
from falkit.plan_model import Plan

MakeJudge = Callable[..., JudgeRig]
Json = dict[str, object]
OFFICE = place("the office")
VIEW_MISSING = "place_view_missing"


def fault(key: str, tag: str, from_s: float | None = 1.3) -> QuestionAnswer:
    question = SheetQuestion("Q1", key, "critical", tag, "Does it hold?", "a fault")
    seen = "cells 1.6 and 1.7"
    return QuestionAnswer(question, "fail", "critical", seen, "Hold it.", from_s=from_s)


def place_picture(step_id: str, *needs: str, **changes: object) -> Json:
    """An image request that shows the office and nothing else; `needs` are the plates it edits."""
    body = plate(id=step_id, shows=shows(people=[], props=[], place=OFFICE), depends_on=list(needs))
    return body | changes


def take(*sent: str, **changes: object) -> Json:
    """A take sent these pictures, the first of them the setting."""
    context = {"size": "medium", "angle": "eye level"}
    body = clip_from(*sent, shows=shows(place=OFFICE), context=context)
    body["input"] = dict(body["input"]) | {"prompt": "she walks in"}  # type: ignore[call-overload]
    return body | changes


def plan_with(*requests: Json) -> Plan:
    return parsed(plan(*requests, contract_version="0.10.0"))


def opening_in(document: Plan, *faults: QuestionAnswer) -> PlateOpening | None:
    step = document.step("shot")
    assert step is not None
    return plate_opening(faults, document, step)


CUT = fault("cut_seen:32", "cut")
HOLD = fault("static_holds", "pull_out")


class TestWhenATakeOpensOnThePlate:
    def test_a_cut_in_the_first_seconds_of_a_take_sent_the_plate_of_its_place(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        assert opening_in(document, CUT) == PlateOpening("base", (), "a medium shot, eye level")

    def test_a_locked_camera_that_pulls_out_early_is_the_same(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        found = opening_in(document, HOLD)

        assert found is not None
        assert found.plate == "base"

    def test_the_views_of_the_plate_the_plan_holds_are_named_in_the_plan_order(self) -> None:
        document = plan_with(
            place_picture("base"),
            place_picture("side", "base"),
            place_picture("back", "base"),
            take("base"),
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side", "back")

    def test_a_view_of_another_place_or_one_that_shows_a_person_is_no_view_of_this_one(
        self,
    ) -> None:
        away = shows(people=[], place=place("the alley"))
        elsewhere = place_picture("alley", "base", shows=away)
        crowd = shows(people=[{"name": "Mara"}], place=OFFICE)
        crowded = place_picture("crowd", "base", shows=crowd)
        document = plan_with(place_picture("base"), elsewhere, crowded, take("base"))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ()

    def test_a_picture_of_the_place_that_shows_a_prop_is_no_view_of_it(self) -> None:
        held = place_picture("held", "base", shows=shows(props=[{"name": "a lamp"}], place=OFFICE))
        document = plan_with(place_picture("base"), held, take("base"))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ()

    def test_the_view_of_another_plate_of_the_place_is_not_one_the_take_could_swap_in(
        self,
    ) -> None:
        document = plan_with(
            place_picture("base"),
            place_picture("other-base"),
            place_picture("other-side", "other-base"),
            take("base"),
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ()

    def test_a_picture_made_again_or_mended_is_no_second_view(self) -> None:
        document = plan_with(
            place_picture("base"),
            place_picture("side", "base"),
            place_picture("side-redraw1", "base", redraws="side"),
            place_picture("side-fix1", "base", fixes="side"),
            take("base"),
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side",)

    def test_a_reference_to_a_request_the_plan_lacks_is_passed_over(self) -> None:
        unstated = plate(id="plain")
        document = plan_with(unstated, place_picture("base"), take("gone", "plain", "base"))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.plate == "base"

    def test_a_take_with_no_context_is_described_as_its_own(self) -> None:
        bare = {key: value for key, value in take("base").items() if key != "context"}
        document = plan_with(place_picture("base"), bare)

        found = opening_in(document, CUT)

        assert found is not None
        assert found.shot == "its own size and angle"

    def test_the_shot_is_described_by_the_size_and_angle_it_asked(self) -> None:
        document = plan_with(
            place_picture("base"), take("base", context={"size": "close", "angle": "high"})
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.shot == "a close shot, high"

    def test_a_shot_that_asked_no_size_is_described_as_its_own(self) -> None:
        document = plan_with(place_picture("base"), take("base", context={"movement": "static"}))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.shot == "its own size and angle"

    def test_the_setting_is_found_among_the_pictures_sent_not_by_their_order(self) -> None:
        face = plate(id="face", shows=shows(people=[{"name": "Mara"}], place=OFFICE))
        document = plan_with(face, place_picture("base"), take("face", "base"))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.plate == "base"


SEEN = {"side": "a", "size": "wide", "angle": "eye"}


def viewed(step_id: str, *needs: str, **changes: object) -> Json:
    """A picture of the office that its request marks as a view of the place."""
    marked = shows(people=[], props=[], place=place("the office", view=SEEN))
    return place_picture(step_id, *needs, shows=marked, **changes)


class TestAPlanThatMarksItsViews:
    """From generation-plan 0.11.0 a picture of a view says so in `shows.place.view`."""

    def test_the_marked_pictures_that_edit_the_plate_are_its_views(self) -> None:
        document = plan_with(place_picture("base"), viewed("side", "base"), take("base"))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side",)

    def test_an_edit_of_the_plate_without_the_mark_is_no_view_once_the_place_marks_its_own(
        self,
    ) -> None:
        document = plan_with(
            place_picture("base"),
            viewed("side", "base"),
            place_picture("sharper", "base"),
            take("base"),
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side",)

    def test_a_marked_picture_is_a_view_with_no_edit_of_a_plate_behind_it(self) -> None:
        document = plan_with(viewed("side"), take("side"))

        assert opening_in(document, CUT) is None

    def test_a_take_sent_a_redraw_of_a_view_was_sent_a_view(self) -> None:
        document = plan_with(
            place_picture("base"),
            viewed("side", "base"),
            viewed("side-redraw1", "base", redraws="side"),
            take("side-redraw1"),
        )

        assert opening_in(document, CUT) is None

    def test_a_redraw_of_a_marked_view_is_no_second_view(self) -> None:
        document = plan_with(
            place_picture("base"),
            viewed("side", "base"),
            viewed("side-redraw1", "base", redraws="side"),
            take("base"),
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side",)

    def test_a_take_that_names_a_view_does_not_make_the_pictures_marked(self) -> None:
        staged = shows(place=place("the office", view=SEEN))
        document = plan_with(
            place_picture("base"), place_picture("side", "base"), take("base", shows=staged)
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side",)

    def test_a_view_of_another_place_does_not_turn_this_place_to_its_marks(self) -> None:
        elsewhere = shows(people=[], place=place("the alley", view=SEEN))
        document = plan_with(
            place_picture("base"),
            place_picture("alley-side", "base", shows=elsewhere),
            place_picture("side", "base"),
            take("base"),
        )

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ("side",)

    def test_a_plate_with_no_mark_and_no_unmarked_view_holds_no_view(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        found = opening_in(document, CUT)

        assert found is not None
        assert found.views == ()


class TestWhenItDoesNot:
    def test_the_cut_comes_after_the_opening_seconds(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        assert opening_in(document, fault("cut_seen:63", "cut", 2.6)) is None

    def test_a_cut_at_the_last_opening_second_still_counts(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        assert opening_in(document, fault("cut_seen:60", "cut", 2.5)) is not None

    def test_a_fault_that_names_no_cells_has_no_second(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        assert opening_in(document, fault("static_holds", "pull_out", None)) is None

    def test_a_fault_that_is_neither_a_cut_nor_a_pull_out(self) -> None:
        document = plan_with(place_picture("base"), take("base"))

        assert opening_in(document, fault("action", "other")) is None

    def test_an_early_cut_beside_a_late_one_still_counts(self) -> None:
        document = plan_with(place_picture("base"), take("base"))
        late = fault("cut_seen:90", "cut", 3.7)

        assert opening_in(document, late, CUT) is not None

    def test_a_plate_that_edits_a_picture_of_another_place_is_still_the_plate(self) -> None:
        style = place_picture("alley", shows=shows(people=[], place=place("the alley")))
        document = plan_with(style, place_picture("base", "alley"), take("base"))

        assert opening_in(document, CUT) is not None

    def test_a_still_is_not_a_take_that_opens_anywhere(self) -> None:
        sent = {"prompt": "the office from the side", "image_urls": ["@ref:base"]}
        document = plan_with(place_picture("base"), place_picture("side", "base", input=sent))
        step = document.step("side")
        assert step is not None

        assert plate_opening([CUT], document, step) is None

    def test_the_take_was_sent_a_view_already(self) -> None:
        document = plan_with(place_picture("base"), place_picture("side", "base"), take("side"))

        assert opening_in(document, CUT) is None

    def test_the_take_is_sent_no_picture_of_its_place(self) -> None:
        face = plate(id="face", shows=shows(people=[{"name": "Mara"}], place=OFFICE))
        document = plan_with(face, take("face"))

        assert opening_in(document, CUT) is None

    def test_the_take_names_no_place(self) -> None:
        document = plan_with(place_picture("base"), take("base", shows=shows(people=[])))

        assert opening_in(document, CUT) is None

    def test_neither_the_take_nor_the_picture_names_a_place(self) -> None:
        nowhere = place_picture("base", shows=shows(people=[]))
        document = plan_with(nowhere, take("base", shows=shows(people=[])))

        assert opening_in(document, CUT) is None

    def test_the_picture_sent_shows_another_place(self) -> None:
        elsewhere = place_picture("base", shows=shows(people=[], place=place("the alley")))
        document = plan_with(elsewhere, take("base"))

        assert opening_in(document, CUT) is None

    def test_a_take_sent_no_picture_at_all(self) -> None:
        asked = take("base") | {"input": {"duration": "4"}, "depends_on": []}
        document = plan_with(place_picture("base"), asked)

        assert opening_in(document, CUT) is None


class TestWhatIsOffered:
    def test_a_held_view_is_named_with_the_shot_it_has_to_match(self) -> None:
        opening = PlateOpening("base", ("side", "back"), "a medium shot, eye level")

        offered = offered_restagings([CUT], take=True, opening=opening)

        [(tag, staging)] = [each for each in offered if each[1].id == "place_view"]
        assert tag == "cut"
        assert "(a medium shot, eye level)" in staging.text
        assert "side, back" in staging.text
        assert "{" not in staging.text

    def test_with_no_view_held_the_missing_one_is_named_instead(self) -> None:
        opening = PlateOpening("base", (), "a medium shot, eye level")

        offered = offered_restagings([CUT], take=True, opening=opening)

        [(_, staging)] = [each for each in offered if each[1].id == VIEW_MISSING]
        assert "place_view" not in [each.id for _, each in offered]
        assert "(a medium shot, eye level)" in staging.text

    def test_a_cut_and_a_pull_out_of_one_take_offer_the_view_once(self) -> None:
        opening = PlateOpening("base", ("side",), "a close shot, low")

        offered = offered_restagings([HOLD, CUT], take=True, opening=opening)

        assert [staging.id for _, staging in offered].count("place_view") == 1

    def test_a_take_that_does_not_open_on_the_plate_is_offered_neither(self) -> None:
        ids = [staging.id for _, staging in offered_restagings([CUT, HOLD], take=True)]

        assert "place_view" not in ids
        assert VIEW_MISSING not in ids

    def test_a_fault_of_another_tag_is_not_offered_the_view_even_when_the_take_opens_so(
        self,
    ) -> None:
        opening = PlateOpening("base", ("side",), "a medium shot, eye level")

        assert offered_restagings([fault("action", "other")], take=True, opening=opening) == ()

    def test_a_still_is_offered_none(self) -> None:
        opening = PlateOpening("base", ("side",), "a medium shot, eye level")

        assert offered_restagings([CUT], take=False, opening=opening) == ()


@pytest.fixture
def taken(make_judge: MakeJudge) -> JudgeRig:
    """A plate and two views of one place, and a take sent the plate, its scan kept."""
    rig = make_judge(
        place_picture("base"),
        place_picture("side", "base"),
        place_picture("back", "base"),
        take("base", id="shot"),
    )
    rig.lay(Laid("base"), Laid("shot", kind="video", seconds=3.0))
    rig.keep_scan("shot", scan_of(72))
    return rig


def cut_answer(rig: JudgeRig, cells: list[str]) -> Path:
    sheet = rig.take_sheet("shot", scan_of(72))
    return rig.write_answer(answered(sheet, scene_flash=fixable() | {"cells": cells}))


class TestTheCommand:
    def test_a_cut_at_the_start_offers_the_views_the_plan_holds(self, taken: JudgeRig) -> None:
        done = taken.redraw("shot", cut_answer(taken, ["1.2", "1.3"]), "--json")

        assert done.status == EXIT_OK, done.err
        offered = {each["id"]: each for each in json.loads(done.out)["restagings"]}
        assert "side, back" in offered["place_view"]["text"]
        assert offered["place_view"]["tag"] == "cut"
        assert VIEW_MISSING not in offered

    def test_the_plan_is_not_changed_by_the_offer(self, taken: JudgeRig) -> None:
        done = taken.redraw("shot", cut_answer(taken, ["1.2", "1.3"]))

        assert done.status == EXIT_OK, done.err
        assert "place_view" in done.out
        sent = taken.request_now("shot-redraw1")["input"]
        assert isinstance(sent, dict)
        assert sent["image_urls"] == ["@ref:base"]

    def test_a_cut_late_in_the_take_offers_no_view(self, make_judge: MakeJudge) -> None:
        rig = make_judge(
            place_picture("base"), place_picture("side", "base"), take("base", id="shot")
        )
        rig.lay(Laid("base"), Laid("shot", kind="video", seconds=3.0))
        rig.keep_scan("shot", scan_of(72))

        done = rig.redraw("shot", cut_answer(rig, ["1.12"]), "--json")

        assert done.status == EXIT_OK, done.err
        ids = [each["id"] for each in json.loads(done.out)["restagings"]]
        assert "place_view" not in ids
