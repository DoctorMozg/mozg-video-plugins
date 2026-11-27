"""The checks of `falkit doctor` in the order of the report, run on a machine that is handed in."""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path

from falkit.clock import Clock, Today
from falkit.config import LEDGER_NAME, data_home, seen_home
from falkit.doctor_data import prices_finding, schemas_finding, seen_finding, tools_finding
from falkit.doctor_finding import Finding, fail, warn
from falkit.doctor_journal import journal_finding
from falkit.doctor_ledger import (
    LedgerLook,
    breaker_finding,
    budget_finding,
    home_finding,
    ledger_finding,
    look_at,
    orphans_finding,
    pin_finding,
    project_pin,
    unaudited_finding,
)
from falkit.doctor_ml import ml_finding, module_found, speaker_finding, weights_finding
from falkit.doctor_system import (
    claude_finding,
    key_finding,
    program_finding,
    python_finding,
)
from falkit.doctor_uploads import uploads_finding
from falkit.errors import FalError
from falkit.fetch_process import ProcessRunner, SubprocessRunner
from falkit.journal_store import Journal
from falkit.ml_packages import MlData, shipped_ml
from falkit.ml_weights import weights_home
from falkit.models import Models
from falkit.schemas import PinnedSchemas
from falkit.seen_store import SeenStore
from falkit.text import clipped
from falkit.tools import ToolTable
from falkit.upload_records import UploadRecords

LOG = logging.getLogger(__name__)

_SHOWN_CHARS = 100
_HOME_FIX = "set FAL_MEDIA_HOME to an absolute folder, or unset it to use the default one"
_FFPROBE_USE = "falkit fetch and falkit upload read every file with it before they trust it."
_FFMPEG_USE = "falkit fetch uses it only to take the last frame of a clip."

Check = Callable[[], Finding]


@dataclass(frozen=True)
class Probes:
    """Everything the doctor looks at, so that a test can hand it another machine."""

    env: Mapping[str, str]
    python: tuple[int, int, int]
    runner: ProcessRunner
    uid: int
    now: Clock
    today: Today
    models: Callable[[], Models]
    tools: Callable[[], ToolTable]
    schemas: Callable[[], PinnedSchemas]
    # The folder whose Claude Code settings may pin the home: where falkit was started.
    project: Path
    ml: Callable[[], MlData]
    # Looks a package up without importing it: the doctor runs no model.
    find_module: Callable[[str], bool]

    @classmethod
    def here(cls) -> Probes:
        """This machine, with the data files that came with the plugin."""
        version = sys.version_info
        return cls(
            env=os.environ,
            python=(version.major, version.minor, version.micro),
            runner=SubprocessRunner(),
            uid=os.getuid(),
            now=time.time,
            today=date.today,
            models=Models.load,
            tools=ToolTable.load,
            schemas=PinnedSchemas,
            project=Path.cwd(),
            ml=shipped_ml,
            find_module=module_found,
        )


class Checkup:
    """Runs every check; one that breaks becomes a warning and the others still run."""

    def __init__(self, probes: Probes) -> None:
        self._probes = probes

    def run(self) -> list[Finding]:
        findings = [self._guarded(name, check) for name, check in self._checks()]
        LOG.info(
            "doctor: %d checks, %d warnings, %d failures",
            len(findings),
            sum(1 for found in findings if found.status == "warn"),
            sum(1 for found in findings if found.status == "fail"),
        )
        return findings

    def _checks(self) -> list[tuple[str, Check]]:
        probes = self._probes
        runner = probes.runner
        return [
            ("python", lambda: python_finding(probes.python)),
            ("claude", lambda: claude_finding(runner)),
            (
                "ffprobe",
                lambda: program_finding(runner, "ffprobe", needed=True, reason=_FFPROBE_USE),
            ),
            ("ffmpeg", lambda: program_finding(runner, "ffmpeg", needed=False, reason=_FFMPEG_USE)),
            ("ml", lambda: ml_finding(probes.ml(), probes.find_module)),
            ("speaker", lambda: speaker_finding(probes.ml(), probes.find_module)),
            ("weights", lambda: weights_finding(probes.ml(), weights_home(probes.env))),
            ("key", lambda: key_finding(probes.env)),
            ("home", self._home),
            ("pin", self._pin),
            ("ledger", lambda: ledger_finding(self._look)),
            ("budget", lambda: budget_finding(self._look)),
            ("breaker", lambda: breaker_finding(self._look)),
            ("orphans", lambda: orphans_finding(self._look, probes.now())),
            ("unaudited", self._unaudited),
            ("prices", lambda: prices_finding(probes.models, probes.today())),
            ("schemas", lambda: schemas_finding(probes.schemas, probes.today())),
            ("tools", lambda: tools_finding(probes.tools, probes.today())),
            ("uploads", self._uploads),
            ("journal", self._journal),
            ("answers", self._answers),
        ]

    @staticmethod
    def _guarded(name: str, check: Check) -> Finding:
        try:
            return check()
        except Exception as error:
            # A health check that dies on its first surprise tells nothing about the other checks.
            LOG.exception("the check %s broke", name)
            reason = clipped(str(error) or type(error).__name__, _SHOWN_CHARS)
            return warn(
                name,
                f"could not be checked: {reason}",
                "run falkit doctor again; if this stays, the check is broken, not your setup",
            )

    def _home(self) -> Finding:
        try:
            return home_finding(data_home(self._probes.env), self._probes.uid)
        except FalError as error:
            return fail("home", clipped(str(error), _SHOWN_CHARS), _HOME_FIX)

    def _pin(self) -> Finding:
        try:
            home = data_home(self._probes.env)
        except FalError as error:
            return self._not_checked("pin", error)
        return pin_finding(home, project_pin(self._probes.project))

    @cached_property
    def _look(self) -> LedgerLook:
        """One look at the ledger for the five checks that read it, taken when the first asks."""
        try:
            return look_at(data_home(self._probes.env))
        except FalError as error:
            return LedgerLook(
                path=Path(LEDGER_NAME),
                state=None,
                unaudited={},
                problem=clipped(str(error), _SHOWN_CHARS),
                repair=_HOME_FIX,
            )

    @staticmethod
    def _not_checked(name: str, error: FalError) -> Finding:
        return warn(name, f"not checked: {clipped(str(error), _SHOWN_CHARS)}", _HOME_FIX)

    def _uploads(self) -> Finding:
        try:
            records = UploadRecords(data_home(self._probes.env))
        except FalError as error:
            return self._not_checked("uploads", error)
        return uploads_finding(records)

    def _journal(self) -> Finding:
        try:
            return journal_finding(Journal(data_home(self._probes.env)))
        except FalError as error:
            return self._not_checked("journal", error)

    def _answers(self) -> Finding:
        try:
            return seen_finding(SeenStore(seen_home(self._probes.env)))
        except FalError as error:
            return self._not_checked("answers", error)

    def _unaudited(self) -> Finding:
        try:
            audited = {row.name for row in self._probes.tools().rows()}
        except FalError:
            # The tools check says why; without the table every denied tool is still unaudited.
            audited = set()
        return unaudited_finding(self._look, audited)
