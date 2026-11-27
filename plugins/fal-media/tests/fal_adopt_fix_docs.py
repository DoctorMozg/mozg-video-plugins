"""What the tests of adopting a repaired picture share: the plate, its fixes, and the verdicts."""

from __future__ import annotations

from itertools import pairwise

from fal_adopt_docs import OLD_PLATE, OLD_SHOT, SHOT_FIELDS, plate_call, shot_call
from fal_plan_docs import LINK, Call, Json, clip_from, parsed, plan, plate, request, without_absent
from falkit.journal_rows import Head, Row
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.plan_model import Plan

FIX1_URL = "https://v3.fal.media/files/plate-fix1.png"
FIX2_URL = "https://v3.fal.media/files/plate-fix2.png"
FIX1_FILE_SHA = "c" * 64
FIX2_FILE_SHA = "d" * 64
FIX_PROMPT = "remove the second figure at the left edge; keep the rest of the picture"
FLAGGED = "a second figure stands at the left edge"


def fix_request(name: str, target: str) -> Json:
    """An edit of the picture `target` that `judge fix` would have added to the plan."""
    return request(
        id=name,
        kind="image",
        endpoint=EDIT_ENDPOINT,
        input={"prompt": FIX_PROMPT, "image_urls": [f"@ref:{target}"], "num_images": 1},
        depends_on=[target],
        fixes=target,
    )


def repaired_document(
    *fixes: str, plate_prompt: str = OLD_PLATE, shot_prompt: str = OLD_SHOT
) -> Json:
    """The plate repaired by a chain of fixes; the shot takes the last picture of the chain."""
    chain = ["plate", *fixes]
    requests = [plate(input={"prompt": plate_prompt})]
    requests += [fix_request(name, target) for target, name in pairwise(chain)]
    last = chain[-1]
    fields: Json = {**SHOT_FIELDS, "prompt": shot_prompt, "image_urls": [f"@ref:{last}"]}
    requests.append(clip_from(last, input=without_absent(fields)))
    return plan(*requests)


def repaired_film(*fixes: str, plate_prompt: str = OLD_PLATE, shot_prompt: str = OLD_SHOT) -> Plan:
    return parsed(repaired_document(*fixes, plate_prompt=plate_prompt, shot_prompt=shot_prompt))


def fix_call(
    tool_use_id: str = "f1",
    *,
    source: str = LINK,
    url: str | None = FIX1_URL,
    sha: str = FIX1_FILE_SHA,
) -> Call:
    """The call of an edit that took the picture at `source` and gave `url`."""
    payload: Json = {"prompt": FIX_PROMPT, "image_urls": [source], "num_images": 1}
    return Call(tool_use_id, EDIT_ENDPOINT, payload, url=url, file_sha256=sha, started=200.0)


def second_fix_call() -> Call:
    return fix_call("f2", source=FIX1_URL, url=FIX2_URL, sha=FIX2_FILE_SHA)


def repaired_run(*, second: bool = False) -> tuple[Call, ...]:
    """The calls that made the repaired film, the shot from the last picture of the chain."""
    last = FIX2_URL if second else FIX1_URL
    calls = [plate_call(), fix_call(), shot_call(link=last)]
    if second:
        calls.insert(2, second_fix_call())
    return tuple(calls)


def said(call: Call, by: str, verdict: str, *, reason: str | None = None, t: float = 600.0) -> Row:
    """A verdict row of the journal on the file of the call."""
    fields: dict[str, object] = {
        "by": by,
        "verdict": verdict,
        "file_sha256": call.file_sha256,
        "file": "out.png",
    }
    if reason is not None:
        fields["reason"] = reason
    return Row("verdict", t, Head(call.tool_use_id, call.endpoint), fields)
