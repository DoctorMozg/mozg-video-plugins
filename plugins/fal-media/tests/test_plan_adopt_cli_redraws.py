"""`plan adopt` for a take or picture the old plan drew again: what it reads, writes and shows."""

from __future__ import annotations

import pytest
from fal_adopt_docs import (
    NEW_PLATE,
    NEW_SHOT,
    PLATE_FILE_SHA,
    SHOT_FILE_SHA,
    AdoptRig,
    film_document,
)
from fal_adopt_fix_docs import FIX1_FILE_SHA, FIX1_URL, FLAGGED
from fal_adopt_redraw_docs import (
    FLAGGED_SHOT,
    REDRAW_SHAS,
    redrawn_document,
    redrawn_run,
)
from fal_journal_docs import JournalRig
from fal_ledger_cli_docs import object_at, objects_at
from fal_ledger_docs import PutRows
from fal_plan_cli_docs import document_of
from fal_plan_docs import FROM_IMAGES, PLATE, MakeFile
from falkit.command import EXIT_OK
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.ledger import Ledger


@pytest.fixture
def rig(
    make_file: MakeFile, ledger: Ledger, put_rows: PutRows, journal_rig: JournalRig
) -> AdoptRig:
    """An old export whose shot was drawn again, a new one without the redraw, a judged redraw."""
    made = AdoptRig(make_file, ledger, put_rows)
    made.lay(
        old=redrawn_document(("shot-redraw1", "plate")),
        new=film_document(NEW_PLATE, NEW_SHOT),
    )
    made.put(*redrawn_run("shot-redraw1"))
    journal_rig.verdict(
        "s1", "redo", by="judge", reason=FLAGGED_SHOT, sha=SHOT_FILE_SHA, endpoint=FROM_IMAGES
    )
    journal_rig.verdict(
        "r1", "pass", by="judge", sha=REDRAW_SHAS["shot-redraw1"], endpoint=FROM_IMAGES
    )
    return made


class TestWhatItPrintsAndWrites:
    def test_the_line_of_the_shot_names_the_redraw_whose_call_stands_for_it(
        self, rig: AdoptRig
    ) -> None:
        result = rig.adopt("--dry-run")

        assert (result.status, result.err) == (EXIT_OK, "")
        [shot_line] = [line for line in result.out.splitlines() if line.startswith("  shot")]
        assert "call r1; the call of the redraw shot-redraw1" in shot_line
        assert "unjudged" not in shot_line

    def test_the_row_of_the_ledger_holds_the_redraw_and_the_plate_row_holds_none(
        self, rig: AdoptRig
    ) -> None:
        rig.adopt()

        [plate_row, shot_row] = rig.adopted()
        assert shot_row.text("tool_use_id") == "r1"
        assert shot_row.text("redraw_step") == "shot-redraw1"
        assert "fix_step" not in shot_row.fields
        assert "redraw_step" not in plate_row.fields

    def test_the_json_document_names_the_redraw_of_each_request(self, rig: AdoptRig) -> None:
        document = document_of(rig.adopt("--dry-run", "--json"))

        plate, shot = objects_at(document, "requests")
        assert (shot["call"], shot["redraw_step"], shot["fix_step"]) == ("r1", "shot-redraw1", None)
        assert (plate["call"], plate["redraw_step"]) == ("p1", None)

    def test_a_dry_run_writes_nothing(self, rig: AdoptRig) -> None:
        rig.adopt("--dry-run")

        assert rig.adopted() == []

    def test_a_second_run_says_where_the_adoption_came_from(self, rig: AdoptRig) -> None:
        rig.adopt()

        again = rig.adopt()

        assert "it is already adopted from r1/plan.json, redraw shot-redraw1" in again.out

    def test_a_redraw_nobody_passed_is_refused_and_nothing_is_written(
        self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        made = AdoptRig(make_file, ledger, put_rows)
        made.lay(
            old=redrawn_document(("shot-redraw1", "plate")),
            new=film_document(NEW_PLATE, NEW_SHOT),
        )
        made.put(*redrawn_run("shot-redraw1"))
        journal_rig.verdict(
            "s1", "redo", by="judge", reason=FLAGGED_SHOT, sha=SHOT_FILE_SHA, endpoint=FROM_IMAGES
        )

        result = made.adopt()

        assert "no picture of its chain in the old plan passed" in result.out
        assert [row.text("step_id") for row in made.adopted()] == ["plate"]


class TestWhatTheStatusShows:
    def test_the_text_says_which_redraw_the_call_came_from(self, rig: AdoptRig) -> None:
        rig.adopt()

        text = rig.status().out

        [shot_line] = [line for line in text.splitlines() if "shot" in line.split()[:1]]
        assert "adopted from r1/plan.json, redraw shot-redraw1" in shot_line
        [plate_line] = [line for line in text.splitlines() if "plate" in line.split()[:1]]
        assert "redraw" not in plate_line

    def test_the_json_carries_the_redraw_on_the_adoption(self, rig: AdoptRig) -> None:
        rig.adopt()

        [plate, shot] = objects_at(document_of(rig.status("--json")), "requests")

        [call] = [each for each in objects_at(shot, "calls") if each["tool_use_id"] == "r1"]
        assert object_at(call, "adopted")["redraw_step"] == "shot-redraw1"
        [plate_call_document] = objects_at(plate, "calls")
        assert object_at(plate_call_document, "adopted")["redraw_step"] is None


class TestAPlateFixedForTheRedraw:
    @pytest.fixture
    def fixed(
        self,
        make_file: MakeFile,
        ledger: Ledger,
        put_rows: PutRows,
        journal_rig: JournalRig,
    ) -> AdoptRig:
        made = AdoptRig(make_file, ledger, put_rows)
        made.lay(
            old=redrawn_document(("shot-redraw1", "plate-fix1"), fixed_plate=True),
            new=film_document(NEW_PLATE, NEW_SHOT),
        )
        made.put(*redrawn_run("shot-redraw1", fixed_plate=True, frames=[FIX1_URL]))
        journal_rig.verdict(
            "p1", "redo", by="judge", reason=FLAGGED, sha=PLATE_FILE_SHA, endpoint=PLATE
        )
        journal_rig.verdict("f1", "pass", by="judge", sha=FIX1_FILE_SHA, endpoint=EDIT_ENDPOINT)
        journal_rig.verdict(
            "s1", "redo", by="judge", reason=FLAGGED_SHOT, sha=SHOT_FILE_SHA, endpoint=FROM_IMAGES
        )
        journal_rig.verdict(
            "r1", "pass", by="judge", sha=REDRAW_SHAS["shot-redraw1"], endpoint=FROM_IMAGES
        )
        return made

    def test_the_plate_is_adopted_from_its_fix_and_the_shot_from_its_redraw_in_one_run(
        self, fixed: AdoptRig
    ) -> None:
        result = fixed.adopt()

        assert (result.status, result.err) == (EXIT_OK, "")
        [plate_row, shot_row] = fixed.adopted()
        assert (plate_row.text("tool_use_id"), plate_row.text("fix_step")) == ("f1", "plate-fix1")
        assert (shot_row.text("tool_use_id"), shot_row.text("redraw_step")) == (
            "r1",
            "shot-redraw1",
        )

    def test_the_new_plan_then_stands_as_made_with_both_takes(self, fixed: AdoptRig) -> None:
        fixed.adopt()

        [plate, shot] = objects_at(document_of(fixed.status("--json")), "requests")

        assert (plate["state"], shot["state"]) == ("verified", "verified")

    def test_leaving_the_plate_out_leaves_the_shot_without_its_picture(
        self, fixed: AdoptRig
    ) -> None:
        result = fixed.adopt("--step", "shot")

        assert "its input refers to plate, which has no result yet" in result.out
        assert fixed.adopted() == []
