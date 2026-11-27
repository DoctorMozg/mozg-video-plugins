"""Plans and answers for the judge tests: people, props, stills, and an answer to a sheet."""

from __future__ import annotations

from typing import cast

from fal_plan_docs import ABSENT, CLIP, Json, parsed, plan, plate, request, without_absent
from falkit.judge_answer import Answer, check_answer
from falkit.judge_sheet import Sheet, build_sheet
from falkit.plan_input import REF_PREFIX

SUMMARY = "Nothing stands out."


def person(name: str = "Mara", **changes: object) -> Json:
    body: Json = {"name": name, "height_cm": 160, "wears": "a green coat"}
    return without_absent(body | changes)


def prop(name: str, size_cm: float, axis: str = "height") -> Json:
    return {"name": name, "size_cm": size_cm, "size_axis": axis}


def shows(**parts: object) -> Json:
    """A `shows` of the given parts (people, props, place); a part left out is not stated."""
    return without_absent(dict(parts))


def place(name: str = "the pier", **changes: object) -> Json:
    return {"name": name} | changes


def still(step_id: str = "scene", **changes: object) -> Json:
    """An image request that is fully described and shows what `changes` put in `shows`."""
    body = plate(id=step_id, input={"prompt": "Mara on the pier at dawn", "resolution": "2K"})
    body = without_absent(body | changes)
    if "input" not in changes:
        body["input"] = {"prompt": _naming("Mara on the pier at dawn", body), "resolution": "2K"}
    return body


def _naming(prompt: str, body: Json) -> str:
    """The prompt with each person and prop of the shows named, as a real prompt names them."""
    shown = cast("Json", body.get("shows") or {})
    listed = [cast("list[Json]", shown.get(part) or []) for part in ("people", "props")]
    names = [str(each["name"]) for part in listed for each in part]
    return " ".join([prompt, *(f"{name}." for name in names if name not in prompt)])


def refs(*targets: str) -> Json:
    return {"image_urls": [f"{REF_PREFIX}{target}" for target in targets]}


def a_clip_request(step_id: str = "shot", **changes: object) -> Json:
    return request(id=step_id, endpoint=CLIP, input={"duration": "4", "prompt": "waves"}) | changes


def toy_plan(*requests: Json, **changes: object) -> Json:
    return plan(*requests, contract_version="0.4.0", **changes)


def sheet_in(document: Json, step_id: str) -> Sheet:
    """The sheet of a request in a plan document, built as `falkit judge sheet` builds it."""
    plan = parsed(document)
    step = plan.step(step_id)
    assert step is not None, f"the plan has no request {step_id}"
    return build_sheet(plan, step)


def sheet_of(*requests: Json, step: str | None = None) -> Sheet:
    """The sheet of the last of the requests, or of the one named."""
    return sheet_in(toy_plan(*requests), step or str(requests[-1]["id"]))


def id_of(sheet: Sheet, key: str) -> str:
    [found] = [q.id for q in sheet.questions if q.key == key]
    return found


def everything_passes(sheet: Sheet) -> Json:
    """An answer document in which each plain question passes and each size is drawn right."""
    answers: Json = {}
    for question in sheet.questions:
        pair = question.scale
        if pair:
            measure = {"observed_ratio": pair.expected, "evidence": "measured in frame 1"}
            answers[question.id] = measure
        elif question.evidence_required:
            answers[question.id] = {"result": "pass", "evidence": "looked at in frame 1"}
        else:
            answers[question.id] = {"result": "pass"}
    return {"sheet": sheet.fingerprint, "answers": answers, "summary": SUMMARY}


def answered(sheet: Sheet, **by_key: object) -> Json:
    """The all-pass answer with the entries of some questions, named by key, replaced."""
    document = everything_passes(sheet)
    entries: Json = document["answers"]  # type: ignore[assignment]
    for key, entry in by_key.items():
        entries[id_of(sheet, key)] = entry
    return document


def failed(evidence: str = "frame 2, left third: a second person", fix: object = ABSENT) -> Json:
    """A failed entry; the sentence that repairs it is given with `fix`, else there is none."""
    entry: Json = {"result": "fail", "evidence": evidence}
    if fix is not ABSENT:
        entry["fix"] = fix
    return entry


def fixable(evidence: str = "frame 2, left third: a second person") -> Json:
    """A failed entry with the fix sentence a still needs."""
    return failed(evidence, "Remove the second person and keep the rest.")


def answer_of(sheet: Sheet, **by_key: object) -> Answer:
    """The checked answer for a still in which the given questions are answered as given."""
    return check_answer(sheet, answered(sheet, **by_key), fixable=True)


def take_answer_of(sheet: Sheet, **by_key: object) -> Answer:
    """The same for a take, whose faults need no fix sentence."""
    return check_answer(sheet, answered(sheet, **by_key), fixable=False)
