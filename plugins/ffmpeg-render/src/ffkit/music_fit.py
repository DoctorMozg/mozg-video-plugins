"""Does a track suit a cut: its length against the film, bit rate, loudness, tempo and downbeats,
its sections, and where to cut a bed so that its main drop lands on a chosen second of the reel."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ffkit import beats as beating
from ffkit.errors import MusicError
from ffkit.mediarun import ToolError, run_tool
from ffkit.music_licence import MusicShelf
from ffkit.music_sections import (
    CENTROID_STEP_OCT,
    LEVEL_STEP_DB,
    Section,
    SectionFinder,
)
from ffkit.probe import Prober
from ffkit.songgrid import load_song_grid
from ffkit.verify import parse_loudness

LOG = logging.getLogger(__name__)

# Full-length VBR files of 162 to 187 kbps were measured on real tracks (UNTESTED elsewhere), so a
# bit rate is called low only well under that; a short file is judged against what its record lists.
MIN_BIT_RATE = 128_000
PREVIEW_MAX_S = 35.0
PREVIEW_SLACK_S = 5.0
MEASURE_TIMEOUT_S = 300.0
# The fades of the one bed cut by hand and checked by ear; other beds may want others.
FADE_IN_S = 0.5
FADE_OUT_S = 3.0


@dataclass(frozen=True)
class BedPlan:
    """Where a track is read from so that its main drop lands on `drop_at_s` of the reel."""

    in_s: float
    length_s: float
    drop_s: float
    drop_at_s: float
    fade_in_s: float
    fade_out_s: float

    def entry(self, file: Path) -> str:
        document = {"file": str(file), "in_s": round(self.in_s, 2), "from_s": 0}
        document["to_s"] = round(self.length_s, 2)
        return json.dumps(document)


class MusicFit:
    def __init__(self, prober: Prober) -> None:
        self._prober = prober

    def check(
        self,
        song: Path,
        length_s: float,
        grid: Path | None = None,
        drop_at_s: float | None = None,
    ) -> list[str]:
        """Lines of a report on `song` for a film `length_s` long; a `grid` is a song analysis
        from `ffkit beats`, else the song is analysed here. With `drop_at_s` the report ends with
        a bed that lands the song's main drop on that second of the reel."""
        if length_s <= 0:
            raise MusicError(f"--length must be above 0, got {length_s:g}")
        if drop_at_s is not None and not 0 <= drop_at_s < length_s:
            raise MusicError(f"--drop-at must lie within 0 to {length_s:g} s, got {drop_at_s:g}")
        facts = self._prober.probe(song)
        if not facts.has_audio or facts.duration_s is None:
            raise MusicError(f"{song} holds no audio of a known length")
        lines = [self._length(facts.duration_s, length_s)]
        listed = MusicShelf.listed_duration(song)
        lines.append(self._quality(facts.bit_rate, facts.duration_s, listed))
        lines.append(self._loudness(song))
        samples = beating.decode(song)
        try:
            beats, downbeats = self._grid(samples, grid)
        except beating.BeatsError as error:
            lines.append(f"tempo: no beat grid found ({error})")
            downbeats = ()
        else:
            lines.append(self._tempo(beats, downbeats))
        sections = SectionFinder().find(samples, downbeats)
        lines += self._sections(sections)
        if drop_at_s is not None:
            lines += self._bed(song, sections, facts.duration_s, length_s, drop_at_s)
        return [line for line in lines if line]

    @staticmethod
    def _grid(
        samples: np.ndarray, grid: Path | None
    ) -> tuple[tuple[float, ...], tuple[float, ...]]:
        if grid is not None:
            found = load_song_grid(grid)
            return found.beats_s, found.downbeats_s
        analysis = beating.analyse(samples, tracker=beating.choose_tracker("auto"))
        return analysis.beats_s, analysis.downbeats_s

    @staticmethod
    def _length(have: float, need: float) -> str:
        if have < need:
            short = f"short by {need - have:.1f} s of the {need:g} s cut"
            return f"length: {have:.1f} s, {short}: a longer track or a loop point is needed"
        return f"length: {have:.1f} s, {have - need:.1f} s spare over the {need:g} s cut"

    @staticmethod
    def _quality(bit_rate: int | None, duration_s: float, listed_s: float | None) -> str:
        text = "bit rate: unknown" if bit_rate is None else f"bit rate: {bit_rate / 1000:.0f} kbps"
        if bit_rate is not None and bit_rate < MIN_BIT_RATE:
            text += f", under {MIN_BIT_RATE // 1000}: low quality; look for a better file"
        if (
            duration_s <= PREVIEW_MAX_S
            and listed_s is not None
            and listed_s > duration_s + PREVIEW_SLACK_S
        ):
            text += (
                f"; {duration_s:.0f} s of a track listed at {listed_s:.0f} s: typical of a "
                "preview, look for the full file"
            )
        return text

    @staticmethod
    def _loudness(song: Path) -> str:
        argv = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(song), "-vn"]
        argv += ["-af", "ebur128=peak=true", "-f", "null", "-"]
        try:
            done = run_tool(argv, MEASURE_TIMEOUT_S)
        except ToolError as error:
            raise MusicError(f"ffmpeg cannot measure {song.name}: {error}") from error
        integrated, peak = parse_loudness(done.stderr_text)
        if integrated is None:
            return "loudness: silent"
        return f"loudness: {integrated:.1f} LUFS integrated, true peak {peak:.1f} dBFS"

    @staticmethod
    def _tempo(beats: tuple[float, ...], downbeats: tuple[float, ...]) -> str:
        if len(beats) < 2:
            return "tempo: too few beats to say"
        bpm = 60.0 / float(np.median(np.diff(beats)))
        first = f"{downbeats[0]:.1f}" if downbeats else "?"
        return f"tempo: {bpm:.1f} bpm, {len(downbeats)} downbeats from {first} s"

    @staticmethod
    def _sections(sections: list[Section]) -> list[str]:
        if not sections:
            return [
                f"no clear section change: no step of {LEVEL_STEP_DB:g} dB or "
                f"{CENTROID_STEP_OCT:g} octave of brightness or more (heuristic)"
            ]
        lines = ["sections (heuristic, UNTESTED beyond a few tracks; check by ear):"]
        for section in sections:
            line = f"  {section.kind} at {section.landing_s:.1f} s"
            line += f" ({section.step_db:+.1f} dB, {section.centroid_oct:+.2f} octave"
            if section.downbeat_s is not None:
                line += f"; measured {section.time_s:.1f} s, snapped to a downbeat"
            lines.append(line + ")")
        return lines

    @staticmethod
    def _bed(
        song: Path, sections: list[Section], have: float, length_s: float, drop_at_s: float
    ) -> list[str]:
        drops = [s for s in sections if s.kind == "drop"]
        if not drops:
            return ["bed: the track has no drop to land; place it by ear"]
        plan = plan_bed(max(drops, key=lambda s: s.step_db), have, length_s, drop_at_s)
        if isinstance(plan, str):
            return [f"bed: {plan}"]
        return [
            f"bed: read from {plan.in_s:.2f} s of the track, so the drop at {plan.drop_s:.1f} s "
            f"lands on {plan.drop_at_s:g} s of the reel",
            f"bed fades: in {plan.fade_in_s:g} s, out {plan.fade_out_s:g} s ending at "
            f"{plan.length_s:g} s (an ffmpeg afade; a bed entry itself fades only 6 ms)",
            f"beds entry: {plan.entry(song)}",
        ]


def plan_bed(drop: Section, have: float, length_s: float, drop_at_s: float) -> BedPlan | str:
    """The bed that lands `drop` on `drop_at_s`, or why it cannot be cut."""
    start = drop.landing_s - drop_at_s
    if start < 0:
        return (
            f"the drop at {drop.landing_s:.1f} s is too early to land on {drop_at_s:g} s: "
            f"the earliest it can land is {drop.landing_s:.1f} s"
        )
    if start + length_s > have:
        return (
            f"reading from {start:.1f} s leaves {have - start:.1f} s of track for a "
            f"{length_s:g} s cut: choose an earlier --drop-at or a longer track"
        )
    return BedPlan(
        in_s=start,
        length_s=length_s,
        drop_s=drop.landing_s,
        drop_at_s=drop_at_s,
        fade_in_s=min(FADE_IN_S, drop_at_s / 2),
        fade_out_s=min(FADE_OUT_S, length_s / 4),
    )
