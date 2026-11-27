"""After a refusal of a request, no take of its input as it stands is offered again."""

from __future__ import annotations

import logging
import re

import pytest
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    CLIP_A2,
    FROM_IMAGES,
    LINK,
    OTHER_LINK,
    PIER,
    PLATE,
    Call,
    Json,
    clip_from,
    plan_of,
    plate,
    request,
    shipped_estimator,
    shot_payload,
    status_for,
)
from falkit.journal_calls import JournalCall
from falkit.journal_rows import Head, Row
from falkit.plan_next import (
    NextStepError,
    Offer,
    Standing,
    choose,
    refused_calls,
    retake,
    standings,
)
from falkit.plan_status import PlanStatus

ESTIMATOR = shipped_estimator()
STOP = (
    "the input as it stands among them; no take is offered until its content or references change"
)
ONCE = f"refused 1 time, {STOP}"
TWICE = f"refused 2 times, {STOP}"
REFUSED_TWICE = (Call("t1", CLIP, CLIP_A1, "refused"), Call("t2", CLIP, CLIP_A2, "refused"))
REWORDED = request(input={"duration": "4", "prompt": "a quieter pier"})
REWORDED_A3 = {"duration": "4", "prompt": "a quieter pier", "end_user_id": "clip-a3"}
SHOT_PLAN = (plate(), clip_from("plate"))
PLATE_DONE = Call("p1", PLATE, PIER, url=LINK)
SHOT_REFUSED_TWICE = (
    Call("s1", FROM_IMAGES, shot_payload(LINK), "refused"),
    Call("s2", FROM_IMAGES, shot_payload(LINK, take=2), "refused"),
)
# A plate sent with other words and no seed: the ledger ties it to no request, the journal does.
SOFTER = Call("r1", PLATE, {"prompt": "a pier at dawn, softer"}, "refused")
PLATE_REFUSED = Call("t1", PLATE, PIER, "refused")


def journaled(
    call: str, result: str | None = None, *, step: str = "plate", plan_id: str = "demo"
) -> JournalCall:
    """A call the journal tied to a request, with the outcome its fetch filed, if any."""
    head = Head(call, PLATE, plan_id=plan_id, step_id=step)
    sent = {"tool": "submit_job", "input": {"prompt": "words"}, "input_sha256": "0" * 64}
    rows = [Row("sent", 1.0, head, sent)]
    if result is not None:
        rows.append(Row("outcome", 2.0, head, {"result": result}))
    return JournalCall(call, PLATE, tuple(rows))


def plate_status(*calls: Call) -> PlanStatus:
    return status_for(plan_of(plate()), *calls)


def retake_of(status: PlanStatus, step_id: str, *journal: JournalCall) -> Offer:
    return retake(status, step_id, ESTIMATOR, refused=refused_calls(status, journal))


def retake_in(document: tuple[Json, ...], step_id: str, *calls: Call) -> Offer:
    return retake_of(status_for(plan_of(*document), *calls), step_id)


def refused_with(message: str) -> pytest.RaisesExc[NextStepError]:
    return pytest.raises(NextStepError, match=f"^{re.escape(message)}$")


class TestTheInputAsItStands:
    def test_one_refusal_of_it_stops_another_take(self) -> None:
        with refused_with(f"clip: {ONCE}"):
            retake_in((request(),), "clip", REFUSED_TWICE[0])

    def test_two_refusals_are_told_as_two(self) -> None:
        with refused_with(f"clip: {TWICE}"):
            retake_in((request(),), "clip", *REFUSED_TWICE)

    def test_a_failure_is_no_refusal(self) -> None:
        failed = Call("t1", CLIP, CLIP_A1, "failed")

        assert retake_in((request(),), "clip", failed).attempt == 2

    def test_the_standing_says_why_no_take_follows(self) -> None:
        [standing] = standings(status_for(plan_of(request()), *REFUSED_TWICE))

        assert standing == Standing("clip", "stuck", f"refused (content_policy); {TWICE}")

    def test_a_single_refusal_is_the_same_hold(self) -> None:
        [standing] = standings(status_for(plan_of(request()), REFUSED_TWICE[0]))

        assert standing == Standing("clip", "stuck", f"refused (content_policy); {ONCE}")

    def test_the_stop_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with (
            caplog.at_level(logging.WARNING, logger="falkit.plan_next"),
            refused_with(f"clip: {ONCE}"),
        ):
            retake_in((request(),), "clip", REFUSED_TWICE[0])

        assert "plan demo: clip is held after its refusals" in caplog.messages


class TestAChangedInput:
    def test_reworded_it_is_offered_with_the_next_take(self) -> None:
        offer = retake_in((REWORDED,), "clip", *REFUSED_TWICE)

        assert offer.attempt == 3
        assert offer.values["prompt"] == "a quieter pier"

    def test_a_refusal_of_the_reworded_input_stops_it_at_once(self) -> None:
        third = Call("t3", CLIP, REWORDED_A3, "refused")

        with refused_with(f"clip: refused 3 times, {STOP}"):
            retake_in((REWORDED,), "clip", *REFUSED_TWICE, third)

    def test_a_reworded_input_that_was_not_refused_is_offered_after_one_refusal(self) -> None:
        offer = retake_in((REWORDED,), "clip", REFUSED_TWICE[0])

        assert offer.values["prompt"] == "a quieter pier"

    def test_a_new_picture_it_refers_to_releases_it(self) -> None:
        plate_again = Call("p2", PLATE, PIER, url=OTHER_LINK, started=200.0)

        offer = retake_in(SHOT_PLAN, "shot", PLATE_DONE, plate_again, *SHOT_REFUSED_TWICE)

        assert offer.values["image_urls"] == [OTHER_LINK]

    def test_the_same_picture_keeps_it_stopped(self) -> None:
        with refused_with(f"shot: {TWICE}"):
            retake_in(SHOT_PLAN, "shot", PLATE_DONE, *SHOT_REFUSED_TWICE)

    def test_the_same_picture_keeps_one_refusal_stopped(self) -> None:
        with refused_with(f"shot: {ONCE}"):
            retake_in(SHOT_PLAN, "shot", PLATE_DONE, SHOT_REFUSED_TWICE[0])


class TestCallsTheJournalTies:
    def test_a_reworded_call_tied_by_its_step_id_counts(self) -> None:
        status = plate_status(SOFTER, PLATE_REFUSED)

        with refused_with(f"plate: {TWICE}"):
            retake_of(status, "plate", journaled("r1"))

    def test_without_the_journal_the_reworded_call_is_not_counted(self) -> None:
        with refused_with(f"plate: {ONCE}"):
            retake_of(plate_status(SOFTER, PLATE_REFUSED), "plate")

    def test_a_refusal_known_to_the_journal_alone_counts(self) -> None:
        with refused_with(f"plate: {TWICE}"):
            retake_of(plate_status(PLATE_REFUSED), "plate", journaled("x1", "filtered"))

    @pytest.mark.parametrize(
        "call",
        [
            journaled("x1", "filtered", plan_id="older"),
            journaled("x1", "filtered", step="ghost"),
            journaled("x1", "failed"),
            journaled("x1", "verified"),
            journaled("x1"),
        ],
        ids=["another plan", "no such request", "a failure", "a pass", "no outcome yet"],
    )
    def test_a_call_that_is_no_refusal_of_the_request_does_not_count(
        self, call: JournalCall
    ) -> None:
        with refused_with(f"plate: {ONCE}"):
            retake_of(plate_status(PLATE_REFUSED), "plate", call)

    def test_a_tied_call_the_ledger_holds_as_passed_does_not_count(self) -> None:
        passed = Call("r1", PLATE, {"prompt": "a pier at dawn, softer"})

        status = plate_status(passed, PLATE_REFUSED)

        with refused_with(f"plate: {ONCE}"):
            retake_of(status, "plate", journaled("r1"))

    def test_the_refused_calls_are_named_by_request_once_each(self) -> None:
        status = plate_status(SOFTER, PLATE_REFUSED)
        journal = (journaled("r1"), journaled("t1", "filtered"), journaled("x1", "filtered"))

        assert refused_calls(status, journal) == {"plate": frozenset({"t1", "r1", "x1"})}

    def test_a_request_without_a_refusal_is_left_out(self) -> None:
        assert refused_calls(plate_status(PLATE_DONE), ()) == {}

    def test_the_listing_of_the_plan_gives_the_reason(self) -> None:
        status = plate_status(SOFTER, PLATE_REFUSED)

        result = choose(status, ESTIMATOR, refused=refused_calls(status, (journaled("r1"),)))

        assert result.verdict == "stuck"
        assert result.standings == (
            Standing("plate", "stuck", f"refused (content_policy); {TWICE}"),
        )
