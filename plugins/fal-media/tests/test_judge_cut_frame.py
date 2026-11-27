"""A fault a take's first frame shows, when that frame is cut from another take by `@frame:`.

No edit reaches a cut frame, so the take it is cut from is drawn again, and the judged take is
drawn again from the frame at the same second of that redraw.
"""

from __future__ import annotations

import pytest
from fal_judge_docs import toy_plan
from fal_media_plan_docs import Uploads
from fal_plan_docs import CLIP, IMAGE_TO_VIDEO, Call, Json, parsed, request, shipped_schemas
from fal_plan_docs import status_for as status_of
from fal_redraw_docs import (
    CALM,
    SENTENCE,
    answer_of,
    correction,
    fault,
    framing_acts_on_takes,
    ids_in,
    request_in,
)
from falkit.judge_decision import Faults, FirstFrame, Standing, decide, standing_of, verdict_for
from falkit.judge_questions import JudgeQuestions
from falkit.judge_redraw import RedrawEdit, plan_redraw
from falkit.judge_redraw_prompt import amend_prompt
from falkit.ledger_cli_write import Refusal
from falkit.plan_status import PlanStatus

CLIP_PROMPT = "Mara walks to the end of the pier"
CLIP_INPUT: Json = {"duration": "4", "prompt": CLIP_PROMPT}
SPENT = "its chain already holds 2 redraws, the most allowed"
TAKEN = "other already took this output and has a call, so it is kept"
# The address each frame went up under, as the upload records would give it.
FRAMES = {
    f"@frame:{take}:{second}": f"https://v3.fal.media/files/heron/{take}-{second}.png"
    for take in ("clip", "clip-redraw2")
    for second in ("2", "3")
}
INHERITED = fault(in_first_frame=True)


def shot(source: str = "clip", step_id: str = "shot", second: str = "2") -> Json:
    """A take that starts from the frame at `second` of the take `source`."""
    return {
        "id": step_id,
        "kind": "video",
        "endpoint": IMAGE_TO_VIDEO,
        "input": {"prompt": "she turns", "image_url": f"@frame:{source}:{second}"},
        "depends_on": [source],
    }


def clip(step_id: str = "clip", **changes: object) -> Json:
    return request(id=step_id, input=CLIP_INPUT, **changes)


def clip_call() -> Call:
    return Call("c-clip", CLIP, CLIP_INPUT | {"end_user_id": "clip-a1"})


def shot_call(step_id: str = "shot", frame: str = "@frame:clip:2") -> Call:
    sent = {"prompt": "she turns", "image_url": FRAMES[frame], "end_user_id": f"{step_id}-a1"}
    return Call(f"c-{step_id}", IMAGE_TO_VIDEO, sent)


SPENT_CHAIN = (
    clip(),
    clip("clip-redraw1", redraws="clip"),
    clip("clip-redraw2", redraws="clip"),
    shot("clip-redraw2"),
)
TAKEN_CHAIN = (clip(), shot(), shot(step_id="other", second="3"))
TAKEN_CALLS = (clip_call(), shot_call(), shot_call("other", "@frame:clip:3"))


class Judged:
    """The plan of these requests against a ledger of these calls, and the answer about `shot`."""

    def __init__(self, requests: tuple[Json, ...], calls: tuple[Call, ...]) -> None:
        self.document = toy_plan(*requests)
        self.status: PlanStatus = status_of(parsed(self.document), *calls, media=Uploads(FRAMES))

    def redraw(self, questions: JudgeQuestions | None = None, **entries: object) -> RedrawEdit:
        answer = answer_of(self.document, "shot", CALM, questions, **entries)
        return plan_redraw(self.document, self.status, answer, shipped_schemas())

    def verdict(self, **entries: object) -> str:
        found = verdict_for(answer_of(self.document, "shot", CALM, None, **entries), self.status)
        return f"{found.decision}: {found.why}"

    def first_frame(self) -> FirstFrame | None:
        step = self.status.plan.step("shot")
        assert step is not None
        return standing_of(self.status, step).first_frame


@pytest.fixture
def judged() -> Judged:
    return Judged((clip(), shot()), (clip_call(), shot_call()))


class TestTheTakeItIsCutFromIsDrawnAgain:
    @pytest.mark.parametrize(
        ("questions", "entries"),
        [(None, {"anatomy": INHERITED}), (framing_acts_on_takes(), {"framing": INHERITED})],
        ids=["a fault an edit could mend in a still", "a fault of framing"],
    )
    def test_whatever_the_fault_the_take_gets_a_redraw_right_after_it_and_no_edit(
        self, judged: Judged, questions: JudgeQuestions | None, entries: Json
    ) -> None:
        edit = judged.redraw(questions, **entries)

        assert ids_in(edit) == ["clip", "clip-redraw1", "shot", "shot-redraw1"]
        assert edit.first_frame_fix is None
        assert edit.first_frame_redraw is not None
        assert edit.first_frame_redraw.request_id == "clip-redraw1"
        assert request_in(edit, "clip-redraw1")["redraws"] == "clip"

    def test_the_fault_is_said_in_the_prompt_of_the_take_it_is_cut_from(
        self, judged: Judged
    ) -> None:
        edit = judged.redraw(anatomy=INHERITED)

        again = request_in(edit, "clip-redraw1")["input"]
        prompt = amend_prompt(CLIP_PROMPT, [SENTENCE, correction("anatomy")])
        assert again == CLIP_INPUT | {"prompt": prompt}
        assert edit.prompt == "she turns"

    def test_the_redraw_of_the_judged_take_is_cut_from_that_redraw_at_the_same_second(
        self, judged: Judged
    ) -> None:
        edit = judged.redraw(anatomy=INHERITED)

        again = request_in(edit, "shot-redraw1")
        assert again["input"]["image_url"] == "@frame:clip-redraw1:2"  # type: ignore[index]
        assert "clip-redraw1" in again["depends_on"]  # type: ignore[operator]
        assert "clip" not in again["depends_on"]  # type: ignore[operator]
        assert request_in(edit, "shot")["input"]["image_url"] == "@frame:clip:2"  # type: ignore[index]

    def test_a_request_that_cuts_from_the_take_and_has_no_call_follows_its_redraw(self) -> None:
        later = clip("later") | {"input": {"duration": "4", "video_url": "@tail:clip:1"}}

        edit = Judged((clip(), shot(), later), (clip_call(), shot_call())).redraw(anatomy=INHERITED)

        assert request_in(edit, "later")["input"]["video_url"] == "@tail:clip-redraw1:1"  # type: ignore[index]
        assert edit.first_frame_redraw is not None
        assert edit.first_frame_redraw.repointed == ("later",)


class TestWhenTheTakeItIsCutFromCannotBeDrawnAgain:
    def test_a_take_with_both_redraws_spent_flags_the_judged_take_in_plain_words(self) -> None:
        calls = (shot_call(frame="@frame:clip-redraw2:2"),)

        with pytest.raises(Refusal) as refused:
            Judged(SPENT_CHAIN, calls).redraw(anatomy=INHERITED)

        assert str(refused.value) == (
            "shot shows a fault of its first frame, cut from clip-redraw2, and clip-redraw2 "
            f"cannot be drawn again first: {SPENT}; flag the take for the person"
        )

    def test_another_take_cut_from_it_with_a_call_keeps_it(self) -> None:
        with pytest.raises(Refusal, match=TAKEN):
            Judged(TAKEN_CHAIN, TAKEN_CALLS).redraw(anatomy=INHERITED)


class TestTheStandingOfACutFrame:
    def test_it_names_the_take_and_neither_the_take_nor_its_redraws_hold_it_back(
        self, judged: Judged
    ) -> None:
        assert judged.first_frame() == FirstFrame("clip", None, None, cut=True)

    @pytest.mark.parametrize(
        ("requests", "calls", "named", "blocker"),
        [
            (SPENT_CHAIN, (), "clip-redraw2", SPENT),
            (TAKEN_CHAIN, TAKEN_CALLS, "clip", TAKEN),
        ],
        ids=["spent", "taken"],
    )
    def test_a_spent_or_taken_take_blocks_an_edit_and_a_redraw_alike(
        self, requests: tuple[Json, ...], calls: tuple[Call, ...], named: str, blocker: str
    ) -> None:
        found = Judged(requests, calls).first_frame()

        assert found == FirstFrame(named, blocker, blocker, cut=True)

    @pytest.mark.parametrize(
        ("request_id", "blocker", "redraw_blocker"),
        [(None, None, None), ("clip", SPENT, None), ("clip", None, SPENT)],
        ids=["no take", "only an edit blocked", "only a redraw blocked"],
    )
    def test_a_cut_frame_without_its_take_or_with_two_blockers_is_refused(
        self, request_id: str | None, blocker: str | None, redraw_blocker: str | None
    ) -> None:
        with pytest.raises(ValueError, match="a cut frame names its take"):
            FirstFrame(request_id, blocker, redraw_blocker, cut=True)


class TestTheDecision:
    """The decision flags exactly when the redraw would refuse, and says which take is drawn."""

    def verdict(self, frame: FirstFrame, *, framing: int = 0) -> str:
        faults = Faults(2, critical=2, inherited=1, inherited_framing=framing)
        found = decide(faults, Standing("video", 0, False, (), first_frame=frame))
        return f"{found.decision}: {found.why}"

    @pytest.mark.parametrize("framing", [0, 1], ids=["not framing", "framing"])
    def test_a_take_that_can_be_drawn_again_is_drawn_before_the_judged_one(
        self, framing: int
    ) -> None:
        found = self.verdict(FirstFrame("clip", None, None, cut=True), framing=framing)

        assert found.startswith("redraw: a take with a critical fault")
        assert found.endswith("after a redraw of clip, the take its first frame is cut from")

    @pytest.mark.parametrize("framing", [0, 1], ids=["not framing", "framing"])
    def test_a_take_that_cannot_be_drawn_again_flags_the_judged_one(self, framing: int) -> None:
        found = self.verdict(FirstFrame("clip", SPENT, SPENT, cut=True), framing=framing)

        assert found == (
            "flag: its first frame, cut from clip, shows the fault too, and clip cannot be drawn "
            f"again first: {SPENT}"
        )

    def test_the_verdict_on_a_real_plan_names_the_redraw_the_edit_then_makes(
        self, judged: Judged
    ) -> None:
        found = judged.verdict(anatomy=INHERITED)

        assert found.startswith("redraw:")
        assert "after a redraw of clip" in found
        assert judged.redraw(anatomy=INHERITED).first_frame_redraw is not None

    def test_the_verdict_on_a_spent_take_flags_what_the_redraw_refuses(self) -> None:
        found = Judged(SPENT_CHAIN, ()).verdict(anatomy=INHERITED)

        assert found.startswith("flag: its first frame, cut from clip-redraw2")
        assert SPENT in found
