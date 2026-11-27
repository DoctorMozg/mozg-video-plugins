"""A note a person wrote by hand counts when the ledger is replayed; no other note does."""

from __future__ import annotations

import pytest
from fal_ledger_docs import OTHER_SHA, encoded, entry_of, event, failed_call, reserved, state_of
from falkit.ledger_events import Event
from falkit.ledger_state import HAND_NOTE_TOPIC, LedgerState

URLS = [{"path": "dashboard[0]", "url": "https://v3.fal.media/files/out.mp4"}]


def hand_note(entry: object = "toolu_1", t: float = 500.0, **fields: object) -> Event:
    """The note row `falkit note` writes, with the fields given."""
    return event("note", t, topic=HAND_NOTE_TOPIC, entry=entry, **fields)


def reserved_then(*rows: Event) -> LedgerState:
    return state_of(reserved("toolu_1", 100.0), *rows)


class TestARequestIdWrittenByHand:
    def test_it_moves_a_reservation_that_never_got_an_id_to_pending(self) -> None:
        state = reserved_then(hand_note(request_id="req-7"))

        entry = entry_of(state)
        assert (entry.state, entry.request_id) == ("pending", "req-7")
        assert state.entry_for_request("req-7") == entry

    def test_it_moves_an_orphan_to_pending(self) -> None:
        state = reserved_then(event("orphaned", 200.0), hand_note(request_id="req-7"))

        assert entry_of(state).state == "pending"

    @pytest.mark.parametrize(
        "rows",
        [
            [event("completed", 200.0)],
            [event("failed", 200.0, phase="result", error={"kind": "timeout"})],
            [event("cancelled", 200.0)],
        ],
        ids=["completed", "failed", "cancelled"],
    )
    def test_it_adds_the_id_to_a_call_that_is_further_on_and_leaves_its_state(
        self, rows: list[Event]
    ) -> None:
        before = reserved_then(*rows)

        after = reserved_then(*rows, hand_note(request_id="req-7"))

        assert (entry_of(after).request_id, entry_of(after).state) == (
            "req-7",
            entry_of(before).state,
        )

    def test_the_same_id_again_changes_nothing_and_is_no_anomaly(self) -> None:
        state = reserved_then(
            event("pending", 200.0, request_id="req-7"), hand_note(request_id="req-7")
        )

        assert (entry_of(state).request_id, state.anomalies) == ("req-7", [])

    def test_another_id_does_not_replace_the_first_and_is_an_anomaly(self) -> None:
        state = reserved_then(
            event("pending", 200.0, request_id="req-7"), hand_note(request_id="req-8")
        )

        assert entry_of(state).request_id == "req-7"
        assert state.anomalies == ["request_id of toolu_1 is req-7, a row says req-8"]

    def test_an_id_that_belongs_to_another_call_is_an_anomaly(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            event("pending", 101.0, tool_use_id="toolu_1", request_id="req-7"),
            reserved("toolu_2", 102.0, input_sha256=OTHER_SHA),
            hand_note("toolu_2", request_id="req-7"),
        )

        assert state.entry_for_request("req-7") == entry_of(state, "toolu_1")
        assert state.anomalies == ["request req-7 belongs to toolu_1 and toolu_2"]

    def test_it_leaves_the_count_of_failures_in_a_row_alone(self) -> None:
        state = state_of(
            *failed_call("toolu_a", 10.0),
            *failed_call("toolu_b", 20.0),
            reserved("toolu_1", 100.0),
            hand_note(request_id="req-7"),
        )

        assert state.breaker_streak == 2

    def test_a_pending_row_of_a_hook_does_reset_that_count(self) -> None:
        state = state_of(
            *failed_call("toolu_a", 10.0),
            *failed_call("toolu_b", 20.0),
            reserved("toolu_1", 100.0),
            event("pending", 101.0, request_id="req-7"),
        )

        assert state.breaker_streak == 0


class TestOutputAddressesWrittenByHand:
    @pytest.mark.parametrize(
        "rows",
        [
            [],
            [event("orphaned", 200.0)],
            [event("pending", 200.0, request_id="req-7")],
            [event("failed", 200.0, phase="result", error={"kind": "timeout"})],
            [event("refused", 200.0)],
            [event("cancelled", 200.0)],
            [event("released", 200.0)],
        ],
        ids=["reserved", "orphaned", "pending", "failed", "refused", "cancelled", "released"],
    )
    def test_they_make_a_call_that_had_no_result_a_completed_one(self, rows: list[Event]) -> None:
        state = reserved_then(*rows, hand_note(urls=URLS))

        entry = entry_of(state)
        assert (entry.state, [(link.path, link.url) for link in entry.urls]) == (
            "completed",
            [("dashboard[0]", "https://v3.fal.media/files/out.mp4")],
        )

    def test_the_moment_of_the_note_is_the_end_of_the_call(self) -> None:
        assert entry_of(reserved_then(hand_note(t=777.0, urls=URLS))).ended_at == 777.0

    def test_addresses_the_call_already_had_stay_the_only_ones(self) -> None:
        first = [{"path": "video.url", "url": "https://v3.fal.media/files/first.mp4"}]
        state = reserved_then(event("completed", 200.0, urls=first), hand_note(urls=URLS))

        assert [link.url for link in entry_of(state).urls] == [first[0]["url"]]

    def test_a_call_that_is_already_fetched_keeps_its_state(self) -> None:
        state = reserved_then(
            event("completed", 200.0), event("fetched", 300.0, files=[]), hand_note(urls=URLS)
        )

        assert entry_of(state).state == "fetched"
        assert [link.url for link in entry_of(state).urls] == [URLS[0]["url"]]

    def test_an_id_and_addresses_in_one_note_both_count(self) -> None:
        state = reserved_then(hand_note(request_id="req-7", urls=URLS))

        entry = entry_of(state)
        assert (entry.state, entry.request_id, len(entry.urls)) == ("completed", "req-7", 1)


class TestNotesThatChangeNothing:
    @pytest.mark.parametrize(
        "fields",
        [
            {},
            {"text": "only a remark"},
        ],
        ids=["bare", "remark only"],
    )
    def test_a_hand_note_with_neither_id_nor_addresses_is_just_a_note(
        self, fields: dict[str, object]
    ) -> None:
        state = reserved_then(hand_note("toolu_1", 500.0, **fields))

        assert (entry_of(state).state, state.anomalies) == ("reserved", [])

    @pytest.mark.parametrize("topic", ["poll_error", "late_unreadable", "fetch_failed", "other"])
    def test_a_note_of_another_topic_never_acts_even_with_an_id_in_it(self, topic: str) -> None:
        state = reserved_then(
            event("note", 500.0, topic=topic, entry="toolu_1", request_id="req-7", urls=URLS)
        )

        entry = entry_of(state)
        assert (entry.state, entry.request_id, entry.urls, state.anomalies) == (
            "reserved",
            None,
            (),
            [],
        )

    @pytest.mark.parametrize(
        "entry",
        ["toolu_9", "", 5, ["toolu_1"], {"a": 1}, None],
        ids=["unknown", "empty", "number", "list", "object", "absent"],
    )
    def test_a_note_that_names_no_known_call_is_an_anomaly_and_nothing_more(
        self, entry: object
    ) -> None:
        state = reserved_then(hand_note(entry, request_id="req-7"))

        assert entry_of(state).state == "reserved"
        assert len(state.anomalies) == 1
        assert state.anomalies[0].startswith("a note by hand names the unknown call")

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("request_id", 5),
            ("request_id", ["req-7"]),
            ("request_id", ""),
            ("urls", "https://v3.fal.media/files/out.mp4"),
            ("urls", [{"path": "dashboard[0]"}]),
            ("urls", [{"url": "https://v3.fal.media/files/out.mp4"}]),
            ("urls", [5]),
        ],
    )
    def test_an_unreadable_field_is_an_anomaly_and_the_call_is_left_as_it_was(
        self, field: str, value: object
    ) -> None:
        state = reserved_then(hand_note("toolu_1", 500.0, **{field: value}))

        entry = entry_of(state)
        assert (entry.state, entry.request_id, entry.urls) == ("reserved", None, ())
        assert len(state.anomalies) == 1
        assert state.anomalies[0].startswith(
            f"a note by hand for toolu_1 has an unreadable {field}"
        )

    def test_a_readable_field_is_applied_when_the_other_is_not(self) -> None:
        state = reserved_then(hand_note(request_id="req-7", urls="not a list"))

        entry = entry_of(state)
        assert (entry.state, entry.request_id, entry.urls) == ("pending", "req-7", ())
        assert len(state.anomalies) == 1


class TestReplayOfTheFile:
    def test_replaying_the_file_gives_the_state_of_applying_the_rows(self) -> None:
        rows = [reserved("toolu_1", 100.0), hand_note(request_id="req-7", urls=URLS)]

        replayed = LedgerState.replay(encoded(*rows))

        assert dict(replayed.entries) == dict(state_of(*rows).entries)
        assert replayed.event_count == 2


class TestTheRowOnDisk:
    def test_the_topic_of_a_note_by_hand_is_the_one_ledgers_already_hold(self) -> None:
        assert HAND_NOTE_TOPIC == "recorded_by_hand"
