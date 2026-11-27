"""A laid chain of redraws for the writer tests, and the `write` command run on it."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

from fal_judge_docs import person, prop, shows, still
from fal_judge_rig import JudgeRig
from fal_plan_docs import Json
from fal_recast_docs import Outcome
from falkit.cli import build_parser, execute
from falkit.write_cli import WriteCommand

ANCHOR = "Mara: a woman in her fifties, grey bob, a green coat."
ROLE = "Image 1 is the pier plate, keep its layout and light."
DRAFT = (
    f"{ROLE} {ANCHOR} Mara stands at the end of the pier at dawn with a lantern. "
    "Soft light, low mist."
)
SHOWN = shows(people=[person()], props=[prop("lantern", 30)])
FRAMING: Json = {"result": "fail", "evidence": "the face is small", "fix": "The camera is close."}


def scene(step_id: str, prompt: str = DRAFT, **changes: object) -> Json:
    return still(
        step_id, **({"shows": SHOWN, "input": {"prompt": prompt, "resolution": "2K"}} | changes)
    )


def chain(second_prompt: str = "Mara on the pier, close, with a lantern.") -> list[Json]:
    """A root and two redraws of it; the writer is to write the last."""
    return [
        scene("scene"),
        scene("scene-redraw1", second_prompt, redraws="scene"),
        scene("scene-redraw2", DRAFT + " The camera is close.", redraws="scene"),
    ]


def file_record(rig: JudgeRig, key: str, fails: dict[str, Json], tag: str = "framing") -> None:
    """The `.judge.json` a judge left beside a fetched file, with the questions that failed."""
    file = rig.files[key]
    document: Json = {
        "schema_version": 1,
        "decision": "redraw",
        "sha256": rig.calls[-1].file_sha256,
        "questions": [{"id": name, "tag": tag} for name in fails],
        "answers": dict(fails),
    }
    file.with_name(file.name + ".judge.json").write_text(json.dumps(document), encoding="utf-8")


def run_write(rig: JudgeRig, *argv: str) -> Outcome:
    command = WriteCommand(rig.sources)
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            args = build_parser([command]).parse_args(["write", *argv])
        status = execute(command, args, out, err)
    except SystemExit as stop:
        return Outcome(int(str(stop.code)), out.getvalue(), err.getvalue())
    return Outcome(status, out.getvalue(), err.getvalue())


def prompt_file(rig: JudgeRig, text: str, name: str = "written.txt") -> Path:
    path = rig.folder / name
    path.write_text(text, encoding="utf-8")
    return path
