"""The plan adopt command: what it prints, what it writes, and what it leaves alone."""

from __future__ import annotations

import hashlib

import pytest
from fal_adopt_docs import (
    NEW_PLATE,
    NEW_PLATE_VALUES,
    NEW_SHOT,
    NEW_SHOT_VALUES,
    PLATE_FILE_SHA,
    REASON,
    SHOT_URL,
    SIX_FINGERS,
    AdoptRig,
    film_document,
    plate_call,
    shot_call,
    verdict,
)
from fal_ledger_cli_docs import file_bytes, object_at, objects_at
from fal_ledger_docs import PutRows
from fal_plan_cli_docs import PutRaw, document_of, run
from fal_plan_docs import FROM_IMAGES, LINK, Call, Json, MakeFile, plan, request, write_plan
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.config import SHA_SHOWN
from falkit.ledger import Ledger
from falkit.request_hash import input_sha256
from falkit.upload_records import UploadRecords

OLD_RUN = (plate_call(), shot_call())


@pytest.fixture
def rig(make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> AdoptRig:
    """Two exports of one film in the test folder, and the ledger of the first one's calls."""
    made = AdoptRig(make_file, ledger, put_rows)
    made.put(*OLD_RUN)
    return made


class TestWhatItPrints:
    def test_a_dry_run_lists_every_request_and_closes_with_the_count(self, rig: AdoptRig) -> None:
        result = rig.adopt("--dry-run")

        assert (result.status, result.err) == (EXIT_OK, "")
        head, plate_line, shot_line, closing = result.out.splitlines()
        old_sha = hashlib.sha256(rig.old_file.read_bytes()).hexdigest()
        assert head == (
            f"plan demo from r1/plan.json (plan demo, sha256 {old_sha[:SHA_SHOWN]}): {REASON}"
        )
        assert plate_line.startswith("  plate  adopted  call p1; prompt 4 -> 9 words")
        assert shot_line.startswith("  shot   adopted  call s1; prompt 5 -> 9 words")
        assert "unjudged: nobody has looked at the old file" in plate_line
        assert closing == "adopted 2, refused 0, skipped 0; dry run, nothing written"

    def test_two_plans_with_other_ids_are_each_named_in_the_document(self, rig: AdoptRig) -> None:
        rig.lay(new=film_document(NEW_PLATE, NEW_SHOT, plan_id="next-film"))

        document = document_of(rig.adopt("--dry-run", "--json"))

        assert (document["plan_id"], document["from_plan_id"]) == ("next-film", "demo")

    def test_the_document_of_a_real_run_counts_the_rows_it_wrote(self, rig: AdoptRig) -> None:
        document = document_of(rig.adopt("--json"))

        assert (document["dry_run"], document["written"]) == (False, 2)

    def test_the_document_tells_how_the_ledger_is_damaged(
        self, rig: AdoptRig, put_raw: PutRaw
    ) -> None:
        put_raw(b"not a row\n")
        put_raw(b'{"v":1,')

        document = document_of(rig.adopt("--dry-run", "--json"))

        assert document["ledger"] == {"damaged_lines": 1, "cut_off_row": True}

    def test_a_real_run_says_how_many_rows_it_wrote(self, rig: AdoptRig) -> None:
        result = rig.adopt()

        assert result.out.splitlines()[-1] == (
            "adopted 2, refused 0, skipped 0; 2 row(s) written to the ledger"
        )

    def test_a_refusal_and_a_skip_say_why(self, rig: AdoptRig) -> None:
        rig.put(extra=[verdict("p1", PLATE_FILE_SHA, "redo", SIX_FINGERS)])

        result = rig.adopt("--dry-run")

        lines = result.out.splitlines()
        assert f"  plate  refused  the old take was judged redo: {SIX_FINGERS}" in lines
        assert "  shot   refused  its input refers to plate, which has no result yet" in lines
        assert lines[-1] == "adopted 0, refused 2, skipped 0; dry run, nothing written"

    def test_the_run_ends_well_although_requests_were_refused(self, rig: AdoptRig) -> None:
        rig.put(extra=[verdict("p1", PLATE_FILE_SHA, "redo", SIX_FINGERS)])

        assert rig.adopt().status == EXIT_OK

    def test_the_json_document_has_the_plan_the_file_the_counts_and_every_request(
        self, rig: AdoptRig
    ) -> None:
        document = document_of(rig.adopt("--dry-run", "--json"))

        assert document["plan"] == str(rig.new_file)
        assert document["plan_id"] == "demo"
        assert document["from_plan_id"] == "demo"
        assert document["from_file"] == "r1/plan.json"
        assert document["from_file_sha256"] == hashlib.sha256(rig.old_file.read_bytes()).hexdigest()
        assert document["reason"] == REASON
        assert (document["dry_run"], document["written"]) == (True, 0)
        assert document["counts"] == {"adopted": 2, "refused": 0, "skipped": 0}
        assert document["ledger"] == {"damaged_lines": 0, "cut_off_row": False}
        [first, second] = objects_at(document, "requests")
        assert first == {
            "id": "plate",
            "outcome": "adopted",
            "why": "",
            "call": "p1",
            "fix_step": None,
            "redraw_step": None,
            "input_sha256": input_sha256(NEW_PLATE_VALUES),
            "prompt_words": {"before": 4, "after": 9},
            "unjudged": True,
        }
        assert second["input_sha256"] == input_sha256(NEW_SHOT_VALUES)


class TestWhatItWrites:
    def test_a_dry_run_leaves_the_ledger_as_it_was(self, rig: AdoptRig, ledger: Ledger) -> None:
        before = file_bytes(ledger)

        rig.adopt("--dry-run")

        assert file_bytes(ledger) == before

    def test_each_adoption_is_one_row_with_everything_it_rests_on(self, rig: AdoptRig) -> None:
        rig.adopt()

        [plate_row, shot_row] = rig.adopted()
        assert dict(plate_row.fields) == {
            "tool_use_id": "p1",
            "plan_id": "demo",
            "step_id": "plate",
            "input_sha256": input_sha256(NEW_PLATE_VALUES),
            "from_plan_id": "demo",
            "from_file_sha256": hashlib.sha256(rig.old_file.read_bytes()).hexdigest(),
            "from_file": "r1/plan.json",
            "reason": REASON,
        }
        assert shot_row.text("tool_use_id") == "s1"

    def test_the_row_names_the_plan_it_is_for_and_the_folder_and_file_it_comes_from(
        self, rig: AdoptRig, make_file: MakeFile
    ) -> None:
        rig.old_file = write_plan(make_file, film_document(), "older/first.json")
        rig.lay(new=film_document(NEW_PLATE, NEW_SHOT, plan_id="next-film"))

        rig.adopt()

        [plate_row, _shot_row] = rig.adopted()
        assert plate_row.text("plan_id") == "next-film"
        assert plate_row.text("from_plan_id") == "demo"
        assert plate_row.text("from_file") == "older/first.json"

    def test_a_second_run_writes_nothing_and_says_the_requests_are_adopted_already(
        self, rig: AdoptRig, ledger: Ledger
    ) -> None:
        rig.adopt()
        before = file_bytes(ledger)

        again = rig.adopt()

        assert file_bytes(ledger) == before
        assert again.out.splitlines()[-1] == (
            "adopted 0, refused 0, skipped 2; 0 row(s) written to the ledger"
        )
        assert "it is already adopted from r1/plan.json" in again.out

    def test_every_request_named_with_step_is_looked_at(self, rig: AdoptRig) -> None:
        result = rig.adopt("--step", "plate", "--step", "shot")

        assert [row.text("step_id") for row in rig.adopted()] == ["plate", "shot"]
        assert result.out.splitlines()[-1].startswith("adopted 2, refused 0, skipped 0")

    def test_only_the_named_requests_are_adopted(self, rig: AdoptRig) -> None:
        result = rig.adopt("--step", "plate")

        assert [row.text("step_id") for row in rig.adopted()] == ["plate"]
        assert result.out.splitlines()[-1].startswith("adopted 1, refused 0, skipped 0")

    def test_a_request_left_out_keeps_the_ones_that_wait_for_it_refused(
        self, rig: AdoptRig
    ) -> None:
        result = rig.adopt("--step", "shot")

        assert rig.adopted() == []
        assert "its input refers to plate, which has no result yet" in result.out

    def test_a_second_pass_for_the_rest_adopts_what_the_first_one_left(self, rig: AdoptRig) -> None:
        rig.adopt("--step", "plate")

        rig.adopt("--step", "shot")

        assert [row.text("step_id") for row in rig.adopted()] == ["plate", "shot"]

    def test_an_adoption_ends_when_the_request_changes_after_it(self, rig: AdoptRig) -> None:
        rig.adopt()
        rig.lay(new=film_document(NEW_PLATE, NEW_SHOT, shot_input={"duration": "8"}))

        status = rig.status("--json")

        states = {item["id"]: item["state"] for item in objects_at(document_of(status), "requests")}
        assert states == {"plate": "verified", "shot": "planned"}


class TestAPlanWithLocalFiles:
    def test_each_plan_is_read_with_the_uploads_of_its_own_files(
        self,
        rig: AdoptRig,
        make_file: MakeFile,
        upload_records: UploadRecords,
        put_rows: PutRows,
    ) -> None:
        sent: Json = {"duration": "4", "image_urls": [FILE_URL], "end_user_id": "shot-a1"}
        made = Call("u1", FROM_IMAGES, {**sent, "prompt": "old"}, url=SHOT_URL)
        put_rows(*made.rows())
        upload_file(upload_records, make_file("r1/old.png", b"the plate"))
        rig.lay(old=_local_shot("old.png", "old"), new=_local_shot("new.png", "new"))
        make_file("r2/new.png", b"the plate")

        result = rig.adopt("--dry-run", "--step", "shot")

        assert result.out.splitlines()[-1].startswith("adopted 1, refused 0, skipped 0")


def _local_shot(file: str, prompt: str) -> Json:
    fields: Json = {"duration": "4", "image_urls": [f"@file:{file}"], "prompt": prompt}
    return plan(request(id="shot", endpoint=FROM_IMAGES, input=fields))


class TestAdoptingAgain:
    def test_a_request_reworded_after_an_adoption_is_adopted_again_beside_the_old_row(
        self, rig: AdoptRig
    ) -> None:
        rig.adopt()
        rig.lay(new=film_document(NEW_PLATE + " at noon", NEW_SHOT + " in the wind"))

        result = rig.adopt()

        assert result.out.splitlines()[-1].startswith("adopted 2, refused 0, skipped 0")
        assert len(rig.adopted()) == 4
        assert "2 verified" in rig.status().out


class TestWhatTheNewPlanSaysAfterwards:
    def test_status_shows_the_requests_as_verified_and_adopted(self, rig: AdoptRig) -> None:
        rig.adopt()

        result = rig.status()

        assert "2 verified" in result.out
        assert "adopted from r1/plan.json" in result.out

    def test_the_old_plan_reads_as_it_did_before_the_adoption(self, rig: AdoptRig) -> None:
        before = run(rig.command, "status", str(rig.old_file)).out
        rig.adopt()

        after = run(rig.command, "status", str(rig.old_file)).out

        assert after == before
        assert "adopted from" not in after

    def test_status_before_the_run_shows_them_as_planned(self, rig: AdoptRig) -> None:
        result = rig.status()

        assert "adopted from" not in result.out

    def test_the_json_status_marks_the_call_with_the_adoption(self, rig: AdoptRig) -> None:
        rig.adopt()

        [plate, _shot] = objects_at(document_of(rig.status("--json")), "requests")
        [call] = objects_at(plate, "calls")

        adopted = object_at(call, "adopted")
        assert adopted["from_file"] == "r1/plan.json"
        assert adopted["from_plan_id"] == "demo"
        assert adopted["reason"] == REASON
        assert (adopted["fix_step"], adopted["redraw_step"]) == (None, None)
        assert adopted["from_file_sha256"] == hashlib.sha256(rig.old_file.read_bytes()).hexdigest()
        assert adopted["adopted_at"] == "2026-10-24T12:00Z"

    def test_a_new_take_of_an_adopted_request_repeats_no_call(self, rig: AdoptRig) -> None:
        rig.adopt("--step", "plate")

        offered = object_at(document_of(rig.next("--step", "plate", "--json")), "request")
        control = run(rig.command, "next", str(rig.old_file), "--step", "plate", "--json")

        assert offered["repeats"] is False
        assert object_at(document_of(control), "request")["repeats"] is True

    def test_next_offers_the_request_that_waited_for_an_adopted_one(self, rig: AdoptRig) -> None:
        rig.adopt("--step", "plate")

        offered = object_at(document_of(rig.next("--json")), "request")

        assert offered["id"] == "shot"
        assert object_at(offered, "input")["image_urls"] == [LINK]

    def test_next_finds_everything_done_where_everything_is_adopted(self, rig: AdoptRig) -> None:
        rig.adopt()

        result = rig.next()

        assert (result.status, result.out) == (
            EXIT_OK,
            "every request is verified (2 request(s))\n",
        )


class TestWhenTheCommandCannotRun:
    def test_the_same_file_twice_is_a_usage_error(self, rig: AdoptRig) -> None:
        result = rig.adopt(new=rig.old_file)

        assert result.status == EXIT_USAGE
        assert "both the new and the old plan" in result.err

    def test_the_same_file_under_another_spelling_is_the_same_file(self, rig: AdoptRig) -> None:
        folder = rig.old_file.parent
        spelled = folder / ".." / folder.name / rig.old_file.name

        result = rig.adopt(new=spelled)

        assert result.status == EXIT_USAGE
        assert rig.adopted() == []

    def test_a_request_the_new_plan_does_not_have_is_named_with_the_ones_it_has(
        self, rig: AdoptRig
    ) -> None:
        result = rig.adopt("--step", "ghost")

        assert result.status == EXIT_USAGE
        assert "no request 'ghost'" in result.err
        assert "plate, shot" in result.err

    def test_a_plan_that_breaks_the_contract_ends_the_run_and_names_the_problem(
        self, rig: AdoptRig, make_file: MakeFile, ledger: Ledger
    ) -> None:
        broken = write_plan(make_file, {"plan_id": "demo"}, "r3/plan.json")
        before = file_bytes(ledger)

        result = rig.adopt(new=broken)

        assert result.status == EXIT_FAILED
        assert str(broken) in result.err
        assert file_bytes(ledger) == before

    def test_a_plan_file_that_is_not_json_ends_the_run_and_is_named(
        self, rig: AdoptRig, make_file: MakeFile
    ) -> None:
        garbled = make_file("r5/plan.json", "{ not json")

        result = rig.adopt(new=garbled)

        assert result.status == EXIT_FAILED
        assert str(garbled) in result.err

    def test_a_broken_old_plan_ends_the_run_too(self, rig: AdoptRig, make_file: MakeFile) -> None:
        rig.old_file = write_plan(make_file, {"plan_id": "demo"}, "r0/plan.json")

        assert rig.adopt().status == EXIT_FAILED

    def test_a_missing_file_is_an_error_not_a_trace(self, rig: AdoptRig) -> None:
        rig.old_file = rig.old_file.parent / "gone.json"

        result = rig.adopt()

        assert result.status != EXIT_OK
        assert "Traceback" not in result.err

    def test_a_request_order_the_walk_cannot_follow_ends_the_run(
        self, rig: AdoptRig, make_file: MakeFile
    ) -> None:
        backwards = film_document(NEW_PLATE, NEW_SHOT)
        objects_at(backwards, "requests").reverse()
        late = write_plan(make_file, backwards, "r4/plan.json")

        assert rig.adopt(new=late).status == EXIT_FAILED

    def test_a_damaged_ledger_stops_a_real_run_before_it_writes(
        self, rig: AdoptRig, put_raw: PutRaw, ledger: Ledger
    ) -> None:
        put_raw(b"not a row\n")
        before = file_bytes(ledger)

        result = rig.adopt()

        assert result.status == EXIT_REFUSED
        assert file_bytes(ledger) == before

    def test_a_damaged_ledger_does_not_stop_a_dry_run_but_is_said(
        self, rig: AdoptRig, put_raw: PutRaw
    ) -> None:
        put_raw(b"not a row\n")

        result = rig.adopt("--dry-run")

        assert result.status == EXIT_OK
        assert "damaged" in result.err
