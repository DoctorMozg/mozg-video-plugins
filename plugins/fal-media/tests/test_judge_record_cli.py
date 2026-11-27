"""`falkit judge record`: the answer checked, the decision made, the record and the journal row."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

import pytest
from fal_judge_docs import (
    answered,
    failed,
    fixable,
    person,
    prop,
    sheet_in,
    shows,
    still,
)
from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import MakeFile, clip_from, plate
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.journal_store import Journal

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])


def scene(**changes: object) -> dict[str, object]:
    return still("scene", shows=SHOWS, **changes)


def fix_of(target: str, number: int) -> dict[str, object]:
    return plate(
        id=f"scene-fix{number}",
        fixes=target,
        depends_on=[target],
        input={"prompt": "repair", "image_urls": [f"@ref:{target}"]},
        shows=SHOWS,
    )


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    laid = make_judge(scene())
    laid.lay(Laid("scene"))
    return laid


def answer_file(rig: JudgeRig, step: str = "scene", /, **by_key: object) -> Path:
    """The answer to the sheet of the request as the plan stands now, with some entries changed."""
    sheet = sheet_in(rig.plan_now(), step)
    return rig.write_answer(answered(sheet, **by_key))


class TestAPassingAnswer:
    def test_it_is_filed_as_a_pass_and_the_picture_may_go_on(self, rig: JudgeRig) -> None:
        done = rig.record("scene", answer_file(rig))

        assert done.status == EXIT_OK
        assert done.err == ""
        assert "judged scene-t1.png (request scene, picture): pass" in done.out
        assert "next: none, the picture may go on" in done.out

    def test_the_record_lies_beside_the_picture(self, rig: JudgeRig) -> None:
        rig.record("scene", answer_file(rig))

        record = rig.record_of(rig.files["scene#1"])
        assert record["decision"] == "pass"
        assert record["request"] == "scene"
        assert record["kind"] == "picture"
        assert record["attempt"] == 1
        assert record["file"] == "scene-t1.png"
        assert record["tags"] == []
        answers, questions = record["answers"], record["questions"]
        assert isinstance(answers, dict)
        assert isinstance(questions, list)
        assert set(answers) == {question["id"] for question in questions}
        assert isinstance(record["sha256"], str)
        assert len(record["sha256"]) == 64

    def test_the_journal_gets_a_pass_by_the_judge(self, rig: JudgeRig) -> None:
        rig.record("scene", answer_file(rig))

        [row] = rig.verdicts()
        assert row.head.call == "scene-c1"
        assert row.fields["by"] == "judge"
        assert row.fields["verdict"] == "pass"
        assert row.fields["file"] == "scene-t1.png"
        assert "tags" not in row.fields

    def test_the_plan_is_not_touched(self, rig: JudgeRig) -> None:
        before = rig.plan_text()

        rig.record("scene", answer_file(rig))

        assert rig.plan_text() == before

    def test_the_output_says_what_went_to_the_journal(self, rig: JudgeRig) -> None:
        out = rig.record("scene", answer_file(rig)).out

        assert "journal: verdict pass by judge" in out
        assert f"record: {rig.files['scene#1']}.judge.json" in out


class TestAnAnswerAsTheAgentWroteIt:
    def reply_file(self, rig: JudgeRig, wrap: Callable[[str], str]) -> Path:
        sheet = sheet_in(rig.plan_now(), "scene")
        return rig.make_file("film/reply.txt", wrap(json.dumps(answered(sheet))))

    def test_json_in_a_fenced_block_is_read(self, rig: JudgeRig) -> None:
        reply = self.reply_file(rig, lambda text: f"```json\n{text}\n```\n")

        done = rig.record("scene", reply)

        assert done.status == EXIT_OK
        assert "(request scene, picture): pass" in done.out

    def test_prose_around_the_fenced_block_is_left_out(self, rig: JudgeRig) -> None:
        reply = self.reply_file(rig, lambda text: f"Here is the answer.\n```\n{text}\n```\nDone.")

        assert rig.record("scene", reply).status == EXIT_OK

    def test_text_with_no_json_in_it_is_still_refused(self, rig: JudgeRig) -> None:
        reply = rig.make_file("film/reply.txt", "I could not open the picture.")

        done = rig.record("scene", reply)

        assert done.status == EXIT_REFUSED
        assert "the answer is refused" in done.err
        assert "is not valid JSON" in done.err

    def test_what_was_read_loosely_is_told_and_kept_in_the_record(self, rig: JudgeRig) -> None:
        sheet = sheet_in(rig.plan_now(), "scene")
        document = answered(sheet)
        entries: dict[str, object] = document["answers"]  # type: ignore[assignment]
        entries["Q1:anatomy"] = entries.pop("Q1")
        entries["Q3"] = {"result": "pass", "observed_ratio": 1.0}
        answer = rig.write_answer(document)

        done = rig.record("scene", answer)

        assert done.status == EXIT_OK
        assert "note: the answer 'Q1:anatomy' was read as Q1 anatomy" in done.out
        assert "note: Q3 is no size question, so its observed_ratio is ignored" in done.out
        record = rig.record_of(rig.files["scene#1"])
        assert len(record["answer_notes"]) == 2

    def test_a_clean_answer_leaves_no_notes_behind(self, rig: JudgeRig) -> None:
        done = rig.record("scene", answer_file(rig))

        assert "note:" not in done.out
        assert "answer_notes" not in rig.record_of(rig.files["scene#1"])


class TestAFault:
    def test_a_critical_fault_in_a_still_asks_for_a_fix(self, rig: JudgeRig) -> None:
        done = rig.record("scene", answer_file(rig, extra_person=fixable()))

        assert done.status == EXIT_OK
        assert "(request scene, picture): fix" in done.out
        assert "critical Q5 extra_person: frame 2, left third: a second person" in done.out
        assert f"next: falkit judge fix {rig.plan_path} --step scene --answer " in done.out

    def test_the_journal_says_redo_and_names_the_failed_questions_and_tags(
        self, rig: JudgeRig
    ) -> None:
        rig.record("scene", answer_file(rig, extra_person=fixable(), support=fixable("it floats")))

        [row] = rig.verdicts()
        assert row.fields["verdict"] == "redo"
        assert row.fields["tags"] == ["support", "extra_person"]
        reason = str(row.fields["reason"])
        assert "Q2 support: it floats" in reason
        assert "Q5 extra_person: frame 2, left third: a second person" in reason

    def test_the_record_keeps_the_decision_and_the_evidence(self, rig: JudgeRig) -> None:
        rig.record("scene", answer_file(rig, extra_person=fixable()))

        record = rig.record_of(rig.files["scene#1"])
        assert record["decision"] == "fix"
        assert record["tags"] == ["extra_person"]
        entry = record["answers"]["Q5"]
        assert entry["evidence"] == "frame 2, left third: a second person"
        assert entry["severity"] == "critical"

    def test_a_size_that_is_far_off_is_a_fault_whatever_the_judge_called_it(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(
            still("scene", shows=shows(people=[person(height_cm=160)], props=[prop("shard", 80)]))
        )
        rig.lay(Laid("scene"))
        drawn = {"observed_ratio": 1.2, "evidence": "shard 240 px, Mara 200 px"}

        done = rig.record("scene", answer_file(rig, **{"scale:shard/Mara": drawn}))

        assert "(request scene, picture): fix" in done.out
        [row] = rig.verdicts()
        assert row.fields["tags"] == ["scale"]
        assert "drawn 2.4 times off" in str(row.fields["reason"])

    def test_a_minor_fault_passes_and_is_written_in_the_reason_only(self, rig: JudgeRig) -> None:
        done = rig.record("scene", answer_file(rig, framing=failed("too wide")))

        assert "(request scene, picture): pass" in done.out
        assert "minor Q" in done.out
        [row] = rig.verdicts()
        assert row.fields["verdict"] == "pass"
        assert "tags" not in row.fields
        assert "minor: Q" in str(row.fields["reason"])

    def test_a_minor_question_left_unverified_is_listed_and_the_picture_passes(
        self, rig: JudgeRig
    ) -> None:
        entry = {"result": "unverified", "evidence": "no light falls on the floor to compare"}

        done = rig.record("scene", answer_file(rig, shadows=entry))

        assert "(request scene, picture): pass" in done.out
        assert "unverified: Q10" in done.out
        [row] = rig.verdicts()
        assert row.fields["verdict"] == "pass"
        assert "unverified: Q10" in str(row.fields["reason"])


class TestAQuestionThatDecidesLeftUnverified:
    WARDROBE: ClassVar[dict[str, str]] = {"result": "unverified", "evidence": "her back is turned"}

    @pytest.mark.parametrize("key", ["wardrobe:Mara", "text"])
    def test_a_critical_or_major_question_nobody_checked_is_flagged_not_passed(
        self, rig: JudgeRig, key: str
    ) -> None:
        done = rig.record("scene", answer_file(rig, **{key: self.WARDROBE}))

        assert done.status == EXIT_OK
        assert "(request scene, picture): flag" in done.out
        assert "went unchecked" in done.out
        assert "her back is turned" in done.out
        assert "the picture is flagged for the person" in done.out

    def test_the_why_names_the_question_and_its_weight(self, rig: JudgeRig) -> None:
        done = rig.record("scene", answer_file(rig, **{"wardrobe:Mara": self.WARDROBE}))

        assert "Q6 wardrobe:Mara (critical)" in done.out

    def test_the_record_and_the_journal_keep_the_flag(self, rig: JudgeRig) -> None:
        rig.record("scene", answer_file(rig, **{"wardrobe:Mara": self.WARDROBE}))

        record = rig.record_of(rig.files["scene#1"])
        assert record["decision"] == "flag"
        assert record["answers"]["Q6"] == {
            "result": "unverified",
            "severity": "critical",
            "evidence": "her back is turned",
        }
        [row] = rig.verdicts()
        assert row.fields["verdict"] == "redo"
        assert "unverified: Q6" in str(row.fields["reason"])

    def test_a_fault_that_acts_still_decides_before_the_unchecked_question(
        self, rig: JudgeRig
    ) -> None:
        answer = answer_file(rig, extra_person=fixable(), **{"wardrobe:Mara": self.WARDROBE})

        done = rig.record("scene", answer)

        assert "(request scene, picture): fix" in done.out
        assert "unverified: Q6" in done.out

    def test_the_size_nobody_could_measure_is_a_warning_and_the_pass_stands(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(
            still("scene", shows=shows(people=[person(height_cm=160)], props=[prop("shard", 80)]))
        )
        rig.lay(Laid("scene"))
        entry = {"result": "unverified", "evidence": "the shard is cut by the frame"}

        done = rig.record("scene", answer_file(rig, **{"scale:shard/Mara": entry}))

        assert "(request scene, picture): pass" in done.out
        assert "went unchecked" not in done.out
        assert "warning: size not measured, Q7 scale:shard/Mara: the shard is cut by the frame" in (
            done.out
        )
        record = rig.record_of(rig.files["scene#1"])
        assert record["decision"] == "pass"
        assert record["warnings"] == [
            "size not measured, Q7 scale:shard/Mara: the shard is cut by the frame"
        ]


class TestAFlag:
    def test_a_still_with_both_fixes_spent_is_drawn_again_not_fixed_a_third_time(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene(), fix_of("scene", 1), fix_of("scene-fix1", 2))
        rig.lay(Laid("scene"), Laid("scene-fix1"), Laid("scene-fix2"))

        done = rig.record("scene-fix2", answer_file(rig, "scene-fix2", extra_person=fixable()))

        assert done.status == EXIT_OK
        assert "(request scene-fix2, picture): redraw" in done.out
        assert "its 2 fixes spent" in done.out
        assert "next: falkit judge redraw " in done.out
        [row] = rig.verdicts()
        assert row.fields["verdict"] == "redo"

    def test_a_picture_that_a_take_with_a_call_stands_on_is_flagged_for_the_person(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene(), clip_from("scene"))
        rig.lay(Laid("scene"), Laid("shot", kind="video"))

        done = rig.record("scene", answer_file(rig, extra_person=fixable()))

        assert "(request scene, picture): flag" in done.out
        assert "shot already took this picture and has a call" in done.out
        assert "the picture is flagged for the person" in done.out

    def test_a_flagged_picture_is_never_edited_by_a_later_fix_command(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene(), clip_from("scene"))
        rig.lay(Laid("scene"), Laid("shot", kind="video"))
        answer = answer_file(rig, extra_person=fixable())
        before = rig.plan_text()

        done = rig.fix("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "nothing is fixed: the decision is flag" in done.err
        assert rig.plan_text() == before

    def test_a_picture_to_be_drawn_again_is_not_edited_by_a_fix_command(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene(), fix_of("scene", 1), fix_of("scene-fix1", 2))
        rig.lay(Laid("scene"), Laid("scene-fix1"), Laid("scene-fix2"))
        answer = answer_file(rig, "scene-fix2", extra_person=fixable())
        before = rig.plan_text()

        done = rig.fix("scene-fix2", answer)

        assert done.status == EXIT_REFUSED
        assert "nothing is fixed: the decision is redraw" in done.err
        assert rig.plan_text() == before


class TestWhichFile:
    def test_a_named_try_is_the_one_recorded(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"), Laid("scene"))

        done = rig.record("scene", answer_file(rig), "--attempt", "2")

        assert "judged scene-t2.png" in done.out
        assert rig.files["scene#2"].with_name("scene-t2.png.judge.json").is_file()

    def test_a_file_outside_the_ledger_gets_a_record_and_no_journal_row(
        self, rig: JudgeRig
    ) -> None:
        other = rig.add_file("retouched.png", b"retouched")

        done = rig.record("scene", answer_file(rig), "--file", str(other))

        assert done.status == EXIT_OK
        assert other.with_name("retouched.png.judge.json").is_file()
        assert "journal: not written: the file is not one a call of the ledger fetched" in done.out
        assert rig.verdicts() == []

    def test_a_ledger_file_given_by_path_is_still_filed_in_the_journal(self, rig: JudgeRig) -> None:
        rig.record("scene", answer_file(rig), "--file", str(rig.files["scene#1"]))

        assert len(rig.verdicts()) == 1


class TestWhatIsRefused:
    def refused(self, rig: JudgeRig, answer: Path, *extra: str) -> str:
        done = rig.record("scene", answer, *extra)
        assert done.status == EXIT_REFUSED, done.out + done.err
        assert rig.verdicts() == []
        assert not rig.files["scene#1"].with_name("scene-t1.png.judge.json").exists()
        return done.err

    def test_an_answer_with_a_missing_question_names_it(self, rig: JudgeRig) -> None:
        document = answered(sheet_in(rig.plan_now(), "scene"))
        del document["answers"]["Q4"]  # type: ignore[attr-defined]

        message = self.refused(rig, rig.write_answer(document))

        assert "the answer is refused: Q4 has no answer" in message

    def test_a_fail_of_a_still_without_a_fix_is_refused(self, rig: JudgeRig) -> None:
        message = self.refused(rig, answer_file(rig, support=failed()))

        assert "Q2 fails a critical question of a picture but gives no fix" in message

    def test_an_answer_for_another_sheet_is_refused(self, rig: JudgeRig) -> None:
        document = answered(sheet_in(rig.plan_now(), "scene")) | {"sheet": "000000000000"}

        message = self.refused(rig, rig.write_answer(document))

        assert "ask for the sheet again" in message

    def test_text_that_is_not_json_is_refused(self, rig: JudgeRig, make_file: MakeFile) -> None:
        message = self.refused(rig, make_file("film/answer.json", "Q1: pass"))

        assert "the answer is refused" in message
        assert "not valid JSON" in message

    def test_a_question_answered_twice_is_refused(self, rig: JudgeRig, make_file: MakeFile) -> None:
        text = '{"answers": {"Q1": {"result": "pass"}, "Q1": {"result": "fail"}}, "summary": "x"}'

        message = self.refused(rig, make_file("film/answer.json", text))

        assert "appears twice" in message

    def test_a_second_record_of_the_same_file_is_refused_and_leaves_one_row(
        self, rig: JudgeRig
    ) -> None:
        answer = answer_file(rig)
        rig.record("scene", answer)

        done = rig.record("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "already exists" in done.err
        assert len(rig.verdicts()) == 1

    def test_a_picture_changed_since_the_fetch_is_refused(self, rig: JudgeRig) -> None:
        rig.files["scene#1"].write_bytes(b"painted over")

        message = self.refused(rig, answer_file(rig))

        assert "is no longer the file the ledger recorded" in message

    def test_a_request_without_a_call_is_refused(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        answer = answer_file(rig)

        done = rig.record("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "scene has no call in the ledger" in done.err

    def test_an_answer_file_that_is_not_there_is_a_usage_error(
        self, rig: JudgeRig, tmp_path: Path
    ) -> None:
        done = rig.record("scene", tmp_path / "missing.json")

        assert done.status == EXIT_USAGE
        assert "answer" in done.err


class TestWhenTheJournalFails:
    def test_the_record_stays_and_the_person_is_told(self, rig: JudgeRig, tmp_path: Path) -> None:
        def broken() -> Journal:
            raise OSError("the journal is read-only")

        rig.journal_factory = broken

        done = rig.record("scene", answer_file(rig))

        assert done.status == EXIT_OK
        assert rig.files["scene#1"].with_name("scene-t1.png.judge.json").is_file()
        assert "journal: not written (the journal is read-only)" in done.out
        assert "the record is written, but the journal did not take it" in done.err
