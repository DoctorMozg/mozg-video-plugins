"""`plan adopt` after a re-export: the fix chain of the old plan is written into the new one."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fal_adopt_docs import (
    NEW_PLATE,
    NEW_SHOT,
    OLD_SHOT,
    PLATE_FILE_SHA,
    AdoptRig,
    film_document,
    shot_call,
)
from fal_adopt_fix_docs import (
    FIX1_FILE_SHA,
    FLAGGED,
    repaired_document,
    repaired_run,
)
from fal_journal_docs import JournalRig
from fal_ledger_cli_docs import object_at, objects_at
from fal_ledger_docs import PutRows
from fal_plan_cli_docs import document_of
from fal_plan_docs import PLATE, MakeFile
from falkit.command import EXIT_OK
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.ledger import Ledger

CHARGED = 1.0  # the charge every Call of the fixtures carries


@pytest.fixture
def rig(
    make_file: MakeFile, ledger: Ledger, put_rows: PutRows, journal_rig: JournalRig
) -> AdoptRig:
    """The r3-style export (plate repaired, shot on the fix) and a re-export that changed a shot."""
    made = AdoptRig(make_file, ledger, put_rows)
    made.lay(old=repaired_document("plate-fix1"), new=film_document(shot_prompt=NEW_SHOT))
    made.put(*repaired_run())
    journal_rig.verdict(
        "p1", "redo", by="judge", reason=FLAGGED, sha=PLATE_FILE_SHA, endpoint=PLATE
    )
    journal_rig.verdict("f1", "pass", by="judge", sha=FIX1_FILE_SHA, endpoint=EDIT_ENDPOINT)
    return made


def requests_in(rig: AdoptRig) -> dict[str, Any]:
    document = json.loads(rig.new_file.read_text(encoding="utf-8"))
    return {each["id"]: each for each in document["requests"]}


def call_rows(rig: AdoptRig) -> list[tuple[str, str]]:
    return [(row.kind, str(row.fields.get("tool_use_id"))) for row in rig.rows()]


class TestTheFixChainCarriesOver:
    def test_the_fix_is_written_after_the_plate_and_the_shot_takes_it(self, rig: AdoptRig) -> None:
        result = rig.adopt()

        assert result.status == EXIT_OK
        found = requests_in(rig)
        assert list(found) == ["plate", "plate-fix1", "shot"]
        assert found["plate-fix1"]["fixes"] == "plate"
        assert found["shot"]["input"]["image_urls"] == ["@ref:plate-fix1"]
        assert "plate-fix1" in found["shot"]["depends_on"]

    def test_the_output_says_what_was_carried_and_who_takes_it(self, rig: AdoptRig) -> None:
        text = rig.adopt().out

        assert "carried the fix plate-fix1 of plate into the plan; now taken by shot" in text
        assert text.splitlines()[-1].endswith("; the plan file was edited")

    def test_the_shot_adopts_its_old_call_and_nothing_is_offered(self, rig: AdoptRig) -> None:
        rig.adopt()

        items = objects_at(document_of(rig.status("--json")), "requests")
        status = {each["id"]: each for each in items}
        assert [status[name]["state"] for name in ("plate", "plate-fix1", "shot")] == [
            "verified"
        ] * 3
        assert "plate-fix1" not in rig.next().out
        assert "shot" not in rig.next().out

    def test_the_fix_matches_its_old_call_without_an_adoption_row(self, rig: AdoptRig) -> None:
        rig.adopt()

        assert [row for row in call_rows(rig) if row[0] == "adopted"] == [("adopted", "s1")]

    def test_a_dry_run_names_the_carry_and_leaves_the_file_alone(self, rig: AdoptRig) -> None:
        before = rig.new_file.read_text(encoding="utf-8")

        text = rig.adopt("--dry-run").out

        assert "would carry the fix plate-fix1 of plate" in text
        assert rig.new_file.read_text(encoding="utf-8") == before
        assert rig.adopted() == []

    def test_a_second_run_changes_nothing(self, rig: AdoptRig) -> None:
        rig.adopt()
        file_after, rows_after = rig.new_file.read_text(encoding="utf-8"), rig.rows()

        again = rig.adopt()

        assert "carried" not in again.out
        assert rig.new_file.read_text(encoding="utf-8") == file_after
        assert rig.rows() == rows_after

    def test_a_run_limited_to_some_requests_leaves_the_plan_file_alone(self, rig: AdoptRig) -> None:
        before = rig.new_file.read_text(encoding="utf-8")

        rig.adopt("--step", "plate")

        assert rig.new_file.read_text(encoding="utf-8") == before

    def test_the_json_names_the_chain(self, rig: AdoptRig) -> None:
        document = document_of(rig.adopt("--dry-run", "--json"))

        assert document["carried"] == [
            {"root": "plate", "fixes": ["plate-fix1"], "repointed": ["shot"]}
        ]
        assert document["not_carried"] == []


class TestNothingIsPaidOrCountedTwice:
    def test_the_ledger_gains_one_adoption_row_and_no_call(self, rig: AdoptRig) -> None:
        before = rig.rows()

        rig.adopt()

        added = rig.rows()[len(before) :]
        assert [row.kind for row in added] == ["adopted"]

    def test_each_old_call_stands_for_exactly_one_request(self, rig: AdoptRig) -> None:
        rig.adopt()

        status = document_of(rig.status("--json"))
        called = [
            str(call["tool_use_id"])
            for item in objects_at(status, "requests")
            for call in objects_at(item, "calls")
        ]
        assert sorted(called) == ["f1", "p1", "s1"]

    def test_the_spend_of_the_plan_is_the_three_old_calls_once_and_no_call_is_ad_hoc(
        self, rig: AdoptRig
    ) -> None:
        rig.adopt()
        rig.adopt()

        money = object_at(document_of(rig.status("--json")), "money")

        assert object_at(money, "plan")["charged_usd"] == 3 * CHARGED
        assert object_at(money, "ad_hoc")["charged_usd"] == 0


class TestWhatIsLeftBehind:
    def test_a_plate_whose_brief_changed_takes_no_fix_and_is_told_why(self, rig: AdoptRig) -> None:
        rig.lay(new=film_document(NEW_PLATE, NEW_SHOT))
        before = rig.new_file.read_text(encoding="utf-8")

        text = rig.adopt().out

        assert "not carried: plate-fix1 of plate: plate changed in the new plan (prompt)" in text
        assert "needs a new judgment" in text
        assert rig.new_file.read_text(encoding="utf-8") == before

    def test_an_image_difference_that_is_not_the_fix_picture_is_still_refused(
        self, rig: AdoptRig
    ) -> None:
        other = "https://v3.fal.media/files/another.png"
        rig.lay(new=film_document(shot_input={"image_urls": [other]}, shot_prompt=NEW_SHOT))

        text = rig.adopt("--dry-run").out

        [shot] = [line for line in text.splitlines() if line.startswith("  shot")]
        assert "refused" in shot
        assert "image_urls" in shot

    def test_a_fix_nobody_vouched_for_is_not_carried(
        self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        made = AdoptRig(make_file, ledger, put_rows)
        made.lay(old=repaired_document("plate-fix1"), new=film_document(shot_prompt=NEW_SHOT))
        made.put(*repaired_run())
        journal_rig.verdict(
            "p1", "redo", by="judge", reason=FLAGGED, sha=PLATE_FILE_SHA, endpoint=PLATE
        )

        text = made.adopt().out

        assert "not carried: plate-fix1 of plate: no fix of the old chain stands" in text
        assert "plate-fix1" not in requests_in(made)

    def test_a_shot_that_already_has_a_call_from_the_plain_picture_blocks_the_carry(
        self, rig: AdoptRig
    ) -> None:
        rig.lay(new=film_document())
        rig.put(shot_call("s0", OLD_SHOT, started=300.0))

        text = rig.adopt().out

        assert "not carried: plate-fix1 of plate: shot took the picture of plate" in text
        assert "plate-fix1" not in requests_in(rig)
