"""What the ledger export says of a cover's file: that it is one, the title it was asked to carry,
and the box its subject fills and the judge's decision, from the judge's record."""

from __future__ import annotations

from collections.abc import Mapping

from falkit.estimate_render import JsonObject
from falkit.judge_cover import BOX_FIELDS, SUBJECT_BOX_KEY
from falkit.plan_model import Step
from falkit.validate import is_whole

COVER_FIELD = "cover"
# Where the facts builder leaves the decision beside the file, until the cover claims it.
DECISION_FACT = "cover_decision"


def recorded_box(record: Mapping[str, object] | None) -> JsonObject | None:
    """The subject box a judge record holds, if it is the four whole numbers of a pixel box."""
    box = None if record is None else record.get(SUBJECT_BOX_KEY)
    if not isinstance(box, Mapping) or any(not is_whole(box.get(name)) for name in BOX_FIELDS):
        return None
    return {name: box[name] for name in BOX_FIELDS}


def recorded_decision(record: Mapping[str, object] | None) -> JsonObject | None:
    """The decision a judge record names and the tags of its findings, which the contract calls
    codes; None when the record names no decision."""
    name = None if record is None else record.get("decision")
    if not isinstance(name, str) or not name:
        return None
    tags = record.get("tags") if record is not None else None
    codes = [tag for tag in tags if isinstance(tag, str) and tag] if isinstance(tags, list) else []
    return {"name": name, "codes": codes} if codes else {"name": name}


def tie_cover(file: JsonObject, step: Step | None) -> None:
    """Moves the box facts found beside a file under its `cover` when the request is a cover, and
    drops them when it is not, so only a cover's file carries one. A call with no request (made
    with another input than planned) is a cover when the judge placed a box: only a cover gets one.
    """
    box = file.pop(SUBJECT_BOX_KEY, None)
    decision = file.pop(DECISION_FACT, None)
    if step is None:
        if box is not None:
            file[COVER_FIELD] = {SUBJECT_BOX_KEY: box}
        return
    cover = None if step.shows is None else step.shows.cover
    if cover is None:
        return
    found: JsonObject = {}
    if cover.title is not None:
        found["title"] = cover.title
    if box is not None:
        found[SUBJECT_BOX_KEY] = box
    if decision is not None:
        found["decision"] = decision
    file[COVER_FIELD] = found
