"""The run contract: which questions the user handed over once, kept beside the package."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

AUTONOMY_NAME: Final = "autonomy.json"
FORMAT: Final = 1
_FIELDS: Final = ("format", "gates", "takes", "findings", "words", "set_on")


class GateMode(StrEnum):
    EVERY = "every"
    BRIEF_AND_FINAL = "brief-and-final"
    FINAL_ONLY = "final-only"


class TakeMode(StrEnum):
    EVERY = "every"
    FLAGGED = "flagged"


class FindingMode(StrEnum):
    ASK = "ask"
    AUTO_FIX = "auto-fix"


@dataclass(frozen=True)
class Autonomy:
    """The user's answers, with their words as given; no file means every question is asked."""

    gates: GateMode
    takes: TakeMode
    findings: FindingMode
    words: str
    set_on: str

    def __post_init__(self) -> None:
        if not isinstance(self.words, str) or not self.words.strip():
            raise ValueError("the user's words must be a non-empty text")
        if not isinstance(self.set_on, str) or not self.set_on.strip():
            raise ValueError("set_on must be a non-empty text, the day the user answered")

    def text(self) -> str:
        return (
            f"gates {self.gates.value}, takes {self.takes.value}, findings {self.findings.value}; "
            f"set {self.set_on}, in the user's words: {self.words}"
        )


ASK_EVERYTHING: Final = "no run contract: every gate, every take and every finding is asked"


def autonomy_path(package: Path) -> Path:
    return package.parent / AUTONOMY_NAME


def read_autonomy(package: Path) -> Autonomy | None:
    """The contract beside `package`; None when there is none, a refusal when it is broken."""
    path = autonomy_path(package)
    if not path.exists():
        return None
    try:
        data = read_json_file(path, "the run contract")
        if not isinstance(data, dict) or set(data) != set(_FIELDS):
            raise ValueError(f"it must hold exactly {', '.join(_FIELDS)}")
        if data["format"] != FORMAT:
            raise ValueError(f"format {data['format']!r} is not {FORMAT}")
        return Autonomy(
            GateMode(data["gates"]),
            TakeMode(data["takes"]),
            FindingMode(data["findings"]),
            data["words"],
            data["set_on"],
        )
    except (OSError, StrictJsonError, ValueError) as error:
        raise DramaError(f"{path}: the run contract cannot be read: {error}") from error


def write_autonomy(package: Path, autonomy: Autonomy) -> Path:
    path = autonomy_path(package)
    document = {
        "format": FORMAT,
        "gates": autonomy.gates.value,
        "takes": autonomy.takes.value,
        "findings": autonomy.findings.value,
        "words": autonomy.words,
        "set_on": autonomy.set_on,
    }
    write_text_atomically(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    LOG.info("run contract written to %s: %s", path, autonomy.text())
    return path
