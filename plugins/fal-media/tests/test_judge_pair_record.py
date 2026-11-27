"""The pair judge's answer checked against its sheet, and the record beside the take at fault."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fal_ledger_docs import OTHER_SHA, SHA, make_entry
from fal_motion_docs import scan_of
from fal_plan_docs import ABSENT, Json, parsed, plan, request
from falkit.journal_store import Journal
from falkit.judge_files import JudgedFile
from falkit.judge_pair_record import (
    PairAnswer,
    PairVerdict,
    check_pair_answer,
    pair_code,
    pair_record_path,
    pair_record_paths,
    write_pair_record,
)
from falkit.judge_pair_sheet import PairSheet, ShownTake, build_pair_sheet
from falkit.judge_pairs import pair_of
from falkit.judge_record import record_path
from falkit.ledger_cli_write import Refusal

OUT: Json = {
    "id": "j1",
    "with": "b",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": ["the rope in his right hand"],
}
IN: Json = OUT | {"with": "a", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}
SAYS = "A: two people, one rope; B: two people, one rope"
# P1 counts is critical on a cut, P2 to P6 are major and P7 matching_action is minor.
CRITICAL, MAJOR, MINOR = "P1", "P3", "P7"
SLIPPED = {
    "result": "fail",
    "evidence": "A2: the rope in his right hand; B1: in his left",
    "fix": "The rope stays in his right hand.",
    "frames": ["A2", "B1"],
}


def take(name: str, *joins: Json) -> Json:
    return request(id=name, joins=list(joins) or ABSENT)


@pytest.fixture
def sheet(tmp_path: Path) -> PairSheet:
    found = parsed(plan(take("a", OUT), take("b", IN), contract_version="0.7.0"))
    pair = pair_of(found, "j1")
    shown = []
    for name, sha in (("a", SHA), ("b", OTHER_SHA)):
        path = tmp_path / f"{name}-t1.mp4"
        path.write_bytes(name.encode())
        entry = make_entry(tool_use_id=f"toolu_{name}", request_id=f"req-{name}")
        step = found.step(name)
        assert step is not None
        shown.append(ShownTake(JudgedFile(path, sha, "video", entry, 1), scan_of(72), step, ()))
    earlier, later = shown
    return build_pair_sheet(pair, earlier, later)


def answer_doc(sheet: PairSheet, **changes: object) -> Json:
    """Every question passes with evidence, unless `changes` answer some id otherwise."""
    answers: Json = {
        question.id: {"result": "pass", "evidence": SAYS} for question in sheet.questions
    }
    return {"sheet": sheet.fingerprint, "answers": answers | changes, "summary": "The joint holds."}


def refusal(sheet: PairSheet, document: object) -> str:
    with pytest.raises(Refusal) as caught:
        check_pair_answer(sheet, document)
    return str(caught.value)


class TestCheckingTheAnswer:
    def test_an_answer_to_every_question_is_taken_in_the_order_of_the_sheet(
        self, sheet: PairSheet
    ) -> None:
        answer = check_pair_answer(sheet, answer_doc(sheet, P3=SLIPPED))

        assert [entry.question.id for entry in answer.entries] == [f"P{n}" for n in range(1, 8)]
        assert [entry.question.key for entry in answer.acting] == ["prop_hand_state"]
        assert answer.acting[0].frames == ("A2", "B1")
        assert answer.tags() == ("continuity",)
        assert answer.summary == "The joint holds."

    def test_a_pass_without_evidence_is_refused_because_each_side_is_named_first(
        self, sheet: PairSheet
    ) -> None:
        why = refusal(sheet, answer_doc(sheet, P2={"result": "pass"}))

        assert "P2 gives no evidence: every answer says what the A frames and the B frames" in why

    @pytest.mark.parametrize("question", [CRITICAL, MAJOR])
    def test_a_critical_or_major_fault_needs_its_fix(self, sheet: PairSheet, question: str) -> None:
        unfixed = {key: value for key, value in SLIPPED.items() if key != "fix"}

        why = refusal(sheet, answer_doc(sheet, **{question: unfixed}))

        assert f"{question} fails a" in why
        assert "but gives no fix" in why

    def test_a_minor_fault_needs_no_fix(self, sheet: PairSheet) -> None:
        unfixed = {key: value for key, value in SLIPPED.items() if key != "fix"}

        answer = check_pair_answer(sheet, answer_doc(sheet, **{MINOR: unfixed}))

        assert [entry.question.key for entry in answer.minor] == ["matching_action"]
        assert answer.acting == ()

    def test_a_fault_names_the_frames_it_shows_in(self, sheet: PairSheet) -> None:
        unplaced = {key: value for key, value in SLIPPED.items() if key != "frames"}

        why = refusal(sheet, answer_doc(sheet, P3=unplaced))

        assert "P3 fails but names no frames: a list of A1, A2, B1, B2" in why

    @pytest.mark.parametrize(
        ("frames", "why"),
        [
            (["A3"], "P3 names frames the sheet does not show: A3; it shows A1, A2, B1, B2"),
            ("A2", "P3 frames must be a list of frame refs, got 'A2'"),
            ([], "P3 frames must be a list of frame refs, got []"),
            ([2], "P3 frames must be a list of frame refs, got [2]"),
        ],
    )
    def test_frames_must_be_refs_the_sheet_shows(
        self, sheet: PairSheet, frames: object, why: str
    ) -> None:
        assert why in refusal(sheet, answer_doc(sheet, P3=SLIPPED | {"frames": frames}))

    def test_a_frame_named_twice_is_kept_once_and_a_pass_may_name_frames(
        self, sheet: PairSheet
    ) -> None:
        answered = answer_doc(
            sheet,
            P3=SLIPPED | {"frames": ["B1", "A2", "B1"]},
            P4={"result": "pass", "evidence": SAYS, "frames": ["A1"]},
        )

        answer = check_pair_answer(sheet, answered)

        assert [entry.frames for entry in answer.entries[2:4]] == [("B1", "A2"), ("A1",)]

    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"P9": {"result": "pass", "evidence": SAYS}}, "P9 is not a question of this sheet"),
            ({"P2": {"result": "maybe", "evidence": SAYS}}, "P2 needs result: one of pass, fail"),
            (
                {"P2": {"evidence": SAYS}},
                'as {"result": "pass", "evidence": "what both takes show"}',
            ),
            ({"P2": "pass"}, "P2 must be an object, got 'pass'"),
            ({"P2": {"result": "pass", "evidence": SAYS, "cells": []}}, "P2 has fields nobody"),
        ],
    )
    def test_an_entry_out_of_place_is_named(
        self, sheet: PairSheet, changes: Json, why: str
    ) -> None:
        assert why in refusal(sheet, answer_doc(sheet, **changes))

    def test_a_question_left_out_is_named(self, sheet: PairSheet) -> None:
        answered = answer_doc(sheet)
        answers = answered["answers"]
        assert isinstance(answers, dict)
        del answers["P5"]

        assert "P5 has no answer" in refusal(sheet, answered)

    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"sheet": "0123456789ab"}, "the answer is for sheet '0123456789ab', and this sheet"),
            ({"summary": " "}, "summary is needed"),
            ({"prior": {}}, "the answer has fields nobody reads: prior"),
            ({"answers": []}, "answers must be an object of question ids, got []"),
        ],
    )
    def test_the_answer_as_a_whole_must_fit_the_sheet(
        self, sheet: PairSheet, changes: Json, why: str
    ) -> None:
        assert why in refusal(sheet, answer_doc(sheet) | changes)

    def test_an_answer_with_no_sheet_code_is_taken(self, sheet: PairSheet) -> None:
        answered = answer_doc(sheet)
        del answered["sheet"]

        assert len(check_pair_answer(sheet, answered).entries) == 7

    def test_all_unverified_is_no_judgement(self, sheet: PairSheet) -> None:
        unseen = {"result": "unverified", "evidence": "the frames do not open"}
        answered = answer_doc(sheet, **{question.id: unseen for question in sheet.questions})

        assert "every question is unverified, so nothing was judged" in refusal(sheet, answered)

    def test_every_problem_is_named_at_once(self, sheet: PairSheet) -> None:
        why = refusal(sheet, answer_doc(sheet, P2={"result": "pass"}) | {"summary": ""})

        assert "P2 gives no evidence" in why
        assert "summary is needed" in why

    def test_what_is_no_object_or_no_sheet_is_refused(self, sheet: PairSheet) -> None:
        assert "must be a JSON object, got []" in refusal(sheet, [])
        with pytest.raises(ValueError, match="sheet must be a PairSheet"):
            check_pair_answer("sheet", {})  # type: ignore[arg-type]


class TestTheVerdict:
    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"decision": "fix"}, "decision must be one of pass, redraw, flag, got 'fix'"),
            ({"fault_to": "both"}, "fault_to must be one of earlier, later, got 'both'"),
            ({"why": " "}, "why must be a non-empty text"),
            ({"blocker": True}, "only a flag is a blocker, got 'redraw'"),
        ],
    )
    def test_a_verdict_outside_the_pair_decisions_is_refused(
        self, changes: dict[str, object], why: str
    ) -> None:
        given = {"decision": "redraw", "why": "a fault", **changes}

        with pytest.raises(ValueError, match=why):
            PairVerdict(**given)  # type: ignore[arg-type]

    def test_the_faults_go_to_the_later_take_unless_said_otherwise(self) -> None:
        assert PairVerdict("pass", "nothing failed").fault_to == "later"


def slipped(sheet: PairSheet) -> PairAnswer:
    return check_pair_answer(sheet, answer_doc(sheet, P3=SLIPPED))


def written_document(path: Path) -> Json:
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


class TestTheRecord:
    def test_a_pass_is_kept_beside_the_later_take_and_adds_no_journal_row(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        answer = check_pair_answer(sheet, answer_doc(sheet))

        written = write_pair_record(answer, PairVerdict("pass", "nothing failed"), lambda: journal)

        assert written.path == sheet.later.judged.path.with_name("b-t1.mp4.pair-j1.judge.json")
        assert (written.journaled, journal.read().rows) == (False, ())
        assert written_document(written.path)["sha256"] == OTHER_SHA

    def test_a_fault_on_the_later_take_writes_a_redo_row_that_names_the_joint(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        verdict = PairVerdict("redraw", "a major fault")

        written = write_pair_record(slipped(sheet), verdict, lambda: journal)

        assert written.journaled
        [row] = journal.read().rows
        assert (row.kind, row.head.call) == ("verdict", "toolu_b")
        fields = row.fields
        assert (fields["by"], fields["verdict"], fields["join"]) == ("judge", "redo", "j1")
        assert (fields["file_sha256"], fields["file"], fields["tags"]) == (
            OTHER_SHA,
            "b-t1.mp4",
            ["continuity"],
        )
        assert str(fields["reason"]).startswith(
            "joint j1 (cut) with a | P3 prop_hand_state (A2, B1): A2: the rope in his right hand"
        )

    def test_a_fault_that_goes_to_the_earlier_take_is_kept_beside_it(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        verdict = PairVerdict("flag", "the earlier take broke its plan", fault_to="earlier")

        written = write_pair_record(slipped(sheet), verdict, lambda: journal)

        assert written.path.name == "a-t1.mp4.pair-j1.judge.json"
        assert written_document(written.path)["sha256"] == SHA
        [row] = journal.read().rows
        assert (row.head.call, row.fields["file_sha256"]) == ("toolu_a", SHA)
        assert str(row.fields["reason"]).startswith("joint j1 (cut) with b | ")

    def test_the_reason_lists_the_acting_faults_then_the_minor_then_the_unverified(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        jump = {"result": "fail", "evidence": "B1 starts a new step", "frames": ["B1"]}
        unseen = {"result": "unverified", "evidence": "B: the sky is out of the frame"}
        answer = check_pair_answer(sheet, answer_doc(sheet, P3=SLIPPED, P5=unseen, P7=jump))

        write_pair_record(answer, PairVerdict("redraw", "a major fault"), lambda: journal)

        assert [entry.question.id for entry in answer.minor] == ["P7"]
        assert [entry.question.id for entry in answer.unverified] == ["P5"]
        [row] = journal.read().rows
        assert row.fields["reason"] == (
            "joint j1 (cut) with a | P3 prop_hand_state (A2, B1): A2: the rope in his right "
            "hand; B1: in his left | minor: P7 matching_action (B1): B1 starts a new step | "
            "unverified: P5"
        )

    def test_the_record_holds_both_takes_the_decision_and_the_answers(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        written = write_pair_record(slipped(sheet), PairVerdict("redraw", "x"), lambda: journal)

        document = written_document(written.path)
        assert {key: document[key] for key in ("schema_version", "joint", "kind", "fault_to")} == {
            "schema_version": 1,
            "joint": "j1",
            "kind": "cut",
            "fault_to": "later",
        }
        assert document["earlier"] == {
            "request": "a",
            "file": "a-t1.mp4",
            "sha256": SHA,
            "attempt": 1,
            "at_s": 1.5,
        }
        assert (document["sheet"], document["decision"]) == (sheet.fingerprint, "redraw")
        assert document["carried"] == ["the rope in his right hand"]
        answers = document["answers"]
        assert isinstance(answers, dict)
        assert answers["P3"] == {"severity": "major"} | SLIPPED
        assert answers["P1"] == {"result": "pass", "severity": "critical", "evidence": SAYS}
        questions = document["questions"]
        assert isinstance(questions, list)
        assert [q["key"] for q in questions][:2] == ["counts", "wardrobe_hair"]

    def test_a_blocker_keeps_every_acting_fault_as_critical_and_the_minor_as_they_are(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        jump = {"result": "fail", "evidence": "B1 starts a new step", "frames": ["B1"]}
        answer = check_pair_answer(sheet, answer_doc(sheet, P3=SLIPPED, P7=jump))
        verdict = PairVerdict("flag", "no redraw is left", blocker=True)

        written = write_pair_record(answer, verdict, lambda: journal)

        document = written_document(written.path)
        answers = document["answers"]
        assert isinstance(answers, dict)
        assert document["blocker"] is True
        assert (answers["P3"]["severity"], answers["P7"]["severity"]) == ("critical", "minor")
        assert answers["P2"]["severity"] == "major"

    def test_a_flag_that_is_no_blocker_keeps_the_sheet_severities(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        written = write_pair_record(slipped(sheet), PairVerdict("flag", "off"), lambda: journal)

        document = written_document(written.path)
        answers = document["answers"]
        assert isinstance(answers, dict)
        assert (document["blocker"], answers["P3"]["severity"]) == (False, "major")

    def test_a_second_record_of_the_joint_is_refused_before_the_journal(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        verdict = PairVerdict("redraw", "x")
        write_pair_record(slipped(sheet), verdict, lambda: journal)

        with pytest.raises(Refusal, match="already exists and is never replaced"):
            write_pair_record(slipped(sheet), verdict, lambda: journal)
        assert len(journal.read().rows) == 1

    def test_a_take_outside_the_ledger_is_recorded_without_a_row(
        self, sheet: PairSheet, journal: Journal
    ) -> None:
        path = sheet.later.judged.path
        outside = replace(sheet.later, judged=JudgedFile(path, OTHER_SHA, "video", None, None))
        answer = slipped(build_pair_sheet(sheet.pair, sheet.earlier, outside))

        written = write_pair_record(answer, PairVerdict("redraw", "x"), lambda: journal)

        assert written.path.is_file()
        assert (written.journaled, journal.read().rows) == (False, ())

    def test_a_journal_that_fails_leaves_the_record_and_says_why(self, sheet: PairSheet) -> None:
        def broken() -> Journal:
            raise OSError("the journal is read-only")

        written = write_pair_record(slipped(sheet), PairVerdict("redraw", "x"), broken)

        assert written.path.is_file()
        assert (written.journaled, written.journal_fault) == (False, "the journal is read-only")


class TestWhereRecordsLie:
    def test_a_pair_record_is_named_by_the_file_and_the_joint(self, tmp_path: Path) -> None:
        assert pair_record_path(tmp_path / "s03-t1.mp4", "j-s3-s4").name == (
            "s03-t1.mp4.pair-j-s3-s4.judge.json"
        )

    def test_only_the_files_own_pair_records_are_listed(self, tmp_path: Path) -> None:
        file = tmp_path / "s03[1]-t1.mp4"
        for each in (
            pair_record_path(file, "j2"),
            pair_record_path(file, "j1"),
            record_path(file),
            pair_record_path(tmp_path / "s04-t1.mp4", "j1"),
        ):
            each.write_text("{}", encoding="utf-8")

        assert [path.name for path in pair_record_paths(file)] == [
            "s03[1]-t1.mp4.pair-j1.judge.json",
            "s03[1]-t1.mp4.pair-j2.judge.json",
        ]

    def test_a_blank_joint_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="joint_id must be a non-empty text"):
            pair_record_path(tmp_path / "s03-t1.mp4", " ")

    def test_a_pair_finding_is_coded_by_its_key_at_the_joint(self) -> None:
        assert pair_code("wardrobe_hair", "j1") == "wardrobe_hair@j1"
