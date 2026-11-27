"""A take or picture the old plan drew again: which call of its chain stands in the new plan."""

from __future__ import annotations

import pytest
from fal_adopt_docs import (
    NEW_PLATE,
    NEW_SHOT,
    OLD_SHOT,
    SHOT_FIELDS,
    Walk,
    film,
    plate_call,
    reworded,
    shot_call,
    verdict,
    walk,
)
from fal_adopt_fix_docs import FIX1_URL, fix_call, fix_request, said
from fal_adopt_redraw_docs import (
    FLAGGED_SHOT,
    REDRAW_SHAS,
    REDRAW_URLS,
    plate_redraw,
    plate_redraw_call,
    redraw_call,
    redraw_prompt,
    redrawn_film,
    redrawn_run,
    take_redraw,
)
from fal_plan_docs import Call, clip_from, parsed, plan, plate, without_absent
from falkit.journal_rows import Row
from falkit.plan_model import Plan

ONE_REDRAW = redrawn_film(("shot-redraw1", "plate"))
TWO_REDRAWS = redrawn_film(("shot-redraw1", "plate"), ("shot-redraw2", "plate"))
PLATE = plate_call()
SHOT = shot_call()
FIRST = redraw_call("shot-redraw1")
SECOND = redraw_call("shot-redraw2", number=2)
SHOT_FLAG = said(SHOT, "judge", "redo", reason=FLAGGED_SHOT)


def adopt(
    calls: tuple[Call, ...], *journal: Row, old: Plan = ONE_REDRAW, new: Plan | None = None
) -> Walk:
    """The reworded film against an old plan whose shot was drawn again, on these rows."""
    return walk(reworded() if new is None else new, old, calls, journal=journal)


def source_of(result: Walk, step_id: str) -> tuple[str, str | None, str | None]:
    """The call that stands for the request, and the fix or redraw it came from."""
    adoption = result.decision(step_id).adoption
    assert adoption is not None, result.why(step_id)
    return adoption.tool_use_id, adoption.fix_step, adoption.redraw_step


class TestARedrawnTakeStandsByItsLastPassedRedraw:
    def test_the_call_of_the_redraw_stands_for_the_shot_of_the_new_plan(self) -> None:
        result = adopt(redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "judge", "pass"))

        assert source_of(result, "shot") == ("r1", None, "shot-redraw1")

    def test_the_shot_gives_the_file_of_the_redraw_to_whatever_takes_it_later(self) -> None:
        result = adopt(redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "judge", "pass"))

        assert result.status.outputs["shot"] == REDRAW_URLS["shot-redraw1"]

    def test_the_last_of_two_passed_redraws_is_the_one_taken(self) -> None:
        result = adopt(
            redrawn_run("shot-redraw1", "shot-redraw2"),
            SHOT_FLAG,
            said(FIRST, "judge", "pass"),
            said(SECOND, "judge", "pass"),
            old=TWO_REDRAWS,
        )

        assert source_of(result, "shot") == ("r2", None, "shot-redraw2")
        assert result.status.outputs["shot"] == REDRAW_URLS["shot-redraw2"]

    def test_a_last_redraw_the_judge_flagged_leaves_the_one_before_it(self) -> None:
        result = adopt(
            redrawn_run("shot-redraw1", "shot-redraw2"),
            SHOT_FLAG,
            said(FIRST, "judge", "pass"),
            said(SECOND, "judge", "redo", reason="a hand is missing"),
            old=TWO_REDRAWS,
        )

        assert source_of(result, "shot") == ("r1", None, "shot-redraw1")

    def test_a_user_pass_vouches_for_a_redraw_the_judge_flagged(self) -> None:
        result = adopt(
            redrawn_run("shot-redraw1"),
            SHOT_FLAG,
            said(FIRST, "judge", "redo", reason="the light flickers"),
            said(FIRST, "user", "pass", t=700.0),
        )

        assert source_of(result, "shot") == ("r1", None, "shot-redraw1")

    def test_the_shot_itself_stands_where_a_user_passed_it_over_its_flag_and_the_redraw_failed(
        self,
    ) -> None:
        result = adopt(
            redrawn_run("shot-redraw1"),
            SHOT_FLAG,
            said(SHOT, "user", "pass", t=700.0),
            said(FIRST, "judge", "redo", reason="the light flickers"),
        )

        assert source_of(result, "shot") == ("s1", None, None)

    def test_a_redraw_is_compared_for_the_words_it_was_sent_with(self) -> None:
        result = adopt(redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "judge", "pass"))

        before, _after = result.decision("shot").words or (0, 0)
        # The redraw's prompt holds the sentence the judge asked for, which the shot's lacks.
        assert before == len(redraw_prompt(1).split()) > len(OLD_SHOT.split())


class TestARedrawNobodyVouchedForIsNotTaken:
    def test_a_redraw_the_judge_never_looked_at_is_refused_and_every_link_says_why(self) -> None:
        result = adopt(redrawn_run("shot-redraw1"), SHOT_FLAG)

        assert result.outcomes()["shot"] == "refused"
        why = result.why("shot")
        assert "no picture of its chain in the old plan passed" in why
        assert "shot-redraw1 was not passed by the judge or by a user" in why
        assert f"shot was judged redo by the judge: {FLAGGED_SHOT}" in why

    def test_the_links_are_told_newest_first(self) -> None:
        why = adopt(redrawn_run("shot-redraw1", "shot-redraw2"), SHOT_FLAG, old=TWO_REDRAWS).why(
            "shot"
        )

        assert why.index("shot-redraw2") < why.index("shot-redraw1") < why.index("shot was")

    def test_a_pass_of_the_agent_alone_does_not_vouch_for_a_redraw(self) -> None:
        result = adopt(redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "agent", "pass"))

        assert result.outcomes()["shot"] == "refused"
        assert "shot-redraw1 was not passed by the judge or by a user" in result.why("shot")

    def test_a_redo_of_a_person_in_the_ledger_beats_the_judge_pass(self) -> None:
        result = walk(
            reworded(),
            ONE_REDRAW,
            redrawn_run("shot-redraw1"),
            extra=[verdict("r1", REDRAW_SHAS["shot-redraw1"], "redo", "the face is wrong")],
            journal=[SHOT_FLAG, said(FIRST, "judge", "pass")],
        )

        assert result.outcomes()["shot"] == "refused"
        assert "shot-redraw1 was judged redo: the face is wrong" in result.why("shot")

    def test_a_chain_with_no_verdict_anywhere_is_refused(self) -> None:
        result = adopt(redrawn_run("shot-redraw1"))

        assert result.outcomes()["shot"] == "refused"
        assert result.decision("shot").adoption is None

    @pytest.mark.parametrize("state", ["failed", "fetched"])
    def test_a_redraw_that_never_passed_verification_is_not_taken(self, state: str) -> None:
        unfinished = Call(
            FIRST.tool_use_id,
            FIRST.endpoint,
            FIRST.payload,
            state,
            url=FIRST.url,
            file_sha256=FIRST.file_sha256,
        )

        result = adopt(
            (PLATE, SHOT, unfinished),
            said(SHOT, "user", "pass"),
            said(unfinished, "judge", "pass"),
        )

        assert source_of(result, "shot") == ("s1", None, None)

    def test_a_redraw_with_no_output_to_hand_on_is_not_taken(self) -> None:
        silent = Call(
            FIRST.tool_use_id,
            FIRST.endpoint,
            FIRST.payload,
            url=None,
            file_sha256=FIRST.file_sha256,
        )

        result = adopt(
            (PLATE, SHOT, silent), said(SHOT, "user", "pass"), said(silent, "judge", "pass")
        )

        assert source_of(result, "shot") == ("s1", None, None)


class TestWhereTheRedrawStartedFromAFixedFirstFrame:
    FIXED = redrawn_film(("shot-redraw1", "plate-fix1"), fixed_plate=True)
    CALLS = redrawn_run("shot-redraw1", fixed_plate=True, frames=[FIX1_URL])
    FRAME_FLAG = said(PLATE, "judge", "redo", reason="a second figure at the left edge")

    def fixed(self, *journal: Row) -> Walk:
        return adopt(self.CALLS, *journal, old=self.FIXED)

    def test_the_plate_takes_its_fix_and_the_shot_takes_its_redraw_together(self) -> None:
        result = self.fixed(
            self.FRAME_FLAG,
            SHOT_FLAG,
            said(fix_call(), "judge", "pass"),
            said(FIRST, "judge", "pass"),
        )

        assert source_of(result, "plate") == ("f1", "plate-fix1", None)
        assert source_of(result, "shot") == ("r1", None, "shot-redraw1")
        assert result.status.outputs["plate"] == FIX1_URL

    def test_a_fix_nobody_vouched_for_leaves_the_redraw_without_the_picture_it_started_from(
        self,
    ) -> None:
        result = self.fixed(self.FRAME_FLAG, SHOT_FLAG, said(FIRST, "judge", "pass"))

        assert result.outcomes()["plate"] == "refused"
        assert result.outcomes()["shot"] == "refused"
        assert "which has no result yet" in result.why("shot")

    def test_a_plate_that_stands_as_it_was_drawn_cannot_carry_a_redraw_made_from_its_fix(
        self,
    ) -> None:
        result = self.fixed(
            said(PLATE, "user", "pass", t=700.0),
            SHOT_FLAG,
            said(fix_call(), "judge", "redo", reason="the shadow is off"),
            said(FIRST, "judge", "pass"),
        )

        assert source_of(result, "plate") == ("p1", None, None)
        assert result.outcomes()["shot"] == "refused"
        why = result.why("shot")
        assert "its input differs in image_urls" in why
        assert "the redraw shot-redraw1 was drawn from other pictures" in why

    def test_the_shot_stands_on_its_own_call_when_the_redraw_failed_and_the_plate_stands(
        self,
    ) -> None:
        result = self.fixed(
            said(PLATE, "user", "pass", t=700.0),
            said(SHOT, "user", "pass", t=700.0),
            said(fix_call(), "judge", "redo", reason="the shadow is off"),
            said(FIRST, "judge", "redo", reason="a figure walks in"),
        )

        assert source_of(result, "shot") == ("s1", None, None)


class TestAPictureDrawnAgain:
    @staticmethod
    def drawn(*fixes: str) -> Plan:
        """The plate with its fixes and a redraw of it, which the shot takes."""
        requests = [plate(input={"prompt": "a pier at dawn"})]
        chain = ["plate"]
        for name in fixes:
            requests.append(fix_request(name, chain[-1]))
            chain.append(name)
        requests.append(plate_redraw())
        fields = {**SHOT_FIELDS, "prompt": "waves lap at the posts"}
        fields["image_urls"] = ["@ref:plate-redraw1"]
        requests.append(clip_from("plate-redraw1", input=without_absent(fields)))
        return parsed(plan(*requests))

    def test_the_call_of_the_redraw_stands_for_the_plate(self) -> None:
        drawn = plate_redraw_call()
        taken = Call("s1", shot_call().endpoint, shot_call(link=drawn.url or "").payload)

        result = walk(
            reworded(),
            self.drawn(),
            (PLATE, drawn, taken),
            journal=[said(PLATE, "judge", "redo", reason="a figure"), said(drawn, "judge", "pass")],
        )

        assert source_of(result, "plate") == ("pr1", None, "plate-redraw1")

    def test_a_redraw_after_a_fix_that_the_judge_flagged_again_leaves_the_fix_before_it(
        self,
    ) -> None:
        drawn = plate_redraw_call()

        result = walk(
            reworded(),
            self.drawn("plate-fix1"),
            (PLATE, fix_call(), drawn),
            journal=[
                said(PLATE, "judge", "redo", reason="a figure"),
                said(fix_call(), "judge", "pass"),
                said(drawn, "judge", "redo", reason="a hand is missing"),
            ],
        )

        assert source_of(result, "plate") == ("f1", "plate-fix1", None)

    def test_a_redraw_the_judge_passed_after_a_fix_is_the_last_link_of_the_chain(self) -> None:
        drawn = plate_redraw_call()

        result = walk(
            reworded(),
            self.drawn("plate-fix1"),
            (PLATE, fix_call(), drawn),
            journal=[
                said(PLATE, "judge", "redo", reason="a figure"),
                said(fix_call(), "judge", "redo", reason="the shadow is off"),
                said(drawn, "judge", "pass"),
            ],
        )

        assert source_of(result, "plate") == ("pr1", None, "plate-redraw1")
        assert result.status.outputs["plate"] == drawn.url


class TestWhereTheNewPlanDrawsAgainItself:
    def test_a_redraw_in_the_new_plan_leaves_the_old_chain_alone(self) -> None:
        new = parsed(
            plan(
                plate(input={"prompt": NEW_PLATE}),
                clip_from("plate", input={**SHOT_FIELDS, "prompt": NEW_SHOT}),
                take_redraw("shot-redraw1", prompt=NEW_SHOT),
            )
        )

        result = adopt(
            redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "judge", "pass"), new=new
        )

        assert result.outcomes()["shot"] == "refused"
        assert result.why("shot") == f"the old take was judged redo by the judge: {FLAGGED_SHOT}"

    def test_the_redraw_of_the_new_plan_is_matched_to_the_one_of_its_own_id(self) -> None:
        new = parsed(
            plan(
                plate(input={"prompt": NEW_PLATE}),
                clip_from("plate", input={**SHOT_FIELDS, "prompt": NEW_SHOT}),
                take_redraw("shot-redraw1", prompt=NEW_SHOT),
            )
        )

        result = adopt(
            redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "judge", "pass"), new=new
        )

        assert source_of(result, "shot-redraw1") == ("r1", None, None)


class TestWhatTheRedrawIsComparedWith:
    def test_a_real_change_of_the_input_refuses_the_redraw_as_it_refuses_a_shot(self) -> None:
        longer = film(NEW_PLATE, NEW_SHOT, shot_input={"duration": "8"})

        result = adopt(
            redrawn_run("shot-redraw1"), SHOT_FLAG, said(FIRST, "judge", "pass"), new=longer
        )

        assert result.outcomes()["shot"] == "refused"
        assert "duration" in result.why("shot")

    def test_a_shot_nobody_drew_again_is_adopted_as_it_always_was(self) -> None:
        result = walk(reworded(), film(), (PLATE, SHOT), journal=[said(SHOT, "judge", "pass")])

        assert source_of(result, "shot") == ("s1", None, None)
        assert result.decision("shot").unjudged is False

    def test_the_old_row_without_a_redraw_step_still_reads_as_a_plain_adoption(self) -> None:
        result = walk(reworded(), film(), (PLATE, SHOT), journal=[])

        adoption = result.decision("shot").adoption
        assert adoption is not None
        assert (adoption.fix_step, adoption.redraw_step, adoption.via) == (None, None, None)
