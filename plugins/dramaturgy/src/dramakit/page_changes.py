"""What changed since a gate was approved: the shots as the page showed them at the approval,
kept in review/approved/<gate>.json, against the shots now."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError
from dramakit.review_page_io import ReviewFolder, require_gate_id
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

APPROVED = "approved"
# What the person sees of a shot apart from its findings and its sketch, which change without it.
_UNSEEN = frozenset({"findings", "sketch", "change", "order"})

Card = Mapping[str, object]


@dataclass(frozen=True)
class Approval:
    gate: str
    approved_at: str
    shots: Mapping[str, object]


@dataclass(frozen=True)
class Changes:
    against: Approval
    new: list[str]
    changed: list[str]
    removed: list[str]

    def as_dict(self) -> dict[str, object]:
        return {
            "against": self.against.gate,
            "approved_at": self.against.approved_at,
            "new": self.new,
            "changed": self.changed,
            "removed": self.removed,
        }

    def mark_of(self, shot_id: str) -> str | None:
        if shot_id in self.new:
            return "new"
        return "changed" if shot_id in self.changed else None


class Approvals:
    """The approved versions of one film's shots, one file per gate."""

    def __init__(self, folder: ReviewFolder) -> None:
        self._where = folder.root / APPROVED

    def record(self, gate: str, approved_at: str, cards: Sequence[Card]) -> Path:
        """Keeps the shots as approved at `gate`; approving the gate again replaces the record."""
        target = self._where / f"{require_gate_id(gate)}.json"
        document = {
            "gate": gate,
            "approved_at": approved_at,
            "shots": {str(card["id"]): _seen(card) for card in cards},
        }
        self._where.mkdir(parents=True, exist_ok=True)
        write_text_atomically(target, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
        LOG.info("recorded the approval of %s: %d shots in %s", gate, len(cards), target)
        return target

    def latest(self) -> Approval | None:
        """The newest approval on record by its time, or None before the first."""
        found = [self._read(file) for file in sorted(self._where.glob("*.json"))]
        return max(found, key=lambda approval: _moment(approval.approved_at), default=None)

    def _read(self, file: Path) -> Approval:
        content = read_json_file(file, "the approval record")
        gate = content.get("gate") if isinstance(content, dict) else None
        at = content.get("approved_at") if isinstance(content, dict) else None
        shots = content.get("shots") if isinstance(content, dict) else None
        if not isinstance(gate, str) or not isinstance(at, str) or not isinstance(shots, dict):
            raise DramaError(
                f"{file} is no approval record: it must hold gate, approved_at and shots"
            )
        _moment(at, file)
        return Approval(gate, at, shots)


def changes_since(approval: Approval, cards: Sequence[Card]) -> Changes:
    now = {str(card["id"]): _seen(card) for card in cards}
    return Changes(
        against=approval,
        new=[shot for shot in now if shot not in approval.shots],
        changed=[
            shot
            for shot, seen in now.items()
            if shot in approval.shots and approval.shots[shot] != seen
        ],
        removed=[shot for shot in approval.shots if shot not in now],
    )


def _seen(card: Card) -> dict[str, object]:
    # A round trip through JSON, so a card compares equal to its record read back from disk.
    kept = {name: value for name, value in card.items() if name not in _UNSEEN}
    seen: dict[str, object] = json.loads(json.dumps(kept))
    return seen


def _moment(at: str, file: Path | None = None) -> datetime:
    try:
        moment = datetime.fromisoformat(at)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        where = "" if file is None else f"{file}: "
        raise DramaError(f"{where}approved_at {at!r} is no time with a time zone")
    return moment
