"""The speech checks: how much is said, by whom, how fast and how it is marked up."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.speech_captions import subtitle_limits
from dramakit.speech_captions_planned import captions_planned
from dramakit.speech_density import band, speakers_per_minute
from dramakit.speech_estimate import estimate_pace
from dramakit.speech_narration import narration_in_script, script_voiced, voice_over_speaker
from dramakit.speech_phrases import empty_phrases
from dramakit.speech_repeats import repeated_ngrams
from dramakit.speech_segments import (
    lipsync_speaker_in_shot,
    no_ssml,
    one_segment_per_shot,
    tag_count,
)
from dramakit.speech_timing import lipsync_words, runtime_estimate, slot_ratio
from dramakit.speech_wordless import wordless_piece
from dramakit.subject import Evaluator

# Maps a check name such as `speech.band` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "speech.band": band,
        "speech.captions_planned": captions_planned,
        "speech.empty_phrases": empty_phrases,
        "speech.estimate_pace": estimate_pace,
        "speech.lipsync_speaker_in_shot": lipsync_speaker_in_shot,
        "speech.lipsync_words": lipsync_words,
        "speech.narration_in_script": narration_in_script,
        "speech.no_ssml": no_ssml,
        "speech.one_segment_per_shot": one_segment_per_shot,
        "speech.repeated_ngrams": repeated_ngrams,
        "speech.runtime_estimate": runtime_estimate,
        "speech.script_voiced": script_voiced,
        "speech.slot_ratio": slot_ratio,
        "speech.speakers_per_minute": speakers_per_minute,
        "speech.subtitle_limits": subtitle_limits,
        "speech.tag_count": tag_count,
        "speech.voice_over_speaker": voice_over_speaker,
        "speech.wordless_piece": wordless_piece,
    }
)
