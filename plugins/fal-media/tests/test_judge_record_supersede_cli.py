"""`falkit judge record --supersede`: a second record of a file, the earlier one kept beside it."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import answered, fixable, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE

MakeJudge = Callable[..., JudgeRig]
FIRST = "scene-t1.png.judge.superseded-1.json"
SECOND = "scene-t1.png.judge.superseded-2.json"
WHY = "the first answer missed a second person"


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    laid = make_judge(still("scene", shows=shows(people=[person()])))
    laid.lay(Laid("scene"))
    return laid


def answer_file(rig: JudgeRig, **by_key: object) -> Path:
    return rig.write_answer(answered(sheet_in(rig.plan_now(), "scene"), **by_key))


def first_record(rig: JudgeRig) -> str:
    """Files a passing record and gives its text, to compare with what is kept later."""
    assert rig.record("scene", answer_file(rig)).status == EXIT_OK
    return record_text(rig)


def record_text(rig: JudgeRig) -> str:
    return rig.files["scene#1"].with_name("scene-t1.png.judge.json").read_text(encoding="utf-8")


def kept(rig: JudgeRig, name: str) -> Path:
    return rig.files["scene#1"].with_name(name)


def supersede(rig: JudgeRig, reason: str = WHY, **by_key: object) -> str:
    done = rig.record("scene", answer_file(rig, **by_key), "--supersede", reason)
    assert done.status == EXIT_OK, done.err
    return done.out


class TestASecondRecord:
    def test_the_earlier_record_is_kept_as_number_one_unchanged(self, rig: JudgeRig) -> None:
        before = first_record(rig)

        supersede(rig, extra_person=fixable())

        assert kept(rig, FIRST).read_text(encoding="utf-8") == before
        assert json.loads(before)["decision"] == "pass"

    def test_the_new_record_takes_the_name_and_carries_the_decision_and_the_reason(
        self, rig: JudgeRig
    ) -> None:
        first_record(rig)

        supersede(rig, extra_person=fixable())

        record = rig.record_of(rig.files["scene#1"])
        assert record["decision"] == "fix"
        assert record["supersedes"] == {"record": FIRST, "reason": WHY}

    def test_a_first_record_says_nothing_about_a_predecessor(self, rig: JudgeRig) -> None:
        first_record(rig)

        assert "supersedes" not in rig.record_of(rig.files["scene#1"])

    def test_the_output_says_where_the_earlier_record_went(self, rig: JudgeRig) -> None:
        first_record(rig)

        out = supersede(rig)

        assert f"earlier record kept: {kept(rig, FIRST)}" in out
        assert f"record: {rig.files['scene#1']}.judge.json" in out

    def test_a_first_record_prints_no_kept_line(self, rig: JudgeRig) -> None:
        out = rig.record("scene", answer_file(rig)).out

        assert "earlier record kept" not in out

    def test_the_journal_gets_a_second_row_and_the_reason_leads_its_text(
        self, rig: JudgeRig
    ) -> None:
        first_record(rig)

        supersede(rig, extra_person=fixable())

        passed, redone = rig.verdicts()
        assert passed.fields["verdict"] == "pass"
        assert redone.fields["verdict"] == "redo"
        assert str(redone.fields["reason"]).startswith(f"supersedes {FIRST}: {WHY}")
        assert "extra_person" in str(redone.fields["reason"])

    def test_a_pass_with_no_fault_still_carries_the_reason(self, rig: JudgeRig) -> None:
        first_record(rig)

        supersede(rig)

        _first, second = rig.verdicts()
        assert second.fields["reason"] == f"supersedes {FIRST}: {WHY}"

    def test_a_long_reason_is_cut_to_one_line_in_the_record_and_the_journal(
        self, rig: JudgeRig
    ) -> None:
        first_record(rig)

        supersede(rig, "wrong\nsheet " * 100)

        reason = rig.record_of(rig.files["scene#1"])["supersedes"]["reason"]
        assert "\n" not in reason
        assert len(reason) == 300
        assert reason.endswith("...")
        assert "\n" not in str(rig.verdicts()[-1].fields["reason"])

    def test_the_plan_is_not_touched(self, rig: JudgeRig) -> None:
        first_record(rig)
        before = rig.plan_text()

        supersede(rig, extra_person=fixable())

        assert rig.plan_text() == before


class TestSupersedingTwice:
    def test_each_replaced_record_gets_its_own_number_and_none_is_lost(self, rig: JudgeRig) -> None:
        first = first_record(rig)
        supersede(rig, "second look", extra_person=fixable())
        second = record_text(rig)

        supersede(rig, "third look")

        assert kept(rig, FIRST).read_text(encoding="utf-8") == first
        assert kept(rig, SECOND).read_text(encoding="utf-8") == second
        third = rig.record_of(rig.files["scene#1"])
        assert third["decision"] == "pass"
        assert third["supersedes"] == {"record": SECOND, "reason": "third look"}

    def test_the_journal_keeps_every_row_and_the_last_one_stands(self, rig: JudgeRig) -> None:
        first_record(rig)
        supersede(rig, "second look", extra_person=fixable())
        supersede(rig, "third look")

        verdicts = [row.fields["verdict"] for row in rig.verdicts()]

        assert verdicts == ["pass", "redo", "pass"]

    def test_a_name_that_is_taken_by_a_stray_file_is_skipped_and_the_file_left_alone(
        self, rig: JudgeRig
    ) -> None:
        first_record(rig)
        stray = kept(rig, FIRST)
        stray.write_text("not a record of falkit", encoding="utf-8")

        supersede(rig)

        assert stray.read_text(encoding="utf-8") == "not a record of falkit"
        assert kept(rig, SECOND).is_file()


class TestWithoutTheFlag:
    def test_a_second_record_is_refused_and_the_message_names_the_flag_and_the_new_name(
        self, rig: JudgeRig
    ) -> None:
        first_record(rig)

        done = rig.record("scene", answer_file(rig, extra_person=fixable()))

        assert done.status == EXIT_REFUSED
        assert "already exists and is never replaced" in done.err
        assert "--supersede REASON" in done.err
        assert FIRST in done.err

    def test_nothing_changes_when_it_is_refused(self, rig: JudgeRig) -> None:
        before = first_record(rig)

        rig.record("scene", answer_file(rig, extra_person=fixable()))

        assert record_text(rig) == before
        assert not kept(rig, FIRST).exists()
        assert len(rig.verdicts()) == 1


class TestWhatIsRefused:
    def refused(self, rig: JudgeRig, *flag: str) -> str:
        done = rig.record("scene", answer_file(rig), *flag)
        assert done.status in (EXIT_REFUSED, EXIT_USAGE), done.out
        return done.err

    @pytest.mark.parametrize("reason", ["", "   "])
    def test_a_reason_that_says_nothing_is_a_usage_error_and_changes_nothing(
        self, rig: JudgeRig, reason: str
    ) -> None:
        before = first_record(rig)

        done = rig.record("scene", answer_file(rig), "--supersede", reason)

        assert done.status == EXIT_USAGE
        assert "--supersede needs a reason" in done.err
        assert record_text(rig) == before
        assert not kept(rig, FIRST).exists()
        assert len(rig.verdicts()) == 1

    def test_a_flag_for_a_file_that_has_no_record_yet_is_refused_and_writes_nothing(
        self, rig: JudgeRig
    ) -> None:
        message = self.refused(rig, "--supersede", WHY)

        assert "nothing to supersede" in message
        assert not rig.files["scene#1"].with_name("scene-t1.png.judge.json").exists()
        assert rig.verdicts() == []

    def test_a_record_of_another_try_is_not_the_one_replaced(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=shows(people=[person()])))
        rig.lay(Laid("scene"), Laid("scene"))
        rig.record("scene", answer_file(rig), "--attempt", "1")

        done = rig.record("scene", answer_file(rig), "--attempt", "2", "--supersede", WHY)

        assert done.status == EXIT_REFUSED
        assert "nothing to supersede: scene-t2.png.judge.json" in done.err


class TestAFileOutsideTheLedger:
    def test_the_reason_stays_in_the_record_since_there_is_no_journal_row(
        self, rig: JudgeRig
    ) -> None:
        other = rig.add_file("retouched.png", b"retouched")
        assert rig.record("scene", answer_file(rig), "--file", str(other)).status == EXIT_OK

        done = rig.record("scene", answer_file(rig), "--file", str(other), "--supersede", WHY)

        assert done.status == EXIT_OK
        record = json.loads(other.with_name("retouched.png.judge.json").read_text("utf-8"))
        assert record["supersedes"] == {
            "record": "retouched.png.judge.superseded-1.json",
            "reason": WHY,
        }
        assert other.with_name("retouched.png.judge.superseded-1.json").is_file()
        assert rig.verdicts() == []
