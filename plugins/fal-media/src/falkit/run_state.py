"""The standing approvals a run keeps in its state file: the user's words, a class, a limit."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from falkit.hook_start import run_states
from falkit.moments import ledger_time
from falkit.text import one_line, quoted

LOG = logging.getLogger(__name__)

HEAD_TRIM: Final = "head_trim"
TAIL_TRIM: Final = "tail_trim"
CLASSES: Final = (HEAD_TRIM, TAIL_TRIM)
_PREFIX: Final = "Allow: "
# The words are JSON text, so a quote or a backslash in them cannot end the field early.
_LINE: Final = re.compile(
    rf"^{_PREFIX}(?P<cls>[a-z_]+), up to (?P<max>[0-9.]+) s, (?P<words>\".*\") (?P<at>\S+)$"
)


@dataclass(frozen=True)
class Approval:
    """What the user allowed once for a class of action, in their words, and the most it covers."""

    cls: str
    max_s: float
    words: str
    at: str

    def __post_init__(self) -> None:
        if self.cls not in CLASSES:
            raise ValueError(f"class must be one of {', '.join(CLASSES)}, got {quoted(self.cls)}")
        if not isinstance(self.max_s, float) or not math.isfinite(self.max_s) or self.max_s <= 0:
            raise ValueError(
                f"max_s must be a positive number of seconds, got {quoted(self.max_s)}"
            )
        if not self.words.strip() or one_line(self.words) != self.words:
            raise ValueError(
                f"words must be the user's words on one line, got {quoted(self.words)}"
            )

    def line(self) -> str:
        return (
            f"{_PREFIX}{self.cls}, up to {self.max_s:g} s, "
            f"{json.dumps(self.words, ensure_ascii=False)} {self.at}"
        )

    def describe(self) -> str:
        return f'{self.cls} up to {self.max_s:g} s, the user said "{self.words}" ({self.at})'


def find_state(project: Path) -> Path | None:
    """The state file of the run that was written last under the project, if it has one."""
    found = run_states(project)
    return found[0] if found else None


# The state file of the run: the one named, else the newest of the folder the session works in.
StateFinder = Callable[[Path | None], Path | None]


def project_state(named: Path | None) -> Path | None:
    return named if named is not None else find_state(Path.cwd())


def read_approvals(state: Path) -> dict[str, Approval]:
    """The approvals the file holds by class; a line that does not read is left out and logged."""
    found: dict[str, Approval] = {}
    for line in state.read_text(encoding="utf-8").splitlines():
        if not line.startswith(_PREFIX):
            continue
        matched = _LINE.match(line)
        try:
            if matched is None:
                raise ValueError("not in the form of an Allow line")
            approval = Approval(
                matched["cls"],
                float(matched["max"]),
                json.loads(matched["words"]),
                matched["at"],
            )
        except ValueError as error:
            LOG.warning("%s: the line %s does not read: %s", state, quoted(line), error)
            continue
        found[approval.cls] = approval
    return found


def record_approval(state: Path, cls: str, max_s: float, words: str, now: float) -> bool:
    """Writes the approval into the state file, in place of the one of the class it had;
    returns whether it replaced one."""
    approval = Approval(cls, max_s, words, ledger_time(now))
    lines = state.read_text(encoding="utf-8").splitlines()
    replaced = any(line.startswith(f"{_PREFIX}{cls}, ") for line in lines)
    kept = [line for line in lines if not line.startswith(f"{_PREFIX}{cls}, ")]
    text = "\n".join([*kept, approval.line()]) + "\n"
    handle, name = tempfile.mkstemp(dir=state.parent, prefix=".state-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(name, state.stat().st_mode & 0o777)
        os.replace(name, state)
    except BaseException:
        os.unlink(name)
        raise
    LOG.info("%s: %s %s", state, "replaced" if replaced else "recorded", approval.describe())
    return replaced
