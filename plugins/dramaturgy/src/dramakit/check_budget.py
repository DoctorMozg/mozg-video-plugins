"""The budget checks: how the runtime, the beats, the scenes and the shots add up."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.budget_beats import beats_cover_runtime, beats_covered
from dramakit.budget_family import beats_per_minute, location_changes, runtime_range
from dramakit.budget_placement import catalyst_position, exposition_deadline, hook_deadline
from dramakit.budget_scenes import scene_max, scene_sum
from dramakit.budget_script import script_length
from dramakit.budget_shots import arc_floor, causal_beats, window
from dramakit.budget_song_edges import song_section_edges
from dramakit.budget_voice import lipsync_cap
from dramakit.budget_voice_floor import lipsync_floor
from dramakit.subject import Evaluator

# Maps a check name such as `budget.window` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "budget.arc_floor": arc_floor,
        "budget.beats_cover_runtime": beats_cover_runtime,
        "budget.beats_covered": beats_covered,
        "budget.beats_per_minute": beats_per_minute,
        "budget.catalyst_position": catalyst_position,
        "budget.causal_beats": causal_beats,
        "budget.exposition_deadline": exposition_deadline,
        "budget.hook_deadline": hook_deadline,
        "budget.lipsync_cap": lipsync_cap,
        "budget.lipsync_floor": lipsync_floor,
        "budget.location_changes": location_changes,
        "budget.runtime_range": runtime_range,
        "budget.scene_max": scene_max,
        "budget.scene_sum": scene_sum,
        "budget.script_length": script_length,
        "budget.song_section_edges": song_section_edges,
        "budget.window": window,
    }
)
