"""The `faces` command: the pictures of a character's face that go beside a face sheet."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.faces_crop import CropRequest, crop_faces
from dramakit.image_crop import FFMPEG_TOOLS, ImageTools
from dramakit.toolchain import ToolchainSource, shipped_toolchain

LOG = logging.getLogger(__name__)


def faces_command(
    toolchain: ToolchainSource = shipped_toolchain, tools: ImageTools = FFMPEG_TOOLS
) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        cropping = actions.add_parser(
            "crop",
            help="cut the panels of a face sheet into pictures of one view each",
            description="Cut the named panels of a kept face sheet (an asset of the package with a "
            "file) into PNG files in <film>/media/plates/, named <sheet>-<view>.png, and add an "
            "asset of kind 'face view' for each: source user, generated true, the subject_id of "
            "the sheet, its view, depends_on the sheet. --grid is ROWSxCOLS and --views has one "
            "entry for each panel in reading order (front, three_quarter_left, "
            "three_quarter_right, profile_left, profile_right); an empty entry skips a panel, such "
            "as the row of expressions. A drop of 1 percent of a panel on every side loses the "
            "gutters. The package is written once and made sealed anew if it was sealed. Nothing "
            "is written when a file or an asset of that name exists, the sheet has no file, or "
            "the views do not fit the grid. Exit status 0 when the views were cut, 2 when the "
            "command could not run.",
        )
        cropping.add_argument("package", help="the production package, a JSON file")
        cropping.add_argument("--asset", required=True, metavar="SHEET", help="id of the sheet")
        cropping.add_argument("--grid", required=True, metavar="ROWSxCOLS", help="such as 2x4")
        cropping.add_argument(
            "--views", required=True, metavar="V1,V2,...", help="one entry for each panel"
        )
        cropping.add_argument("--json", action="store_true", help="print the result as JSON")
        cropping.set_defaults(handler=_crop_handler(toolchain, tools))

    return Command("faces", "cut a face sheet into pictures of one view each", configure)


def _crop_handler(toolchain: ToolchainSource, tools: ImageTools) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        request = CropRequest(Path(args.package), args.asset, args.grid, args.views)
        report = crop_faces(request, toolchain, tools)
        out.write((json.dumps(report.as_dict(), indent=2) if args.json else report.text()) + "\n")
        return EXIT_OK

    return handle
