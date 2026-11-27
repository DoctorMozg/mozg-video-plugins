"""The count and cost of every `claude -p` run of a phase, kept in one file that gates new runs."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger(__name__)

MAX_RUNS = 15
MAX_TOTAL_USD = 3.0
# Also the value of --max-budget-usd: a run that reports more than this stops the whole phase.
MAX_RUN_USD = 0.5


class SpendLimitReached(RuntimeError):
    """No further `claude -p` run is allowed; the message names the limit that was hit."""


@dataclass(frozen=True)
class SpendBook:
    """One JSON line per run. A scripted run counts as a run too, though it costs nothing."""

    path: Path
    max_runs: int = MAX_RUNS
    max_total_usd: float = MAX_TOTAL_USD
    max_run_usd: float = MAX_RUN_USD

    def rows(self) -> list[dict[str, object]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def total_usd(self) -> float:
        return sum(float(str(row.get("cost_usd", 0))) for row in self.rows())

    def check(self) -> None:
        """Raises SpendLimitReached when another run would break a limit of the phase."""
        rows = self.rows()
        over = [
            row["name"] for row in rows if float(str(row.get("cost_usd", 0))) > self.max_run_usd
        ]
        if over:
            raise SpendLimitReached(
                f"{over[0]} cost more than ${self.max_run_usd}; the phase stops"
            )
        if len(rows) >= self.max_runs:
            raise SpendLimitReached(f"{len(rows)} runs are made, the limit is {self.max_runs}")
        if self.total_usd() >= self.max_total_usd:
            raise SpendLimitReached(
                f"${self.total_usd():.4f} is spent, the limit is ${self.max_total_usd}"
            )

    def record(self, row: dict[str, object]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        LOG.info("run %s recorded: $%s", row.get("name"), row.get("cost_usd"))
