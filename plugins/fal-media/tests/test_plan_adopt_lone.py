"""A call made outside any plan stands for one request of it, on the user's word."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from fal_adopt_docs import Walk, verdict
from fal_ledger_docs import state_of
from fal_plan_docs import PLATE, VOICE, Call, parsed, plan, plate, shipped_schemas, voice
from falkit.ledger_events import Event
from falkit.plan_adopt import AdoptionRun, LoneAdoption
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus, StepStatus, status_as_sent

REASON = "voiced by hand before the plan was written; the owner keeps these takes"
FILE_SHA = "a" * 64


def script() -> Plan:
    """A plate and a line of voice, as the plan words them now."""
    return parsed(plan(plate(input={"prompt": "a pier at dawn"}), voice()))


def by_hand(tool_use_id: str = "v1", *, state: str = "verified", endpoint: str = VOICE) -> Call:
    """A voice call sent without the plan: other words, and no marker of any plan."""
    return Call(
        tool_use_id,
        endpoint,
        {"text": "Good morning, said again"},
        state,
        file_sha256=FILE_SHA,
        legacy=True,
    )


def lone(
    calls: Sequence[Call], extra: Sequence[Event] = (), step: str = "voice", call: str = "v1"
) -> Walk:
    rows = [row for each in calls for row in each.rows()] + list(extra)
    state = state_of(*rows)
    entry = state.entry(call)
    assert entry is not None
    engine = LoneAdoption(AdoptionRun("demo", REASON, 1000.0, frozenset({step})), entry)
    status = status_as_sent(script(), state, shipped_schemas(), adopter=engine)
    return Walk(tuple(engine.decisions), status)


def voice_step(status: PlanStatus) -> StepStatus:
    [found] = [each for each in status.steps if each.step.id == "voice"]
    return found


class TestALoneCallStands:
    def test_a_verified_call_with_other_words_stands_for_the_named_request(self) -> None:
        result = lone([by_hand()])

        assert result.outcomes() == {"voice": "adopted"}
        [take] = voice_step(result.status).takes
        assert take.entry.tool_use_id == "v1"
        assert take.adopted is not None
        assert (take.adopted.lone, take.adopted.origin) == (True, "a lone call")
        assert take.adopted.reason == REASON
        assert voice_step(result.status).state == "verified"

    def test_the_call_is_no_longer_ad_hoc_once_it_stands(self) -> None:
        result = lone([by_hand()])

        assert result.status.ad_hoc == ()

    def test_only_the_named_request_is_decided(self) -> None:
        result = lone([by_hand()])

        assert [each.step_id for each in result.decisions] == ["voice"]

    def test_a_file_nobody_judged_is_flagged_as_unjudged(self) -> None:
        assert lone([by_hand()]).decision("voice").unjudged is True

    def test_a_file_that_passed_is_not_flagged(self) -> None:
        result = lone([by_hand()], [verdict("v1", FILE_SHA)])

        assert result.decision("voice").unjudged is False

    def test_the_written_row_alone_makes_the_call_a_take_on_a_later_walk(self) -> None:
        adoption = lone([by_hand()]).decision("voice").adoption
        assert adoption is not None
        row = Event(
            "adopted",
            1000.0,
            {
                "tool_use_id": "v1",
                "plan_id": "demo",
                "step_id": "voice",
                "input_sha256": adoption.input_sha256,
                "reason": REASON,
            },
        )
        rows = [*by_hand().rows(), row]

        status = status_as_sent(script(), state_of(*rows), shipped_schemas())

        assert voice_step(status).state == "verified"


class TestALoneCallIsRefused:
    @pytest.mark.parametrize("state", ["completed", "fetched", "failed"])
    def test_a_call_not_yet_verified_is_refused_with_how_to_fetch_it(self, state: str) -> None:
        result = lone([by_hand(state=state)])

        assert result.outcomes() == {"voice": "refused"}
        assert f"is {state}, not verified" in result.why("voice")
        assert "falkit fetch v1 --out DIR" in result.why("voice")

    def test_a_call_on_another_endpoint_is_refused(self) -> None:
        result = lone([by_hand(endpoint=PLATE)])

        assert result.why("voice") == f"the call ran on {PLATE}, and the request asks for {VOICE}"

    def test_a_call_whose_file_was_judged_redo_is_refused(self) -> None:
        redo = verdict("v1", FILE_SHA, "redo", "the voice clips at the end")

        result = lone([by_hand()], [redo])

        assert result.why("voice") == "a file of the call v1 was judged redo"

    def test_a_request_with_a_verified_take_of_its_own_is_skipped(self) -> None:
        own = Call("v0", VOICE, {"text": "Good morning"}, file_sha256="b" * 64)

        result = lone([own, by_hand()])

        assert result.outcomes() == {"voice": "skipped"}
        assert result.why("voice") == "it already has a verified take"

    def test_a_run_naming_two_requests_is_refused_before_any_walk(self) -> None:
        entry = state_of(*by_hand().rows()).entry("v1")
        assert entry is not None
        run = AdoptionRun("demo", REASON, 1000.0, frozenset({"voice", "plate"}))

        with pytest.raises(ValueError, match="exactly one request"):
            LoneAdoption(run, entry)
