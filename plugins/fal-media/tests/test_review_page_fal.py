"""The attempts, the money and the needs of the fal section: what each says of the ledger."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fal_cmd_docs import run
from fal_contract_docs import as_object
from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_ledger_docs import NOON, PutRaw, PutRows, event
from fal_ledger_export_docs import file_record, with_files
from fal_media_check_docs import ProbeByName
from fal_page_docs import (
    Film,
    Opened,
    PageRig,
    estimated_total,
    harbour_film,
    harbour_requests,
    turned_away,
    verdict_row,
)
from fal_plan_cli_docs import TODAY
from fal_plan_docs import CLIP, Call, Json, MakeFile, request, shipped_models
from falkit.command import EXIT_OK
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_pick import PICK_TOPIC
from falkit.metrics_file import Method, metrics_path, read_metrics, record_metrics
from falkit.plan_sources import PlanSources
from falkit.review_page_cli import ReviewPageCommand

EXPLAINED = "The input was flagged by the content checker."
TIMED_OUT = "Timed out after 600 s in the queue."


METHOD = (Method("auraface", "glintr100.onnx a7933ea53301"), Method("opencv", "5.0.0"))


def measured(call: Call, *similarities: float) -> Json:
    """Mara's face measured in the call's file, once for each similarity given in turn."""
    faces: list[object] = [
        {"person": "Mara", "readable": True, "similarity": {"median": value, "min": value}}
        for value in similarities
    ]
    assert call.file_sha256 is not None
    record_metrics(Path(call.file_path), call.file_sha256, {"faces": faces}, METHOD)
    return {"faces": faces, "method": [each.as_document() for each in METHOD]}


def picked(film: Film, named: Call, other: Call, /, **changes: object) -> Event:
    """The ledger row of a pick of `named` over `other` at s01 that the user applied."""
    fields: dict[str, object] = {
        "plan_id": json.loads(film.plan_file.read_text(encoding="utf-8"))["plan_id"],
        "step_id": "s01",
        "sheets": ["sheet-1", "sheet-2"],
        "take": named.tool_use_id,
        "sha256": named.file_sha256,
        "over": [other.tool_use_id],
        "both_orders": True,
        "applied": True,
        "why": "The gull crosses the frame.",
        "by": "user",
    }
    return event("note", NOON - 60, topic=PICK_TOPIC, **(fields | changes))


def pick_at(film: Film, n: int) -> Json:
    """The pick the section shows on take `n` of s01."""
    return as_object(film.attempt("s01", n)["pick"], "a pick")


def written(page: PageRig, film: Film, *more: str) -> None:
    result = page.write(film, *more)
    assert (result.status, result.err) == (EXIT_OK, "")


class TestAnAttemptIsOneCall:
    def test_a_refused_try_and_its_verified_retake_are_the_first_and_the_second(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        refused = film.call("s02", 1, "refused", minute=1)
        retake = film.call("s02", 2, "verified", minute=2)
        put_rows(*turned_away(refused, EXPLAINED), *retake.rows())

        written(page, film)

        first, second = film.attempt("s02", 1), film.attempt("s02", 2)
        assert (first["state"], first["chosen"], first["reason"]) == ("refused", False, EXPLAINED)
        assert (second["state"], second["chosen"]) == ("verified", True)

    def test_the_numbers_count_every_call_of_the_request_whatever_became_of_it(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        calls = [
            film.call("s01", 1, "failed", minute=1),
            film.call("s01", 2, "refused", minute=2),
            film.call("s01", 3, "verified", minute=3),
        ]
        put_rows(*[row for each in calls for row in each.rows()])

        written(page, film)

        assert [(each["n"], each["state"]) for each in film.attempts()] == [
            (1, "failed"),
            (2, "refused"),
            (3, "verified"),
        ]

    def test_the_calls_come_in_the_order_they_were_made_across_the_requests(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        calls = [
            film.call("s02", 1, minute=1),
            film.call("harbour-plate", 1, minute=2),
            film.call("s01", 1, minute=3),
            film.call("s02", 2, minute=4),
        ]
        put_rows(*[row for each in reversed(calls) for row in each.rows()])

        written(page, film)

        assert [(each["step"], each["n"]) for each in film.attempts()] == [
            ("s02", 1),
            ("harbour-plate", 1),
            ("s01", 1),
            ("s02", 2),
        ]

    def test_a_request_nobody_called_has_no_attempt(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        written(page, film)

        assert [each["step"] for each in film.attempts()] == ["s01"]

    def test_a_call_that_matches_no_request_is_not_an_attempt(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        stray = Call("toolu_stray", CLIP, {"duration": "9"}, "verified", started=100.0)
        put_rows(*stray.rows(), *film.call("s01", 1).rows())

        written(page, film)

        assert [each["step"] for each in film.attempts()] == ["s01"]

    def test_a_call_sent_with_an_edited_input_is_listed_but_stands_for_nothing(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        edited = replace(
            film.call("s01", 1, "verified", minute=1),
            payload={"duration": "5", "end_user_id": "s01-a1"},
        )
        put_rows(*edited.rows())

        written(page, film)

        [only] = film.attempts()
        assert (only["step"], only["n"], only["chosen"]) == ("s01", 1, False)

    def test_the_shot_and_the_asset_are_the_links_of_the_request(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("harbour-plate", 1).rows(), *film.call("s01", 1).rows())
        put_rows(*film.call("narration_s01", 1).rows())

        written(page, film)

        plate, shot, voice = (
            film.attempt("harbour-plate", 1),
            film.attempt("s01", 1),
            film.attempt("narration_s01", 1),
        )
        assert (plate["kind"], plate["asset"], "shot" in plate) == ("image", "harbour-plate", False)
        assert (shot["kind"], shot["shot"], "asset" in shot) == ("video", "s01", False)
        assert (voice["kind"], "shot" in voice, "asset" in voice) == ("speech", False, False)

    def test_the_endpoint_and_the_time_are_those_of_the_call(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, minute=3).rows())

        written(page, film)

        attempt = film.attempt("s01", 1)
        assert attempt["endpoint"] == CLIP
        assert attempt["at"] == "2026-10-24T10:03:00Z"


class TestWhichTakeStands:
    def test_a_verified_take_nothing_beats_is_the_one_chosen(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, "verified").rows())

        written(page, film)

        assert film.attempt("s01", 1)["chosen"] is True

    def test_a_newer_completed_take_is_not_chosen_over_a_verified_one(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, "verified", minute=1).rows())
        put_rows(*film.call("s01", 2, "completed", minute=2).rows())

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [True, False]

    def test_a_fetched_take_stands_until_a_verified_one_comes(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, "fetched", minute=1).rows())
        put_rows(*film.call("s01", 2, "completed", minute=2).rows())

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [True, False]

    def test_a_job_still_out_is_chosen_nowhere(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s03", 1, "pending").rows())

        written(page, film)

        assert film.attempt("s03", 1)["chosen"] is False

    def test_a_request_with_only_losses_has_no_chosen_take(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, "failed", minute=1).rows())
        put_rows(*film.call("s01", 2, "refused", minute=2).rows())

        written(page, film)

        assert [each["chosen"] for each in film.attempts()] == [False, False]

    def test_each_request_has_at_most_one_chosen_take(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, "verified", minute=1).rows())
        put_rows(*film.call("s01", 2, "verified", minute=2).rows())
        put_rows(*film.call("s02", 1, "verified", minute=3).rows())

        written(page, film)

        chosen = [(each["step"], each["n"]) for each in film.attempts() if each["chosen"]]
        assert chosen == [("s01", 2), ("s02", 1)]

    def test_a_take_sent_back_does_not_stand_while_the_retake_is_out(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        sent_back = film.call("s03", 1, "verified", minute=1)
        put_rows(*sent_back.rows(), verdict_row(sent_back, "redo", "The boat is red."))
        put_rows(*film.call("s03", 2, "pending", minute=2).rows())

        written(page, film)

        assert [film.attempt("s03", n)["chosen"] for n in (1, 2)] == [False, False]

    def test_an_earlier_take_that_passed_stands_when_a_later_one_was_sent_back(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        kept, sent_back = film.call("s03", 1, "fetched", minute=1), film.call("s03", 2, minute=2)
        put_rows(*kept.rows(), verdict_row(kept, "pass"))
        put_rows(*sent_back.rows(), verdict_row(sent_back, "redo", "The boat is red."))

        written(page, film)

        assert [film.attempt("s03", n)["chosen"] for n in (1, 2)] == [True, False]


class TestAPick:
    @pytest.fixture
    def two_passed(self, film: Film, put_rows: PutRows) -> tuple[Call, Call]:
        older, newer = film.call("s01", 1, minute=1), film.call("s01", 2, minute=2)
        for each in (older, newer):
            put_rows(*each.rows(), verdict_row(each, "pass"))
        return older, newer

    def test_a_pick_the_user_applied_chooses_the_older_take(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        put_rows(picked(film, *two_passed))

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [True, False]
        assert film.attempt("s01", 1)["pick"] == {
            "over": [2],
            "both_orders": True,
            "applied": True,
            "why": "The gull crosses the frame.",
        }
        assert "pick" not in film.attempt("s01", 2)

    def test_a_keep_of_the_only_take_is_shown_with_no_take_it_beat(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        put_rows(picked(film, two_passed[0], two_passed[1], over=[], sheets=[]))

        written(page, film)

        assert film.attempt("s01", 1)["pick"] == {
            "over": [],
            "both_orders": True,
            "applied": True,
            "why": "The gull crosses the frame.",
        }

    def test_an_offered_pick_is_shown_and_chooses_nothing(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        put_rows(picked(film, *two_passed, applied=False, by="agent"))

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [False, True]
        assert pick_at(film, 1)["applied"] is False

    def test_a_take_named_in_one_order_only_is_shown_as_such(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        older, newer = two_passed
        put_rows(picked(film, newer, older, both_orders=False, applied=False, by="agent"))

        written(page, film)

        assert pick_at(film, 2)["over"] == [1]
        assert pick_at(film, 2)["both_orders"] is False

    def test_no_pick_out_of_the_two_orders_marks_no_attempt(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        none: dict[str, object] = {"take": None, "sha256": None, "over": [], "both_orders": False}
        put_rows(picked(film, *two_passed, **none, applied=False, by="agent"))

        written(page, film)

        assert ["pick" in each for each in film.attempts()] == [False, False]
        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [False, True]

    def test_a_picked_take_sent_back_since_is_not_chosen(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        older, _ = two_passed
        put_rows(picked(film, *two_passed), verdict_row(older, "redo", "The gull is gone."))

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [False, True]

    def test_a_pick_of_other_bytes_chooses_nothing(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        put_rows(picked(film, *two_passed, sha256="d" * 64))

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [False, True]

    def test_a_pick_over_a_take_the_section_does_not_list_is_not_shown(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        older, newer = two_passed
        put_rows(picked(film, older, replace(newer, tool_use_id="toolu_gone"), applied=False))

        written(page, film)

        assert ["pick" in each for each in film.attempts()] == [False, False]

    def test_a_pick_of_another_plan_is_not_read(
        self, page: PageRig, film: Film, put_rows: PutRows, two_passed: tuple[Call, Call]
    ) -> None:
        put_rows(picked(film, *two_passed, plan_id="another-plan"))

        written(page, film)

        assert [film.attempt("s01", n)["chosen"] for n in (1, 2)] == [False, True]
        assert ["pick" in each for each in film.attempts()] == [False, False]


class TestTheVerdict:
    def test_a_redo_is_a_failed_review_with_its_reason(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s03", 1)
        put_rows(*call.rows(), verdict_row(call, "redo", "The boat is red in the last second."))

        written(page, film)

        assert film.attempt("s03", 1)["verdict"] == {
            "ok": False,
            "text": "The boat is red in the last second.",
        }

    def test_a_pass_is_a_passed_review_and_keeps_a_remark(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows(), verdict_row(call, "pass", "The mist clears as asked."))

        written(page, film)

        assert film.attempt("s01", 1)["verdict"] == {
            "ok": True,
            "text": "The mist clears as asked.",
        }

    def test_a_pass_with_no_remark_still_says_something(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows(), verdict_row(call, "pass"))

        written(page, film)

        verdict = film.attempt("s01", 1)["verdict"]
        assert isinstance(verdict, dict)
        assert verdict["ok"] is True
        assert verdict["text"]

    def test_the_latest_verdict_on_a_file_is_the_one_shown(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows(), verdict_row(call, "redo", "Six fingers."))
        put_rows(verdict_row(call, "pass", "Fixed by a crop."))

        written(page, film)

        assert film.attempt("s01", 1)["verdict"] == {"ok": True, "text": "Fixed by a crop."}

    def test_a_file_nobody_judged_has_no_verdict(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        written(page, film)

        assert "verdict" not in film.attempt("s01", 1)

    def test_a_verdict_on_other_bytes_is_not_borrowed(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        elsewhere = replace(film.call("s01", 1), file_sha256="e" * 64)
        put_rows(*call.rows(), verdict_row(elsewhere, "redo", "Not these bytes."))

        written(page, film)

        assert "verdict" not in film.attempt("s01", 1)


class TestWhyACallLost:
    def test_a_failed_call_says_why_as_the_ledger_has_it(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        error = {"kind": "timeout", "message_redacted": TIMED_OUT}
        failed = replace(film.call("s03", 1, "failed"), error=error)
        put_rows(*failed.rows())

        written(page, film)

        attempt = film.attempt("s03", 1)
        assert (attempt["state"], attempt["reason"], attempt["chosen"]) == (
            "failed",
            TIMED_OUT,
            False,
        )
        assert "file" not in attempt

    def test_text_that_is_not_ascii_reaches_the_page_as_written(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        message = "Кадр отклонён: «дым» над причалом"
        error = {"kind": "content_policy", "message_redacted": message}
        failed = replace(film.call("s03", 1, "refused"), error=error)
        put_rows(*failed.rows())

        written(page, film)

        assert film.attempt("s03", 1)["reason"] == message
        assert message in film.data_file.read_text(encoding="utf-8")

    def test_a_call_with_no_message_has_no_reason(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s03", 1, "failed").rows())

        written(page, film)

        assert "reason" not in film.attempt("s03", 1)

    def test_an_orphan_gives_the_reason_falkit_has_for_it(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s03", 1, "orphaned").rows())

        written(page, film)

        attempt = film.attempt("s03", 1)
        assert attempt["state"] == "orphaned"
        assert attempt["reason"]


class TestMoney:
    def test_a_charged_call_shows_its_charge_and_a_turned_away_one_nothing(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        turned = film.call("s02", 1, "refused", minute=1)
        put_rows(*turned_away(turned, EXPLAINED))
        put_rows(*replace(film.call("s02", 2, "verified", minute=2), charged_usd=0.48).rows())

        written(page, film)

        assert [film.attempt("s02", n)["usd"] for n in (1, 2)] == [0.0, 0.48]

    def test_a_job_still_out_shows_the_worst_case_held_for_it(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*replace(film.call("s03", 1, "pending"), reserved_usd=0.5).rows())

        written(page, film)

        assert film.attempt("s03", 1)["usd"] == 0.5

    def test_the_plan_spent_what_is_charged_plus_what_is_held(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*replace(film.call("s01", 1, "verified", minute=1), charged_usd=0.48).rows())
        put_rows(*replace(film.call("s03", 1, "pending", minute=2), reserved_usd=0.5).rows())
        put_rows(
            *replace(film.call("harbour-plate", 1, "verified", minute=3), charged_usd=0.15).rows()
        )

        written(page, film)

        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        assert plan_part["spent_usd"] == 1.13

    def test_the_spent_money_is_the_sum_the_attempts_add_up_to(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*replace(film.call("s01", 1, "verified", minute=1), charged_usd=0.48).rows())
        put_rows(*replace(film.call("s01", 2, "pending", minute=2), reserved_usd=0.5).rows())

        written(page, film)

        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        added = round(sum(float(str(each["usd"])) for each in film.attempts()), 2)
        assert plan_part["spent_usd"] == added

    def test_no_spend_is_zero(self, page: PageRig, film: Film) -> None:
        written(page, film)

        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        assert plan_part["spent_usd"] == 0
        assert film.attempts() == []

    def test_the_estimate_is_the_total_that_falkit_estimate_gives_the_plan(
        self, page: PageRig, film: Film
    ) -> None:
        written(page, film)

        totals = estimated_total(film)
        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        assert plan_part["estimate_usd"] == totals["expected_usd"]
        assert totals["unpriced"] == 0


class TestFilesAndLinks:
    def test_a_file_is_linked_from_the_review_folder_with_forward_slashes(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        written(page, film)

        assert film.attempt("s01", 1)["file"] == "../media/takes/s01/s01-t1.mp4"
        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        assert plan_part["file"] == "../drama/export/r1/plan.json"

    def test_the_last_frame_beside_a_video_is_linked_when_it_is_there(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, minute=1).rows(), *film.call("s02", 1, minute=2).rows())
        (film.folder / "media/takes/s01/s01-t1.last.png").write_bytes(b"png")

        written(page, film)

        assert film.attempt("s01", 1)["last_frame"] == "../media/takes/s01/s01-t1.last.png"
        assert "last_frame" not in film.attempt("s02", 1)

    def test_a_file_outside_the_film_is_linked_by_the_way_up_to_it(
        self, page: PageRig, film: Film, put_rows: PutRows, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "other" / "s01-t1.mp4"
        elsewhere.parent.mkdir()
        elsewhere.write_bytes(b"clip")
        put_rows(*replace(film.call("s01", 1), file_path=str(elsewhere)).rows())

        written(page, film)

        link = film.attempt("s01", 1)["file"]
        assert isinstance(link, str)
        assert "\\" not in link
        assert (film.review / link).resolve() == elsewhere.resolve()

    def test_a_call_that_is_not_fetched_yet_has_no_file_and_no_need(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, "completed").rows()[:-1])

        written(page, film)

        assert "file" not in film.attempt("s01", 1)
        assert film.needs() == []

    def test_a_call_with_two_files_shows_the_first_and_says_so(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        second = film.folder / "media/plates/harbour-plate-t1-2.png"
        second.write_bytes(b"second")
        records = [
            file_record(path=call.file_path, sha256=call.file_sha256),
            file_record(path=str(second), sha256="f" * 64),
        ]
        put_rows(*with_files(call.rows(), records))

        written(page, film)

        assert film.attempt("harbour-plate", 1)["file"] == "../media/plates/harbour-plate-t1.png"
        assert [need["level"] for need in film.needs()] == ["note"]

    def test_a_file_the_ledger_records_without_a_place_is_not_linked(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*replace(film.call("s01", 1), file_path="out").rows())

        written(page, film)

        assert "file" not in film.attempt("s01", 1)
        assert [need["level"] for need in film.needs()] == ["error"]


class TestWhatTheWriterAddsToTheNeeds:
    def test_a_fetched_file_missing_on_disk_is_left_out_and_asked_for(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())
        (film.folder / "media/takes/s01/s01-t1.mp4").unlink()

        written(page, film)

        assert "file" not in film.attempt("s01", 1)
        [need] = film.needs()
        assert need["level"] == "error"
        assert need["shot"] == "s01"
        assert "../media/takes/s01/s01-t1.mp4" in str(need["text"])

    def test_a_file_missing_from_a_take_nothing_stands_on_is_only_a_note(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, minute=1).rows(), *film.call("s01", 2, minute=2).rows())
        (film.folder / "media/takes/s01/s01-t1.mp4").unlink()

        written(page, film)

        [need] = film.needs()
        assert need["level"] == "note"

    def test_a_missing_file_does_not_take_the_verdict_away(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows(), verdict_row(call, "pass", "Clean."))
        (film.folder / "media/takes/s01/s01-t1.mp4").unlink()

        written(page, film)

        assert film.attempt("s01", 1)["verdict"] == {"ok": True, "text": "Clean."}

    def test_a_film_that_is_whole_asks_for_nothing(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows(), *film.call("harbour-plate", 1, minute=1).rows())

        written(page, film)

        assert film.needs() == []

    def test_the_most_serious_need_comes_first(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, minute=1).rows(), *film.call("s01", 2, minute=2).rows())
        put_rows(*film.call("s02", 1, minute=3).rows())
        (film.folder / "media/takes/s01/s01-t1.mp4").unlink()
        (film.folder / "media/takes/s02/s02-t1.mp4").unlink()

        written(page, film)

        assert [need["level"] for need in film.needs()] == ["error", "note"]

    def test_a_damaged_ledger_line_is_told_because_calls_may_be_missing(
        self, page: PageRig, film: Film, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(*film.call("s01", 1).rows())
        put_raw(b"this is not a ledger row\n")

        written(page, film)

        [need] = film.needs()
        assert need["level"] == "error"
        assert "damaged" in str(need["text"])

    def test_a_plan_that_cannot_be_fully_priced_has_no_estimate_and_says_so(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        unknown = request(id="odd", endpoint="fal-ai/not-priced-here", out="media/takes/odd")
        film = harbour_film(make_file, requests=[*harbour_requests(), unknown])

        written(page, film)

        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        assert "estimate_usd" not in plan_part
        [need] = film.needs()
        assert need["level"] == "note"
        assert "1 of 6" in str(need["text"])

    def test_a_lip_sync_of_local_files_is_priced_into_the_plan_total(
        self, ledger: Ledger, opened: Opened, make_file: MakeFile
    ) -> None:
        lips = request(
            id="lips",
            kind="video",
            endpoint="fal-ai/sync-lipsync/v2/pro",
            input={"video_url": "@file:take.mp4", "audio_url": "@file:line.wav"},
            out="media/takes/lips",
        )
        film = harbour_film(make_file, requests=[*harbour_requests(), lips])
        make_file(f"{film.plan_file.parent}/take.mp4", b"video")
        make_file(f"{film.plan_file.parent}/line.wav", b"sound")
        clip = probed(probe_document([video_stream(), audio_stream()], duration="5.000000"))
        line = probed(probe_document([audio_stream()], duration="4.000000"))
        sources = PlanSources(
            models=shipped_models,
            ledger=lambda: ledger,
            today=lambda: TODAY,
            runner=lambda: ProbeByName({"take.mp4": clip, "line.wav": line}),
        )
        command = ReviewPageCommand(sources, clock=lambda: NOON, opener=opened)

        run(command, "--plan", str(film.plan_file), "--no-open")

        plan_part = film.section()["plan"]
        assert isinstance(plan_part, dict)
        assert "estimate_usd" in plan_part


class TestMeasures:
    def test_an_attempt_shows_what_was_measured_in_its_file(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows())
        kept = measured(call, 0.62)

        written(page, film)

        assert film.attempt("s01", 1)["metrics"] == kept

    def test_the_drift_curve_runs_in_film_order_whenever_the_calls_were_made(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        calls = [film.call("s03", 1, minute=1), film.call("s01", 1, minute=2)]
        calls.append(film.call("s02", 1, minute=3))
        put_rows(*[row for each in calls for row in each.rows()])
        for call, similarity in zip(calls, (0.6, 0.62, 0.3), strict=True):
            measured(call, similarity)

        written(page, film)

        assert film.section()["drift"] == [
            {
                "person": "Mara",
                "points": [
                    {"step": "s01", "n": 1, "similarity": 0.62},
                    {"step": "s02", "n": 1, "similarity": 0.3, "outlier": True},
                    {"step": "s03", "n": 1, "similarity": 0.6},
                ],
            }
        ]

    def test_a_film_with_no_face_measured_has_no_drift(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        written(page, film)

        assert "drift" not in film.section()
        assert "metrics" not in film.attempt("s01", 1)

    def test_measures_of_other_bytes_are_not_shown(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows())
        faces: dict[str, object] = {"faces": []}
        record_metrics(Path(call.file_path), "b" * 64, faces, METHOD)

        written(page, film)

        assert "metrics" not in film.attempt("s01", 1)

    def test_a_metrics_file_that_cannot_be_read_is_asked_about(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s01", 1)
        put_rows(*call.rows())
        metrics_path(Path(call.file_path)).write_text("{", encoding="utf-8")

        written(page, film)

        assert "metrics" not in film.attempt("s01", 1)
        [need] = film.needs()
        assert (need["level"], need["shot"]) == ("warning", "s01")
        assert str(need["text"]).startswith("s01 t1: ")


def repeating(call: Call, sha256: str) -> None:
    """The prefilter's measures of the call's file, which may repeat the take of these bytes."""
    assert call.file_sha256 is not None
    values = {"exposure": 0.4, "blur": 1.5, "warm_share": 0.2, "hash": "0123456789abcdef"}
    measures = {"prefilter": {**values, "duplicate_of": sha256}}
    record_metrics(Path(call.file_path), call.file_sha256, measures, (Method("falkit", "0.13"),))


class TestARepeatedTake:
    def test_the_page_links_the_file_of_the_take_it_may_repeat(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        first, second = film.call("s01", 1), film.call("s02", 1, minute=1)
        put_rows(*first.rows(), *second.rows())
        assert first.file_sha256 is not None
        repeating(second, first.file_sha256)

        written(page, film)

        shown = as_object(film.attempt("s02", 1)["metrics"], "the metrics")
        prefilter = as_object(shown["prefilter"], "the prefilter")
        assert prefilter["duplicate_of"] == film.attempt("s01", 1)["file"]
        assert prefilter["duplicate_of"] == "../media/takes/s01/s01-t1.mp4"

    def test_the_metrics_file_keeps_the_sha256_the_ledger_holds(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        first, second = film.call("s01", 1), film.call("s02", 1, minute=1)
        put_rows(*first.rows(), *second.rows())
        assert first.file_sha256 is not None
        assert second.file_sha256 is not None
        repeating(second, first.file_sha256)

        written(page, film)

        kept = read_metrics(Path(second.file_path), second.file_sha256)
        assert kept is not None
        assert as_object(kept["prefilter"], "the prefilter")["duplicate_of"] == first.file_sha256

    def test_a_take_the_page_cannot_link_is_left_out_and_said(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        second = film.call("s02", 1)
        put_rows(*second.rows())
        repeating(second, "c" * 64)

        written(page, film)

        shown = as_object(film.attempt("s02", 1)["metrics"], "the metrics")
        assert "duplicate_of" not in as_object(shown["prefilter"], "the prefilter")
        [need] = film.needs()
        assert need == {
            "level": "note",
            "text": "s02 t1 may repeat a take whose file the page cannot link.",
            "shot": "s02",
        }
