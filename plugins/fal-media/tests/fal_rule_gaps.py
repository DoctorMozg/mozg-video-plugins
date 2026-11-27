"""The fields a price rule reads that some endpoint it prices does not take, with the reason."""

from __future__ import annotations

from collections.abc import Mapping

# What the rules read of an endpoint that has no such field. Each is an extra that a rule shared
# by several endpoints reads for all of them: no field that sets a price is missing anywhere.
SEEDANCE_VIDEOS = (
    "SeedanceRule reads video_urls for all three Seedance endpoints (estimate_video.py, "
    "fields.items('video_urls')); only reference-to-video takes them, the schema of this one has "
    "no such field"
)
IMAGE_INPUTS = (
    "ImageTierRule reads image_urls for every endpoint of a model (estimate_images.py, "
    "_input_images); the schema of the plain text-to-image endpoint has no such field"
)
SPEECH_BLOCKS = (
    "PerCharacterRule reads inputs[].text for every speech model (estimate_audio.py, "
    "_characters); only text-to-dialogue takes inputs, this speech schema has no such field"
)
DIALOGUE_TEXT = (
    "PerCharacterRule reads text for every speech model (estimate_audio.py, _characters); "
    "text-to-dialogue takes inputs[].text and has no text field"
)
PLAN_PIECES = (
    "PerMinuteRule reads composition_plan.sections or composition_plan.chunks (estimate_audio.py, "
    "_planned_length) for both music models; each schema has one of the two names, not both"
)

# What each H3 Max endpoint lacks of the fields H3Rule reads for all three (estimate_h3.py).
H3_MISSING: Mapping[str, tuple[str, ...]] = {
    "minimax/h3-max/text-to-video": (
        "reference_image_urls",
        "reference_video_urls",
        "reference_audio_urls",
        "reference_conditions",
        "image_url",
        "middle_image_url",
        "end_image_url",
    ),
    "minimax/h3-max/image-to-video": (
        "reference_image_urls",
        "reference_video_urls",
        "reference_audio_urls",
        "reference_conditions",
        "middle_image_url",
        "aspect_ratio",
    ),
    "minimax/h3-max/reference-to-video": ("target_audio_url",),
}
# Plain H3 takes no middle frame, and its rule reads no frame at all, since frames cost nothing.
H3_PLAIN_MISSING: Mapping[str, tuple[str, ...]] = {
    "minimax/h3/text-to-video": (
        "reference_image_urls",
        "reference_video_urls",
        "reference_audio_urls",
        "reference_conditions",
    ),
    "minimax/h3/image-to-video": (
        "reference_image_urls",
        "reference_video_urls",
        "reference_audio_urls",
        "reference_conditions",
    ),
    "minimax/h3/reference-to-video": ("reference_conditions", "target_audio_url"),
}


def h3_gaps(family: str, missing: Mapping[str, tuple[str, ...]]) -> dict[tuple[str, str], str]:
    return {
        (endpoint, field): (
            f"H3Rule reads {field} for all three {family} endpoints (estimate_h3.py), "
            "a rule shared by endpoints that take different inputs; the schema of this one has "
            "no such field"
        )
        for endpoint, fields in missing.items()
        for field in fields
    }


H3_GAPS = h3_gaps("H3 Max", H3_MISSING) | h3_gaps("plain H3", H3_PLAIN_MISSING)

KNOWN_GAPS: Mapping[tuple[str, str], str] = {
    ("bytedance/seedance-2.5/text-to-video", "video_urls"): SEEDANCE_VIDEOS,
    ("bytedance/seedance-2.5/image-to-video", "video_urls"): SEEDANCE_VIDEOS,
    ("fal-ai/nano-banana-2", "image_urls"): IMAGE_INPUTS,
    ("fal-ai/nano-banana-pro", "image_urls"): IMAGE_INPUTS,
    ("google/nano-banana-2.1", "image_urls"): IMAGE_INPUTS,
    ("fal-ai/elevenlabs/tts/eleven-v3", "inputs"): SPEECH_BLOCKS,
    ("fal-ai/elevenlabs/tts/eleven-v4", "inputs"): SPEECH_BLOCKS,
    ("fal-ai/elevenlabs/tts/multilingual-v2", "inputs"): SPEECH_BLOCKS,
    ("fal-ai/elevenlabs/tts/turbo-v2.5", "inputs"): SPEECH_BLOCKS,
    ("fal-ai/elevenlabs/text-to-dialogue/eleven-v3", "text"): DIALOGUE_TEXT,
    ("fal-ai/qwen-3-tts/text-to-speech/1.7b", "inputs"): SPEECH_BLOCKS,
    ("fal-ai/elevenlabs/music", "composition_plan.chunks"): PLAN_PIECES,
    ("elevenlabs/music/v2.5", "composition_plan.sections"): PLAN_PIECES,
    **H3_GAPS,
}
