"""The profiles of the four kinds, as the groups and the rows that `data` shows."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from data_docs import entry_of, ids
from dramakit.data_profiles import profile_entries
from dramakit.profile_values import VideoPart
from dramakit.profiles import GENERATOR_ROWS, GeneratorProfile, Profiles, VoiceProfile
from dramakit.profiles_loader import DEFAULT_DIRECTORY

Json = dict[str, Any]
MakeGenerator = Callable[..., GeneratorProfile]
MakeVoice = Callable[..., VoiceProfile]

VOICE_ROWS = [
    "ssml_breaks",
    "tags_per_segment",
    "endpoint",
    "default_voice",
    "takes_speed",
    "speech_request",
]
IMAGE_ROWS = ["endpoints", "aspect_ratios", "plate_resolution", "prompt_parts"]
MUSIC_ROWS = ["endpoint", "length_s", "prompt_parts"]
SMALL_IDS = [
    "gen-a@1",
    *[f"gen-a/{row}" for row in GENERATOR_ROWS],
    "gen-a/reference_limits",
    "voice-a@1",
    *[f"voice-a/{row}" for row in VOICE_ROWS],
    "image-a@1",
    *[f"image-a/{row}" for row in IMAGE_ROWS],
    "image-a/reference_images",
    "music-a@1",
    *[f"music-a/{row}" for row in MUSIC_ROWS],
]

# The value row of the small generator and how the listing sums it up.
REFS = ["gen-a@1", "voice-a@1", "image-a@1", "music-a@1"]
KINDS = ["generator", "voice", "image", "music"]
SHIPPED = ["h3-max", "h3", "seedance-2.5", "eleven_v3", "nano-banana-pro", "eleven_music_v2.5"]

SUMMARIES = [
    pytest.param("gen-a/clip_window", "4 to 30", id="a band"),
    pytest.param("gen-a/speech_audio", "yes", id="a flag"),
    pytest.param("gen-a/lipsync_cap_s", "30.2", id="a decimal"),
    pytest.param("gen-a/scene_limit_s", "60", id="a whole number"),
    pytest.param("gen-a/camera_slot", "text", id="a word"),
    pytest.param("gen-a/resolutions", "480p, 720p", id="a list of words"),
    pytest.param(
        "gen-a/reference_counts", "images 30, videos 10, audios 10, files 50", id="an object"
    ),
    pytest.param("image-a/prompt_parts", "inputs, brief, style", id="a list in order"),
    pytest.param("image-a/plate_resolution", "2K", id="a tier"),
    pytest.param("voice-a/ssml_breaks", "no", id="a flag that is off"),
    pytest.param("gen-a/reference_limits", "note", id="a row that carries no value"),
]


class TestGroups:
    def test_each_profile_is_a_group_followed_by_its_rows_in_the_order_of_the_kinds(
        self, small_profiles: Profiles
    ) -> None:
        assert ids(profile_entries(small_profiles)) == SMALL_IDS

    def test_a_group_is_named_with_its_revision_and_without_it(
        self, small_profiles: Profiles
    ) -> None:
        group = entry_of(profile_entries(small_profiles), "gen-a@1")

        assert (group.id, group.aliases) == ("gen-a@1", ("gen-a",))

    def test_a_group_names_its_rows_and_has_no_sources_of_its_own(
        self, small_profiles: Profiles
    ) -> None:
        group = entry_of(profile_entries(small_profiles), "voice-a@1")

        assert (group.rows, group.evidence) == (
            tuple(f"voice-a/{row}" for row in VOICE_ROWS),
            (),
        )

    def test_a_group_lists_the_notes_among_its_rows_too(self, small_profiles: Profiles) -> None:
        group = entry_of(profile_entries(small_profiles), "gen-a@1")

        assert group.rows[-1] == "gen-a/reference_limits"

    def test_a_group_sums_up_what_kind_of_profile_it_is(self, small_profiles: Profiles) -> None:
        entries = profile_entries(small_profiles)

        assert [entry_of(entries, ref).summary for ref in REFS] == KINDS

    def test_a_generator_gives_the_value_of_every_row_and_its_rate(
        self, small_profiles: Profiles
    ) -> None:
        group = entry_of(profile_entries(small_profiles), "gen-a@1")

        assert dict(group.values) == {
            "kind": "generator",
            "clip_window": {"low": 4, "high": 30},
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
            "camera_slot": "text",
            "endpoints": {
                "text_to_video": "vendor/gen-a/text",
                "image_to_video": "vendor/gen-a/image",
                "reference_to_video": "vendor/gen-a/ref",
            },
            "output_fps": 24,
            "resolutions": ["480p", "720p"],
            "aspect_ratios": ["16:9", "9:16"],
            "reference_counts": {"images": 30, "videos": 10, "audios": 10, "files": 50},
            "audio_min_s": 1.8,
            "target_audio_min_s": None,
            "output_lengths": None,
            "output_audio": None,
            "output_sizes": None,
            "audio_needs_reference": True,
            "voice_reference": False,
            "prompt_parts": [part.value for part in VideoPart],
            "prompt_parts_on_frame": ["action"],
            "request": {
                "references": {"image": "image_urls", "video": "video_urls", "audio": "audio_urls"},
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
            },
            "lipsync_words": {
                "rate": "lipsync.words_per_15s",
                "unit": "words per 15 s",
                "band": {"low": 16, "high": 20},
            },
        }

    def test_a_voice_gives_its_rows_and_the_rates_it_is_tied_to(
        self, small_profiles: Profiles
    ) -> None:
        group = entry_of(profile_entries(small_profiles), "voice-a@1")

        assert dict(group.values) == {
            "kind": "voice",
            "ssml_breaks": False,
            "tags_per_segment": {"low": 1, "high": 3},
            "endpoint": "vendor/voice-a/tts",
            "default_voice": "Rachel",
            "takes_speed": True,
            "speech_request": {
                "voice_field": "voice",
                "embedding_field": None,
                "language_field": "language_code",
                "language_names": None,
                "tokens": None,
            },
            "tempo": {"rate": "tempo.eleven_v3", "unit": "words per second", "value": 2.5},
            "speed": {
                "rate": "speed.elevenlabs_setting",
                "unit": "times the natural tempo",
                "value": 1,
                "band": {"low": 0.7, "high": 1.2},
            },
        }

    def test_a_picture_model_gives_its_rows_and_no_rate(self, small_profiles: Profiles) -> None:
        group = entry_of(profile_entries(small_profiles), "image-a@1")

        assert dict(group.values) == {
            "kind": "image",
            "endpoints": {"generate": "vendor/image-a", "edit": "vendor/image-a/edit"},
            "aspect_ratios": ["16:9", "9:16", "1:1"],
            "plate_resolution": "2K",
            "prompt_parts": ["inputs", "brief", "style"],
        }

    def test_a_music_model_gives_its_rows_and_no_rate(self, small_profiles: Profiles) -> None:
        group = entry_of(profile_entries(small_profiles), "music-a@1")

        assert dict(group.values) == {
            "kind": "music",
            "endpoint": "vendor/music-a",
            "length_s": {"low": 3, "high": 600},
            "prompt_parts": ["intent", "tone", "intensity"],
        }

    def test_a_voice_without_a_speed_limit_has_no_speed(self, make_voice: MakeVoice) -> None:
        group = entry_of(profile_entries(Profiles((), (make_voice(speed=None),))), "voice-a@1")

        assert "speed" not in group.values

    def test_a_generator_without_internal_cuts_shows_the_limit_as_unset(
        self, make_generator: MakeGenerator
    ) -> None:
        entries = profile_entries(Profiles((make_generator(internal_cut_min_s=None),), ()))

        assert (
            entry_of(entries, "gen-a@1").values["internal_cut_min_s"],
            entry_of(entries, "gen-a/internal_cut_min_s").summary,
        ) == (None, "none")

    def test_a_listing_without_profiles_is_empty(self) -> None:
        assert profile_entries(Profiles((), ())) == ()


class TestRows:
    def test_a_row_is_named_with_the_profile_and_with_its_revision(
        self, small_profiles: Profiles
    ) -> None:
        row = entry_of(profile_entries(small_profiles), "gen-a/clip_window")

        assert (row.id, row.aliases) == ("gen-a/clip_window", ("gen-a@1/clip_window",))

    def test_a_value_row_gives_its_value_and_its_sources(self, small_profiles: Profiles) -> None:
        row = entry_of(profile_entries(small_profiles), "gen-a/clip_window")
        fact = small_profiles.generator("gen-a", 1).facts.get("clip_window")

        assert (dict(row.values), row.what, row.evidence, row.rows) == (
            {"value": {"low": 4, "high": 30}},
            fact.what,
            fact.evidence,
            (),
        )

    def test_a_note_gives_no_value_but_its_sources(self, small_profiles: Profiles) -> None:
        row = entry_of(profile_entries(small_profiles), "gen-a/reference_limits")

        assert (dict(row.values), len(row.evidence)) == ({}, 1)

    @pytest.mark.parametrize(("row_id", "summary"), SUMMARIES)
    def test_the_listing_sums_up_a_row_by_its_value(
        self, small_profiles: Profiles, row_id: str, summary: str
    ) -> None:
        assert entry_of(profile_entries(small_profiles), row_id).summary == summary


class TestShippedProfiles:
    def test_every_row_the_rules_can_name_is_listed_once(self, shipped_profiles: Profiles) -> None:
        listed = ids(profile_entries(shipped_profiles))
        named = [row for row, _ in shipped_profiles.rows()]

        assert (len(set(listed)), set(named) <= set(listed)) == (len(listed), True)

    def test_a_group_is_followed_by_exactly_its_rows(self, shipped_profiles: Profiles) -> None:
        entries = profile_entries(shipped_profiles)
        groups = [each for each in entries if each.rows]

        assert ids(entries) == [name for group in groups for name in (group.id, *group.rows)]

    @pytest.mark.parametrize("name", SHIPPED)
    def test_the_values_shown_are_those_the_file_of_the_profile_holds(
        self, shipped_profiles: Profiles, name: str
    ) -> None:
        raw: Json = json.loads((DEFAULT_DIRECTORY / f"{name}.json").read_text(encoding="utf-8"))
        shown = {
            each.id.split("/")[1]: each.values["value"]
            for each in profile_entries(shipped_profiles)
            if each.id.startswith(f"{name}/") and "value" in each.values
        }

        assert shown == {row: fact["value"] for row, fact in raw["facts"].items()}

    @pytest.mark.parametrize("name", SHIPPED)
    def test_the_notes_of_the_file_are_rows_without_a_value(
        self, shipped_profiles: Profiles, name: str
    ) -> None:
        raw: Json = json.loads((DEFAULT_DIRECTORY / f"{name}.json").read_text(encoding="utf-8"))
        notes = [
            each.id.split("/")[1]
            for each in profile_entries(shipped_profiles)
            if each.id.startswith(f"{name}/") and not each.values
        ]

        assert notes == list(raw.get("notes", {}))
