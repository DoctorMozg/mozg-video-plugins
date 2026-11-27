"""What the fal section shows of the physical judge: its record beside each fetched file."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fal_journal_docs import JournalRig
from fal_judge_docs import (
    a_clip_request,
    answer_of,
    answered,
    failed,
    fixable,
    person,
    sheet_of,
    shows,
    still,
    take_answer_of,
)
from fal_ledger_docs import PutRows
from fal_motion_docs import event, scan_of, sheet_for
from fal_page_docs import (
    FIX_STEP,
    Film,
    PageRig,
    harbour_film,
    harbour_requests,
    mending_request,
    redrawing_request,
    verdict_row,
)
from fal_plan_docs import Call, Json, MakeFile
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.journal_store import Journal
from falkit.judge_answer import Answer, check_answer
from falkit.judge_decision import Faults, Standing, decide
from falkit.judge_files import JudgedFile
from falkit.judge_record import document_of, record_path
from falkit.judge_render import NOT_JUDGED
from falkit.media_kinds import PICTURE, VIDEO
from falkit.report_json import to_json

SECOND_PERSON = "frame 1, right edge: a second person"
SHADOW = "no shadow under the cup"
BOAT = "frame 9: the boat is red and was white in frame 1"


def written(page: PageRig, film: Film) -> None:
    result = page.write(film)
    assert (result.status, result.err) == (EXIT_OK, "")


def still_answer(**by_key: object) -> Answer:
    sheet = sheet_of(still("harbour-plate", shows=shows(people=[person()])))
    return answer_of(sheet, **by_key)


def take_answer(**by_key: object) -> Answer:
    return take_answer_of(sheet_of(a_clip_request("s03")), **by_key)


def placed_answer(*, frozen: bool = False, **by_key: object) -> Answer:
    """An answer to the sheet of a take of 2 s, whose faults name cells; with a freeze if asked."""
    scan = scan_of(48, *([event("freeze", 20, 30)] if frozen else []))
    sheet = sheet_for(a_clip_request("s03"), scan=scan)
    return check_answer(sheet, answered(sheet, **by_key), fixable=False)


def seen(cells: list[str], **more: object) -> Json:
    return failed(BOAT) | {"cells": cells} | more


def lay_record(call: Call, answer: Answer, kind: str = PICTURE, over: Json | None = None) -> Path:
    """The record `falkit judge record` would have written beside the call's file."""
    file = Path(call.file_path)
    judged = JudgedFile(file, str(call.file_sha256), kind, None, None)  # type: ignore[arg-type]
    decision = decide(
        Faults.of(answer), Standing("image" if kind == PICTURE else "video", 0, False, ())
    )
    document: Json = document_of(answer, judged, decision) | (over or {})
    path = record_path(file)
    path.write_text(to_json(document), encoding="utf-8")
    return path


def listed(judge: Json, name: str) -> list[Json]:
    found = judge[name]
    assert isinstance(found, list)
    return found


def judge_of(film: Film, step: str, n: int = 1) -> Json:
    found = film.attempt(step, n)["judge"]
    assert isinstance(found, dict)
    return found


class TestWhatTheRecordShows:
    def test_a_pass_shows_the_decision_and_why_and_nothing_to_list(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        lay_record(call, still_answer())

        written(page, film)

        assert judge_of(film, "harbour-plate") == {
            "decision": "pass",
            "why": "no critical or major question failed",
        }

    def test_failed_critical_and_major_questions_come_with_their_evidence_heaviest_first(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        answer = still_answer(
            debris=fixable("a shard the size of a door"), extra_person=fixable(SECOND_PERSON)
        )
        lay_record(call, answer)

        written(page, film)

        judge = judge_of(film, "harbour-plate")
        assert judge["decision"] == "fix"
        failed_ones = listed(judge, "failed")
        assert [(each["severity"], each["evidence"]) for each in failed_ones] == [
            ("critical", SECOND_PERSON),
            ("major", "a shard the size of a door"),
        ]
        assert failed_ones[0]["question"] == "Is Mara the only person in the picture?"

    def test_minor_remarks_are_kept_apart_and_never_decide(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        lay_record(call, still_answer(shadows=failed(SHADOW)))

        written(page, film)

        judge = judge_of(film, "harbour-plate")
        assert judge["decision"] == "pass"
        assert "failed" not in judge
        [remark] = listed(judge, "minor")
        assert (remark["severity"], remark["evidence"]) == ("minor", SHADOW)

    def test_a_take_says_that_its_motion_was_not_judged_and_a_still_does_not(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        shot, plate_call = film.call("s01", 1), film.call("harbour-plate", 1, minute=1)
        put_rows(*shot.rows(), *plate_call.rows())
        lay_record(shot, take_answer(), kind=VIDEO)
        lay_record(plate_call, still_answer())

        written(page, film)

        assert judge_of(film, "s01")["not_judged"] == NOT_JUDGED
        assert "not_judged" not in judge_of(film, "harbour-plate")

    def test_a_wrong_size_tells_how_far_off_it_was_drawn(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        sheet = sheet_of(
            still(
                "harbour-plate",
                shows=shows(
                    people=[person()], props=[{"name": "Cup", "size_cm": 10, "size_axis": "height"}]
                ),
            )
        )
        key = next(question.key for question in sheet.questions if question.scale)
        lay_record(
            call, answer_of(sheet, **{key: {"observed_ratio": 0.25, "evidence": "cup is a bucket"}})
        )

        written(page, film)

        [fault] = listed(judge_of(film, "harbour-plate"), "failed")
        assert str(fault["evidence"]).startswith("drawn ")
        assert "times off (ratio 0.25)" in str(fault["evidence"])
        assert str(fault["evidence"]).endswith("cup is a bucket")

    def test_the_heaviest_comes_first_whatever_order_the_record_lists_the_questions_in(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        path = lay_record(
            call,
            still_answer(
                debris=fixable("a shard the size of a door"), extra_person=fixable(SECOND_PERSON)
            ),
        )
        document = json.loads(path.read_text(encoding="utf-8"))
        document["questions"].reverse()
        path.write_text(json.dumps(document), encoding="utf-8")

        written(page, film)

        failed_ones = listed(judge_of(film, "harbour-plate"), "failed")
        assert [each["severity"] for each in failed_ones] == ["critical", "major"]

    def test_a_file_the_judge_never_saw_has_no_judge(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("harbour-plate", 1).rows())

        written(page, film)

        assert "judge" not in film.attempt("harbour-plate", 1)
        assert film.needs() == []


class TestAFlag:
    def flagged_take(self, film: Film, put_rows: PutRows, minute: int = 0) -> Call:
        call = film.call("s03", 1, minute=minute)
        put_rows(*call.rows())
        lay_record(call, take_answer(prop_pops=failed(BOAT)), kind=VIDEO)
        return call

    def test_a_flagged_take_the_cut_stands_on_is_a_warning_with_what_failed(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.flagged_take(film, put_rows)

        written(page, film)

        assert judge_of(film, "s03")["decision"] == "flag"
        [need] = film.needs()
        assert (need["level"], need["shot"]) == ("warning", "s03")
        assert str(need["text"]).startswith("s03 t1 is flagged by the physical judge: prop_pops: ")
        assert BOAT in str(need["text"])

    def test_a_person_who_passed_the_file_has_answered_the_flag(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = self.flagged_take(film, put_rows)
        put_rows(verdict_row(call, "pass", "the boat is meant to turn red"))

        written(page, film)

        assert judge_of(film, "s03")["decision"] == "flag"
        assert film.attempt("s03", 1)["verdict"]["ok"] is True  # type: ignore[index]
        assert film.needs() == []

    def test_a_flagged_take_that_a_better_one_replaced_asks_for_nothing(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.flagged_take(film, put_rows)
        retake = film.call("s03", 2, minute=5)
        put_rows(*retake.rows())

        written(page, film)

        assert film.attempt("s03", 1)["chosen"] is False
        assert film.needs() == []

    def test_a_pass_and_a_fix_are_no_need(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        mended, passed = film.call("harbour-plate", 1), film.call("s01", 1, minute=1)
        put_rows(*mended.rows(), *passed.rows())
        lay_record(mended, still_answer(extra_person=fixable(SECOND_PERSON)))
        lay_record(passed, take_answer(), kind=VIDEO)

        written(page, film)

        assert judge_of(film, "harbour-plate")["decision"] == "fix"
        assert film.needs() == []


class TestWhereInTheTake:
    def laid(self, film: Film, put_rows: PutRows, answer: Answer, over: Json | None = None) -> None:
        call = film.call("s03", 1)
        put_rows(*call.rows())
        lay_record(call, answer, kind=VIDEO, over=over)

    def test_a_fault_of_a_span_of_cells_shows_where_it_starts_and_ends(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(film, put_rows, placed_answer(morphing=seen(["1.3", "1.6"])))

        written(page, film)

        [fault] = listed(judge_of(film, "s03"), "failed")
        assert (fault["from_s"], fault["to_s"]) == (0.5, 1.25)

    def test_a_fault_of_one_cell_has_a_start_and_no_end(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(film, put_rows, placed_answer(morphing=seen(["1.3"])))

        written(page, film)

        [fault] = listed(judge_of(film, "s03"), "failed")
        assert fault["from_s"] == 0.5
        assert "to_s" not in fault

    def test_a_freeze_the_scan_found_shows_its_seconds_with_its_words(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(film, put_rows, placed_answer(frozen=True))

        written(page, film)

        [fault] = listed(judge_of(film, "s03"), "failed")
        assert fault["severity"] == "major"
        assert str(fault["evidence"]).startswith("freeze: the same picture over frames 20 to 30")
        assert fault["from_s"] == pytest.approx(19 / 24)
        assert fault["to_s"] == pytest.approx(29 / 24)

    def test_a_remark_of_a_minor_question_carries_its_seconds_too(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(
            film, put_rows, placed_answer(framing=failed("a little wide") | {"cells": ["1.2"]})
        )

        written(page, film)

        [remark] = listed(judge_of(film, "s03"), "minor")
        assert remark["from_s"] == 0.25

    def test_a_fault_the_first_frame_shows_too_says_so_in_its_evidence(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(
            film,
            put_rows,
            placed_answer(morphing=seen(["1.3"])),
            over={"answers": self.with_flag(placed_answer(morphing=seen(["1.3"])))},
        )

        written(page, film)

        [fault] = listed(judge_of(film, "s03"), "failed")
        assert BOAT in str(fault["evidence"])
        assert "the first frame the take was sent shows it too" in str(fault["evidence"])

    @staticmethod
    def with_flag(answer: Answer) -> Json:
        document = answer.as_document()
        for entry in document.values():
            if isinstance(entry, dict) and entry["result"] == "fail":
                entry["in_first_frame"] = True
        return document

    @pytest.mark.parametrize(
        ("damage", "kept"),
        [
            ({"from_s": -1.0}, {}),
            ({"from_s": "soon"}, {}),
            ({"from_s": 0.5, "to_s": 0.1}, {"from_s": 0.5}),
            ({"to_s": 0.9}, {}),
        ],
        ids=["negative", "text", "ends-first", "end-only"],
    )
    def test_seconds_that_make_no_sense_are_left_off_and_the_page_still_holds(
        self, page: PageRig, film: Film, put_rows: PutRows, damage: Json, kept: Json
    ) -> None:
        answer = placed_answer(morphing=seen(["1.3", "1.6"]))
        document = answer.as_document()
        entry = next(e for e in document.values() if isinstance(e, dict) and e["result"] == "fail")
        entry.pop("from_s"), entry.pop("to_s")
        entry.update(damage)
        self.laid(film, put_rows, answer, over={"answers": document})

        written(page, film)

        [fault] = listed(judge_of(film, "s03"), "failed")
        assert {key: fault[key] for key in ("from_s", "to_s") if key in fault} == kept

    def test_a_take_records_its_own_note_of_what_went_unseen(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(film, put_rows, placed_answer(), over={"not_judged": "sound was not heard"})

        written(page, film)

        assert judge_of(film, "s03")["not_judged"] == "sound was not heard"

    def test_a_take_record_that_states_nothing_falls_back_to_the_usual_note(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        self.laid(film, put_rows, placed_answer(), over={"not_judged": " "})

        written(page, film)

        assert judge_of(film, "s03")["not_judged"] == NOT_JUDGED


class TestRecordsThatCannotBeUsed:
    def one_call(self, film: Film, put_rows: PutRows) -> Call:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        return call

    def test_a_record_that_is_not_json_is_left_out_and_named(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = self.one_call(film, put_rows)
        record_path(Path(call.file_path)).write_text("{not json", encoding="utf-8")

        written(page, film)

        assert "judge" not in film.attempt("harbour-plate", 1)
        [need] = film.needs()
        assert need["level"] == "warning"
        assert "harbour-plate-t1.png.judge.json cannot be read" in str(need["text"])

    @pytest.mark.parametrize(
        ("first", "said"),
        [
            ('"decision": "pass"', "the key 'decision' appears twice"),
            ('"pad": NaN', "NaN is not a finite JSON number"),
            ('"pad": Infinity', "Infinity is not a finite JSON number"),
            ('"pad": 1' + "0" * 400, "is not a finite JSON number"),
        ],
        ids=["repeated-key", "nan", "infinity", "past-float-range"],
    )
    def test_json_the_stock_parser_takes_but_the_strict_one_refuses_is_left_out(
        self, page: PageRig, film: Film, put_rows: PutRows, first: str, said: str
    ) -> None:
        call = self.one_call(film, put_rows)
        path = lay_record(call, still_answer())
        path.write_text("{" + first + ", " + path.read_text(encoding="utf-8")[1:], encoding="utf-8")

        written(page, film)

        assert "judge" not in film.attempt("harbour-plate", 1)
        [need] = film.needs()
        assert "harbour-plate-t1.png.judge.json cannot be read" in str(need["text"])
        assert said in str(need["text"])

    def test_a_record_made_for_other_bytes_is_not_borrowed(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = self.one_call(film, put_rows)
        lay_record(call, still_answer(), over={"sha256": "ab" * 32})

        written(page, film)

        assert "judge" not in film.attempt("harbour-plate", 1)
        [need] = film.needs()
        assert "made for another file" in str(need["text"])

    @pytest.mark.parametrize(
        ("over", "said"),
        [
            ({"schema_version": 2}, "its schema_version is not 1"),
            ({"decision": "maybe"}, "its decision is not one of"),
            ({"why": " "}, "gives no reason"),
            ({"answers": []}, "lacks its questions or answers"),
        ],
        ids=["version", "decision", "why", "answers"],
    )
    def test_a_record_that_breaks_its_own_shape_is_left_out_and_says_how(
        self, page: PageRig, film: Film, put_rows: PutRows, over: Json, said: str
    ) -> None:
        call = self.one_call(film, put_rows)
        lay_record(call, still_answer(), over=over)

        written(page, film)

        assert "judge" not in film.attempt("harbour-plate", 1)
        [need] = film.needs()
        assert said in str(need["text"])

    def test_a_record_of_a_file_that_is_gone_is_not_read(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = self.one_call(film, put_rows)
        lay_record(call, still_answer())
        Path(call.file_path).unlink()

        written(page, film)

        assert "judge" not in film.attempt("harbour-plate", 1)
        assert all("judge record" not in str(need["text"]) for need in film.needs())

    def test_a_record_with_a_fault_the_judge_did_not_explain_still_shows_it(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = self.one_call(film, put_rows)
        path = lay_record(call, still_answer(extra_person=fixable(SECOND_PERSON)))
        document = json.loads(path.read_text(encoding="utf-8"))
        for entry in document["answers"].values():
            entry.pop("evidence", None)
        path.write_text(json.dumps(document), encoding="utf-8")

        written(page, film)

        [fault] = listed(judge_of(film, "harbour-plate"), "failed")
        assert fault["evidence"] == "The judge gave no evidence."


class TestARepairedPicture:
    def fixing_film(self, make_file: MakeFile) -> Film:
        return harbour_film(make_file, [*harbour_requests(), mending_request()])

    def test_a_fix_names_the_request_it_repaired_and_links_the_picture(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = self.fixing_film(make_file)
        original, fix = film.call("harbour-plate", 1), film.call(FIX_STEP, 1, minute=2)
        put_rows(*original.rows(), *fix.rows())

        written(page, film)

        assert film.attempt(FIX_STEP, 1)["repairs"] == {
            "step": "harbour-plate",
            "file": "../media/plates/harbour-plate-t1.png",
        }
        assert "repairs" not in film.attempt("harbour-plate", 1)

    def test_a_fix_of_a_picture_that_was_never_fetched_names_only_the_request(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = self.fixing_film(make_file)
        put_rows(*film.call(FIX_STEP, 1).rows())

        written(page, film)

        assert film.attempt(FIX_STEP, 1)["repairs"] == {"step": "harbour-plate"}


class TestARedrawnTake:
    def redrawing_film(self, make_file: MakeFile, *redraws: Json) -> Film:
        return harbour_film(make_file, [*harbour_requests(), *redraws])

    def test_a_redraw_names_the_request_it_draws_again_and_links_the_take(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = self.redrawing_film(make_file, redrawing_request())
        original, redraw = film.call("s03", 1), film.call("s03-redraw1", 1, minute=2)
        put_rows(*original.rows(), *redraw.rows())

        written(page, film)

        assert film.attempt("s03-redraw1", 1)["redraws"] == {
            "step": "s03",
            "file": "../media/takes/s03/s03-t1.mp4",
        }
        assert "repairs" not in film.attempt("s03-redraw1", 1)
        assert "redraws" not in film.attempt("s03", 1)

    def test_a_redraw_of_a_take_that_was_never_fetched_names_only_the_request(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = self.redrawing_film(make_file, redrawing_request())
        put_rows(*film.call("s03-redraw1", 1).rows())

        written(page, film)

        assert film.attempt("s03-redraw1", 1)["redraws"] == {"step": "s03"}

    def test_an_attempt_says_who_wrote_the_prompt_of_its_request(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        source = {"by": "agent", "agent": "takes-writer", "draft_sha256": "a" * 64, "attempt": 1}
        film = self.redrawing_film(make_file, redrawing_request() | {"prompt_source": source})
        put_rows(*film.call("s03", 1).rows(), *film.call("s03-redraw1", 1, minute=2).rows())

        written(page, film)

        assert film.attempt("s03-redraw1", 1)["prompt"] == {"by": "agent", "agent": "takes-writer"}
        assert "prompt" not in film.attempt("s03", 1)

    def test_a_prompt_kept_from_the_code_is_said_without_an_agent(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        source = {"by": "code", "draft_sha256": "a" * 64}
        film = self.redrawing_film(make_file, redrawing_request() | {"prompt_source": source})
        put_rows(*film.call("s03-redraw1", 1).rows())

        written(page, film)

        assert film.attempt("s03-redraw1", 1)["prompt"] == {"by": "code"}

    def test_both_redraws_of_a_request_point_at_the_request_that_was_drawn_again(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = self.redrawing_film(make_file, redrawing_request(1), redrawing_request(2))
        put_rows(
            *film.call("s03", 1).rows(),
            *film.call("s03-redraw1", 1, minute=2).rows(),
            *film.call("s03-redraw2", 1, minute=4).rows(),
        )

        written(page, film)

        links = [film.attempt(f"s03-redraw{number}", 1)["redraws"] for number in (1, 2)]
        assert links == [{"step": "s03", "file": "../media/takes/s03/s03-t1.mp4"}] * 2

    def test_a_request_cannot_be_both_a_fix_and_a_redraw(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        both = redrawing_request() | {"fixes": "harbour-plate"}
        film = self.redrawing_film(make_file, both)

        result = page.write(film)

        assert result.status == EXIT_USAGE
        assert "both fixes and redraws" in result.err
        assert not film.data_file.exists()

    def test_the_judge_asking_for_a_redraw_is_shown_with_where_the_fault_lies(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s03", 1)
        put_rows(*call.rows())
        lay_record(call, placed_answer(morphing=seen(["1.3", "1.6"])), kind=VIDEO)

        written(page, film)

        judge = judge_of(film, "s03")
        assert judge["decision"] == "redraw"
        assert ", so it is drawn again from its amended prompt (redraw 1 of 2)" in str(judge["why"])
        [fault] = listed(judge, "failed")
        assert (fault["severity"], fault["from_s"], fault["to_s"]) == ("critical", 0.5, 1.25)

    def test_a_redraw_decision_is_no_need_for_the_person(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s03", 1)
        put_rows(*call.rows())
        lay_record(call, placed_answer(morphing=seen(["1.3"])), kind=VIDEO)

        written(page, film)

        assert judge_of(film, "s03")["decision"] == "redraw"
        assert film.needs() == []


def qc_of(film: Film) -> list[Json]:
    found = film.section()["qc"]
    assert isinstance(found, list)
    return found


class TestTheQcRows:
    def flagged_take(self, film: Film, put_rows: PutRows, journal_rig: JournalRig) -> Call:
        """A take the judge flagged, with the row `falkit judge record` adds to the journal."""
        call = film.call("s03", 1)
        put_rows(*call.rows())
        lay_record(call, take_answer(prop_pops=failed(BOAT)), kind=VIDEO)
        journal_rig.verdict(call.tool_use_id, "redo", by="judge", sha=str(call.file_sha256))
        return call

    def test_a_finding_on_a_take_is_a_row_under_its_shot_with_what_was_seen(
        self, page: PageRig, film: Film, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        self.flagged_take(film, put_rows, journal_rig)

        written(page, film)

        assert qc_of(film) == [
            {
                "shot": "s03",
                "code": "prop_pops",
                "severity": "issue",
                "disposition": "open",
                "source": "judge",
                "decided_by": "none",
                "attempt": {"step": "s03", "n": 1},
                "note": f"s03 t1: {BOAT}",
            }
        ]

    def test_the_word_of_the_user_in_the_journal_closes_the_row(
        self, page: PageRig, film: Film, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        call = self.flagged_take(film, put_rows, journal_rig)
        sha = str(call.file_sha256)
        journal_rig.verdict(call.tool_use_id, by="user", sha=sha, reason="the boat turns red")

        written(page, film)

        [row] = qc_of(film)
        assert (row["disposition"], row["decided_by"]) == ("best_possible", "user")

    def test_a_fix_under_way_lists_every_finding_of_the_plate_under_its_asset_heaviest_first(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        door = "a shard the size of a door"
        lay_record(call, still_answer(debris=fixable(door), extra_person=fixable(SECOND_PERSON)))

        written(page, film)

        rows = qc_of(film)
        assert [(row["shot"], row["severity"], row["disposition"]) for row in rows] == [
            ("harbour-plate", "blocker", "will_fix"),
            ("harbour-plate", "issue", "will_fix"),
        ]
        assert [row["note"] for row in rows] == [
            f"harbour-plate t1: {SECOND_PERSON}",
            f"harbour-plate t1: {door}",
        ]

    def test_a_finding_on_a_repaired_picture_is_listed_under_the_asset_it_repairs(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = harbour_film(make_file, [*harbour_requests(), mending_request()])
        fix = film.call(FIX_STEP, 1)
        put_rows(*fix.rows())
        lay_record(fix, still_answer(shadows=failed(SHADOW)))

        written(page, film)

        [row] = qc_of(film)
        assert (row["shot"], row["attempt"], row["note"]) == (
            "harbour-plate",
            {"step": FIX_STEP, "n": 1},
            f"{FIX_STEP} t1: {SHADOW}",
        )

    def test_a_file_fetched_without_the_hash_of_its_bytes_lists_no_rows(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s03", 1)
        lay_record(call, take_answer(prop_pops=failed(BOAT)), kind=VIDEO)
        put_rows(*replace(call, file_sha256=None).rows())

        written(page, film)

        assert qc_of(film) == []

    def test_a_minor_remark_is_a_row_for_information(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        lay_record(call, still_answer(shadows=failed(SHADOW)))

        written(page, film)

        [row] = qc_of(film)
        assert (row["code"], row["severity"], row["disposition"]) == ("shadows", "fyi", "open")

    def test_a_take_a_better_one_replaced_lists_no_rows(
        self, page: PageRig, film: Film, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        self.flagged_take(film, put_rows, journal_rig)
        put_rows(*film.call("s03", 2, minute=5).rows())

        written(page, film)

        assert qc_of(film) == []

    def test_a_film_nobody_judged_has_an_empty_list_of_rows(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        written(page, film)

        assert qc_of(film) == []

    def test_a_long_evidence_is_cut_to_one_line_of_the_page(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        call = film.call("s03", 1)
        put_rows(*call.rows())
        lay_record(call, take_answer(prop_pops=failed("frame 9: the boat " * 30)), kind=VIDEO)

        written(page, film)

        [row] = qc_of(film)
        assert len(str(row["note"])) == 300
        assert str(row["note"]).startswith("s03 t1: frame 9: the boat frame 9")
        assert str(row["note"]).endswith("...")

    def test_a_journal_that_cannot_be_read_is_a_warning_and_every_row_stays_open(
        self, page: PageRig, film: Film, put_rows: PutRows, journal: Journal
    ) -> None:
        call = film.call("harbour-plate", 1)
        put_rows(*call.rows())
        lay_record(call, still_answer(shadows=failed(SHADOW)))
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.mkdir()

        written(page, film)

        [row] = qc_of(film)
        assert (row["disposition"], row["decided_by"]) == ("open", "none")
        [need] = film.needs()
        assert need["level"] == "warning"
        assert str(need["text"]).startswith(
            "The journal cannot be read, so no decision on a finding counts: "
        )
