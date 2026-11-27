"""The continuity ledger of a package: a row per shot in play order, with the flips marked."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit.ledger_flips import Flip, find_flips
from dramakit.ledger_joins import continuous_joins
from dramakit.package import Package, StagedSubject, TrackedState
from dramakit.shot_list import ListedShot, main_line

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class LedgerRow:
    """A shot as the ledger shows it: the shot it continues and the flips that end on it."""

    played: ListedShot
    continues: str | None
    flips: tuple[Flip, ...]

    def as_dict(self) -> dict[str, object]:
        shot = self.played.shot
        staging = shot.staging
        return {
            "order": shot.order,
            "shot": shot.id,
            "scene": shot.scene_id,
            "path": self.played.path,
            "transition": shot.transition.value if shot.transition else None,
            "continues": self.continues,
            "camera_side": staging.camera_side.value if staging else None,
            "subjects": [_subject_dict(each) for each in staging.subjects] if staging else None,
            "tracked": [_tracked_dict(each) for each in shot.tracked],
            "start_state": shot.start_state,
            "end_state": shot.end_state,
            "flips": [_flip_dict(each) for each in self.flips],
        }


@dataclass(frozen=True)
class Ledger:
    """The rows of a package in the order the shots play."""

    package_id: str
    rows: tuple[LedgerRow, ...]

    @property
    def flips(self) -> list[Flip]:
        return [flip for row in self.rows for flip in row.flips]

    @property
    def staged(self) -> int:
        return sum(1 for row in self.rows if row.played.shot.staging is not None)

    def as_dict(self, source: str) -> dict[str, object]:
        flips = self.flips
        return {
            "source": source,
            "package_id": self.package_id,
            "shots": [row.as_dict() for row in self.rows],
            "summary": {
                "shots": len(self.rows),
                "staged": self.staged,
                "flips": len(flips),
                "unexplained": sum(1 for flip in flips if flip.reason is None),
            },
        }


def build_ledger(package: Package) -> Ledger:
    """One row per main-line shot in play order; a flip is marked on the shot that makes it."""
    played = main_line(package)
    continues = {join.later.position: join.earlier.shot.id for join in continuous_joins(played)}
    flips = find_flips(package)
    rows = tuple(
        LedgerRow(
            each,
            continues.get(each.position),
            tuple(flip for flip in flips if flip.later.position == each.position),
        )
        for each in played
    )
    LOG.info("%s: ledger of %d shots, %d flips", package.package_id, len(rows), len(flips))
    return Ledger(package.package_id, rows)


def _subject_dict(subject: StagedSubject) -> dict[str, str]:
    return {"id": subject.id, "screen": subject.screen.value, "facing": subject.facing.value}


def _tracked_dict(tracked: TrackedState) -> dict[str, object]:
    return {"id": tracked.id, "state": tracked.state, "level": tracked.level}


def _flip_dict(flip: Flip) -> dict[str, object]:
    return {
        "kind": flip.kind.value,
        "after": flip.earlier.shot.id,
        "path": flip.path,
        "what": flip.what,
        "reason": flip.reason,
        "explained": flip.reason is not None,
    }
