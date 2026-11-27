"""What `ledger export --out` tells the person about the file it wrote."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_ledger_docs import budget_row, state_of
from fal_ledger_export_docs import export_of, file_record, with_files
from fal_plan_cli_docs import PLATE_DONE, SHOT_DONE
from fal_plan_docs import CLIP, LINK, Call, clip_from, plan_of, plate, rows_of
from falkit.ledger_export import Export
from falkit.ledger_export_report import left_out_notice, summary_document, summary_text
from falkit.ledger_state import LedgerState

PLAN = plan_of(plate(), clip_from("plate"))
STRANGER = Call("h1", CLIP, {"prompt": "a harbour"})
TARGET = Path("out/ledger.json")


def whole_ledger() -> tuple[Export, LedgerState]:
    """Three calls, two of them the plan's, each with a file the contract can hold."""
    plate_rows = with_files(rows_of(PLATE_DONE), [file_record(url=LINK)])
    other_rows = with_files(rows_of(SHOT_DONE, STRANGER), [file_record()])
    rows = [budget_row(50.0), *plate_rows, *other_rows]
    return export_of(PLAN, *rows), state_of(*rows)


class TestTheSummary:
    def test_it_says_how_many_calls_went_where_and_how_many_the_plan_took(self) -> None:
        export, _ = whole_ledger()

        assert summary_text(TARGET, export) == (
            "exported 3 call(s) to out/ledger.json: 2 tied to a request of demo, 1 ad hoc\n"
        )

    def test_the_document_has_the_path_the_ids_the_counts_and_the_state_of_the_file(self) -> None:
        export, state = whole_ledger()

        assert summary_document(TARGET, export, state) == {
            "out": "out/ledger.json",
            "plan_id": "demo",
            "plan_ids": ["demo"],
            "ledger_id": export.document["ledger_id"],
            "entries": 3,
            "matched": 2,
            "ad_hoc": 1,
            "calls_left_out": 0,
            "files_left_out": 0,
            "ledger": {"damaged_lines": [], "cut_off_row": None},
        }

    def test_files_left_out_are_counted_in_the_document(self) -> None:
        rows = with_files(rows_of(PLATE_DONE), [file_record(bytes=-1), file_record()])

        found = summary_document(TARGET, export_of(PLAN, *rows), state_of(*rows))

        assert found["files_left_out"] == 1


class TestTheNoticeOfFilesLeftOut:
    def test_nothing_is_said_where_nothing_was_left_out(self) -> None:
        export, _ = whole_ledger()

        assert left_out_notice(export) == ""

    @pytest.mark.parametrize("count", [1, 2])
    def test_the_count_is_told_with_the_reason(self, count: int) -> None:
        rows = with_files(rows_of(PLATE_DONE), [file_record(bytes=-1)] * count)

        assert left_out_notice(export_of(PLAN, *rows)) == (
            f"falkit: warning: {count} file record(s) lack a usable path, size or hash, so the "
            "contract cannot hold them and they are left out\n"
        )
