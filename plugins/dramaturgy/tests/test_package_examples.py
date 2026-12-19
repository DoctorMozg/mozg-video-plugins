"""The package examples: they fit the schema, hash their scripts truly and agree with the suite."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

Json = dict[str, Any]
PackageErrors = Callable[[object], list[str]]
SuiteExample = Callable[[str, str], Json]

EXAMPLES = ["harbour-morning", "kitchen-recap"]
HARBOUR_SHOTS = ["s01", "s02", "s03", "s04"]
# No example has a lip-sync shot, a song, a supplied script, a cue file (the exporter would need
# the file on disk), a change of clothes or a build anchor; a short piece has no act or plant, and
# every shot shows its whole take, so none asks for a longer take, reuses one or syncs to a song.
# Nobody cuts a face sheet into views or turns a face other than the way the facing implies; the
# exporter's tests give the heights, prop sizes and hidden faces in documents of their own.
# The pictures are in colour, the default, and the waiver is one that names nobody, so no
# example says either. No example names a premise break or a scope, or opens a take on the end
# of another, since no tool reads them yet; nor do they write the sound and story fields of 0.11,
# or the key shots, register and lyric file of 0.12. Neither is an episode of a series, so none
# writes the series fields of 0.13, the state ends and dropped anchors of 0.14 or the library items
# and voice files of 0.15. Neither draws a view of a place or holds a subject in a holder, so the
# views, the holders, the cleared positions and the fills of 0.16 are unwritten, and no song has
# hits, and neither names search words, which 0.17 added to the brief. None keeps a thing out of
# a picture or holds a note of the owner, which 0.18 added. No example records a measured voice.
# Neither is an ad, so the call to action, legal lines, brand, versions, product, packshot and
# brand logo of 0.24 are unwritten.
UNWRITTEN_FIELDS = {
    "brief.call_to_action",
    "brief.call_to_action.text",
    "brief.call_to_action.link",
    "brief.legal",
    "brief.legal[].id",
    "brief.legal[].text",
    "brief.brand",
    "brief.brand.name",
    "brief.brand.logo",
    "brief.brand.colours",
    "brief.brand.font",
    "brief.brand.clear_zone",
    "brief.versions",
    "brief.versions[].id",
    "brief.versions[].runtime_s",
    "brief.aspects",
    "props[].product",
    "shots[].packshot",
    "shots[].engine",
    "shots[].animation",
    "shots[].animation.technique",
    "characters[].rig",
    "characters[].rig.palette",
    "characters[].rig.mouths",
    "versions",
    "versions[].id",
    "versions[].shots",
    "versions[].shots[].shot_id",
    "versions[].shots[].in_s",
    "versions[].shots[].out_s",
    "overlays[].legal_id",
    "overlays[].version",
    "overlays[].logo.brand",
    "narration[].measured_duration_s",
    "narration[].start_s",
    "tail.findings[].resolution",
    "tail.findings[].resolution.note",
    "tail.findings[].resolution.on",
    "tail.findings[].judged_sha256",
    "owner_notes",
    "owner_notes[].id",
    "owner_notes[].at",
    "owner_notes[].text",
    "owner_notes[].place_id",
    "owner_notes[].scene_id",
    "owner_notes[].shot_id",
    "locations[].keep_out",
    "locations[].keep_out[].what",
    "locations[].keep_out[].instead",
    "scenes[].keep_out",
    "scenes[].keep_out[].what",
    "scenes[].keep_out[].instead",
    "shots[].keep_out",
    "shots[].keep_out[].what",
    "shots[].keep_out[].instead",
    "assets[].place_view",
    "assets[].place_view.angle",
    "assets[].place_view.faces",
    "assets[].place_view.light",
    "assets[].place_view.plan_camera",
    "assets[].place_view.side",
    "assets[].place_view.size",
    "brief.song.hits_s",
    "shots[].fills",
    "shots[].fills.after",
    "shots[].fills.kind",
    "shots[].fills.seconds",
    "shots[].place_view",
    "shots[].positions[].by",
    "shots[].positions[].clears",
    "shots[].staging.subjects[].seen_in",
    "audio_cues[].file",
    "audio_cues[].library_id",
    "footage[].library_id",
    "characters[].voice.embedding",
    "characters[].voice.embedding.file",
    "characters[].voice.embedding.sha256",
    "characters[].voice.reference_line",
    "characters[].voice.reference_line.file",
    "characters[].voice.reference_line.sha256",
    "overlays[].logo",
    "overlays[].logo.fade",
    "overlays[].logo.fade.in_s",
    "overlays[].logo.fade.out_s",
    "overlays[].logo.library_id",
    "overlays[].logo.position",
    "overlays[].logo.size",
    "overlays[].template",
    "overlays[].template.fields",
    "overlays[].template.library_id",
    "characters[].identity_anchors.build",
    "characters[].looks",
    "characters[].looks[].id",
    "characters[].looks[].outfit",
    "characters[].looks[].hair",
    "shots[].looks",
    "shots[].speech_ref",
    "brief.wordless",
    "brief.keywords",
    "brief.allowances",
    "brief.allowances[].covers",
    "brief.allowances[].on",
    "brief.allowances[].rules",
    "brief.allowances[].words",
    "brief.palette",
    "brief.style_family",
    "brief.youngest_viewer_age",
    "brief.source_script",
    "brief.source_script.file",
    "brief.source_script.sha256",
    "brief.song",
    "brief.song.file",
    "brief.song.length_s",
    "brief.song.sections",
    "brief.song.sections[].name",
    "brief.song.sections[].start_s",
    "brief.song.sections[].silent",
    "brief.song.bpm",
    "brief.song.beats_per_bar",
    "brief.song.vocal_stem",
    "brief.song.vocal_stem.file",
    "brief.song.vocal_stem.sha256",
    "brief.song.vocal_activity",
    "brief.song.vocal_activity[].from_s",
    "brief.song.vocal_activity[].to_s",
    "brief.song.downbeats_s",
    "shots[].take_s",
    "shots[].take_from",
    "shots[].song_sync",
    "shots[].insert_over",
    "shots[].at_s",
    "shots[].insert_sound",
    "shots[].base_sync",
    "shots[].first_frame",
    "shots[].first_frame_source",
    "shots[].last_frame",
    "shots[].premise",
    "shots[].tracked[].scope",
    "locations[].light",
    "locations[].light[].source",
    "locations[].light[].side",
    "locations[].close_spec",
    "assets[].generated",
    "assets[].view",
    "shots[].staging.subjects[].turn",
    "shots[].staging.subjects[].face",
    "script.beats[].act",
    "script.beats[].plants",
    "script.beats[].pays_off",
    "shots[].event_s",
    "audio_cues[].bed",
    "shots[].key",
    "brief.register",
    "brief.song.lyrics_file",
    "brief.song.lyrics_file.file",
    "brief.song.lyrics_file.sha256",
    "brief.series",
    "brief.series.bible",
    "brief.series.bible_sha",
    "brief.series.episode",
    "brief.series.series_id",
    "brief.series.story_time",
    "brief.series.story_time.end",
    "brief.series.story_time.end.day",
    "brief.series.story_time.end.order",
    "brief.series.story_time.start",
    "brief.series.story_time.start.day",
    "brief.series.story_time.start.order",
    "assets[].plate_id",
    "series_delta",
    "series_delta.exits",
    "series_delta.exits[].at",
    "series_delta.exits[].fact",
    "series_delta.exits[].status",
    "series_delta.exits[].subject",
    "series_delta.facts_established",
    "series_delta.facts_established[].at",
    "series_delta.facts_established[].fact",
    "series_delta.facts_superseded",
    "series_delta.facts_superseded[].at",
    "series_delta.facts_superseded[].by",
    "series_delta.facts_superseded[].fact",
    "series_delta.loops_closed",
    "series_delta.loops_closed[].at",
    "series_delta.loops_closed[].loop",
    "series_delta.loops_opened",
    "series_delta.loops_opened[].at",
    "series_delta.loops_opened[].loop",
    "series_delta.loops_opened[].text",
    "series_delta.loops_opened[].weight",
    "series_delta.loops_opened[].window",
    "series_delta.loops_opened[].window.first",
    "series_delta.loops_opened[].window.last",
    "series_delta.returns",
    "series_delta.returns[].at",
    "series_delta.returns[].fact",
    "series_delta.returns[].subject",
    "series_delta.secrets_revealed",
    "series_delta.secrets_revealed[].at",
    "series_delta.secrets_revealed[].secret",
    "series_delta.secrets_revealed[].to",
    "series_delta.states_started",
    "series_delta.states_started[].at",
    "series_delta.states_started[].changes",
    "series_delta.states_started[].changes.base_expression",
    "series_delta.states_started[].changes.build",
    "series_delta.states_started[].changes.condition",
    "series_delta.states_started[].changes.drops",
    "series_delta.states_started[].changes.hair",
    "series_delta.states_started[].changes.marks",
    "series_delta.states_started[].changes.outfit",
    "series_delta.states_started[].parent",
    "series_delta.states_started[].plate",
    "series_delta.states_started[].reason",
    "series_delta.states_started[].state",
    "series_delta.states_started[].subject",
    "series_delta.states_started[].until",
    "series_delta.states_started[].until.day",
    "series_delta.states_started[].until.order",
    "tail.canon",
    "tail.canon.at",
    "tail.canon.bible_sha",
    "tail.canon.script_sha256",
}
SHARED_SHOT_FIELDS = (
    "scene_id",
    "order",
    "origin",
    "planned_s",
    "audio_content",
    "criticality",
    "fallback",
    "continuity_from",
)


def schema_paths(schema: Json) -> set[str]:
    """Dotted path of every property the schema names; a list adds `[]` to the path."""
    definitions = schema["$defs"]
    found: set[str] = set()

    def walk(node: Json, prefix: str) -> None:
        while "$ref" in node:
            node = definitions[node["$ref"].removeprefix("#/$defs/")]
        for name, child in node.get("properties", {}).items():
            path = f"{prefix}.{name}" if prefix else name
            found.add(path)
            walk(child, path)
        if "items" in node:
            walk(node["items"], f"{prefix}[]")

    walk(schema, "")
    return found


def document_paths(value: object, prefix: str = "") -> set[str]:
    """The same dotted paths, for the keys a document really has."""
    if isinstance(value, list):
        found: set[str] = set()
        for item in value:
            found |= document_paths(item, f"{prefix}[]")
        return found
    if not isinstance(value, dict):
        return set()
    found = set()
    for key, child in value.items():
        path = f"{prefix}.{key}" if prefix else key
        found.add(path)
        found |= document_paths(child, path)
    return found


def by_id(items: list[Json], key: str, wanted: str) -> Json:
    return next(item for item in items if item[key] == wanted)


def stated_by_the_skeleton(skeleton_shot: Json) -> Json:
    """The fields the skeleton states for a shot, under the names the package gives them."""
    stated = {key: skeleton_shot[key] for key in SHARED_SHOT_FIELDS if key in skeleton_shot}
    if "transition_in" in skeleton_shot:
        stated["transition"] = skeleton_shot["transition_in"]
    return stated


def reference_assets(package: Json, shot: Json) -> set[str]:
    """What a generated shot is drawn from: the plate of its location and its characters."""
    location = by_id(package["scenes"], "id", shot["scene_id"])["location_id"]
    subjects = {location, *shot.get("characters", [])}
    return {asset["id"] for asset in package["assets"] if asset.get("subject_id") in subjects}


def referenced_by(request: Json) -> set[str]:
    return {link.removeprefix("@ref:") for link in request["input"]["image_urls"]}


def asset_dependencies(package: Json) -> dict[str, set[str]]:
    return {asset["id"]: set(asset.get("depends_on", [])) for asset in package["assets"]}


def requested_dependencies(plan: Json) -> dict[str, set[str]]:
    return {
        request["links"]["asset_id"]: set(request.get("depends_on", []))
        for request in plan["requests"]
        if "asset_id" in request.get("links", {})
    }


def request_linked_to(plan: Json, key: str, value: str) -> Json:
    requests: list[Json] = plan["requests"]
    return next(request for request in requests if request.get("links", {}).get(key) == value)


class TestExamples:
    @pytest.mark.parametrize("name", EXAMPLES)
    def test_every_example_fits_the_schema(
        self, suite_example: SuiteExample, package_errors: PackageErrors, name: str
    ) -> None:
        assert package_errors(suite_example("production-package", name)) == []

    @pytest.mark.parametrize("name", EXAMPLES)
    def test_the_package_is_named_for_its_example_and_script(
        self, suite_example: SuiteExample, name: str
    ) -> None:
        package = suite_example("production-package", name)

        assert (package["package_id"], package["script"]["file"]) == (name, f"{name}.fountain")

    @pytest.mark.parametrize("name", EXAMPLES)
    def test_the_script_hash_and_word_count_are_those_of_the_file(
        self, suite_example: SuiteExample, examples_dir: Path, name: str
    ) -> None:
        script = suite_example("production-package", name)["script"]
        data = (examples_dir / script["file"]).read_bytes()

        assert (script["sha256"], script["words"]) == (
            hashlib.sha256(data).hexdigest(),
            len(data.decode("utf-8").split()),
        )

    def test_together_they_write_every_field_the_schema_names_but_the_listed(
        self, package_schema: Json, harbour: Json, kitchen: Json
    ) -> None:
        written = document_paths(harbour) | document_paths(kitchen)

        assert schema_paths(package_schema) - written == UNWRITTEN_FIELDS

    @pytest.mark.parametrize("record_field", ["spec", "lighting"])
    def test_the_location_plate_repeats_its_location_word_for_word(
        self, harbour: Json, record_field: str
    ) -> None:
        plate = by_id(harbour["assets"], "id", "harbour-plate")
        location = by_id(harbour["locations"], "id", plate["subject_id"])

        assert location[record_field].casefold() in plate["brief"].casefold()


class TestHarbourAgainstTheSkeleton:
    def test_both_documents_name_the_same_package(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        skeleton = suite_example("assembly-manifest", "generated-skeleton")

        assert skeleton["sources"]["package_id"] == harbour["package_id"]

    @pytest.mark.parametrize("shot_id", HARBOUR_SHOTS)
    def test_a_shot_says_what_the_skeleton_states_of_it(
        self, harbour: Json, suite_example: SuiteExample, shot_id: str
    ) -> None:
        skeleton = suite_example("assembly-manifest", "generated-skeleton")
        stated = stated_by_the_skeleton(by_id(skeleton["shots"], "shot_id", shot_id))
        shot = by_id(harbour["shots"], "id", shot_id)

        assert {key: shot.get(key) for key in stated} == stated

    def test_the_voice_stem_is_the_narration_line(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        skeleton = suite_example("assembly-manifest", "generated-skeleton")
        line = harbour["narration"][0]
        stem = by_id(skeleton["stems"], "stem_id", line["id"])

        assert (stem["kind"], stem["shot_id"], stem["duration_s"], stem["voice"]) == (
            "voice",
            line["shot_id"],
            line["est_duration_s"],
            {"speaker_id": line["speaker_ref"], "text": line["text"]},
        )

    def test_the_music_stem_is_the_music_cue(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        skeleton = suite_example("assembly-manifest", "generated-skeleton")
        cue = by_id(harbour["audio_cues"], "kind", "music")
        stem = by_id(skeleton["stems"], "kind", "music")
        window = cue["range_s"]

        assert (stem["duration_s"], stem["duck_priority"]) == (
            window["end_s"] - window["start_s"],
            cue["duck_priority"],
        )

    def test_the_caption_cue_is_the_caption_overlay(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        skeleton = suite_example("assembly-manifest", "generated-skeleton")
        overlay = by_id(harbour["overlays"], "kind", "caption")
        cue = by_id(skeleton["cues"], "cue_id", overlay["id"])

        assert (cue["kind"], cue["text"], cue["shot_id"]) == (
            overlay["kind"],
            overlay["text"],
            overlay["shot_id"],
        )


class TestHarbourAgainstThePlan:
    def test_both_documents_name_the_same_package_and_picture(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        plan = suite_example("generation-plan", "harbour-morning")
        clips = [request["input"] for request in plan["requests"] if request["kind"] == "video"]

        assert plan["project"] == harbour["package_id"]
        assert {(clip["aspect_ratio"], clip["resolution"]) for clip in clips} == {
            (harbour["brief"]["aspect_ratio"], harbour["brief"]["resolution"])
        }

    @pytest.mark.parametrize("shot_id", HARBOUR_SHOTS)
    def test_a_video_request_has_the_length_and_sound_of_its_shot(
        self, harbour: Json, suite_example: SuiteExample, shot_id: str
    ) -> None:
        plan = suite_example("generation-plan", "harbour-morning")
        shot = by_id(harbour["shots"], "id", shot_id)
        request = request_linked_to(plan, "shot_id", shot_id)

        window = request["expect"].get(
            "window", {"in_s": 0, "out_s": request["expect"]["duration_s"]}
        )
        assert (
            request["input"]["duration"],
            window["out_s"] - window["in_s"],
            request["expect"]["has_audio"],
        ) == (
            str(request["expect"]["duration_s"]),
            shot["planned_s"],
            shot["audio_content"] != "none",
        )
        assert request["expect"]["duration_s"] >= window["out_s"]

    @pytest.mark.parametrize("shot_id", HARBOUR_SHOTS)
    def test_a_video_request_is_drawn_from_the_plate_and_the_characters_of_its_shot(
        self, harbour: Json, suite_example: SuiteExample, shot_id: str
    ) -> None:
        plan = suite_example("generation-plan", "harbour-morning")
        shot = by_id(harbour["shots"], "id", shot_id)

        request = request_linked_to(plan, "shot_id", shot_id)

        assert referenced_by(request) == reference_assets(harbour, shot)

    def test_the_asset_requests_depend_on_each_other_as_the_assets_do(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        plan = suite_example("generation-plan", "harbour-morning")

        assert requested_dependencies(plan) == asset_dependencies(harbour)

    def test_the_speech_request_says_the_line_in_the_voice_of_its_speaker(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        plan = suite_example("generation-plan", "harbour-morning")
        line = harbour["narration"][0]
        speaker = by_id(harbour["characters"], "id", line["speaker_ref"])
        request = request_linked_to(plan, "narration_id", line["id"])

        assert (request["input"]["text"], request["input"]["voice"]) == (
            line["tts_text"],
            speaker["voice"]["voice_id"],
        )

    def test_the_music_request_is_as_long_as_the_cue(
        self, harbour: Json, suite_example: SuiteExample
    ) -> None:
        plan = suite_example("generation-plan", "harbour-morning")
        cue = by_id(harbour["audio_cues"], "kind", "music")
        window = cue["range_s"]
        request = request_linked_to(plan, "cue_id", cue["id"])

        assert request["input"]["music_length_ms"] == (window["end_s"] - window["start_s"]) * 1000
