"""The `gates` command: the questions a run puts to the user, by runtime, and who asks each."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.autonomy import GateMode, read_autonomy
from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.errors import DramaError
from dramakit.export_text import tidy_number, tokens_phrase
from dramakit.gates import Asked, GateRow, Runs, keep_first, one_question
from dramakit.gates_loader import GatePlanSource
from dramakit.package import Package
from dramakit.package_loader import read_document, read_package
from dramakit.rules import Mode
from dramakit.stages import STAGES, Needs, member_at, require_parts
from dramakit.text import counted, one_line
from dramakit.view import INDENT

LOG = logging.getLogger(__name__)

# The gates follow from the runtime and the mode, which the brief gives; nothing later is read.
NEEDS: Needs = require_parts("brief")


def gates_command(load: GatePlanSource) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Print the gates of a production package: the row of the gate table that its runtime "
            "takes (a runtime between two rows takes the longer, one under 30 s the first), the "
            "questions that row puts to the user, and the skill that asks each: the last skill "
            "of its set that runs in the project. A run contract beside the package "
            "(`dramakit autonomy`) merges the questions: brief-and-final keeps the first and asks "
            "every later gate once, final-only asks every gate once. The package is not "
            "changed, and the exit status is 0 whenever the gates are printed."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("--json", action="store_true", help="print the gates as JSON")
        parser.set_defaults(handler=_handler(load))

    return Command("gates", "print the gates of a package and the skill that asks each", configure)


def _handler(load: GatePlanSource) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package_file = Path(args.package)
        document = read_document(package_file)
        package = read_package(document, str(package_file), needs=NEEDS)
        plan = load()
        runs = _runs(package.brief.mode, document)
        contract = read_autonomy(package_file)
        mode = GateMode.EVERY if contract is None else contract.gates
        try:
            row = _merged(plan.row_for(package.brief.runtime_s), mode)
            asked = plan.ask(row, runs)
        except ValueError as error:
            raise DramaError(f"{package_file}: {error}") from error
        LOG.info(
            "gates of %s: the row up to %d s, %d questions, gates %s",
            package_file,
            row.up_to_s,
            len(asked),
            mode.value,
        )
        idle = [stage.skill for stage in STAGES if not runs(stage.skill)]
        if args.json:
            document = {**_as_dict(package, row, asked, idle), "gate_mode": mode.value}
            out.write(json.dumps(document, indent=2) + "\n")
        else:
            merged = "" if mode is GateMode.EVERY else f" (run contract: gates {mode.value})"
            out.write(_text(package, row, asked, idle, merged) + "\n")
        return EXIT_OK

    return handle


def _merged(row: GateRow, mode: GateMode) -> GateRow:
    if mode is GateMode.BRIEF_AND_FINAL:
        return keep_first(row)
    if mode is GateMode.FINAL_ONLY:
        return one_question(row)
    return row


def _runs(mode: Mode, document: object) -> Runs:
    """A skill runs when the mode needs a part its stage writes, or the package holds one."""
    stages = {stage.skill: stage for stage in STAGES}

    def runs(skill: str) -> bool:
        stage = stages[skill]
        return any(part.is_needed_in(mode) or _holds(document, part.path) for part in stage.parts)

    return runs


def _holds(document: object, path: str) -> bool:
    """Whether the package file has something at `path`; null and an empty list are nothing."""
    return member_at(document, path) not in (None, "", [], {})


def _text(
    package: Package, row: GateRow, asked: tuple[Asked, ...], idle: list[str], merged: str
) -> str:
    brief = package.brief
    lines = [
        f"{one_line(package.package_id)}: {tidy_number(brief.runtime_s)} s, {brief.mode.value}; "
        f"the row up to {row.up_to_s} s asks {counted(len(asked), 'question')}{merged}"
    ]
    width = max(len(each.question.label) for each in asked)
    for each in asked:
        silent = f"; {_asks_nothing(each.silent)}" if each.silent else ""
        lines.append(f"{INDENT}{each.question.label:<{width}}  asked by {each.asked_by}{silent}")
    if idle:
        lines.append(f"not run in this project: {', '.join(idle)}")
    return "\n".join(lines)


def _asks_nothing(skills: tuple[str, ...]) -> str:
    return f"{tokens_phrase(skills)} {'asks' if len(skills) == 1 else 'ask'} nothing"


def _as_dict(
    package: Package, row: GateRow, asked: tuple[Asked, ...], idle: list[str]
) -> dict[str, object]:
    return {
        "package_id": package.package_id,
        "runtime_s": tidy_number(package.brief.runtime_s),
        "mode": package.brief.mode.value,
        "row_up_to_s": row.up_to_s,
        "not_run": idle,
        "questions": [
            {
                "gates": list(each.question.gates),
                "per_act": each.question.per_act,
                "asked_by": each.asked_by,
                "silent": list(each.silent),
            }
            for each in asked
        ],
    }
