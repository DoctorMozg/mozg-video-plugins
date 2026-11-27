"""mix.json, the record of what `dvr-mix apply` set on a timeline: version 1, strict JSON, and
never written over an earlier record, so each apply leaves its own file next to the plan."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from dvrkit.audio_items import Fades
from dvrkit.cli_io import json_text, write_new_text
from dvrkit.conform_report import PlanRef
from dvrkit.film_folder import free_stem
from dvrkit.mix_gains import DECISIONS, TAKE_ROLES, Decision, Targets
from dvrkit.report import quoted
from dvrkit.validate import is_number, require_text, require_whole

LOG = logging.getLogger(__name__)

MIX_VERSION = 1
MIX_STEM = "mix"
MIX_SUFFIX = ".json"
ROLES = (*TAKE_ROLES, "stem")


def _optional_number(value: object, name: str) -> None:
    if value is not None and not is_number(value):
        raise ValueError(f"{name} must be a finite number or None, got {quoted(value)}")


@dataclass(frozen=True)
class MixEntry:
    """One sound item as apply left it: where the plan puts it, the gain and fades set (None when
    left as they were) and what the item read back afterwards."""

    label: str
    role: str
    file: str
    track: int
    start_frame: int
    source_in: int
    frames: int
    decision: Decision
    gain_set_db: float | None = None
    gain_read_db: float | None = None
    fades_set: Fades | None = None
    fades_read: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        require_text(self.label, "the item label")
        if self.role not in ROLES:
            raise ValueError(f"{self.label}: role must be one of {', '.join(ROLES)}")
        require_text(self.file, f"{self.label}: file")
        require_whole(self.track, f"{self.label}: track", least=1)
        require_whole(self.start_frame, f"{self.label}: start_frame")
        require_whole(self.source_in, f"{self.label}: source_in")
        require_whole(self.frames, f"{self.label}: frames", least=1)
        if self.decision not in DECISIONS:
            raise ValueError(f"{self.label}: no gain decision {quoted(self.decision)}")
        _optional_number(self.gain_set_db, f"{self.label}: gain_set_db")
        _optional_number(self.gain_read_db, f"{self.label}: gain_read_db")
        if self.fades_set is not None and not isinstance(self.fades_set, Fades):
            raise ValueError(f"{self.label}: fades_set must be Fades or None")
        read = self.fades_read
        if read is not None and (len(read) != 2 or not all(is_number(each) for each in read)):
            raise ValueError(f"{self.label}: fades_read must be two numbers or None, got {read!r}")

    def as_dict(self) -> dict[str, object]:
        fades_set = self.fades_set
        return {
            "role": self.role,
            "file": self.file,
            "track": self.track,
            "start_frame": self.start_frame,
            "source_in": self.source_in,
            "source_out": self.source_in + self.frames,
            "gain": {
                "decision": self.decision,
                "set_db": self.gain_set_db,
                "read_db": self.gain_read_db,
            },
            "fades": {
                "set": None if fades_set is None else _fade_pair(*_ends(fades_set)),
                "read": None if self.fades_read is None else _fade_pair(*self.fades_read),
            },
        }


def _ends(fades: Fades) -> tuple[int, int]:
    return fades.fade_in, fades.fade_out


def _fade_pair(fade_in: float, fade_out: float) -> dict[str, float]:
    return {"in": fade_in, "out": fade_out}


@dataclass(frozen=True)
class MixRecord:
    """What one apply did: the plan it read, where, toward which targets, and every sound item."""

    written_at: str
    plan: PlanRef
    project: str
    timeline: str
    targets: Targets
    items: tuple[MixEntry, ...]
    untested: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_text(self.written_at, "written_at")
        if not isinstance(self.plan, PlanRef) or not isinstance(self.targets, Targets):
            raise ValueError("a mix record needs a PlanRef and Targets")
        require_text(self.project, "project")
        require_text(self.timeline, "timeline")
        if not all(isinstance(each, MixEntry) for each in self.items):
            raise ValueError(f"items must be MixEntry values, got {quoted(self.items)}")
        labels = [each.label for each in self.items]
        repeated = sorted({label for label in labels if labels.count(label) > 1})
        if repeated:
            raise ValueError(f"an item is recorded twice: {', '.join(repeated)}")
        for note in self.untested:
            require_text(note, "an untested note")

    def as_dict(self) -> dict[str, object]:
        return {
            "version": MIX_VERSION,
            "written_at": self.written_at,
            "plan": {"path": self.plan.path, "sha256": self.plan.sha256},
            "project": self.project,
            "timeline": self.timeline,
            "targets": dict(self.targets.lufs),
            "items": {each.label: each.as_dict() for each in self.items},
            "untested": list(self.untested),
        }

    def to_json(self) -> str:
        return json_text(self.as_dict())


def record_path(folder: Path) -> Path:
    """mix.json in `folder`, else mix_v2.json and on: the first name nothing holds yet."""
    if not isinstance(folder, Path):
        raise ValueError(f"folder must be a Path, got {quoted(folder)}")
    return folder / f"{free_stem(folder, MIX_STEM, (MIX_SUFFIX,))}{MIX_SUFFIX}"


def write_record(record: MixRecord, folder: Path) -> Path:
    """Writes the record under a free name in `folder` and gives its path; a file that appears
    at that name meanwhile stops the write rather than being replaced."""
    if not isinstance(record, MixRecord):
        raise ValueError(f"record must be a MixRecord, got {quoted(record)}")
    if not isinstance(folder, Path) or not folder.is_dir():
        raise ValueError(f"the record goes into an existing folder, got {quoted(folder)}")
    path = record_path(folder)
    write_new_text(path, record.to_json())
    LOG.info("wrote the mix record %s: %d item(s)", path, len(record.items))
    return path
