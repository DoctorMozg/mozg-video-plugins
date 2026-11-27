"""The doctor's line for the journal: where it is, how many rows it holds, and what is wrong."""

from __future__ import annotations

import pytest
from fal_journal_docs import CUT_OFF, GARBAGE, JournalRig, put_raw
from falkit import doctor_journal
from falkit.doctor_journal import journal_finding
from falkit.journal_store import Journal
from falkit.journal_tags import JournalTagError


class TestAJournalInOrder:
    def test_a_journal_that_was_never_written_is_ok_and_makes_no_file(
        self, journal: Journal
    ) -> None:
        found = journal_finding(journal)

        assert found.status == "ok"
        assert found.detail == f"{journal.path} has no rows yet"
        assert not journal.path.exists()

    def test_the_path_and_the_count_of_each_kind_are_named(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.sent("b")
        journal_rig.outcome("a")
        journal_rig.verdict("a")

        found = journal_finding(journal)

        assert found.status == "ok"
        assert found.detail == (
            f"{journal.path} has 4 row(s) (2 sent, 1 outcome, 1 verdict), none damaged"
        )


class TestAJournalThatIsHurt:
    def test_a_damaged_line_is_a_warning_that_names_the_first(self, journal: Journal) -> None:
        put_raw(journal, GARBAGE)

        found = journal_finding(journal)

        assert found.status == "warn"
        assert "1 damaged line(s), the first is line 1" in found.detail
        assert "does not edit the journal" in found.fix

    def test_a_cut_off_last_row_is_a_warning_too(self, journal: Journal) -> None:
        put_raw(journal, CUT_OFF)

        found = journal_finding(journal)

        assert found.status == "warn"
        assert "a cut-off last row" in found.detail

    def test_a_file_that_is_a_folder_is_a_warning_that_says_what_it_costs(
        self, journal: Journal
    ) -> None:
        journal.path.mkdir(parents=True)

        found = journal_finding(journal)

        assert found.status == "warn"
        assert "the guard and the ledger do not depend on it" in found.fix

    def test_a_tag_list_that_cannot_be_read_is_a_warning(
        self, journal: Journal, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken() -> None:
            raise JournalTagError("the tag list is not valid JSON")

        monkeypatch.setattr(doctor_journal, "shipped_tags", broken)

        found = journal_finding(journal)

        assert found.status == "warn"
        assert "its tag list is not: the tag list is not valid JSON" in found.detail

    def test_only_a_journal_can_be_looked_at(self) -> None:
        with pytest.raises(ValueError, match="journal must be a Journal"):
            journal_finding("journal.jsonl")  # type: ignore[arg-type]
