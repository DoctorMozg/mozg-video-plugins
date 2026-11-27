"""Finds the gain and limiter ceiling that put the encoded review file on its loudness target.

loudnorm cannot do it: its linear mode gives up when the peak would pass the ceiling and its true
peak is read before the AAC encode, which adds 0.1 to 1.4 dB of overshoot. So the mix is trial
encoded the way the render encodes it and the encoded result is measured; every trial is audio
only and takes seconds."""

from __future__ import annotations

import logging
import math
import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from ffkit.errors import RenderError
from ffkit.graph import AAC_HEADROOM_DB, SOUND_FORMAT, limiter_limit
from ffkit.mediarun import ToolError, run_tool
from ffkit.plan import AudioPart, Loudness, LoudnessFit, RenderPlan

LOG = logging.getLogger(__name__)

# The audio codec of the review file; the trials encode with the very same arguments.
AAC_ARGS = ["-c:a", "aac", "-b:a", "192k"]
# Trial encodes before the best one is taken: each corrects both the gain and the ceiling.
MAX_TRIALS = 8
# The gain is corrected until the encoded file is this close (LU) to the target; verify warns
# at twice this.
LEVEL_TOLERANCE_LU = 0.25
# Where under the ceiling a trial may land and still count: a peak at the ceiling is a rounding
# away from a warning.
PEAK_MARGIN_DB = 0.05
# Loudness gained per dB of gain: a hard limiter eats part of it. The first guess, then the
# secant of the last two trials, kept inside what a limiter can do.
FIRST_SLOPE = 0.6
MIN_SLOPE = 0.25
TRIAL_TIMEOUT_S = 300.0
_INTEGRATED = re.compile(r"lavfi\.r128\.I=(-?[\d.]+|-inf)")
_PEAK = re.compile(r"lavfi\.r128\.true_peaks_ch\d=([\d.]+)")


class LoudnessFitter:
    """Trial encodes of one mix to a Fit."""

    def __init__(self, program: str) -> None:
        self._program = program

    def fit(self, mix: Path, goal: Loudness, rate: int) -> LoudnessFit:
        lufs, _ = self.measure(mix)
        if lufs is None:
            raise RenderError("the sound is silent, so there is no loudness to normalise")
        gain = goal.lufs - lufs
        ceiling = goal.true_peak - AAC_HEADROOM_DB
        best: tuple[float, LoudnessFit] | None = None
        slope, last = FIRST_SLOPE, None
        for trial in range(1, MAX_TRIALS + 1):
            got_lufs, got_peak = self._trial(mix, gain, ceiling, rate)
            fit = LoudnessFit(gain, ceiling, got_lufs, got_peak)
            off = got_lufs - goal.lufs
            over = got_peak - (goal.true_peak - PEAK_MARGIN_DB)
            LOG.info(
                "loudness trial %d: gain %+.2f dB, ceiling %.2f dBFS -> %.2f LUFS, %.2f dBTP",
                trial, gain, ceiling, got_lufs, got_peak,
            )  # fmt: skip
            if abs(off) <= LEVEL_TOLERANCE_LU and over <= 0:
                return fit
            # A peak over the ceiling is the worse miss, so it weighs double.
            badness = 2 * max(0.0, over) + max(0.0, abs(off) - LEVEL_TOLERANCE_LU)
            if best is None or badness < best[0]:
                best = (badness, fit)
            if last is not None and abs(gain - last[0]) > 0.05:
                slope = min(1.0, max(MIN_SLOPE, (got_lufs - last[1]) / (gain - last[0])))
            last = (gain, got_lufs)
            if over > 0:
                ceiling -= over
                # The limiter moved, so the slope of the last two trials no longer describes it.
                last = None
            gain -= off / slope
        assert best is not None
        LOG.warning(
            "loudness did not settle in %d trials; the closest is %.2f LUFS, %.2f dBTP",
            MAX_TRIALS, best[1].lufs, best[1].peak,
        )  # fmt: skip
        return best[1]

    def _trial(self, mix: Path, gain: float, ceiling: float, rate: int) -> tuple[float, float]:
        """The loudness and true peak of the mix after the gain, the limiter and the AAC encode."""
        chain = f"volume={gain:.3f}dB,alimiter=limit={limiter_limit(ceiling):.4g}:level=disabled"
        chain += f":latency=1,{SOUND_FORMAT}"
        with tempfile.TemporaryDirectory(prefix="ffkit-fit-") as folder:
            coded = Path(folder) / "trial.m4a"
            self._run(
                [
                    "-y",
                    "-i",
                    str(mix),
                    "-af",
                    chain,
                    "-ar",
                    str(rate),
                    "-ac",
                    "2",
                    *AAC_ARGS,
                    str(coded),
                ]
            )
            lufs, peak = self.measure(coded)
        if lufs is None or peak is None:
            raise RenderError("a loudness trial came out silent")
        return lufs, peak

    def measure_part(self, part: AudioPart, rate: int) -> float | None:
        """Integrated LUFS of the sound a stem is read for, after its filter, not its gain."""
        chain = [f"aresample={rate}", SOUND_FORMAT, *part.filters]
        lufs, _ = self.measure(part.source.path, chain, part.trim_s, part.span_s)
        return lufs

    def measure(
        self,
        path: Path,
        filters: Sequence[str] = (),
        seek_s: float = 0.0,
        length_s: float | None = None,
    ) -> tuple[float | None, float | None]:
        """Integrated LUFS and true peak in dBFS, None when silent, of `length_s` of the file from
        `seek_s` through `filters`. The metadata form is read for its three decimals; the summary
        of ebur128 rounds to 0.1, which is too coarse to steer."""
        meter = "ebur128=peak=true:metadata=1,ametadata=mode=print:file=-"
        graph = ",".join([*filters, meter])
        window = ["-ss", f"{seek_s:.6f}"] if seek_s else []
        if length_s is not None:
            window += ["-t", f"{length_s:.6f}"]
        text = self._run(
            [*window, "-i", str(path), "-vn", "-af", graph, "-f", "null", "-"], stdout=True
        )
        integrated = _INTEGRATED.findall(text)
        peaks = [float(each) for each in _PEAK.findall(text)]
        if not integrated or not peaks or integrated[-1] == "-inf" or max(peaks) <= 0:
            return None, None
        return float(integrated[-1]), 20 * math.log10(max(peaks))

    def _run(self, args: list[str], stdout: bool = False) -> str:
        argv = [self._program, "-nostdin", "-hide_banner", "-nostats", "-v", "info", *args]
        try:
            done = run_tool(argv, TRIAL_TIMEOUT_S)
        except ToolError as error:
            reason = error.stderr.strip()[-800:] if error.kind == "exit" else str(error)
            raise RenderError(f"the loudness trial failed: {reason}") from error
        return done.stdout_text if stdout else done.stderr_text


def level_stems(plan: RenderPlan, measure: Callable[[AudioPart], float | None]) -> RenderPlan:
    """Turns each stem's `target_lufs` into gain: the stem is measured once, however many runs it
    has, and `gain_db` rises by the distance to the target. A linear gain keeps the stem's own
    dynamics, which the compressor of `loudnorm` would not, and the measure is the very sound
    that the mix reads, so no second pass is needed."""
    levels: dict[tuple[Path, float, float | None, tuple[str, ...]], float | None] = {}
    parts: list[AudioPart] = []
    for part in plan.parts:
        if part.target_lufs is None:
            parts.append(part)
            continue
        key = (part.source.path, part.trim_s, part.span_s, part.filters)
        if key not in levels:
            levels[key] = measure(part)
        found = levels[key]
        stem_id = part.part_id.split("#")[0]
        if found is None:
            LOG.warning(
                "stem %s is silent, so its target of %g LUFS is not applied",
                stem_id,
                part.target_lufs,
            )
            parts.append(replace(part, target_lufs=None))
            continue
        gain = part.target_lufs - found
        LOG.info(
            "stem %s measures %.2f LUFS: %+.2f dB to reach %g",
            stem_id,
            found,
            gain,
            part.target_lufs,
        )
        parts.append(replace(part, gain_db=part.gain_db + gain, target_lufs=None))
    return replace(plan, parts=tuple(parts))
