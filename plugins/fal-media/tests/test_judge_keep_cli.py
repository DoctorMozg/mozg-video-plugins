"""`falkit judge keep`: a redraw that came out worse is dropped and its takers go back."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fal_judge_docs import answered, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import framed_clip
from falkit.command import EXIT_OK, EXIT_REFUSED

MakeJudge = Callable[..., JudgeRig]
FRAMING = {
    "result": "fail",
    "evidence": "frame 1: a wide shot, the face is small",
    "fix": "The camera is close: the face and shoulders fill the frame.",
}


@pytest.fixture
def redrawn(make_judge: MakeJudge) -> JudgeRig:
    """A frame drawn again for its framing, with the take moved onto the redraw."""
    rig = make_judge(still("from", shows=shows(people=[person()])), framed_clip("from"))
    rig.lay(Laid("from"))
    answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "from"), framing=FRAMING))
    assert rig.redraw("from", answer).status == EXIT_OK
    return rig


def keep(rig: JudgeRig, step: str) -> tuple[int, str]:
    done = rig.run("keep", str(rig.plan_path), "--step", step)
    return done.status, done.err or done.out


def ids_of(rig: JudgeRig) -> list[object]:
    return [each["id"] for each in rig.plan_now()["requests"]]  # type: ignore[attr-defined]


class TestKeepingTheOriginal:
    def test_the_redraw_leaves_the_plan_and_the_take_takes_the_original_again(
        self, redrawn: JudgeRig
    ) -> None:
        assert "@ref:from-redraw1" in str(redrawn.request_now("shot"))

        status, text = keep(redrawn, "from-redraw1")

        assert status == EXIT_OK, text
        assert ids_of(redrawn) == ["from", "shot"]
        taker = redrawn.request_now("shot")
        assert "@ref:from-redraw1" not in str(taker)
        assert "@ref:from" in str(taker)
        assert "from" in taker["depends_on"]  # type: ignore[operator]
        assert "pointed back at from: shot" in text

    def test_a_request_that_is_no_redraw_or_fix_is_refused_and_the_plan_is_unchanged(
        self, redrawn: JudgeRig
    ) -> None:
        before = redrawn.plan_text()

        status, text = keep(redrawn, "from")

        assert status == EXIT_REFUSED
        assert "neither a redraw nor a fix" in text
        assert redrawn.plan_text() == before

    def test_a_taker_that_has_a_call_is_not_moved_and_the_plan_is_unchanged(
        self, redrawn: JudgeRig
    ) -> None:
        redrawn.lay(Laid("from-redraw1"), Laid("shot", kind="video", seconds=3.0))
        before = redrawn.plan_text()

        status, text = keep(redrawn, "from-redraw1")

        assert status == EXIT_REFUSED
        assert "already has a call" in text
        assert redrawn.plan_text() == before
