"""The vocabulary checks: the words, names and fields that characters, beats and camera use."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.subject import Evaluator
from dramakit.vocab_action_chain import action_chain
from dramakit.vocab_acts import beat_acts
from dramakit.vocab_beats import beat_carried_by, beat_function, beat_state_change
from dramakit.vocab_camera import camera_fields
from dramakit.vocab_cast import (
    anchor_words,
    anchors_complete,
    characters_exist,
    names_identical,
    prop_independence_reason,
    silhouette_hook_filled,
)
from dramakit.vocab_dance import dance_routine
from dramakit.vocab_face_source import (
    face_source_distance,
    face_source_framing,
    face_source_mouth,
    face_source_turn,
)
from dramakit.vocab_figures import figures_apart
from dramakit.vocab_fixed_elements import fixed_in_a_wall
from dramakit.vocab_generable import generability
from dramakit.vocab_insert_strike import insert_strike
from dramakit.vocab_likeness import likeness_risk
from dramakit.vocab_limits import audio_support, characters_in_frame
from dramakit.vocab_look_change import look_change
from dramakit.vocab_motion import bare_direction, face_reference_movement, intensifiers
from dramakit.vocab_named_absence import named_absence
from dramakit.vocab_names import default_names
from dramakit.vocab_performance import performance_variety
from dramakit.vocab_places import locations_exist
from dramakit.vocab_pre_pose import pre_pose
from dramakit.vocab_premise import premise_unnamed
from dramakit.vocab_profiles import profiles_exist
from dramakit.vocab_prop_handoff import prop_handoff
from dramakit.vocab_reachability import reachability
from dramakit.vocab_recurring_objects import recurring_objects
from dramakit.vocab_specs import location_specs
from dramakit.vocab_state_plate import state_plate_brief
from dramakit.vocab_states import passing_states
from dramakit.vocab_texts import in_frame_text, internal_cuts
from dramakit.vocab_vehicles import vehicle_motion

# Maps a check name such as `vocab.camera_fields` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "vocab.action_chain": action_chain,
        "vocab.anchor_words": anchor_words,
        "vocab.anchors_complete": anchors_complete,
        "vocab.audio_support": audio_support,
        "vocab.bare_direction": bare_direction,
        "vocab.beat_acts": beat_acts,
        "vocab.beat_carried_by": beat_carried_by,
        "vocab.beat_function": beat_function,
        "vocab.beat_state_change": beat_state_change,
        "vocab.camera_fields": camera_fields,
        "vocab.characters_exist": characters_exist,
        "vocab.characters_in_frame": characters_in_frame,
        "vocab.dance_routine": dance_routine,
        "vocab.default_names": default_names,
        "vocab.face_reference_movement": face_reference_movement,
        "vocab.face_source_distance": face_source_distance,
        "vocab.face_source_framing": face_source_framing,
        "vocab.face_source_mouth": face_source_mouth,
        "vocab.face_source_turn": face_source_turn,
        "vocab.figures_apart": figures_apart,
        "vocab.fixed_elements": fixed_in_a_wall,
        "vocab.generability": generability,
        "vocab.in_frame_text": in_frame_text,
        "vocab.insert_strike": insert_strike,
        "vocab.intensifiers": intensifiers,
        "vocab.internal_cuts": internal_cuts,
        "vocab.likeness_risk": likeness_risk,
        "vocab.look_change": look_change,
        "vocab.location_specs": location_specs,
        "vocab.locations_exist": locations_exist,
        "vocab.named_absence": named_absence,
        "vocab.names_identical": names_identical,
        "vocab.passing_states": passing_states,
        "vocab.performance_variety": performance_variety,
        "vocab.pre_pose": pre_pose,
        "vocab.premise_unnamed": premise_unnamed,
        "vocab.profiles_exist": profiles_exist,
        "vocab.prop_handoff": prop_handoff,
        "vocab.prop_independence_reason": prop_independence_reason,
        "vocab.reachability": reachability,
        "vocab.recurring_objects": recurring_objects,
        "vocab.silhouette_hook_filled": silhouette_hook_filled,
        "vocab.state_plate_brief": state_plate_brief,
        "vocab.vehicle_motion": vehicle_motion,
    }
)
