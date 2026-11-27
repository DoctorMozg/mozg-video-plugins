"""A series makes each library item once: a request that remakes one is stopped before payment."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from pathlib import Path

from falkit.plan_model import Plan
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# The library lists whose items a request of that kind could make.
_LISTS = {"music": "music", "sound": "sounds"}


def library_problems(plan: Plan) -> tuple[str, ...]:
    """Each request that makes a music or sound item the series library already holds, or makes
    one item twice; a plan outside a series, or a series with no bible file yet, has none."""
    if plan.series is None or plan.folder is None:
        return ()
    bible = Path(os.path.normpath(plan.folder / plan.series.bible))
    if not bible.is_file():
        return ()
    try:
        held = _held(bible)
    except (StrictJsonError, ValueError) as error:
        return (
            f"the series bible {bible} cannot be read ({error}), so the plan cannot be held "
            "against the series library",
        )
    problems: list[str] = []
    made: dict[tuple[str, str], str] = {}
    for step in plan.steps:
        item = step.links.asset_id
        if item is None or step.kind not in _LISTS:
            continue
        key = (step.kind, item)
        if key in held:
            problems.append(
                f"{step.id}: links.asset_id {item} names {held[key]} of the series library, which "
                "is made once and used by every episode by its id; use it, do not make it again"
            )
        elif key in made:
            problems.append(
                f"{step.id}: links.asset_id {item} is also the asset of the request {made[key]}; "
                "one library item is made once"
            )
        else:
            made[key] = step.id
    if problems:
        LOG.warning("plan %s remakes %d library item(s)", plan.plan_id, len(problems))
    return tuple(problems)


def _held(bible: Path) -> dict[tuple[str, str], str]:
    document = read_json_file(bible, "the series bible")
    library = document.get("library") if isinstance(document, Mapping) else None
    if library is None:
        return {}
    if not isinstance(library, Mapping):
        raise ValueError(f"library must be an object, got {quoted(library)}")
    held: dict[tuple[str, str], str] = {}
    for kind, name in _LISTS.items():
        items = library.get(name, [])
        if not isinstance(items, list):
            raise ValueError(f"library/{name} must be an array, got {quoted(items)}")
        for index, item in enumerate(items):
            if not isinstance(item, Mapping) or not isinstance(item.get("id"), str):
                raise ValueError(f"library/{name}[{index}] must be an object with an id")
            held[(kind, item["id"])] = _label(kind, item)
    return held


def _label(kind: str, item: Mapping[str, object]) -> str:
    """The item as a person names it: its role (music) or kind (sound), and its id."""
    role = item.get("role" if kind == "music" else "kind")
    return f"the {role if isinstance(role, str) else kind} {item['id']}"
