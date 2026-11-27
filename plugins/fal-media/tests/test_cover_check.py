"""The span an insert covers and which findings lie under it."""

from __future__ import annotations

import pytest
from fal_plan_docs import plan_of, request
from falkit.cover_check import check_covered, cover_in_rows, cover_of
from falkit.cover_span import Cover
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step
from falkit.qc_record import QcRecord

COVER = Cover("s02-cut1", 1.0, 3.0)


def finding(
    code: str = "pull_out",
    from_s: float | None = 1.5,
    to_s: float | None = 1.7,
    disposition: str = "open",
) -> QcRecord:
    return QcRecord(
        code,
        "motion",
        "blocker",
        disposition,  # type: ignore[arg-type]
        "judge",
        "none" if disposition == "open" else "user",
        from_s=from_s,
        to_s=to_s,
    )


class TestWhichFaultsLieUnderTheSpan:
    @pytest.mark.parametrize(
        ("from_s", "to_s", "under"),
        [
            (1.5, 1.7, True),
            (1.0, 3.0, True),
            (0.96, 1.2, True),
            (0.9, 1.2, False),
            (2.9, 3.04, True),
            (2.9, 3.1, False),
            (3.5, None, False),
            (2.0, None, True),
        ],
    )
    def test_a_fault_is_under_it_with_a_frame_of_slack(
        self, from_s: float, to_s: float | None, under: bool
    ) -> None:
        assert COVER.holds(from_s, to_s) is under

    def test_every_fault_still_to_be_mended_must_be_under_it(self) -> None:
        check_covered([finding(), finding("flash", 2.0, 2.2, "will_fix")], COVER, "m1-t1.mp4")

        with pytest.raises(Refusal, match=r"flash lies at 4 s.*stays a redo"):
            check_covered([finding(), finding("flash", 4.0, 4.1)], COVER, "m1-t1.mp4")

    def test_a_fault_awaiting_a_fix_counts_like_an_open_one(self) -> None:
        with pytest.raises(Refusal, match=r"flash lies at 4 s"):
            check_covered([finding("flash", 4.0, 4.1, "will_fix")], COVER, "m1-t1.mp4")

    def test_a_fault_with_no_time_is_not_under_it(self) -> None:
        with pytest.raises(Refusal, match=r"support has no time"):
            check_covered([finding("support", None, None)], COVER, "m1-t1.mp4")

    def test_a_fault_already_settled_is_not_asked_about(self) -> None:
        check_covered([finding("flash", 4.0, 4.1, "best_possible")], COVER, "m1-t1.mp4")


class TestTheSpanOfAnInsert:
    def step(self, over: str = "s02") -> Step:
        laid = request(id="x", insert={"over": over, "at_s": 1.0, "seconds": 2})
        return plan_of(laid).steps[0]

    def test_it_runs_from_the_insert_start_counted_from_the_kept_part(self) -> None:
        assert cover_of(self.step(), "s02", 0.5) == Cover("x", 1.5, 3.5)

    def test_an_insert_over_another_shot_has_no_span_here(self) -> None:
        with pytest.raises(Refusal, match=r"laid over s09, not over s02"):
            cover_of(self.step("s09"), "s02", 0)


class TestASpanThatIsNoSpan:
    @pytest.mark.parametrize("bounds", [(2.0, 2.0), (3.0, 1.0), (-1.0, 1.0)])
    def test_a_span_must_run_forward_from_0_s_or_later(self, bounds: tuple[float, float]) -> None:
        with pytest.raises(ValueError, match=r"the span must run"):
            Cover("s02-cut1", *bounds)

    def test_a_cover_names_the_shot_that_covers(self) -> None:
        with pytest.raises(ValueError, match=r"insert must name the shot"):
            Cover(" ", 0.0, 1.0)


class TestTheFieldOfARow:
    @pytest.mark.parametrize(
        "value",
        [
            None,
            {"insert": "a", "from_s": 1},
            {"insert": "", "from_s": 1, "to_s": 2},
            {"insert": "a", "from_s": 2, "to_s": 1},
            {"insert": "a", "from_s": -1, "to_s": 1},
            {"insert": "a", "from_s": 1, "to_s": 2, "extra": 1},
            {"insert": "a", "from_s": "1", "to_s": 2},
        ],
    )
    def test_a_field_that_is_not_a_span_reads_as_none(self, value: object) -> None:
        assert Cover.of_field(value) is None

    def test_no_row_gives_none(self) -> None:
        assert cover_in_rows([], "a" * 64) is None
