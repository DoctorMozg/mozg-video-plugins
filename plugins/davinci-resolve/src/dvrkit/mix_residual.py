"""How far a master's sound lies from the mix its timeline was expected to play: the ratio of
`audio_measure.residual_db`, summed block by block while the master is read, over the whole master
and over the span of each modelled item. It reports and never fails a run."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from dvrkit.audio_measure import CHANNELS, SILENCE_DB, Audio
from dvrkit.mix_sum import NotModelled, Summed
from dvrkit.probe_rules import QcFinding
from dvrkit.report import quoted
from dvrkit.validate import require_whole

LOG = logging.getLogger(__name__)

# Measured on one master only: -136 dB against a model of what Resolve did, -5.5 dB against the
# plan's intent. The limit sits far from both and is UNTESTED beyond that master.
RESIDUAL_LIMIT_DB = -30.0
LIMIT_NOTE = f"limit {RESIDUAL_LIMIT_DB:g} dB, UNTESTED beyond one master, so reported only"


@dataclass(frozen=True)
class SpanResidual:
    """The residual while one item plays; None when the expected mix is silent there."""

    label: str
    start: int
    end: int
    residual_db: float | None


@dataclass(frozen=True)
class ResidualReading:
    """The residual over the samples compared, and over each modelled item's span."""

    compared: int
    whole_db: float | None
    spans: tuple[SpanResidual, ...]


def _db(error: float, wanted: float) -> float | None:
    if wanted == 0.0:
        return None
    if error == 0.0:
        return SILENCE_DB
    return max(SILENCE_DB, 10 * math.log10(error / wanted))


class ResidualSink:
    """Takes the master's blocks in order and sums what differs from the expected mix."""

    def __init__(self, expected: Summed) -> None:
        if not isinstance(expected, Summed):
            raise ValueError(f"expected must be a Summed mix, got {quoted(expected)}")
        self._expected = expected
        self._items = expected.items
        self._error = [0.0] * (len(self._items) + 1)
        self._wanted = [0.0] * (len(self._items) + 1)
        self._compared = 0

    @property
    def rate(self) -> int:
        return self._expected.rate

    def feed(self, block: Audio, offset: int) -> None:
        require_whole(offset, "the block offset")
        if block.ndim != 2 or block.shape[1] != CHANNELS:
            raise ValueError(f"a block must hold {CHANNELS} channels, got shape {block.shape}")
        wanted = self._expected.block(offset, len(block))
        error = np.sum((block - wanted) ** 2, axis=1)
        power = np.sum(wanted**2, axis=1)
        self._error[0] += float(np.sum(error))
        self._wanted[0] += float(np.sum(power))
        for index, item in enumerate(self._items, start=1):
            low, high = max(offset, item.start), min(offset + len(block), item.end)
            if low < high:
                self._error[index] += float(np.sum(error[low - offset : high - offset]))
                self._wanted[index] += float(np.sum(power[low - offset : high - offset]))
        self._compared += len(block)

    def reading(self) -> ResidualReading:
        spans = tuple(
            SpanResidual(item.label, item.start, item.end, _db(self._error[i], self._wanted[i]))
            for i, item in enumerate(self._items, start=1)
        )
        whole = _db(self._error[0], self._wanted[0])
        LOG.info("mix residual over %d sample(s): %s dB", self._compared, whole)
        return ResidualReading(self._compared, whole, spans)


def _over(value: float | None) -> bool:
    return value is not None and value > RESIDUAL_LIMIT_DB


def residual_findings(
    reading: ResidualReading, not_modelled: Sequence[NotModelled], unmatched: Sequence[str]
) -> list[QcFinding]:
    """A warning when the master differs from the expected mix past the limit, and one naming
    what the expectation left out; neither fails a run."""
    if not isinstance(reading, ResidualReading):
        raise ValueError(f"reading must be a ResidualReading, got {quoted(reading)}")
    found: list[QcFinding] = []
    loud = [span for span in reading.spans if _over(span.residual_db)]
    if _over(reading.whole_db) or loud:
        whole = "nothing expected" if reading.whole_db is None else f"{reading.whole_db:.1f} dB"
        spans = "; ".join(f"{span.label} {span.residual_db:.1f} dB" for span in loud)
        message = f"the master differs from the expected mix by {whole} over the whole"
        if spans:
            message += f", and past the limit while {spans}"
        found.append(QcFinding("warn", "mix_residual", f"{message} ({LIMIT_NOTE})"))
    left_out = [f"{each.label} ({each.reason})" for each in not_modelled]
    if left_out or unmatched:
        named = "; ".join([*left_out, *unmatched])
        found.append(
            QcFinding(
                "warn",
                "mix_not_modelled",
                f"the expected mix leaves out {named}; the residual counts their sound as a "
                "difference",
            )
        )
    for each in found:
        LOG.warning("render sound: %s: %s", each.code, each.message)
    return found
