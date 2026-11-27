"""The crash archive: finding the newest entry and saying what it holds."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from crash_factory import PROGRAM, crash_at, ctime, entry, epoch, hours
from dvrkit.crashes import (
    FAULT_SIGNALS,
    CrashRecord,
    default_crash_archive,
    parse_newest,
    read_newest,
)


class TestParse:
    def test_one_entry_gives_its_time_uptime_program_and_signal(self) -> None:
        record = parse_newest(entry())

        assert record == CrashRecord(
            when=epoch(2026, 10, 18, 0, 35, 2), uptime=363.0, program=PROGRAM, signal_number=6
        )

    def test_the_last_entry_is_the_newest(self) -> None:
        text = entry("Sat Oct 17 15:46:48 2026", "12:11:25", number=6) + entry(
            "Sat Oct 17 23:39:11 2026", "06:07:18", number=11
        )

        record = parse_newest(text)

        assert record is not None
        assert (record.when, record.uptime, record.signal_number) == (
            epoch(2026, 10, 17, 23, 39, 11),
            6 * 3600 + 7 * 60 + 18,
            11,
        )

    def test_nothing_in_the_text_is_no_record_and_no_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.crashes"):
            assert parse_newest("") is None
            assert parse_newest("  \n\n") is None

        assert caplog.text == ""

    def test_text_with_no_entry_in_it_is_no_record(self) -> None:
        assert parse_newest("some other file\nwith no entries\n") is None

    def test_a_day_below_ten_is_padded_with_a_space(self) -> None:
        record = parse_newest(entry("Thu Oct  1 09:05:00 2026"))

        assert record is not None
        assert record.when == epoch(2026, 10, 1, 9, 5, 0)

    @pytest.mark.parametrize(
        ("month", "number"),
        [
            ("Jan", 1),
            ("Feb", 2),
            ("Mar", 3),
            ("Apr", 4),
            ("May", 5),
            ("Jun", 6),
            ("Jul", 7),
            ("Aug", 8),
            ("Sep", 9),
            ("Oct", 10),
            ("Nov", 11),
            ("Dec", 12),
        ],
    )
    def test_every_month_name_is_read(self, month: str, number: int) -> None:
        record = parse_newest(entry(f"Mon {month} 15 12:00:00 2026"))

        assert record is not None
        assert record.when == epoch(2026, number, 15, 12, 0, 0)

    def test_an_uptime_of_more_than_a_day_is_read_in_hours(self) -> None:
        record = parse_newest(entry("Mon Oct 21 00:17:34 2024", "27:38:50"))

        assert record is not None
        assert record.uptime == 27 * 3600 + 38 * 60 + 50

    def test_an_entry_without_uptime_has_none(self) -> None:
        record = parse_newest(entry(uptime=None))

        assert record is not None
        assert record.uptime is None

    def test_an_entry_without_signal_or_program_still_counts(self) -> None:
        record = parse_newest(entry(program=None, number=None))

        assert record is not None
        assert (record.program, record.signal_number) == ("unknown program", None)

    def test_an_unreadable_last_entry_is_not_replaced_by_an_older_one(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        text = entry() + entry("Sun Oct 18 25:61:61 2026")

        with caplog.at_level(logging.WARNING, logger="dvrkit.crashes"):
            record = parse_newest(text)

        assert record is None
        assert "does not exist" in caplog.text

    def test_a_time_line_that_is_not_a_time_is_not_replaced_by_an_older_entry(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        text = entry() + "-" * 70 + "\n#TIME sometime later\n"

        with caplog.at_level(logging.WARNING, logger="dvrkit.crashes"):
            record = parse_newest(text)

        assert record is None
        assert "no readable #TIME line" in caplog.text

    def test_junk_after_the_last_separator_is_the_newest_entry_and_unreadable(self) -> None:
        assert parse_newest(entry() + "-" * 70 + "\nthe handler stopped here\n") is None

    def test_a_separator_with_nothing_after_it_is_a_newest_entry_that_was_never_written(
        self,
    ) -> None:
        assert parse_newest(entry() + "-" * 70 + "\n") is None

    def test_blank_space_after_the_last_entry_changes_nothing(self) -> None:
        assert parse_newest(entry() + "\n\n   \n") == parse_newest(entry())

    def test_a_month_that_is_not_english_is_refused_rather_than_guessed(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.crashes"):
            record = parse_newest(entry("Mon Okt 15 12:00:00 2026"))

        assert record is None
        assert "unknown month 'Okt'" in caplog.text

    def test_a_short_line_of_dashes_inside_an_entry_does_not_split_it(self) -> None:
        text = entry().replace("Signal Number = 6", "-----\nSignal Number = 6")

        record = parse_newest(text)

        assert record is not None
        assert record.signal_number == 6

    def test_a_signal_mentioned_inside_a_line_is_not_the_signal(self) -> None:
        text = entry().replace("#OS Linux", "#OS Linux, note: Signal Number = 99")

        record = parse_newest(text)

        assert record is not None
        assert record.signal_number == 6


class TestDescribe:
    def test_it_names_the_signal_the_time_and_how_long_resolve_had_run(self) -> None:
        record = parse_newest(entry())

        assert record is not None
        assert (
            record.describe()
            == f"signal 6 (SIGABRT) on 2026-10-18 00:35:02, 6 min after it started ({PROGRAM})"
        )

    @pytest.mark.parametrize(
        ("number", "label"),
        [(1, "signal 1 (SIGHUP)"), (11, "signal 11 (SIGSEGV)"), (999, "signal 999")],
    )
    def test_signal_numbers_get_their_names(self, number: int, label: str) -> None:
        record = CrashRecord(0.0, None, PROGRAM, number)

        assert record.signal_label == label

    def test_without_a_signal_or_an_uptime_it_says_less(self) -> None:
        record = CrashRecord(epoch(2026, 10, 18, 0, 35, 2), None, PROGRAM, None)

        assert record.describe() == f"no signal recorded on 2026-10-18 00:35:02 ({PROGRAM})"

    def test_the_program_name_is_data_cleaned_and_clipped(self) -> None:
        record = CrashRecord(0.0, None, "bad\x1b[2J" + "x" * 500, 6)

        described = record.describe()

        shown = described[described.rindex("(") + 1 :].removesuffix(")")
        assert shown.startswith("bad?[2J")
        assert len(shown) == 240
        assert shown.endswith("…")


class TestFault:
    @pytest.mark.parametrize(
        "number", [4, 6, 7, 8, 11], ids=["SIGILL", "ABRT", "BUS", "FPE", "SEGV"]
    )
    def test_a_fault_signal_is_a_crash(self, number: int) -> None:
        assert CrashRecord(0.0, None, PROGRAM, number).is_fault

    @pytest.mark.parametrize(
        "number",
        [1, 2, 3, 9, 15, 0, None],
        ids=["HUP", "INT", "QUIT", "KILL", "TERM", "zero", "none"],
    )
    def test_a_hangup_a_kill_or_no_signal_is_not(self, number: int | None) -> None:
        assert not CrashRecord(0.0, None, PROGRAM, number).is_fault

    def test_the_fault_signals_are_exactly_these_five(self) -> None:
        assert sorted(FAULT_SIGNALS) == [4, 6, 7, 8, 11]


class TestFactory:
    def test_a_time_and_an_uptime_the_factory_prints_read_back_whole(self) -> None:
        moment = epoch(2026, 10, 1, 9, 5, 7)

        record = parse_newest(crash_at(moment, uptime=101 * 3600 + 61))

        assert record is not None
        assert (record.when, record.uptime, record.signal_number) == (moment, 101 * 3600 + 61, 11)

    def test_the_factory_pads_a_single_digit_day_like_resolve(self) -> None:
        assert ctime(epoch(2026, 10, 1, 9, 5, 7)) == "Thu Oct  1 09:05:07 2026"
        assert hours(101 * 3600 + 61) == "101:01:01"


class TestReadNewest:
    def test_the_newest_entry_of_a_file(self, tmp_path: Path) -> None:
        path = tmp_path / "crash_archive.txt"
        path.write_text(entry("Sat Oct 17 15:46:48 2026") + entry())

        record = read_newest(path)

        assert record is not None
        assert record.when == epoch(2026, 10, 18, 0, 35, 2)

    def test_a_missing_file_is_no_record(self, tmp_path: Path) -> None:
        assert read_newest(tmp_path / "crash_archive.txt") is None

    def test_a_long_archive_is_read_from_its_end(self, tmp_path: Path) -> None:
        path = tmp_path / "crash_archive.txt"
        old = entry("Sat Oct 17 15:46:48 2026")
        path.write_text(old * 400 + entry())

        record = read_newest(path, max_read=len(entry()) + 10)

        assert record is not None
        assert record.when == epoch(2026, 10, 18, 0, 35, 2)

    def test_only_the_end_of_the_file_is_read(self, tmp_path: Path) -> None:
        path = tmp_path / "crash_archive.txt"
        path.write_text(entry() + "frame\n" * 1000)

        assert read_newest(path, max_read=500) is None
        assert read_newest(path) is not None

    def test_bytes_that_are_not_text_do_not_stop_the_read(self, tmp_path: Path) -> None:
        path = tmp_path / "crash_archive.txt"
        path.write_bytes(entry().encode() + b"\xff\xfe broken tail\n")

        assert read_newest(path) is not None

    def test_a_file_that_cannot_be_read_is_an_error_not_a_missing_record(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(OSError, match="Is a directory"):
            read_newest(tmp_path)

    @pytest.mark.parametrize("limit", [0, -5])
    def test_a_read_limit_below_one_is_refused(self, tmp_path: Path, limit: int) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            read_newest(tmp_path / "x", max_read=limit)


def test_the_archive_is_under_the_account_home_not_the_session_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A session with a sandbox HOME must still read the archive the real Resolve wrote.
    monkeypatch.setenv("HOME", str(tmp_path / "session"))
    monkeypatch.setattr("dvrkit.crashes.account_home", lambda: tmp_path / "account")

    assert default_crash_archive() == (
        tmp_path / "account" / ".local" / "share" / "DaVinciResolve" / "crash_archive.txt"
    )
