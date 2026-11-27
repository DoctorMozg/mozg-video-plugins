"""The `falkit models` command: what fal sent about its models, against what the plugin ships."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.drift_check import SchemaDrift
from falkit.drift_render import EMPTY, drift_document, drift_text
from falkit.inputs_catalog import SchemaSource
from falkit.report_json import to_json
from falkit.schemas import PinnedSchemas
from falkit.seen_schemas import SavedSchemas

LOG = logging.getLogger(__name__)

SavedFactory = Callable[[], SavedSchemas]
PinnedFactory = Callable[[], SchemaSource]


class ModelsCommand:
    name = "models"
    summary = "check the data the plugin ships about fal's models against what fal sent"

    def __init__(
        self,
        saved: SavedFactory = SavedSchemas.at_default_home,
        pinned: PinnedFactory = PinnedSchemas,
    ) -> None:
        # Both are opened when a run needs them, so a wrong option fails before any file is read.
        self._saved = saved
        self._pinned = pinned

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="models_command", required=True, metavar="action")
        drift = actions.add_parser(
            "drift",
            help="set the input schemas that fal sent beside the pinned ones",
            description=(
                "Lists every endpoint whose get_model_schema answer the Post hook saved, with "
                "the differences from the pinned input schema grouped by kind. The status is 0 "
                "when every schema that could be compared is the same, and 1 when at least one "
                "differs. Nothing is sent to fal."
            ),
        )
        drift.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        saved = self._saved()
        if not saved.endpoints():
            LOG.info("no schema answer is saved, so there is nothing to compare")
            out.write(to_json(drift_document([])) if args.json else EMPTY)
            return EXIT_OK
        report = SchemaDrift(saved, self._pinned())
        items = [report.check(endpoint) for endpoint in report.endpoints()]
        out.write(to_json(drift_document(items)) if args.json else drift_text(items))
        drifted = [item.endpoint for item in items if item.drifted]
        LOG.info("%d saved schemas compared, %d differ", len(items), len(drifted))
        return EXIT_FAILED if drifted else EXIT_OK
