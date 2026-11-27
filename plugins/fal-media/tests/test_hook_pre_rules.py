"""The PreToolUse engine for billable calls: the order of the rules, and the reservation."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from fal_hook_docs import VIDEO, input_of, speech_call, tool_call, video_call
from fal_ledger_docs import (
    NOON,
    PutRaw,
    PutRows,
    budget_row,
    denied_rules,
    event,
    failed_call,
    readable_rows,
    refused_call,
    reserved,
    rows_of,
)
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import LedgerFile, LedgerStorageError
from falkit.request_hash import input_sha256


class TestLedgerIntegrity:
    def test_a_damaged_line_stops_all_spending_and_names_the_line(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b"garbage\n")

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("deny", "ledger_damaged")
        assert "1 damaged line(s), the first at line 2" in verdict.reason
        assert "falkit doctor" in verdict.reason
        assert [row.kind for row in readable_rows(ledger.path)] == ["budget", "denied"]

    def test_two_damaged_lines_are_counted(
        self, guard: PreGuard, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b"garbage\nmore garbage\n")

        assert "2 damaged line(s), the first at line 2" in guard.judge(video_call()).reason

    def test_a_cut_off_last_row_does_not_stop_spending(
        self, guard: PreGuard, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b'{"v":1,"kind":"rese')

        assert guard.judge(video_call()).decision == "allow"

    def test_the_cut_off_row_is_closed_and_noted_by_the_next_reservation(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b'{"v":1,"kind":"rese')

        guard.judge(video_call())

        kinds = [row.kind for row in readable_rows(ledger.path)]
        assert kinds == ["budget", "note", "reserved"]
        assert ledger.snapshot().damaged == []

    def test_damage_is_found_before_anything_else_is_read(
        self, guard: PreGuard, put_raw: PutRaw
    ) -> None:
        put_raw(b"garbage\n")

        verdict = guard.judge(tool_call("submit_job", {}))

        assert verdict.rule == "ledger_damaged"


class TestBadInput:
    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"endpoint_id": VIDEO},
            {"input": {}},
            {"endpoint_id": 5, "input": {}},
            {"endpoint_id": "", "input": {}},
            {"endpoint_id": VIDEO, "input": "a prompt"},
            {"endpoint_id": VIDEO, "input": [1]},
            {"endpoint_id": VIDEO, "input": None},
            {"endpoint_id": VIDEO, "input": {"a": float("nan")}},
        ],
    )
    @pytest.mark.parametrize("tool", ["run_model", "submit_job"])
    def test_a_call_without_an_endpoint_and_an_input_object_is_denied(
        self,
        guard: PreGuard,
        ledger: Ledger,
        put_rows: PutRows,
        tool: str,
        arguments: dict[str, object],
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(tool_call(tool, arguments))

        assert (verdict.decision, verdict.rule) == ("deny", "bad_input")
        assert verdict.reason.startswith("Cannot price this call: ")
        assert denied_rules(ledger.path) == ["bad_input"]


class TestBudgetAndBreaker:
    def test_without_a_budget_nothing_billable_runs(self, guard: PreGuard, ledger: Ledger) -> None:
        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("deny", "no_budget")
        assert "falkit budget set --total USD" in verdict.reason
        assert denied_rules(ledger.path) == ["no_budget"]

    def test_the_denied_row_carries_the_endpoint_and_the_input_hash(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        call = video_call(tool_use_id="toolu_5")

        guard.judge(call)

        [row] = rows_of(ledger.path)
        assert row.text("endpoint") == VIDEO
        assert row.text("input_sha256") == input_sha256(input_of(call))
        assert row.text("tool_use_id") == "toolu_5"

    def test_the_latest_budget_row_decides(self, guard: PreGuard, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0, NOON - 7200), budget_row(1.0, NOON - 3600))

        assert guard.judge(video_call()).rule == "cap_total"

    def test_a_budget_lets_a_small_call_through(self, guard: PreGuard, put_rows: PutRows) -> None:
        put_rows(budget_row())

        assert guard.judge(video_call()).decision == "allow"

    @pytest.mark.parametrize("kind", ["auth", "lock", "unclassified"])
    def test_three_failures_of_the_kinds_that_mean_trouble_open_the_breaker(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows, kind: str
    ) -> None:
        rows = [
            row for n in range(3) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10, kind)
        ]
        put_rows(budget_row(), *rows)

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("deny", "breaker")
        assert "last 3 billable calls" in verdict.reason
        assert "authentication, lock or unclassified failures" in verdict.reason
        assert "Check the sign-in and the account" in verdict.reason
        assert "falkit breaker reset" in verdict.reason
        assert denied_rules(ledger.path) == ["breaker"]

    def test_two_failures_are_not_enough(self, guard: PreGuard, put_rows: PutRows) -> None:
        rows = [row for n in range(2) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10)]
        put_rows(budget_row(), *rows)

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    @pytest.mark.parametrize("kind", ["validation", "server", "timeout"])
    def test_failures_of_the_kinds_that_say_nothing_of_the_account_do_not_count(
        self, guard: PreGuard, put_rows: PutRows, kind: str
    ) -> None:
        rows = [
            row for n in range(5) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10, kind)
        ]
        put_rows(budget_row(), *rows)

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    def test_refusals_never_open_the_breaker(self, guard: PreGuard, put_rows: PutRows) -> None:
        rows = [row for n in range(5) for row in refused_call(f"toolu_r{n}", NOON - 600 + n * 10)]
        put_rows(budget_row(), *rows)

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    def test_a_reset_row_closes_the_breaker(self, guard: PreGuard, put_rows: PutRows) -> None:
        rows = [row for n in range(3) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10)]
        put_rows(budget_row(), *rows, event("breaker", NOON - 100, action="reset"))

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    def test_the_breaker_does_not_stop_free_tools(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        rows = [row for n in range(3) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10)]
        put_rows(budget_row(), *rows)

        assert guard.judge(tool_call("check_job")).decision is None
        assert denied_rules(ledger.path) == []


class TestSynchronousRuns:
    def test_run_model_on_an_endpoint_that_is_not_marked_sync_is_denied(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(video_call("run_model"))

        assert (verdict.decision, verdict.rule) == ("deny", "async_only")
        assert "run_model waits only 45 s" in verdict.reason
        assert f"{VIDEO} is not marked sync_ok" in verdict.reason
        assert "Use submit_job, then wait_for_jobs." in verdict.reason
        assert denied_rules(ledger.path) == ["async_only"]

    def test_run_model_on_an_endpoint_marked_sync_is_judged_like_any_call(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        assert guard.judge(speech_call("run_model")).decision == "allow"

    @pytest.mark.parametrize("call", [video_call("submit_job"), speech_call("submit_job")])
    def test_submit_job_is_fine_for_every_priced_endpoint(
        self, guard: PreGuard, put_rows: PutRows, call: ToolCall
    ) -> None:
        put_rows(budget_row())

        assert guard.judge(call).decision == "allow"

    def test_run_model_on_an_unknown_endpoint_is_denied_as_unknown_not_as_slow(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(tool_call("run_model", {"endpoint_id": "who/knows", "input": {}}))

        assert verdict.rule == "unknown_endpoint"


class TestPrice:
    def test_an_endpoint_with_no_price_rule_is_denied(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(tool_call("submit_job", {"endpoint_id": "who/knows", "input": {}}))

        assert (verdict.decision, verdict.rule) == ("deny", "unknown_endpoint")
        assert "No price rule exists for who/knows" in verdict.reason
        assert "data/models.json" in verdict.reason
        assert denied_rules(ledger.path) == ["unknown_endpoint"]

    @pytest.mark.parametrize(
        ("call", "problem"),
        [
            (video_call(resolution="8K"), "resolution '8K' has no price"),
            (speech_call("submit_job", text="x" * 6000), "more than the 5000"),
            (speech_call("submit_job", text=None), "neither text nor inputs"),
        ],
        ids=["resolution", "too long", "no text"],
    )
    def test_an_input_that_no_rule_can_price_is_denied_with_the_reason(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows, call: ToolCall, problem: str
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert verdict.reason.startswith("This input cannot be priced: ")
        assert problem in verdict.reason
        assert denied_rules(ledger.path) == ["unpriceable"]


@dataclass(frozen=True)
class Scenario:
    """A ledger, a call, and the rule that must answer it."""

    call: ToolCall
    rule: str
    rows: tuple[Event, ...] = ()
    garbage: bool = False
    # What the refusal records as the worst-case cost; None when the call was never priced.
    cost: float | None = None


def breaker_rows() -> list[Event]:
    return [row for n in range(3) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10)]


def earlier_call(
    endpoint: str, payload: dict[str, object], tool_use_id: str = "toolu_old"
) -> Event:
    return reserved(tool_use_id, NOON - 60, endpoint=endpoint, input_sha256=input_sha256(payload))


UNPRICEABLE_SYNC = video_call("run_model", resolution="8K")
SAME_VIDEO = video_call()
SAME_INPUT = input_of(SAME_VIDEO)
UNKNOWN_CALL = tool_call("submit_job", {"endpoint_id": "who/knows", "input": {"prompt": "same"}})
UNPRICEABLE_SUBMIT = video_call(resolution="8K")
UNPRICEABLE_INPUT = input_of(UNPRICEABLE_SUBMIT)

ORDER = [
    pytest.param(
        Scenario(tool_call("submit_job", {}), "ledger_damaged", garbage=True),
        id="a damaged ledger beats a call that is not even readable",
    ),
    pytest.param(
        Scenario(tool_call("submit_job", {}), "bad_input"),
        id="a call that is not readable beats a reused call id",
    ),
    pytest.param(
        Scenario(
            video_call(tool_use_id="toolu_old", prompt="another"),
            "tool_use_reused",
            rows=(earlier_call(VIDEO, SAME_INPUT),),
        ),
        id="a reused call id beats a missing budget",
    ),
    pytest.param(
        Scenario(UNPRICEABLE_SYNC, "no_budget", rows=tuple(breaker_rows())),
        id="a missing budget beats an open breaker",
    ),
    pytest.param(
        Scenario(UNPRICEABLE_SYNC, "breaker", rows=(budget_row(), *breaker_rows())),
        id="an open breaker beats a slow endpoint",
    ),
    pytest.param(
        Scenario(UNPRICEABLE_SYNC, "async_only", rows=(budget_row(),)),
        id="a slow endpoint beats an input with no price",
    ),
    pytest.param(
        Scenario(
            UNKNOWN_CALL,
            "unknown_endpoint",
            rows=(budget_row(1.0), earlier_call("who/knows", {"prompt": "same"})),
        ),
        id="an endpoint with no price beats a duplicate",
    ),
    pytest.param(
        Scenario(
            UNPRICEABLE_SUBMIT,
            "unpriceable",
            rows=(budget_row(1.0), earlier_call(VIDEO, UNPRICEABLE_INPUT)),
        ),
        id="an input with no price beats a duplicate",
    ),
    pytest.param(
        Scenario(
            SAME_VIDEO,
            "duplicate_in_flight",
            rows=(budget_row(1.0), earlier_call(VIDEO, SAME_INPUT)),
            cost=2.1,
        ),
        id="a duplicate beats a cap",
    ),
    pytest.param(
        Scenario(SAME_VIDEO, "cap_total", rows=(budget_row(1.0),), cost=2.1),
        id="a cap beats a question",
    ),
]


ORPHANED = pytest.param(
    Scenario(
        SAME_VIDEO,
        "duplicate_orphaned",
        rows=(
            budget_row(1.0),
            earlier_call(VIDEO, SAME_INPUT),
            event("orphaned", NOON - 30, tool_use_id="toolu_old", reason="no reply"),
        ),
        cost=2.1,
    ),
    id="an orphan",
)


def stock(scenario: Scenario, put_rows: PutRows, put_raw: PutRaw) -> None:
    put_rows(*scenario.rows)
    if scenario.garbage:
        put_raw(b"garbage\n")


class TestOrder:
    """Each scenario breaks every rule below its own, so the first rule in the order answers."""

    @pytest.mark.parametrize("scenario", ORDER)
    def test_the_first_rule_in_the_order_answers(
        self, guard: PreGuard, put_rows: PutRows, put_raw: PutRaw, scenario: Scenario
    ) -> None:
        stock(scenario, put_rows, put_raw)

        assert guard.judge(scenario.call).rule == scenario.rule

    @pytest.mark.parametrize("scenario", [*ORDER[2:], ORPHANED])
    def test_a_refusal_names_the_request_and_the_cost_in_the_ledger(
        self,
        guard: PreGuard,
        ledger: Ledger,
        put_rows: PutRows,
        put_raw: PutRaw,
        scenario: Scenario,
    ) -> None:
        stock(scenario, put_rows, put_raw)

        guard.judge(scenario.call)

        [row] = [row for row in rows_of(ledger.path) if row.kind == "denied"]
        assert row.text("endpoint") == scenario.call.tool_input["endpoint_id"]
        assert row.text("input_sha256") == input_sha256(input_of(scenario.call))
        assert row.maybe_number("usd_worst_case") == scenario.cost


class TestReservation:
    def test_a_call_that_passes_every_rule_is_reserved_at_its_worst_case(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(video_call(tool_use_id="toolu_77"))

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert verdict.reason == f"Reserved up to $2.10 for {VIDEO}; $47.90 of the budget remains."
        entry = ledger.snapshot().entries["toolu_77"]
        assert (entry.state, entry.usd_reserved, entry.tool, entry.endpoint) == (
            "reserved",
            2.1,
            "submit_job",
            VIDEO,
        )

    def test_the_row_carries_the_call_the_place_and_the_time(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        call = video_call(tool_use_id="toolu_77", end_user_id="step-2-attempt-1")

        guard.judge(call)

        row = rows_of(ledger.path)[-1]
        assert row.kind == "reserved"
        assert (row.text("cwd"), row.text("session"), row.t) == (
            "/home/user/project",
            "sess-1",
            NOON,
        )
        assert row.text("marker") == "step-2-attempt-1"
        assert row.text("input_sha256") == input_sha256(input_of(call))

    def test_a_call_without_a_marker_or_place_leaves_those_fields_out(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        call = video_call()
        bare = type(call)(call.tool_name, call.tool_use_id, call.tool_input)

        guard.judge(bare)

        row = rows_of(ledger.path)[-1]
        assert [name for name in ("cwd", "session", "marker") if name in row.fields] == []

    def test_a_synchronous_run_is_reserved_the_same_way(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        guard.judge(speech_call("run_model", tool_use_id="toolu_8"))

        entry = ledger.snapshot().entries["toolu_8"]
        assert (entry.tool, entry.usd_reserved) == ("run_model", 0.105)

    def test_the_same_call_judged_again_keeps_its_one_reservation(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        call = video_call(tool_use_id="toolu_77")

        first = guard.judge(call)
        second = guard.judge(call)

        assert (first.rule, second.rule) == ("reserved", "already_reserved")
        assert (first.decision, second.decision) == ("allow", "allow")
        assert "already holds its reservation of $2.10" in second.reason
        assert [row.kind for row in rows_of(ledger.path)].count("reserved") == 1

    def test_the_same_call_id_for_the_same_input_on_another_endpoint_is_denied(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        guard.judge(speech_call("submit_job", tool_use_id="toolu_77"))
        same_input = speech_call("submit_job", tool_use_id="toolu_77").tool_input["input"]
        elsewhere = tool_call("submit_job", {"endpoint_id": VIDEO, "input": same_input}, "toolu_77")

        assert guard.judge(elsewhere).rule == "tool_use_reused"

    def test_the_same_call_id_for_another_request_is_denied(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        guard.judge(video_call(tool_use_id="toolu_77"))

        verdict = guard.judge(video_call(tool_use_id="toolu_77", prompt="another"))

        assert (verdict.decision, verdict.rule) == ("deny", "tool_use_reused")
        assert denied_rules(ledger.path) == ["tool_use_reused"]


class TestLedgerUnavailable:
    def test_a_lock_that_cannot_be_taken_denies_the_call(self, locked_out_guard: PreGuard) -> None:
        verdict = locked_out_guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("deny", "ledger_unavailable")
        assert "held by another process" in verdict.reason
        assert "falkit doctor" in verdict.reason

    def test_a_reservation_that_cannot_be_written_never_ends_in_allow(
        self, guard: PreGuard, put_rows: PutRows, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        put_rows(budget_row())

        def refuse(self: LedgerFile, data: bytes) -> None:
            raise LedgerStorageError("the disk is full")

        monkeypatch.setattr(LedgerFile, "append", refuse)

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("deny", "ledger_unavailable")
        assert "the disk is full" in verdict.reason


class TestExpiry:
    def test_a_reservation_without_a_reply_turns_into_an_orphan_that_is_still_counted(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(2.2), reserved("toolu_old", NOON - 181, usd_reserved=2.1))

        verdict = guard.judge(video_call(tool_use_id="toolu_new", prompt="another"))

        assert verdict.rule == "cap_total"
        assert ledger.snapshot().entries["toolu_old"].state == "orphaned"

    def test_a_reservation_inside_the_window_stays_reserved(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(2.2), reserved("toolu_old", NOON - 179, usd_reserved=2.1))

        guard.judge(video_call(tool_use_id="toolu_new", prompt="another"))

        assert ledger.snapshot().entries["toolu_old"].state == "reserved"
