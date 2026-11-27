"""Mouth charts timed to speech: Rhubarb's cues become a swap track on frames that reads as talk."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from animkit.scene_model import Key, SceneError, mapping, number

# Rhubarb's mouth set after Hanna-Barbera: six basic shapes A-F, extended G (F, V), H (long L) and
# X (rest); Rhubarb Lip Sync 1.14.0 README, read 2026-11-18.
BASIC_MOUTHS = ("A", "B", "C", "D", "E", "F")
EXTENDED_MOUTHS = ("G", "H", "X")
MOUTHS = BASIC_MOUTHS + EXTENDED_MOUTHS
# The mouth leads the sound by 1 to 2 frames and holds each drawing at least 2 frames (Lemay;
# Animation Apprentice, 2022-04-01, read 2026-11-18). Practice values, UNTESTED on viewers here.
LEAD_FRAMES = 1
MAX_LEAD_FRAMES = 2
FLOOR_FRAMES = 2


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    mouth: str


@dataclass
class _Run:
    start: int
    end: int
    mouth: str

    @property
    def frames(self) -> int:
        return self.end - self.start


class MouthTiming:
    """Quantises cues to frames, leads the sound, and drops flicker below the floor.

    A closed A always keeps a frame, since it carries a P, B or M; so does a C or E next to a D,
    which Rhubarb puts in as an in-between.
    """

    def __init__(self, fps: Fraction, lead_frames: int = LEAD_FRAMES) -> None:
        if not 0 <= lead_frames <= MAX_LEAD_FRAMES:
            raise SceneError(f"lead_frames must be 0 to {MAX_LEAD_FRAMES}, got {lead_frames}")
        self._fps = fps
        self._lead = lead_frames

    def keys(self, cues: tuple[Cue, ...], at_s: float, rest: str) -> tuple[Key, ...]:
        runs = self._quantised(cues, at_s)
        runs = self._floored(runs)
        keys = [Key(float(run.start / self._fps), run.mouth) for run in runs]
        keys.append(Key(float(runs[-1].end / self._fps), rest))
        if keys[0].t > 0:
            keys.insert(0, Key(0.0, rest))
        return _without_repeats(keys)

    def _frame(self, t: float) -> int:
        return max(0, round(Fraction(t) * self._fps) - self._lead)

    def _quantised(self, cues: tuple[Cue, ...], at_s: float) -> list[_Run]:
        runs: list[_Run] = []
        for cue in cues:
            run = _Run(self._frame(at_s + cue.start), self._frame(at_s + cue.end), cue.mouth)
            if runs and runs[-1].mouth == run.mouth:
                runs[-1].end = run.end
            else:
                runs.append(run)
        return runs

    def _floored(self, runs: list[_Run]) -> list[_Run]:
        kept: list[_Run] = []
        for index, run in enumerate(runs):
            after = runs[index + 1] if index + 1 < len(runs) else None
            least = (
                1 if self._keeps_a_frame(kept[-1] if kept else None, run, after) else FLOOR_FRAMES
            )
            if run.frames == 0 and least == 1 and after is not None and after.frames > FLOOR_FRAMES:
                # A one-frame mouth that rounded to nothing borrows a frame from a long one after.
                run.end += 1
                after.start += 1
            if run.frames >= least:
                if kept and kept[-1].mouth == run.mouth:
                    kept[-1].end = run.end
                else:
                    kept.append(run)
            elif kept:
                kept[-1].end = run.end
            elif after is not None:
                after.start = run.start
        if not kept:
            raise SceneError("the cues are too short to show a single mouth for a frame")
        return kept

    @staticmethod
    def _keeps_a_frame(before: _Run | None, run: _Run, after: _Run | None) -> bool:
        if run.mouth == "A":
            return True
        beside_d = (before is not None and before.mouth == "D") or (
            after is not None and after.mouth == "D"
        )
        return run.mouth in ("C", "E") and beside_d


def read_cues(value: object, where: str) -> tuple[Cue, ...]:
    """Rhubarb's mouthCues: in order, each ending where the next starts, mouths from A-H and X."""
    if not isinstance(value, list) or not value:
        raise SceneError(f"{where} must be a non-empty list of Rhubarb mouth cues")
    cues: list[Cue] = []
    for index, raw in enumerate(value):
        here = f"{where}[{index}]"
        item: Mapping[str, object] = mapping(raw, here)
        mouth = item.get("value")
        if mouth not in MOUTHS:
            raise SceneError(f"{here}.value must be one of {', '.join(MOUTHS)}, got {mouth!r}")
        cue = Cue(
            number(item.get("start"), f"{here}.start"),
            number(item.get("end"), f"{here}.end"),
            str(mouth),
        )
        if cue.end <= cue.start:
            raise SceneError(f"{here} ends at {cue.end:g} s, not after its start {cue.start:g} s")
        if cues and abs(cue.start - cues[-1].end) > 1e-6:
            raise SceneError(
                f"{here} starts at {cue.start:g} s, not at the end of the cue before, "
                f"{cues[-1].end:g} s"
            )
        cues.append(cue)
    if cues[0].start < 0:
        raise SceneError(f"{where} starts before 0 s")
    return tuple(cues)


def _without_repeats(keys: list[Key]) -> tuple[Key, ...]:
    kept: list[Key] = []
    for key in keys:
        if kept and kept[-1].v == key.v:
            continue
        if kept and kept[-1].t == key.t:
            kept[-1] = key
        else:
            kept.append(key)
    return tuple(kept)
