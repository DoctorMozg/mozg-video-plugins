"""Wiring for the tests of `falkit fetch --plan`: the plan commands, the ledger and the fakes."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from fal_fetch_docs import CLIP_URL, TOOL_VERSION, FakeReply, FakeRunner, fetch_rig
from fal_fetch_run_docs import Rig
from fal_hook_docs import TODAY
from fal_plan_cli_docs import document_of, pinned_command
from fal_plan_cli_docs import run as run_plan
from fal_plan_docs import Call, MakeFile, plan, shipped_models, write_plan
from falkit.fetch_cli import FetchCommand, FetchSources
from falkit.fetch_process import ProcessResult
from falkit.ledger import Ledger
from falkit.plan_schema import SchemasFactory
from falkit.schemas import PinnedSchemas
from falkit.upload_records import UploadRecords, UploadRecordsFactory

# A film keeps its plan three folders below its own: drama/export/r1.
FILM_PLAN = "film/drama/export/r1/plan.json"


def film_plan(make_file: MakeFile, *requests: object, **changes: object) -> Path:
    """A 0.2 plan kept under the folder `film`, which it names as its film folder."""
    document = plan(*requests, contract_version="0.2.0", film_folder="../../..", **changes)
    return write_plan(make_file, document, FILM_PLAN)


def film_of(plan_file: Path) -> Path:
    """The folder of the film that a plan made by `film_plan` belongs to."""
    return plan_file.parents[3]


def offered(ledger: Ledger, plan_file: Path, step: str) -> dict[str, object]:
    """The request that `falkit plan next --step` offers for the step, with the input to send."""
    command = pinned_command(shipped_models, lambda: ledger)
    shown = run_plan(command, "next", str(plan_file), "--step", step, "--json")
    request = document_of(shown)["request"]
    assert isinstance(request, dict)
    return request


def made_as_offered(
    ledger: Ledger, plan_file: Path, step: str, tool_use_id: str, state: str = "completed"
) -> Call:
    """The call that sends exactly what the plan offered for the step, as the guard let it by."""
    request = offered(ledger, plan_file, step)
    endpoint, sent = request["endpoint"], request["input"]
    assert isinstance(endpoint, str)
    assert isinstance(sent, dict)
    return Call(tool_use_id, endpoint, sent, state, url=CLIP_URL)


def plan_rig(
    ledger: Ledger,
    folder: Path,
    replies: Sequence[FakeReply | Exception],
    *steps: ProcessResult | BaseException,
    schemas: SchemasFactory = PinnedSchemas,
    uploads: UploadRecordsFactory = UploadRecords.at_default_home,
) -> Rig:
    """The fetch command on the shipped prices and pinned schemas, with fakes for the rest."""
    fetching = fetch_rig(replies, FakeRunner(TOOL_VERSION, *steps))
    sources = FetchSources(
        ledger=lambda: ledger,
        models=shipped_models,
        schemas=schemas,
        today=lambda: TODAY,
        uploads=uploads,
    )
    command = FetchCommand(sources, lambda: fetching.fetcher)
    return Rig(command, fetching.transport, fetching.runner, folder)
