"""What the fal section shows of the cut-pair judge: its record of each joint the cut stands on."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fal_ledger_docs import PutRows
from fal_motion_docs import scan_of
from fal_page_docs import Film, PageRig, harbour_film, harbour_requests
from fal_plan_docs import Call, Json, MakeFile, parsed, request
from falkit.command import EXIT_OK
from falkit.judge_files import JudgedFile
from falkit.judge_pair_decision import PairStanding, decide_pair
from falkit.judge_pair_record import (
    PairVerdict,
    check_pair_answer,
    pair_document,
    pair_record_path,
)
from falkit.judge_pair_sheet import ShownTake, build_pair_sheet
from falkit.judge_pairs import pair_of
from falkit.judge_standing import Standing
from falkit.media_kinds import VIDEO
from falkit.report_json import to_json

OUT: Json = {
    "id": "j1",
    "with": "s02",
    "shot": "s01",
    "with_shot": "s02",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": ["the rope in his right hand"],
}
IN: Json = OUT | {"with": "s01", "shot": "s02", "with_shot": "s01", "side": "after", "at_s": 0.0}
SAYS = "A: two people, one rope; B: two people, one rope"
# P3 prop_hand_state is major on a cut.
SLIPPED = {
    "result": "fail",
    "evidence": "A2: the rope in his right hand; B1: in his left",
    "fix": "The rope stays in his right hand.",
    "frames": ["A2", "B1"],
}
FREE = Standing("video", 0, False, ())
REDRAW = "s02-redraw1"


def joined_requests(*more: Json) -> list[Json]:
    shots = {"s01": [OUT], "s02": [IN]}
    return [
        each | {"joins": shots[str(each["id"])]} if each["id"] in shots else each
        for each in harbour_requests()
    ] + list(more)


@pytest.fixture
def cut(make_file: MakeFile) -> Film:
    return harbour_film(make_file, joined_requests())


def lay_pair(
    film: Film,
    earlier: Call,
    later: Call,
    verdict: PairVerdict | None = None,
    **answers: object,
) -> Path:
    """The record `falkit judge pair --answer` would have written for the two calls' takes."""
    plan = parsed(json.loads(film.plan_file.read_text(encoding="utf-8")))
    pair = pair_of(plan, "j1")
    shown = [
        ShownTake(
            JudgedFile(Path(call.file_path), str(call.file_sha256), VIDEO, None, 1),
            scan_of(72),
            side.current,
            (),
        )
        for call, side in ((earlier, pair.earlier), (later, pair.later))
    ]
    first, second = shown
    sheet = build_pair_sheet(pair, first, second)
    passed = {question.id: {"result": "pass", "evidence": SAYS} for question in sheet.questions}
    answer = check_pair_answer(sheet, {"answers": passed | answers, "summary": "It holds."})
    decided = verdict or decide_pair(answer, PairStanding(FREE, FREE))
    kept = earlier if decided.fault_to == "earlier" else later
    path = pair_record_path(Path(kept.file_path), "j1")
    path.write_text(to_json(pair_document(answer, decided)), encoding="utf-8")
    return path


def fetched(film: Film, put_rows: PutRows, *steps: str) -> list[Call]:
    calls = [film.call(step, 1, minute=n) for n, step in enumerate(steps)]
    put_rows(*[row for call in calls for row in call.rows()])
    return calls


def pairs_of_page(page: PageRig, film: Film) -> list[dict[str, Any]]:
    """The pairs of the section, checked against the schema; read as nested JSON."""
    result = page.write(film)
    assert (result.status, result.err) == (EXIT_OK, "")
    found = film.section()["pairs"]
    assert isinstance(found, list)
    return found


class TestAJudgedJoint:
    def test_a_pass_shows_both_takes_at_the_frames_seen_and_every_question_in_order(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        record = json.loads(lay_pair(cut, earlier, later).read_text(encoding="utf-8"))

        [pair] = pairs_of_page(page, cut)

        assert {key: pair[key] for key in ("join", "kind", "decision", "why")} == {
            "join": "j1",
            "kind": "cut",
            "decision": "pass",
            "why": "no critical or major pair question failed",
        }
        assert pair["earlier"] == {
            "step": "s01",
            "shot": "s01",
            "file": "../media/takes/s01/s01-t1.mp4",
            "at_s": 1.5,
        }
        assert pair["later"] == {
            "step": "s02",
            "shot": "s02",
            "file": "../media/takes/s02/s02-t1.mp4",
            "at_s": 0.0,
        }
        assert "faulted" not in pair
        questions = pair["questions"]
        assert [each["answer"] for each in questions] == ["pass"] * 7
        assert questions[0]["severity"] == "critical"
        assert [each["question"] for each in questions] == [
            each["ask"] for each in record["questions"]
        ]
        assert questions[0]["evidence"] == SAYS

    def test_a_flag_names_the_take_at_fault_and_what_failed(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        lay_pair(cut, earlier, later, P3=SLIPPED)

        [pair] = pairs_of_page(page, cut)

        assert (pair["decision"], pair["faulted"]) == ("flag", "later")
        assert pair["why"].startswith("the faults go to the later take s02; pair redraws stay off")
        failed = [each for each in pair["questions"] if each["answer"] == "fail"]
        assert failed == [
            {
                "question": failed[0]["question"],
                "severity": "major",
                "answer": "fail",
                "evidence": SLIPPED["evidence"],
            }
        ]

    def test_a_blocker_shows_its_acting_fault_as_critical(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        blocker = PairVerdict("flag", "no redraw is left, so the pair is a blocker", blocker=True)
        lay_pair(cut, earlier, later, blocker, P3=SLIPPED)

        [pair] = pairs_of_page(page, cut)

        assert [each["severity"] for each in pair["questions"] if each["answer"] == "fail"] == [
            "critical"
        ]

    def test_a_record_kept_beside_the_earlier_take_counts_too(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        verdict = PairVerdict("redraw", "the faults go to the earlier take s01", "earlier")
        path = lay_pair(cut, earlier, later, verdict, P3=SLIPPED)

        [pair] = pairs_of_page(page, cut)

        assert path.name == "s01-t1.mp4.pair-j1.judge.json"
        assert (pair["decision"], pair["faulted"]) == ("redraw", "earlier")

    def test_a_redrawn_take_stands_for_its_side_under_its_own_name(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        redraw = request(
            id=REDRAW, out=f"media/takes/{REDRAW}", redraws="s02", links={"shot_id": "s02"}
        )
        film = harbour_film(make_file, joined_requests(redraw))
        earlier, _, later = fetched(film, put_rows, "s01", "s02", REDRAW)
        lay_pair(film, earlier, later)

        [pair] = pairs_of_page(page, film)

        assert (pair["later"]["step"], pair["later"]["shot"]) == (REDRAW, "s02")


class TestWhichJointsShow:
    def test_a_plan_without_joints_leaves_the_field_out(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        fetched(film, put_rows, "s01", "s02")

        assert page.write(film).status == EXIT_OK
        assert "pairs" not in film.section()

    def test_a_joint_not_judged_yet_is_not_listed(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        fetched(cut, put_rows, "s01", "s02")

        assert pairs_of_page(page, cut) == []

    def test_a_joint_with_a_side_not_fetched_is_not_listed(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        [earlier] = fetched(cut, put_rows, "s01")
        lay_pair(cut, earlier, cut.call("s02", 1, minute=5))

        assert pairs_of_page(page, cut) == []

    @pytest.mark.parametrize("side", ["earlier", "later"])
    def test_a_record_made_for_other_takes_is_history_and_no_need(
        self, page: PageRig, cut: Film, put_rows: PutRows, side: str
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        path = lay_pair(cut, earlier, later)
        document = json.loads(path.read_text(encoding="utf-8"))
        document[side]["sha256"] = "ab" * 32
        path.write_text(to_json(document), encoding="utf-8")

        assert pairs_of_page(page, cut) == []
        assert cut.needs() == []


class TestRecordsThatCannotBeUsed:
    def test_a_record_that_is_not_json_is_left_out_and_named(
        self, page: PageRig, cut: Film, put_rows: PutRows
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        lay_pair(cut, earlier, later).write_text("{not json", encoding="utf-8")

        assert pairs_of_page(page, cut) == []
        [need] = cut.needs()
        assert need["level"] == "warning"
        assert str(need["text"]).startswith(
            "The pair record s02-t1.mp4.pair-j1.judge.json cannot be read: "
        )

    @pytest.mark.parametrize(
        ("change", "why"),
        [
            ({"schema_version": 2}, "its schema_version is not 1"),
            ({"decision": "maybe"}, "its decision is not one of pass, redraw, flag"),
            ({"fault_to": "middle"}, "its fault_to is not one of earlier, later"),
            ({"why": " "}, "it gives no reason for the decision"),
            ({"answers": []}, "it lacks its questions or answers"),
            ({"answers": {}}, "question 'P1' has no answer"),
        ],
        ids=["version", "decision", "fault_to", "why", "answers", "answer"],
    )
    def test_a_record_that_breaks_its_own_shape_is_left_out_and_says_how(
        self, page: PageRig, cut: Film, put_rows: PutRows, change: Json, why: str
    ) -> None:
        earlier, later = fetched(cut, put_rows, "s01", "s02")
        path = lay_pair(cut, earlier, later)
        document = json.loads(path.read_text(encoding="utf-8")) | change
        path.write_text(to_json(document), encoding="utf-8")

        assert pairs_of_page(page, cut) == []
        assert cut.needs() == [
            {
                "level": "warning",
                "text": f"The pair record s02-t1.mp4.pair-j1.judge.json is left out: {why}.",
            }
        ]
