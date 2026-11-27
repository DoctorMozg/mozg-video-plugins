"""A pair answer recorded by `falkit judge pair --answer`, and the take at fault drawn again."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request, still, toy_plan
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_motion_docs import scan_of
from fal_plan_docs import Json, parsed, status_for
from fal_recast_docs import Outcome
from fal_redraw_docs import ids_in, request_in
from falkit import judge_pair_decision
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_pairs import pair_of
from falkit.judge_redraw import REDRAW_CONTRACT, plan_pair_redraw
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step
from falkit.qc_record import file_qc

MakeJudge = Callable[..., JudgeRig]
CALM = scan_of(72)
OUT: Json = {
    "id": "j1",
    "with": "next",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": ["the rope in his right hand"],
}
IN: Json = OUT | {"with": "shot", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}
CARRIED = "From the start of the shot: the rope in his right hand."
FIX = "The rope stays in his right hand."
SAYS = "A: two people, one rope; B: two people, one rope"
# P1 counts is critical on a cut, P2 wardrobe_hair and P3 prop_hand_state are major.
SLIPPED = {
    "result": "fail",
    "evidence": "A2: the rope in his right hand; B1: in his left",
    "fix": FIX,
    "frames": ["A2", "B1"],
}
RECLOTHED = {
    "result": "fail",
    "evidence": "A2: a grey coat; B1: a blue coat",
    "fix": "He wears the grey coat.",
    "frames": ["A2", "B1"],
}


def shot(**changes: object) -> Json:
    return a_clip_request("shot", joins=[OUT]) | changes


def next_take(step_id: str = "next", **changes: object) -> Json:
    return a_clip_request(step_id, input={"duration": "4", "prompt": "a pier"}) | changes


def answer_doc(**changes: object) -> Json:
    answers: Json = {f"P{n}": {"result": "pass", "evidence": SAYS} for n in range(1, 8)}
    return {"answers": answers | changes, "summary": "The rope changes hands at the cut."}


@pytest.fixture
def redraws_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(judge_pair_decision, "PAIR_REDRAWS_ON", True)


def laid_pair(make_judge: MakeJudge, *extra: Json, later: str = "next") -> JudgeRig:
    """A cut from the take of `shot` into the take of `later`, both fetched and scanned."""
    rig = make_judge(shot(), next_take(joins=[IN]), *extra)
    rig.lay(Laid("shot", kind="video"), Laid(later, kind="video"))
    rig.keep_scan("shot", CALM)
    rig.keep_scan(later, CALM)
    return rig


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    return laid_pair(make_judge)


def answer(rig: JudgeRig, *extra: str, **changes: object) -> Outcome:
    path = rig.write_answer(answer_doc(**changes))
    return rig.run("pair", str(rig.plan_path), "--join", "j1", "--answer", str(path), *extra)


def answer_json(rig: JudgeRig, **changes: object) -> Json:
    done = answer(rig, "--json", **changes)
    assert done.status == EXIT_OK, done.err
    return json.loads(done.out)  # type: ignore[no-any-return]


def record_beside(file: Path) -> Json:
    text = file.with_name(f"{file.name}.pair-j1.judge.json").read_text(encoding="utf-8")
    return json.loads(text)  # type: ignore[no-any-return]


def earlier_of(record: Json) -> Json:
    side = record["earlier"]
    assert isinstance(side, dict)
    return side


def own_record(rig: JudgeRig, step: str, tags: object) -> None:
    """The take's own `.judge.json`, as far as the pair decision reads it."""
    file = rig.files[f"{step}#1"]
    document = {"sha256": digest_of(file.read_bytes()), "tags": tags}
    file.with_name(f"{file.name}.judge.json").write_text(json.dumps(document), encoding="utf-8")


def step_of(document: Json, step_id: str) -> Step:
    found = parsed(document).step(step_id)
    assert found is not None
    return found


class TestThePlanEdit:
    def test_a_take_at_fault_is_drawn_again_after_itself_with_what_carries_across(
        self,
    ) -> None:
        document = toy_plan(shot(), next_take(joins=[IN]))

        edit = plan_pair_redraw(
            document, status_for(parsed(document)), step_of(document, "next"), (CARRIED, FIX)
        )

        assert ids_in(edit) == ["shot", "next", "next-redraw1"]
        again = request_in(edit, "next-redraw1")
        assert (again["redraws"], "joins" in again) == ("next", False)
        assert again["input"] == {"duration": "4", "prompt": f"a pier. {CARRIED} {FIX}"}
        assert (edit.number, edit.root) == (1, "next")
        assert edit.document["contract_version"] == REDRAW_CONTRACT
        assert [each["id"] for each in document["requests"]] == ["shot", "next"]  # type: ignore[attr-defined]
        assert document["contract_version"] == "0.4.0"

    def test_the_second_redraw_copies_the_first_and_its_joint_stays_with_the_root(
        self,
    ) -> None:
        first = next_take(
            "next-redraw1", redraws="next", input={"duration": "4", "prompt": f"a pier. {FIX}"}
        )
        document = toy_plan(shot(), next_take(joins=[IN]), first)

        edit = plan_pair_redraw(
            document, status_for(parsed(document)), step_of(document, "next-redraw1"), (CARRIED,)
        )

        again = request_in(edit, "next-redraw2")
        assert again["redraws"] == "next"
        assert again["input"]["prompt"] == f"a pier. {FIX} {CARRIED}"  # type: ignore[index]
        assert pair_of(parsed(edit.document), "j1").later.current.id == "next-redraw2"

    def test_a_picture_is_not_drawn_again_for_a_joint(self) -> None:
        document = toy_plan(still("plate"), shot(), next_take(joins=[IN]))

        with pytest.raises(Refusal, match="plate makes image; only a take is drawn again"):
            plan_pair_redraw(
                document, status_for(parsed(document)), step_of(document, "plate"), (FIX,)
            )

    def test_a_redraw_needs_a_sentence(self) -> None:
        document = toy_plan(shot(), next_take(joins=[IN]))

        with pytest.raises(ValueError, match="only with a sentence to amend"):
            plan_pair_redraw(
                document, status_for(parsed(document)), step_of(document, "next"), [" "]
            )


class TestARecordMadeForOtherTakes:
    @pytest.fixture
    def retaken(self, rig: JudgeRig) -> JudgeRig:
        """The joint judged once, then the earlier take fetched again with other bytes."""
        assert answer(rig).status == EXIT_OK
        rig.lay(Laid("shot", kind="video"))
        rig.keep_scan("shot", CALM, number=2)
        return rig

    def test_it_is_refused_without_a_reason_and_the_refusal_names_the_flag(
        self, retaken: JudgeRig
    ) -> None:
        done = answer(retaken)

        assert done.status == EXIT_REFUSED
        assert "already exists and is never replaced" in done.err
        assert "--supersede REASON" in done.err

    def test_a_reason_keeps_the_old_record_and_files_the_new_one(self, retaken: JudgeRig) -> None:
        done = answer(retaken, "--supersede", "the earlier take was drawn again")

        assert done.status == EXIT_OK, done.err
        later = retaken.files["next#1"]
        kept = later.with_name(f"{later.name}.pair-j1.judge.superseded-1.json")
        assert earlier_of(json.loads(kept.read_text(encoding="utf-8")))["file"] == "shot-t1.mp4"
        assert earlier_of(record_beside(later))["file"] == "shot-t2.mp4"

    def test_the_new_record_names_the_bytes_of_the_take_drawn_again(
        self, retaken: JudgeRig
    ) -> None:
        answer(retaken, "--supersede", "the earlier take was drawn again")

        earlier = earlier_of(record_beside(retaken.files["next#1"]))
        assert earlier["sha256"] == digest_of(retaken.files["shot#2"].read_bytes())

    def test_a_reason_is_refused_where_there_is_no_record_to_replace(self, rig: JudgeRig) -> None:
        done = answer(rig, "--supersede", "nothing filed yet")

        assert done.status == EXIT_REFUSED
        assert "nothing to supersede" in done.err


class TestWithRedrawsOff:
    def test_a_fault_is_filed_beside_the_later_take_and_the_plan_is_left_alone(
        self, rig: JudgeRig
    ) -> None:
        before = rig.plan_text()

        done = answer(rig, P3=SLIPPED)

        assert done.status == EXIT_OK, done.err
        assert done.out.startswith("judged joint j1 (cut): flag\n  the faults go to the later")
        assert "  major P3 prop_hand_state (A2, B1): A2: the rope in his right hand" in done.out
        assert "journal: verdict redo by judge, with the joint" in done.out
        assert "next: the pair is flagged for the person" in done.out
        assert rig.plan_text() == before
        record = record_beside(rig.files["next#1"])
        assert (record["decision"], record["blocker"], record["fault_to"]) == (
            "flag",
            False,
            "later",
        )
        [row] = rig.verdicts()
        assert (row.fields["verdict"], row.fields["join"]) == ("redo", "j1")

    def test_a_joint_that_holds_is_filed_without_a_journal_row(self, rig: JudgeRig) -> None:
        done = answer(rig)

        assert done.status == EXIT_OK, done.err
        assert "judged joint j1 (cut): pass" in done.out
        assert "journal: not written: a pass leaves the takes" in done.out
        assert "next: none, the joint holds" in done.out
        assert rig.verdicts() == []

    def test_a_second_answer_for_the_joint_is_refused(self, rig: JudgeRig) -> None:
        answer(rig, P3=SLIPPED)

        done = answer(rig, P3=SLIPPED)

        assert done.status == EXIT_REFUSED
        assert "already exists and is never replaced" in done.err
        assert len(rig.verdicts()) == 1

    def test_an_answer_that_does_not_fit_the_sheet_files_nothing(self, rig: JudgeRig) -> None:
        done = answer(rig, P3={"result": "fail", "evidence": "B1: left hand"})

        assert done.status == EXIT_REFUSED
        assert "P3 fails but names no frames" in done.err
        assert list(rig.files["next#1"].parent.glob("*.pair-*")) == []

    def test_the_answer_and_a_frames_folder_do_not_go_together(
        self, rig: JudgeRig, tmp_path: Path
    ) -> None:
        done = answer(rig, "--frames", str(tmp_path / "frames"))

        assert done.status == 2
        assert "not allowed with argument" in done.err


@pytest.mark.usefixtures("redraws_on")
class TestWithRedrawsOn:
    def test_the_later_take_is_drawn_again_and_the_joint_follows_its_chain(
        self, rig: JudgeRig
    ) -> None:
        document = answer_json(rig, P3=SLIPPED)

        assert (document["decision"], document["fault_to"], document["blocker"]) == (
            "redraw",
            "later",
            False,
        )
        redraw = document["redraw"]
        assert isinstance(redraw, dict)
        assert (redraw["request"], redraw["number"]) == ("next-redraw1", 1)
        again = rig.request_now("next-redraw1")
        assert (again["redraws"], "joins" in again) == ("next", False)
        assert again["input"] == {"duration": "4", "prompt": f"a pier. {CARRIED} {FIX}"}
        assert pair_of(parsed(rig.plan_now()), "j1").later.current.id == "next-redraw1"
        assert record_beside(rig.files["next#1"])["decision"] == "redraw"

    def test_the_text_names_the_redraw_and_the_check_that_comes_next(self, rig: JudgeRig) -> None:
        done = answer(rig, P3=SLIPPED)

        assert done.status == EXIT_OK, done.err
        assert "redraw added: next-redraw1, redraw 1 of next" in done.out
        assert f"  prompt: a pier. {CARRIED} {FIX}" in done.out
        assert "next: falkit plan check, then run the plan" in done.out

    def test_the_earlier_take_is_drawn_again_when_its_own_record_breaks_the_same_way(
        self, rig: JudgeRig
    ) -> None:
        own_record(rig, "shot", ["wardrobe"])

        done = answer(rig, P2=RECLOTHED)

        assert done.status == EXIT_OK, done.err
        assert "the faults go to the earlier take shot, whose own record holds wardrobe" in done.out
        said = "waves. By the end of the shot: the rope in his right hand. He wears the grey coat."
        assert rig.request_now("shot-redraw1")["input"] == {"duration": "4", "prompt": said}
        assert record_beside(rig.files["shot#1"])["fault_to"] == "earlier"

    def test_an_earlier_record_without_its_tags_is_refused(self, rig: JudgeRig) -> None:
        own_record(rig, "shot", "wardrobe")

        done = answer(rig, P2=RECLOTHED)

        assert done.status == EXIT_REFUSED
        assert "shot-t1.mp4.judge.json lists no tags" in done.err

    def test_a_spent_reserve_makes_the_pair_a_blocker_only_the_user_clears(
        self, make_judge: MakeJudge
    ) -> None:
        rig = laid_pair(
            make_judge,
            next_take("next-redraw1", redraws="next"),
            next_take("next-redraw2", redraws="next"),
            later="next-redraw2",
        )
        before = rig.plan_text()

        done = answer(rig, P3=SLIPPED)

        assert done.status == EXIT_OK, done.err
        assert "its chain already holds 2 redraws, the most allowed" in done.out
        assert "next: the pair is a blocker; only the user clears it" in done.out
        assert rig.plan_text() == before
        file = rig.files["next-redraw2#1"]
        found = file_qc(file, digest_of(file.read_bytes()), rig.journal.read().rows)
        assert [(r.code, r.severity) for r in found.records] == [("prop_hand_state@j1", "blocker")]

    def test_a_plan_that_already_has_a_problem_is_not_edited_and_the_pair_blocks(
        self, make_judge: MakeJudge
    ) -> None:
        rig = laid_pair(make_judge, still("lonely", depends_on=["nowhere"]))
        before = rig.plan_text()

        done = answer(rig, P3=SLIPPED)

        assert done.status == EXIT_OK, done.err
        assert "problem(s) that stop it" in done.out
        assert "next: the pair is a blocker" in done.out
        assert rig.plan_text() == before

    def test_an_id_the_plan_holds_is_skipped_and_the_text_names_the_id_added(
        self, make_judge: MakeJudge
    ) -> None:
        rig = laid_pair(make_judge, still("next-redraw1"))

        done = answer(rig, P3=SLIPPED)

        assert done.status == EXIT_OK, done.err
        assert "redraw added: next-redraw2, redraw 2 of next" in done.out
        assert rig.request_now("next-redraw2")["redraws"] == "next"
