"""The package checks: the contract, the ids, the totals and the hashes a package must keep."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.package_asset_sources import asset_sources
from dramakit.package_assets import asset_graph, asset_subjects
from dramakit.package_base_sync import base_sync
from dramakit.package_beat_ids import beat_ids
from dramakit.package_beats_shot import beats_shot
from dramakit.package_bible_ids import bible_ids
from dramakit.package_brand_kit import brand_kit
from dramakit.package_call_to_action import call_to_action
from dramakit.package_causal_beats import causal_beats_listed
from dramakit.package_chain import hash_chain
from dramakit.package_clip_overlaps import clip_overlaps
from dramakit.package_clip_points import clip_points
from dramakit.package_continuation_source import continuation_source
from dramakit.package_cue_files import cue_files
from dramakit.package_early_quotes import early_quotes
from dramakit.package_empty_frame import empty_frame_characters, empty_frame_props
from dramakit.package_exports import exports
from dramakit.package_first_frame import first_frame
from dramakit.package_floor_plans import floor_plans
from dramakit.package_image_profile import image_profile
from dramakit.package_insert_form import insert_form
from dramakit.package_last_frame import last_frame
from dramakit.package_legal_source import legal_source
from dramakit.package_lip_face import lip_face_size
from dramakit.package_looks import continued_looks, look_plates, shot_looks
from dramakit.package_payoffs import payoff_beats
from dramakit.package_place_colours import place_colours
from dramakit.package_positions import positions
from dramakit.package_product import product_prop
from dramakit.package_prop_sizes import prop_sizes
from dramakit.package_quotes import findings_quoted
from dramakit.package_references import references
from dramakit.package_replaced_outfit import replaced_outfit
from dramakit.package_revisions import profile_revisions
from dramakit.package_schema import schema
from dramakit.package_shared_setting import shared_setting
from dramakit.package_shot_ids import shot_ids
from dramakit.package_shot_references import shot_references
from dramakit.package_shot_total import shot_total
from dramakit.package_song import song_sections
from dramakit.package_song_bars import song_bars
from dramakit.package_song_file import song_file
from dramakit.package_song_fit import song_family, song_runtime, song_sections_asked
from dramakit.package_song_silence import song_silence
from dramakit.package_song_sync import song_sync
from dramakit.package_speech_lines import speech_lines
from dramakit.package_speech_refs import speech_refs
from dramakit.package_subjects_shown import subjects_shown
from dramakit.package_supplied import supplied_script
from dramakit.package_take_reuse import take_reuse
from dramakit.package_take_windows import take_windows
from dramakit.package_totals import totals
from dramakit.package_view_light import view_light
from dramakit.package_voice_picture import voice_picture
from dramakit.package_voices import character_voices
from dramakit.plan_facts import story_facts
from dramakit.producibility import producibility
from dramakit.subject import Evaluator

# Maps a check name such as `package.totals` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "package.asset_graph": asset_graph,
        "package.asset_sources": asset_sources,
        "package.asset_subjects": asset_subjects,
        "package.base_sync": base_sync,
        "package.beat_ids": beat_ids,
        "package.beats_shot": beats_shot,
        "package.bible_ids": bible_ids,
        "package.call_to_action": call_to_action,
        "package.brand_kit": brand_kit,
        "package.legal_source": legal_source,
        "package.causal_beats_listed": causal_beats_listed,
        "package.character_voices": character_voices,
        "package.clip_overlaps": clip_overlaps,
        "package.clip_points": clip_points,
        "package.continuation_source": continuation_source,
        "package.continued_looks": continued_looks,
        "package.cue_files": cue_files,
        "package.early_quotes": early_quotes,
        "package.empty_frame_characters": empty_frame_characters,
        "package.empty_frame_props": empty_frame_props,
        "package.exports": exports,
        "package.findings_quoted": findings_quoted,
        "package.first_frame": first_frame,
        "package.floor_plans": floor_plans,
        "package.product_prop": product_prop,
        "package.hash_chain": hash_chain,
        "package.image_profile": image_profile,
        "package.insert_form": insert_form,
        "package.last_frame": last_frame,
        "package.lip_face_size": lip_face_size,
        "package.look_plates": look_plates,
        "package.payoff_beats": payoff_beats,
        "package.place_colours": place_colours,
        "package.positions": positions,
        "package.profile_revisions": profile_revisions,
        "package.prop_sizes": prop_sizes,
        "package.references": references,
        "package.replaced_outfit": replaced_outfit,
        "package.schema": schema,
        "package.producibility": producibility,
        "package.shared_setting": shared_setting,
        "package.shot_ids": shot_ids,
        "package.shot_looks": shot_looks,
        "package.shot_references": shot_references,
        "package.shot_total": shot_total,
        "package.song_bars": song_bars,
        "package.song_family": song_family,
        "package.song_file": song_file,
        "package.song_runtime": song_runtime,
        "package.song_sections": song_sections,
        "package.song_sections_asked": song_sections_asked,
        "package.song_silence": song_silence,
        "package.song_sync": song_sync,
        "package.story_facts": story_facts,
        "package.speech_lines": speech_lines,
        "package.speech_refs": speech_refs,
        "package.subjects_shown": subjects_shown,
        "package.supplied_script": supplied_script,
        "package.take_reuse": take_reuse,
        "package.take_windows": take_windows,
        "package.totals": totals,
        "package.view_light": view_light,
        "package.voice_picture": voice_picture,
    }
)
