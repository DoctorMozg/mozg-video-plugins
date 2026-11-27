"""The scorer of judge runs on planted boards, held to tables worked by hand and to the published
example of Krippendorff's alpha."""

from __future__ import annotations

import pytest
from judge_scoring import (
    Finding,
    Plant,
    PlantKind,
    Run,
    alpha_over_runs,
    false_alarms,
    hit,
    krippendorff_alpha,
    recall_by_rule,
    same_place,
    score,
    wilson,
)

DEFECT = Plant("SHT-077", "shots[s05]", PlantKind.DEFECT)
CONTROL = Plant("SCR-040", "shots[s01]", PlantKind.CONTROL)
BOARDS = {"moved": (DEFECT, CONTROL)}


def run(
    *kept: tuple[str, str],
    board: str | None = "moved",
    withdrawn: int = 0,
    results: dict[str, str] | None = None,
) -> Run:
    return Run(board, tuple(Finding(*each) for each in kept), withdrawn, results or {})


class TestAHit:
    @pytest.mark.parametrize(
        ("found", "planted", "same"),
        [
            ("shots[s05]", "shots[s05]", True),
            ("shots[s05].camera.size", "shots[s05]", True),
            ("shots[s05][0]", "shots[s05]", True),
            ("shots[s05]", "shots[s05].camera", True),
            ("shots[s050]", "shots[s05]", False),
            ("shots[s04]", "shots[s05]", False),
        ],
    )
    def test_the_place_is_the_path_or_inside_it(self, found: str, planted: str, same: bool) -> None:
        assert same_place(found, planted) is same

    def test_the_planted_rule_at_the_planted_path_is_a_hit(self) -> None:
        assert hit(DEFECT, run(("SHT-077", "shots[s05].duration_s")))

    def test_another_rule_at_the_path_or_the_rule_elsewhere_is_not(self) -> None:
        assert not hit(DEFECT, run(("SHT-078", "shots[s05]"), ("SHT-077", "shots[s06]")))


class TestFalseAlarms:
    def test_a_finding_on_the_control_absent_from_the_clean_runs_is_an_alarm(self) -> None:
        board = run(("SHT-077", "shots[s05]"), ("SCR-040", "shots[s01]"))
        assert false_alarms(board, BOARDS["moved"], []) == (Finding("SCR-040", "shots[s01]"),)

    def test_a_finding_the_clean_base_also_gave_is_base_noise(self) -> None:
        board = run(("TIM-019", "script.beats[b2]"))
        clean = [run(("TIM-019", "script.beats[b2]"), board=None)]
        assert false_alarms(board, BOARDS["moved"], clean) == ()


class TestRecall:
    @pytest.mark.parametrize(
        ("hits", "n", "low", "high"),
        [
            (0, 10, 0.0, 0.2775),
            (5, 10, 0.2366, 0.7634),
            (10, 10, 0.7225, 1.0),
            (1, 3, 0.0615, 0.7923),
        ],
    )
    def test_the_wilson_interval(self, hits: int, n: int, low: float, high: float) -> None:
        assert wilson(hits, n) == pytest.approx((low, high), abs=1e-4)

    @pytest.mark.parametrize(("hits", "n"), [(0, 0), (4, 3), (-1, 3)])
    def test_an_impossible_count_is_refused(self, hits: int, n: int) -> None:
        with pytest.raises(ValueError, match="a proportion needs"):
            wilson(hits, n)

    def test_recall_counts_every_defect_run_and_skips_controls_and_clean_runs(self) -> None:
        runs = [
            run(("SHT-077", "shots[s05]")),
            run(("SHT-077", "shots[s05]")),
            run(),
            run(("SHT-077", "shots[s05]"), board=None),
        ]
        found = recall_by_rule(BOARDS, runs)
        assert list(found) == ["SHT-077"]
        assert (found["SHT-077"].hits, found["SHT-077"].n) == (2, 3)
        assert found["SHT-077"].rate == pytest.approx(2 / 3)


class TestAgreement:
    def test_the_published_nominal_example_gives_0_743(self) -> None:
        # Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability": 4 coders, 12 units.
        coders = [
            [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
            [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
            [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
            [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
        ]
        units = [[None if c[u] is None else str(c[u]) for c in coders] for u in range(12)]
        assert krippendorff_alpha(units) == pytest.approx(0.743, abs=5e-4)

    def test_perfect_agreement_is_one_and_one_category_is_undefined(self) -> None:
        assert krippendorff_alpha([["holds", "holds"], ["finding", "finding"]]) == 1.0
        assert krippendorff_alpha([["holds", "holds"], ["holds", "holds"]]) is None

    def test_a_unit_with_one_value_is_not_pairable(self) -> None:
        assert krippendorff_alpha([["holds", None], ["finding"]]) is None

    def test_the_units_of_repeat_runs_are_rules_on_each_board(self) -> None:
        runs = [
            run(results={"SHT-077": "finding", "SCR-040": "holds"}),
            run(results={"SHT-077": "finding", "SCR-040": "finding"}),
            run(board=None, results={"SHT-077": "holds"}),
            run(board=None, results={"SHT-077": "holds"}),
        ]
        assert alpha_over_runs(runs, "SHT-077") == 1.0
        # Units: SCR-040 (holds, finding), SHT-077 (finding, finding), clean SHT-077 (holds, holds).
        assert alpha_over_runs(runs) == pytest.approx(1 - 5 * 2 / 18)

    def test_an_unknown_result_is_refused(self) -> None:
        with pytest.raises(ValueError, match="a result is one of"):
            run(results={"SHT-077": "maybe"})


class TestAWholeRound:
    def test_the_score_of_a_round(self) -> None:
        runs = [
            run(("SHT-077", "shots[s05]"), ("SCR-040", "shots[s01]"), withdrawn=1),
            run(withdrawn=2),
            run(("SCR-040", "shots[s01]"), board=None),
        ]
        found = score(BOARDS, runs)
        assert (found.recall["SHT-077"].hits, found.recall["SHT-077"].n) == (1, 2)
        assert found.false_alarms == ()
        assert found.invented_quotes == 3
        assert found.alpha is None
