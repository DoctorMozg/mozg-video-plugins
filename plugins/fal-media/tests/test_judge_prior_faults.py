"""The questions a redraw or a fix is asked about what its chain's earlier requests failed on."""

from __future__ import annotations

from fal_judge_docs import a_clip_request, still, toy_plan
from fal_plan_docs import parsed
from falkit.judge_prior_faults import MAX_FAULT_QUESTIONS, fault_questions
from falkit.judge_sheet import Sheet, build_sheet
from falkit.judge_shows import Asked

SHOUT = "the smile becomes a shouting open mouth"


def sheet_of_redraw(*faults: str, redraws: bool = True, kind: str = "video") -> Sheet:
    link = {"redraws": "first"} if redraws else {}
    make = a_clip_request if kind == "video" else still
    plan = parsed(toy_plan(make("first"), make("second", **link)))
    step = plan.step("second")
    assert step is not None
    return build_sheet(plan, step, earlier_faults=faults)


def fault_keys(sheet: Sheet) -> list[str]:
    return [each.key for each in sheet.questions if each.key.startswith("earlier_fault")]


class TestTheSheetOfARedraw:
    def test_each_earlier_fault_is_asked_in_its_own_words(self) -> None:
        sheet = sheet_of_redraw(SHOUT, "a kettle whistles")

        [first, second] = [each for each in sheet.questions if each.key.startswith("earlier_")]
        assert SHOUT in first.ask
        assert "a kettle whistles" in second.ask
        assert "every cell, not only the first and last" in first.look_for
        assert first.timed
        assert first.evidence_required

    def test_a_fix_is_asked_too(self) -> None:
        plan = parsed(toy_plan(still("first"), still("second", fixes="first")))
        step = plan.step("second")
        assert step is not None

        sheet = build_sheet(plan, step, earlier_faults=(SHOUT,))

        [asked] = [each for each in sheet.questions if each.key.startswith("earlier_")]
        assert not asked.timed
        assert "whole picture" in asked.look_for

    def test_a_long_fault_is_asked_whole_in_one_line(self) -> None:
        fault = "the baker's left hand holds the piping bag with six fingers\nand a bent thumb"

        [asked] = [each for each in sheet_of_redraw(fault).questions if each.key.endswith(":1")]

        assert " ".join(fault.split()) in asked.ask
        assert "..." not in asked.ask

    def test_a_request_that_draws_nothing_again_is_not_asked(self) -> None:
        assert fault_keys(sheet_of_redraw(SHOUT, redraws=False)) == []

    def test_a_redraw_with_no_earlier_fault_gets_the_plain_sheet(self) -> None:
        assert fault_keys(sheet_of_redraw()) == []

    def test_the_questions_change_the_fingerprint_of_the_sheet(self) -> None:
        assert sheet_of_redraw(SHOUT).fingerprint != sheet_of_redraw().fingerprint


class TestHowManyAreAsked:
    def test_at_most_six_the_nearest_first(self) -> None:
        faults = [
            "a zebra crosses",
            "a kettle whistles",
            "a lantern swings",
            "a pigeon lands",
            "a ladder tips",
            "a trumpet sounds",
            "a rainbow forms",
            "a tractor passes",
        ]

        sheet = sheet_of_redraw(*faults)

        asked = [each.ask for each in sheet.questions if each.key.startswith("earlier_")]
        assert len(asked) == MAX_FAULT_QUESTIONS == 6
        assert "a zebra crosses" in asked[0]
        assert "a trumpet sounds" in asked[-1]

    def test_a_fault_another_question_already_asks_is_left_out(self) -> None:
        others = [
            Asked("morphing", "critical", "artefact", "Do the props keep their shape and size?", "")
        ]

        found = fault_questions(["the props change shape and size", SHOUT], others, take=True)

        assert [each.ask for each in found] == [
            f"Does this take show '{SHOUT}', a fault an earlier request of this shot was sent "
            "back for, at any point?"
        ]
