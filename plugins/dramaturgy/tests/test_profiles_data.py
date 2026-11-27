"""The shipped data/profiles: what every release of the profiles has to keep true."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from data_hygiene import EvidenceHygiene, FileHygiene, Rows
from dramakit.band import Band
from dramakit.package import Package
from dramakit.package_terms import CueKind
from dramakit.profile_values import (
    FRAME_ONLY_PARTS,
    ImagePart,
    MusicPart,
    ReferenceCounts,
    VideoPart,
)
from dramakit.profiles import (
    GENERATOR_ROWS,
    VOICE_ROWS,
    GeneratorProfile,
    OutputAudio,
    OutputLength,
    OutputSize,
    Profiles,
    VoiceProfile,
)
from dramakit.profiles_loader import DEFAULT_DIRECTORY
from dramakit.profiles_media import IMAGE_ROWS, MUSIC_ROWS, ImageProfile, MusicProfile
from dramakit.rules import RuleRegistry

MakePackage = Callable[..., Package]

# The input schemas of the fal endpoints, as the fal-media plugin pins them.
FAL_SCHEMAS = Path(__file__).resolve().parents[2] / "fal-media" / "data" / "schemas"

GENERATOR_NOTES = {
    "reference_limits",
    "reference_syntax",
    "prompt_length",
    "speech_languages",
    "audio_markup",
    "native_extension",
    "camera_terms",
    "camera_amplitude",
    "face_reference_camera",
    "negated_camera_phrases",
    "likeness_filter",
    "content_filter",
    "reference_light",
    "frame_size",
    "audio_reference_lipsync",
}
H3_NOTES = {
    "reference_limits",
    "frame_size",
    "reference_syntax",
    "prompt_length",
    "audio_markup",
    "audio_reference_lipsync",
    "camera_terms",
    "negated_camera_phrases",
    "likeness_filter",
    "content_filter",
    "reference_light",
    "prompt_expansion",
    "target_audio_url",
    "pricing",
}
VOICE_NOTES = {"voice_field"}
IMAGE_NOTES = {"reference_images"}
# Only a generator whose requests take a song is told how a face sings.
SUNG = {VideoPart.SINGING}
MUSIC_NOTES = {"instrumental_switch"}


@pytest.fixture(scope="module")
def seedance(shipped_profiles: Profiles) -> GeneratorProfile:
    return shipped_profiles.generator("seedance-2.5", 1)


@pytest.fixture(scope="module")
def h3(shipped_profiles: Profiles) -> GeneratorProfile:
    return shipped_profiles.generator("h3-max", 1)


@pytest.fixture(scope="module")
def plain_h3(shipped_profiles: Profiles) -> GeneratorProfile:
    return shipped_profiles.generator("h3", 1)


@pytest.fixture(scope="module", params=["h3-max", "h3"])
def singer(request: pytest.FixtureRequest, shipped_profiles: Profiles) -> GeneratorProfile:
    """Each shipped generator that takes the song as the sound of a take."""
    return shipped_profiles.generator(request.param, 1)


@pytest.fixture(scope="module", params=["seedance-2.5", "h3-max", "h3"])
def generator(request: pytest.FixtureRequest, shipped_profiles: Profiles) -> GeneratorProfile:
    """Each shipped video generator in turn, for what every one of them has to keep true."""
    return shipped_profiles.generator(request.param, 1)


@pytest.fixture(scope="module")
def eleven(shipped_profiles: Profiles) -> VoiceProfile:
    return shipped_profiles.voice("eleven_v3", 1)


@pytest.fixture(scope="module")
def banana(shipped_profiles: Profiles) -> ImageProfile:
    return shipped_profiles.image("nano-banana-pro", 1)


@pytest.fixture(scope="module")
def music(shipped_profiles: Profiles) -> MusicProfile:
    return shipped_profiles.music("eleven_music_v2.5", 1)


class TestShape:
    def test_the_rules_bind_to_profiles_that_ship(
        self, shipped_registry: RuleRegistry, shipped_profiles: Profiles
    ) -> None:
        models = {rule.binds.model for rule in shipped_registry.rules} - {None}
        voices = {rule.binds.voice for rule in shipped_registry.rules} - {None}

        assert models <= {profile.name for profile in shipped_profiles.generators}
        assert voices <= {profile.name for profile in shipped_profiles.voices}

    def test_the_generator_has_the_value_rows_and_the_notes_listed_here(
        self, seedance: GeneratorProfile
    ) -> None:
        assert set(seedance.facts.facts) == {*GENERATOR_ROWS, *GENERATOR_NOTES}

    def test_the_h3_generator_has_the_value_rows_and_the_notes_listed_here(
        self, h3: GeneratorProfile
    ) -> None:
        assert set(h3.facts.facts) == {*GENERATOR_ROWS, *H3_NOTES}

    def test_plain_h3_has_the_value_rows_and_the_notes_of_h3_max(
        self, plain_h3: GeneratorProfile
    ) -> None:
        assert set(plain_h3.facts.facts) == {*GENERATOR_ROWS, *H3_NOTES}

    def test_the_voice_has_the_value_rows_and_the_notes_listed_here(
        self, eleven: VoiceProfile
    ) -> None:
        assert set(eleven.facts.facts) == {*VOICE_ROWS, *VOICE_NOTES}

    def test_the_picture_model_has_the_value_rows_and_the_notes_listed_here(
        self, banana: ImageProfile
    ) -> None:
        assert set(banana.facts.facts) == {*IMAGE_ROWS, *IMAGE_NOTES}

    def test_the_music_model_has_the_value_rows_and_the_notes_listed_here(
        self, music: MusicProfile
    ) -> None:
        assert set(music.facts.facts) == {*MUSIC_ROWS, *MUSIC_NOTES}

    def test_the_profiles_come_in_the_order_of_their_file_names(
        self, shipped_profiles: Profiles
    ) -> None:
        shipped = [
            [profile.ref for profile in found]
            for found in (
                shipped_profiles.generators,
                shipped_profiles.voices,
                shipped_profiles.images,
                shipped_profiles.musics,
            )
        ]

        assert shipped == [
            ["h3-max@1", "h3@1", "seedance-2.5@1"],
            ["eleven_v3@1", "qwen3_tts@1"],
            ["nano-banana-2.1@1", "nano-banana-pro@1"],
            ["eleven_music_v2.5@1"],
        ]

    def test_the_linked_rates_are_bound_to_the_model_they_belong_to(
        self, seedance: GeneratorProfile, eleven: VoiceProfile
    ) -> None:
        assert seedance.lipsync_words.binds.model == seedance.name
        assert eleven.tempo.binds.voice == eleven.name

    def test_the_voice_documents_a_speed_limit_of_the_vendor(self, eleven: VoiceProfile) -> None:
        assert eleven.speed is not None
        assert (eleven.speed.id, eleven.max_speed) == ("speed.elevenlabs_setting", 1.2)


def pinned_input(endpoint: str) -> dict[str, Any]:
    """The input schema of an endpoint, read from the schemas fal-media pins."""
    pinned = FAL_SCHEMAS / (endpoint.replace("/", "__") + ".openapi.json")
    schemas = json.loads(pinned.read_text(encoding="utf-8"))["components"]["schemas"]
    (body,) = (schema for name, schema in schemas.items() if name.endswith("Input"))
    return dict(body)


def pinned_input_properties(endpoint: str) -> set[str]:
    """The names of the input fields of an endpoint, read from the schema fal-media pins."""
    return set(pinned_input(endpoint)["properties"])


class TestSpeedRow:
    def test_a_voice_takes_a_speed_only_where_its_endpoint_has_a_speed_input(
        self, eleven: VoiceProfile
    ) -> None:
        has_input = "speed" in pinned_input_properties(eleven.endpoint)

        assert has_input or not eleven.takes_speed

    def test_eleven_v3_is_played_at_its_natural_tempo(self, eleven: VoiceProfile) -> None:
        assert (eleven.takes_speed, "speed" in pinned_input_properties(eleven.endpoint)) == (
            False,
            False,
        )

    def test_the_evidence_of_the_row_names_the_schema_that_is_pinned_now(
        self, eleven: VoiceProfile
    ) -> None:
        index = json.loads((FAL_SCHEMAS / "index.json").read_text(encoding="utf-8"))
        pinned = index["schemas"][eleven.endpoint]["body_sha256"]
        populations = [entry.population for entry in eleven.facts.facts["takes_speed"].evidence]

        assert any(pinned in population for population in populations)


TASKS = ["text_to_video", "image_to_video", "reference_to_video"]
# The tasks whose endpoint takes an aspect ratio of the plan; image-to-video follows its picture.
ASPECT_TASKS = ["text_to_video", "reference_to_video"]


class TestRequestAgainstThePinnedSchemas:
    """What the exporter writes for a generator is what the endpoint it is sent to accepts."""

    @staticmethod
    def schema_of(generator: GeneratorProfile, task: str) -> dict[str, Any]:
        return pinned_input(getattr(generator.endpoints, task))

    @pytest.mark.parametrize("task", TASKS)
    def test_every_field_written_is_a_field_of_the_endpoint(
        self, generator: GeneratorProfile, task: str
    ) -> None:
        shape = generator.request
        written = {"prompt", "resolution", "duration", *shape.fixed}
        if task == "reference_to_video":
            written |= {shape.references.of(kind) for kind in ("image", "video", "audio")}
        if task == "image_to_video":
            written |= {str(shape.first_frame), str(shape.last_frame)}
        for field in (shape.aspects.of(task), shape.audio_flag, shape.target_audio.of(task)):
            if field is not None:
                written.add(field)

        assert written - set(self.schema_of(generator, task)["properties"]) == set()

    @pytest.mark.parametrize("task", TASKS)
    def test_every_field_the_endpoint_requires_is_written(
        self, generator: GeneratorProfile, task: str
    ) -> None:
        required = set(self.schema_of(generator, task).get("required", []))
        written = {"prompt", *generator.request.fixed}
        if task == "image_to_video":
            written.add(str(generator.request.first_frame))

        assert required <= written

    @pytest.mark.parametrize("task", TASKS)
    def test_a_field_the_profile_leaves_out_is_a_field_the_endpoint_lacks(
        self, generator: GeneratorProfile, task: str
    ) -> None:
        properties = self.schema_of(generator, task)["properties"]
        shape = generator.request

        # An aspect ratio the endpoint pins to one constant is set by the endpoint, so none is sent.
        free_ratio = "aspect_ratio" in properties and "const" not in properties["aspect_ratio"]
        assert ("generate_audio" in properties) == (shape.audio_flag == "generate_audio")
        assert free_ratio == (shape.aspects.of(task) == "aspect_ratio")
        assert ("target_audio_url" in properties) == (
            shape.target_audio.of(task) == "target_audio_url"
        )

    @pytest.mark.parametrize("task", TASKS)
    def test_every_tier_of_the_profile_is_spelled_as_the_endpoint_lists_it(
        self, generator: GeneratorProfile, task: str
    ) -> None:
        listed = self.schema_of(generator, task)["properties"]["resolution"]["enum"]

        assert [generator.request.spelled_tier(tier) for tier in generator.resolutions] == [
            tier for tier in listed if tier.lower() in generator.resolutions
        ]

    @pytest.mark.parametrize("task", ASPECT_TASKS)
    def test_every_aspect_ratio_of_the_profile_is_one_the_endpoint_lists(
        self, generator: GeneratorProfile, task: str
    ) -> None:
        field = generator.request.aspects.of(task)
        assert field is not None
        listed = self.schema_of(generator, task)["properties"][field]["enum"]

        assert set(generator.aspect_ratios) <= set(listed)

    @pytest.mark.parametrize("task", TASKS)
    def test_every_clip_length_of_the_window_is_one_the_endpoint_takes_in_the_form_of_the_row(
        self, generator: GeneratorProfile, task: str
    ) -> None:
        duration = self.schema_of(generator, task)["properties"]["duration"]
        window = generator.clip_window
        seconds = range(int(window.low), int(window.high) + 1)

        if generator.request.duration.value == "text":
            assert {str(each) for each in seconds} <= set(duration["enum"])
        else:
            # A plan asks for whole seconds, so a field of integers takes them as numbers too.
            assert duration["type"] in {"number", "integer"}
            assert duration["minimum"] <= window.low
            assert window.high <= duration["maximum"]

    def test_the_prompt_names_a_reference_the_way_the_page_of_the_endpoint_does(
        self, generator: GeneratorProfile
    ) -> None:
        token = generator.request.token_of("Image", 1)

        assert (
            token
            == {"seedance-2.5": "@Image1", "h3-max": "Image 1", "h3": "Image 1"}[generator.name]
        )


class TestH3Max:
    def test_the_clip_window_is_the_one_every_input_of_the_endpoints_takes(
        self, h3: GeneratorProfile
    ) -> None:
        assert h3.clip_window == Band(2, 15)

    def test_the_three_tasks_have_an_endpoint_each(self, h3: GeneratorProfile) -> None:
        assert (
            h3.endpoints.text_to_video,
            h3.endpoints.image_to_video,
            h3.endpoints.reference_to_video,
        ) == (
            "minimax/h3-max/text-to-video",
            "minimax/h3-max/image-to-video",
            "minimax/h3-max/reference-to-video",
        )

    def test_a_request_is_written_the_way_the_endpoints_ask(self, h3: GeneratorProfile) -> None:
        shape = h3.request

        assert (shape.token, shape.duration.value, shape.tier, shape.audio_flag) == (
            "{kind} {n}",
            "number",
            "{short}P",
            None,
        )
        assert dict(shape.fixed) == {"prompt_expansion_mode": "disabled"}

    def test_the_tiers_and_ratios_are_the_ones_of_the_endpoints(self, h3: GeneratorProfile) -> None:
        assert h3.resolutions == ("480p", "768p", "1080p")
        assert h3.aspect_ratios == ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")

    def test_the_references_are_twelve_files_in_all_and_no_kind_runs_over_the_guide(
        self, h3: GeneratorProfile
    ) -> None:
        assert h3.reference_counts == ReferenceCounts(images=9, videos=3, audios=3, files=12)

    def test_a_voice_or_a_video_reference_runs_two_to_fifteen_seconds(
        self, h3: GeneratorProfile
    ) -> None:
        assert (h3.audio_min_s, h3.lipsync_cap_s) == (2, 15)
        assert 2 <= h3.continuation_tail_s <= 15

    def test_a_voice_reference_needs_a_picture_or_a_video_beside_it(
        self, h3: GeneratorProfile
    ) -> None:
        assert h3.audio_needs_reference is True

    def test_a_first_frame_goes_in_image_url_and_the_canvas_follows_it(
        self, h3: GeneratorProfile
    ) -> None:
        shape = h3.request

        assert (shape.first_frame, shape.aspects.of("image_to_video")) == ("image_url", None)

    def test_a_last_frame_goes_in_end_image_url(self, h3: GeneratorProfile) -> None:
        assert h3.request.last_frame == "end_image_url"

    def test_a_song_or_a_voice_goes_in_target_audio_url_of_two_endpoints(
        self, h3: GeneratorProfile
    ) -> None:
        target = h3.request.target_audio

        assert [target.of(task) for task in TASKS] == ["target_audio_url", "target_audio_url", None]

    def test_the_shortest_target_audio_is_the_one_the_schema_states(
        self, h3: GeneratorProfile
    ) -> None:
        description = pinned_input(h3.endpoints.image_to_video)["properties"]["target_audio_url"][
            "description"
        ]

        assert f"at least {h3.target_audio_min_s:g} seconds" in description

    def test_no_lip_sync_is_planned_and_the_row_stays_open_to_a_probe(
        self, h3: GeneratorProfile
    ) -> None:
        evidence = h3.facts.facts["speech_audio"].evidence

        assert h3.speech_audio is False
        assert [entry.source for entry in evidence if entry.verified_on is None] == [
            "plugin open question, 2026-10-31"
        ]

    def test_a_shot_holds_one_set_up_whatever_its_length(self, h3: GeneratorProfile) -> None:
        assert h3.internal_cut_min_s is None

    def test_a_take_runs_longer_than_asked_by_the_frames_measured(
        self, h3: GeneratorProfile
    ) -> None:
        assert h3.output_lengths == (
            OutputLength(4, 107),
            OutputLength(5, 124),
            OutputLength(6, 158),
        )
        assert [round(h3.output_s(asked) or 0, 2) for asked in (4, 5, 6)] == [4.46, 5.17, 6.58]

    def test_the_lengths_are_frame_counts_and_the_longer_audio_stream_is_only_a_note(
        self, h3: GeneratorProfile
    ) -> None:
        measured = h3.facts.facts["output_lengths"].evidence[0]

        assert (measured.kind.value, measured.verified_on) == ("measured", date(2026, 11, 2))
        assert "107, 124 and 158 frames" in (measured.note or "")
        assert "4.48, 5.184 and 6.592" in (measured.note or "")

    def test_a_take_comes_with_an_aac_track_at_32_khz_in_stereo(self, h3: GeneratorProfile) -> None:
        assert h3.output_audio == OutputAudio("aac", 32000, 2)

    def test_a_768p_take_at_9_16_is_768_by_1344_not_the_size_the_ratio_gives(
        self, h3: GeneratorProfile
    ) -> None:
        measured = h3.facts.facts["output_sizes"].evidence[0]

        assert h3.size_of("768p", "9:16") == OutputSize("768p", "9:16", 768, 1344)
        assert (measured.kind.value, measured.n) == ("measured", 28)
        assert h3.size_of("480p", "9:16") is None

    def test_the_odd_size_of_an_image_to_video_take_is_a_measured_note_not_a_tier(
        self, h3: GeneratorProfile
    ) -> None:
        notes = [
            entry.note or ""
            for entry in h3.facts.facts["frame_size"].evidence
            if entry.kind.value == "measured"
        ]

        assert any("1928 by 1076" in note for note in notes)

    def test_the_frame_rate_is_a_vendor_statement_and_stays_open_for_the_other_tiers(
        self, h3: GeneratorProfile
    ) -> None:
        kinds = [
            (entry.kind.value, entry.verified_on is None)
            for entry in (h3.facts.facts["output_fps"].evidence)
        ]

        assert h3.output_fps == 24
        assert ("vendor", False) in kinds
        assert ("theory", True) in kinds

    def test_the_likeness_row_says_nothing_is_known_and_to_probe_first(
        self, h3: GeneratorProfile
    ) -> None:
        notes = [entry.note or "" for entry in h3.facts.facts["likeness_filter"].evidence]

        assert notes[0].startswith("no page read on 2026-10-31 states a policy")
        assert any("first shot with a person goes alone as a probe" in note for note in notes)

    def test_the_lip_sync_budget_it_links_is_the_one_bound_to_seedance(
        self, h3: GeneratorProfile, seedance: GeneratorProfile
    ) -> None:
        # The link is inert while speech_audio is false; the budget rule is not bound to h3-max.
        assert h3.lipsync_words == seedance.lipsync_words


class TestPlainH3:
    """The base model of H3 Max: its own window, tiers and endpoints, and the request of H3 Max."""

    def test_the_clip_window_is_the_whole_seconds_every_endpoint_takes(
        self, plain_h3: GeneratorProfile
    ) -> None:
        durations = [
            pinned_input(getattr(plain_h3.endpoints, task))["properties"]["duration"]
            for task in TASKS
        ]

        assert plain_h3.clip_window == Band(5, 15)
        assert {(each["type"], each["minimum"], each["maximum"]) for each in durations} == {
            ("integer", 5, 15)
        }

    def test_the_three_tasks_have_an_endpoint_each(self, plain_h3: GeneratorProfile) -> None:
        assert (
            plain_h3.endpoints.text_to_video,
            plain_h3.endpoints.image_to_video,
            plain_h3.endpoints.reference_to_video,
        ) == (
            "minimax/h3/text-to-video",
            "minimax/h3/image-to-video",
            "minimax/h3/reference-to-video",
        )

    @pytest.mark.parametrize("task", TASKS)
    def test_the_tiers_are_the_native_ones_and_the_upscales_stay_out(
        self, plain_h3: GeneratorProfile, task: str
    ) -> None:
        listed = pinned_input(getattr(plain_h3.endpoints, task))["properties"]["resolution"]
        spelled = {plain_h3.request.spelled_tier(tier) for tier in plain_h3.resolutions}

        assert plain_h3.resolutions == ("480p", "768p")
        assert (set(listed["enum"]) - spelled, listed["default"]) == ({"2K", "4K"}, "2K")

    def test_a_request_is_written_as_for_h3_max(
        self, plain_h3: GeneratorProfile, h3: GeneratorProfile
    ) -> None:
        assert plain_h3.request == h3.request

    def test_the_references_are_the_most_each_list_of_the_schema_holds(
        self, plain_h3: GeneratorProfile
    ) -> None:
        properties = pinned_input(plain_h3.endpoints.reference_to_video)["properties"]
        images, videos, audios = (
            properties[plain_h3.request.references.of(kind)]["maxItems"]
            for kind in ("image", "video", "audio")
        )

        assert plain_h3.reference_counts == ReferenceCounts(images, videos, audios, files=12)
        assert "add up to at most 12 files" in properties["reference_image_urls"]["description"]

    def test_the_shortest_target_audio_is_the_one_the_schema_states(
        self, plain_h3: GeneratorProfile
    ) -> None:
        description = pinned_input(plain_h3.endpoints.image_to_video)["properties"][
            "target_audio_url"
        ]["description"]

        assert f"at least {plain_h3.target_audio_min_s:g} seconds" in description

    def test_no_take_was_measured_so_the_output_rows_stay_open(
        self, plain_h3: GeneratorProfile
    ) -> None:
        rows = [
            plain_h3.facts.facts[row] for row in ("output_lengths", "output_audio", "output_sizes")
        ]

        assert (plain_h3.output_lengths, plain_h3.output_audio, plain_h3.output_sizes) == (
            None,
            None,
            None,
        )
        assert [[entry.verified_on for entry in row.evidence] for row in rows] == [[None]] * 3

    def test_every_schema_it_cites_is_the_one_pinned_now(self, plain_h3: GeneratorProfile) -> None:
        index = json.loads((FAL_SCHEMAS / "index.json").read_text(encoding="utf-8"))["schemas"]
        pinned = {each["url"]: each["body_sha256"] for each in index.values()}
        cited = [
            entry
            for _, entries in plain_h3.facts.rows()
            for entry in entries
            if entry.source in pinned
        ]

        assert len(cited) > 1
        assert [
            entry.source for entry in cited if pinned[entry.source] not in entry.population
        ] == []

    def test_the_prices_it_quotes_are_the_ones_fal_media_holds(
        self, plain_h3: GeneratorProfile
    ) -> None:
        models = json.loads((FAL_SCHEMAS.parent / "models.json").read_text(encoding="utf-8"))
        facts = models["models"]["h3"]["facts"]
        rates = [facts[f"usd_per_second.{tier}"]["value"] for tier in ("480P", "768P", "2K", "4K")]
        notes = [entry.note or "" for entry in plain_h3.facts.facts["pricing"].evidence]

        assert any(f"{', '.join(map(str, rates[:3]))} and {rates[3]} dollars" in n for n in notes)
        assert any(
            f"first {facts['reference_images_free']['value']} reference images are free" in note
            and f"costs {facts['usd_per_extra_reference_image']['value']} dollars" in note
            for note in notes
        )

    def test_no_skill_offers_it_so_a_brief_gets_it_only_by_naming_it(self) -> None:
        skills = Path(__file__).resolve().parents[1] / "skills"
        offering = [path.name for path in skills.rglob("*.md") if "h3@1" in path.read_text("utf-8")]

        assert offering == []


class TestEveryGenerator:
    def test_the_voice_cap_covers_the_longest_clip(self, generator: GeneratorProfile) -> None:
        assert generator.lipsync_cap_s >= generator.clip_window.high

    def test_no_kind_of_reference_is_allowed_more_often_than_all_files_together(
        self, generator: GeneratorProfile
    ) -> None:
        counts = generator.reference_counts

        assert max(counts.images, counts.videos, counts.audios) <= counts.files

    def test_a_voice_reference_is_never_shorter_than_the_vendor_minimum_lets_speak(
        self, generator: GeneratorProfile
    ) -> None:
        assert 0 < generator.audio_min_s < generator.lipsync_cap_s

    def test_the_prompt_of_a_video_names_every_part_the_composer_knows_once(
        self, generator: GeneratorProfile
    ) -> None:
        unsung = [part for part in generator.prompt_parts if part not in SUNG]

        assert sorted(unsung) == sorted(set(VideoPart) - FRAME_ONLY_PARTS - SUNG)

    def test_a_shot_on_a_first_frame_is_prompted_by_a_look_line_and_the_motion(
        self, generator: GeneratorProfile
    ) -> None:
        assert tuple(part for part in generator.prompt_parts_on_frame if part not in SUNG) == (
            VideoPart.CAST,
            VideoPart.START_STATE,
            VideoPart.ACTION,
            VideoPart.CAMERA,
            VideoPart.AUDIO,
            VideoPart.END_STATE,
        )

    def test_the_size_of_a_prop_follows_the_props_and_a_first_frame_carries_it_instead(
        self, generator: GeneratorProfile
    ) -> None:
        parts = generator.prompt_parts
        assert parts[parts.index(VideoPart.PROPS) + 1] is VideoPart.SCALE
        assert VideoPart.SCALE not in generator.prompt_parts_on_frame

    def test_the_row_of_the_prompt_says_the_size_sentence_is_untested_on_the_generator(
        self, generator: GeneratorProfile
    ) -> None:
        entries = dict(generator.facts.rows())["prompt_parts"]

        sized = [
            entry
            for entry in entries
            if "size" in (entry.note or "") and "UNTESTED" in (entry.note or "")
        ]

        assert [(entry.kind.value, entry.verified_on) for entry in sized] == [("theory", None)]

    def test_the_motion_only_parts_keep_the_order_of_the_full_prompt(
        self, generator: GeneratorProfile
    ) -> None:
        full = [part for part in generator.prompt_parts if part in generator.prompt_parts_on_frame]
        short = [part for part in generator.prompt_parts_on_frame if part in generator.prompt_parts]

        assert full == short

    def test_the_look_line_comes_first_as_the_people_come_before_the_action_in_the_full_prompt(
        self, generator: GeneratorProfile
    ) -> None:
        assert generator.prompt_parts_on_frame[0] is VideoPart.CAST
        assert VideoPart.CAST not in generator.prompt_parts

    def test_the_row_cites_the_guides_and_the_film_and_says_the_cure_is_untested(
        self, generator: GeneratorProfile
    ) -> None:
        entries = dict(generator.facts.rows())["prompt_parts_on_frame"]
        sources = {entry.source for entry in entries}
        measured = [entry for entry in entries if entry.kind.value == "measured"]
        untested = [entry for entry in entries if entry.verified_on is None]

        assert {
            "https://fal.ai/learn/devs/minimax-h3-prompting-guide",
            "https://kling.ai/quickstart/image-to-video-guide",
            "https://fal.ai/learn/devs/kling-o1-prompt-guide",
            "https://invideo.io/faq/how-do-you-write-ai-video-prompts-differently-for-runway/",
        } <= sources
        assert [entry.n for entry in measured] == [8, 14]
        assert [("UNTESTED" in (entry.note or "")) for entry in untested] == [True, True]

    def test_the_row_records_the_case_of_the_look_line_as_one_film_and_its_cure_as_untested(
        self, generator: GeneratorProfile
    ) -> None:
        entries = dict(generator.facts.rows())["prompt_parts_on_frame"]
        case = [entry for entry in entries if entry.n == 14]
        cure = [entry for entry in entries if "look line" in (entry.note or "")]

        assert [(entry.kind.value, entry.verified_on) for entry in case] == [
            ("measured", date(2026, 11, 1))
        ]
        assert "one film" in case[0].source
        assert [(entry.kind.value, entry.verified_on) for entry in cure] == [
            ("definition", date(2026, 11, 2)),
            ("theory", None),
        ]
        assert "UNTESTED" in (cure[1].note or "")

    def test_a_generator_that_takes_the_song_says_how_a_face_sings_after_the_audio(
        self, singer: GeneratorProfile
    ) -> None:
        for parts in (singer.prompt_parts, singer.prompt_parts_on_frame):
            assert parts[parts.index(VideoPart.AUDIO) + 1 :] == (
                VideoPart.SINGING,
                VideoPart.END_STATE,
            )

    def test_the_rows_of_the_singing_sentences_say_they_are_untested(
        self, singer: GeneratorProfile
    ) -> None:
        rows = dict(singer.facts.rows())
        sung = [
            (name, entry.kind.value, entry.verified_on)
            for name in ("prompt_parts", "prompt_parts_on_frame")
            for entry in rows[name]
            if "singing" in (entry.note or "")
        ]

        assert sung == [
            ("prompt_parts", "definition", date(2026, 11, 5)),
            ("prompt_parts", "theory", None),
            ("prompt_parts_on_frame", "definition", date(2026, 11, 5)),
        ]
        assert "UNTESTED" in (rows["prompt_parts"][-1].note or "")

    def test_a_scene_may_hold_a_longest_clip(self, generator: GeneratorProfile) -> None:
        assert generator.scene_limit_s >= generator.clip_window.high

    def test_the_camera_is_directed_in_the_prompt(self, generator: GeneratorProfile) -> None:
        assert generator.camera_slot.value == "text"

    def test_the_ratios_of_a_video_can_be_drawn_as_plates(
        self, generator: GeneratorProfile, banana: ImageProfile
    ) -> None:
        assert set(generator.aspect_ratios) <= set(banana.aspect_ratios)

    def test_the_frame_rate_is_24_on_fal(self, generator: GeneratorProfile) -> None:
        assert generator.output_fps == 24


class TestNumbers:
    def test_the_clip_window_is_the_one_of_the_vendor(self, seedance: GeneratorProfile) -> None:
        assert seedance.clip_window == Band(4, 30)

    @pytest.mark.parametrize(("shot_s", "beats"), [(10, 2), (20, 5), (30, 7)])
    def test_the_beat_price_gives_the_ceilings_of_the_doctrine(
        self, seedance: GeneratorProfile, shot_s: int, beats: int
    ) -> None:
        assert int(shot_s // seedance.beat_price_s) == beats

    def test_two_short_links_can_reach_the_arc_floor(self, seedance: GeneratorProfile) -> None:
        assert 2 * seedance.arc_link_max_s >= seedance.arc_floor_s

    def test_a_cut_inside_one_generation_starts_where_the_arc_floor_does(
        self, seedance: GeneratorProfile
    ) -> None:
        assert seedance.internal_cut_min_s == seedance.arc_floor_s

    def test_the_voice_cap_covers_the_longest_clip(self, seedance: GeneratorProfile) -> None:
        assert seedance.lipsync_cap_s >= seedance.clip_window.high

    def test_the_tail_of_a_continuation_is_shorter_than_the_shortest_clip(
        self, seedance: GeneratorProfile
    ) -> None:
        assert seedance.continuation_tail_s < seedance.clip_window.low

    def test_a_scene_may_hold_a_longest_clip(self, seedance: GeneratorProfile) -> None:
        assert seedance.scene_limit_s >= seedance.clip_window.high

    def test_the_camera_is_directed_in_the_prompt(self, seedance: GeneratorProfile) -> None:
        assert seedance.camera_slot.value == "text"

    def test_the_three_tasks_of_the_video_model_have_an_endpoint_each(
        self, seedance: GeneratorProfile
    ) -> None:
        assert seedance.endpoints.reference_to_video == "bytedance/seedance-2.5/reference-to-video"
        assert seedance.endpoints.text_to_video == "bytedance/seedance-2.5/text-to-video"
        assert seedance.endpoints.image_to_video == "bytedance/seedance-2.5/image-to-video"

    def test_the_video_model_runs_at_24_frames_a_second_on_fal(
        self, seedance: GeneratorProfile
    ) -> None:
        assert seedance.output_fps == 24

    def test_no_kind_of_reference_is_allowed_more_often_than_all_files_together(
        self, seedance: GeneratorProfile
    ) -> None:
        counts = seedance.reference_counts

        assert max(counts.images, counts.videos, counts.audios) <= counts.files

    def test_a_voice_reference_is_never_shorter_than_the_vendor_minimum_lets_speak(
        self, seedance: GeneratorProfile
    ) -> None:
        assert 0 < seedance.audio_min_s < seedance.lipsync_cap_s

    def test_a_voice_reference_needs_a_picture_or_a_video_beside_it(
        self, seedance: GeneratorProfile
    ) -> None:
        assert seedance.audio_needs_reference is True

    def test_a_first_frame_goes_in_image_url_and_no_aspect_ratio_is_sent_with_it(
        self, seedance: GeneratorProfile
    ) -> None:
        shape = seedance.request

        assert (shape.first_frame, shape.aspects.of("image_to_video")) == ("image_url", None)

    def test_a_last_frame_goes_in_end_image_url(self, seedance: GeneratorProfile) -> None:
        assert seedance.request.last_frame == "end_image_url"

    def test_no_endpoint_takes_a_song_or_a_voice_so_there_is_no_shortest_clip(
        self, seedance: GeneratorProfile
    ) -> None:
        target = seedance.request.target_audio

        assert [target.of(task) for task in TASKS] == [None, None, None]
        assert seedance.target_audio_min_s is None

    def test_no_take_was_measured_so_the_output_rows_stay_open(
        self, seedance: GeneratorProfile
    ) -> None:
        rows = [
            seedance.facts.facts[row] for row in ("output_lengths", "output_audio", "output_sizes")
        ]

        assert (seedance.output_lengths, seedance.output_audio, seedance.output_sizes) == (
            None,
            None,
            None,
        )
        assert [[entry.verified_on for entry in row.evidence] for row in rows] == [[None]] * 3

    def test_the_prompt_of_a_video_names_every_part_the_composer_knows_once(
        self, seedance: GeneratorProfile
    ) -> None:
        assert sorted(seedance.prompt_parts) == sorted(set(VideoPart) - FRAME_ONLY_PARTS - SUNG)

    def test_a_generator_that_takes_no_song_is_never_told_how_a_face_sings(
        self, seedance: GeneratorProfile
    ) -> None:
        assert not SUNG & {*seedance.prompt_parts, *seedance.prompt_parts_on_frame}

    def test_a_plate_is_drawn_at_two_k_in_the_ratios_a_video_can_use(
        self, banana: ImageProfile, seedance: GeneratorProfile
    ) -> None:
        assert banana.plate_resolution == "2K"
        assert set(seedance.aspect_ratios) <= set(banana.aspect_ratios)

    def test_the_picture_model_has_a_generate_and_an_edit_endpoint(
        self, banana: ImageProfile
    ) -> None:
        assert (banana.endpoints.generate, banana.endpoints.edit) == (
            "fal-ai/nano-banana-pro",
            "fal-ai/nano-banana-pro/edit",
        )

    def test_a_plate_asks_for_its_inputs_brief_scale_framing_backdrop_identity_style_and_light(
        self, banana: ImageProfile
    ) -> None:
        assert banana.prompt_parts == (
            ImagePart.INPUTS,
            ImagePart.BRIEF,
            ImagePart.SCALE,
            ImagePart.FRAMING,
            ImagePart.BACKDROP,
            ImagePart.IDENTITY,
            ImagePart.STYLE,
            ImagePart.LIGHT,
        )

    def test_the_row_of_the_plate_prompt_cites_the_paper_and_says_the_size_sentence_is_untested(
        self, banana: ImageProfile
    ) -> None:
        entries = dict(banana.facts.rows())["prompt_parts"]
        paper = [entry for entry in entries if entry.source == "https://arxiv.org/abs/2609.00525"]

        assert [(entry.kind.value, entry.n) for entry in paper] == [("community", None)]
        assert any(
            entry.verified_on is None and "UNTESTED" in (entry.note or "") for entry in entries
        )

    def test_the_row_of_the_plate_prompt_says_the_backdrop_sentence_is_untested_on_the_model(
        self, banana: ImageProfile
    ) -> None:
        entries = dict(banana.facts.rows())["prompt_parts"]

        backdrop = [entry for entry in entries if "background" in (entry.note or "")]

        assert [(entry.kind.value, entry.verified_on) for entry in backdrop] == [("theory", None)]
        assert "UNTESTED" in (backdrop[0].note or "")

    def test_the_prompt_of_a_plate_names_every_part_the_composer_knows_once(
        self, banana: ImageProfile
    ) -> None:
        assert sorted(banana.prompt_parts) == sorted(ImagePart)

    def test_the_music_model_composes_from_three_seconds_to_ten_minutes(
        self, music: MusicProfile
    ) -> None:
        assert music.length_s == Band(3, 600)

    def test_a_cue_asks_for_its_intent_then_its_tone_then_its_intensity(
        self, music: MusicProfile
    ) -> None:
        assert music.prompt_parts == (MusicPart.INTENT, MusicPart.TONE, MusicPart.INTENSITY)

    def test_the_voice_has_the_fal_endpoint_and_a_voice_to_fall_back_on(
        self, eleven: VoiceProfile
    ) -> None:
        assert (eleven.endpoint, eleven.default_voice) == (
            "fal-ai/elevenlabs/tts/eleven-v3",
            "Rachel",
        )

    def test_the_generator_speaks_and_the_voice_takes_no_ssml(
        self, seedance: GeneratorProfile, eleven: VoiceProfile
    ) -> None:
        assert (seedance.speech_audio, eleven.ssml_breaks, eleven.tags_per_segment) == (
            True,
            False,
            Band(1, 3),
        )


class TestExamplesFit:
    """The generated example of the package contract is a piece the profiles have to accept."""

    def test_the_example_names_profiles_that_ship(
        self, shipped_profiles: Profiles, make_package: MakePackage
    ) -> None:
        brief = make_package().brief
        assert brief.generator_profile is not None
        assert brief.voice_profile is not None
        generator, _, generator_revision = brief.generator_profile.partition("@")
        voice, _, voice_revision = brief.voice_profile.partition("@")

        assert shipped_profiles.generator(generator, int(generator_revision)).ref == (
            brief.generator_profile
        )
        assert shipped_profiles.voice(voice, int(voice_revision)).ref == brief.voice_profile

    def test_the_example_names_the_picture_and_music_models_that_ship(
        self, shipped_profiles: Profiles, make_package: MakePackage
    ) -> None:
        brief = make_package().brief

        assert brief.image_profile == shipped_profiles.image("nano-banana-pro", 1).ref
        assert brief.music_profile == shipped_profiles.musics[0].ref

    def test_the_frame_of_the_example_is_one_every_model_can_make(
        self,
        seedance: GeneratorProfile,
        banana: ImageProfile,
        make_package: MakePackage,
    ) -> None:
        brief = make_package().brief

        assert brief.aspect_ratio in seedance.aspect_ratios
        assert brief.aspect_ratio in banana.aspect_ratios
        assert brief.resolution in seedance.resolutions

    def test_every_music_cue_of_the_example_is_a_length_the_music_model_makes(
        self, music: MusicProfile, make_package: MakePackage
    ) -> None:
        spans = [
            cue.range_s.end_s - cue.range_s.start_s
            for cue in make_package().audio_cues
            if cue.kind is CueKind.MUSIC and cue.range_s is not None
        ]

        assert spans == [16]
        assert all(music.length_s.contains(span) for span in spans)

    def test_every_shot_of_the_example_fits_the_clip_window(
        self, seedance: GeneratorProfile, make_package: MakePackage
    ) -> None:
        lengths = [shot.planned_s for shot in make_package().shots]

        assert all(seedance.clip_window.contains(length) for length in lengths)


class TestEvidence(EvidenceHygiene):
    @pytest.fixture
    def rows(self, shipped_profiles: Profiles) -> Rows:
        return list(shipped_profiles.rows())

    @pytest.fixture
    def statements(self, shipped_profiles: Profiles) -> list[str]:
        profiles = shipped_profiles.every()
        return [fact.what for profile in profiles for fact in profile.facts.facts.values()] + [
            profile.what for profile in profiles
        ]

    def test_the_narration_writer_prompt_is_not_called_russian(self, rows: Rows) -> None:
        # The prompt is English apart from two short blocks; the evidence says so.
        offenders = [
            row_id
            for row_id, entries in rows
            for entry in entries
            if "narration writer" in entry.population and " is Russian" in entry.population
        ]

        assert offenders == []


class TestFiles(FileHygiene):
    @pytest.fixture(params=sorted(DEFAULT_DIRECTORY.glob("*.json")), ids=lambda path: path.name)
    def data_file(self, request: pytest.FixtureRequest) -> Path:
        path: Path = request.param
        return path
