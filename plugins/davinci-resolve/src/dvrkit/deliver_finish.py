"""The audio finish of a delivery: a gain and a limiter, and the search for the gain."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from dvrkit.deliver import DeliverySpec, Finish, Loudness
from dvrkit.validate import require_number

LOG = logging.getLogger(__name__)

# A gain above this lifts the noise floor as much as the speech, which the report says.
NOISE_NOTE_GAIN_DB = 12.0
# The rate an oversampled limiter works at.
OVERSAMPLED_RATE = 192000

Measure = Callable[[Path, str | None], Loudness]


def finish_chain(spec: DeliverySpec, gain_db: float) -> str:
    """The audio filter that applies a gain and then holds the peaks under the spec's ceiling."""
    gain = require_number(gain_db, "finish gain")
    if abs(gain) > spec.max_finish_gain_db:
        raise ValueError(f"finish gain {gain_db!r} dB is outside ±{spec.max_finish_gain_db:g} dB")
    ceiling = 10 ** (spec.limiter_ceiling_db / 20)
    # Without latency=1 the sound runs 5 ms late (239 samples at 48 kHz) and its last 239 are lost.
    limiter = f"alimiter=limit={ceiling:.4f}:attack=5:release=50:level=disabled:latency=1"
    if spec.oversampled_limiter:
        # On a real master a 48 kHz limiter let peaks 0.6 dB over its ceiling through, 192 kHz 0.3.
        limiter = f"aresample={OVERSAMPLED_RATE},{limiter},aresample={spec.sample_rate}"
    return f"volume={gain:.2f}dB,{limiter}"


def _clamp_gain(spec: DeliverySpec, gain_db: float) -> float:
    cap = spec.max_finish_gain_db
    return round(max(-cap, min(cap, gain_db)), 2)


def _note_noise(finish: Finish) -> None:
    if finish.gain_db > NOISE_NOTE_GAIN_DB:
        LOG.warning("finish gain %+.2f dB lifts the noise floor by as much", finish.gain_db)


def choose_finish(spec: DeliverySpec, master: Path, start: Loudness, measure: Measure) -> Finish:
    """Finds the gain that brings the master to the target loudness through the finishing chain."""
    # The limiter makes loudness grow slower than the gain, so the first guess falls short and a
    # few corrections close it.
    gain = _clamp_gain(spec, spec.target_lufs - start.integrated)
    for attempt in range(1, spec.max_finish_passes + 1):
        chain = finish_chain(spec, gain)
        result = measure(master, chain)
        error = spec.target_lufs - result.integrated
        LOG.info(
            "finish pass %d: %+.2f dB gives %.1f LUFS, true peak %.1f dBTP",
            attempt,
            gain,
            result.integrated,
            result.true_peak,
        )
        finish = Finish(gain, chain, result)
        if abs(error) <= spec.finish_tolerance_lu:
            _note_noise(finish)
            return finish
        gain = _clamp_gain(spec, gain + error)
        # At the cap a pass cannot move the gain, so measuring again would give the same answer.
        if gain == finish.gain_db:
            break
    _note_noise(finish)
    LOG.warning(
        "finish stops at %+.2f dB after %d pass(es), %.1f LU from the %.1f LUFS target",
        finish.gain_db,
        attempt,
        abs(error),
        spec.target_lufs,
    )
    return finish
