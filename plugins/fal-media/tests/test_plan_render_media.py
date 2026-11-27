"""How a plan with local media is shown: the upload a request waits for, and the way to do it."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_media_plan_docs import PLATE_FORM, Uploads, sent_shot, shot
from fal_plan_docs import FROM_IMAGES, Call, plan_of, plate, shipped_estimator, status_for
from fal_upload_records_docs import FILE_URL
from falkit.plan_next import NextStep, Standing, choose, standings
from falkit.plan_render import (
    next_document,
    next_text,
    status_document,
    status_text,
    uploads_notice,
)
from falkit.plan_status import PlanStatus

WAITS = Standing("shot", "upload", "waits for an upload of @file:plate.png")


def waiting_status() -> PlanStatus:
    return status_for(plan_of(shot(PLATE_FORM)), media=Uploads({}))


class TestTheTextOfNext:
    def test_a_plan_that_only_waits_for_an_upload_says_so_and_how_to_do_it(self) -> None:
        result = NextStep("waiting", (WAITS,))

        assert next_text("plan.json", result) == (
            "nothing to run now; a request waits for the upload of a file\n"
            "  shot: waits for an upload of @file:plate.png\n"
            "to put the files of shot up: falkit media prepare plan.json --step shot\n"
        )

    def test_the_headline_of_a_waiting_job_stays_when_a_file_waits_beside_it(self) -> None:
        result = NextStep("waiting", (Standing("p2", "out", "job req-2 is still out"), WAITS))

        assert next_text("plan.json", result).splitlines()[0] == (
            "nothing to run now; a job is out, or a result waits for falkit fetch"
        )

    def test_the_headline_of_a_result_waiting_for_its_fetch_stays_too(self) -> None:
        awaiting = Standing("p3", "awaiting", "its result is not verified yet; run falkit fetch")

        result = NextStep("waiting", (awaiting, WAITS))

        assert (
            next_text("plan.json", result).splitlines()[0].startswith("nothing to run now; a job")
        )

    def test_each_request_that_waits_gets_its_own_command(self) -> None:
        second = Standing("other", "upload", "waits for an upload of @file:b.png")

        lines = next_text("plan.json", NextStep("waiting", (WAITS, second))).splitlines()

        assert lines[-2:] == [
            "to put the files of shot up: falkit media prepare plan.json --step shot",
            "to put the files of other up: falkit media prepare plan.json --step other",
        ]

    @pytest.mark.parametrize(
        ("path", "as_typed"),
        [
            ("my plan.json", "'my plan.json'"),
            ("my\nplan.json", "'my plan.json'"),
            ("it's.json", "'it'\"'\"'s.json'"),
        ],
        ids=["space", "newline", "quote"],
    )
    def test_the_path_in_the_command_is_safe_to_paste(self, path: str, as_typed: str) -> None:
        shown = next_text(path, NextStep("waiting", (WAITS,)))

        assert shown.endswith(f"falkit media prepare {as_typed} --step shot\n")

    def test_a_step_id_with_a_space_is_quoted_and_a_control_character_cannot_steer_the_terminal(
        self,
    ) -> None:
        odd = Standing("a b\x1b[2J", "upload", "waits for an upload of @file:x.png")

        shown = next_text("plan.json", NextStep("waiting", (odd,)))

        assert shown.endswith(
            "to put the files of a b?[2J up: falkit media prepare plan.json --step 'a b?[2J'\n"
        )

    def test_no_command_is_suggested_for_a_plan_with_nothing_to_upload(self) -> None:
        result = NextStep("waiting", (Standing("p2", "out", "job req-2 is still out"),))

        assert "falkit media prepare" not in next_text("plan.json", result)

    def test_the_text_comes_out_of_a_real_status(self) -> None:
        status = waiting_status()

        shown = next_text("plan.json", choose(status, shipped_estimator()))

        assert shown.splitlines()[1] == "  shot: waits for an upload of @file:plate.png"


class TestTheDocumentOfNext:
    def test_the_standing_is_an_upload_with_the_forms_in_its_reason(self) -> None:
        status = waiting_status()

        document = next_document("plan.json", choose(status, shipped_estimator()))

        assert document["verdict"] == "waiting"
        assert document["standings"] == [
            {"id": "shot", "kind": "upload", "reason": "waits for an upload of @file:plate.png"}
        ]


class TestTheStatus:
    def test_the_summary_counts_the_requests_that_wait_for_an_upload(self) -> None:
        status = waiting_status()

        shown = status_text(status, standings(status))

        assert shown.splitlines()[1] == "1 waiting for an upload"

    def test_the_row_of_the_request_says_what_it_waits_for(self) -> None:
        status = waiting_status()

        shown = status_text(status, standings(status))

        assert "  shot  video   planned    waits for an upload of @file:plate.png\n" in shown

    def test_the_document_lists_the_forms_without_an_upload(self) -> None:
        status = waiting_status()

        document = status_document("plan.json", status, standings(status))

        requests = document["requests"]
        assert isinstance(requests, list)
        assert requests[0]["unrecorded"] == ["@file:plate.png"]

    def test_the_document_lists_nothing_once_the_file_is_uploaded(self) -> None:
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))
        status = status_for(plan_of(shot(PLATE_FORM)), call, media=Uploads({PLATE_FORM: FILE_URL}))

        document = status_document("plan.json", status, standings(status))

        requests = document["requests"]
        assert isinstance(requests, list)
        assert (requests[0]["unrecorded"], requests[0]["state"]) == ([], "verified")

    def test_a_plan_without_local_media_has_an_empty_list_for_every_request(self) -> None:
        status = status_for(plan_of(plate()))

        requests = status_document("plan.json", status, standings(status))["requests"]

        assert isinstance(requests, list)
        assert requests[0]["unrecorded"] == []

    def test_the_document_says_whether_the_upload_records_are_whole(self) -> None:
        status = waiting_status()

        whole = status_document("plan.json", status, standings(status))["uploads"]
        damaged = status_document(
            "plan.json", replace(status, uploads_intact=False), standings(status)
        )["uploads"]

        assert (whole, damaged) == ({"intact": True}, {"intact": False})


class TestTheNoticeOfDamagedRecords:
    def test_it_is_empty_while_the_records_are_whole(self) -> None:
        assert uploads_notice(waiting_status()) == ""

    def test_it_says_what_a_lost_line_costs(self) -> None:
        status = replace(waiting_status(), uploads_intact=False)

        assert uploads_notice(status) == (
            "falkit: warning: the upload records have a line that could not be read; "
            "a file on it looks not uploaded, and uploading it again "
            "gives its request a new input\n"
        )
