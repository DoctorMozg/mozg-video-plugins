"""Where an export lands: a new file, whole or absent, and never beside a damaged ledger."""

from __future__ import annotations

import errno
import logging
import re
from pathlib import Path
from types import TracebackType
from typing import IO, Any

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE
from fal_ledger_docs import ENDPOINT, budget_row, state_of
from fal_ledger_export_docs import export_of
from fal_plan_docs import PIER, Call, plan_of, plate, rows_of
from falkit.ledger_cli_write import Refusal
from falkit.ledger_export import Export
from falkit.ledger_export_file import store_export, write_new
from falkit.ledger_state import LedgerState
from falkit.report_json import to_json

PLAN = plan_of(plate())


class FullDisk:
    """A file that was created and cannot take a byte more, as a disk with no room leaves it."""

    def __init__(self, created: IO[Any]) -> None:
        self._created = created

    def __enter__(self) -> FullDisk:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._created.close()

    def write(self, text: str) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")


@pytest.fixture
def full_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    real_open = Path.open

    def open_then_fail(self: Path, mode: str = "r", encoding: str | None = None) -> FullDisk:
        return FullDisk(real_open(self, mode, encoding=encoding))

    monkeypatch.setattr(Path, "open", open_then_fail)


@pytest.fixture
def legacy_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """A machine whose default text encoding is not UTF-8, as an old Windows or C locale is."""
    real_open = Path.open

    def open_by_the_locale(
        self: Path, mode: str = "r", buffering: int = -1, encoding: str | None = None
    ) -> IO[Any]:
        locale_default = None if "b" in mode else "latin-1"
        return real_open(self, mode, buffering=buffering, encoding=encoding or locale_default)

    monkeypatch.setattr(Path, "open", open_by_the_locale)


@pytest.fixture
def export() -> Export:
    return export_of(PLAN, budget_row(50.0), *rows_of(Call("c1", ENDPOINT, PIER)))


class TestWritingANewFile:
    def test_the_file_holds_the_text_and_nothing_else(self, tmp_path: Path) -> None:
        target = tmp_path / "ledger.json"

        write_new(target, '{"a": 1}\n')

        assert target.read_bytes() == b'{"a": 1}\n'

    @pytest.mark.usefixtures("legacy_locale")
    def test_text_that_is_not_ascii_is_written_as_utf8_whatever_the_machine_defaults_to(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "ledger.json"

        write_new(target, "café, 猫\n")

        assert target.read_bytes() == "café, 猫\n".encode()

    def test_an_empty_text_makes_an_empty_file(self, tmp_path: Path) -> None:
        target = tmp_path / "ledger.json"

        write_new(target, "")

        assert target.read_bytes() == b""

    def test_a_file_that_exists_is_refused_and_left_as_it_was(self, tmp_path: Path) -> None:
        target = tmp_path / "ledger.json"
        target.write_text("mine")

        with pytest.raises(Refusal, match=r"ledger\.json already exists and is never replaced"):
            write_new(target, "new")

        assert target.read_text() == "mine"

    def test_a_folder_of_that_name_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(Refusal, match="already exists"):
            write_new(tmp_path, "new")

    def test_a_link_to_a_file_is_refused_and_the_file_behind_it_is_left_alone(
        self, tmp_path: Path
    ) -> None:
        behind = tmp_path / "behind.json"
        behind.write_text("mine")
        link = tmp_path / "link.json"
        link.symlink_to(behind)

        with pytest.raises(Refusal, match="already exists"):
            write_new(link, "new")

        assert behind.read_text() == "mine"

    def test_a_link_to_nothing_is_refused_and_nothing_is_made_behind_it(
        self, tmp_path: Path
    ) -> None:
        link = tmp_path / "link.json"
        link.symlink_to(tmp_path / "nowhere.json")

        with pytest.raises(Refusal, match="already exists"):
            write_new(link, "new")

        assert not (tmp_path / "nowhere.json").exists()

    def test_a_missing_folder_is_named_and_not_made(self, tmp_path: Path) -> None:
        folder = tmp_path / "exports"

        with pytest.raises(ValueError, match=f"the folder {re.escape(str(folder))} does not exist"):
            write_new(folder / "ledger.json", "new")

        assert not folder.exists()

    def test_a_path_below_a_file_fails_without_leaving_anything(self, tmp_path: Path) -> None:
        (tmp_path / "file").write_text("x")

        with pytest.raises(NotADirectoryError):
            write_new(tmp_path / "file" / "ledger.json", "new")

        assert sorted(path.name for path in tmp_path.iterdir()) == ["file"]


@pytest.mark.usefixtures("full_disk")
class TestAWriteThatFails:
    def test_no_unfinished_file_is_left_and_the_error_is_the_disks(self, tmp_path: Path) -> None:
        target = tmp_path / "ledger.json"

        with pytest.raises(OSError, match="No space left on device"):
            write_new(target, "text")

        assert not target.exists()

    def test_the_failure_is_logged(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        with (
            caplog.at_level(logging.WARNING, logger="falkit.ledger_export_file"),
            pytest.raises(OSError, match="No space left on device"),
        ):
            write_new(tmp_path / "ledger.json", "text")

        assert "ledger.json failed, so the unfinished file is removed" in caplog.text


class TestStoringAnExport:
    def test_the_file_holds_the_document_as_falkit_prints_it(
        self, tmp_path: Path, export: Export
    ) -> None:
        target = tmp_path / "ledger.json"

        store_export(target, export, state_of(budget_row(50.0)))

        assert target.read_text(encoding="utf-8") == to_json(export.document)

    def test_a_damaged_line_may_hide_calls_so_no_file_is_made(
        self, tmp_path: Path, export: Export
    ) -> None:
        target = tmp_path / "ledger.json"

        with pytest.raises(Refusal) as refused:
            store_export(target, export, LedgerState.replay(GARBAGE))

        assert str(refused.value) == (
            "the ledger has 1 damaged line(s) (line 1), so no file was written: the document "
            "may lack calls. falkit never repairs the ledger: run `falkit doctor`"
        )
        assert not target.exists()

    def test_a_cut_off_last_row_alone_does_not_stop_the_file(
        self, tmp_path: Path, export: Export
    ) -> None:
        target = tmp_path / "ledger.json"

        store_export(target, export, LedgerState.replay(CUT_OFF))

        assert target.exists()

    def test_an_export_is_never_written_over_an_earlier_one(
        self, tmp_path: Path, export: Export
    ) -> None:
        target = tmp_path / "ledger.json"
        target.write_text("earlier")

        with pytest.raises(Refusal, match="already exists"):
            store_export(target, export, state_of(budget_row(50.0)))

        assert target.read_text() == "earlier"

    def test_the_damage_is_checked_before_the_name_is_taken(
        self, tmp_path: Path, export: Export
    ) -> None:
        target = tmp_path / "ledger.json"
        target.write_text("earlier")

        with pytest.raises(Refusal, match="damaged"):
            store_export(target, export, LedgerState.replay(GARBAGE))
