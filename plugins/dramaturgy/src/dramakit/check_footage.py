"""The footage checks: what the clip inventory and the cut points of a footage shot must keep."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.footage_probed import inventory_probed
from dramakit.footage_ranges import ranges_inside_clips
from dramakit.subject import Evaluator

# Maps a check name such as `footage.ranges_inside_clips` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "footage.inventory_probed": inventory_probed,
        "footage.ranges_inside_clips": ranges_inside_clips,
    }
)
