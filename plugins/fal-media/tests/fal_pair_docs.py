"""A cut between two fetched takes, judged on their own and at the joint, for the joint tests."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from fal_judge_docs import a_clip_request, answered
from fal_judge_rig import JudgeRig, Laid
from fal_media_check_docs import ProbeByName
from fal_motion_docs import scan_of
from fal_plan_docs import Json
from fal_recast_docs import Outcome
from falkit.command import EXIT_OK
from falkit.fetch_process import ProcessResult, ToolMissingError
from falkit.journal_rows import Head

MakeJudge = Callable[..., JudgeRig]
CALM = scan_of(72)
OUT: Json = {
    "id": "j1",
    "with": "next",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": ["the rope in his right hand"],
}
IN: Json = OUT | {"with": "shot", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}
SAYS = "A: two people, one rope; B: two people, one rope"
# P3 prop_hand_state is major on a cut.
SLIPPED = {
    "result": "fail",
    "evidence": "A2: the rope in his right hand; B1: in his left",
    "fix": "The rope stays in his right hand.",
    "frames": ["A2", "B1"],
}


class Drawing:
    """ffprobe answers as the rig's fake does; ffmpeg draws every picture it is asked for."""

    def __init__(self, probe: ProbeByName, *, ffmpeg: bool = True) -> None:
        self._probe = probe
        self._ffmpeg = ffmpeg
        self.decoded: list[str] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[0] != "ffmpeg":
            return self._probe.run(args, timeout)
        if not self._ffmpeg:
            raise ToolMissingError("ffmpeg is not installed")
        if "-i" in args:
            self.decoded.append(Path(args[list(args).index("-i") + 1]).name)
        for each in args:
            if each.endswith(".png"):
                Path(each).write_bytes(b"png")
        return ProcessResult(0, "", "")


def cut_rig(make_judge: MakeJudge, *extra: Json) -> JudgeRig:
    """`shot` cuts into `next` at j1; both takes are fetched and their scans kept."""
    rig = make_judge(
        a_clip_request("shot", joins=[OUT]),
        a_clip_request("next", joins=[IN], input={"duration": "4", "prompt": "a pier"}),
        *extra,
    )
    rig.lay(Laid("shot", kind="video"), Laid("next", kind="video"))
    rig.keep_scan("shot", CALM)
    rig.keep_scan("next", CALM)
    return rig


def pass_take(rig: JudgeRig, step: str) -> None:
    """Files an all-pass answer to the take's own sheet."""
    document = answered(rig.take_sheet(step, CALM))
    # The rig builds the sheet without the joint's out point, so its code is left out.
    del document["sheet"]
    done = rig.record(step, rig.write_answer(document, f"{step}.answer.json"))
    assert done.status == EXIT_OK, done.err


def passed_cut(make_judge: MakeJudge, *extra: Json) -> JudgeRig:
    rig = cut_rig(make_judge, *extra)
    pass_take(rig, "shot")
    pass_take(rig, "next")
    return rig


def answer_joint(rig: JudgeRig, **changes: object) -> Outcome:
    """Files the pair judge's answer at j1: every question passes unless `changes` say not."""
    answers: Json = {f"P{n}": {"result": "pass", "evidence": SAYS} for n in range(1, 8)}
    document: Json = {"answers": answers | changes, "summary": "The joint holds."}
    path = rig.write_answer(document, "pair.answer.json")
    return rig.run("pair", str(rig.plan_path), "--join", "j1", "--answer", str(path))


def send_back(rig: JudgeRig, step: str) -> None:
    """The user's redo of the take's file, as `falkit review` files it."""
    call = next(each for each in rig.calls if each.tool_use_id == f"{step}-c1")
    fields = {"by": "user", "verdict": "redo", "file_sha256": call.file_sha256, "reason": "no"}
    rig.journal.add("verdict", Head(call.tool_use_id, call.endpoint), fields)


def status_json(rig: JudgeRig) -> Json:
    done = rig.run("status", str(rig.plan_path), "--json")
    assert done.status == EXIT_OK, done.err
    return json.loads(done.out)  # type: ignore[no-any-return]
