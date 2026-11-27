"""Plans, answers and edits for the redraw tests: a still or a take judged, the edit it makes."""

from __future__ import annotations

from dataclasses import replace

from fal_judge_docs import answered, person, shows, still, toy_plan
from fal_motion_docs import facts_of, framed_clip, scan_of
from fal_plan_docs import (
    IMAGE_TO_VIDEO,
    LINK,
    PLATE,
    Call,
    Json,
    demo_marker,
    parsed,
    shipped_schemas,
)
from fal_plan_docs import status_for as status_of
from falkit.failure_registry import shipped_registry
from falkit.judge_answer import Answer, check_answer
from falkit.judge_questions import FRAMING_KEY, FRAMING_TAG, JudgeQuestions, shipped_questions
from falkit.judge_redraw import RedrawEdit, plan_redraw
from falkit.judge_sheet import build_sheet
from falkit.judge_take_scan import TakeScan

SENTENCE = "Remove the second person and keep the rest."
CALM = scan_of(48)
SHOWN: Json = {"prompt": "Mara on the pier at dawn", "resolution": "2K"}
SCENE_CALL = Call("c-scene", PLATE, SHOWN, url=LINK)
FRAME_CALL = Call("c-from", PLATE, SHOWN, url=LINK)
TAKE_CALL = Call(
    "c-shot",
    IMAGE_TO_VIDEO,
    {"prompt": "she turns", "image_url": LINK, "end_user_id": demo_marker("shot", 1)},
)


def framing_acts_on_takes() -> JudgeQuestions:
    """The shipped questions, with the framing of a take weighed as major so that it acts.

    The shipped data weighs it minor on a take, so a take's inherited framing fault is made
    here by hand.
    """
    return JudgeQuestions(
        tuple(
            replace(each, severity="major") if each.id == FRAMING_KEY else each
            for each in shipped_questions().questions
        )
    )


def framing_by_tag_acts_on_takes() -> JudgeQuestions:
    """The shipped questions, with the gaze question made major and tagged framing.

    It is framing by its tag alone: no question of its id is the framing question.
    """
    return JudgeQuestions(
        tuple(
            replace(each, severity="major", tag=FRAMING_TAG) if each.id == "gaze_position" else each
            for each in shipped_questions().questions
        )
    )


def scene(step_id: str = "scene", **changes: object) -> Json:
    """A still with a person in it, as most judged pictures are."""
    return still(step_id, shows=shows(people=[person()]), **changes)


def fix_of(target: str, number: int, root: str | None = None) -> Json:
    """`<root>-fix<number>` as `judge fix` writes it, repairing `target`."""
    return still(
        f"{root or target}-fix{number}",
        fixes=target,
        depends_on=[target],
        input={"prompt": "repair", "image_urls": [f"@ref:{target}"]},
    )


def redraw_request(number: int, root: str = "scene", **changes: object) -> Json:
    """`<root>-redraw<number>` as `judge redraw` writes it."""
    return scene(f"{root}-redraw{number}", redraws=root, **changes)


def holder(of: str, step_id: str = "taker") -> Json:
    """A picture made from the output of another request."""
    return still(
        step_id,
        input={"prompt": "closer", "image_urls": [f"@ref:{of}"]},
        depends_on=[of],
    )


def answer_of(
    document: Json,
    judged: str,
    scan: TakeScan | None = None,
    questions: JudgeQuestions | None = None,
    **entries: object,
) -> Answer:
    """The checked answer to the sheet of `judged`, the given questions answered as given."""
    plan = parsed(document)
    step = plan.step(judged)
    assert step is not None, f"the plan has no request {judged}"
    sheet = build_sheet(plan, step, questions, None if scan is None else facts_of(scan))
    return check_answer(sheet, answered(sheet, **entries), fixable=True)


def fault(sentence: str = SENTENCE, **more: object) -> Json:
    return {
        "result": "fail",
        "evidence": "frame 2, left third: a second person",
        "fix": sentence,
    } | more


def redraw_for(
    requests: tuple[Json, ...],
    judged: str,
    *calls: Call,
    scan: TakeScan | None = None,
    questions: JudgeQuestions | None = None,
    **entries: object,
) -> RedrawEdit:
    """The redraw `judge redraw` would make for the request judged, in a plan of these requests."""
    document = toy_plan(*requests)
    answer = answer_of(document, judged, scan, questions, **entries)
    status = status_of(parsed(document), *calls)
    return plan_redraw(document, status, answer, shipped_schemas())


def take_of(first: str | None = "from", last: str | None = None, **parts: object) -> Json:
    return framed_clip(first, last, **parts)


def ids_in(edit: RedrawEdit) -> list[str]:
    requests = edit.document["requests"]
    assert isinstance(requests, list)
    return [str(each["id"]) for each in requests]


def request_in(edit: RedrawEdit, step_id: str) -> Json:
    requests = edit.document["requests"]
    assert isinstance(requests, list)
    found: Json = next(each for each in requests if each["id"] == step_id)
    return found


def correction(tag: str, *, writing: bool = False) -> str:
    """The sentence the failure registry adds to a redraw prompt for a fault of this tag, or its
    variant for a shot about writing."""
    record = shipped_registry().records[tag]
    found = record.writing_correction if writing else record.correction
    assert found is not None, tag
    return found
