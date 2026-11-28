"""Replaying a ledger file: damage is fenced off, and the same rows give the same state."""

from __future__ import annotations

import hashlib
import logging

import pytest
from fal_ledger_docs import ENDPOINT, encoded, entry_of, event, reserved, state_of
from falkit.ledger_events import Event, encode_event
from falkit.ledger_state import LedgerState

ROWS = (
    event("budget", 10.0, total_usd=40),
    reserved("toolu_1", 100.0),
    event("pending", 101.0, request_id="req-1"),
    event("completed", 102.0),
)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class TestReplayOfCleanFiles:
    def test_an_empty_file_is_an_empty_ledger(self) -> None:
        state = LedgerState.replay(b"")

        assert (dict(state.entries), state.budget, state.event_count) == ({}, None, 0)
        assert (state.damaged, state.torn_tail, state.torn_closed, state.anomalies) == (
            [],
            None,
            [],
            [],
        )

    def test_rows_are_applied_in_the_order_of_the_file(self) -> None:
        state = LedgerState.replay(encoded(*ROWS))

        assert entry_of(state).state == "completed"
        assert (state.event_count, state.last_event_at) == (4, 102.0)

    def test_the_same_rows_give_the_same_state_whether_replayed_or_applied_one_by_one(self) -> None:
        replayed = LedgerState.replay(encoded(*ROWS))
        applied = state_of(*ROWS)

        assert dict(replayed.entries) == dict(applied.entries)
        assert replayed.budget == applied.budget
        assert replayed.breaker_streak == applied.breaker_streak

    def test_replaying_twice_gives_the_same_state(self) -> None:
        data = encoded(*ROWS)

        assert dict(LedgerState.replay(data).entries) == dict(LedgerState.replay(data).entries)

    @pytest.mark.parametrize("blank", [b"\n", b"   \n", b"\t\n", b"\r\n"])
    def test_blank_lines_between_rows_are_not_damage(self, blank: bytes) -> None:
        data = encode_event(ROWS[1]) + blank + encode_event(ROWS[2])

        state = LedgerState.replay(data)

        assert state.damaged == []
        assert entry_of(state).state == "pending"

    def test_rows_with_windows_line_endings_are_read(self) -> None:
        data = b"".join(encode_event(row)[:-1] + b"\r\n" for row in ROWS)

        state = LedgerState.replay(data)

        assert state.damaged == []
        assert state.event_count == 4

    def test_a_last_row_that_lost_only_its_newline_is_a_row_not_a_torn_tail(self) -> None:
        state = LedgerState.replay(encoded(*ROWS)[:-1])

        assert state.torn_tail is None
        assert entry_of(state).state == "completed"


class TestDamagedLines:
    def test_a_bad_line_in_the_middle_is_fenced_off_and_the_rows_around_it_still_count(
        self,
    ) -> None:
        garbage = b"this is not a row"
        data = encode_event(ROWS[1]) + garbage + b"\n" + encode_event(ROWS[2])

        state = LedgerState.replay(data)

        assert entry_of(state).state == "pending"
        assert len(state.damaged) == 1
        line = state.damaged[0]
        assert (line.line_number, line.length, line.sha256) == (2, len(garbage), digest(garbage))
        assert line.reason.startswith("the line is not valid JSON")

    def test_every_bad_line_is_listed_with_its_own_number(self) -> None:
        data = b"x\n" + encode_event(ROWS[1]) + b"y\n\nz\n"

        state = LedgerState.replay(data)

        assert [line.line_number for line in state.damaged] == [1, 3, 5]

    @pytest.mark.parametrize(
        ("raw", "reason"),
        [
            (b'{"v":1,"kind":"zap","t":1}', "'zap' is not a ledger event kind"),
            (b'{"v":2,"kind":"note","t":1,"topic":"x"}', "the line has the format version 2"),
            (b'{"v":1,"kind":"settled","t":1,"tool_use_id":"a"}', "a settled event needs usd"),
            (b"[1]", "the line must hold an object"),
            (b"\xff\xfe\xfd", "the line is not valid JSON"),
        ],
    )
    def test_a_line_that_is_valid_json_but_no_row_is_damage_with_the_reason(
        self, raw: bytes, reason: str
    ) -> None:
        state = LedgerState.replay(raw + b"\n")

        assert reason in state.damaged[0].reason

    def test_the_reason_of_a_bad_line_is_cut_short_however_much_data_it_quotes(self) -> None:
        field = "f" * 1000
        head = b'{"v":1,"kind":"failed","t":1,"tool_use_id":"a","phase":"call"'
        raw = head + f',"error":{{"kind":"server","{field}":1}}}}'.encode()

        state = LedgerState.replay(raw + b"\n")

        assert state.damaged[0].reason.startswith("error has unexpected fields: fff")
        assert len(state.damaged[0].reason) == 240

    def test_a_bad_last_line_that_has_its_newline_is_damage_not_a_torn_tail(self) -> None:
        state = LedgerState.replay(encode_event(ROWS[1]) + b"garbage\n")

        assert (len(state.damaged), state.torn_tail) == (1, None)

    def test_damage_is_logged_as_a_warning_each_time_the_ledger_is_read(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.ledger_state")

        LedgerState.replay(b"bad\n")

        assert [record.getMessage() for record in caplog.records] == [
            "the ledger has 1 damaged line(s) and no cut-off row"
        ]

    def test_a_clean_ledger_logs_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.ledger_state")

        LedgerState.replay(encoded(*ROWS))

        assert caplog.records == []


class TestTornTail:
    def test_a_cut_off_last_row_is_kept_aside_and_every_row_before_it_counts(self) -> None:
        last = encode_event(event("completed", 150.0))
        data = encoded(ROWS[1]) + last[: len(last) // 2]

        state = LedgerState.replay(data)

        assert entry_of(state).state == "reserved"
        assert state.damaged == []
        tail = state.torn_tail
        assert tail is not None
        assert (tail.line_number, tail.length) == (2, len(last) // 2)
        assert tail.sha256 == digest(last[: len(last) // 2])

    def test_a_file_that_is_only_a_cut_off_row_is_an_empty_ledger_with_a_torn_tail(self) -> None:
        state = LedgerState.replay(b'{"v":1,"ki')

        assert (dict(state.entries), state.event_count) == ({}, 0)
        assert state.torn_tail is not None
        assert state.torn_tail.line_number == 1

    def test_a_torn_tail_is_logged_as_a_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.ledger_state")

        LedgerState.replay(b'{"v":1')

        assert [record.getMessage() for record in caplog.records] == [
            "the ledger has 0 damaged line(s) and a cut-off row"
        ]

    def test_closing_the_tail_turns_it_into_a_bad_line_of_the_file(self) -> None:
        state = LedgerState.replay(encoded(ROWS[1]) + b'{"v":1,"ki')
        tail = state.torn_tail

        closed = state.close_torn_tail()

        assert closed == tail
        assert (state.torn_tail, state.damaged) == (None, [tail])

    def test_closing_a_tail_that_is_not_there_does_nothing(self) -> None:
        state = LedgerState.replay(encoded(ROWS[1]))

        assert state.close_torn_tail() is None
        assert state.damaged == []


class TestAcknowledgedTornTail:
    FRAGMENT = b'{"v":1,"kind":"reserved","t":5'

    def acknowledged(self, sha256: str, *, topic: str = "torn_tail") -> bytes:
        note = event("note", 200.0, topic=topic, sha256=sha256, bytes=len(self.FRAGMENT))
        return encode_event(ROWS[1]) + self.FRAGMENT + b"\n" + encode_event(note)

    def test_a_note_with_the_hash_of_a_bad_line_clears_it_from_the_damage(self) -> None:
        state = LedgerState.replay(self.acknowledged(digest(self.FRAGMENT)))

        assert state.damaged == []
        assert [line.sha256 for line in state.torn_closed] == [digest(self.FRAGMENT)]

    def test_a_note_with_another_hash_leaves_the_bad_line_as_damage(self) -> None:
        state = LedgerState.replay(self.acknowledged(digest(b"something else")))

        assert len(state.damaged) == 1
        assert state.torn_closed == []

    def test_a_note_about_another_topic_clears_nothing(self) -> None:
        state = LedgerState.replay(self.acknowledged(digest(self.FRAGMENT), topic="other"))

        assert len(state.damaged) == 1

    def test_a_torn_tail_note_without_a_hash_clears_nothing(self) -> None:
        note = event("note", 200.0, topic="torn_tail")

        state = LedgerState.replay(
            encode_event(ROWS[1]) + self.FRAGMENT + b"\n" + encode_event(note)
        )

        assert len(state.damaged) == 1

    def test_one_note_clears_one_bad_line_even_when_two_are_identical(self) -> None:
        data = self.acknowledged(digest(self.FRAGMENT))
        data = data.replace(encode_event(ROWS[1]), encode_event(ROWS[1]) + self.FRAGMENT + b"\n", 1)

        state = LedgerState.replay(data)

        assert [line.line_number for line in state.damaged] == [2]
        assert [line.line_number for line in state.torn_closed] == [3]

    def test_a_note_for_a_fragment_that_is_not_in_the_file_is_harmless(self) -> None:
        note = event("note", 200.0, topic="torn_tail", sha256=digest(b"gone"))

        state = LedgerState.replay(encode_event(note))

        assert (state.damaged, state.torn_closed, state.anomalies) == ([], [], [])


class TestAnomalies:
    def test_rows_about_unknown_calls_are_noted_up_to_a_limit(self) -> None:
        rows = [event("completed", float(n), tool_use_id=f"toolu_{n}") for n in range(60)]

        state = state_of(*rows)

        assert len(state.anomalies) == 50
        assert state.anomalies[0] == "a completed row names the unknown call toolu_0"

    def test_an_anomaly_is_logged_as_a_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.ledger_state")

        state_of(event("completed", 1.0, tool_use_id="toolu_9"))

        assert [record.getMessage() for record in caplog.records] == [
            "ledger anomaly: a completed row names the unknown call toolu_9"
        ]


class TestLookups:
    def test_an_unknown_call_or_request_is_none(self) -> None:
        state = state_of(reserved())

        assert state.entry("toolu_9") is None
        assert state.entry_for_request("req-9") is None

    def test_the_entries_view_is_read_only_and_lists_calls_in_reservation_order(self) -> None:
        state = state_of(reserved("toolu_2", 100.0), reserved("toolu_1", 101.0))

        assert list(state.entries) == ["toolu_2", "toolu_1"]
        with pytest.raises(TypeError):
            state.entries["toolu_3"] = entry_of(state)  # type: ignore[index]


class TestBreaker:
    @staticmethod
    def fails(kind: str, n: int = 0, phase: str = "call", row: str = "failed") -> Event:
        return event(row, 200.0 + n, tool_use_id=f"toolu_{n}", phase=phase, error={"kind": kind})

    def run(self, kinds: list[str], phase: str = "call") -> LedgerState:
        rows = [reserved(f"toolu_{n}", 100.0 + n) for n in range(len(kinds))]
        rows += [self.fails(kind, n, phase) for n, kind in enumerate(kinds)]
        return state_of(*rows)

    @pytest.mark.parametrize("kind", ["auth", "lock", "unclassified"])
    def test_three_failures_of_a_strike_kind_in_a_row_trip_it(self, kind: str) -> None:
        state = self.run([kind] * 3)

        assert (state.breaker_streak, state.breaker_tripped) == (3, True)

    def test_a_mix_of_the_three_strike_kinds_trips_it_too(self) -> None:
        assert self.run(["auth", "lock", "unclassified"]).breaker_tripped

    def test_two_are_not_enough(self) -> None:
        state = self.run(["auth", "auth"])

        assert (state.breaker_streak, state.breaker_tripped) == (2, False)

    def test_a_longer_run_stays_tripped(self) -> None:
        assert self.run(["lock"] * 5).breaker_streak == 5

    @pytest.mark.parametrize("phase", ["call", "result"])
    def test_a_failure_counts_wherever_it_was_seen(self, phase: str) -> None:
        assert self.run(["auth"] * 3, phase).breaker_tripped

    @pytest.mark.parametrize("kind", ["validation", "server", "timeout", "no_media_generated"])
    def test_a_failure_of_another_kind_breaks_the_run(self, kind: str) -> None:
        assert self.run(["auth", "auth", kind, "auth"]).breaker_streak == 1

    @pytest.mark.parametrize("kind", ["content_policy", "model_moderated"])
    @pytest.mark.parametrize("row", ["refused", "failed"])
    def test_a_refusal_neither_counts_nor_keeps_the_run_going(self, kind: str, row: str) -> None:
        rows = [reserved(f"toolu_{n}", 100.0 + n) for n in range(4)]
        rows += [
            self.fails("auth", 0),
            self.fails("auth", 1),
            self.fails(kind, 2, row=row),
            self.fails("auth", 3),
        ]

        assert state_of(*rows).breaker_streak == 1

    @pytest.mark.parametrize("success", ["pending", "completed"])
    def test_an_answer_that_worked_breaks_the_run(self, success: str) -> None:
        rows = [reserved(), self.fails("auth", 0), self.fails("auth", 1), event(success, 300.0)]

        assert state_of(*rows).breaker_streak == 0

    @pytest.mark.parametrize(
        ("kind", "fields"),
        [
            ("status", {}),
            ("denied", {}),
            ("note", {}),
            ("fetched", {}),
            ("verified", {}),
            ("settled", {}),
            ("budget", {"total_usd": 5}),
        ],
    )
    def test_rows_that_are_no_outcome_of_a_call_leave_the_run_alone(
        self, kind: str, fields: dict[str, object]
    ) -> None:
        rows = [
            reserved(),
            self.fails("auth", 0),
            self.fails("auth", 1),
            event(kind, 300.0, **fields),
        ]

        assert state_of(*rows).breaker_streak == 2

    def test_a_reset_row_clears_the_trip_and_the_run_starts_again(self) -> None:
        rows = [reserved(), *[self.fails("auth", n) for n in range(3)], event("breaker", 300.0)]
        tripped = state_of(*rows[:-1])
        cleared = state_of(*rows)

        assert (tripped.breaker_tripped, cleared.breaker_tripped, cleared.breaker_streak) == (
            True,
            False,
            0,
        )

    def test_after_a_reset_it_takes_three_new_failures_to_trip_it_again(self) -> None:
        rows = [reserved(), *[self.fails("auth", n) for n in range(3)], event("breaker", 300.0)]
        more = [self.fails("lock", 10), self.fails("lock", 11)]

        assert not state_of(*rows, *more).breaker_tripped
        assert state_of(*rows, *more, self.fails("lock", 12)).breaker_tripped

    def test_a_failure_for_a_call_that_already_has_a_result_still_counts(self) -> None:
        rows = [reserved(), event("completed", 101.0)]
        rows += [self.fails("unclassified", n, "result") for n in range(3)]
        state = state_of(*rows)

        assert entry_of(state).state == "completed"
        assert state.breaker_tripped


class TestOldestUnmatched:
    def test_it_is_the_oldest_reservation_of_the_endpoint_with_no_request_id(self) -> None:
        state = state_of(reserved("toolu_1", 100.0), reserved("toolu_2", 110.0))

        found = state.oldest_unmatched(ENDPOINT)

        assert found is not None
        assert found.tool_use_id == "toolu_1"

    def test_a_call_that_got_its_request_id_is_matched_already(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            reserved("toolu_2", 110.0),
            event("pending", 111.0, tool_use_id="toolu_1", request_id="req-1"),
        )

        found = state.oldest_unmatched(ENDPOINT)

        assert found is not None
        assert found.tool_use_id == "toolu_2"

    def test_an_orphan_without_a_request_id_can_be_adopted_too(self) -> None:
        state = state_of(reserved(), event("orphaned", 300.0))

        found = state.oldest_unmatched(ENDPOINT)

        assert found is not None
        assert found.state == "orphaned"

    @pytest.mark.parametrize("rows", [["pending"], ["completed"], ["cancelled"], ["released"]])
    def test_a_call_that_moved_on_without_an_id_is_not_offered(self, rows: list[str]) -> None:
        state = state_of(reserved(), *[event(kind, 101.0) for kind in rows])

        assert state.oldest_unmatched(ENDPOINT) is None

    def test_other_endpoints_are_never_matched(self) -> None:
        assert state_of(reserved()).oldest_unmatched("fal-ai/other") is None

    def test_a_call_whose_request_id_a_status_row_gave_is_matched_already(self) -> None:
        state = state_of(reserved(), event("status", 101.0, status="in_queue", request_id="req-1"))

        assert state.oldest_unmatched(ENDPOINT) is None

    def test_an_empty_ledger_has_nothing_to_match(self) -> None:
        assert LedgerState().oldest_unmatched(ENDPOINT) is None


def adopted(tool_use_id: str, step_id: str, t: float) -> Event:
    """The row `plan adopt` writes, cut to the fields the state reads."""
    fields = {"plan_id": "demo", "step_id": step_id, "input_sha256": "a" * 64}
    origin = {"from_plan_id": "demo", "from_file_sha256": "b" * 64, "from_file": "plan.json"}
    return event("adopted", t, tool_use_id=tool_use_id, reason="same take", **fields, **origin)


class TestLoneAdoption:
    def test_a_call_adopted_without_an_old_plan_file_stands_as_a_lone_call(self) -> None:
        row = event(
            "adopted", 110.0, tool_use_id="toolu_1", reason="voiced by hand", plan_id="demo",
            step_id="line_1", input_sha256="a" * 64,
        )  # fmt: skip

        state = state_of(reserved("toolu_1", 100.0), row)

        [adoption] = state.adoptions_of("demo", "line_1")
        assert (adoption.lone, adoption.origin) == (True, "a lone call")
        assert adoption.from_plan_id is None
        assert not state.anomalies

    def test_a_row_naming_only_part_of_an_old_plan_file_is_an_anomaly(self) -> None:
        row = event(
            "adopted", 110.0, tool_use_id="toolu_1", reason="same take", plan_id="demo",
            step_id="line_1", input_sha256="a" * 64, from_file="plan.json", from_plan_id="old",
        )  # fmt: skip

        state = state_of(reserved("toolu_1", 100.0), row)

        assert state.adoptions_of("demo", "line_1") == ()
        assert any("in full, or none of it" in each for each in state.anomalies)


class TestSeveralLedgersReadAsOne:
    def test_the_calls_of_every_ledger_come_in_the_order_they_began(self) -> None:
        own = state_of(reserved("toolu_b", 200.0))
        other = state_of(reserved("toolu_a", 100.0), reserved("toolu_c", 300.0))

        assert list(LedgerState.merged([own, other]).entries) == ["toolu_a", "toolu_b", "toolu_c"]

    def test_calls_that_began_at_one_moment_keep_the_order_of_the_ledgers(self) -> None:
        own, other = state_of(reserved("toolu_own", 100.0)), state_of(reserved("toolu_x", 100.0))

        assert list(LedgerState.merged([own, other]).entries) == ["toolu_own", "toolu_x"]

    def test_a_call_of_another_ledger_is_found_by_its_request_id(self) -> None:
        own = state_of(*ROWS)
        pending = event("pending", 201.0, tool_use_id="toolu_2", request_id="req-2")
        other = state_of(reserved("toolu_2", 200.0), pending)

        found = LedgerState.merged([own, other]).find("req-2")

        assert found == other.entry("toolu_2")

    def test_the_adoptions_of_every_ledger_are_kept_in_the_order_of_the_ledgers(self) -> None:
        own = state_of(reserved("toolu_1", 100.0), adopted("toolu_1", "shot", 110.0))
        other = state_of(reserved("toolu_2", 50.0), adopted("toolu_2", "shot", 60.0))

        held = LedgerState.merged([own, other]).adoptions_of("demo", "shot")

        assert [each.tool_use_id for each in held] == ["toolu_1", "toolu_2"]

    def test_the_budget_and_the_cut_off_row_are_those_of_the_first(self) -> None:
        last = encode_event(event("completed", 150.0))
        own = LedgerState.replay(encoded(*ROWS[:2]) + last[:10])
        other = state_of(event("budget", 20.0, total_usd=99), reserved("toolu_2", 200.0))

        merged = LedgerState.merged([own, other])

        assert (merged.budget, merged.torn_tail) == (own.budget, own.torn_tail)

    def test_the_damaged_lines_of_every_ledger_are_kept(self) -> None:
        own = LedgerState.replay(encoded(ROWS[1]) + b"not json\n")
        other = LedgerState.replay(b"garbage\n" + encoded(reserved("toolu_2", 200.0)))

        merged = LedgerState.merged([own, other])

        assert merged.damaged == [*own.damaged, *other.damaged]
        assert merged.event_count == own.event_count + other.event_count

    def test_the_last_row_is_the_latest_of_any_ledger(self) -> None:
        own, other = state_of(reserved("toolu_1", 100.0)), state_of(reserved("toolu_2", 300.0))

        assert LedgerState.merged([own, other]).last_event_at == 300.0

    def test_a_call_copied_whole_into_a_second_ledger_is_read_once(self) -> None:
        merged = LedgerState.merged([state_of(*ROWS), state_of(*ROWS)])

        assert list(merged.entries) == ["toolu_1"]
        by_input = merged.as_record()["by_input"]
        assert isinstance(by_input, list)
        assert [calls for *_, calls in by_input] == [["toolu_1"]]

    @pytest.mark.parametrize("own_first", [True, False], ids=["own copy partial", "other partial"])
    def test_a_call_copied_in_part_keeps_its_fuller_copy(
        self, own_first: bool, caplog: pytest.LogCaptureFixture
    ) -> None:
        # The copy holds the reserve row only, as when rows were carried over for the guard.
        partial, whole = state_of(ROWS[1]), state_of(*ROWS)
        states = [partial, whole] if own_first else [whole, partial]

        with caplog.at_level(logging.WARNING):
            merged = LedgerState.merged(states)

        assert merged.entry("toolu_1") == whole.entry("toolu_1")
        assert "toolu_1 is in two of the ledgers" in caplog.text

    @pytest.mark.parametrize("states", [[], ["ledger.jsonl"]], ids=["none", "not a state"])
    def test_nothing_but_ledger_states_is_merged(self, states: list[object]) -> None:
        with pytest.raises(ValueError, match="states must be one LedgerState or more"):
            LedgerState.merged(states)  # type: ignore[arg-type]

    def test_the_ledgers_merged_are_left_as_they_were(self) -> None:
        own, other = state_of(reserved("toolu_1", 100.0)), state_of(reserved("toolu_2", 50.0))

        LedgerState.merged([own, other])

        assert (list(own.entries), list(other.entries)) == (["toolu_1"], ["toolu_2"])
