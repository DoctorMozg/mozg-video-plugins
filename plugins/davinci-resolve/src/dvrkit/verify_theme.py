"""The theme level check of dvr-verify: the music of an episode, metered over the stretches of its
cues that no voice covers, against the level its own file has plus the stem's planned gain. Level
consistency only, so a warning at most; the 2 LU limit separated 1.5 dB from 3 dB
shifts on 7 real music tracks with voice (2026-11-19) and is UNTESTED on real episodes."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from dvrkit.cli_io import MAX_JSON_BYTES, read_bounded_text
from dvrkit.conform_manifest import ManifestView, Stem, read_manifest
from dvrkit.errors import ResolveError
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_checks import media_path
from dvrkit.mix_levels import ItemLevels, LevelError, LevelMeter, Window
from dvrkit.planned_layout import PlannedLayout, Span, planned_layout
from dvrkit.strict_json import loads_strict
from dvrkit.timecode import whole_rate
from dvrkit.transcribe_check import first_failure
from dvrkit.verify_model import THEME_LEVEL, CheckResult, Finding, Level

LOG = logging.getLogger(__name__)

# Policy, UNTESTED on episodes: how far the level of a cue in the mix may sit from its file's.
LEVEL_TOLERANCE_LU = 2.0
# A short-term block is 3 s of sound; a bare stretch shorter than that has no level to speak of.
MIN_STRETCH_S = 3.0
# ffmpeg stops at the end of a file, so a window this long holds all of it.
WHOLE_FILE_S = 24 * 3600.0
FILE_STATUSES = ("ok", "stale")


class ThemeCheckError(ResolveError):
    """The manifest cannot be read for this check; nothing was measured."""


@dataclass(frozen=True)
class Cue:
    """One music stem as it sounds in the episode: the stretches no voice covers, in seconds, and
    the level it should sit at."""

    stem: Stem
    expected: float
    stretches: tuple[tuple[float, float], ...]


def _free(piece: Span, voices: Sequence[Span], fps: int) -> list[tuple[float, float]]:
    """The parts of `piece` no voice covers that are long enough to meter, in seconds."""
    free = [(piece.start, piece.end)]
    for voice in sorted(voices, key=lambda each: each.start):
        left: list[tuple[int, int]] = []
        for start, end in free:
            if not voice.overlaps(Span(start, end)):
                left.append((start, end))
                continue
            left += [(start, min(end, voice.start)), (max(start, voice.end), end)]
        free = [(start, end) for start, end in left if end > start]
    seconds = [(start / fps, end / fps) for start, end in free]
    return [(start, end) for start, end in seconds if end - start >= MIN_STRETCH_S]


def energy_mean(levels: Iterable[tuple[float, float]]) -> float:
    """The level of stretches played one after another, from (LUFS, seconds) pairs."""
    pairs = list(levels)
    total = sum(seconds for _, seconds in pairs)
    energy = sum(seconds * 10 ** (level / 10) for level, seconds in pairs)
    return 10 * math.log10(energy / total)


class ThemeLevels:
    """Meters the music of an episode where it plays alone and says when it left its level."""

    def __init__(self, meter: LevelMeter) -> None:
        if not callable(getattr(meter, "measure", None)):
            raise ValueError(f"the meter must have measure, got {meter!r}")
        self._meter = meter

    def check(self, episode: Path, manifest: Path) -> CheckResult:
        try:
            cues, skipped = self._cues(manifest)
            findings = [self._judge(episode, cue) for cue in cues]
        except (ThemeCheckError, LevelError) as error:
            LOG.warning("the theme levels could not be read: %s", error)
            message = f"the music levels cannot be checked: {error}"
            return CheckResult(
                THEME_LEVEL, (Finding(Level.WARN, "theme_level_unmeasurable", message),)
            )
        findings += skipped
        if not findings:
            note = "the manifest has no music stem that plays"
            findings.append(Finding(Level.SKIP, "theme_level_no_music", note))
        return CheckResult(THEME_LEVEL, tuple(findings))

    def _cues(self, manifest: Path) -> tuple[list[Cue], list[Finding]]:
        text = read_bounded_text(manifest, "the manifest", MAX_JSON_BYTES)
        checker = ManifestChecker.bundled()
        report = checker.check_text(text)
        if report.failed:
            raise ThemeCheckError(
                f"the manifest {manifest} fails its checks: {first_failure(report)}"
            )
        document = checker.lifted(cast("dict[str, object]", loads_strict(text)))
        view = read_manifest(document)
        fps = whole_rate(view.project.timeline_fps)
        layout = planned_layout(view, fps)
        levels: dict[str, ItemLevels] = {}

        def whole(stem: Stem) -> ItemLevels:
            if stem.stem_id not in levels:
                path = media_path(document, manifest.parent, cast("str", stem.file))
                levels[stem.stem_id] = self._meter.measure(Window(path, 0.0, WHOLE_FILE_S))
            return levels[stem.stem_id]

        def frames(stem: Stem) -> int:
            return math.ceil(whole(stem).measured_s * fps)

        voices = self._voices(view, layout, frames)
        cues: list[Cue] = []
        skipped: list[Finding] = []
        for stem in view.stems:
            if stem.kind != "music" or stem.status not in FILE_STATUSES or stem.file is None:
                continue
            own = whole(stem).integrated
            pieces = layout.stem_pieces(stem, frames(stem))
            stretches = tuple(
                found
                for piece in pieces
                for found in _free(Span(piece.start, piece.end), voices, fps)
            )
            if own is None or not stretches:
                why = (
                    "its file holds no sound above the gate"
                    if own is None
                    else (f"no stretch of {MIN_STRETCH_S:g} s or more plays without a voice")
                )
                skipped.append(
                    Finding(Level.SKIP, "theme_level_unmeasured", f"stem {stem.stem_id}: {why}")
                )
                continue
            cues.append(Cue(stem, own + (stem.gain_db or 0.0), stretches))
        return cues, skipped

    @staticmethod
    def _voices(
        view: ManifestView, layout: PlannedLayout, frames: Callable[[Stem], int]
    ) -> list[Span]:
        spans: list[Span] = []
        for stem in view.stems:
            if stem.kind == "voice" and stem.file is not None and stem.status in FILE_STATUSES:
                spans += [Span(p.start, p.end) for p in layout.stem_pieces(stem, frames(stem))]
        # The speech of a lip-sync clip is in its own sound, so the whole shot counts as a voice.
        for shot in view.shots:
            placed = layout.shots.get(shot.shot_id) or layout.inserts.get(shot.shot_id)
            if shot.audio_content == "speech_lipsync" and placed is not None:
                spans.append(placed)
        return spans

    def _judge(self, episode: Path, cue: Cue) -> Finding:
        heard = []
        for start, end in cue.stretches:
            found = self._meter.measure(Window(episode, start, end - start)).integrated
            if found is not None:
                heard.append((found, end - start))
        name = cue.stem.stem_id
        if not heard:
            return Finding(
                Level.SKIP,
                "theme_level_unmeasured",
                f"stem {name}: the episode is silent where it plays",
            )
        level = round(energy_mean(heard), 1)
        wanted = round(cue.expected, 1)
        off = round(level - wanted, 1)
        LOG.info("music %s: %.1f LUFS in the episode, %.1f expected", name, level, wanted)
        ok = abs(off) <= LEVEL_TOLERANCE_LU
        text = (
            f"music stem {name} sits at {level:g} LUFS in the episode, {wanted:g} from its file "
            f"and gain, {off:+g} LU (limit {LEVEL_TOLERANCE_LU:g}, UNTESTED)"
        )
        return Finding(Level.PASS if ok else Level.WARN, THEME_LEVEL, text, level, wanted)
