"""A fetch command wired to fakes, and a way to run it the way the program does."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# One runner serves every command test; these tests import it from here.
from fal_cmd_docs import Result as Result
from fal_cmd_docs import run as run
from fal_fetch_docs import (
    TOOL_VERSION,
    FakeReply,
    FakeRunner,
    FakeTransport,
    fetch_rig,
)
from fal_hook_docs import TODAY, toy_models
from falkit.fetch_cli import FetchCommand, FetcherFactory, FetchSources
from falkit.fetch_process import ProcessResult
from falkit.ledger import Ledger
from falkit.models import ModelsFactory


@dataclass(frozen=True)
class Rig:
    """The command with fakes for the network, the media tools and the price data."""

    command: FetchCommand
    transport: FakeTransport
    runner: FakeRunner
    folder: Path

    def fetch(self, *argv: str) -> Result:
        return run(self.command, *argv, "--out", str(self.folder))


def fetch_command(
    ledger: Ledger, models: ModelsFactory, fetcher: FetcherFactory, today: date
) -> FetchCommand:
    """The command on this ledger and these prices, fetching through `fetcher` on this day."""
    sources = FetchSources(ledger=lambda: ledger, models=models, today=lambda: today)
    return FetchCommand(sources, fetcher)


def make_rig(
    ledger: Ledger,
    folder: Path,
    replies: Sequence[FakeReply | Exception],
    *steps: ProcessResult | BaseException,
    tools: ProcessResult | BaseException = TOOL_VERSION,
    today: date = TODAY,
    models: ModelsFactory = toy_models,
) -> Rig:
    """Answers links with `replies` and each downloaded file with the next of `steps`.
    `tools` answers the version check of ffprobe, which runs before any link is used."""
    fetching = fetch_rig(replies, FakeRunner(tools, *steps))
    command = fetch_command(ledger, models, lambda: fetching.fetcher, today)
    return Rig(command, fetching.transport, fetching.runner, folder)
