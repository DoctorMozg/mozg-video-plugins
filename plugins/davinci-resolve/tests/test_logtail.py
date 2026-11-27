"""Resolve's debug log: splitting its lines, telling news from noise, following it as it grows."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dvrkit.logtail import (
    LogEntry,
    LogRead,
    LogTail,
    collapse,
    default_log_path,
    last_lines,
    parse_log_line,
)
from log_factory import append, append_bytes, make_line

# Lines as the real log prints them: the module column is padded, and a long name overflows it.
INFO = (
    "0x7b652509c000 | Main                 | INFO  | 2026-10-18 16:53:54,278 | "
    "Application state changed to Inactive"
)
WARN = (
    "0x7b652509c000 | UI.MenuBar           | WARN  | 2026-10-18 00:36:18,793 | "
    "Main menu action [workspaceLayoutFusion_sub001Default]'s slot is not defined"
)
ERROR = (
    "0x7b64a8cc5000 | IO                   | ERROR | 2026-10-18 00:36:16,235 | "
    "ProRes RAW SDK raw conversion plug-in loading error(s): unable to open default plug-in "
    "directory /usr/local/lib/proresraw/plugins"
)
OVERFLOWING = (
    "0x7b652509c000 | UI.FairlightInterface | WARN  | 2026-10-18 00:36:19,142 | "
    "Failed to find action [viewTimelineScrollingFixed]"
)
UNLABELLED = [
    "libDeckLinkAPI.so: cannot open shared object file: No such file or directory",
    "Unable to read VR Path Registry from /home/user/.config/openvr/openvrpaths.vrpath",
    "",
]


def make_entry(
    level: str = "ERROR", message: str = "boom", module: str = "IO", stamp: str = "t1"
) -> LogEntry:
    return LogEntry(module, level, stamp, message)


class TestParseLogLine:
    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            (
                INFO,
                LogEntry(
                    "Main",
                    "INFO",
                    "2026-10-18 16:53:54,278",
                    "Application state changed to Inactive",
                ),
            ),
            (
                WARN,
                LogEntry(
                    "UI.MenuBar",
                    "WARN",
                    "2026-10-18 00:36:18,793",
                    "Main menu action [workspaceLayoutFusion_sub001Default]'s slot is not defined",
                ),
            ),
            (
                ERROR,
                LogEntry(
                    "IO",
                    "ERROR",
                    "2026-10-18 00:36:16,235",
                    "ProRes RAW SDK raw conversion plug-in loading error(s): unable to open "
                    "default plug-in directory /usr/local/lib/proresraw/plugins",
                ),
            ),
            (
                OVERFLOWING,
                LogEntry(
                    "UI.FairlightInterface",
                    "WARN",
                    "2026-10-18 00:36:19,142",
                    "Failed to find action [viewTimelineScrollingFixed]",
                ),
            ),
        ],
        ids=["info", "warn", "error", "module longer than its column"],
    )
    def test_a_line_of_the_real_log_is_split_into_its_fields(
        self, line: str, expected: LogEntry
    ) -> None:
        assert parse_log_line(line) == expected

    def test_a_message_may_hold_the_separator(self) -> None:
        entry = parse_log_line(make_line(message="a | b | c"))

        assert entry is not None
        assert entry.message == "a | b | c"

    def test_an_empty_message_is_an_empty_string(self) -> None:
        entry = parse_log_line(make_line(message=""))

        assert entry is not None
        assert entry.message == ""

    @pytest.mark.parametrize("line", UNLABELLED)
    def test_text_that_the_shared_libraries_print_without_a_header_is_not_an_entry(
        self, line: str
    ) -> None:
        assert parse_log_line(line) is None

    def test_five_fields_without_a_timestamp_are_not_an_entry(self) -> None:
        assert parse_log_line("a | b | c | d | e") is None

    def test_a_timestamp_without_the_fields_before_it_is_not_an_entry(self) -> None:
        assert parse_log_line("INFO | 2026-10-18 16:53:54,278 | text") is None


class TestNotable:
    @pytest.mark.parametrize("level", ["INFO", "DEBUG", "TRACE"])
    def test_routine_levels_are_not_news(self, level: str) -> None:
        assert not make_entry(level=level).notable

    @pytest.mark.parametrize("level", ["WARN", "ERROR", "FATAL", "CRITICAL"])
    def test_warnings_errors_and_levels_nobody_listed_are_news(self, level: str) -> None:
        assert make_entry(level=level).notable


class TestCollapse:
    def test_entries_that_differ_only_by_time_become_one_with_a_count(self) -> None:
        entries = [make_entry(stamp="t1"), make_entry(stamp="t2"), make_entry(stamp="t3")]

        assert collapse(entries) == [(make_entry(stamp="t1"), 3)]

    def test_groups_keep_the_order_in_which_they_first_appeared(self) -> None:
        entries = [
            make_entry(message="b"),
            make_entry(message="a"),
            make_entry(message="b"),
            make_entry(message="c"),
        ]

        assert [(entry.message, count) for entry, count in collapse(entries)] == [
            ("b", 2),
            ("a", 1),
            ("c", 1),
        ]

    def test_another_level_or_module_is_another_group(self) -> None:
        entries = [
            make_entry(),
            make_entry(level="WARN"),
            make_entry(module="UI"),
            make_entry(message="other"),
        ]

        assert [count for _, count in collapse(entries)] == [1, 1, 1, 1]

    def test_nothing_in_gives_nothing_out(self) -> None:
        assert collapse([]) == []


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    return tmp_path / "ResolveDebug.txt"


class TestLogTail:
    def test_only_what_is_written_after_the_tail_was_made_is_returned(self, log_path: Path) -> None:
        append(log_path, "old one", "old two")
        tail = LogTail(log_path)

        append(log_path, "new one", "new two")

        assert tail.read() == LogRead(("new one", "new two"))

    def test_a_look_with_nothing_new_is_empty(self, log_path: Path) -> None:
        append(log_path, "old")
        tail = LogTail(log_path)
        append(log_path, "new")
        tail.read()

        assert tail.read() == LogRead(())

    def test_each_line_is_returned_once(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        append(log_path, "first")
        tail.read()
        append(log_path, "second")

        assert tail.read().lines == ("second",)

    def test_a_line_is_held_back_until_its_newline_has_arrived(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        append_bytes(log_path, b"first\nsecond, half writ")

        assert tail.read().lines == ("first",)

        append_bytes(log_path, b"ten\n")

        assert tail.read().lines == ("second, half written",)

    def test_a_blank_line_is_a_line(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        append(log_path, "a", "", "b")

        assert tail.read().lines == ("a", "", "b")

    def test_a_character_split_between_two_looks_is_not_garbled(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        encoded = "кадр\n".encode()
        append_bytes(log_path, encoded[:3])
        tail.read()
        append_bytes(log_path, encoded[3:])

        assert tail.read().lines == ("кадр",)

    def test_bytes_that_are_not_text_are_replaced_instead_of_failing(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        append_bytes(log_path, b"bad \xff byte\n")

        assert tail.read().lines == ("bad � byte",)

    def test_a_log_that_does_not_exist_yet_is_read_from_its_start_and_flagged_as_new(
        self, log_path: Path
    ) -> None:
        tail = LogTail(log_path)
        assert tail.read() == LogRead(())

        append(log_path, "first", "second")

        assert tail.read() == LogRead(("first", "second"), replaced=True)

    def test_an_empty_new_log_is_flagged_before_it_has_any_line(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        log_path.write_text("")

        assert tail.read() == LogRead((), replaced=True)

    def test_the_new_flag_is_raised_once(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        append(log_path, "first")
        tail.read()
        append(log_path, "second")

        assert tail.read() == LogRead(("second",), replaced=False)

    def test_a_log_that_was_archived_and_started_again_is_read_from_its_start(
        self, log_path: Path, tmp_path: Path
    ) -> None:
        append(log_path, "old")
        tail = LogTail(log_path)
        log_path.rename(tmp_path / "ResolveDebug_C1.txt")
        append(log_path, "a new log that is longer than the old one")

        assert tail.read() == LogRead(("a new log that is longer than the old one",), replaced=True)

    def test_a_log_that_was_cut_short_is_read_from_its_start(self, log_path: Path) -> None:
        append(log_path, "a long first line, longer than what comes next")
        tail = LogTail(log_path)
        log_path.write_text("short\n")

        assert tail.read() == LogRead(("short",), replaced=True)

    def test_a_replacement_drops_the_half_line_of_the_old_file(
        self, log_path: Path, tmp_path: Path
    ) -> None:
        tail = LogTail(log_path)
        append_bytes(log_path, b"half of an old li")
        tail.read()
        log_path.rename(tmp_path / "archived.txt")
        append(log_path, "fresh")

        assert tail.read().lines == ("fresh",)

    def test_a_log_that_vanishes_gives_an_empty_look_and_the_next_one_is_new(
        self, log_path: Path, tmp_path: Path
    ) -> None:
        append(log_path, "old")
        tail = LogTail(log_path)
        log_path.rename(tmp_path / "away.txt")

        assert tail.read() == LogRead(())

        # The same file coming back (a reused inode looks just like it) still counts as new.
        append(tmp_path / "away.txt", "more")
        (tmp_path / "away.txt").rename(log_path)

        assert tail.read() == LogRead(("old", "more"), replaced=True)

    def test_a_burst_over_the_limit_arrives_over_several_looks_without_loss(
        self, log_path: Path
    ) -> None:
        tail = LogTail(log_path, max_read=10)
        append(log_path, "aaaaaaaaaa", "bbbbbbbbbb", "cc")

        collected: list[str] = []
        for _ in range(8):
            collected.extend(tail.read().lines)

        assert collected == ["aaaaaaaaaa", "bbbbbbbbbb", "cc"]

    def test_one_look_reads_at_most_a_mebibyte(self, log_path: Path) -> None:
        tail = LogTail(log_path)
        big = "x" * 600_000
        append(log_path, big, big)

        assert tail.read().lines == (big,)
        assert tail.read().lines == (big,)

    def test_a_limit_of_one_byte_still_delivers_everything(self, log_path: Path) -> None:
        tail = LogTail(log_path, max_read=1)
        append(log_path, "ab", "c")

        assert [line for _ in range(6) for line in tail.read().lines] == ["ab", "c"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read a folder with no permissions")
    def test_a_log_in_a_folder_nobody_may_enter_fails_on_the_look_and_not_on_the_tail(
        self, tmp_path: Path
    ) -> None:
        locked = tmp_path / "locked"
        locked.mkdir()
        (locked / "ResolveDebug.txt").write_text("secret\n")
        locked.chmod(0)
        try:
            tail = LogTail(locked / "ResolveDebug.txt")

            with pytest.raises(PermissionError):
                tail.read()
        finally:
            locked.chmod(0o700)

    def test_a_path_that_cannot_be_read_raises_oserror(self, tmp_path: Path) -> None:
        tail = LogTail(tmp_path)

        with pytest.raises(OSError, match="directory"):
            tail.read()

    @pytest.mark.parametrize("limit", [0, -1])
    def test_the_read_limit_must_be_positive(self, log_path: Path, limit: int) -> None:
        with pytest.raises(ValueError, match="max_read"):
            LogTail(log_path, max_read=limit)


def test_the_default_log_is_under_the_account_home_not_the_session_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A session with a sandbox HOME must still read the log the real Resolve writes.
    monkeypatch.setenv("HOME", str(tmp_path / "session"))
    monkeypatch.setattr("dvrkit.logtail.account_home", lambda: tmp_path / "account")

    assert default_log_path() == (
        tmp_path / "account" / ".local" / "share" / "DaVinciResolve" / "logs" / "ResolveDebug.txt"
    )


class TestLastLines:
    def test_the_last_lines_come_back_oldest_first(self, tmp_path: Path) -> None:
        path = tmp_path / "log.txt"
        append(path, *(f"line {number}" for number in range(1, 11)))

        assert last_lines(path, 3) == ["line 8", "line 9", "line 10"]

    def test_a_short_file_gives_all_it_has(self, tmp_path: Path) -> None:
        path = tmp_path / "log.txt"
        append(path, "one", "two")

        assert last_lines(path, 8) == ["one", "two"]

    def test_blank_lines_are_not_counted(self, tmp_path: Path) -> None:
        path = tmp_path / "log.txt"
        append(path, "one", "", "   ", "two", "", "three", "")

        assert last_lines(path, 2) == ["two", "three"]

    def test_a_missing_or_empty_file_gives_nothing(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty.txt"
        empty.write_text("")

        assert last_lines(tmp_path / "missing.txt", 3) == []
        assert last_lines(empty, 3) == []

    def test_a_big_file_is_read_from_its_end_and_never_starts_in_mid_line(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "log.txt"
        append(path, "A" * 5000, "short one", "short two", "short three")

        assert last_lines(path, 10, max_read=30) == ["short two", "short three"]

    def test_a_file_that_just_fits_the_read_keeps_its_first_line(self, tmp_path: Path) -> None:
        path = tmp_path / "log.txt"
        path.write_text("first\nsecond\n")

        assert last_lines(path, 5, max_read=13) == ["first", "second"]

    def test_bytes_that_are_not_text_are_shown_as_replacement_marks(self, tmp_path: Path) -> None:
        path = tmp_path / "log.txt"
        append_bytes(path, b"fine\nbro\xffken\n")

        assert last_lines(path, 2) == ["fine", "bro\ufffdken"]

    def test_a_path_that_cannot_be_read_raises_oserror(self, tmp_path: Path) -> None:
        with pytest.raises(OSError, match="directory"):
            last_lines(tmp_path, 3)

    @pytest.mark.parametrize(("count", "limit"), [(0, 10), (-1, 10), (3, 0), (3, -1)])
    def test_a_count_or_read_limit_below_one_is_refused(
        self, tmp_path: Path, count: int, limit: int
    ) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            last_lines(tmp_path / "x", count, max_read=limit)
