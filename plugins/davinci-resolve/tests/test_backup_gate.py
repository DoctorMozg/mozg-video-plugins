"""Backup gate: which files count as a backup, and when one is new enough."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from pathlib import Path

import pytest
from dvrkit.backup_gate import CLOCK_SKEW, BackupGate, describe_age

Clock = Callable[[], float]
AddBackup = Callable[..., Path]
LIMIT = 30 * 60.0
NO_NUMBERS = [True, False, "5", None]


def gate(folder: Path, clock: Clock, limit: float = LIMIT) -> BackupGate:
    return BackupGate(folder, limit, clock)


class TestFreshness:
    def test_a_recent_backup_opens_the_gate(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        added = add_backup("Reel_20261019-040000.drp", age=120)
        status = gate(backup_folder, clock).status()
        assert status.fresh
        assert status.newest is not None
        assert (status.newest.path, status.newest.age) == (added, 120)

    def test_an_old_backup_is_reported_but_does_not_open_it(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", age=3 * 3600)
        status = gate(backup_folder, clock).status()
        assert not status.fresh
        assert status.newest is not None
        assert status.newest.age == 3 * 3600

    def test_the_limit_itself_still_counts(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", age=LIMIT)
        assert gate(backup_folder, clock).status().fresh

    def test_one_second_over_the_limit_does_not(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", age=LIMIT + 1)
        assert not gate(backup_folder, clock).status().fresh

    def test_the_newest_of_several_decides(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("old.drp", age=7200)
        newer = add_backup("new.drp", age=60)
        add_backup("middle.drp", age=3600)
        status = gate(backup_folder, clock).status()
        assert status.newest is not None
        assert status.newest.path == newer
        assert status.fresh

    def test_a_longer_limit_accepts_an_older_backup(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", age=3600)
        assert not gate(backup_folder, clock).status().fresh
        assert gate(backup_folder, clock, limit=2 * 3600).status().fresh


class TestWhatCountsAsABackup:
    def test_an_empty_folder_has_none(self, backup_folder: Path, clock: Clock) -> None:
        status = gate(backup_folder, clock).status()
        assert (status.newest, status.fresh) == (None, False)

    def test_a_missing_folder_has_none_and_is_not_worth_a_warning(
        self, tmp_path: Path, clock: Clock, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            status = gate(tmp_path / "nowhere", clock).status()
        assert (status.newest, status.fresh) == (None, False)
        assert caplog.text == ""

    def test_a_file_where_the_folder_should_be_has_none_and_is_reported(
        self, tmp_path: Path, clock: Clock, caplog: pytest.LogCaptureFixture
    ) -> None:
        not_a_folder = tmp_path / "file"
        not_a_folder.write_text("x")
        with caplog.at_level(logging.WARNING):
            assert gate(not_a_folder, clock).status().newest is None
        assert "cannot list the backup folder" in caplog.text

    def test_other_file_types_are_not_backups(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drt")
        add_backup("Reel.drp.part")
        add_backup("notes.txt")
        assert gate(backup_folder, clock).status().newest is None

    def test_the_suffix_is_matched_without_regard_to_case(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("REEL.DRP")
        assert gate(backup_folder, clock).status().fresh

    def test_an_empty_file_is_not_a_backup(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", size=0)
        assert gate(backup_folder, clock).status().newest is None

    def test_a_folder_named_like_a_backup_is_not_one(
        self, backup_folder: Path, clock: Clock
    ) -> None:
        (backup_folder / "Reel.drp").mkdir()
        assert gate(backup_folder, clock).status().newest is None

    def test_a_link_to_a_backup_is_not_one(
        self, backup_folder: Path, tmp_path: Path, clock: Clock
    ) -> None:
        real = tmp_path / "elsewhere.drp"
        real.write_bytes(b"x")
        (backup_folder / "Reel.drp").symlink_to(real)
        assert gate(backup_folder, clock).status().newest is None

    def test_backups_in_subfolders_are_not_looked_at(
        self, backup_folder: Path, clock: Clock
    ) -> None:
        nested = backup_folder / "2026"
        nested.mkdir()
        (nested / "Reel.drp").write_bytes(b"x")
        assert gate(backup_folder, clock).status().newest is None

    def test_an_unusable_newer_file_does_not_hide_a_real_older_backup(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("empty.drp", age=1, size=0)
        real = add_backup("real.drp", age=600)
        status = gate(backup_folder, clock).status()
        assert status.newest is not None
        assert status.newest.path == real


class TestClockSkew:
    def test_a_stamp_slightly_ahead_counts_as_new(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", age=-(CLOCK_SKEW - 1))
        status = gate(backup_folder, clock).status()
        assert status.fresh
        assert status.newest is not None
        assert status.newest.age == 0

    def test_a_stamp_far_ahead_is_not_a_backup(
        self, backup_folder: Path, add_backup: AddBackup, clock: Clock
    ) -> None:
        add_backup("Reel.drp", age=-86400)
        assert gate(backup_folder, clock).status().newest is None


class TestConstruction:
    @pytest.mark.parametrize("bad", [0, -1, math.nan, math.inf, -math.inf])
    def test_a_limit_must_be_a_positive_finite_number(self, tmp_path: Path, bad: float) -> None:
        with pytest.raises(ValueError, match="max_age"):
            BackupGate(tmp_path, bad)

    @pytest.mark.parametrize("bad", NO_NUMBERS, ids=repr)
    def test_a_limit_that_is_no_number_is_refused_and_named(
        self, tmp_path: Path, bad: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^max_age\b"):
            BackupGate(tmp_path, bad)  # type: ignore[arg-type]

    def test_the_folder_and_limit_can_be_read_back(self, tmp_path: Path) -> None:
        built = BackupGate(tmp_path, 90.0)
        assert (built.directory, built.max_age) == (tmp_path, 90.0)

    def test_the_real_clock_is_the_default(self, backup_folder: Path) -> None:
        (backup_folder / "Reel.drp").write_bytes(b"x")  # stamped by the file system just now
        assert BackupGate(backup_folder, LIMIT).status().fresh


class TestDescribeAge:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (0, "0 s"),
            (45, "45 s"),
            (89, "89 s"),
            (90, "2 min"),
            (12 * 60, "12 min"),
            (119 * 60, "119 min"),
            (3 * 3600, "3 h"),
            (47 * 3600, "47 h"),
            (48 * 3600, "2 days"),
            (10 * 86400, "10 days"),
        ],
    )
    def test_ages_read_in_the_most_natural_unit(self, seconds: float, text: str) -> None:
        assert describe_age(seconds) == text

    @pytest.mark.parametrize("bad", [-1, math.nan, math.inf])
    def test_nonsense_is_rejected(self, bad: float) -> None:
        with pytest.raises(ValueError, match="seconds"):
            describe_age(bad)

    @pytest.mark.parametrize("bad", NO_NUMBERS, ids=repr)
    def test_an_age_that_is_no_number_is_rejected_and_named(self, bad: object) -> None:
        with pytest.raises(ValueError, match=r"^seconds\b"):
            describe_age(bad)  # type: ignore[arg-type]
