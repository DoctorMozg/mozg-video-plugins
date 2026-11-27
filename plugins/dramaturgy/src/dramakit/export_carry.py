"""The requests an export repeats from the export before it: their takes and judged verdicts stay
with them, since a plan step is matched to a call by its endpoint and input."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from dramakit.export_model import JsonObject

LOG = logging.getLogger(__name__)

_NUMBER = re.compile(r"\d+")


@dataclass(frozen=True)
class Carried:
    """The requests of a new plan that the plan of `earlier` holds unchanged."""

    earlier: Path
    requests: tuple[str, ...]


def carried_over(plan: Path, document: JsonObject) -> Carried | None:
    """The requests of the plan about to be written at `plan` that are the same as in the plan of
    the same name in the sibling folder just before its own (r1 before r2); None where there is
    no such plan, or no request is the same."""
    earlier = _earlier_plan(plan)
    if earlier is None:
        return None
    try:
        before = _inputs_of(json.loads(earlier.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        LOG.warning(
            "the plan %s cannot be read, so no request is told as carried over: %s", earlier, error
        )
        return None
    same = tuple(name for name, held in _inputs_of(document).items() if before.get(name) == held)
    return Carried(earlier, same) if same else None


def _earlier_plan(plan: Path) -> Path | None:
    own = plan.resolve().parent
    siblings = [
        folder
        for folder in own.parent.iterdir()
        if folder.is_dir() and folder != own and (folder / plan.name).is_file()
    ]
    before = [folder for folder in siblings if _order(folder.name) < _order(own.name)]
    return max(before, key=lambda folder: _order(folder.name)) / plan.name if before else None


def _order(name: str) -> tuple[int, ...]:
    """The numbers of a folder name, so r2 comes before r10."""
    return tuple(int(each) for each in _NUMBER.findall(name))


def _inputs_of(document: object) -> dict[str, tuple[str, str]]:
    requests = document.get("requests", []) if isinstance(document, dict) else []
    return {
        str(each["id"]): (str(each.get("endpoint")), json.dumps(each.get("input"), sort_keys=True))
        for each in requests
        if isinstance(each, dict) and "id" in each
    }
