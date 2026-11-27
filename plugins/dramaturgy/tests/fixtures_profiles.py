"""Fixtures for the profiles of the four kinds and the rates they link."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

import pytest
from document_edits import Json
from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.profile_values import (
    AspectFields,
    DurationForm,
    ReferenceCounts,
    ReferenceFields,
    RequestShape,
    VideoEndpoints,
    VideoPart,
)
from dramakit.profiles import (
    GENERATOR_ROWS,
    VOICE_ROWS,
    CameraSlot,
    GeneratorProfile,
    Profiles,
    VoiceProfile,
)
from dramakit.profiles_loader import load_profiles, parse_profile
from dramakit.profiles_media import ImageProfile, MusicProfile
from dramakit.profiles_speech import SpeechRequest
from dramakit.rates import Rate, RatePack, Unit
from profile_docs import media_documents


@pytest.fixture
def profile_pack(make_rate: Callable[..., Rate]) -> RatePack:
    """A rate pack holding the rates that a profile links, beside a density rate."""
    return RatePack(
        language="en",
        rates=(
            make_rate(
                id="density.doctrine", unit=Unit.WORDS_PER_MINUTE, value=None, low=60.0, high=75.0
            ),
            make_rate(
                id="lipsync.words_per_15s",
                unit=Unit.WORDS_PER_15_S,
                value=None,
                low=16.0,
                high=20.0,
            ),
            make_rate(
                id="speed.elevenlabs_setting", unit=Unit.TIMES_NATURAL, value=1.0, low=0.7, high=1.2
            ),
            make_rate(id="tempo.eleven_v3", value=2.5),
        ),
    )


@pytest.fixture
def make_generator(
    make_evidence: Callable[..., Evidence], profile_pack: RatePack
) -> Callable[..., GeneratorProfile]:
    """A valid generator profile called gen-a; its rows come with the same evidence."""

    def make(**changes: object) -> GeneratorProfile:
        rows = {row: Fact(f"What {row} says.", (make_evidence(),)) for row in GENERATOR_ROWS}
        fields: dict[str, object] = {
            "name": "gen-a",
            "revision": 1,
            "what": "A video generator.",
            "facts": FactTable(rows),
            "clip_window": Band(4, 30),
            "speech_audio": True,
            "lipsync_cap_s": 30.2,
            "continuation_tail_s": 3,
            "handle_s": 1,
            "scene_limit_s": 60,
            "internal_cut_min_s": 13,
            "beat_price_s": 4,
            "arc_floor_s": 13,
            "arc_link_max_s": 10,
            "characters_in_frame_max": 3,
            "in_frame_text_max_words": 5,
            "camera_slot": CameraSlot.TEXT,
            "endpoints": VideoEndpoints(
                "vendor/gen-a/text", "vendor/gen-a/image", "vendor/gen-a/ref"
            ),
            "output_fps": 24,
            "resolutions": ("480p", "720p"),
            "aspect_ratios": ("16:9", "9:16"),
            "reference_counts": ReferenceCounts(images=30, videos=10, audios=10, files=50),
            "audio_min_s": 1.8,
            "target_audio_min_s": None,
            "output_lengths": None,
            "output_audio": None,
            "output_sizes": None,
            "audio_needs_reference": True,
            "voice_reference": False,
            "prompt_parts": tuple(VideoPart),
            "prompt_parts_on_frame": (VideoPart.ACTION,),
            "request": RequestShape(
                references=ReferenceFields("image_urls", "video_urls", "audio_urls"),
                token="@{kind}{n}",
                duration=DurationForm.TEXT,
                tier="{short}p",
                aspects=AspectFields("aspect_ratio", None, "aspect_ratio"),
                audio_flag="generate_audio",
                fixed={},
            ),
            "lipsync_words": profile_pack.get("lipsync.words_per_15s"),
        }
        return GeneratorProfile(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_voice(
    make_evidence: Callable[..., Evidence], profile_pack: RatePack
) -> Callable[..., VoiceProfile]:
    """A valid voice profile called voice-a, with a tempo and a speed limit."""

    def make(**changes: object) -> VoiceProfile:
        rows = {row: Fact(f"What {row} says.", (make_evidence(),)) for row in VOICE_ROWS}
        fields: dict[str, object] = {
            "name": "voice-a",
            "revision": 1,
            "what": "A speech model.",
            "facts": FactTable(rows),
            "ssml_breaks": False,
            "tags_per_segment": Band(1, 3),
            "endpoint": "vendor/voice-a/tts",
            "default_voice": "Rachel",
            "takes_speed": True,
            "speech_request": SpeechRequest("voice", None, "language_code", None, None),
            "tempo": profile_pack.get("tempo.eleven_v3"),
            "speed": profile_pack.get("speed.elevenlabs_setting"),
        }
        return VoiceProfile(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def profile_files() -> Callable[[], tuple[Json, Json]]:
    """Decoded JSON of a small valid generator file and voice file; a test edits its copies."""

    def evidence() -> list[Json]:
        return [
            {
                "kind": "definition",
                "source": "the design",
                "population": "every piece",
                "n": None,
                "verified_on": "2026-10-19",
            }
        ]

    def row(value: object) -> Json:
        return {"what": "A value the checks need.", "value": value, "evidence": evidence()}

    def make() -> tuple[Json, Json]:
        generator: Json = {
            "kind": "generator",
            "name": "gen-a",
            "revision": 1,
            "what": "A video generator.",
            "facts": {
                "clip_window": row({"low": 4, "high": 30}),
                "speech_audio": row(True),
                "lipsync_cap_s": row(30.2),
                "continuation_tail_s": row(3),
                "handle_s": row(1),
                "scene_limit_s": row(60),
                "internal_cut_min_s": row(13),
                "beat_price_s": row(4),
                "arc_floor_s": row(13),
                "arc_link_max_s": row(10),
                "characters_in_frame_max": row(3),
                "in_frame_text_max_words": row(5),
                "camera_slot": row("text"),
                "endpoints": row(
                    {
                        "text_to_video": "vendor/gen-a/text",
                        "image_to_video": "vendor/gen-a/image",
                        "reference_to_video": "vendor/gen-a/ref",
                    }
                ),
                "output_fps": row(24),
                "resolutions": row(["480p", "720p"]),
                "aspect_ratios": row(["16:9", "9:16"]),
                "reference_counts": row({"images": 30, "videos": 10, "audios": 10, "files": 50}),
                "audio_min_s": row(1.8),
                "target_audio_min_s": row(None),
                "output_lengths": row(None),
                "output_audio": row(None),
                "output_sizes": row(None),
                "audio_needs_reference": row(True),
                "voice_reference": row(False),
                "prompt_parts": row([part.value for part in VideoPart]),
                "prompt_parts_on_frame": row(["action"]),
                "request": row(
                    {
                        "references": {
                            "image": "image_urls",
                            "video": "video_urls",
                            "audio": "audio_urls",
                        },
                        "token": "@{kind}{n}",
                        "duration": "text",
                        "tier": "{short}p",
                        "aspects": {
                            "text_to_video": "aspect_ratio",
                            "image_to_video": None,
                            "reference_to_video": "aspect_ratio",
                        },
                        "audio_flag": "generate_audio",
                        "fixed": {},
                        "target_audio": {
                            "text_to_video": None,
                            "image_to_video": None,
                            "reference_to_video": None,
                        },
                        "first_frame": None,
                        "last_frame": None,
                    }
                ),
            },
            "notes": {
                "reference_limits": {"what": "What a reference may be.", "evidence": evidence()}
            },
            "rates": {"lipsync_words": "lipsync.words_per_15s"},
        }
        voice: Json = {
            "kind": "voice",
            "name": "voice-a",
            "revision": 1,
            "what": "A speech model.",
            "facts": {
                "ssml_breaks": row(False),
                "tags_per_segment": row({"low": 1, "high": 3}),
                "endpoint": row("vendor/voice-a/tts"),
                "default_voice": row("Rachel"),
                "takes_speed": row(True),
                "speech_request": row(
                    {
                        "voice_field": "voice",
                        "embedding_field": None,
                        "language_field": "language_code",
                        "language_names": None,
                        "tokens": None,
                    }
                ),
            },
            "rates": {"tempo": "tempo.eleven_v3", "speed": "speed.elevenlabs_setting"},
        }
        return generator, voice

    return make


@pytest.fixture
def small_profiles(
    profile_files: Callable[[], tuple[Json, Json]], profile_pack: RatePack
) -> Profiles:
    generator, voice = profile_files()
    image, music = media_documents()
    return Profiles(
        (cast(GeneratorProfile, parse_profile(generator, "gen-a.json", profile_pack)),),
        (cast(VoiceProfile, parse_profile(voice, "voice-a.json", profile_pack)),),
        (cast(ImageProfile, parse_profile(image, "image-a.json", profile_pack)),),
        (cast(MusicProfile, parse_profile(music, "music-a.json", profile_pack)),),
    )


@pytest.fixture(scope="session")
def shipped_profiles(shipped_pack: RatePack) -> Profiles:
    return load_profiles(shipped_pack)
