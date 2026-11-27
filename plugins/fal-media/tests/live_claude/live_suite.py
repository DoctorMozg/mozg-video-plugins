"""Runs the scenarios of the live suite one by one and stops the lot when one run must stop it."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

from live_claude.live_runner import LiveRunner, PreflightFailed, SessionRejected
from live_claude.run_record import RunRecord, RunSpec, bundle_of, save_bundle
from live_claude.spend_book import SpendLimitReached

LOG = logging.getLogger(__name__)

# After any of these another session would repeat the problem, and every session costs money.
HALTING = (SessionRejected, SpendLimitReached, PreflightFailed)


class SuiteHalted(RuntimeError):
    """An earlier run ended the suite, so no further session is started."""


class LiveSuite:
    """Gives each scenario one run; a run that breaks isolation or the limits ends the suite."""

    def __init__(
        self,
        runner: LiveRunner,
        export: Path | None = None,
        masks: Mapping[str, str] | None = None,
    ) -> None:
        self._runner = runner
        self._export = export
        self._masks = dict(masks or {})
        self._halted: str | None = None

    def run(self, spec: RunSpec) -> RunRecord:
        if self._halted is not None:
            raise SuiteHalted(f"{spec.name} was not started, the suite stopped at {self._halted}")
        try:
            record = self._runner.run(spec)
        except HALTING as error:
            self._halted = f"{spec.name}: {error}"
            LOG.error("the suite stops: %s", self._halted)
            raise
        self._save(record)
        return record

    def _save(self, record: RunRecord) -> None:
        """Keeps the run as one file, so it can become a fixture of the offline replays."""
        if self._export is None:
            return
        target = self._export / f"{record.spec.name}.json"
        save_bundle(bundle_of(record, self._masks), target)
        LOG.info("run %s is saved as %s", record.spec.name, target)
