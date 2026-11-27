"""The plan checks: the shape of the shot plan, the setups and payoffs and the sound."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.plan_beats import dialogue_only_turns, sound_carried_beat
from dramakit.plan_brand_early import brand_early
from dramakit.plan_budget import prompt_budget
from dramakit.plan_counts import shot_count_band, uniform_lengths
from dramakit.plan_coverage import scene_coverage, size_steps
from dramakit.plan_cues import cue_files_named, cues_carried
from dramakit.plan_end_card import end_card_hold
from dramakit.plan_holds import hold_bands
from dramakit.plan_inserts import insert_anchors, insert_floor
from dramakit.plan_key_shots import key_shots
from dramakit.plan_library import library_cues, library_footage, library_theme
from dramakit.plan_locations import beat_scene_places
from dramakit.plan_music_story import interlude_story, story_share
from dramakit.plan_packshot import packshot
from dramakit.plan_part_faces import part_faces
from dramakit.plan_poster import poster_frame
from dramakit.plan_ranges import ranges_in_shot
from dramakit.plan_reaction import reaction_window
from dramakit.plan_runs import close_up_runs, same_length_run, same_size_runs
from dramakit.plan_slideshow import slideshow_score
from dramakit.plan_sound_fields import beds_placed, event_seconds
from dramakit.plan_story import motif_appearances, setup_payoff
from dramakit.plan_super_hold import super_hold
from dramakit.plan_tight_place import tight_set
from dramakit.plan_uncut import uncut_stretch
from dramakit.plan_versions import version_cut, version_length
from dramakit.plan_vocal_activity import vocal_windows
from dramakit.subject import Evaluator

# Maps a check name such as `plan.same_size_runs` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "plan.beat_scene_places": beat_scene_places,
        "plan.beds_placed": beds_placed,
        "plan.close_up_runs": close_up_runs,
        "plan.cue_files_named": cue_files_named,
        "plan.cues_carried": cues_carried,
        "plan.end_card_hold": end_card_hold,
        "plan.brand_early": brand_early,
        "plan.packshot": packshot,
        "plan.poster_frame": poster_frame,
        "plan.super_hold": super_hold,
        "plan.part_faces": part_faces,
        "plan.tight_set": tight_set,
        "plan.version_cut": version_cut,
        "plan.version_length": version_length,
        "plan.dialogue_only_turns": dialogue_only_turns,
        "plan.event_seconds": event_seconds,
        "plan.hold_bands": hold_bands,
        "plan.insert_anchors": insert_anchors,
        "plan.insert_floor": insert_floor,
        "plan.interlude_story": interlude_story,
        "plan.key_shots": key_shots,
        "plan.library_cues": library_cues,
        "plan.library_footage": library_footage,
        "plan.library_theme": library_theme,
        "plan.motif_appearances": motif_appearances,
        "plan.prompt_budget": prompt_budget,
        "plan.ranges_in_shot": ranges_in_shot,
        "plan.reaction_window": reaction_window,
        "plan.same_length_run": same_length_run,
        "plan.same_size_runs": same_size_runs,
        "plan.scene_coverage": scene_coverage,
        "plan.setup_payoff": setup_payoff,
        "plan.shot_count_band": shot_count_band,
        "plan.size_steps": size_steps,
        "plan.slideshow_score": slideshow_score,
        "plan.sound_carried_beat": sound_carried_beat,
        "plan.story_share": story_share,
        "plan.uncut_stretch": uncut_stretch,
        "plan.uniform_lengths": uniform_lengths,
        "plan.vocal_windows": vocal_windows,
    }
)
