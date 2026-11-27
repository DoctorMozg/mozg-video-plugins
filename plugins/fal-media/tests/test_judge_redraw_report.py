"""The report of a redraw: the cheaper restagings the failure registry names, each priced."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import answered, fixable, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import framed_clip, scan_of
from fal_redraw_docs import SCENE_CALL, fault, redraw_for, scene
from falkit.command import EXIT_OK
from falkit.estimate import Estimate
from falkit.failure_registry import Restaging, shipped_registry
from falkit.judge_answer import QuestionAnswer
from falkit.judge_redraw_report import (
    RESTAGINGS_HEADING,
    PricedRestaging,
    Redrawn,
    offered_restagings,
    redraw_document,
    redraw_text,
    restaged_input,
)
from falkit.judge_sheet import SheetQuestion

MakeJudge = Callable[..., JudgeRig]
CALM = scan_of(72)
CONTACT_STAGINGS = ["contact_sentence", "medium_size", "move_off_impact", "contact_insert"]


def failed(key: str, tag: str) -> QuestionAnswer:
    question = SheetQuestion("Q1", key, "critical", tag, "Does it hold?", "a fault")
    return QuestionAnswer(question, "fail", "critical", "frame 2: the fault", "Mend it.")


def ids(offered: tuple[tuple[str, Restaging], ...]) -> list[tuple[str, str]]:
    return [(tag, staging.id) for tag, staging in offered]


def staging(tag: str, name: str) -> Restaging:
    return next(each for each in shipped_registry().records[tag].restagings if each.id == name)


def priced(tag: str, name: str, expected: float | None = 1.0) -> PricedRestaging:
    estimate = (
        None
        if expected is None
        else Estimate("fal-ai/x", "x", expected, expected * 1.05, (), (), (), ())
    )
    problem = None if expected is not None else "the length of the take is not known"
    return PricedRestaging(tag, staging(tag, name), estimate, problem)


def redrawn(*restagings: PricedRestaging) -> Redrawn:
    edit = redraw_for((scene(),), "scene", SCENE_CALL, anatomy=fault())
    return Redrawn(
        edit, "fal-ai/x", None, "unpriced", Path("plan.json"), "flat", "flat", restagings
    )


class TestWhatIsOffered:
    def test_a_contact_fault_on_a_take_is_offered_every_contact_staging_in_order(self) -> None:
        offered = offered_restagings([failed("contact", "other")], take=True)

        assert ids(offered) == [("other", name) for name in CONTACT_STAGINGS]

    def test_a_still_is_not_offered_a_staging_that_sets_a_length(self) -> None:
        offered = offered_restagings([failed("contact", "other")], take=False)

        assert ids(offered) == [("other", name) for name in CONTACT_STAGINGS[:-1]]

    def test_a_staging_meant_for_one_question_is_not_offered_for_another_of_the_tag(self) -> None:
        assert offered_restagings([failed("action", "other")], take=True) == ()

    def test_a_named_question_fits_by_the_part_before_the_colon(self) -> None:
        offered = offered_restagings([failed("face_unlike:Mara", "face_unlike")], take=False)

        assert ids(offered) == [("face_unlike", "closer_size")]

    def test_two_faults_of_one_tag_offer_its_stagings_once(self) -> None:
        faults = [failed("anatomy", "anatomy"), failed("limbs_merge", "anatomy")]

        assert ids(offered_restagings(faults, take=True)) == [("anatomy", "hands_apart")]

    def test_the_stagings_follow_the_order_of_the_faults(self) -> None:
        faults = [failed("people_count", "artefact"), failed("anatomy", "anatomy")]

        assert ids(offered_restagings(faults, take=True)) == [
            ("artefact", "fewer_things"),
            ("anatomy", "hands_apart"),
        ]

    def test_a_tag_with_no_staging_offers_none(self) -> None:
        assert offered_restagings([failed("support", "support")], take=True) == ()


class TestTheInputPriced:
    def test_a_staging_without_a_length_is_priced_on_the_redraw_input(self) -> None:
        fields = {"prompt": "she turns", "duration": "10"}

        assert restaged_input(fields, staging("other", "medium_size")) == fields

    @pytest.mark.parametrize(
        ("duration", "expected"),
        [("10", "5"), (10, 5), (None, 5)],
        ids=["digits", "number", "none"],
    )
    def test_a_length_is_written_as_the_request_writes_its_duration(
        self, duration: object, expected: object
    ) -> None:
        fields: dict[str, object] = {"prompt": "she turns"}
        if duration is not None:
            fields["duration"] = duration

        found = restaged_input(fields, staging("other", "contact_insert"))

        assert found == {"prompt": "she turns", "duration": expected}
        assert fields.get("duration") == duration


class TestTheText:
    def test_without_a_staging_the_report_has_no_heading(self) -> None:
        assert RESTAGINGS_HEADING not in redraw_text(redrawn())

    def test_each_staging_follows_the_price_with_its_length_and_its_own_price(self) -> None:
        lines = redraw_text(
            redrawn(priced("other", "medium_size"), priced("other", "contact_insert", None))
        ).splitlines()
        start = lines.index(RESTAGINGS_HEADING)

        assert lines[start - 1].startswith("  price: ")
        assert lines[start + 1 : start + 3] == [
            "    medium_size (other): "
            + staging("other", "medium_size").text
            + "; expected $1.00, worst case $1.05",
            "    contact_insert (other): "
            + staging("other", "contact_insert").text
            + " (5 s); not known (the length of the take is not known)",
        ]

    def test_the_heading_says_it_is_advice_and_changes_nothing(self) -> None:
        assert "UNTESTED" in RESTAGINGS_HEADING
        assert "the plan is not changed" in RESTAGINGS_HEADING


class TestTheDocument:
    def test_each_staging_has_its_tag_text_length_and_price(self) -> None:
        document = redraw_document(
            redrawn(priced("anatomy", "hands_apart", 2.0), priced("cut", "shorter_take", None))
        )

        assert document["restagings"] == [
            {
                "tag": "anatomy",
                "id": "hands_apart",
                "text": staging("anatomy", "hands_apart").text,
                "seconds": None,
                "price": {"expected_usd": 2.0, "worst_case_usd": 2.1},
                "price_problem": None,
            },
            {
                "tag": "cut",
                "id": "shorter_take",
                "text": staging("cut", "shorter_take").text,
                "seconds": 5,
                "price": None,
                "price_problem": "the length of the take is not known",
            },
        ]

    def test_no_staging_is_an_empty_list(self) -> None:
        assert redraw_document(redrawn())["restagings"] == []


@pytest.fixture
def taken(make_judge: MakeJudge) -> JudgeRig:
    """A first frame and the take sent it, both drawn, the take's scan kept."""
    laid = make_judge(still("from", shows=shows(people=[person()])), framed_clip("from"))
    laid.lay(Laid("from"), Laid("shot", kind="video", seconds=3.0))
    laid.keep_scan("shot", CALM)
    return laid


def take_answer(rig: JudgeRig, **by_key: object) -> Path:
    return rig.write_answer(answered(rig.take_sheet("shot", CALM), **by_key))


class TestTheCommand:
    def test_a_staging_of_a_set_length_is_priced_at_that_length(self, taken: JudgeRig) -> None:
        done = taken.redraw(
            "shot", take_answer(taken, scene_flash=fixable() | {"cells": ["1.2", "1.4"]}), "--json"
        )

        assert done.status == EXIT_OK, done.err
        document = json.loads(done.out)
        [shorter] = document["restagings"]
        assert (shorter["tag"], shorter["id"], shorter["seconds"]) == ("cut", "shorter_take", 5)
        # The take asks no length, so its redraw is priced at the longest clip; 5 s cost less.
        assert 0 < shorter["price"]["worst_case_usd"] < document["price"]["worst_case_usd"]

    def test_a_staging_without_a_length_costs_what_the_redraw_costs(self, taken: JudgeRig) -> None:
        done = taken.redraw("shot", take_answer(taken, anatomy=fixable()), "--json")

        document = json.loads(done.out)
        assert [each["id"] for each in document["restagings"]] == ["hands_apart"]
        assert document["restagings"][0]["price"] == document["price"]

    def test_the_text_lists_the_stagings_and_the_plan_holds_none_of_them(
        self, taken: JudgeRig
    ) -> None:
        done = taken.redraw("shot", take_answer(taken, anatomy=fixable()))

        assert RESTAGINGS_HEADING in done.out.splitlines()
        assert "hands_apart" not in taken.plan_text()

    def test_a_picture_drawn_again_is_offered_the_stagings_of_its_faults_too(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("from", shows=shows(people=[person()])), framed_clip("from"))
        rig.lay(Laid("from"))
        # The first frame of a take is drawn again for its framing; the fault beside it has the
        # stagings.
        framing = fixable("frame 1: a wide shot") | {"fix": "The camera is close."}
        sheet = sheet_in(rig.plan_now(), "from")
        answer = rig.write_answer(answered(sheet, framing=framing, anatomy=fixable()))

        done = rig.redraw("from", answer, "--json")

        assert done.status == EXIT_OK, done.err
        document = json.loads(done.out)

        assert [each["id"] for each in document["restagings"]] == ["hands_apart"]
