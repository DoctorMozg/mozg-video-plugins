"""What the exports share: the problems met while a package is mapped, and the document made."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TypeVar

from dramakit.contract_schema import pinned_version
from dramakit.profile_values import VideoPart
from dramakit.subject import Unavailable
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

JsonObject = dict[str, object]

P = TypeVar("P")

# A problem with the package as a whole has no path of its own.
WHOLE_PACKAGE = "$"


class ExportKind(StrEnum):
    """The two documents a package turns into; the value is the name of the contract they fit."""

    GENERATION_PLAN = "generation-plan"
    ASSEMBLY_MANIFEST = "assembly-manifest"

    @property
    def label(self) -> str:
        """The name for people: `generation plan`."""
        return self.value.replace("-", " ")


def plan_id(package_id: str) -> str:
    """The id of the plan of a package, which the manifest of the same package points back to."""
    return f"{require_text(package_id, 'the package id')}-plan"


def manifest_id(package_id: str) -> str:
    return f"{require_text(package_id, 'the package id')}-skeleton"


def contract_version(contract: ExportKind) -> str:
    """The version a bundled contract pins, which is the one a writer writes."""
    return pinned_version(contract.value)


@dataclass(frozen=True)
class ExportProblem:
    """Why the package cannot be exported, at the place in the package that has to change."""

    path: str
    message: str

    def __post_init__(self) -> None:
        require_text(self.path, "the path of a problem")
        require_text(self.message, "the message of a problem")

    @property
    def line(self) -> str:
        return f"{self.path}: {self.message}"

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message}


@dataclass(frozen=True)
class ExportNote:
    """Something the export worked out for itself where the package gave no answer."""

    path: str
    text: str

    def __post_init__(self) -> None:
        require_text(self.path, "the path of a note")
        require_text(self.text, "the text of a note")

    @property
    def line(self) -> str:
        return f"{self.path}: {self.text}"

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "text": self.text}


@dataclass(frozen=True)
class LeftOut:
    """A part of the package that the export does not carry, and the reason."""

    path: str
    reason: str

    def __post_init__(self) -> None:
        require_text(self.path, "the path of a left-out part")
        require_text(self.reason, "the reason a part is left out")

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "reason": self.reason}


@dataclass(frozen=True)
class Entry:
    """An entry of a manifest section, and the part of the package it was made from."""

    origin: str
    data: JsonObject


class Tally:
    """The problems and the left-out parts met while one document is mapped."""

    def __init__(self) -> None:
        self._problems: list[ExportProblem] = []
        self._left_out: list[LeftOut] = []
        self._notes: list[ExportNote] = []
        self._part_chars: dict[str, Mapping[VideoPart, int]] = {}

    def problem(self, path: str, message: str) -> None:
        """Records a problem; the same problem at the same place is told once."""
        found = ExportProblem(path, message)
        if found in self._problems:
            return
        LOG.debug("export problem at %s: %s", path, message)
        self._problems.append(found)

    def note(self, path: str, text: str) -> None:
        """Records what the export worked out for itself; the same note is told once."""
        found = ExportNote(path, text)
        if found not in self._notes:
            self._notes.append(found)

    def measured(self, shot_id: str, chars: Mapping[VideoPart, int]) -> None:
        """Records the characters each part of a shot's prompt said, for the check of its budget."""
        self._part_chars[shot_id] = chars

    def leave_out(self, path: str, reason: str) -> None:
        LOG.debug("export leaves out %s: %s", path, reason)
        self._left_out.append(LeftOut(path, reason))

    @property
    def problem_count(self) -> int:
        return len(self._problems)

    @property
    def problems(self) -> tuple[ExportProblem, ...]:
        return tuple(self._problems)

    @property
    def left_out(self) -> tuple[LeftOut, ...]:
        return tuple(self._left_out)

    @property
    def notes(self) -> tuple[ExportNote, ...]:
        return tuple(self._notes)

    @property
    def part_chars(self) -> Mapping[str, Mapping[VideoPart, int]]:
        return dict(self._part_chars)


def needed(tally: Tally, path: str, find: Callable[[], P], why: str) -> P | None:
    """What a lookup finds, or None with a problem at `path` that says what cannot be made."""
    try:
        return find()
    except Unavailable as error:
        tally.problem(path, f"{error}, so {why}")
        return None


class IdBook:
    """The ids of one section of a document; two parts of the package may not take the same one."""

    def __init__(self, section: str, tally: Tally) -> None:
        self._section = require_text(section, "the section of an id book")
        self._tally = tally
        self._owners: dict[str, str] = {}

    def claim(self, name: str, path: str) -> bool:
        """True when `path` owns the id; else the clash is a problem at `path`."""
        owner = self._owners.setdefault(name, path)
        if owner == path:
            return True
        self._tally.problem(
            path,
            f"the id {name} is also the id of {owner}, and each {self._section} takes its own",
        )
        return False


@dataclass(frozen=True)
class Export:
    """A document made from a package, with what stood in the way and what was left out."""

    kind: ExportKind
    document: JsonObject
    problems: tuple[ExportProblem, ...]
    left_out: tuple[LeftOut, ...]
    counts: Mapping[str, int]
    notes: tuple[ExportNote, ...] = ()
    # By shot id, the words each part of the prompt of a take on references said.
    part_chars: Mapping[str, Mapping[VideoPart, int]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def is_empty(self) -> bool:
        """True when nothing was mapped, such as a plan of a package that generates nothing."""
        return not any(self.counts.values())
