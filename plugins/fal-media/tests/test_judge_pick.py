"""The pick between two passed takes: the answer to one sheet, the two orders decided together,
and the ledger row that keeps the outcome."""

from __future__ import annotations

import json

import pytest
from fal_ledger_docs import event, state_of
from falkit.judge_pick import (
    PickAnswer,
    PickVerdict,
    SetOut,
    check_pick_answer,
    decide_pick,
)
from falkit.ledger_events import Event
from falkit.ledger_pick import PICK_TOPIC, TakePick, pick_fields
from falkit.ledger_state import LedgerState

SHA = "c" * 64
# The earlier try A is first in order 1; order 2 shows the later try B first.
ORDER_1 = SetOut("code-1", 1, "A", "B")
ORDER_2 = SetOut("code-2", 2, "B", "A")
OFFER = TakePick(
    "demo", "shot", ("code-1", "code-2"), "A", SHA, ("B",), True, False, "clears", "agent"
)


def answer(pick: str, why: str = "it clears") -> PickAnswer:
    return check_pick_answer({"sheet": "code", "pick": pick, "why": why})


def decided(first: str, second: str) -> PickVerdict:
    return decide_pick([(ORDER_1, answer(first, "one")), (ORDER_2, answer(second, "two"))])


def pick_row(t: float = 1000.0, **changes: object) -> Event:
    return event("note", t, topic=PICK_TOPIC, **(pick_fields(OFFER) | changes))


class TestTheAnswerToOneSheet:
    def test_a_well_formed_answer_is_read(self) -> None:
        found = check_pick_answer({"sheet": "abc", "pick": "either", "why": "both clear"})

        assert found == PickAnswer("abc", "either", "both clear")

    @pytest.mark.parametrize(
        ("document", "message"),
        [
            ([], "the answer must be a JSON object"),
            ({"sheet": "abc", "pick": "first"}, "must hold sheet, pick and why and nothing else"),
            (
                {"sheet": "abc", "pick": "first", "why": "x", "score": 3},
                "got pick, score, sheet, why",
            ),
            ({"sheet": "abc", "pick": "third", "why": "x"}, "pick must be one of first, second"),
            ({"sheet": "abc", "pick": "first", "why": " "}, "why must be a sentence"),
            ({"sheet": "", "pick": "first", "why": "x"}, "sheet must be the sheet code"),
        ],
    )
    def test_an_answer_of_another_shape_is_refused(self, document: object, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            check_pick_answer(document)


class TestTheTwoOrders:
    def test_both_orders_naming_the_same_take_hold(self) -> None:
        # A is first in order 1 and second in order 2.
        assert decided("first", "second") == PickVerdict("A", ("B",), True, "one")

    def test_the_later_try_can_be_the_one_picked(self) -> None:
        assert decided("second", "first") == PickVerdict("B", ("A",), True, "one")

    def test_a_in_one_order_and_b_in_the_other_gives_either(self) -> None:
        verdict = decided("first", "first")

        assert verdict == PickVerdict(None, (), False, "one")
        assert not verdict.holds

    def test_a_take_named_in_one_order_only_does_not_hold(self) -> None:
        verdict = decided("either", "second")

        assert verdict == PickVerdict("A", ("B",), False, "two")
        assert not verdict.holds

    def test_either_in_both_orders_is_no_pick(self) -> None:
        assert decided("either", "either") == PickVerdict(None, (), False, "one")

    def test_the_answers_may_come_in_either_order(self) -> None:
        verdict = decide_pick([(ORDER_2, answer("second")), (ORDER_1, answer("first"))])

        assert (verdict.take, verdict.holds) == ("A", True)

    @pytest.mark.parametrize(
        "answered",
        [
            [(ORDER_1, answer("first"))],
            [(ORDER_1, answer("first")), (ORDER_1, answer("first"))],
            [(ORDER_1, answer("first")), (SetOut("code-3", 2, "C", "A"), answer("second"))],
        ],
    )
    def test_answers_that_are_not_the_two_orders_of_two_takes_are_refused(
        self, answered: list[tuple[SetOut, PickAnswer]]
    ) -> None:
        with pytest.raises(ValueError, match=r"a pick needs|the two orders of the same two takes"):
            decide_pick(answered)


class TestTheLedgerRow:
    def test_the_state_keeps_the_latest_pick_of_each_request(self) -> None:
        state = state_of(pick_row(), pick_row(2000.0, applied=True, by="user"))

        assert state.picks_of("demo") == {
            "shot": TakePick(
                "demo", "shot", ("code-1", "code-2"), "A", SHA, ("B",), True, True, "clears", "user"
            )
        }
        assert state.picks_of("other") == {}

    def test_a_pick_that_did_not_hold_is_kept_with_no_take(self) -> None:
        state = state_of(pick_row(take=None, sha256=None, over=[], both_orders=False))

        assert state.picks_of("demo")["shot"].take is None
        assert not state.picks_of("demo")["shot"].holds

    @pytest.mark.parametrize(
        "spoiled",
        [
            {"applied": True},
            {"applied": True, "by": "user", "both_orders": False},
            {"by": "judge"},
            {"sha256": None},
            {"take": None, "sha256": None},
            {"take": None, "over": []},
            {"over": ["A"]},
            {"over": []},
            {"sheets": ["code-1"]},
            {"sheets": []},
            {"sheets": ["code-1"], "by": "user"},
            {"both_orders": "yes"},
            {"why": ""},
        ],
    )
    def test_a_row_it_cannot_use_is_an_anomaly_and_sets_nothing(
        self, spoiled: dict[str, object]
    ) -> None:
        state = state_of(pick_row(), pick_row(2000.0, **spoiled))

        assert state.picks_of("demo") == {"shot": OFFER}
        assert state.anomalies[0].startswith("a pick row cannot be used")

    def test_the_users_own_pick_answered_no_sheet(self) -> None:
        state = state_of(pick_row(sheets=[], applied=True, by="user"))

        assert state.picks_of("demo")["shot"].sheets == ()
        assert state.picks_of("demo")["shot"].applied

    def test_it_survives_the_record_of_the_state(self) -> None:
        state = state_of(pick_row())

        again = LedgerState.from_record(json.loads(json.dumps(state.as_record())))

        assert again.picks_of("demo") == state.picks_of("demo")

    def test_a_merged_snapshot_takes_the_home_ledgers_own(self) -> None:
        own, other = state_of(pick_row()), state_of(pick_row(plan_id="else"))

        merged = LedgerState.merged([own, other])

        assert merged.picks_of("demo") == {"shot": OFFER}
        assert merged.picks_of("else") == {}
