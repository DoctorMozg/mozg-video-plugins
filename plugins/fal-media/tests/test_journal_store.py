"""The journal file: private, append-only, written under a lock, read back with its damage named."""

from __future__ import annotations

import logging
import stat
from pathlib import Path

import pytest
from fal_journal_docs import CALL, CUT_OFF, GARBAGE, JournalRig, journal_text
from fal_ledger_cli_docs import RecordingLock
from fal_ledger_docs import ENDPOINT, BrokenLock, FakeClock
from falkit.config import JOURNAL_LOCK_NAME, JOURNAL_NAME
from falkit.journal_fields import JournalRowError
from falkit.journal_rows import Head
from falkit.journal_store import Journal, parse_journal
from falkit.ledger_file import FileLock, LedgerStorageError, LockTimeoutError


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class TestWhereItLives:
    def test_it_sits_beside_the_ledger_in_the_home_of_the_plugin(
        self, journal: Journal, fal_home: Path
    ) -> None:
        assert journal.path == fal_home / JOURNAL_NAME == fal_home / "journal.jsonl"

    def test_the_default_journal_follows_the_home_variable(self, fal_home: Path) -> None:
        assert Journal.at_default_home().path == fal_home / JOURNAL_NAME

    def test_one_journal_serves_every_film(self, journal_rig: JournalRig, journal: Journal) -> None:
        journal_rig.outcome("a", film="/films/harbour")
        journal_rig.outcome("b", film="/films/market")

        films = {row.head.film for row in journal.read().rows}

        assert films == {"/films/harbour", "/films/market"}

    def test_a_home_that_is_not_a_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match="home must be a Path"):
            Journal("/tmp/x")  # type: ignore[arg-type]


@pytest.mark.usefixtures("open_umask")
class TestPrivacy:
    def test_the_file_is_made_readable_by_the_user_alone(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent()

        assert mode_of(journal.path) == 0o600

    def test_the_folder_and_the_lock_are_private_too(
        self, journal_rig: JournalRig, fal_home: Path
    ) -> None:
        journal_rig.sent()

        assert mode_of(fal_home) == 0o700
        assert mode_of(fal_home / JOURNAL_LOCK_NAME) == 0o600

    def test_later_rows_leave_the_mode_as_it_was(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome()

        assert mode_of(journal.path) == 0o600


class TestAppendingRows:
    def test_a_row_is_one_line_at_the_end_of_the_file(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent()

        text = journal_text(journal)
        assert text.count("\n") == 1
        assert text.endswith("\n")

    def test_the_time_of_a_row_is_the_time_of_the_clock(
        self, journal: Journal, clock: FakeClock
    ) -> None:
        clock.now = 1234.5

        row = journal.add("outcome", Head(CALL, ENDPOINT), {"result": "failed"})

        assert row.t == 1234.5
        assert journal.read().rows == (row,)

    def test_rows_stay_in_the_order_they_were_added(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent("a")
        journal_rig.outcome("a")
        journal_rig.verdict("a")

        assert [row.kind for row in journal.read().rows] == ["sent", "outcome", "verdict"]

    def test_no_earlier_byte_is_ever_changed_by_a_later_row(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome()
        before = journal.path.read_bytes()

        journal_rig.verdict(by="user", verdict="redo", reason="the camera pulls back")
        journal_rig.verdict(by="agent", verdict="pass")

        after = journal.path.read_bytes()
        assert after.startswith(before)
        assert len(after) > len(before)

    def test_a_verdict_does_not_replace_the_verdict_it_follows(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.verdict(verdict="redo", by="agent", reason="soft focus")
        journal_rig.verdict(verdict="pass", by="user")

        verdicts = [row.text("verdict") for row in journal.read().rows]

        assert verdicts == ["redo", "pass"]

    def test_a_row_that_breaks_the_format_writes_nothing_and_makes_no_file(
        self, journal: Journal
    ) -> None:
        with pytest.raises(JournalRowError, match="result must be one of"):
            journal.add("outcome", Head(CALL, ENDPOINT), {"result": "splendid"})

        assert not journal.path.exists()

    def test_a_row_too_big_to_read_back_writes_nothing(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent()
        before = journal.path.read_bytes()

        with pytest.raises(JournalRowError, match="over the limit"):
            journal_rig.sent("big", prompt="x" * 300_000)

        assert journal.path.read_bytes() == before

    def test_a_row_is_written_under_the_lock_and_the_lock_is_given_back(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        lock = RecordingLock()
        locked = Journal(fal_home, clock=clock, lock=lock)

        locked.add("outcome", Head(CALL, ENDPOINT), {"result": "failed"})

        assert lock.diary == ["taken", "given back"]

    def test_a_lock_that_stays_taken_stops_the_row_and_leaves_the_file_alone(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        blocked = Journal(fal_home, clock=clock, lock=BrokenLock())

        with pytest.raises(LockTimeoutError):
            blocked.add("outcome", Head(CALL, ENDPOINT), {"result": "failed"})

        assert not blocked.path.exists()

    def test_a_journal_that_waits_a_short_time_gives_up_after_it(
        self, fal_home: Path, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        hurried = Journal.with_wait(fal_home, 0.05)
        taken = FileLock(fal_home / JOURNAL_LOCK_NAME, what="journal").hold()
        with taken, pytest.raises(LockTimeoutError, match=r"held by another process for 0\.05 s"):
            hurried.add("outcome", Head(CALL, ENDPOINT), {"result": "failed"})

        assert len(hurried.read().rows) == 1

    def test_a_row_after_a_cut_off_one_does_not_join_it(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent("a")
        with journal.path.open("ab") as handle:
            handle.write(CUT_OFF)

        journal_rig.outcome("a")

        found = journal.read()
        assert [row.kind for row in found.rows] == ["sent", "outcome"]
        assert len(found.damaged) == 1
        assert found.torn_tail is None


class TestReadingTheFile:
    def test_a_journal_that_was_never_written_is_empty_and_makes_no_file(
        self, journal: Journal
    ) -> None:
        found = journal.read()

        assert (found.rows, found.damaged, found.torn_tail, found.intact) == ((), (), None, True)
        assert not journal.path.exists()

    def test_an_empty_file_is_an_empty_journal(self, journal: Journal) -> None:
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.write_bytes(b"")

        assert journal.read().rows == ()

    def test_reading_takes_no_lock(self, fal_home: Path, journal_rig: JournalRig) -> None:
        journal_rig.sent()
        reader = Journal(fal_home, lock=BrokenLock())

        assert len(reader.read().rows) == 1

    def test_a_damaged_line_is_skipped_and_the_rows_around_it_are_kept(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent("a")
        with journal.path.open("ab") as handle:
            handle.write(GARBAGE)
        journal_rig.outcome("a")

        found = journal.read()

        assert [row.kind for row in found.rows] == ["sent", "outcome"]
        assert len(found.damaged) == 1
        assert found.damaged[0].startswith("line 2: the line is not valid JSON")
        assert found.intact is False

    def test_each_damaged_line_is_named_with_its_number(self) -> None:
        data = GARBAGE + b"\n" + GARBAGE + b'{"v":9}\n'

        found = parse_journal(data)

        assert [note.split(":")[0] for note in found.damaged] == ["line 1", "line 3", "line 4"]

    def test_a_cut_off_last_row_is_reported_apart_from_the_damaged_lines(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent("a")
        with journal.path.open("ab") as handle:
            handle.write(CUT_OFF)

        found = journal.read()

        assert len(found.rows) == 1
        assert found.damaged == ()
        assert found.torn_tail is not None
        assert found.torn_tail.startswith("line 2:")
        assert found.intact is False

    def test_blank_lines_are_not_damage(self, journal_rig: JournalRig, journal: Journal) -> None:
        journal_rig.sent("a")
        with journal.path.open("ab") as handle:
            handle.write(b"\n   \n")

        assert journal.read().intact is True

    def test_a_row_with_a_wrong_field_is_damaged_and_the_rest_still_reads(
        self, journal_rig: JournalRig, journal: Journal
    ) -> None:
        journal_rig.sent("a")
        with journal.path.open("ab") as handle:
            handle.write(
                b'{"v":1,"kind":"outcome","t":2,"call":"a","endpoint":"e","result":"splendid"}\n'
            )

        found = journal.read()

        assert len(found.rows) == 1
        assert "result must be one of" in found.damaged[0]

    def test_bytes_that_are_not_text_are_damage_and_not_a_crash(self, journal: Journal) -> None:
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.write_bytes(b"\xff\xfe\x00\n")

        assert len(journal.read().damaged) == 1

    def test_a_long_reason_for_damage_is_cut_to_a_line(self, journal: Journal) -> None:
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.write_bytes(
            b'{"v":1,"kind":"outcome","t":2,"call":"a","endpoint":"e","result":"failed","'
            + b"x" * 2000
            + b'":1}\n'
        )

        [note] = journal.read().damaged

        assert len(note) <= 250
        assert note.endswith("...")

    def test_reading_a_damaged_file_leaves_a_warning_in_the_log(
        self, journal: Journal, caplog: pytest.LogCaptureFixture
    ) -> None:
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.write_bytes(GARBAGE + CUT_OFF)

        with caplog.at_level(logging.WARNING, logger="falkit.journal_store"):
            journal.read()

        assert "1 damaged line(s) and a cut-off row" in caplog.text

    def test_a_file_that_cannot_be_read_is_an_error_that_names_the_journal(
        self, journal: Journal
    ) -> None:
        journal.path.mkdir(parents=True)

        with pytest.raises(LedgerStorageError, match="cannot read the journal"):
            journal.read()

    def test_only_bytes_can_be_parsed(self) -> None:
        with pytest.raises(ValueError, match="data must be bytes"):
            parse_journal("text")  # type: ignore[arg-type]
