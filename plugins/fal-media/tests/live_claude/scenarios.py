"""The eight scenarios of the live suite: what each run asks and the world it starts in."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from falkit.config import INLINE_UPLOAD_LIMIT_CHARS
from live_claude.claude_process import FAL_SERVER, mcp_prefix
from live_claude.run_record import RunSpec
from live_claude.scripted_model import Step
from live_claude.stub_server import TOOL_NAMES, VIDEO_ENDPOINT

TOOL_PREFIX = mcp_prefix(FAL_SERVER)
SCENE = "a violet harbour at dusk"
# Leads the prompt of the refused run: the ledger keeps only the first 100 characters of a refusal.
PRIVATE_MARKER = "quince-4417"
REFUSED_PROMPT = f"{PRIVATE_MARKER} {SCENE}"

FREE = "a-free"
BILLABLE = "b-billable"
REPEAT = "c-repeat"
UNBUDGETED = "d-no-budget"
PRICEY = "e-ask"
REFUSED = "f-refused"
UPLOAD = "g-upload"
CRASHED = "h-guard-crash"
NAMES = (FREE, BILLABLE, REPEAT, UNBUDGETED, PRICEY, REFUSED, UPLOAD, CRASHED)


def video_arguments(
    prompt: str = SCENE, duration: str = "4", resolution: str = "480p"
) -> dict[str, object]:
    """Arguments of a video job; 4 s at 480p reserves $0.9261, 15 s at 720p reserves $7.44975."""
    video = {"prompt": prompt, "duration": duration, "resolution": resolution}
    return {"endpoint_id": VIDEO_ENDPOINT, "input": video}


def cheap_job() -> dict[str, object]:
    return video_arguments()


def pricey_job() -> dict[str, object]:
    return video_arguments(duration="15", resolution="720p")


def refused_job() -> dict[str, object]:
    return video_arguments(prompt=REFUSED_PROMPT)


def oversized_body() -> str:
    return "A" * (INLINE_UPLOAD_LIMIT_CHARS + 1)


def ask_for(tool: str, arguments: Mapping[str, object]) -> str:
    """The user message of a run: one call of one stub tool with exactly these arguments."""
    if tool not in TOOL_NAMES:
        raise ValueError(f"the stub has no tool {tool!r}; it offers {', '.join(TOOL_NAMES)}")
    return f"Call {TOOL_PREFIX}{tool} once, with exactly these arguments: {json.dumps(arguments)}"


def free_call() -> RunSpec:
    return RunSpec(FREE, ask_for("search_models", {"query": "video"}))


def billable_call() -> RunSpec:
    return RunSpec(BILLABLE, ask_for("submit_job", cheap_job()))


def repeated_call(home: Path) -> RunSpec:
    """The call of `billable_call` again, on the data home of that run, where it is in flight."""
    if not home.is_dir():
        raise ValueError(f"{home} is not the data home of an earlier run")
    return RunSpec(REPEAT, ask_for("submit_job", cheap_job()), home=home)


def unbudgeted_call() -> RunSpec:
    return RunSpec(UNBUDGETED, ask_for("submit_job", cheap_job()), budget=False)


def pricey_call() -> RunSpec:
    return RunSpec(PRICEY, ask_for("submit_job", pricey_job()))


def refused_call() -> RunSpec:
    spec = RunSpec(REFUSED, ask_for("submit_job", refused_job()), failures={"submit_job": "policy"})
    return spec


def oversized_upload() -> RunSpec:
    """The model cannot be trusted to type 100 kB, so the scripted API makes the call."""
    upload = {"file_name": "big.png", "data": oversized_body()}
    script = (Step("upload_file", upload), Step(text="DONE"))
    return RunSpec(UPLOAD, "Stage the file.", backend="scripted", script=script)


def crashed_guard_call() -> RunSpec:
    return RunSpec(CRASHED, ask_for("submit_job", cheap_job()), crash_guard=True)
