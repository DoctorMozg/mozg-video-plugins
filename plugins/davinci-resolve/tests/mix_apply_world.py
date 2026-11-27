"""A fake Resolve holding a timeline laid out as a correct conform leaves it, a backup folder, and
a mix applier wired to both."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from conform_apply_docs import FULL, PlanSpec, World, lay_out
from conform_docs import NOW
from dvrkit.conform_apply import load_plan
from dvrkit.guard_config import GuardConfig
from dvrkit.mix_apply import MixApplier, MixRequest, MixResult, MixSources
from dvrkit.mix_fades import suggest_fades
from dvrkit.mix_gains import ProposedGain, Targets, propose_gains
from dvrkit.mix_levels import ItemLevels
from dvrkit.track_items import PlannedItem, planned_items
from resolve_fakes import DRP, FakeItem, FakeTimeline

TIMELINE = "harbour r1 conform"
MAX_AGE_S = 1800.0
# Every item sounds at this level unless a test names another, so a -23 target gives +3 dB.
BODY = -26.0


@dataclass(frozen=True)
class Heard:
    """A metered item as `propose_gains` reads it: steady, so its body is its level."""

    planned: PlannedItem
    levels: ItemLevels | None


def heard(planned: PlannedItem, body: float | None) -> Heard:
    if body is None:
        return Heard(planned, ItemLevels(1.0))
    return Heard(planned, ItemLevels(1.0, integrated=body, median_momentary=body))


class MixWorld:
    """The plan written to a folder, its timeline laid out in a fake Resolve, a fresh backup."""

    def __init__(self, folder: Path, spec: PlanSpec = FULL) -> None:
        self.base = World(folder)
        self.files = self.base.plan(spec)
        self.loaded = load_plan(self.files.path)
        self.timeline: FakeTimeline = self.base.project.pool.CreateEmptyTimeline(TIMELINE)
        lay_out(self.timeline, self.files.plan)
        # Another timeline is open, so the apply has to open the one it was named.
        self.base.project.pool.CreateEmptyTimeline("harbour r0 conform")
        self.backups = folder / "ResolveBackups"
        self.backups.mkdir()
        self.backup = self.add_backup("harbour_20261104.drp", age_s=60.0)

    @property
    def folder(self) -> Path:
        return self.base.folder

    def add_backup(self, name: str, age_s: float) -> Path:
        path = self.backups / name
        path.write_bytes(DRP)
        os.utime(path, (NOW - age_s, NOW - age_s))
        return path

    @property
    def sources(self) -> MixSources:
        config = GuardConfig(backup_dir=self.backups, backup_max_age=MAX_AGE_S)
        base = self.base
        return MixSources(base.connect, lambda: config, lambda: NOW, base.stuck.set, 0.005)

    def gains(
        self, targets: Targets, bodies: Mapping[str, float | None] | None = None
    ) -> tuple[ProposedGain, ...]:
        """What `dvr-mix plan` proposes when each item sounds at BODY or at its own level."""
        plan = self.files.plan
        levels = bodies or {}
        found = [
            heard(item, levels.get(item.key.label, BODY))
            for item in planned_items(plan)
            if item.key.kind == "audio"
        ]
        return propose_gains(plan, found, targets)

    def request(
        self,
        targets: Mapping[str, float] | None = None,
        *,
        fades: bool = False,
        project: str | None = None,
        timeline: str = TIMELINE,
        bodies: Mapping[str, float | None] | None = None,
    ) -> MixRequest:
        wanted = Targets({"takes": -23.0} if targets is None else dict(targets))
        return MixRequest(
            self.loaded,
            project or self.base.project.name,
            timeline,
            wanted,
            self.gains(wanted, bodies),
            suggest_fades(self.files.plan) if fades else (),
        )

    def apply(self, request: MixRequest | None = None) -> MixResult:
        return MixApplier(self.sources).apply(request or self.request())

    def sound(self, track: int, index: int = 0) -> FakeItem:
        return self.timeline.GetItemListInTrack("audio", track)[index]

    def set_calls(self) -> list[str]:
        """The calls that change Resolve, in the order they were made."""
        changes = ("SetProperties", "SetFades", "SaveProject", "SetClipEnabled")
        return [name for name in self.base.log.names if name in changes]
