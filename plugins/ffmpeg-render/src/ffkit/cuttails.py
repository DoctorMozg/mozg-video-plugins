"""Where a spoken shot of a reel edit starts and ends against the energy of its source: the voice
still decaying at an out point, a word already begun at an in point. Read-only; `cutsnap` moves
the cuts this finds."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ffkit.cutkind import CONTIGUOUS, PHRASE_END, cut_kind
from ffkit.cutsettings import CutError, TailSettings
from ffkit.plan import RenderPlan
from ffkit.probe import Prober
from ffkit.reel import ReelEdit
from ffkit.reelwindows import ReelWindows
from ffkit.scanmedia import MediaScanner
from ffkit.scansignal import frame_levels

LOG = logging.getLogger(__name__)

RATE = 16000
HOP_S = 0.01
DECODE_TIMEOUT_S = 600.0
ONSET_PROBE_S = 0.1


@dataclass(frozen=True)
class SourceLevels:
    """The level of a source in dB per 10 ms frame, and the three lines drawn from its floor."""

    db: NDArray[np.float64]
    floor: float
    voice: float
    decayed: float

    def frame(self, seconds: float) -> int:
        return min(max(round(seconds / HOP_S), 0), len(self.db))


@dataclass(frozen=True)
class CutRow:
    """One voiced shot: its out cut and its in cut, in source seconds."""

    shot_id: str
    kind: str
    source_in: float
    source_out: float
    tail_kept_ms: int
    decay_lost_ms: int
    decayed_at: float
    voice_returns_at: float | None
    onset_db: float
    onset_clipped: bool
    onset_starts: float | None
    flag_out: bool
    flag_in: bool
    # Within guard_ms of a word on the far side: nothing clipped yet, but a frame of rounding would.
    tight_out: bool
    tight_in: bool
    onset_after_ms: int | None

    @property
    def next_voice_ms(self) -> int | None:
        if self.voice_returns_at is None:
            return None
        return round((self.voice_returns_at - self.source_out) * 1000)

    def as_dict(self) -> dict[str, object]:
        row = asdict(self)
        row["next_voice_ms"] = self.next_voice_ms
        return row


class TailAnalyser:
    def __init__(self, prober: Prober, settings: TailSettings | None = None) -> None:
        self._prober = prober
        self._settings = settings or TailSettings()
        self._levels: dict[Path, SourceLevels] = {}

    def levels(self, path: Path) -> SourceLevels:
        if path not in self._levels:
            duration = self._prober.probe(path).duration_s
            if not duration:
                raise CutError(f"{path} has no duration; its sound cannot be measured")
            settings = self._settings
            profile = MediaScanner(DECODE_TIMEOUT_S).audio_pass(
                path, -38.0, 0.22, float(duration), settings.highpass_hz
            )
            db = frame_levels(profile.samples, RATE, HOP_S)
            if db.size == 0:
                raise CutError(f"{path} gave no sound to measure")
            floor = float(np.percentile(db, settings.floor_percentile))
            LOG.info("%s: room floor %.1f dB over %d frame(s)", path.name, floor, db.size)
            self._levels[path] = SourceLevels(
                db, floor, floor + settings.voice_db, floor + settings.decayed_db
            )
        return self._levels[path]

    def analyse(self, edit: ReelEdit, plan: RenderPlan) -> list[CutRow]:
        pieces, rate = plan.pieces, float(plan.rate)
        index = {piece.shot_id: number for number, piece in enumerate(pieces)}
        rows = []
        for shot_id, path, window in ReelWindows(edit, plan).shot_spans():
            number = index[shot_id]
            after = pieces[number + 1] if number + 1 < len(pieces) else None
            kind = cut_kind(pieces[number], after, rate, self._settings.sentence_gap_s)
            before_joined = number > 0 and (
                cut_kind(pieces[number - 1], pieces[number], rate) == CONTIGUOUS
            )
            rows.append(
                self._row(
                    shot_id,
                    self.levels(path),
                    (window.source_in, window.source_out),
                    kind,
                    before_joined,
                )
            )
        return rows

    def _row(
        self,
        shot_id: str,
        levels: SourceLevels,
        window: tuple[float, float],
        kind: str,
        before_joined: bool,
    ) -> CutRow:
        s, db = self._settings, levels.db
        begin, end = levels.frame(window[0]), levels.frame(window[1])
        last = end
        while last > begin and db[last - 1] <= levels.voice:
            last -= 1
        decayed, dipped = end, False
        while decayed < len(db) and db[decayed] > levels.decayed:
            dipped = dipped or db[decayed] <= levels.voice
            if dipped and db[decayed] > levels.voice:
                break  # the next word begins before the decay is over
            decayed += 1
        back = decayed
        while back < len(db) and db[back] <= levels.voice:
            back += 1
        kept, lost = round((end - last) * HOP_S * 1000), round((decayed - end) * HOP_S * 1000)
        probe = db[max(begin - round(ONSET_PROBE_S / HOP_S), 0) : begin]
        near = db[max(begin - round(s.onset_ms / 1000 / HOP_S), 0) : begin]
        onset_db = float(probe.max()) if probe.size else float(levels.floor)
        clipped = bool(near.size and near.max() > levels.voice)
        guard = round(s.guard_ms / 1000 / HOP_S)
        ahead = np.flatnonzero(db[begin : begin + guard] > levels.voice)
        after_ms = round(int(ahead[0]) * HOP_S * 1000) if ahead.size else None
        returns_ms = round((back - end) * HOP_S * 1000) if back < len(db) else None
        flag_out = kind != CONTIGUOUS and kept < s.keep_ms and lost >= s.lost_ms
        flag_in = clipped and not before_joined
        starts = None
        if clipped:
            first = begin - near.size + int(np.flatnonzero(near > levels.voice)[0])
            while first > 0 and db[first - 1] > levels.voice:
                first -= 1
            starts = first * HOP_S
        return CutRow(
            shot_id=shot_id,
            kind=kind,
            source_in=window[0],
            source_out=window[1],
            tail_kept_ms=kept,
            decay_lost_ms=lost,
            decayed_at=decayed * HOP_S,
            voice_returns_at=back * HOP_S if back < len(db) else None,
            onset_db=round(onset_db, 1),
            onset_clipped=clipped,
            onset_starts=starts,
            flag_out=flag_out,
            flag_in=flag_in,
            tight_out=kind != CONTIGUOUS
            and not flag_out
            and returns_ms is not None
            and returns_ms < s.guard_ms,
            tight_in=not before_joined and not flag_in and after_ms is not None,
            onset_after_ms=after_ms,
        )


def table_text(rows: list[CutRow], settings: TailSettings) -> str:
    lines = [
        f"{'shot':8} {'out (source s)':>14} {'kind':18} {'tail kept':>9} {'decay lost':>10} "
        f"{'next voice':>10} {'onset dB':>8}  flags"
    ]
    for row in rows:
        next_voice = "none" if row.next_voice_ms is None else f"{row.next_voice_ms} ms"
        marks = (
            ("OUT", row.flag_out),
            ("IN", row.flag_in),
            ("tight-out", row.tight_out),
            ("tight-in", row.tight_in),
        )
        flags = [name for name, on in marks if on]
        lines.append(
            f"{row.shot_id:8} {row.source_out:14.2f} {row.kind:18} {row.tail_kept_ms:6} ms "
            f"{row.decay_lost_ms:7} ms {next_voice:>10} {row.onset_db:8.1f}  {' '.join(flags)}"
        )
    flagged = sum(row.flag_out or row.flag_in for row in rows)
    tight = sum(row.tight_out or row.tight_in for row in rows)
    lines.append(
        f"{flagged} of {len(rows)} voiced shot(s) flagged (out: tail kept under "
        f"{settings.keep_ms:g} ms and decay lost {settings.lost_ms:g} ms or more; in: voice above "
        f"the line in the {settings.onset_ms:g} ms before the cut). Thresholds: heuristic, one "
        "clip, UNTESTED elsewhere; with noise or a bed under the voice the check misses cuts "
        "(11 of 11 clean, 6 to 10 of 11 mixed, synthetic, 2026-11-19)."
    )
    if tight:
        lines.append(
            f"warning: {tight} cut(s) clip nothing but sit under {settings.guard_ms:g} ms from a "
            "word on the far side (tight-out: the next word after the out point; tight-in: a word "
            "after the in point); a frame of rounding would clip it."
        )
    return "\n".join(lines)


def phrase_end_flags(rows: list[CutRow]) -> list[CutRow]:
    return [row for row in rows if row.flag_out and row.kind == PHRASE_END]
