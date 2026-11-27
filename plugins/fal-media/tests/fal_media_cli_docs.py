"""What the `media` command tests share: the command on fakes, one run of it, and the maker spy."""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import date
from pathlib import Path

from fal_plan_cli_docs import TODAY, Result, every_file_is_a_picture
from fal_plan_docs import loose_schemas
from falkit.cli import build_parser, execute
from falkit.fetch_process import ProcessRunner
from falkit.ledger import Ledger
from falkit.media_cli import MediaCommand
from falkit.media_prepare import MediaMaker
from falkit.models import Models
from falkit.plan_schema import SchemasFactory
from falkit.plan_sources import PlanSources, RunnerFactory
from falkit.upload_records import UploadRecordsFactory


class Makers:
    """A maker factory that hands out one maker and notes what it was asked to make it of."""

    def __init__(self, maker: MediaMaker) -> None:
        self.maker = maker
        self.asked: list[tuple[ProcessRunner, Path]] = []

    def __call__(self, runner: ProcessRunner, folder: Path) -> MediaMaker:
        self.asked.append((runner, folder))
        return self.maker


def media_command(
    models: Callable[[], Models],
    ledgers: Callable[[], Ledger],
    uploads: UploadRecordsFactory,
    makers: Callable[[ProcessRunner, Path], MediaMaker],
    today: date = TODAY,
    schemas: SchemasFactory = loose_schemas,
    *,
    runner: RunnerFactory = every_file_is_a_picture,
) -> MediaCommand:
    """The command on the given prices, ledger, records and maker, with its calendar on `today`."""
    sources = PlanSources(
        models=models,
        ledger=ledgers,
        schemas=schemas,
        today=lambda: today,
        uploads=uploads,
        runner=runner,
    )
    return MediaCommand(sources, makers)


def run_media(command: MediaCommand, *argv: str) -> Result:
    args = build_parser([command]).parse_args(["media", *argv])
    out, err = io.StringIO(), io.StringIO()
    status = execute(command, args, out, err)
    return Result(status, out.getvalue(), err.getvalue())
