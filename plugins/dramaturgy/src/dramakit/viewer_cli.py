"""The `viewer` command: the key a blind viewer is held to, and the questions that build it."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_FAILED, EXIT_OK, Command
from dramakit.errors import DramaError
from dramakit.package_edit import read_package_file
from dramakit.package_loader import read_package
from dramakit.review_files import write_json_file
from dramakit.viewer_gate import report_json, report_markdown, run_gate
from dramakit.viewer_grade import RoundReader, grading_sheet, load_key
from dramakit.viewer_key import KeyBuilder, key_document
from dramakit.viewer_page import page_findings
from dramakit.viewer_round import (
    DEFAULT_NARRATION_RUNS,
    RoundParams,
    RoundWriter,
    dispatch_order,
    read_key,
)
from dramakit.viewer_viewing import read_viewing
from dramakit.viewer_why import add_why_probes, write_ask_sheet

LOG = logging.getLogger(__name__)


def viewer_command() -> Command:
    return Command(
        "viewer",
        "write the key of a blind viewer round, the sheet for its why probes and its arm folders",
        _configure,
    )


def _configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True, metavar="action")
    key = actions.add_parser(
        "key",
        help="write key.json: the probes a viewer of the finished film is asked",
        description="Write one probe for each story fact of the package (a package with no "
        "facts gets one for each beat's state_change), one for the call to action and one for "
        "each claim, with the three open questions; the brief's outcome is held in the key's "
        "`outcome` and graded through the open answer O2. A question that "
        "holds content words of its own answer is refused with the probe named. Exit status "
        "0, or 2 when the package cannot be read or a question leaks its answer. With --why, "
        "the why probes of the viewer-keeper's answer join the key after the others, linted the "
        "same way; an unknown beat_id or an empty question or answer is refused. The key is "
        "written afresh each time.",
    )
    key.add_argument("package", help="the production package, a JSON file")
    key.add_argument("--out", required=True, help="the key file to write")
    key.add_argument("--why", help="the answer of the viewer-keeper in ask mode, a JSON file")
    key.set_defaults(handler=_key)
    ask = actions.add_parser(
        "ask",
        help="write the sheet the viewer-keeper answers with why probes",
        description="Write why_sheet.md into the folder: the beats with their function, "
        "state_change, plants, pays_off and carried_by, the probe questions the key already "
        "holds, and the brief for writing why probes. Exit status 0, or 2 when the package "
        "cannot be read or the sheet written.",
    )
    ask.add_argument("package", help="the production package, a JSON file")
    ask.add_argument("folder", help="the folder to write the sheet into, made when missing")
    ask.set_defaults(handler=_ask)
    sheet = actions.add_parser(
        "grade-sheet",
        help="write the sheet the viewer-keeper grades the round's answers from",
        description="Collect every answer file of the round (open.runN.answer.json and "
        "probes.runN.answer.json of each arm, the control arm included), check each quote against "
        "the arm's transcript within 3 s of time_s and each frame_s against the sheets, withdraw "
        "evidence that is not found, and write the probe question, key answer, viewer answer and "
        "evidence of each answer. Open answers are listed with the key meanings so the keeper "
        "can mark the probes each one covers; with the brief's outcome shown, it also marks "
        "whether each O2 answer gives its main feeling, thought or action. Exit status 0, or 2 "
        "when a file cannot be used.",
    )
    sheet.add_argument("key", help="the key file, key.json")
    sheet.add_argument("round", help="the round folder")
    sheet.add_argument("out", help="the grading sheet to write, a markdown file")
    sheet.set_defaults(handler=_grade_sheet)
    gate = actions.add_parser(
        "gate",
        help="score the round from the keeper's grades and write viewer.report.json and .md",
        description="Read the grades of the viewer-keeper, refuse them when an answer has no "
        "grade, and give each probe a verdict: carried, missed by the narration, picture only "
        "by design, missed everywhere or UNCERTAIN. Credit needs a correct grade, found "
        "evidence and evidence_supports; a correct answer without them is marked memory. A "
        "probe the control arm answers right is marked guessable. The report goes into the "
        "round folder, with viewer.findings.json, which `review page --check` shows among the "
        "needs of the drama section. When the key holds an outcome, each O2 grade needs "
        "states_outcome, and the report gives one outcome line for each arm; a narration arm "
        "that does not state it counts as a meaning missed. Exit status 0 when every probe is "
        "carried or picture only by design and the outcome is not missed, 1 otherwise, 2 when a "
        "file cannot be used.",
    )
    gate.add_argument("key", help="the key file, key.json")
    gate.add_argument("round", help="the round folder")
    gate.add_argument("grades", help="the keeper's grades, a JSON file")
    gate.set_defaults(handler=_gate)
    view = actions.add_parser(
        "view",
        help="write the arm folders a blind viewer reads, from the key and a viewing",
        description="Write narration/, full/ and control/ into the round folder: the transcript "
        "of the film's mix, its contact sheets and the questions, with nothing of the package, "
        "the answers or the key. An arm folder that exists is never overwritten. Prints the order "
        "to dispatch the viewers and the answer file each saves to. Exit status 0, or 2 when the "
        "key or viewing cannot be read or an arm folder exists.",
    )
    view.add_argument("key", help="key.json written by `viewer key`")
    view.add_argument("viewing", help="viewing.json written by `ffkit viewing`")
    view.add_argument("round", help="the round folder to write")
    view.add_argument(
        "--runs",
        type=int,
        default=DEFAULT_NARRATION_RUNS,
        help="runs of the narration arm: an open run and a probe run each (default %(default)s)",
    )
    view.set_defaults(handler=_view)


def _key(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    file = read_package_file(Path(args.package))
    package = read_package(file.document, str(file.path))
    builder = KeyBuilder(package)
    builder.add_package_probes()
    if args.why is not None:
        add_why_probes(builder, Path(args.why))
    write_json_file(Path(args.out), key_document(package, file.path, builder))
    out.write(f"key: {len(builder.probes)} probes written to {args.out}\n")
    return EXIT_OK


def _ask(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    file = read_package_file(Path(args.package))
    package = read_package(file.document, str(file.path))
    builder = KeyBuilder(package)
    builder.add_package_probes()
    out.write(f"ask: sheet written to {write_ask_sheet(package, builder, Path(args.folder))}\n")
    return EXIT_OK


def _grade_sheet(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    key = load_key(Path(args.key))
    answers = RoundReader(Path(args.round), key).answers()
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(grading_sheet(key, answers), encoding="utf-8")
    withdrawn = sum(1 for each in answers if each.evidence.status == "not_found")
    out.write(
        f"grade-sheet: {len(answers)} answers, {withdrawn} with withdrawn evidence, to {target}\n"
    )
    return EXIT_OK


def _gate(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    folder = Path(args.round)
    report = run_gate(load_key(Path(args.key)), folder, Path(args.grades))
    write_json_file(folder / "viewer.report.json", report_json(report))
    (folder / "viewer.report.md").write_text(report_markdown(report), encoding="utf-8")
    write_json_file(folder / "viewer.findings.json", page_findings(report))
    out.write(f"gate: {report.summary}\nreport: {folder / 'viewer.report.md'}\n")
    return EXIT_OK if report.passed else EXIT_FAILED


def _view(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if args.runs < 1:
        raise DramaError(f"--runs must be 1 or more, got {args.runs}")
    key = read_key(Path(args.key))
    viewing = read_viewing(Path(args.viewing))
    round_dir = Path(args.round)
    RoundWriter(key, viewing, round_dir).write()
    out.write(f"view: arms written to {round_dir}\n")
    for line in dispatch_order(round_dir, RoundParams(args.runs)):
        out.write(line + "\n")
    return EXIT_OK
