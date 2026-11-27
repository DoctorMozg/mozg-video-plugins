"""dvr-mix apply: sets the gains and fades a mix plan proposed on the conformed timeline, reads
each back, saves, audits the sound tracks again and leaves mix.json next to the plan."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.audio_items import (
    ExpectedItem,
    ExpectedTrack,
    Fades,
    audio_problems,
    set_fades,
    set_volume,
    volume_of,
)
from dvrkit.backup_gate import BackupGate, describe_age
from dvrkit.conform_apply import LoadedPlan
from dvrkit.conform_model import ConformPlan
from dvrkit.dialogs import dialog_watchdog, end_script
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig, load_config
from dvrkit.mix_fades import RULE, SuggestedFade
from dvrkit.mix_gains import FROM_TARGET, ProposedGain, Targets
from dvrkit.mix_record import MixEntry, MixRecord, write_record
from dvrkit.report import quoted
from dvrkit.session import ResolveSession
from dvrkit.stage import Connector
from dvrkit.stamps import utc_stamp_at
from dvrkit.track_items import PlacedItem, PlannedItem, placed_items, planned_items
from dvrkit.validate import is_number, require_positive, require_text

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

LOG = logging.getLogger(__name__)

UNEQUAL_FADES = (
    "SetFades with two different lengths, neither 0, on an audio item: they read back in one run "
    "(12 and 30 frames), but only fades with both ends alike or one end alone were rendered"
)
TASTE_FADES = f"the fade lengths are taste values: {RULE}"


class MixRefused(ResolveError):
    """The apply stopped before anything in Resolve was changed."""


class MixFailed(ResolveError):
    """A write or the save failed after Resolve had been changed; the message names the backup."""


@dataclass(frozen=True)
class MixRequest:
    """The gains and fades to set on one timeline of one project, as `dvr-mix plan` proposed."""

    loaded: LoadedPlan
    project: str
    timeline: str
    targets: Targets
    gains: tuple[ProposedGain, ...]
    fades: tuple[SuggestedFade, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.loaded, LoadedPlan) or not isinstance(self.targets, Targets):
            raise ValueError("a mix request needs a LoadedPlan and Targets")
        require_text(self.project, "project")
        require_text(self.timeline, "timeline")
        if not all(isinstance(each, ProposedGain) for each in self.gains):
            raise ValueError(f"gains must be ProposedGain values, got {quoted(self.gains)}")
        if not all(isinstance(each, SuggestedFade) for each in self.fades):
            raise ValueError(f"fades must be SuggestedFade values, got {quoted(self.fades)}")
        labels = [each.label for each in self.gains]
        repeated = sorted({label for label in labels if labels.count(label) > 1})
        if repeated:
            raise ValueError(f"an item has two gain decisions: {', '.join(repeated)}")
        stray = [each.label for each in self.fades if each.label not in labels]
        if stray:
            raise ValueError(f"fades name items without a gain decision: {', '.join(stray)}")
        if not self.fades and not any(each.decision in FROM_TARGET for each in self.gains):
            raise ValueError("nothing to apply: no gain comes from a target and no fade is asked")


@dataclass(frozen=True)
class MixSources:
    """What the apply reaches outside itself, handed in so that tests can replace each part."""

    connect: Connector
    config: Callable[[], GuardConfig]
    clock: Callable[[], float]
    on_stuck: Callable[[], None]
    watch_s: float

    def __post_init__(self) -> None:
        for name in ("connect", "config", "clock", "on_stuck"):
            if not callable(getattr(self, name)):
                raise ValueError(f"{name} must be callable, got {quoted(getattr(self, name))}")
        require_positive(self.watch_s, "watch_s")

    @classmethod
    def system(cls) -> MixSources:
        return cls(ResolveSession.connect, load_config, time.time, end_script, 1.0)


@dataclass(frozen=True)
class MixResult:
    """The record of an apply that changed Resolve, where it went, and what the audit found."""

    record: MixRecord
    path: Path | None
    problems: tuple[str, ...]

    @property
    def succeeded(self) -> bool:
        return not self.problems


def _set_gains(gains: Sequence[ProposedGain]) -> dict[str, float]:
    return {
        each.label: each.gain_db
        for each in gains
        if each.decision in FROM_TARGET and each.gain_db is not None
    }


def _uneven(fades: Fades) -> bool:
    return fades.fade_in > 0 and fades.fade_out > 0 and fades.fade_in != fades.fade_out


def _fades_read(clip: TimelineItem | None) -> tuple[float, float] | None:
    if clip is None:
        return None
    read = clip.GetFades() or {}
    fade_in, fade_out = read.get("FadeIn"), read.get("FadeOut")
    if not (is_number(fade_in) and is_number(fade_out)):
        return None
    return float(fade_in), float(fade_out)


def _expected_tracks(
    plan: ConformPlan, gains: Mapping[str, float], fades: Mapping[str, Fades]
) -> list[ExpectedTrack]:
    """Every sound item the plan places, with the gain and fades this apply set on it."""
    found: defaultdict[int, list[ExpectedItem]] = defaultdict(list)
    for item in planned_items(plan):
        if item.key.kind != "audio":
            continue
        label = item.key.label
        expected = ExpectedItem(
            item.key.start_frame, item.frames, gains.get(label), fades.get(label), item.muted
        )
        found[item.key.track].append(expected)
    return [
        ExpectedTrack(track, f"A{track}", tuple(items)) for track, items in sorted(found.items())
    ]


def _sound_placed(timeline: Timeline, plan: ConformPlan) -> dict[str, PlacedItem]:
    return {
        each.planned.key.label: each
        for each in placed_items(timeline, plan)
        if each.planned.key.kind == "audio"
    }


class MixApplier:
    """Applies one mix; every part that reaches outside is handed in through the sources."""

    def __init__(self, sources: MixSources) -> None:
        if not isinstance(sources, MixSources):
            raise ValueError(f"sources must be MixSources, got {quoted(sources)}")
        self._sources = sources

    def apply(self, request: MixRequest) -> MixResult:
        """MixRefused before Resolve is changed, MixFailed when a write fails, else the result."""
        if not isinstance(request, MixRequest):
            raise ValueError(f"request must be a MixRequest, got {quoted(request)}")
        backup = self._fresh_backup()
        session = self._sources.connect(request.project, open_if_needed=False)
        with dialog_watchdog(session.dialogs, self._sources.watch_s, self._sources.on_stuck):
            timeline, placed = self._ready(session, request)
            self._write(session, request, placed, backup)
            return self._finish(timeline, request)

    def _fresh_backup(self) -> Path:
        """The apply changes the project, so it needs a backup young enough to go back to."""
        config = self._sources.config()
        status = BackupGate(config.backup_dir, config.backup_max_age, self._sources.clock).status()
        if status.newest is None:
            raise MixRefused(
                f"no project backup in {config.backup_dir}: run dvr-backup first; "
                "nothing was changed"
            )
        if not status.fresh:
            raise MixRefused(
                f"the newest project backup is {describe_age(status.newest.age)} old, past the "
                f"limit of {describe_age(config.backup_max_age)}: run dvr-backup first; "
                "nothing was changed"
            )
        return status.newest.path

    @staticmethod
    def _ready(
        session: ResolveSession, request: MixRequest
    ) -> tuple[Timeline, dict[str, PlacedItem]]:
        """The timeline, opened, and its sound item at each place the plan names."""
        plan = request.loaded.plan
        try:
            timeline = session.require_timeline(request.timeline)
            session.activate(timeline)
            placed = _sound_placed(timeline, plan)
        except ResolveError as error:
            raise MixRefused(str(error)) from error
        missing = [each.label for each in request.gains if each.label not in placed]
        if missing:
            raise MixRefused(
                f"timeline {request.timeline!r} holds no item where the plan puts "
                f"{', '.join(missing)}: it differs from the plan, so nothing was changed"
            )
        # Only False is off: a dropped handle answers None, which proves nothing either way.
        off = [
            label
            for label, each in placed.items()
            if not each.planned.muted and each.clip.GetClipEnabled() is False
        ]
        if off:
            raise MixRefused(
                f"{', '.join(off)} read switched off where the plan plays them; switch them on "
                "or remove what sits there, then run again; nothing was changed"
            )
        LOG.info("applying the mix to %d sound item(s) of %r", len(placed), request.timeline)
        return timeline, placed

    @staticmethod
    def _write(
        session: ResolveSession,
        request: MixRequest,
        placed: Mapping[str, PlacedItem],
        backup: Path,
    ) -> None:
        changed: set[str] = set()
        try:
            for label, gain_db in _set_gains(request.gains).items():
                set_volume(placed[label].clip, gain_db, label)
                changed.add(label)
            for each in request.fades:
                set_fades(placed[each.label].clip, each.fades, each.label)
                changed.add(each.label)
            session.save()
        except ResolveError as error:
            LOG.error("the mix apply stopped after changing %d item(s): %s", len(changed), error)
            raise MixFailed(
                f"{error}; {len(changed)} item(s) had been changed and the project was not "
                f"saved: the backup {backup} holds it as it was"
            ) from error
        LOG.info("set and saved: %d item(s) changed", len(changed))

    def _finish(self, timeline: Timeline, request: MixRequest) -> MixResult:
        """Reads the items again after the save, which has dropped items before, and records."""
        plan = request.loaded.plan
        gains = _set_gains(request.gains)
        fades = {each.label: each.fades for each in request.fades}
        problems = audio_problems(
            timeline, timeline.GetStartFrame(), _expected_tracks(plan, gains, fades)
        )
        after = _sound_placed(timeline, plan)
        paths = {item.key: item.path for item in plan.media}
        entries = tuple(
            self._entry(each, paths[each.planned.media_key], gains, fades, after)
            for each in request.gains
        )
        untested = [TASTE_FADES] if fades else []
        if any(_uneven(each) for each in fades.values()):
            untested.append(UNEQUAL_FADES)
        record = MixRecord(
            utc_stamp_at(self._sources.clock()),
            request.loaded.ref,
            request.project,
            request.timeline,
            request.targets,
            entries,
            tuple(untested),
        )
        folder = Path(request.loaded.ref.path).parent
        try:
            path: Path | None = write_record(record, folder)
        except OSError as error:
            LOG.error("the mix record was not written into %s: %s", folder, error)
            problems.append(f"the mix record was not written into {folder}: {error}")
            path = None
        if problems:
            LOG.warning("the mix apply left %d problem(s)", len(problems))
        return MixResult(record, path, tuple(problems))

    @staticmethod
    def _entry(
        gain: ProposedGain,
        file: str,
        gains: Mapping[str, float],
        fades: Mapping[str, Fades],
        after: Mapping[str, PlacedItem],
    ) -> MixEntry:
        planned: PlannedItem = gain.planned
        found = after.get(gain.label)
        clip = None if found is None else found.clip
        return MixEntry(
            gain.label,
            planned.role,
            file,
            planned.key.track,
            planned.key.start_frame,
            planned.source_in,
            planned.frames,
            gain.decision,
            gain_set_db=gains.get(gain.label),
            gain_read_db=None if clip is None else volume_of(clip),
            fades_set=fades.get(gain.label),
            fades_read=_fades_read(clip),
        )
