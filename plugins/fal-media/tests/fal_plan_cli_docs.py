"""What the plan command tests share: one run of the command, its result, and counted factories."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Generic, TypeVar

import pytest

# One runner serves every command test; these tests import it from here.
from fal_cmd_docs import Result as Result
from fal_cmd_docs import document_of as document_of
from fal_cmd_docs import run as run
from fal_media_check_docs import A_PICTURE, ProbeByName
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    MakeFile,
    clip_from,
    loose_schemas,
    plan,
    plate,
    shipped_models,
    shot_payload,
    voice,
    write_plan,
)
from falkit.journal_store import JournalFactory
from falkit.judge_status import PlanJudgement
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.plan_cli import PlanCommand
from falkit.plan_schema import SchemasFactory
from falkit.plan_sources import PlanSources, RunnerFactory
from falkit.upload_records import UploadRecords, UploadRecordsFactory

T = TypeVar("T")
PutRows = Callable[..., None]
PutRaw = Callable[[bytes], None]


def every_file_is_a_picture() -> ProbeByName:
    """ffprobe for plans whose files are only there to be named: each one reads as a picture."""
    return ProbeByName({}, A_PICTURE)


TODAY = date(2026, 10, 24)


def nothing_unjudged(sources: PlanSources, path: Path, journal: JournalFactory) -> PlanJudgement:
    """No chosen file lacks a judge record: these tests are of the verdicts, not of the gap."""
    return PlanJudgement("demo", ())


PLATE_DONE = Call("p1", PLATE, PIER, url=LINK)
SHOT_DONE = Call("s1", FROM_IMAGES, shot_payload(LINK), url="https://v3.fal.media/files/shot.mp4")


class Counting(Generic[T]):
    """A factory that remembers how often it was asked, to prove what a run did not open."""

    def __init__(self, make: Callable[[], T]) -> None:
        self._make = make
        self.calls = 0

    def __call__(self) -> T:
        self.calls += 1
        return self._make()


def plan_command(
    models: Callable[[], Models],
    ledgers: Callable[[], Ledger],
    today: date = TODAY,
    schemas: SchemasFactory = loose_schemas,
    uploads: UploadRecordsFactory = UploadRecords.at_default_home,
    *,
    runner: RunnerFactory = every_file_is_a_picture,
) -> PlanCommand:
    """The command on the given price data, ledger and schemas, with its calendar on `today`."""
    return PlanCommand(
        PlanSources(
            models=models,
            ledger=ledgers,
            schemas=schemas,
            today=lambda: today,
            uploads=uploads,
            runner=runner,
        ),
        judge=nothing_unjudged,
    )


def pinned_command(
    models: Callable[[], Models], ledgers: Callable[[], Ledger], today: date = TODAY
) -> PlanCommand:
    """The command with the schemas it ships with: none is passed, so the default is what runs."""
    sources = PlanSources(
        models=models, ledger=ledgers, today=lambda: today, runner=every_file_is_a_picture
    )
    return PlanCommand(sources, judge=nothing_unjudged)


@pytest.fixture
def models() -> Counting[Models]:
    return Counting(shipped_models)


@pytest.fixture
def ledgers(ledger: Ledger) -> Counting[Ledger]:
    return Counting(lambda: ledger)


@pytest.fixture
def command(models: Counting[Models], ledgers: Counting[Ledger]) -> PlanCommand:
    return plan_command(models, ledgers)


@pytest.fixture
def pinned(models: Counting[Models], ledgers: Counting[Ledger]) -> PlanCommand:
    return pinned_command(models, ledgers)


@pytest.fixture
def full_plan(make_file: MakeFile) -> Path:
    """Three requests: a plate, a shot that waits for it, and a voice that waits for nothing."""
    return write_plan(make_file, plan(plate(), clip_from("plate"), voice()))


@pytest.fixture
def chain_plan(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(plate(), clip_from("plate")))
