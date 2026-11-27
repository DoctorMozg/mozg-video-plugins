"""Loading the profiles: what a file turns into and where the files are read from."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from dramakit.band import Band
from dramakit.errors import DataFileError, DramaError
from dramakit.profile_values import (
    AspectFields,
    DurationForm,
    ImageEndpoints,
    ImagePart,
    MusicPart,
    ReferenceCounts,
    ReferenceFields,
    RequestShape,
    TargetAudioFields,
    VideoEndpoints,
    VideoPart,
)
from dramakit.profiles import (
    GENERATOR_ROWS,
    CameraSlot,
    OutputAudio,
    OutputLength,
    OutputSize,
    Profiles,
)
from dramakit.profiles_loader import DEFAULT_DIRECTORY, load_profiles
from dramakit.rates import RatePack
from profile_docs import (
    H3_REQUEST,
    Json,
    fact,
    generator_of,
    image_of,
    music_of,
    voice_of,
    with_values,
)

pytest_plugins = ("fixtures_media_profiles",)

Files = Callable[[], tuple[Json, Json]]


class TestParseGenerator:
    def test_every_value_is_read_from_its_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)
        assert (
            profile.ref,
            profile.clip_window,
            profile.speech_audio,
            profile.lipsync_cap_s,
            profile.continuation_tail_s,
            profile.scene_limit_s,
            profile.internal_cut_min_s,
            profile.beat_price_s,
            profile.arc_floor_s,
            profile.arc_link_max_s,
            profile.characters_in_frame_max,
            profile.in_frame_text_max_words,
            profile.camera_slot,
        ) == ("gen-a@1", Band(4, 30), True, 30.2, 3, 60, 13, 4, 13, 10, 3, 5, CameraSlot.TEXT)

    def test_each_value_comes_from_its_own_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(
            profile_files()[0],
            {
                "clip_window": {"low": 5, "high": 25},
                "speech_audio": False,
                "lipsync_cap_s": 31.5,
                "continuation_tail_s": 2.5,
                "scene_limit_s": 45,
                "internal_cut_min_s": 14,
                "beat_price_s": 5,
                "arc_floor_s": 14.5,
                "arc_link_max_s": 9,
                "characters_in_frame_max": 2,
                "in_frame_text_max_words": 4,
                "camera_slot": "parameter",
            },
        )
        profile = generator_of(data, profile_pack)
        assert (
            profile.clip_window,
            profile.speech_audio,
            profile.lipsync_cap_s,
            profile.continuation_tail_s,
            profile.scene_limit_s,
            profile.internal_cut_min_s,
            profile.beat_price_s,
            profile.arc_floor_s,
            profile.arc_link_max_s,
            profile.characters_in_frame_max,
            profile.in_frame_text_max_words,
            profile.camera_slot,
        ) == (Band(5, 25), False, 31.5, 2.5, 45, 14, 5, 14.5, 9, 2, 4, CameraSlot.PARAMETER)

    def test_the_rows_a_request_is_made_from_are_read_from_their_rows(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)
        assert (
            profile.endpoints,
            profile.output_fps,
            profile.resolutions,
            profile.aspect_ratios,
            profile.reference_counts,
            profile.audio_min_s,
            profile.audio_needs_reference,
            profile.prompt_parts,
        ) == (
            VideoEndpoints("vendor/gen-a/text", "vendor/gen-a/image", "vendor/gen-a/ref"),
            24,
            ("480p", "720p"),
            ("16:9", "9:16"),
            ReferenceCounts(images=30, videos=10, audios=10, files=50),
            1.8,
            True,
            tuple(VideoPart),
        )

    def test_each_request_value_comes_from_its_own_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(
            profile_files()[0],
            {
                "endpoints": {
                    "text_to_video": "o/m/t",
                    "image_to_video": "o/m/i",
                    "reference_to_video": "o/m/r",
                },
                "output_fps": 30,
                "resolutions": ["1080p"],
                "aspect_ratios": ["1:1", "3:4"],
                "reference_counts": {"images": 4, "videos": 3, "audios": 2, "files": 9},
                "audio_min_s": 2,
                "audio_needs_reference": False,
                "prompt_parts": ["action", "style"],
            },
        )
        profile = generator_of(data, profile_pack)
        assert (
            profile.endpoints,
            profile.output_fps,
            profile.resolutions,
            profile.aspect_ratios,
            profile.reference_counts,
            profile.audio_min_s,
            profile.audio_needs_reference,
            profile.prompt_parts,
        ) == (
            VideoEndpoints("o/m/t", "o/m/i", "o/m/r"),
            30,
            ("1080p",),
            ("1:1", "3:4"),
            ReferenceCounts(images=4, videos=3, audios=2, files=9),
            2,
            False,
            (VideoPart.ACTION, VideoPart.STYLE),
        )

    def test_the_request_row_is_read_into_the_shape_a_request_is_written_in(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)

        assert profile.request == RequestShape(
            references=ReferenceFields("image_urls", "video_urls", "audio_urls"),
            token="@{kind}{n}",
            duration=DurationForm.TEXT,
            tier="{short}p",
            aspects=AspectFields("aspect_ratio", None, "aspect_ratio"),
            audio_flag="generate_audio",
            fixed={},
            target_audio=TargetAudioFields(None, None, None),
            first_frame=None,
        )

    def test_a_request_row_may_spell_everything_another_way(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(profile_files()[0], {"request": H3_REQUEST, "target_audio_min_s": 2})

        assert generator_of(data, profile_pack).request == RequestShape(
            references=ReferenceFields(
                "reference_image_urls", "reference_video_urls", "reference_audio_urls"
            ),
            token="{kind} {n}",
            duration=DurationForm.NUMBER,
            tier="{short}P",
            aspects=AspectFields("aspect_ratio", None, "aspect_ratio"),
            audio_flag=None,
            fixed={"prompt_expansion_mode": "disabled"},
            target_audio=TargetAudioFields("target_audio_url", "target_audio_url", None),
            first_frame="image_url",
            last_frame="end_image_url",
        )

    def test_the_shortest_target_audio_is_a_number_where_an_endpoint_takes_one_else_null(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        none = generator_of(profile_files()[0], profile_pack)
        some = generator_of(
            with_values(profile_files()[0], {"request": H3_REQUEST, "target_audio_min_s": 2}),
            profile_pack,
        )

        assert (none.target_audio_min_s, some.target_audio_min_s) == (None, 2)

    def test_an_endpoint_may_take_no_aspect_field_and_the_generator_no_audio_switch(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        value = fact(data, "request")["value"]
        value["aspects"] = {
            "text_to_video": None,
            "image_to_video": None,
            "reference_to_video": None,
        }
        value["audio_flag"] = None

        shape = generator_of(data, profile_pack).request

        assert (shape.aspects, shape.audio_flag) == (AspectFields(None, None, None), None)

    def test_a_file_without_the_request_row_is_refused_by_the_row_not_defaulted(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        del data["facts"]["request"]

        with pytest.raises(DataFileError, match=re.escape("facts is missing ['request']")):
            generator_of(data, profile_pack)

    def test_the_prompt_parts_keep_the_order_of_the_file(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(profile_files()[0], {"prompt_parts": ["end_state", "action", "style"]})
        assert generator_of(data, profile_pack).prompt_parts == (
            VideoPart.END_STATE,
            VideoPart.ACTION,
            VideoPart.STYLE,
        )

    def test_the_parts_of_a_shot_on_a_frame_come_from_their_own_row_in_the_order_of_the_file(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(
            profile_files()[0], {"prompt_parts": ["style", "action", "camera", "end_state"]}
        )
        data["facts"]["prompt_parts_on_frame"]["value"] = ["action", "end_state"]

        profile = generator_of(data, profile_pack)

        assert profile.prompt_parts_on_frame == (VideoPart.ACTION, VideoPart.END_STATE)

    def test_the_name_revision_and_statement_of_the_file_are_kept(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        data["revision"] = 3
        data["name"] = "other.gen"
        data["what"] = "Another generator."
        profile = generator_of(data, profile_pack)
        assert (profile.ref, profile.what) == ("other.gen@3", "Another generator.")

    def test_the_linked_rate_is_the_rate_of_the_pack(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)
        assert profile.lipsync_words == profile_pack.get("lipsync.words_per_15s")

    def test_a_row_keeps_its_statement_and_evidence(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)
        row = profile.facts.get("clip_window")
        assert (row.what, row.evidence[0].source) == ("A value the checks need.", "the design")

    def test_a_note_stands_beside_the_value_rows(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)
        assert profile.facts.get("reference_limits").what == "What a reference may be."

    def test_a_file_may_leave_the_notes_out(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        del data["notes"]
        assert set(generator_of(data, profile_pack).facts.facts) == set(GENERATOR_ROWS)

    def test_a_generator_without_internal_cuts_says_null(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        fact(data, "internal_cut_min_s")["value"] = None
        assert generator_of(data, profile_pack).internal_cut_min_s is None

    def test_what_takes_measured_to_come_back_with_is_read_from_its_rows(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        lengths = [{"asked_s": 6, "frames": 158}, {"asked_s": 5, "frames": 124}]
        audio = {"codec": "aac", "sample_rate_hz": 32000, "channels": 2}
        data = with_values(profile_files()[0], {"output_lengths": lengths, "output_audio": audio})

        profile = generator_of(data, profile_pack)

        assert (profile.output_lengths, profile.output_audio) == (
            (OutputLength(6, 158), OutputLength(5, 124)),
            OutputAudio("aac", 32000, 2),
        )

    def test_the_sizes_takes_came_back_with_are_read_from_their_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        size = {"tier": "720p", "aspect_ratio": "9:16", "width": 720, "height": 1280}
        data = with_values(profile_files()[0], {"output_sizes": [size]})

        profile = generator_of(data, profile_pack)

        assert profile.size_of("720p", "9:16") == OutputSize("720p", "9:16", 720, 1280)
        assert profile.size_of("720p", "16:9") is None
        assert profile.size_of("480p", "9:16") is None

    def test_a_generator_no_take_of_which_was_measured_says_null(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = generator_of(profile_files()[0], profile_pack)

        assert (profile.output_lengths, profile.output_audio, profile.output_sizes) == (
            None,
            None,
            None,
        )

    def test_a_file_without_the_measured_rows_is_refused_by_the_rows_not_defaulted(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        del data["facts"]["output_lengths"]
        del data["facts"]["output_audio"]

        with pytest.raises(
            DataFileError, match=re.escape("facts is missing ['output_audio', 'output_lengths']")
        ):
            generator_of(data, profile_pack)

    def test_the_camera_slot_may_be_a_parameter(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        fact(data, "camera_slot")["value"] = "parameter"
        assert generator_of(data, profile_pack).camera_slot is CameraSlot.PARAMETER


class TestParseVoice:
    def test_every_value_is_read_from_its_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = voice_of(profile_files()[1], profile_pack)
        assert (profile.ref, profile.ssml_breaks, profile.tags_per_segment) == (
            "voice-a@1",
            False,
            Band(1, 3),
        )

    def test_the_linked_rates_are_the_rates_of_the_pack(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = voice_of(profile_files()[1], profile_pack)
        assert (profile.tempo, profile.speed) == (
            profile_pack.get("tempo.eleven_v3"),
            profile_pack.get("speed.elevenlabs_setting"),
        )

    def test_each_value_comes_from_its_own_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(
            profile_files()[1], {"ssml_breaks": True, "tags_per_segment": {"low": 0, "high": 2}}
        )
        profile = voice_of(data, profile_pack)
        assert (profile.ssml_breaks, profile.tags_per_segment) == (True, Band(0, 2))

    def test_the_name_revision_and_statement_of_the_file_are_kept(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[1]
        data["revision"] = 2
        data["name"] = "other_voice"
        data["what"] = "Another voice."
        profile = voice_of(data, profile_pack)
        assert (profile.ref, profile.what) == ("other_voice@2", "Another voice.")

    def test_the_endpoint_and_the_default_voice_are_read_from_their_rows(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        profile = voice_of(profile_files()[1], profile_pack)
        assert (profile.endpoint, profile.default_voice) == ("vendor/voice-a/tts", "Rachel")

    def test_each_voice_request_value_comes_from_its_own_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(
            profile_files()[1], {"endpoint": "owner/model", "default_voice": "Brian"}
        )
        profile = voice_of(data, profile_pack)
        assert (profile.endpoint, profile.default_voice) == ("owner/model", "Brian")

    def test_the_speed_input_of_the_route_is_read_from_its_own_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(profile_files()[1], {"takes_speed": False})

        assert voice_of(data, profile_pack).takes_speed is False
        assert voice_of(profile_files()[1], profile_pack).takes_speed is True

    def test_a_voice_may_document_no_speed(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[1]
        del data["rates"]["speed"]
        profile = voice_of(data, profile_pack)
        assert (profile.speed, profile.max_speed) == (None, None)


class TestParseMedia:
    def test_a_picture_file_is_read_row_by_row(
        self,
        media_files: Files,
        profile_pack: RatePack,
    ) -> None:
        profile = image_of(media_files()[0], profile_pack)
        assert (
            profile.ref,
            profile.endpoints,
            profile.aspect_ratios,
            profile.plate_resolution,
            profile.prompt_parts,
        ) == (
            "image-a@1",
            ImageEndpoints("vendor/image-a", "vendor/image-a/edit"),
            ("16:9", "9:16", "1:1"),
            "2K",
            (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE),
        )

    def test_the_light_of_a_plate_is_a_part_that_keeps_the_place_the_file_gives_it(
        self, media_files: Files, profile_pack: RatePack
    ) -> None:
        data = with_values(media_files()[0], {"prompt_parts": ["light", "brief", "style"]})
        assert image_of(data, profile_pack).prompt_parts == (
            ImagePart.LIGHT,
            ImagePart.BRIEF,
            ImagePart.STYLE,
        )

    def test_a_music_file_is_read_row_by_row(
        self,
        media_files: Files,
        profile_pack: RatePack,
    ) -> None:
        profile = music_of(media_files()[1], profile_pack)
        assert (profile.ref, profile.endpoint, profile.length_s, profile.prompt_parts) == (
            "music-a@1",
            "vendor/music-a",
            Band(3, 600),
            (MusicPart.INTENT, MusicPart.TONE, MusicPart.INTENSITY),
        )

    def test_a_picture_note_stands_beside_the_value_rows(
        self,
        media_files: Files,
        profile_pack: RatePack,
    ) -> None:
        profile = image_of(media_files()[0], profile_pack)
        assert profile.facts.get("reference_images").what == "How many pictures an edit takes."

    def test_a_media_file_needs_no_rates(
        self,
        media_files: Files,
        profile_pack: RatePack,
    ) -> None:
        image, music = media_files()
        assert ("rates" in image, "rates" in music) == (False, False)
        assert image_of(image, profile_pack).ref == "image-a@1"
        assert music_of(music, profile_pack).ref == "music-a@1"


class TestLoadFiles:
    @staticmethod
    def write(folder: Path, name: str, data: object) -> Path:
        path = folder / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_every_json_file_of_the_folder_is_a_profile(
        self, tmp_path: Path, profile_files: Files, profile_pack: RatePack
    ) -> None:
        generator, voice = profile_files()
        self.write(tmp_path, "b.json", voice)
        self.write(tmp_path, "a.json", generator)
        profiles = load_profiles(profile_pack, tmp_path)
        assert (
            [item.ref for item in profiles.generators],
            [item.ref for item in profiles.voices],
        ) == (["gen-a@1"], ["voice-a@1"])

    def test_a_picture_file_and_a_music_file_land_with_their_own_kind(
        self,
        tmp_path: Path,
        profile_files: Files,
        media_files: Files,
        profile_pack: RatePack,
    ) -> None:
        image, music = media_files()
        self.write(tmp_path, "gen.json", profile_files()[0])
        self.write(tmp_path, "image.json", image)
        self.write(tmp_path, "music.json", music)
        profiles = load_profiles(profile_pack, tmp_path)
        assert (
            [item.ref for item in profiles.generators],
            [item.ref for item in profiles.voices],
            [item.ref for item in profiles.images],
            [item.ref for item in profiles.musics],
        ) == (["gen-a@1"], [], ["image-a@1"], ["music-a@1"])

    def test_other_files_of_the_folder_are_left_alone(
        self, tmp_path: Path, profile_files: Files, profile_pack: RatePack
    ) -> None:
        self.write(tmp_path, "gen.json", profile_files()[0])
        (tmp_path / "README.md").write_text("not a profile", encoding="utf-8")
        assert len(load_profiles(profile_pack, tmp_path).generators) == 1

    def test_the_profiles_of_a_kind_come_in_the_order_of_the_file_names(
        self,
        tmp_path: Path,
        profile_files: Files,
        profile_pack: RatePack,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        first, second = profile_files()[0], profile_files()[0]
        second["name"] = "gen-b"
        paths = [self.write(tmp_path, "2.json", second), self.write(tmp_path, "1.json", first)]
        # A folder lists its files in any order; the loader must not depend on it.
        monkeypatch.setattr(Path, "glob", lambda self, pattern: iter(paths))
        profiles = load_profiles(profile_pack, tmp_path)
        assert [item.name for item in profiles.generators] == ["gen-a", "gen-b"]

    def test_the_load_is_logged_with_the_count_of_each_kind(
        self,
        tmp_path: Path,
        profile_files: Files,
        profile_pack: RatePack,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        generator, voice = profile_files()
        self.write(tmp_path, "a.json", generator)
        self.write(tmp_path, "b.json", voice)
        with caplog.at_level(logging.INFO, logger="dramakit.profiles_loader"):
            load_profiles(profile_pack, tmp_path)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "loaded 1 generator, 1 voice, 0 image, 0 music and 0 sound profiles")
        ]

    def test_the_log_counts_the_picture_and_music_profiles_too(
        self,
        tmp_path: Path,
        profile_files: Files,
        media_files: Files,
        profile_pack: RatePack,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        for name, data in zip("abcd", (*profile_files(), *media_files()), strict=True):
            self.write(tmp_path, f"{name}.json", data)
        with caplog.at_level(logging.INFO, logger="dramakit.profiles_loader"):
            load_profiles(profile_pack, tmp_path)
        assert [r.getMessage() for r in caplog.records] == [
            "loaded 1 generator, 1 voice, 1 image, 1 music and 0 sound profiles"
        ]

    def test_a_folder_that_cannot_be_read_is_named_in_the_refusal(
        self, tmp_path: Path, profile_pack: RatePack, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def unreadable(self: Path, pattern: str) -> Iterator[Path]:
            raise OSError("input/output error")

        monkeypatch.setattr(Path, "glob", unreadable)
        with pytest.raises(DataFileError, match=re.escape(str(tmp_path)) + ".*input/output error"):
            load_profiles(profile_pack, tmp_path)

    def test_a_file_that_cannot_be_read_is_refused_with_its_name(
        self, tmp_path: Path, profile_pack: RatePack
    ) -> None:
        (tmp_path / "folder.json").mkdir()
        with pytest.raises(DataFileError, match=r"folder\.json"):
            load_profiles(profile_pack, tmp_path)

    def test_an_empty_folder_is_refused(self, tmp_path: Path, profile_pack: RatePack) -> None:
        with pytest.raises(DataFileError, match="holds no profile file"):
            load_profiles(profile_pack, tmp_path)

    def test_a_missing_folder_is_refused(self, tmp_path: Path, profile_pack: RatePack) -> None:
        with pytest.raises(DataFileError, match="holds no profile file"):
            load_profiles(profile_pack, tmp_path / "missing")

    def test_a_file_that_is_not_json_is_refused_with_its_name(
        self, tmp_path: Path, profile_pack: RatePack
    ) -> None:
        (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(DataFileError, match=r"a profile file .*bad\.json is not valid JSON"):
            load_profiles(profile_pack, tmp_path)

    def test_a_faulty_file_is_refused_with_its_name(
        self, tmp_path: Path, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        del data["name"]
        path = self.write(tmp_path, "gen.json", data)
        with pytest.raises(DataFileError, match=re.escape(str(path)) + ".*missing"):
            load_profiles(profile_pack, tmp_path)

    def test_two_files_may_not_share_a_name(
        self, tmp_path: Path, profile_files: Files, profile_pack: RatePack
    ) -> None:
        generator, voice = profile_files()
        voice["name"] = generator["name"]
        self.write(tmp_path, "a.json", generator)
        self.write(tmp_path, "b.json", voice)
        with pytest.raises(DataFileError, match="clash: the profile name 'gen-a' is used twice"):
            load_profiles(profile_pack, tmp_path)

    def test_a_picture_may_not_take_the_name_of_a_generator(
        self,
        tmp_path: Path,
        profile_files: Files,
        media_files: Files,
        profile_pack: RatePack,
    ) -> None:
        image = media_files()[0]
        image["name"] = profile_files()[0]["name"]
        self.write(tmp_path, "a.json", profile_files()[0])
        self.write(tmp_path, "b.json", image)
        with pytest.raises(DataFileError, match="clash: the profile name 'gen-a' is used twice"):
            load_profiles(profile_pack, tmp_path)

    def test_a_load_error_is_a_drama_error(self, tmp_path: Path, profile_pack: RatePack) -> None:
        with pytest.raises(DramaError):
            load_profiles(profile_pack, tmp_path)

    def test_the_shipped_folder_sits_in_the_data_of_the_plugin(self) -> None:
        assert (DEFAULT_DIRECTORY.parent.name, DEFAULT_DIRECTORY.name) == ("data", "profiles")


class TestShippedProfiles:
    def test_the_shipped_profiles_load(self, shipped_profiles: Profiles) -> None:
        assert (
            [item.ref for item in shipped_profiles.generators],
            [item.ref for item in shipped_profiles.voices],
            [item.ref for item in shipped_profiles.images],
            [item.ref for item in shipped_profiles.musics],
        ) == (
            ["h3-max@1", "h3@1", "seedance-2.5@1"],
            ["eleven_v3@1", "qwen3_tts@1"],
            ["nano-banana-2.1@1", "nano-banana-pro@1"],
            ["eleven_music_v2.5@1"],
        )
