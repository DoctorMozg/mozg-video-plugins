"""Which request runs next: readiness, priority, the exact input, and a take made on purpose."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import replace

import pytest
from fal_plan_docs import (
    ABSENT,
    CLIP,
    CLIP_A1,
    CLIP_A2,
    FROM_IMAGES,
    LINK,
    NO_PROMPT,
    NO_PROMPT_STANDING,
    PIER,
    PLATE,
    VOICE,
    Call,
    Json,
    bed,
    clip_from,
    demo_marker,
    demo_seed,
    linked,
    plan_of,
    plate,
    request,
    shipped_estimator,
    shot_payload,
    status_for,
    voice,
)
from falkit.billable_request import read_request
from falkit.errors import FalError
from falkit.journal_calls import join
from falkit.journal_rows import Head, Row
from falkit.plan_hold import Hold
from falkit.plan_next import (
    Kind,
    NextStep,
    NextStepError,
    Offer,
    Standing,
    choose,
    missing_links,
    retake,
    standing_of,
    standings,
    user_passed,
)
from falkit.request_hash import input_sha256

AWAITING = "its result is not verified yet; run falkit fetch"
REFUSED_ONCE = (
    "refused 1 time, the input as it stands among them; no take is offered until its content "
    "or references change"
)
ESTIMATOR = shipped_estimator()
SHOT_PLAN = (plate(), clip_from("plate"))
PLATE_DONE = Call("p1", PLATE, PIER, url=LINK)
# The input of `request()` before the plan's defaults reach it, as an unaware price would see it.
WITHOUT_DEFAULTS = {"duration": "4"}
# What the input check said against the input of a request, by id.
Wrong = Mapping[str, tuple[str, ...]]
HELD = {"shot": Hold("shot", "plate", "generated/plate.png", "support")}
HELD_REASON = "held by plate.png: support"
# A plate has no `end_user_id`, so its take is marked by a seed recomputed from the id and take.
PIER_A1 = PIER | {"seed": demo_seed("plate", 1)}
GREETING = {"text": "Good morning"}


def ranked(name: str, priority: int | None) -> Json:
    return plate(id=name, input={"prompt": name}, priority=ABSENT if priority is None else priority)


def next_of(document: tuple[Json, ...], *calls: Call, wrong: Wrong | None = None) -> NextStep:
    return choose(status_for(plan_of(*document), *calls, input_problems=wrong), ESTIMATOR)


def offer_of(document: tuple[Json, ...], *calls: Call) -> Offer:
    offer = next_of(document, *calls).offer
    assert offer is not None
    return offer


def retake_of(
    step_id: str, document: tuple[Json, ...], *calls: Call, wrong: Wrong | None = None
) -> Offer:
    status = status_for(plan_of(*document), *calls, input_problems=wrong)
    return retake(status, step_id, ESTIMATOR)


def carrier(name: str, *premise: str, **changes: object) -> Json:
    """A video request named `name`, carrying these premise classes when any are given."""
    classes = list(premise) if premise else ABSENT
    return request(id=name, input={"duration": "4", "prompt": name}, premise=classes, **changes)


def called(document: tuple[Json, ...], step_id: str, state: str = "verified") -> Call:
    """The call of `step_id` with the input `plan next` offers it with, in `state`."""
    offer = retake_of(step_id, document)
    return Call(f"t-{step_id}", offer.step.endpoint, offer.values, state)


def waits_for(step_id: str, probe: str, premise: str) -> Standing:
    return Standing(step_id, "blocked", f"waits for {probe}, the probe of premise class {premise}")


class TestStandingOfOneRequest:
    @pytest.mark.parametrize(
        ("state", "kind", "reason"),
        [
            ("reserved", "out", "a call is still out"),
            ("pending", "out", "job req-t1 is still out"),
            ("orphaned", "out", "a call is still out"),
            ("completed", "awaiting", AWAITING),
            ("fetched", "awaiting", AWAITING),
            ("verified", "done", ""),
            ("failed", "stuck", "failed (server)"),
            ("refused", "stuck", f"refused (content_policy); {REFUSED_ONCE}"),
            ("cancelled", "stuck", "cancelled"),
            ("released", "stuck", "released"),
        ],
    )
    def test_a_request_with_one_call_stands_by_the_state_of_the_call(
        self, state: str, kind: Kind, reason: str
    ) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, state))

        assert standings(status) == (Standing("plate", kind, reason),)

    def test_a_request_without_calls_and_without_dependencies_is_ready(self) -> None:
        assert standings(status_for(plan_of(plate()))) == (Standing("plate", "ready"),)

    def test_a_request_waits_while_its_dependency_is_not_verified(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), Call("p1", PLATE, PIER, "pending"))

        assert standings(status) == (
            Standing("plate", "out", "job req-p1 is still out"),
            Standing("shot", "blocked", "waits for plate"),
        )

    def test_a_request_is_ready_once_its_dependency_is_verified(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), PLATE_DONE)

        assert standings(status) == (Standing("plate", "done"), Standing("shot", "ready"))

    def test_everything_a_request_waits_for_is_named_in_order(self) -> None:
        both = plan_of(plate(id="a"), plate(id="b", input={"prompt": "b"}), linked("c", "a", "b"))

        assert standings(status_for(both))[2] == Standing("c", "blocked", "waits for a, b")

    def test_a_verified_dependency_without_a_link_leaves_its_dependent_stuck(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), Call("p1", PLATE, PIER, url=None))

        assert standing_of(status.steps[1], status.outputs) == Standing(
            "shot", "stuck", "the output of plate has no recorded link"
        )

    def test_every_dependency_without_a_link_is_named(self) -> None:
        document = plan_of(
            plate(id="a", input={"prompt": "a"}),
            plate(id="b", input={"prompt": "b"}),
            linked("c", "a", "b", by="ref"),
        )
        calls = (
            Call("ta", PLATE, {"prompt": "a"}, url=None),
            Call("tb", PLATE, {"prompt": "b"}, url=None),
        )

        found = standings(status_for(document, *calls))

        assert found[2] == Standing("c", "stuck", "the output of a, b has no recorded link")

    def test_a_request_with_a_take_out_is_out_though_an_older_take_is_verified(self) -> None:
        calls = (Call("a", CLIP, CLIP_A1), Call("b", CLIP, CLIP_A2, "pending"))

        found = standings(status_for(plan_of(request()), *calls))

        assert found == (Standing("clip", "out", "job req-b is still out"),)

    def test_an_altered_call_that_is_still_out_keeps_the_request_out(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        found = standings(status_for(plan_of(request()), Call("t1", CLIP, sent, "pending")))

        assert found == (Standing("clip", "out", "job req-t1 is still out"),)

    def test_a_dependency_is_met_by_a_verified_take_whatever_a_later_one_does(self) -> None:
        later_failure = Call("b", PLATE, PIER, "failed", started=200.0)

        found = standings(status_for(plan_of(*SHOT_PLAN), PLATE_DONE, later_failure))

        assert [now.kind for now in found] == ["done", "ready"]


class TestMissingLinks:
    def test_the_requests_without_a_link_are_named_once_each_in_order(self) -> None:
        step = plan_of(linked("c", "b", "a", "b", by="ref")).steps[0]

        assert missing_links(step, {}) == ("b", "a")

    def test_a_request_with_a_link_is_not_missing(self) -> None:
        step = plan_of(linked("c", "b", "a", by="ref")).steps[0]

        assert missing_links(step, {"a": LINK}) == ("b",)

    def test_a_numbered_picture_is_missing_until_the_call_made_that_many(self) -> None:
        step = plan_of(request(id="c", input={"image_urls": ["@ref:a#2", "@ref:b#1"]})).steps[0]

        assert missing_links(step, {"a": LINK, "b": LINK}) == ("a",)
        assert missing_links(step, {"a": LINK, "a#2": LINK, "b": LINK}) == ()

    def test_a_request_without_references_misses_nothing(self) -> None:
        assert missing_links(plan_of(plate()).steps[0], {}) == ()


class TestWhichRequestIsOffered:
    def test_the_first_ready_request_of_the_file_is_offered(self) -> None:
        result = next_of((plate(id="p1"), plate(id="p2", input={"prompt": "two"})))

        assert result.verdict == "offer"
        assert result.offer is not None
        assert result.offer.step.id == "p1"

    @pytest.mark.parametrize(
        ("priorities", "first"),
        [
            ((None, None), "r0"),
            ((2, 1), "r1"),
            ((1, None), "r0"),
            ((None, 0), "r1"),
            ((1, 1), "r0"),
            ((None, None, 3), "r2"),
            ((5, 2, 2, None), "r1"),
        ],
    )
    def test_the_lowest_priority_number_comes_first_and_none_comes_last(
        self, priorities: tuple[int | None, ...], first: str
    ) -> None:
        document = tuple(ranked(f"r{n}", value) for n, value in enumerate(priorities))

        assert offer_of(document).step.id == first

    def test_a_request_that_is_out_does_not_hold_back_a_ready_one(self) -> None:
        document = (plate(id="p1"), plate(id="p2", input={"prompt": "two"}))

        assert offer_of(document, Call("t1", PLATE, PIER, "pending")).step.id == "p2"

    def test_a_priority_does_not_lift_a_request_over_its_dependency(self) -> None:
        document = (plate(priority=9), clip_from("plate", priority=0))

        assert offer_of(document).step.id == "plate"

    def test_a_request_that_was_offered_and_called_is_not_offered_again(self) -> None:
        document = (request(id="a"), request(id="b", input={"duration": "5"}))
        first = offer_of(document)

        second = offer_of(document, Call("t1", first.step.endpoint, first.values, "pending"))

        assert (first.step.id, second.step.id) == ("a", "b")


class TestOfferedInput:
    def test_the_dependent_gets_the_link_of_the_result_in_its_input(self) -> None:
        assert offer_of(SHOT_PLAN, PLATE_DONE).values == shot_payload(LINK)

    def test_a_seedance_request_is_marked_by_text_a_plate_by_seed_and_a_voice_not(self) -> None:
        clip = offer_of((request(),))
        image = offer_of((plate(),))
        speech = offer_of((voice(),))

        assert (clip.values, clip.attempt) == (CLIP_A1, 1)
        assert (image.values, image.attempt) == (PIER_A1, 1)
        assert (speech.values, speech.attempt) == (GREETING, None)

    def test_the_defaults_of_the_plan_are_in_the_input_of_a_video_request(self) -> None:
        document = plan_of(request(), defaults={"resolution": "720p", "generate_audio": False})

        offer = choose(status_for(document), ESTIMATOR).offer

        assert offer is not None
        assert offer.values == CLIP_A1 | {"resolution": "720p", "generate_audio": False}

    @pytest.mark.parametrize(
        ("steps", "calls"),
        [((request(),), ()), (SHOT_PLAN, (PLATE_DONE,)), ((plate(),), ()), ((voice(),), ())],
        ids=["marked video", "video with a link", "seeded image", "speech"],
    )
    def test_the_guard_reads_the_same_hash_and_marker_from_the_offered_input(
        self, steps: tuple[Json, ...], calls: tuple[Call, ...]
    ) -> None:
        offer = offer_of(steps, *calls)
        marker = offer.values.get("end_user_id", offer.values.get("seed"))

        seen = read_request({"endpoint_id": offer.step.endpoint, "input": offer.values})

        assert (seen.endpoint, seen.input_sha256, seen.marker) == (
            offer.step.endpoint,
            offer.sha256,
            None if marker is None else str(marker),
        )

    def test_the_longest_marker_survives_the_clipping_of_the_guard(self) -> None:
        offer = offer_of((request(id="a" * 109),))

        seen = read_request({"endpoint_id": CLIP, "input": offer.values})

        assert seen.marker == offer.values["end_user_id"] == demo_marker("a" * 109, 1)

    def test_the_hash_is_the_hash_of_the_offered_input(self) -> None:
        offer = offer_of((request(),))

        assert offer.sha256 == input_sha256(offer.values)

    def test_the_price_is_the_estimate_of_the_offered_input(self) -> None:
        offer = offer_of(SHOT_PLAN, PLATE_DONE)

        assert offer.estimate == ESTIMATOR.estimate(FROM_IMAGES, offer.values)

    def test_the_price_counts_the_defaults_of_the_plan(self) -> None:
        document = plan_of(request(), defaults={"resolution": "480p"})

        offer = choose(status_for(document), ESTIMATOR).offer

        assert offer is not None
        assert offer.estimate == ESTIMATOR.estimate(CLIP, offer.values)
        assert (
            offer.estimate.worst_case_usd
            < ESTIMATOR.estimate(CLIP, WITHOUT_DEFAULTS).worst_case_usd
        )

    def test_a_request_with_an_altered_call_gets_the_next_take_number(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        offer = offer_of((request(),), Call("t1", CLIP, sent))

        assert (offer.attempt, offer.values) == (2, CLIP_A2)

    def test_an_offer_is_not_a_repeat_of_an_earlier_call(self) -> None:
        assert offer_of((plate(),), Call("t1", PLATE, {"prompt": "another"})).repeats is False

    @pytest.mark.parametrize(
        "steps",
        [(plate(),), (request(),), (voice(),), (bed(),), (plate(), clip_from("plate"))],
        ids=["image", "video", "speech", "music", "image first"],
    )
    def test_a_call_made_with_the_offered_input_is_taken_for_the_request(
        self, steps: tuple[Json, ...]
    ) -> None:
        offer = offer_of(steps)

        after = status_for(
            plan_of(*steps), Call("t1", offer.step.endpoint, offer.values, "pending")
        )

        assert after.steps[0].state == "pending"
        assert after.ad_hoc == ()

    def test_a_call_made_with_the_offered_input_of_a_dependent_is_taken_for_it(self) -> None:
        offer = offer_of(SHOT_PLAN, PLATE_DONE)
        called = Call("s1", offer.step.endpoint, offer.values, "pending")

        after = status_for(plan_of(*SHOT_PLAN), PLATE_DONE, called)

        assert [item.state for item in after.steps] == ["verified", "pending"]
        assert after.ad_hoc == ()


class TestWhenNothingIsReady:
    @pytest.mark.parametrize(
        ("calls", "verdict"),
        [
            ((PLATE_DONE, Call("s1", FROM_IMAGES, shot_payload(LINK))), "done"),
            ((Call("p1", PLATE, PIER, "pending"),), "waiting"),
            ((Call("p1", PLATE, PIER, "reserved"),), "waiting"),
            ((Call("p1", PLATE, PIER, "orphaned"),), "waiting"),
            ((Call("p1", PLATE, PIER, "completed"),), "waiting"),
            ((Call("p1", PLATE, PIER, "fetched"),), "waiting"),
            ((Call("p1", PLATE, PIER, "failed"),), "stuck"),
            ((Call("p1", PLATE, PIER, "refused"),), "stuck"),
            ((Call("p1", PLATE, PIER, "cancelled"),), "stuck"),
            ((Call("p1", PLATE, PIER, "released"),), "stuck"),
            ((Call("p1", PLATE, PIER, url=None),), "stuck"),
        ],
        ids=[
            "everything verified",
            "dependency pending",
            "dependency reserved",
            "dependency orphaned",
            "dependency completed",
            "dependency fetched",
            "dependency failed",
            "dependency refused",
            "dependency cancelled",
            "dependency released",
            "dependency without a link",
        ],
    )
    def test_the_verdict_says_whether_to_wait_or_to_decide(
        self, calls: tuple[Call, ...], verdict: str
    ) -> None:
        result = next_of(SHOT_PLAN, *calls)

        assert result.offer is None
        assert result.verdict == verdict

    def test_a_job_that_is_out_outweighs_a_request_that_is_stuck(self) -> None:
        document = (plate(id="p1"), plate(id="p2", input={"prompt": "two"}))
        calls = (Call("t1", PLATE, PIER, "failed"), Call("t2", PLATE, {"prompt": "two"}, "pending"))

        assert next_of(document, *calls).verdict == "waiting"

    def test_the_verdict_comes_with_the_standing_of_every_request(self) -> None:
        result = next_of(SHOT_PLAN, Call("p1", PLATE, PIER, "failed"))

        assert result.standings == (
            Standing("plate", "stuck", "failed (server)"),
            Standing("shot", "blocked", "waits for plate"),
        )

    def test_the_standings_come_with_an_offer_too(self) -> None:
        assert next_of(SHOT_PLAN).standings == (
            Standing("plate", "ready"),
            Standing("shot", "blocked", "waits for plate"),
        )


class TestARequestWithAWrongInput:
    def test_it_is_stuck_and_the_first_problem_and_the_count_say_why(self) -> None:
        wrong = {"plate": ("input/a is wrong", "input/b is wrong")}

        found = standings(status_for(plan_of(plate()), input_problems=wrong))

        assert found == (
            Standing("plate", "stuck", "its input has 2 problem(s), the first: input/a is wrong"),
        )

    def test_the_problems_can_be_given_to_one_request_alone(self) -> None:
        document = plan_of(plate(id="a"), plate(id="b", input={"prompt": "b"}))

        found = standings(status_for(document, input_problems={"b": (NO_PROMPT,)}))

        assert found == (Standing("a", "ready"), Standing("b", "stuck", NO_PROMPT_STANDING))

    def test_the_wrong_input_is_told_before_the_wait_for_another_request(self) -> None:
        found = standings(status_for(plan_of(*SHOT_PLAN), input_problems={"shot": (NO_PROMPT,)}))

        assert found[1] == Standing("shot", "stuck", NO_PROMPT_STANDING)

    def test_a_request_that_waits_for_a_wrong_one_waits_for_it(self) -> None:
        found = standings(status_for(plan_of(*SHOT_PLAN), input_problems={"plate": (NO_PROMPT,)}))

        assert found == (
            Standing("plate", "stuck", NO_PROMPT_STANDING),
            Standing("shot", "blocked", "waits for plate"),
        )

    def test_a_request_with_a_job_out_stays_out_whatever_its_input_says_now(self) -> None:
        status = status_for(
            plan_of(plate()),
            Call("t1", PLATE, PIER, "pending"),
            input_problems={"plate": (NO_PROMPT,)},
        )

        assert standings(status) == (Standing("plate", "out", "job req-t1 is still out"),)

    def test_a_request_that_is_verified_stays_verified_whatever_its_input_says_now(self) -> None:
        status = status_for(plan_of(plate()), PLATE_DONE, input_problems={"plate": (NO_PROMPT,)})

        assert standings(status) == (Standing("plate", "done"),)

    def test_the_standing_of_one_request_takes_the_problems_of_that_request(self) -> None:
        status = status_for(plan_of(plate()))

        assert standing_of(status.steps[0], status.outputs, (NO_PROMPT,)) == Standing(
            "plate", "stuck", NO_PROMPT_STANDING
        )

    def test_a_good_request_that_does_not_wait_for_it_is_offered_instead(self) -> None:
        document = (plate(id="bad"), plate(id="good", input={"prompt": "good"}))

        result = next_of(document, wrong={"bad": (NO_PROMPT,)})

        assert result.offer is not None
        assert result.offer.step.id == "good"
        assert result.standings[0] == Standing("bad", "stuck", NO_PROMPT_STANDING)

    def test_the_wrong_request_is_offered_in_its_turn_once_the_input_is_mended(self) -> None:
        document = (plate(id="bad"), plate(id="good", input={"prompt": "good"}))

        assert offer_of(document).step.id == "bad"

    def test_a_priority_does_not_lift_a_wrong_request_over_a_good_one(self) -> None:
        document = (
            plate(id="bad", priority=0),
            plate(id="good", input={"prompt": "g"}, priority=5),
        )

        result = next_of(document, wrong={"bad": (NO_PROMPT,)})

        assert result.offer is not None
        assert result.offer.step.id == "good"

    def test_nothing_is_offered_when_every_request_left_waits_for_a_wrong_one(self) -> None:
        result = next_of(SHOT_PLAN, wrong={"plate": (NO_PROMPT,)})

        assert result.offer is None
        assert result.verdict == "stuck"

    def test_a_job_that_is_out_outweighs_a_wrong_request(self) -> None:
        document = (plate(id="p1"), plate(id="bad", input={"prompt": "bad"}))

        result = next_of(document, Call("t1", PLATE, PIER, "pending"), wrong={"bad": (NO_PROMPT,)})

        assert (result.offer, result.verdict) == (None, "waiting")

    def test_a_plan_is_done_when_the_only_wrong_input_is_that_of_a_verified_request(self) -> None:
        result = next_of((plate(),), PLATE_DONE, wrong={"plate": (NO_PROMPT,)})

        assert (result.offer, result.verdict) == (None, "done")

    def test_the_request_is_refused_for_another_take_with_the_first_problem(self) -> None:
        message = f"plate: {NO_PROMPT_STANDING}"

        with pytest.raises(NextStepError, match=f"^{re.escape(message)}$"):
            retake_of("plate", (plate(),), wrong={"plate": (NO_PROMPT,)})

    def test_a_verified_request_cannot_be_taken_again_while_its_input_is_wrong(self) -> None:
        with pytest.raises(NextStepError, match="its input has 1 problem"):
            retake_of("plate", (plate(),), PLATE_DONE, wrong={"plate": (NO_PROMPT,)})

    def test_a_job_that_is_out_is_told_before_the_wrong_input_of_a_retake(self) -> None:
        with pytest.raises(NextStepError, match="job req-t1 is still out"):
            retake_of(
                "plate",
                (plate(),),
                Call("t1", PLATE, PIER, "pending"),
                wrong={"plate": (NO_PROMPT,)},
            )

    def test_another_request_can_still_be_taken_again(self) -> None:
        document = (plate(id="bad"), plate(id="good", input={"prompt": "good"}))

        offer = retake_of("good", document, wrong={"bad": (NO_PROMPT,)})

        assert offer.step.id == "good"


class TestAnotherTakeOnPurpose:
    def test_a_request_that_is_not_in_the_plan_is_a_usage_error(self) -> None:
        message = "the plan has no request 'ghost'"

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            retake_of("ghost", (plate(),))

    def test_a_request_with_a_job_still_out_is_refused(self) -> None:
        with pytest.raises(NextStepError) as caught:
            retake_of("plate", (plate(),), Call("t1", PLATE, PIER, "pending"))

        assert str(caught.value) == (
            "plate: job req-t1 is still out; wait for it, and do not submit the request again"
        )

    def test_a_request_that_waits_for_another_is_refused(self) -> None:
        with pytest.raises(NextStepError, match=f"^{re.escape('shot: waits for plate')}$"):
            retake_of("shot", SHOT_PLAN)

    def test_a_request_whose_dependency_has_no_link_is_refused(self) -> None:
        message = "shot: the output of plate has no recorded link"

        with pytest.raises(NextStepError, match=f"^{re.escape(message)}$"):
            retake_of("shot", SHOT_PLAN, Call("p1", PLATE, PIER, url=None))

    def test_the_refusal_is_an_error_of_the_plugin(self) -> None:
        assert issubclass(NextStepError, FalError)

    def test_a_verified_seedance_request_gets_the_next_take_number(self) -> None:
        offer = retake_of("clip", (request(),), Call("t1", CLIP, CLIP_A1))

        assert (offer.attempt, offer.values, offer.repeats) == (2, CLIP_A2, False)

    def test_a_failed_request_without_a_marker_is_offered_again_as_a_repeat(self) -> None:
        offer = retake_of("voice", (voice(),), Call("t1", VOICE, GREETING, "failed"))

        assert (offer.attempt, offer.values, offer.repeats) == (None, GREETING, True)

    def test_a_plate_made_before_seeds_is_taken_again_as_take_one_not_a_repeat(self) -> None:
        offer = retake_of("plate", (plate(),), Call("t1", PLATE, PIER, "failed"))

        assert (offer.attempt, offer.values, offer.repeats) == (1, PIER_A1, False)

    def test_a_request_that_was_never_called_can_be_taken_by_name(self) -> None:
        offer = retake_of("clip", (request(),))

        assert (offer.attempt, offer.values, offer.repeats) == (1, CLIP_A1, False)

    def test_a_request_whose_result_is_not_fetched_can_be_taken_again(self) -> None:
        offer = retake_of("clip", (request(),), Call("t1", CLIP, CLIP_A1, "completed"))

        assert offer.attempt == 2

    def test_the_take_is_priced(self) -> None:
        offer = retake_of("clip", (request(),))

        assert offer.estimate == ESTIMATOR.estimate(CLIP, offer.values)

    def test_a_dependent_is_taken_again_with_the_link_of_its_dependency(self) -> None:
        shot = Call("s1", FROM_IMAGES, shot_payload(LINK))

        offer = retake_of("shot", SHOT_PLAN, PLATE_DONE, shot)

        assert offer.values == shot_payload(LINK, take=2)


KEY_PLAN = (plate(), clip_from("plate", key="opening"))
LIPSYNC = "fal-ai/sync-lipsync/v2/pro"


def shot_take(take: int, state: str = "verified") -> Call:
    return Call(f"s{take}", FROM_IMAGES, shot_payload(LINK, take), state, started=100.0 + take)


def candidates_next(
    *calls: Call, candidates: int = 2, document: tuple[Json, ...] = KEY_PLAN
) -> NextStep:
    status = replace(status_for(plan_of(*document), PLATE_DONE, *calls), candidates=candidates)
    return choose(status, ESTIMATOR)


def shot_standing(found: NextStep) -> Standing:
    return next(now for now in found.standings if now.step_id == "shot")


class TestCandidatesOfAKeyRequest:
    def test_a_verified_key_take_is_followed_by_the_next_candidate_on_a_new_marker(self) -> None:
        found = candidates_next(shot_take(1))

        assert found.offer is not None
        assert (found.offer.step.id, found.offer.attempt) == ("shot", 2)
        assert found.offer.values == shot_payload(LINK, take=2)
        assert found.offer.repeats is False
        assert shot_standing(found) == Standing("shot", "ready", "candidate 2 of 2")

    def test_the_request_is_done_once_its_candidates_are_made(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2))

        assert (found.verdict, shot_standing(found).kind) == ("done", "done")

    def test_of_three_candidates_the_third_follows_the_second(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2), candidates=3)

        assert found.offer is not None
        assert found.offer.attempt == 3
        assert shot_standing(found).reason == "candidate 3 of 3"

    def test_three_candidates_made_end_the_request(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2), shot_take(3), candidates=3)

        assert found.verdict == "done"

    def test_one_take_makes_no_candidate(self) -> None:
        assert candidates_next(shot_take(1), candidates=1).verdict == "done"

    def test_a_request_with_no_key_gets_one_take_whatever_the_count(self) -> None:
        found = candidates_next(shot_take(1), document=SHOT_PLAN, candidates=3)

        assert found.verdict == "done"

    def test_a_candidate_whose_result_is_not_verified_is_waited_for(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2, "completed"))

        assert (found.verdict, shot_standing(found)) == (
            "waiting",
            Standing("shot", "awaiting", "candidate s2 is not verified yet; run falkit fetch"),
        )

    def test_a_failed_candidate_uses_its_turn_and_no_other_is_offered(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2, "failed"))

        assert (found.verdict, shot_standing(found).kind) == ("done", "done")

    def test_a_candidate_still_out_holds_the_request(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2, "pending"))

        assert shot_standing(found).kind == "out"

    def test_a_retake_past_the_candidates_is_not_waited_for(self) -> None:
        found = candidates_next(shot_take(1), shot_take(2), shot_take(3, "completed"))

        assert shot_standing(found).kind == "done"

    def test_a_candidate_sent_with_another_input_counts_but_is_not_waited_for(self) -> None:
        reworded = shot_payload(LINK, 2) | {"duration": "8"}
        altered = Call("s2", FROM_IMAGES, reworded, "completed", started=102.0)

        found = candidates_next(shot_take(1), altered)

        assert shot_standing(found).kind == "done"

    def test_a_key_request_whose_endpoint_takes_no_marker_gets_one_take(self) -> None:
        sources = {"video_url": "https://v3.fal.media/files/a.mp4", "audio_url": LINK}
        lip = request(id="lip", endpoint=LIPSYNC, input=sources, key="ending")
        status = replace(status_for(plan_of(lip), Call("l1", LIPSYNC, sources)), candidates=3)

        assert standings(status) == (Standing("lip", "done"),)

    def test_a_key_request_without_a_verified_take_is_offered_as_before(self) -> None:
        found = candidates_next(shot_take(1, "failed"))

        assert shot_standing(found).kind == "stuck"
        assert found.offer is None


def journal_of(call: str, said: str, by: str, step: str = "shot") -> list[Row]:
    """The rows of the journal for a call tied to a request of the plan, and one verdict on it."""
    head = Head(call, FROM_IMAGES, plan_id="demo", step_id=step)
    return [
        Row("outcome", 200.0, head, {"result": "verified"}),
        Row("verdict", 300.0, head, {"by": by, "verdict": said, "file_sha256": "a" * 64}),
    ]


def next_with_journal(rows: list[Row], *calls: Call, candidates: int = 2) -> NextStep:
    status = replace(status_for(plan_of(*KEY_PLAN), PLATE_DONE, *calls), candidates=candidates)
    decided = user_passed(status, join(rows))
    return choose(status, ESTIMATOR, decided=decided)


class TestAKeyRequestTheUserPassed:
    def test_a_lone_take_the_user_passed_is_not_offered_again(self) -> None:
        # The first call was sent with other words, so the one take of this input is take 2.
        found = next_with_journal(journal_of("s2", "pass", "user"), shot_take(2))

        assert found.offer is None
        assert (found.verdict, shot_standing(found).kind) == ("done", "done")

    def test_the_same_take_passed_by_the_agent_still_gets_its_candidate(self) -> None:
        found = next_with_journal(journal_of("s2", "pass", "agent"), shot_take(2))

        assert found.offer is not None
        assert shot_standing(found).kind == "ready"

    def test_a_take_the_user_sent_back_gets_no_such_end(self) -> None:
        found = next_with_journal(journal_of("s2", "redo", "user"), shot_take(2))

        assert found.offer is not None

    def test_a_candidate_still_to_fetch_is_waited_for_after_the_pass(self) -> None:
        found = next_with_journal(
            journal_of("s1", "pass", "user"), shot_take(1), shot_take(2, "completed")
        )

        assert shot_standing(found).kind == "awaiting"

    def test_the_user_passes_the_request_by_its_standing_take_only(self) -> None:
        rows = journal_of("s1", "pass", "user")
        status = replace(
            status_for(plan_of(*KEY_PLAN), PLATE_DONE, shot_take(1), shot_take(2)), candidates=2
        )

        assert user_passed(status, join(rows)) == frozenset()
        assert user_passed(status, join([*rows, *journal_of("s2", "pass", "user")])) == {"shot"}

    def test_a_retake_on_purpose_is_still_offered(self) -> None:
        status = replace(status_for(plan_of(*KEY_PLAN), PLATE_DONE, shot_take(2)), candidates=2)

        assert retake(status, "shot", ESTIMATOR).attempt is not None


class TestAHeldRequest:
    def test_it_stands_held_with_the_file_and_the_finding(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), PLATE_DONE)

        assert standings(status, HELD) == (
            Standing("plate", "done"),
            Standing("shot", "held", HELD_REASON),
        )

    def test_it_is_not_offered_and_nothing_else_to_do_is_a_decision_to_make(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), PLATE_DONE)

        result = choose(status, ESTIMATOR, HELD)

        assert (result.verdict, result.offer) == ("stuck", None)

    def test_the_next_ready_request_is_offered_instead(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN, request()), PLATE_DONE)

        offer = choose(status, ESTIMATOR, HELD).offer

        assert offer is not None
        assert offer.step.id == "clip"

    def test_a_job_that_is_out_makes_it_a_wait(self) -> None:
        document = plan_of(*SHOT_PLAN, request())
        status = status_for(document, PLATE_DONE, Call("t1", CLIP, CLIP_A1, "pending"))

        assert choose(status, ESTIMATOR, HELD).verdict == "waiting"

    def test_waiting_for_the_picture_is_told_before_the_hold(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN))

        assert standings(status, HELD)[1] == Standing("shot", "blocked", "waits for plate")

    def test_a_wrong_input_is_told_before_the_hold(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), PLATE_DONE, input_problems={"shot": (NO_PROMPT,)})

        assert standings(status, HELD)[1].kind == "stuck"

    def test_a_request_done_already_stays_done(self) -> None:
        status = status_for(
            plan_of(*SHOT_PLAN), PLATE_DONE, Call("s1", FROM_IMAGES, shot_payload(LINK))
        )

        assert standings(status, HELD)[1] == Standing("shot", "done")

    def test_without_holds_nothing_is_held(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), PLATE_DONE)

        assert standings(status)[1] == Standing("shot", "ready")

    def test_another_take_of_it_is_refused_with_the_reason(self) -> None:
        status = status_for(
            plan_of(*SHOT_PLAN), PLATE_DONE, Call("s1", FROM_IMAGES, shot_payload(LINK))
        )

        with pytest.raises(NextStepError, match=f"^{re.escape(f'shot: {HELD_REASON}')}$"):
            retake(status, "shot", ESTIMATOR, HELD)

    def test_another_take_of_a_request_that_is_not_held_goes_on(self) -> None:
        status = status_for(plan_of(*SHOT_PLAN), PLATE_DONE)

        assert retake(status, "plate", ESTIMATOR, HELD).step.id == "plate"


class TestAProbePerPremiseClass:
    """A premise class that no verified take has tried gets one probe before the rest of it."""

    TWO = (carrier("a", "reflection"), carrier("b", "reflection"), carrier("c"))

    def test_the_first_ready_request_of_the_class_is_the_probe_and_the_rest_wait_for_it(
        self,
    ) -> None:
        assert next_of(self.TWO).standings == (
            Standing("a", "ready"),
            waits_for("b", "a", "reflection"),
            Standing("c", "ready"),
        )

    def test_a_probe_is_offered_before_a_request_with_a_lower_priority_number(self) -> None:
        document = (carrier("a", priority=1), carrier("b", "strike_break", priority=3))

        assert offer_of(document).step.id == "b"

    def test_the_probe_of_a_class_is_its_first_ready_request_by_priority(self) -> None:
        document = (carrier("a", "reflection", priority=3), carrier("b", "reflection", priority=1))

        assert next_of(document).standings == (
            waits_for("a", "b", "reflection"),
            Standing("b", "ready"),
        )

    def test_probes_of_different_classes_go_by_priority_between_them(self) -> None:
        document = (
            carrier("a", "reflection", priority=2),
            carrier("b", "strike_break", priority=1),
        )

        assert offer_of(document).step.id == "b"

    def test_a_request_carrying_two_classes_probes_both(self) -> None:
        document = (carrier("a", "reflection", "strike_break"), carrier("b", "strike_break"))

        assert next_of(document).standings[1] == waits_for("b", "a", "strike_break")

    def test_a_request_held_by_one_class_leaves_its_other_class_to_another_probe(self) -> None:
        document = (
            carrier("a", "reflection"),
            carrier("b", "reflection", "one_becomes_many"),
            carrier("c", "one_becomes_many"),
        )

        assert next_of(document).standings == (
            Standing("a", "ready"),
            waits_for("b", "a", "reflection"),
            Standing("c", "ready"),
        )

    def test_a_request_waiting_for_its_dependency_is_not_the_probe(self) -> None:
        document = (plate(), clip_from("plate", premise=["reflection"]), carrier("d", "reflection"))

        result = next_of(document)

        assert result.standings[1:] == (
            Standing("shot", "blocked", "waits for plate"),
            Standing("d", "ready"),
        )
        assert result.offer is not None
        assert result.offer.step.id == "d"

    def test_while_the_probe_is_out_a_request_outside_the_class_is_offered(self) -> None:
        result = next_of(self.TWO, called(self.TWO, "a", "pending"))

        assert result.standings[1] == waits_for("b", "a", "reflection")
        assert result.offer is not None
        assert result.offer.step.id == "c"

    @pytest.mark.parametrize(
        ("state", "verdict"),
        [("pending", "waiting"), ("fetched", "waiting"), ("failed", "stuck"), ("refused", "stuck")],
    )
    def test_the_rest_of_the_class_waits_on_its_probe_until_a_take_of_it_is_verified(
        self, state: str, verdict: str
    ) -> None:
        document = self.TWO[:2]

        result = next_of(document, called(document, "a", state))

        assert (result.verdict, result.offer) == (verdict, None)
        assert result.standings[1] == waits_for("b", "a", "reflection")

    def test_a_verified_probe_frees_the_rest_of_its_class(self) -> None:
        result = next_of(self.TWO, called(self.TWO, "a"))

        assert result.standings[1:] == (Standing("b", "ready"), Standing("c", "ready"))
        assert result.offer is not None
        assert result.offer.step.id == "b"

    def test_a_request_of_the_class_called_on_purpose_is_its_probe(self) -> None:
        result = next_of(self.TWO, called(self.TWO, "b", "pending"))

        assert result.standings[0] == waits_for("a", "b", "reflection")

    def test_a_probe_out_with_another_input_is_still_the_probe(self) -> None:
        altered = Call(
            "t1",
            CLIP,
            {"duration": "9", "prompt": "a", "end_user_id": demo_marker("a", 1)},
            "pending",
        )

        assert next_of(self.TWO, altered).standings[1] == waits_for("b", "a", "reflection")

    def test_of_two_requests_called_the_first_of_the_plan_is_named(self) -> None:
        document = (*self.TWO[:2], carrier("d", "reflection"))
        calls = (called(document, "a", "failed"), called(document, "b", "pending"))

        assert next_of(document, *calls).standings[2] == waits_for("d", "a", "reflection")

    def test_a_request_waits_for_the_probe_of_any_class_it_carries(self) -> None:
        document = (
            carrier("a", "one_becomes_many"),
            carrier("b", "reflection", "one_becomes_many"),
        )

        assert next_of(document).standings[1] == waits_for("b", "a", "one_becomes_many")

    def test_a_request_waiting_for_the_probe_can_still_be_taken_on_purpose(self) -> None:
        assert retake_of("b", self.TWO).step.id == "b"

    def test_the_probe_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_next"):
            next_of(self.TWO)

        assert "plan demo: the next request is a (a probe of its premise class)" in caplog.messages


class TestLogging:
    def test_the_choice_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_next"):
            next_of((plate(),))

        assert "plan demo: the next request is plate" in caplog.messages

    def test_a_wait_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_next"):
            next_of((plate(),), Call("t1", PLATE, PIER, "pending"))

        assert "plan demo: nothing to run now (waiting)" in caplog.messages

    def test_the_requests_that_are_not_offered_for_their_input_are_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="falkit.plan_next"):
            next_of((plate(),), wrong={"plate": (NO_PROMPT,)})

        assert "plan demo: requests with a wrong input are not offered: plate" in caplog.messages

    def test_a_plan_without_a_wrong_input_logs_no_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="falkit.plan_next"):
            next_of((plate(),))

        assert caplog.messages == []

    def test_a_take_on_purpose_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_next"):
            retake_of("plate", (plate(),))

        assert "plan demo: another take of plate was asked for" in caplog.messages
