"""A picture repaired in the old plan: which call of its chain stands for it in the new plan."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_adopt_docs import (
    NEW_PLATE,
    NEW_SHOT,
    OLD_FILE_SHA,
    OLD_PLATE,
    REASON,
    RUN_AT,
    SHOT_FIELDS,
    Walk,
    film,
    plate_call,
    reworded,
    shot_call,
    verdict,
    walk,
)
from fal_adopt_fix_docs import (
    FIX1_FILE_SHA,
    FIX1_URL,
    FIX2_URL,
    FLAGGED,
    fix_call,
    fix_request,
    repaired_film,
    repaired_run,
    said,
    second_fix_call,
)
from fal_plan_docs import PLATE as PLATE_ENDPOINT
from fal_plan_docs import Call, clip_from, parsed, plan, plate
from falkit.journal_rows import Row
from falkit.ledger_events import Event
from falkit.plan_model import Plan

ONE_FIX = repaired_film("plate-fix1")
TWO_FIXES = repaired_film("plate-fix1", "plate-fix2")
PLATE = plate_call()
FIX1 = fix_call()
FIX2 = second_fix_call()
FLAG = said(PLATE, "judge", "redo", reason=FLAGGED)


def adopt(calls: tuple[Call, ...], *journal: Row, old: Plan = ONE_FIX) -> Walk:
    """The reworded film against an old plan with a repaired plate, on these calls and verdicts."""
    return walk(reworded(), old, calls, journal=journal)


def adopt_with(new: Plan, calls: tuple[Call, ...], *journal: Row) -> Walk:
    return walk(new, ONE_FIX, calls, journal=journal)


def source_of(result: Walk, step_id: str) -> tuple[str, str | None]:
    """The call that stands for the request and the fix it came from."""
    adoption = result.decision(step_id).adoption
    assert adoption is not None, result.why(step_id)
    return adoption.tool_use_id, adoption.fix_step


class TestARepairedPictureStandsByItsLastPassedFix:
    def test_the_call_of_the_fix_stands_for_the_plate_of_the_new_plan(self) -> None:
        result = adopt(repaired_run(), FLAG, said(FIX1, "judge", "pass"))

        assert source_of(result, "plate") == ("f1", "plate-fix1")

    def test_the_request_that_takes_the_plate_then_takes_the_repaired_picture(self) -> None:
        result = adopt(repaired_run(), FLAG, said(FIX1, "judge", "pass"))

        assert result.status.outputs["plate"] == FIX1_URL
        assert result.outcomes() == {"plate": "adopted", "shot": "adopted"}
        assert source_of(result, "shot") == ("s1", None)

    def test_a_picture_the_judge_passed_is_not_flagged_as_unjudged(self) -> None:
        result = adopt(repaired_run(), FLAG, said(FIX1, "judge", "pass"))

        assert result.decision("plate").unjudged is False

    def test_the_adoption_keeps_what_every_adoption_records(self) -> None:
        result = adopt(repaired_run(), FLAG, said(FIX1, "judge", "pass"))

        adoption = result.decision("plate").adoption
        assert adoption is not None
        assert (adoption.reason, adoption.from_file_sha256, adoption.at) == (
            REASON,
            OLD_FILE_SHA,
            RUN_AT,
        )
        assert result.decision("plate").words is not None

    def test_the_last_of_two_passed_fixes_is_the_one_taken(self) -> None:
        result = adopt(
            repaired_run(second=True),
            FLAG,
            said(FIX1, "judge", "pass"),
            said(FIX2, "judge", "pass"),
            old=TWO_FIXES,
        )

        assert source_of(result, "plate") == ("f2", "plate-fix2")
        assert result.status.outputs["plate"] == FIX2_URL

    def test_a_last_fix_the_judge_flagged_again_leaves_the_one_before_it(self) -> None:
        result = adopt(
            repaired_run(second=True),
            FLAG,
            said(FIX1, "judge", "pass"),
            said(FIX2, "judge", "redo", reason="a hand is missing"),
            old=TWO_FIXES,
        )

        assert source_of(result, "plate") == ("f1", "plate-fix1")

    def test_the_request_made_from_the_flagged_last_fix_is_then_refused(self) -> None:
        result = adopt(
            repaired_run(second=True),
            FLAG,
            said(FIX1, "judge", "pass"),
            said(FIX2, "judge", "redo", reason="a hand is missing"),
            old=TWO_FIXES,
        )

        assert result.outcomes()["shot"] == "refused"
        assert "image_urls" in result.why("shot")

    def test_a_user_pass_vouches_for_a_fix_the_judge_flagged(self) -> None:
        result = adopt(
            repaired_run(),
            FLAG,
            said(FIX1, "judge", "redo", reason="the shadow is off"),
            said(FIX1, "user", "pass", t=700.0),
        )

        assert source_of(result, "plate") == ("f1", "plate-fix1")

    def test_the_plate_itself_stands_where_a_user_passed_it_over_the_flag(self) -> None:
        result = adopt(
            repaired_run(),
            FLAG,
            said(PLATE, "user", "pass", t=700.0),
            said(FIX1, "judge", "redo", reason="the shadow is off"),
        )

        assert source_of(result, "plate") == ("p1", None)


class TestAFixNobodyVouchedForIsNotTaken:
    def test_a_fix_the_judge_never_looked_at_is_refused_and_every_link_says_why(self) -> None:
        result = adopt(repaired_run(), FLAG)

        assert result.outcomes()["plate"] == "refused"
        why = result.why("plate")
        assert "no picture of its chain in the old plan passed" in why
        assert "plate-fix1 was not passed by the judge or by a user" in why
        assert f"plate was judged redo by the judge: {FLAGGED}" in why

    def test_the_links_are_told_newest_first(self) -> None:
        why = adopt(repaired_run(second=True), FLAG, old=TWO_FIXES).why("plate")

        assert why.index("plate-fix2") < why.index("plate-fix1") < why.index("plate was")

    def test_a_pass_of_the_agent_alone_does_not_vouch_for_a_fix(self) -> None:
        result = adopt(repaired_run(), FLAG, said(FIX1, "agent", "pass"))

        assert result.outcomes()["plate"] == "refused"
        assert "plate-fix1 was not passed by the judge or by a user" in result.why("plate")

    def test_a_redo_of_a_person_in_the_ledger_beats_the_judge_pass(self) -> None:
        result = walk(
            reworded(),
            ONE_FIX,
            repaired_run(),
            extra=[verdict("f1", FIX1_FILE_SHA, "redo", "the face is wrong")],
            journal=[FLAG, said(FIX1, "judge", "pass")],
        )

        assert result.outcomes()["plate"] == "refused"
        assert "plate-fix1 was judged redo: the face is wrong" in result.why("plate")

    def test_a_chain_with_no_verdict_anywhere_is_refused(self) -> None:
        result = adopt(repaired_run())

        assert result.outcomes()["plate"] == "refused"
        assert result.decision("plate").adoption is None

    def test_a_fix_that_failed_leaves_the_plate_to_be_vouched_for_alone(self) -> None:
        failed = Call(FIX1.tool_use_id, FIX1.endpoint, FIX1.payload, "failed")

        result = adopt((PLATE, failed), said(PLATE, "judge", "pass"))

        assert source_of(result, "plate") == ("p1", None)

    @pytest.mark.parametrize("state", ["failed", "fetched"])
    def test_a_fix_that_never_passed_verification_is_not_taken_though_the_judge_passed_it(
        self, state: str
    ) -> None:
        unfinished = replace(FIX1, state=state)

        result = adopt(
            (PLATE, unfinished), said(PLATE, "judge", "pass"), said(unfinished, "judge", "pass")
        )

        assert source_of(result, "plate") == ("p1", None)

    def test_a_fix_with_no_output_to_hand_on_is_not_taken(self) -> None:
        silent = fix_call(url=None)

        result = adopt((PLATE, silent), said(PLATE, "judge", "pass"), said(silent, "judge", "pass"))

        assert source_of(result, "plate") == ("p1", None)

    def test_a_chain_none_of_whose_pictures_was_verified_is_skipped(self) -> None:
        failed = tuple(
            Call(call.tool_use_id, call.endpoint, call.payload, "failed") for call in (PLATE, FIX1)
        )

        result = adopt(failed)

        assert result.outcomes()["plate"] == "skipped"
        assert "no picture of its chain" in result.why("plate")


class TestWhatTheChainIsMadeOf:
    def test_a_fix_of_another_picture_does_not_stand_for_this_one(self) -> None:
        other = plate(id="other", input={"prompt": "a harbour"})
        old = parsed(
            plan(
                plate(input={"prompt": OLD_PLATE}),
                fix_request("plate-fix1", "plate"),
                other,
            )
        )
        new = parsed(
            plan(
                plate(input={"prompt": NEW_PLATE}),
                plate(id="other", input={"prompt": "a harbour at dusk"}),
            )
        )
        harbour = Call("h1", PLATE_ENDPOINT, {"prompt": "a harbour"}, file_sha256="e" * 64)

        result = walk(
            new,
            old,
            (PLATE, FIX1, harbour),
            journal=[FLAG, said(FIX1, "judge", "pass"), said(harbour, "judge", "pass")],
        )

        assert source_of(result, "plate") == ("f1", "plate-fix1")
        assert source_of(result, "other") == ("h1", None)

    def test_a_fix_in_the_new_plan_of_another_picture_leaves_this_plate_to_the_old_chain(
        self,
    ) -> None:
        new = parsed(
            plan(
                plate(input={"prompt": NEW_PLATE}),
                plate(id="other", input={"prompt": "a harbour"}),
                fix_request("other-fix1", "other"),
            )
        )

        result = adopt_with(new, repaired_run(), FLAG, said(FIX1, "judge", "pass"))

        assert source_of(result, "plate") == ("f1", "plate-fix1")

    def test_the_new_input_is_compared_with_the_plate_and_not_with_the_fix(self) -> None:
        wider = plate(input={"prompt": NEW_PLATE, "resolution": "2K"})
        new = parsed(plan(wider, clip_from("plate", input={**SHOT_FIELDS, "prompt": NEW_SHOT})))

        result = adopt_with(new, repaired_run(), FLAG, said(FIX1, "judge", "pass"))

        assert result.outcomes()["plate"] == "refused"
        assert "resolution (only in the new plan)" in result.why("plate")


class TestARequestNobodyRepaired:
    @staticmethod
    def film_walk(*journal: Row, extra: list[Event] | None = None) -> Walk:
        return walk(reworded(), film(), (PLATE, shot_call()), extra=extra or [], journal=journal)

    def test_a_plate_the_judge_passed_is_adopted_as_it_always_was(self) -> None:
        result = self.film_walk(said(PLATE, "judge", "pass"))

        assert source_of(result, "plate") == ("p1", None)
        assert result.decision("plate").unjudged is False

    def test_a_plate_nobody_judged_is_still_adopted_and_flagged_unjudged(self) -> None:
        result = self.film_walk()

        assert result.decision("plate").outcome == "adopted"
        assert result.decision("plate").unjudged is True

    def test_a_plate_the_judge_flagged_and_nobody_repaired_is_refused_with_the_reason(self) -> None:
        result = self.film_walk(FLAG)

        assert result.outcomes()["plate"] == "refused"
        assert result.why("plate") == f"the old take was judged redo by the judge: {FLAGGED}"

    def test_the_reason_told_is_the_latest_one_of_the_judge(self) -> None:
        result = self.film_walk(
            said(PLATE, "judge", "redo", reason="first thought", t=600.0),
            said(PLATE, "judge", "redo", reason=FLAGGED, t=650.0),
        )

        assert result.why("plate").endswith(FLAGGED)

    def test_a_user_pass_over_the_flag_lets_the_plate_stand(self) -> None:
        result = self.film_walk(FLAG, said(PLATE, "user", "pass", t=700.0))

        assert source_of(result, "plate") == ("p1", None)

    def test_the_word_of_a_person_in_the_ledger_is_read_as_it_always_was(self) -> None:
        sha = PLATE.file_sha256 or ""

        result = self.film_walk(extra=[verdict("p1", sha, "redo", "six fingers")])

        assert result.why("plate") == "the old take was judged redo: six fingers"

    def test_an_empty_journal_changes_nothing(self) -> None:
        result = self.film_walk()

        assert result.outcomes() == {"plate": "adopted", "shot": "adopted"}


class TestWhereTheNewPlanKeepsItsOwnFixes:
    NEW = repaired_film("plate-fix1", plate_prompt=NEW_PLATE, shot_prompt=NEW_SHOT)

    def test_each_request_is_matched_to_the_one_of_its_own_id(self) -> None:
        result = walk(
            self.NEW,
            ONE_FIX,
            repaired_run(),
            journal=[said(PLATE, "judge", "pass"), said(FIX1, "judge", "pass")],
        )

        assert source_of(result, "plate") == ("p1", None)
        # The fix reads the same picture as before, so its own call matches by itself.
        assert result.outcomes()["plate-fix1"] == "skipped"
        assert result.why("plate-fix1") == "it already has a verified take"

    def test_a_flagged_plate_is_not_replaced_by_its_fix_the_new_plan_has_a_fix_of_its_own(
        self,
    ) -> None:
        result = walk(
            self.NEW,
            ONE_FIX,
            repaired_run(),
            journal=[FLAG, said(FIX1, "judge", "pass")],
        )

        assert result.outcomes()["plate"] == "refused"
        assert result.outcomes()["plate-fix1"] == "refused"
        assert "plate" in result.why("plate-fix1")
