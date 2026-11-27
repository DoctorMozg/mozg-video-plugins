"""The `falkit schema` command: the input fields of an endpoint, or a request to start from."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.inputs_catalog import SchemaCatalog, load_catalog
from falkit.inputs_table import schema_table, stale_notice
from falkit.inputs_template import request_template, template_text
from falkit.models import KINDS
from falkit.schemas_index import require_endpoint

LOG = logging.getLogger(__name__)

CatalogFactory = Callable[[], SchemaCatalog]


class SchemaCommand:
    name = "schema"
    summary = "show the input fields of an endpoint from its pinned schema, or a request template"

    def __init__(self, catalog: CatalogFactory = load_catalog) -> None:
        # The data files are read when a run needs them, so other commands never touch them.
        self._catalog = catalog

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "endpoint", metavar="ENDPOINT", help="fal endpoint id, e.g. fal-ai/nano-banana-pro"
        )
        parser.add_argument(
            "--template",
            action="store_true",
            help="print a request of the generation-plan contract with its input pre-filled",
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        # A mistyped id is told apart from an unknown one before any file is read.
        endpoint = require_endpoint(args.endpoint)
        described = self._catalog().describe(endpoint)
        LOG.debug("showing the %s of %s", "template" if args.template else "table", endpoint)
        if args.template:
            if described.kind not in KINDS:
                raise ValueError(
                    f"{endpoint} makes {described.kind}, which a plan cannot request, "
                    "so it has no request template"
                )
            out.write(template_text(request_template(described.schema, described.kind)))
        else:
            out.write(schema_table(described.schema, described.kind))
        err.write(stale_notice(described.schema))
        return EXIT_OK
