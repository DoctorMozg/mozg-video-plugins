"""Editing the requests of a plan document: finding one, and pointing takers at another output."""

from __future__ import annotations

from collections.abc import Mapping

from falkit.ledger_cli_write import Refusal
from falkit.media_forms import FRAME_PREFIX, PART_PREFIX, TAIL_PREFIX
from falkit.plan_input import REF_PREFIX, split_ref
from falkit.text import quoted

Json = dict[str, object]
# A tail, a part or a frame names its source before the seconds, and an id never holds a colon.
_WINDOWED = (TAIL_PREFIX, PART_PREFIX, FRAME_PREFIX)


def retarget(text: str, old: str, new: str) -> str:
    """The string with the request `old` replaced by `new`, whichever form takes its output."""
    if text == f"{REF_PREFIX}{old}":
        return f"{REF_PREFIX}{new}"
    numbered = f"{REF_PREFIX}{old}#"
    if text.startswith(numbered) and split_ref(text.removeprefix(REF_PREFIX))[0] == old:
        return f"{REF_PREFIX}{new}#{text.removeprefix(numbered)}"
    for prefix in _WINDOWED:
        head = f"{prefix}{old}:"
        if text.startswith(head):
            return f"{prefix}{new}:{text.removeprefix(head)}"
    return text


def swap_target(value: object, old: str, new: str) -> object:
    """The value with every string that takes `old` retargeted at `new`, at any depth."""
    if isinstance(value, str):
        return retarget(value, old, new)
    if isinstance(value, list):
        return [swap_target(each, old, new) for each in value]
    if isinstance(value, dict):
        return {key: swap_target(each, old, new) for key, each in value.items()}
    return value


def json_object(value: object) -> Json:
    return value if isinstance(value, dict) else {}


def repoint(holder: Json, old: str, new: str) -> None:
    """Points a request that took the old output at the new one, in its input and its waits."""
    holder["input"] = json_object(swap_target(holder.get("input"), old, new))
    listed = holder.get("depends_on")
    before = [name for name in listed if isinstance(name, str)] if isinstance(listed, list) else []
    # The new output takes the place of the old one in the list, or the end of it.
    waits = [new if name == old else name for name in before]
    holder["depends_on"] = list(dict.fromkeys([*waits, new]))


def requests_of(document: Mapping[str, object]) -> list[Json]:
    """The list of requests in the plan document, to be edited in place."""
    found = document.get("requests")
    if not isinstance(found, list) or not all(isinstance(each, dict) for each in found):
        raise Refusal("the plan document has no list of requests to edit")
    return found


def position_of(requests: list[Json], step_id: str) -> int:
    for index, each in enumerate(requests):
        if each.get("id") == step_id:
            return index
    raise Refusal(f"the plan file has no request {quoted(step_id)}; it changed since it was read")
