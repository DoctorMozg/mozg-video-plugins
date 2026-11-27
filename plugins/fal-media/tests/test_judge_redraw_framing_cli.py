"""`falkit judge redraw` of a take whose first frame shows a fault of framing, end to end."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import answered, fixable, person, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import framed_clip, scan_of
from fal_redraw_docs import framing_acts_on_takes
from falkit import judge_sheet
from falkit.command import EXIT_OK, EXIT_REFUSED

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
CLOSE = "The camera is close: the face and shoulders fill the frame."
CALM = scan_of(72)
FRAMING = {
    "result": "fail",
    "evidence": "frame 1: a wide shot, the face is small",
    "fix": CLOSE,
    "in_first_frame": True,
}


def redraw_of(step_id: str, root: str) -> dict[str, object]:
    # Its own prompt, since two requests with one input would match the same call.
    return still(step_id, shows=SHOWS, redraws=root, input={"prompt": f"{step_id} of {root}"})


@pytest.fixture(autouse=True)
def framing_of_a_take_acts(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shipped data weighs the framing of a take as minor, so it would never act here."""
    monkeypatch.setattr(judge_sheet, "shipped_questions", framing_acts_on_takes)


def take_with(make_judge: MakeJudge, *frames: dict[str, object], first: str = "from") -> JudgeRig:
    """The frames laid and drawn, a take that starts from `first`, and its scan kept."""
    rig = make_judge(*frames, framed_clip(first))
    rig.lay(*(Laid(str(each["id"])) for each in frames), Laid("shot", kind="video", seconds=3.0))
    rig.keep_scan("shot", CALM)
    return rig


def take_answer(rig: JudgeRig) -> Path:
    """Its own anatomy failed, which is critical, and the framing the first frame shows too."""
    return rig.write_answer(
        answered(rig.take_sheet("shot", CALM), anatomy=fixable(), framing=FRAMING)
    )


def ids_of(rig: JudgeRig) -> list[object]:
    found = rig.plan_now()["requests"]
    assert isinstance(found, list)
    return [each["id"] for each in found]


class TestTheFrameIsDrawnAgain:
    @pytest.fixture
    def rig(self, make_judge: MakeJudge) -> JudgeRig:
        return take_with(make_judge, still("from", shows=SHOWS))

    def test_the_plan_gets_a_redraw_of_the_frame_and_of_the_take_and_says_so(
        self, rig: JudgeRig
    ) -> None:
        done = rig.redraw("shot", take_answer(rig))

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["from", "from-redraw1", "shot", "shot-redraw1"]
        assert rig.request_now("from-redraw1")["redraws"] == "from"
        assert "first frame drawn again first: from-redraw1 redraws from" in done.out
        assert "send from-redraw1 first" in done.out

    def test_json_tells_the_redraw_of_the_frame_and_no_fix(self, rig: JudgeRig) -> None:
        done = rig.redraw("shot", take_answer(rig), "--json")

        report = json.loads(done.out)
        assert report["first_frame_fix"] is None
        frame = report["first_frame_redraw"]
        assert (frame["request"], frame["root"], frame["number"]) == ("from-redraw1", "from", 1)
        assert CLOSE in frame["prompt"]

    def test_the_take_made_keeps_the_frame_it_took(self, rig: JudgeRig) -> None:
        rig.redraw("shot", take_answer(rig))

        assert rig.request_now("shot")["input"]["image_url"] == "@ref:from"  # type: ignore[index]
        again = rig.request_now("shot-redraw1")
        assert again["input"]["image_url"] == "@ref:from-redraw1"  # type: ignore[index]


class TestWhenTheFrameCannotBeDrawnAgain:
    @pytest.fixture
    def spent(self, make_judge: MakeJudge) -> JudgeRig:
        frames = (
            still("from", shows=SHOWS),
            redraw_of("from-redraw1", "from"),
            redraw_of("from-redraw2", "from"),
        )
        return take_with(make_judge, *frames, first="from-redraw2")

    def test_the_decision_is_flag_and_the_plan_is_left_as_it_was(self, spent: JudgeRig) -> None:
        before = spent.plan_text()

        done = spent.redraw("shot", take_answer(spent))

        assert done.status == EXIT_REFUSED
        assert "the decision is flag" in done.err
        assert "cannot be drawn again first" in done.err
        assert spent.plan_text() == before

    def test_judge_record_says_the_same_flag_and_why(self, spent: JudgeRig) -> None:
        done = spent.record("shot", take_answer(spent))

        assert done.status == EXIT_OK, done.err
        assert "judged shot-t1.mp4 (request shot, video): flag" in done.out
        assert "its first frame from-redraw2 shows the fault too" in done.out
        assert "cannot be drawn again first" in done.out
        assert "flagged for the person" in done.out
