"""What the doctor's tests share: a runner that starts nothing, and a machine that is in order."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import NoReturn, TypedDict, Unpack

from fal_drift_docs import FIELDS
from fal_ledger_docs import NOON
from fal_schema_docs import compact, entry_for, openapi_document, write_pinned
from falkit.doctor_checks import Probes
from falkit.fetch_process import ProcessResult, ProcessRunner, ToolMissingError
from falkit.ml_packages import MlData, shipped_ml
from falkit.models import Models
from falkit.schemas import PinnedSchemas
from falkit.schemas_index import INDEX_NAME, index_text
from falkit.seen_store import SeenStore, folder_name
from falkit.tools import ToolTable

CLAUDE_OK = "2.1.305 (Claude Code)"
FFPROBE_OK = "ffprobe version 6.1.1 Copyright (c) 2007-2023 the FFmpeg developers"
FFMPEG_OK = "ffmpeg version 6.1.1 Copyright (c) 2000-2023 the FFmpeg developers"
# The day every shipped data file was read, which is when its facts are not yet old.
TODAY = date(2026, 10, 24)
# The checks of the report, in the order of its lines.
CHECK_ORDER = [
    "python",
    "claude",
    "ffprobe",
    "ffmpeg",
    "ml",
    "speaker",
    "weights",
    "key",
    "home",
    "pin",
    "ledger",
    "budget",
    "breaker",
    "orphans",
    "unaudited",
    "prices",
    "schemas",
    "tools",
    "uploads",
    "journal",
    "answers",
]


def ago(today: date, days: int) -> date:
    """The day that was `days` days before `today`."""
    return today - timedelta(days=days)


def printed(stdout: str = "", returncode: int = 0, stderr: str = "") -> ProcessResult:
    return ProcessResult(returncode, stdout, stderr)


@dataclass
class FakeRunner:
    """A process runner that starts nothing: each program answers from a table, or is missing."""

    answers: Mapping[str, ProcessResult | Exception]

    def __post_init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append(tuple(args))
        missing = ToolMissingError(f"{args[0]} is not installed or is not on PATH")
        answer = self.answers.get(args[0], missing)
        if isinstance(answer, Exception):
            raise answer
        return answer


def clean_runner() -> FakeRunner:
    """A machine that has Claude Code and FFmpeg installed."""
    return FakeRunner(
        {
            "claude": printed(CLAUDE_OK),
            "ffprobe": printed(FFPROBE_OK + "\nbuilt with gcc"),
            "ffmpeg": printed(FFMPEG_OK + "\nbuilt with gcc"),
        }
    )


def pin_on_days(folder: Path, days: Mapping[str, date]) -> PinnedSchemas:
    """A folder of pinned toy schemas, each endpoint fetched on its own day."""
    bodies = {endpoint: compact(openapi_document(endpoint, FIELDS)) for endpoint in days}
    write_pinned(folder, bodies)
    entries = [entry_for(endpoint, day, bodies[endpoint]) for endpoint, day in days.items()]
    (folder / INDEX_NAME).write_text(index_text(entries), encoding="utf-8")
    return PinnedSchemas(folder)


def damage(
    store: SeenStore, tool: str, endpoint: str, count: int = 1, text: str = "[1]"
) -> list[str]:
    """Puts files that cannot be read back beside the saved answers of an endpoint; names them."""
    place = store.folder / tool / folder_name(endpoint)
    place.mkdir(parents=True, exist_ok=True)
    # The day is far ahead, so these files sort after any answer that a test saved.
    names = [f"9999-12-31.{n:06d}Z-aaaaaa.json" for n in range(count)]
    for name in names:
        (place / name).write_text(text, encoding="utf-8")
    return names


def runner_without(*names: str) -> FakeRunner:
    """The runner of a machine in order, minus the programs named, which are then not installed."""
    kept = {name: answer for name, answer in clean_runner().answers.items() if name not in names}
    return FakeRunner(kept)


def runner_with(**answers: ProcessResult | Exception) -> FakeRunner:
    """The runner of a machine in order, with the programs named answering as told."""
    return FakeRunner({**clean_runner().answers, **answers})


class Changes(TypedDict, total=False):
    """The parts of a machine that a test may replace; they are the fields of the probes."""

    env: Mapping[str, str]
    python: tuple[int, int, int]
    runner: ProcessRunner
    uid: int
    now: Callable[[], float]
    today: Callable[[], date]
    models: Callable[[], Models]
    tools: Callable[[], ToolTable]
    schemas: Callable[[], PinnedSchemas]
    project: Path
    ml: Callable[[], MlData]
    find_module: Callable[[str], bool]


def machine(home: Path, **changes: Unpack[Changes]) -> Probes:
    """A machine in order on TODAY, whose data home is `home`; the changes replace its parts."""
    base = Probes(
        env={"FAL_MEDIA_HOME": str(home), "XDG_CACHE_HOME": str(home.parent / "cache")},
        python=(3, 12, 3),
        runner=clean_runner(),
        uid=os.getuid(),
        now=lambda: NOON,
        today=lambda: TODAY,
        models=Models.load,
        tools=ToolTable.load,
        schemas=lambda: PinnedSchemas(today=lambda: TODAY),
        # Beside the home, where no Claude Code settings pin anything.
        project=home.parent,
        ml=shipped_ml,
        find_module=lambda name: True,
    )
    return replace(base, **changes)


def tree_state(folder: Path) -> dict[str, tuple[int, int, int]]:
    """Mode, size and mtime of everything under the folder, to show that a run changed nothing."""
    return {
        str(path.relative_to(folder)): (
            path.stat().st_mode,
            path.stat().st_size,
            path.stat().st_mtime_ns,
        )
        for path in sorted(folder.rglob("*"))
    }


def raising(error: Exception) -> Callable[[], NoReturn]:
    """A loader of data that fails with the error every time it is called."""

    def load() -> NoReturn:
        raise error

    return load
