"""`plan adopt` for a picture the old plan repaired: what it reads, writes and shows."""

from __future__ import annotations

import pytest
from fal_adopt_docs import NEW_PLATE, NEW_SHOT, PLATE_FILE_SHA, AdoptRig, film_document, plate_call
from fal_adopt_fix_docs import (
    FIX1_FILE_SHA,
    FLAGGED,
    repaired_document,
    repaired_run,
)
from fal_journal_docs import CUT_OFF, JournalRig, put_raw
from fal_ledger_cli_docs import object_at, objects_at
from fal_ledger_docs import PutRows
from fal_plan_cli_docs import document_of
from fal_plan_docs import PLATE, MakeFile
from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.journal_store import Journal
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.ledger import Ledger


@pytest.fixture
def rig(
    make_file: MakeFile, ledger: Ledger, put_rows: PutRows, journal_rig: JournalRig
) -> AdoptRig:
    """An old export with a repaired plate, a new one without the fix, and a judged repair."""
    made = AdoptRig(make_file, ledger, put_rows)
    made.lay(old=repaired_document("plate-fix1"), new=film_document(NEW_PLATE, NEW_SHOT))
    made.put(*repaired_run())
    journal_rig.verdict(
        "p1", "redo", by="judge", reason=FLAGGED, sha=PLATE_FILE_SHA, endpoint=PLATE
    )
    journal_rig.verdict("f1", "pass", by="judge", sha=FIX1_FILE_SHA, endpoint=EDIT_ENDPOINT)
    return made


class TestWhatItPrintsAndWrites:
    def test_the_line_of_the_plate_names_the_fix_whose_call_stands_for_it(
        self, rig: AdoptRig
    ) -> None:
        result = rig.adopt("--dry-run")

        assert (result.status, result.err) == (EXIT_OK, "")
        [plate_line] = [line for line in result.out.splitlines() if line.startswith("  plate")]
        assert "call f1; the call of the fix plate-fix1" in plate_line
        assert "unjudged" not in plate_line

    def test_the_row_of_the_ledger_holds_the_fix_and_the_shot_row_holds_none(
        self, rig: AdoptRig
    ) -> None:
        rig.adopt()

        [plate_row, shot_row] = rig.adopted()
        assert plate_row.text("tool_use_id") == "f1"
        assert plate_row.text("fix_step") == "plate-fix1"
        assert "fix_step" not in shot_row.fields

    def test_the_json_document_names_the_fix_of_each_request(self, rig: AdoptRig) -> None:
        document = document_of(rig.adopt("--dry-run", "--json"))

        plate, shot = objects_at(document, "requests")
        assert (plate["call"], plate["fix_step"]) == ("f1", "plate-fix1")
        assert (shot["call"], shot["fix_step"]) == ("s1", None)

    def test_a_dry_run_writes_nothing(self, rig: AdoptRig) -> None:
        rig.adopt("--dry-run")

        assert rig.adopted() == []

    def test_a_second_run_says_where_the_adoption_came_from(self, rig: AdoptRig) -> None:
        rig.adopt()

        again = rig.adopt()

        assert "it is already adopted from r1/plan.json, fix plate-fix1" in again.out


class TestWhatTheStatusShows:
    def test_the_text_says_which_fix_the_call_came_from(self, rig: AdoptRig) -> None:
        rig.adopt()

        text = rig.status().out

        [plate_line] = [line for line in text.splitlines() if "plate" in line.split()[:1]]
        assert "adopted from r1/plan.json, fix plate-fix1" in plate_line
        [shot_line] = [line for line in text.splitlines() if "shot" in line.split()[:1]]
        assert "adopted from r1/plan.json" in shot_line
        assert "fix" not in shot_line

    def test_the_json_carries_the_fix_on_the_adoption(self, rig: AdoptRig) -> None:
        rig.adopt()

        [plate, shot] = objects_at(document_of(rig.status("--json")), "requests")

        [call] = objects_at(plate, "calls")
        assert object_at(call, "adopted")["fix_step"] == "plate-fix1"
        [shot_call_document] = objects_at(shot, "calls")
        assert object_at(shot_call_document, "adopted")["fix_step"] is None

    def test_the_plate_stands_as_verified_with_the_file_of_the_fix(self, rig: AdoptRig) -> None:
        rig.adopt()

        [plate, _shot] = objects_at(document_of(rig.status("--json")), "requests")

        assert plate["state"] == "verified"


class TestWhenTheJournalIsNotSound:
    def test_a_journal_that_cannot_be_read_stops_the_run_before_anything_is_written(
        self, rig: AdoptRig, journal: Journal
    ) -> None:
        journal.path.unlink()
        journal.path.mkdir()

        result = rig.adopt()

        assert result.status == EXIT_FAILED
        assert "cannot read the journal" in result.err
        assert rig.adopted() == []

    def test_a_damaged_line_is_told_to_the_person_and_the_run_goes_on(
        self, rig: AdoptRig, journal: Journal
    ) -> None:
        kept = journal.path.read_bytes()
        put_raw(journal, b"this is not a row\n" + kept)

        result = rig.adopt("--dry-run")

        assert result.status == EXIT_OK
        assert "the journal has 1 damaged line(s)" in result.err
        assert "a flagged picture may look unjudged" in result.err

    def test_a_cut_off_last_row_is_told_too(self, rig: AdoptRig, journal: Journal) -> None:
        put_raw(journal, journal.path.read_bytes() + CUT_OFF)

        result = rig.adopt("--dry-run")

        assert result.status == EXIT_OK
        assert "the journal has a cut-off last row" in result.err

    def test_a_sound_journal_adds_no_warning(self, rig: AdoptRig) -> None:
        assert rig.adopt("--dry-run").err == ""

    def test_a_home_without_a_journal_adopts_a_plain_plate_as_before(
        self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows
    ) -> None:
        plain = AdoptRig(make_file, ledger, put_rows)
        plain.put(plate_call())

        result = plain.adopt("--dry-run", "--step", "plate")

        assert result.status == EXIT_OK
        assert "plate  adopted  call p1" in result.out
