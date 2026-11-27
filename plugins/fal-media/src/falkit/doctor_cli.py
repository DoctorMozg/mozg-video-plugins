"""The `falkit doctor` command: checks the setup and says what to fix; nothing is changed."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_SETUP
from falkit.doctor_checks import Checkup, Probes
from falkit.doctor_render import report_document, report_text, worst_of
from falkit.report_json import to_json

ProbesFactory = Callable[[], Probes]


class DoctorCommand:
    name = "doctor"
    summary = "check the setup and say what to fix; nothing is sent to fal or changed"

    def __init__(self, probes: ProbesFactory = Probes.here) -> None:
        # The machine is looked at when a run needs it, so a wrong option fails before any probe.
        self._probes = probes

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "One line for each check: ok, warn or fail, what was found, and what to do about it. "
            "The status is 0 when no check fails and 4 when one does. It starts claude, ffprobe "
            "and ffmpeg with their version flag and nothing else; no call goes to fal, no model "
            "is run, and falkit makes no file or folder. The key is never shown."
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        findings = Checkup(self._probes()).run()
        out.write(to_json(report_document(findings)) if args.json else report_text(findings))
        return EXIT_SETUP if worst_of(findings) == "fail" else EXIT_OK
