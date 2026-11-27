"""The `plan` command: the clips that hold the beats of each scene of a generated package."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.clip_plan import plan_clips
from dramakit.clip_plan_view import plan_text
from dramakit.errors import DramaError
from dramakit.package_loader import load_package
from dramakit.sources import Sources
from dramakit.stages import Needs, require_parts
from dramakit.subject import Unavailable

LOG = logging.getLogger(__name__)

# The planner runs once the scenes are written, before their shots, so nothing later is needed.
NEEDS: Needs = require_parts("brief", "script.beats", "scenes")


def plan_command(sources: Sources) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Propose the clips that hold the beats of each scene of a generated or mixed package: "
            "whole seconds inside the clip window of the generator profile, at its price per "
            "beat, cut at every scene boundary and at the scene limit. A scene that cannot be "
            "planned (no time, footage shots) is listed with the reason. The last line adds up the "
            "clips against the runtime, with the seconds the scenes give when those differ. The "
            "package is not changed, and the exit status is 0 whenever a plan is printed; a "
            "footage package has no generated clips and the plan says so."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("--json", action="store_true", help="print the plan as JSON")
        parser.set_defaults(handler=_handler(sources))

    return Command("plan", "propose the clips of a generated package", configure)


def _handler(sources: Sources) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package_file = Path(args.package)
        package = load_package(package_file, needs=NEEDS)
        try:
            plan = plan_clips(package, sources.catalog())
        except Unavailable as error:
            raise DramaError(f"{package_file}: cannot plan the clips: {error}") from error
        LOG.info("clip plan of %s: %d clips", package_file, plan.clip_count)
        if args.json:
            out.write(json.dumps(plan.as_dict(package_file.name), indent=2) + "\n")
        else:
            out.write(plan_text(plan, package_file.name) + "\n")
        return EXIT_OK

    return handle
