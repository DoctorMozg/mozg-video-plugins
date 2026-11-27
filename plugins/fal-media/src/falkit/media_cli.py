"""The `falkit media` command: makes the local files and tails of a plan ready to be uploaded."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING, EXIT_SETUP, PROG, refuse
from falkit.fetch_process import ProcessRunner, ToolMissingError
from falkit.media_cut import MediaCutter
from falkit.media_prepare import MediaMaker, MediaPreparer, Preparation
from falkit.media_render import prepared_document, prepared_text, problems_text
from falkit.plan_input import media_in
from falkit.plan_inspect import Inspected, inspect_plan, status_of
from falkit.plan_render import check_text, ledger_notice, uploads_notice
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.speech_split import LineSplitter, read_alignment, split_document, split_text
from falkit.strict_json import read_json_file
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

# Made when a run needs it: the runner that looks at and cuts files, and the folder they go to.
MakerFactory = Callable[[ProcessRunner, Path], MediaMaker]

_PREPARE = (
    "make the files that the @file:, @tail:, @slice: and @part: strings of a request stand for, "
    "and print the two steps that put each up; exit 0 when every file is up, 75 when files wait "
    "for an upload, 1 on a problem"
)
_SPLIT = (
    "cut a voice line in two before word N: two WAV parts with 0.1 s fades and a timestamps "
    "file for each, never replacing a file; exit 0 when done, 1 on a problem, 4 without ffmpeg"
)


class MediaCommand:
    name = "media"
    summary = "make the local files, tails, slices and parts of a plan ready to upload"

    def __init__(
        self, sources: PlanSources | None = None, makers: MakerFactory = MediaCutter
    ) -> None:
        # Opened when a run needs them, so a missing plan file fails before any of them is read.
        self._sources = PlanSources() if sources is None else sources
        self._makers = makers

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="media_command", required=True, metavar="action")
        sub = actions.add_parser("prepare", help=_PREPARE, description=_PREPARE)
        sub.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json to read")
        sub.add_argument(
            "--step", required=True, metavar="ID", help="the request whose files to make ready"
        )
        sub.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

        split = actions.add_parser("split", help=_SPLIT, description=_SPLIT)
        split.add_argument("audio", type=Path, metavar="AUDIO", help="the voice line to cut")
        split.add_argument(
            "--timestamps", required=True, type=Path, metavar="FILE", help="its timestamps JSON"
        )
        split.add_argument(
            "--at-word",
            required=True,
            type=int,
            metavar="N",
            help="the 1-based word that opens the second part",
        )
        split.add_argument(
            "--out", type=Path, metavar="DIR", help="where the parts go; default the audio's folder"
        )
        split.add_argument(
            "--names",
            nargs=2,
            metavar=("A", "B"),
            help="names of the parts; default <stem>a, <stem>b",
        )
        split.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.media_command == "split":
            return self._split(args, out, err)
        what = inspect_plan(args.plan, self._sources)
        review = what.review
        plan = review.plan
        # A fault of the plan as a whole stops every request, as it does for `plan next`.
        if plan is None or review.plan_problems:
            return self._refuse(what, args, out, err)
        step = plan.step(args.step)
        if step is None:
            ids = clipped(", ".join(item.id for item in plan.steps))
            raise ValueError(f"the plan has no request {quoted(args.step)}; its requests are {ids}")
        if not media_in(step.input):
            return self._show(what.path, Preparation(step.id), args.json, out, err)
        wrong = review.input_problems.get(step.id, ())
        if wrong:
            stopped = Preparation(step.id, problems=tuple(f"{step.id}: {item}" for item in wrong))
            return self._show(what.path, stopped, args.json, out, err)
        status = status_of(what, self._sources)
        records = self._sources.uploads()
        folder = plan.prepared_folder()
        LOG.info("request %s: the files are made in %s", step.id, folder)
        maker = self._makers(self._sources.runner(), folder)
        result = MediaPreparer(maker, records).prepare(status, step.id)
        err.write(ledger_notice(status) + uploads_notice(status))
        return self._show(what.path, result, args.json, out, err)

    def _split(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        alignment = read_alignment(read_json_file(args.timestamps, "the timestamps"))
        names = tuple(args.names or (f"{args.audio.stem}a", f"{args.audio.stem}b"))
        folder = args.out or args.audio.parent
        try:
            result = LineSplitter(self._sources.runner()).split(
                args.audio, alignment, args.at_word, folder, (names[0], names[1])
            )
        except ToolMissingError as error:
            return refuse(PROG, err, error, EXIT_SETUP)
        out.write(split_document(result) if args.json else split_text(result))
        return EXIT_OK

    @staticmethod
    def _refuse(what: Inspected, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        LOG.warning("plan %s: %d problem(s) stop it", what.path, len(what.review.problems))
        if args.json:
            stopped = Preparation(args.step, problems=what.review.problems)
            out.write(to_json(prepared_document(what.path, stopped)))
        else:
            err.write(check_text(what.path, what.review))
        return EXIT_FAILED

    @staticmethod
    def _show(path: str, result: Preparation, as_json: bool, out: TextIO, err: TextIO) -> int:
        if as_json:
            out.write(to_json(prepared_document(path, result)))
        else:
            out.write(prepared_text(path, result))
            if result.problems:
                err.write(problems_text(path, result))
        if result.problems:
            return EXIT_FAILED
        return EXIT_PENDING if result.pending else EXIT_OK
