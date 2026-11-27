"""The ledger as the hooks use it: lock, read, decide, append, and what a crash leaves behind."""

from __future__ import annotations

import hashlib
import logging
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fal_ledger_docs import ENDPOINT, SHA, FakeClock, encoded, event, reserved
from falkit.config import PLUGIN_ROOT, RESERVATION_TTL_SECONDS
from falkit.ledger import Ledger
from falkit.ledger_events import InvalidEventError, decode_event, encode_event
from falkit.ledger_file import LedgerFile, LedgerStorageError
from falkit.ledger_state import LedgerState

SRC = PLUGIN_ROOT / "src"


class RecordingLock:
    """A lock that only writes down when it was taken and let go."""

    def __init__(self) -> None:
        self.log: list[str] = []

    @contextmanager
    def hold(self) -> Iterator[None]:
        self.log.append("taken")
        try:
            yield
        finally:
            self.log.append("let go")


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def lock() -> RecordingLock:
    return RecordingLock()


@pytest.fixture
def ledger(fal_home: Path, clock: FakeClock, lock: RecordingLock) -> Ledger:
    return Ledger(fal_home, clock=clock, lock=lock)


def day_changes_at_1000(moment: float) -> str:
    """A calendar whose day turns over at second 1000, so two rows can fall on two days."""
    return "2026-10-24" if moment >= 1000 else "2026-10-23"


def lines_of(ledger: Ledger) -> list[bytes]:
    return ledger.path.read_bytes().splitlines()


def logged_by_ledger(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Messages of the facade itself; the replay logs its own warnings under another name."""
    return [r.getMessage() for r in caplog.records if r.name == "falkit.ledger"]


class TestLockedSession:
    def test_the_state_is_what_the_file_holds_when_the_lock_is_taken(self, ledger: Ledger) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 5.0)))

        with ledger.locked() as session:
            assert list(session.state.entries) == ["toolu_1"]

    def test_a_ledger_that_does_not_exist_yet_is_empty(self, ledger: Ledger) -> None:
        with ledger.locked() as session:
            assert dict(session.state.entries) == {}

        assert not ledger.path.exists()

    def test_the_lock_is_held_for_the_whole_block_and_let_go_after_it(
        self, ledger: Ledger, lock: RecordingLock
    ) -> None:
        with ledger.locked() as session:
            session.append("note", topic="inside")
            seen_inside = list(lock.log)

        assert seen_inside == ["taken"]
        assert lock.log == ["taken", "let go"]

    def test_the_lock_is_let_go_when_the_block_raises(
        self, ledger: Ledger, lock: RecordingLock
    ) -> None:
        with pytest.raises(RuntimeError, match="boom"), ledger.locked():
            raise RuntimeError("boom")

        assert lock.log == ["taken", "let go"]

    def test_the_default_lock_is_a_real_file_lock_in_the_home_of_the_ledger(
        self, fal_home: Path
    ) -> None:
        with Ledger(fal_home).locked() as session:
            session.append("note", topic="x")

        assert sorted(p.name for p in fal_home.iterdir()) == ["ledger.jsonl", "ledger.lock"]

    def test_the_ledger_of_the_default_home_lives_where_the_variable_points(
        self, fal_home: Path
    ) -> None:
        assert Ledger.at_default_home().path == fal_home / "ledger.jsonl"


class TestAppend:
    def test_a_row_is_stamped_with_the_time_of_the_clock_and_written_whole(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        clock.now = 1_234_567.891

        with ledger.locked() as session:
            row = session.append("note", topic="seen", text="hello")

        assert (row.kind, row.t) == ("note", 1_234_567.891)
        assert decode_event(lines_of(ledger)[0]) == row

    def test_the_state_follows_the_rows_that_were_appended(self, ledger: Ledger) -> None:
        with ledger.locked() as session:
            session.append(
                "reserved",
                tool_use_id="toolu_1",
                tool="submit_job",
                endpoint=ENDPOINT,
                input_sha256=SHA,
                usd_reserved=1.5,
            )
            session.append("pending", tool_use_id="toolu_1", request_id="req-1")

            entry = session.state.entry_for_request("req-1")

        assert entry is not None
        assert (entry.state, entry.usd_reserved) == ("pending", 1.5)

    def test_what_a_session_appended_is_what_the_next_one_reads(self, ledger: Ledger) -> None:
        with ledger.locked() as first:
            first.append("note", topic="a")
            first.append("note", topic="b")
        with ledger.locked() as second:
            count = second.state.event_count

        assert count == 2

    def test_the_state_kept_up_by_appends_equals_a_fresh_replay_of_the_file(
        self, ledger: Ledger
    ) -> None:
        with ledger.locked() as session:
            session.append("budget", total_usd=40, daily_usd=10)
            session.append(
                "reserved",
                tool_use_id="toolu_1",
                tool="submit_job",
                endpoint=ENDPOINT,
                input_sha256=SHA,
                usd_reserved=1.5,
            )
            session.append("pending", tool_use_id="toolu_1", request_id="req-1")
            session.append("completed", tool_use_id="toolu_1")
            live = session.state

        fresh = LedgerState.replay(ledger.path.read_bytes())

        assert dict(live.entries) == dict(fresh.entries)
        assert live.budget == fresh.budget
        assert (live.event_count, live.last_event_at) == (fresh.event_count, fresh.last_event_at)

    def test_a_row_that_fails_the_check_is_not_written_and_the_state_is_unchanged(
        self, ledger: Ledger
    ) -> None:
        with ledger.locked() as session:
            with pytest.raises(InvalidEventError, match="a settled event needs usd"):
                session.append("settled", tool_use_id="toolu_1")
            count = session.state.event_count

        assert (count, ledger.path.exists()) == (0, False)

    def test_a_write_that_fails_leaves_the_state_as_the_file_is(
        self, ledger: Ledger, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(self: LedgerFile, data: bytes) -> None:
            raise LedgerStorageError("the disk is full")

        monkeypatch.setattr(LedgerFile, "append", refuse)

        with ledger.locked() as session:
            with pytest.raises(LedgerStorageError, match="the disk is full"):
                session.append("note", topic="lost")
            count = session.state.event_count

        assert count == 0


class TestTornTail:
    FRAGMENT = encode_event(reserved("toolu_2", 150.0))[:40]

    def make_torn(self, ledger: Ledger) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 100.0)))
        ledger.path.write_bytes(ledger.path.read_bytes() + self.FRAGMENT)

    def test_a_cut_off_last_row_is_seen_but_hides_nothing_before_it(self, ledger: Ledger) -> None:
        self.make_torn(ledger)

        with ledger.locked() as session:
            assert list(session.state.entries) == ["toolu_1"]
            assert session.state.torn_tail is not None
            assert session.state.damaged == []

    def test_the_next_row_is_not_glued_to_the_fragment_and_a_note_says_what_was_closed(
        self, ledger: Ledger
    ) -> None:
        self.make_torn(ledger)

        with ledger.locked() as session:
            session.append("note", topic="after")

        lines = lines_of(ledger)
        assert lines[1] == self.FRAGMENT
        note = decode_event(lines[2])
        assert note.text("topic") == "torn_tail"
        assert note.text("text") == "a cut-off row was closed with a newline before the next row"
        assert note.text("sha256") == hashlib.sha256(self.FRAGMENT).hexdigest()
        assert note.fields["bytes"] == len(self.FRAGMENT)
        assert decode_event(lines[3]).text("topic") == "after"

    def test_after_the_fragment_is_closed_it_is_acknowledged_not_damage(
        self, ledger: Ledger
    ) -> None:
        self.make_torn(ledger)

        with ledger.locked() as session:
            session.append("note", topic="after")
            live = session.state
            live_view = (live.torn_tail, live.damaged, len(live.torn_closed))

        fresh = ledger.snapshot()
        assert live_view == (None, [], 1)
        assert (fresh.torn_tail, fresh.damaged, len(fresh.torn_closed)) == live_view
        assert fresh.event_count == 3

    def test_the_note_and_the_row_carry_the_same_moment(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        self.make_torn(ledger)
        clock.now = 777.0

        with ledger.locked() as session:
            session.append("note", topic="after")

        assert [decode_event(line).t for line in lines_of(ledger)[2:]] == [777.0, 777.0]

    def test_closing_a_fragment_is_logged_as_a_warning(
        self, ledger: Ledger, caplog: pytest.LogCaptureFixture
    ) -> None:
        self.make_torn(ledger)
        caplog.set_level(logging.WARNING, logger="falkit.ledger")

        with ledger.locked() as session:
            session.append("note", topic="after")

        assert logged_by_ledger(caplog) == [
            f"closing a cut-off row of {len(self.FRAGMENT)} bytes before the next row"
        ]

    def test_a_failed_write_leaves_the_fragment_open_for_the_next_try(
        self, ledger: Ledger, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.make_torn(ledger)
        original = LedgerFile.append

        def refuse(self: LedgerFile, data: bytes) -> None:
            raise LedgerStorageError("the disk is full")

        with ledger.locked() as session:
            monkeypatch.setattr(LedgerFile, "append", refuse)
            with pytest.raises(LedgerStorageError):
                session.append("note", topic="lost")
            monkeypatch.setattr(LedgerFile, "append", original)
            torn = session.state.torn_tail
            session.append("note", topic="retry")

        assert torn is not None
        assert ledger.snapshot().damaged == []

    def test_a_row_that_is_not_torn_but_only_lacks_its_newline_just_gets_one(
        self, ledger: Ledger
    ) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 100.0)))
        ledger.path.write_bytes(ledger.path.read_bytes()[:-1])

        with ledger.locked() as session:
            assert session.state.torn_tail is None
            session.append("note", topic="after")

        assert [decode_event(line).kind for line in lines_of(ledger)] == ["reserved", "note"]

    def test_damage_in_the_middle_is_not_healed_by_new_rows(self, ledger: Ledger) -> None:
        ledger.path.parent.mkdir(parents=True)
        ledger.path.write_bytes(encoded(reserved("toolu_1", 100.0)) + b"garbage\n")

        with ledger.locked() as session:
            session.append("note", topic="after")

        assert len(ledger.snapshot().damaged) == 1


class TestExpireReservations:
    def test_a_reservation_older_than_the_ttl_becomes_an_orphan_with_a_reason(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 1000.0)))
        clock.now = 1000.0 + RESERVATION_TTL_SECONDS + 1

        with ledger.locked() as session:
            expired = session.expire_reservations()
            entry = session.state.entries["toolu_1"]

        assert expired == ("toolu_1",)
        assert (entry.state, entry.reason) == ("orphaned", "no reply from the hooks within 180 s")

    def test_a_reservation_of_exactly_the_ttl_is_already_an_orphan(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 1000.0)))
        clock.now = 1000.0 + RESERVATION_TTL_SECONDS

        with ledger.locked() as session:
            assert session.expire_reservations() == ("toolu_1",)

    def test_a_reservation_a_moment_younger_than_the_ttl_is_left_alone(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 1000.0)))
        clock.now = 1000.0 + RESERVATION_TTL_SECONDS - 0.001

        with ledger.locked() as session:
            assert session.expire_reservations() == ()
            assert session.state.entries["toolu_1"].state == "reserved"

    def test_only_reservations_without_a_reply_expire(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        rows = [
            reserved("toolu_1", 1000.0),
            reserved("toolu_2", 1000.0),
            event("pending", 1001.0, tool_use_id="toolu_2"),
            reserved("toolu_3", 1000.0),
            event("completed", 1001.0, tool_use_id="toolu_3"),
        ]
        LedgerFile(ledger.path).append(encoded(*rows))
        clock.now = 5000.0

        with ledger.locked() as session:
            assert session.expire_reservations() == ("toolu_1",)

    def test_several_are_expired_in_the_order_they_were_reserved(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        LedgerFile(ledger.path).append(
            encoded(reserved("toolu_2", 1000.0), reserved("toolu_1", 1001.0))
        )
        clock.now = 5000.0

        with ledger.locked() as session:
            assert session.expire_reservations() == ("toolu_2", "toolu_1")

    def test_expiring_twice_does_nothing_the_second_time(
        self, ledger: Ledger, clock: FakeClock
    ) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 1000.0)))
        clock.now = 5000.0

        with ledger.locked() as session:
            session.expire_reservations()
            assert session.expire_reservations() == ()

        assert [decode_event(line).kind for line in lines_of(ledger)] == ["reserved", "orphaned"]

    def test_an_orphan_is_logged_as_a_warning(
        self, ledger: Ledger, clock: FakeClock, caplog: pytest.LogCaptureFixture
    ) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 1000.0)))
        clock.now = 5000.0
        caplog.set_level(logging.WARNING, logger="falkit.ledger")

        with ledger.locked() as session:
            session.expire_reservations()

        assert logged_by_ledger(caplog) == ["1 reservation(s) got no reply and now count as billed"]

    def test_nothing_is_logged_when_nothing_expires(
        self, ledger: Ledger, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.ledger")

        with ledger.locked() as session:
            session.expire_reservations()

        assert logged_by_ledger(caplog) == []


class TestSessionClockAndMoney:
    def test_now_and_today_follow_the_clock_and_the_calendar_given(self, fal_home: Path) -> None:
        clock = FakeClock(86_400.0 * 3)
        ledger = Ledger(fal_home, clock=clock, day_of=lambda t: f"day-{int(t // 86_400)}")

        with ledger.locked() as session:
            assert (session.now(), session.today()) == (259_200.0, "day-3")

    def test_the_spend_is_counted_with_the_calendar_of_the_ledger(self, fal_home: Path) -> None:
        clock = FakeClock(2000.0)
        ledger = Ledger(fal_home, clock=clock, day_of=day_changes_at_1000)
        LedgerFile(ledger.path).append(
            encoded(
                event("budget", 1.0, total_usd=50),
                reserved("toolu_1", 500.0, usd_reserved=2.0),
                reserved("toolu_2", 1500.0, usd_reserved=3.0),
            )
        )

        with ledger.locked() as session:
            spend = session.spend()

        assert (spend.window.usd, spend.today.usd) == (5.0, 3.0)

    def test_the_real_clock_is_the_default(self, fal_home: Path) -> None:
        before = time.time()

        with Ledger(fal_home).locked() as session:
            stamped = session.append("note", topic="x").t

        assert before - 1 <= stamped <= time.time() + 1


class TestSnapshot:
    def test_a_snapshot_is_read_under_the_lock(self, ledger: Ledger, lock: RecordingLock) -> None:
        LedgerFile(ledger.path).append(encoded(reserved("toolu_1", 100.0)))

        state = ledger.snapshot()

        assert lock.log == ["taken", "let go"]
        assert list(state.entries) == ["toolu_1"]


WORKER = """
import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from falkit.ledger import Ledger

ledger = Ledger(Path(sys.argv[2]))
for _ in range(int(sys.argv[3])):
    with ledger.locked() as session:
        seen = session.state.event_count
        time.sleep(0.002)
        session.append("note", topic="count", text=str(seen))
"""


class TestSeveralProcesses:
    PROCESSES = 3
    ROUNDS = 10

    def test_every_process_sees_all_rows_of_the_others_before_it_adds_its_own(
        self, fal_home: Path
    ) -> None:
        workers = [
            subprocess.Popen(
                [sys.executable, "-I", "-c", WORKER, str(SRC), str(fal_home), str(self.ROUNDS)],
                stderr=subprocess.PIPE,
            )
            for _ in range(self.PROCESSES)
        ]
        errors = [worker.communicate(timeout=60)[1] for worker in workers]

        total = self.PROCESSES * self.ROUNDS
        rows = [
            decode_event(line) for line in (fal_home / "ledger.jsonl").read_bytes().splitlines()
        ]
        assert [worker.returncode for worker in workers] == [0] * self.PROCESSES, errors
        assert [int(row.text("text")) for row in rows] == list(range(total))
