"""The inputs `falkit plan next` offered, so the guard knows a call whose price a plan showed."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from falkit.clock import Clock
from falkit.config import data_home
from falkit.ledger_file import FILE_MODE, FileLock, LedgerFile, LedgerStorageError
from falkit.strict_json import StrictJsonError, loads_strict
from falkit.text import quoted
from falkit.validate import is_number, is_sha256, require_non_negative

LOG = logging.getLogger(__name__)

OFFERS_NAME: Final = "plan_offers.jsonl"
LOCK_NAME: Final = "plan_offers.lock"
WHAT: Final = "plan offers"
# A plan run waits for jobs and for the person, so an offer stays good for a working day.
OFFER_TTL_SECONDS: Final = 24 * 3600
# Rounding of the worst case on either side must not turn a planned call into an ask.
_TOLERANCE_USD: Final = 0.005


@dataclass(frozen=True)
class PlanOffer:
    endpoint: str
    input_sha256: str
    worst_usd: float
    at: float

    def __post_init__(self) -> None:
        if not isinstance(self.endpoint, str) or not self.endpoint.strip():
            raise ValueError(f"endpoint must be a non-empty text, got {quoted(self.endpoint)}")
        if not is_sha256(self.input_sha256):
            raise ValueError(f"input_sha256 must be 64 hex digits, got {quoted(self.input_sha256)}")
        require_non_negative(self.worst_usd, "worst_usd")
        if not is_number(self.at):
            raise ValueError(f"at must be a time in seconds, got {quoted(self.at)}")


class PlanOffers:
    """A file of recent offers; a damaged line is skipped, as it is a hint, not money."""

    def __init__(self, home: Path, clock: Clock = time.time) -> None:
        if not isinstance(home, Path):
            raise ValueError(f"home must be a Path, got {quoted(home)}")
        self._file = LedgerFile(home / OFFERS_NAME, what=WHAT)
        self._lock = FileLock(home / LOCK_NAME, what=WHAT)
        self._clock = clock

    @classmethod
    def at_default_home(cls) -> PlanOffers:
        return cls(data_home())

    def add(self, endpoint: str, input_sha256: str, worst_usd: float) -> None:
        """Records an offer; expired and damaged lines are dropped then, so the file stays small."""
        offer = PlanOffer(endpoint, input_sha256, worst_usd, self._clock())
        with self._lock.hold():
            fresh, stale = self._split(offer.at - OFFER_TTL_SECONDS)
            if stale:
                self._rewrite([*fresh, offer])
                LOG.info("%d expired or damaged offers dropped from %s", stale, self._file.path)
            else:
                self._file.append(_row(offer))
        LOG.info("offer of %s recorded at up to %.4f USD", endpoint, worst_usd)

    def covers(self, endpoint: str, input_sha256: str, cost_usd: float) -> bool:
        """True when a recent offer was this very input at this cost or more."""
        oldest = self._clock() - OFFER_TTL_SECONDS
        return any(
            offer.endpoint == endpoint
            and offer.input_sha256 == input_sha256
            and offer.at >= oldest
            and cost_usd <= offer.worst_usd + _TOLERANCE_USD
            for offer in self._offers()
        )

    def _split(self, oldest: float) -> tuple[list[PlanOffer], int]:
        lines = self._lines()
        fresh = [offer for offer in self._parsed(lines) if offer.at >= oldest]
        return fresh, sum(1 for line in lines if line.strip()) - len(fresh)

    def _rewrite(self, offers: list[PlanOffer]) -> None:
        # Readers take no lock, so the new file replaces the old one in a single rename.
        path = self._file.path
        part = path.with_name(path.name + ".part")
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC
            with os.fdopen(os.open(part, flags, FILE_MODE), "wb") as handle:
                handle.write(b"".join(_row(offer) for offer in offers))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(part, path)
        except OSError as error:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
            raise LedgerStorageError(
                f"cannot rewrite the {WHAT} {path}: {error.strerror or error}"
            ) from error

    def _lines(self) -> list[str]:
        return self._file.read().decode("utf-8", "replace").splitlines()

    def _offers(self) -> list[PlanOffer]:
        return self._parsed(self._lines())

    def _parsed(self, lines: list[str]) -> list[PlanOffer]:
        found: list[PlanOffer] = []
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                row = loads_strict(line)
                if not isinstance(row, dict):
                    raise ValueError("a row is not an object")
                found.append(
                    PlanOffer(row["endpoint"], row["input_sha256"], row["worst_usd"], row["at"])
                )
            except (StrictJsonError, ValueError, KeyError, TypeError) as error:
                LOG.warning("%s line %d skipped: %s", self._file.path, number, error)
        return found


def _row(offer: PlanOffer) -> bytes:
    row = {
        "endpoint": offer.endpoint,
        "input_sha256": offer.input_sha256,
        "worst_usd": offer.worst_usd,
        "at": offer.at,
    }
    return (json.dumps(row, sort_keys=True) + "\n").encode("utf-8")
