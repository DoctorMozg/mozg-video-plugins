"""`falkit judge pick --answer` and `--apply`: the two orders decided, the outcome offered in the
ledger, and an offered pick applied on the user's word only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_judge_rig import JudgeRig
from fal_ledger_cli_docs import rows_of_kind
from fal_pick_docs import MakeRig, pick, reviewed, sheets_of
from fal_pick_docs import make_rig as make_rig  # the fixture
from fal_plan_docs import Json
from fal_recast_docs import Outcome
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger
from falkit.ledger_pick import PICK_TOPIC


def answered(rig: JudgeRig, first: str, second: str) -> Outcome:
    """Answers sheet 1 with `first` and sheet 2 with `second`, and files both."""
    paths = []
    for sheet, choice in zip(sheets_of(rig), (first, second), strict=True):
        document = {"sheet": sheet["sheet"], "pick": choice, "why": f"order {sheet['order']}"}
        paths.append(rig.write_answer(document, f"pick-{sheet['order']}.json"))
    return pick(rig, *(arg for path in paths for arg in ("--answer", str(path))))


def pick_rows(ledger: Ledger) -> list[Json]:
    notes = rows_of_kind(ledger, "note")
    return [dict(row.fields) for row in notes if row.fields.get("topic") == PICK_TOPIC]


@pytest.fixture
def rig(make_rig: MakeRig) -> JudgeRig:
    return make_rig("pass", "pass")


class TestTheAnswers:
    def test_both_orders_naming_try_one_offer_it(self, rig: JudgeRig, ledger: Ledger) -> None:
        done = answered(rig, "first", "second")

        assert done.status == EXIT_OK, done.err
        lines = done.out.splitlines()
        assert lines[0] == "pick of shot s1: try 1 over try 2, named in both orders"
        assert lines[1] == (
            "offered: the kept take stays until the user says yes to the pick; on that word, "
            f"falkit judge pick {rig.plan_path} --shot s1 --apply --by user"
        )
        assert lines[2] == "  why: order 1"
        [row] = pick_rows(ledger)
        assert (row["take"], row["over"], row["both_orders"]) == ("shot-c1", ["shot-c2"], True)
        assert (row["applied"], row["by"]) == (False, "agent")

    def test_a_in_one_order_and_b_in_the_other_gives_either(
        self, rig: JudgeRig, ledger: Ledger
    ) -> None:
        done = answered(rig, "first", "first")

        assert done.out.splitlines()[0] == (
            "no pick of shot s1: the two orders named no same take, so the kept take stays"
        )
        [row] = pick_rows(ledger)
        # A field with no value is left out of the row.
        assert ("take" in row, row["both_orders"], row["applied"]) == (False, False, False)

    def test_a_take_named_in_one_order_only_is_kept_as_named_once(
        self, rig: JudgeRig, ledger: Ledger
    ) -> None:
        done = answered(rig, "either", "first")

        assert done.out.splitlines()[0] == (
            "no pick of shot s1: try 2 was named in one order only, so the pick does not hold "
            "and the kept take stays"
        )
        [row] = pick_rows(ledger)
        assert (row["take"], row["both_orders"]) == ("shot-c2", False)

    def test_one_answer_is_not_enough(self, rig: JudgeRig) -> None:
        path = rig.write_answer({"sheet": "x", "pick": "first", "why": "y"})

        done = pick(rig, "--answer", str(path))

        assert done.status == EXIT_REFUSED
        assert "--answer is given twice: one answer for each of the two sheets" in done.err

    def test_an_answer_of_another_shape_is_refused(self, rig: JudgeRig, ledger: Ledger) -> None:
        bad = rig.write_answer({"sheet": "x", "pick": "both", "why": "y"})

        done = pick(rig, "--answer", str(bad), "--answer", str(bad))

        assert done.status == EXIT_REFUSED
        assert "the answer in answer.json is refused: pick must be one of" in done.err
        assert pick_rows(ledger) == []

    def test_an_answer_to_a_sheet_of_other_takes_is_refused(
        self, rig: JudgeRig, ledger: Ledger
    ) -> None:
        sheets = sheets_of(rig)
        reviewed(rig, 2, "redo")
        paths = [
            rig.write_answer({"sheet": each["sheet"], "pick": "first", "why": "y"}, f"{n}.json")
            for n, each in enumerate(sheets)
        ]

        done = pick(rig, *(arg for path in paths for arg in ("--answer", str(path))))

        assert done.status == EXIT_REFUSED
        assert "is no pick sheet of shot s1 as its passed takes stand now" in done.err
        assert pick_rows(ledger) == []

    def test_the_same_sheet_answered_twice_is_refused(self, rig: JudgeRig) -> None:
        sheet = sheets_of(rig)[0]
        path = rig.write_answer({"sheet": sheet["sheet"], "pick": "first", "why": "y"})

        done = pick(rig, "--answer", str(path), "--answer", str(path))

        assert done.status == EXIT_REFUSED
        assert "the two orders of the same two takes" in done.err

    def test_sheets_of_two_named_tries_out_of_three_are_decided(
        self, make_rig: MakeRig, ledger: Ledger
    ) -> None:
        rig = make_rig("pass", "pass", "pass")
        sheets = sheets_of(rig, "--attempts", "1,3")
        paths = [
            rig.write_answer(
                {"sheet": each["sheet"], "pick": choice, "why": "y"}, f"{each['order']}.json"
            )
            for each, choice in zip(sheets, ("second", "first"), strict=True)
        ]

        done = pick(rig, *(arg for path in paths for arg in ("--answer", str(path))))

        assert done.out.splitlines()[0] == "pick of shot s1: try 3 over try 1, named in both orders"


class TestApplying:
    def test_the_users_word_applies_an_offered_pick(self, rig: JudgeRig, ledger: Ledger) -> None:
        answered(rig, "first", "second")

        done = pick(rig, "--apply", "--by", "user")

        assert done.status == EXIT_OK, done.err
        assert done.out.splitlines()[0] == (
            "pick applied on the user's word: try 1 is the kept take of shot s1, over try 2"
        )
        offered, applied = pick_rows(ledger)
        assert applied == offered | {"applied": True, "by": "user"}

    def test_an_unapplied_pick_stays_offered(self, rig: JudgeRig, ledger: Ledger) -> None:
        answered(rig, "first", "second")

        state = ledger.snapshot()

        assert state.picks_of("demo")["shot"].applied is False

    def test_the_agents_word_applies_nothing(self, rig: JudgeRig, ledger: Ledger) -> None:
        answered(rig, "first", "second")

        done = pick(rig, "--apply", "--by", "agent")

        assert done.status == EXIT_REFUSED
        assert "only the user's word applies a pick: pass --by user" in done.err
        assert len(pick_rows(ledger)) == 1

    def test_apply_needs_by(self, rig: JudgeRig) -> None:
        answered(rig, "first", "second")

        assert pick(rig, "--apply").status == EXIT_REFUSED

    def test_by_without_apply_is_refused(self, rig: JudgeRig) -> None:
        done = pick(rig, "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "--by names who said yes to --apply" in done.err

    def test_a_pick_that_did_not_hold_is_not_applied(self, rig: JudgeRig, ledger: Ledger) -> None:
        answered(rig, "first", "first")

        done = pick(rig, "--apply", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "did not hold in both orders, so there is nothing to apply" in done.err
        assert len(pick_rows(ledger)) == 1

    def test_a_take_named_in_one_order_only_is_not_applied(self, rig: JudgeRig) -> None:
        answered(rig, "either", "first")

        done = pick(rig, "--apply", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "did not hold in both orders" in done.err

    def test_no_pick_on_record_is_refused(self, rig: JudgeRig) -> None:
        done = pick(rig, "--apply", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "no pick of shot s1 is on record" in done.err

    def test_a_pick_is_applied_once(self, rig: JudgeRig) -> None:
        answered(rig, "first", "second")
        pick(rig, "--apply", "--by", "user")

        done = pick(rig, "--apply", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "the pick of shot s1 is applied already" in done.err

    def test_a_picked_take_sent_back_since_is_not_applied(self, rig: JudgeRig) -> None:
        answered(rig, "first", "second")
        reviewed(rig, 1, "redo")

        done = pick(rig, "--apply", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "the picked take of shot s1 is no passed take any more" in done.err

    @pytest.mark.parametrize("extra", [("--attempts", "1,2"), ("--json",)])
    def test_the_options_of_the_sheets_are_refused_with_it(
        self, rig: JudgeRig, extra: tuple[str, ...]
    ) -> None:
        done = pick(rig, "--apply", "--by", "user", *extra)

        assert done.status == EXIT_REFUSED
        assert "--attempts and --json are for writing the sheets" in done.err

    def test_answers_and_apply_are_not_given_together(self, rig: JudgeRig, tmp_path: Path) -> None:
        path = tmp_path / "a.json"
        path.write_text(json.dumps({}), encoding="utf-8")

        done = pick(rig, "--apply", "--by", "user", "--answer", str(path))

        assert done.status != EXIT_OK
