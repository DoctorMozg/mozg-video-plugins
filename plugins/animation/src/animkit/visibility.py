"""`animkit scene visibility`: the share of each part's own drawing that shows in the composite,
step by step, and the parts that act while hidden, flicker through gaps or never show."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from animkit.errors import AnimError
from animkit.masks import MaskRender, Pane
from animkit.scene_model import Part, Scene

LOG = logging.getLogger(__name__)

STEP_S = 1 / 12
# Design values from one field report, a document that only flickered through 20 px gaps
# between racks (2026-11-18); see anim-shot for the 26 scenes of 2026-11-19.
ACTING_HIDDEN_SHARE = 0.3
SHOWS_SHARE = 0.05
SHORT_RUN_S = 0.3
SHORT_RUNS_FOR_FLICKER = 2


@dataclass(frozen=True)
class Sample:
    """One step: the target's pixels drawn alone, and the ones that show in the composite;
    `whole` counts the target with its children, or None when it has none."""

    t: float
    drawn_px: int
    seen_px: int
    acting: bool
    whole: tuple[int, int] | None = None

    @property
    def share(self) -> float | None:
        return None if not self.drawn_px else min(1.0, self.seen_px / self.drawn_px)

    @property
    def whole_share(self) -> float | None:
        if self.whole is None:
            return self.share
        drawn, seen = self.whole
        return None if not drawn else min(1.0, seen / drawn)


@dataclass(frozen=True)
class PartVisibility:
    part: str
    step_s: float
    samples: tuple[Sample, ...]

    def summary(self) -> str:
        # A group part draws nothing itself; what shows is its children.
        shares = [s.whole_share for s in self.samples if s.whole_share is not None]
        if not shares:
            return f"{self.part}: not drawn in frame on any of {len(self.samples)} steps"
        mean = sum(shares) / len(shares)
        return (
            f"{self.part}: {mean:.0%} visible on average, {min(shares):.0%} at least, "
            f"drawn on {len(shares)} of {len(self.samples)} steps"
        )

    def findings(self) -> list[str]:
        drawn = [s for s in self.samples if s.whole_share is not None]
        if not drawn:
            return [f"{self.part}: never drawn in frame; remove it or give it a time on screen"]
        # A joint whose own art stays hidden is no dead weight while its children show.
        if all((s.whole_share or 0.0) < SHOWS_SHARE for s in drawn):
            worst = max(s.whole_share or 0.0 for s in drawn)
            return [f"{self.part}: never shows, at most {worst:.0%} visible; it is dead weight"]
        return [*self._acting_hidden(), *self._flicker()]

    def _acting_hidden(self) -> Iterator[str]:
        # An upper arm tucked behind the torso hides itself; its forearm and hand carry the move.
        flagged = [
            (whole := s.whole_share) is not None and s.acting and whole < ACTING_HIDDEN_SHARE
            for s in self.samples
        ]
        for first, last in self._joined(list(_runs(flagged))):
            # A hide no longer than a glimpse goes unnoticed: a limb that crosses behind the body.
            if (last - first + 1) * self.step_s < SHORT_RUN_S + 1e-9:
                continue
            span = self.samples[first : last + 1]
            worst = min(s.whole_share or 0.0 for s in span)
            yield (
                f"{self.part}: moves while under {ACTING_HIDDEN_SHARE:.0%} visible from "
                f"{span[0].t:.2f} to {span[-1].t + self.step_s:.2f} s (at worst {worst:.0%})"
            )

    def _joined(self, runs: list[tuple[int, int]]) -> list[tuple[int, int]]:
        """Runs apart by less than a short glimpse are one stretch: a part that slips past gaps."""
        joined: list[tuple[int, int]] = []
        for first, last in runs:
            if joined and (first - joined[-1][1] - 1) * self.step_s < SHORT_RUN_S - 1e-9:
                joined[-1] = (joined[-1][0], last)
            else:
                joined.append((first, last))
        return joined

    def _flicker(self) -> Iterator[str]:
        shows = [(s.share or 0.0) >= SHOWS_SHARE for s in self.samples]
        end = len(self.samples) - 1
        # A run cut by the start or end of the scene is no glimpse: it may go on in the next shot.
        # Nor is one between steps where the part is not drawn: a blink, not a cover with gaps.
        short = [
            (first, last)
            for first, last in _runs(shows)
            if (last - first + 1) * self.step_s < SHORT_RUN_S - 1e-9
            and first > 0
            and last < end
            and self.samples[first - 1].share is not None
            and self.samples[last + 1].share is not None
        ]
        if len(short) >= SHORT_RUNS_FOR_FLICKER:
            times = ", ".join(f"{self.samples[first].t:.2f}" for first, _ in short[:6])
            yield (
                f"{self.part}: flickers, showing in {len(short)} glimpses shorter than "
                f"{SHORT_RUN_S:g} s (at {times} s)"
            )


def _runs(flags: Sequence[bool]) -> Iterator[tuple[int, int]]:
    start = None
    for index, flag in enumerate([*flags, False]):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            yield start, index - 1
            start = None


def drawn_parts(scene: Scene) -> list[str]:
    """The parts with a drawing of their own; a part that only holds others shows nothing."""
    return [
        part.id
        for part in scene.parts
        if part.art or part.swaps or part.text is not None or part.morph is not None
    ]


class ActingClock:
    """Whether a part is being moved at t: a keyed value of it or of a parent changes then."""

    def __init__(self, scene: Scene) -> None:
        self._parents = {part.id: part.parent for part in scene.parts}
        self._spans: dict[str, list[tuple[float, float]]] = {}
        for track in scene.tracks:
            values = {key.v for key in track.keys}
            if track.follow is not None or track.loop:
                span = (0.0, scene.duration_s)
            elif len(values) > 1:
                span = (track.keys[0].t, track.keys[-1].t)
            else:
                continue
            self._spans.setdefault(track.part, []).append(span)

    def acting(self, part: str, t: float, step_s: float) -> bool:
        chain: str | None = part
        while chain is not None:
            for first, last in self._spans.get(chain, []):
                if first < t + step_s and t <= last:
                    return True
            chain = self._parents.get(chain)
        return False


class VisibilityMeter:
    def __init__(self, masks: MaskRender | None = None) -> None:
        self._masks = masks or MaskRender()

    def measure(self, scene: Scene, part: str, step_s: float = STEP_S) -> PartVisibility:
        """Renders the part's masks and counts its pixels at every step of the scene."""
        target = _find(scene, part)
        # Panes: the target white in the scene, then alone; again with its children, if any.
        panes = [Pane(target.id), Pane(target.id, solo=True)]
        if any(other.parent == target.id for other in scene.parts):
            panes += [Pane(target.id, subtree=True), Pane(target.id, solo=True, subtree=True)]
        step, counts = self._masks.read(
            scene, panes, step_s, lambda frame: tuple(frame.count(i) for i in range(len(panes)))
        )
        clock = ActingClock(scene)
        samples = tuple(
            Sample(
                index * step,
                count[1],
                count[0],
                clock.acting(target.id, index * step, step),
                (count[3], count[2]) if len(count) == 4 else None,
            )
            for index, count in enumerate(counts)
        )
        LOG.info("%s: %d steps of %g s measured", target.id, len(samples), step)
        return PartVisibility(target.id, step, samples)


def _find(scene: Scene, part: str) -> Part:
    for candidate in scene.parts:
        if candidate.id == part:
            return candidate
    raise AnimError(f"the scene has no part {part}")
