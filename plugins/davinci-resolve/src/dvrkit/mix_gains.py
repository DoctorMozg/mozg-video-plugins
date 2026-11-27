"""Gains for the sound items of a conform plan: a target loudness for the takes' own sound, and one
per stem kind when the user gives it, set against the body each item was metered at."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Protocol, get_args

from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import STEM_KINDS, StemPlacement
from dvrkit.mix_levels import GATE_LUFS, ItemLevels
from dvrkit.report import quoted
from dvrkit.track_items import PlannedItem
from dvrkit.validate import is_number

LOG = logging.getLogger(__name__)

# The takes' own sound: the sound of the pictures on A1 and the sound an insert adds on its lane.
TAKES = "takes"
GROUPS: tuple[str, ...] = (TAKES, *STEM_KINDS)
TAKE_ROLES = ("sound", "lane")
# The cap at the top of the measured range: AudioVolume reads back exactly from -100 to
# +6, and +12 reads back 12.0 and renders 12 dB louder, unlimited (audio-volume-above-6-db-applies).
MAX_RAISE_DB = 12.0
Decision = Literal["target", "capped", "planned", "kept", "muted", "silent", "unmetered"]
DECISIONS: tuple[Decision, ...] = get_args(Decision)
FROM_TARGET: tuple[Decision, ...] = ("target", "capped")


class GainError(ValueError):
    """A target the user typed cannot be used."""


@dataclass(frozen=True)
class Targets:
    """Integrated loudness per group in LUFS; a group left out keeps the gain it has."""

    lufs: Mapping[str, float]

    def __post_init__(self) -> None:
        if not isinstance(self.lufs, Mapping):
            raise GainError(f"targets must map a group to LUFS, got {quoted(self.lufs)}")
        for group, value in self.lufs.items():
            if group not in GROUPS:
                raise GainError(f"no group {quoted(group)}; the groups are {', '.join(GROUPS)}")
            # A target at or under the gate could never be metered, and one over 0 LUFS clips.
            if not is_number(value) or not GATE_LUFS < value <= 0:
                raise GainError(
                    f"the target of {group} must be a loudness above {GATE_LUFS:g} and at most "
                    f"0 LUFS, got {quoted(value)}"
                )
        object.__setattr__(self, "lufs", MappingProxyType(dict(self.lufs)))

    @classmethod
    def parse(cls, texts: Sequence[str]) -> Targets:
        """Targets from `group=LUFS` words as typed on the command line; a group given twice is
        refused rather than one of them silently winning."""
        found: dict[str, float] = {}
        for text in texts:
            group, sign, number = text.partition("=")
            group = group.strip()
            if not sign or not group:
                raise GainError(f"a target is GROUP=LUFS, such as takes=-23, got {quoted(text)}")
            if group in found:
                raise GainError(f"the target of {group} is given twice")
            try:
                found[group] = float(number)
            except ValueError:
                raise GainError(f"the target of {group} is no number: {quoted(number)}") from None
        return cls(found)

    @property
    def text(self) -> str:
        if not self.lufs:
            return "none"
        named = (f"{group} {self.lufs[group]:g} LUFS" for group in GROUPS if group in self.lufs)
        return ", ".join(named)


class Measured(Protocol):
    """One planned sound item and what the meter found over its window, None when it found
    nothing to read."""

    @property
    def planned(self) -> PlannedItem: ...

    @property
    def levels(self) -> ItemLevels | None: ...


@dataclass(frozen=True)
class ProposedGain:
    """The gain an item gets and why; `gain_db` None leaves the item as it is. `wanted_db` is the
    gain the target asks before the cap."""

    planned: PlannedItem
    group: str
    decision: Decision
    gain_db: float | None = None
    body: float | None = None
    wanted_db: float | None = None

    def __post_init__(self) -> None:
        if self.decision not in DECISIONS:
            raise ValueError(
                f"decision must be one of {', '.join(DECISIONS)}, got {self.decision!r}"
            )
        if self.decision in FROM_TARGET and (self.gain_db is None or self.wanted_db is None):
            raise ValueError(f"a gain from a target needs its numbers: {self.label}")

    @property
    def label(self) -> str:
        return self.planned.key.label

    @property
    def text(self) -> str:
        """What happens to the item, as the page shows it."""
        if self.decision == "target":
            return f"{self.gain_db:+.1f} dB from a body of {self.body:.1f} LUFS"
        if self.decision == "capped":
            return (
                f"{self.gain_db:+.1f} dB, CAPPED: a body of {self.body:.1f} LUFS needs "
                f"{self.wanted_db:+.1f} dB"
            )
        if self.decision == "planned":
            planned = "none" if self.gain_db is None else f"{self.gain_db:+.1f} dB"
            return f"the planned gain, {planned}"
        return {
            "kept": f"left as it is, no target for {self.group}",
            "muted": "muted by the plan, left switched off",
            "silent": "no sound above the gate, left as it is",
            "unmetered": "not metered, left as it is",
        }[self.decision]


def _stem(plan: ConformPlan, planned: PlannedItem) -> StemPlacement:
    found = next((each for each in plan.stems if each.stem_id == planned.key.owner), None)
    if found is None:
        raise ValueError(f"{planned.key.label} names no stem of the plan")
    return found


def item_group(plan: ConformPlan, planned: PlannedItem) -> str:
    """`takes` for the sound of a picture or an insert's lane, the stem's kind for a stem."""
    if planned.role in TAKE_ROLES:
        return TAKES
    if planned.role == "stem":
        return _stem(plan, planned).kind
    raise ValueError(f"{planned.key.label} is a {planned.role}, which has no gain")


def _proposal(plan: ConformPlan, measured: Measured, targets: Targets) -> ProposedGain:
    planned, levels = measured.planned, measured.levels
    group = item_group(plan, planned)
    if planned.muted:
        return ProposedGain(planned, group, "muted")
    target = targets.lufs.get(group)
    if target is None:
        if planned.role == "stem":
            return ProposedGain(planned, group, "planned", _stem(plan, planned).gain_db)
        return ProposedGain(planned, group, "kept")
    if levels is None:
        return ProposedGain(planned, group, "unmetered")
    if levels.body is None:
        return ProposedGain(planned, group, "silent")
    wanted = round(target - levels.body, 1)
    if wanted > MAX_RAISE_DB:
        LOG.warning(
            "%s needs %+.1f dB, more than the measured %+g dB: capped",
            planned.key.label,
            wanted,
            MAX_RAISE_DB,
        )
        return ProposedGain(planned, group, "capped", MAX_RAISE_DB, levels.body, wanted)
    return ProposedGain(planned, group, "target", wanted, levels.body, wanted)


def propose_gains(
    plan: ConformPlan, measured: Sequence[Measured], targets: Targets
) -> tuple[ProposedGain, ...]:
    """A gain decision for every metered sound item, in the order given."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    if not isinstance(targets, Targets):
        raise ValueError(f"targets must be Targets, got {quoted(targets)}")
    found = tuple(_proposal(plan, each, targets) for each in measured)
    LOG.info(
        "gains toward %s: %d item(s), %d from a target, %d capped",
        targets.text,
        len(found),
        sum(1 for each in found if each.decision in FROM_TARGET),
        sum(1 for each in found if each.decision == "capped"),
    )
    return found
