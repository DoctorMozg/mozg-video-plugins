"""Contract schemas: each one is a valid schema, and the documents the plugins exchange fit them."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "contracts"
KNOWN_CONTRACTS = {
    "production-package",
    "generation-plan",
    "generation-ledger",
    "assembly-manifest",
    "review-page",
    "song-analysis",
    "series-bible",
    "upload-listing",
    "film-viewing",
}
SHA = "a" * 64
# Versions no contract pins, so a test of a refused version survives every bump.
EARLIER_VERSION = "0.0.1"
LATER_VERSION = "99.0.0"

Doc = dict[str, Any]
Mutation = Callable[[Doc], object]
Validate = Callable[[str, object], list[str]]


def _schema_paths() -> list[Path]:
    return sorted(CONTRACTS_DIR.glob("*/schema.json"))


def _pinned(schemas: dict[str, Doc], contract: str) -> str:
    """The version a contract's schema pins, which is the one its documents carry."""
    version: str = schemas[contract]["properties"]["contract_version"]["const"]
    return version


def _walk(node: object) -> Iterator[object]:
    yield node
    children = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
    for child in children:
        yield from _walk(child)


@pytest.fixture(scope="session")
def schemas() -> dict[str, Doc]:
    return {
        path.parent.name: json.loads(path.read_text(encoding="utf-8")) for path in _schema_paths()
    }


@pytest.fixture
def validate(schemas: dict[str, Doc]) -> Validate:
    """Return 'path:keyword' pairs, which stay stable across jsonschema versions."""

    def run(contract: str, document: object) -> list[str]:
        validator = Draft202012Validator(schemas[contract])
        found = (
            f"{'/'.join(map(str, error.absolute_path)) or '<root>'}:{error.validator}"
            for error in validator.iter_errors(document)
        )
        return sorted(found)

    return run


@pytest.fixture
def plan(schemas: dict[str, Doc]) -> Doc:
    return {
        "contract_version": _pinned(schemas, "generation-plan"),
        "plan_id": "demo-plan",
        "project": "demo",
        "requests": [
            {
                "id": "shot-01",
                "kind": "video",
                "endpoint": "bytedance/seedance-2.5/text-to-video",
                "input": {"prompt": "A lighthouse at dusk", "duration": "4"},
            }
        ],
    }


@pytest.fixture
def full_plan(plan: Doc) -> Doc:
    plan["output_dir"] = "plates"
    plan["film_folder"] = "../../.."
    plan["defaults"] = {"resolution": "480p", "aspect_ratio": "9:16", "generate_audio": False}
    plan["requests"].append(
        {
            "id": "Shot_02.v2",
            "kind": "video",
            "endpoint": "bytedance/seedance-2.5/image-to-video",
            "input": {"image_url": "@ref:shot-01", "duration": "4"},
            "depends_on": ["shot-01"],
            "expect": {"duration_s": 4, "width": 480, "height": 854, "fps": 24, "has_audio": True},
            "links": {"shot_id": "SH02", "asset_id": "A1", "narration_id": "N1", "cue_id": "C1"},
            "context": {
                "size": "medium",
                "angle": "eye level",
                "movement": "static",
                "on_frame": True,
                "last_frame": "plates",
                "prompt_parts": ["action", "camera"],
                "prompt_words": 37,
            },
            "shows": {
                "people": [
                    {"name": "Ana", "height_cm": 170, "wears": "a grey coat", "face": "hidden"}
                ],
                "props": [{"name": "the mast", "size_cm": 300, "size_axis": "height"}],
                "place": {
                    "name": "the quay",
                    "spec": "a stone quay",
                    "time_of_day": "dusk",
                    "lighting": "low sun",
                },
            },
            "fixes": "shot-01",
            "out": "media/takes/SH02",
            "priority": 2,
            "est_usd": 0.8598,
        }
    )
    return plan


@pytest.fixture
def ledger(schemas: dict[str, Doc]) -> Doc:
    return {
        "contract_version": _pinned(schemas, "generation-ledger"),
        "ledger_id": "ledger-1",
        "created_at": "2026-10-19T12:00:00Z",
        "entries": [],
    }


@pytest.fixture
def entry() -> Doc:
    return {
        "tool_use_id": "toolu_01",
        "endpoint": "bytedance/seedance-2.5/text-to-video",
        "input_sha256": SHA,
        "state": "reserved",
        "usd_reserved": 0.8598,
        "usd_charged": 0.8598,
        "started_at": "2026-10-19T12:00:01.250+02:00",
    }


@pytest.fixture
def full_entry(entry: Doc) -> Doc:
    entry.update(
        step_id="shot-01",
        plan_id="demo-plan",
        marker="demo-plan:shot-01:2",
        attempt=2,
        request_id="req-1",
        status_url="https://queue.fal.run/x/requests/req-1/status",
        response_url="https://queue.fal.run/x/requests/req-1",
        cancel_url="https://queue.fal.run/x/requests/req-1/cancel",
        state="verified",
        ended_at="2026-10-19T12:03:00Z",
        cwd="/work/demo",
        links={"shot_id": "SH01", "asset_id": "A1", "narration_id": "N1", "cue_id": "C1"},
        error={"kind": "none", "message_redacted": "ok"},
        files=[
            {
                "path": "/work/demo/plates/shot-01.mp4",
                "name": "shot-01.mp4",
                "bytes": 1024,
                "sha256": SHA,
                "url": "https://v3.fal.media/files/x.mp4",
                "probe": {
                    "duration_s": 4.04,
                    "frames": 97,
                    "width": 480,
                    "height": 854,
                    "fps": 24,
                    "has_audio": True,
                    "video_codec": "h264",
                    "audio_codec": "aac",
                },
            }
        ],
    )
    return entry


@pytest.fixture
def shot() -> Doc:
    return {
        "id": "SH1",
        "scene_id": "SC1",
        "order": 1,
        "planned_s": 4,
        "origin": "generated",
        "audio_content": "none",
        "criticality": "must",
        "fallback": "black",
    }


@pytest.fixture
def package(schemas: dict[str, Doc], shot: Doc) -> Doc:
    return {
        "contract_version": _pinned(schemas, "production-package"),
        "package_id": "demo-package",
        "brief": {
            "mode": "generated",
            "family": "ad",
            "runtime_s": 30,
            "aspect_ratio": "9:16",
            "resolution": "480p",
            "platform": "instagram_reels",
            "language": "en",
            "text_mode": "balanced",
        },
        "script": {"format": "fountain", "file": "script.fountain", "sha256": SHA, "beats": []},
        "scenes": [{"id": "SC1"}],
        "shots": [shot],
        "tail": {"findings": [], "provenance": {}},
    }


@pytest.fixture
def full_package(package: Doc) -> Doc:
    package["brief"].update(
        audience="commuters",
        tone="warm",
        style_line="soft watercolor",
        structure_template="ad_30s@3",
        generator_profile="seedance_2_5@1",
        voice_profile="eleven_v3@2",
        claims=["Lasts two weeks"],
        constraints=["No people"],
        assumptions=["Voice-over in English"],
        disclosure="AI-generated",
    )
    package["script"].update(
        words=34,
        beats=[
            {
                "id": "B1",
                "start_s": 0,
                "end_s": 8.5,
                "function": "hook",
                "state_change": "calm to curious",
                "carried_by": "visual",
                "anchor": "the lamp turns on",
            }
        ],
    )
    package.update(
        characters=[
            {
                "id": "C1",
                "name": "Mira",
                "role": "keeper",
                "identity_anchors": {
                    "sex": "female",
                    "age_range": "40s",
                    "hair": "grey braid",
                    "outfit": "yellow coat",
                    "base_expression": "calm",
                },
                "silhouette_hook": "tall hat",
                "voice": {"profile": "warm", "voice_id": "v1", "description": "low, unhurried"},
                "height_cm": 168,
            }
        ],
        locations=[
            {
                "id": "L1",
                "name": "Lighthouse",
                "spec": "stone",
                "time_of_day": "dusk",
                "lighting": "low",
            }
        ],
        props=[
            {
                "id": "P1",
                "name": "Lamp",
                "spec": "brass",
                "independent": True,
                "reason": "hero",
                "size_cm": 35,
                "size_axis": "height",
            }
        ],
        assets=[
            {
                "id": "AS1",
                "kind": "plate",
                "brief": "Lighthouse exterior",
                "priority": 1,
                "depends_on": ["AS0"],
                "source": "generate",
            }
        ],
        footage=[
            {
                "id": "F1",
                "file": "clips/a.mov",
                "duration_s": 12.5,
                "fps": 30,
                "has_audio": True,
                "transcript_ref": "a.srt",
                "tags": ["wide"],
            }
        ],
        narration=[
            {
                "id": "N1",
                "shot_id": "SH1",
                "scene_id": "SC1",
                "speaker_ref": "C1",
                "text": "It is time.",
                "tts_text": "It is time.",
                "delivery_mode": "voice_over",
                "est_duration_s": 1.4,
            }
        ],
        audio_cues=[
            {
                "id": "AC1",
                "kind": "music",
                "range_s": {"start_s": 0, "end_s": 30},
                "intent": "bed",
                "intensity": 2,
                "duck_priority": 1,
                "source": "user",
                "file": "audio/bed.wav",
            }
        ],
        overlays=[
            {
                "id": "O1",
                "kind": "title",
                "text": "Keep the light",
                "shot_id": "SH1",
                "rendered_in": "post",
            }
        ],
    )
    package["scenes"] = [
        {
            "id": "SC1",
            "title": "Dusk",
            "location_id": "L1",
            "beat_ids": ["B1"],
            "duration_s": 8,
        }
    ]
    package["shots"][0].update(
        beat_id="B1",
        transition="continuous",
        camera={"size": "wide", "angle": "low", "movement": "push in", "note": "slow"},
        staging={
            "camera_side": "a",
            "subjects": [{"id": "C1", "screen": "left", "facing": "right", "face": "hidden"}],
            "reason": "The lamp swings round and the camera follows its light.",
        },
        action="The lamp turns on",
        start_state="dark",
        end_state="lit",
        tracked=[{"id": "P1", "state": "condition", "level": 1}],
        characters=["C1"],
        props=["P1"],
        speech_ref="N1",
        continuity_from="SH0",
        risks=["flicker"],
    )
    package["tail"] = {
        "findings": [{"rule": "SHT-001", "tier": "hard", "message": "ok", "refs": ["SH1"]}],
        "provenance": {
            "doctrine_hash": "d1",
            "profile_revs": {"seedance_2_5": "1"},
            "tool_versions": {"dramakit": "0.1.0"},
            "input_hashes": {"brief": SHA},
        },
    }
    return package


class TestSchemaFiles:
    def test_contract_folders_are_known_names(self, schemas: dict[str, Doc]) -> None:
        assert set(schemas) <= KNOWN_CONTRACTS

    @pytest.mark.parametrize("path", _schema_paths(), ids=lambda p: p.parent.name)
    def test_is_a_valid_draft_2020_12_schema(self, path: Path) -> None:
        Draft202012Validator.check_schema(json.loads(path.read_text(encoding="utf-8")))

    @pytest.mark.parametrize("path", _schema_paths(), ids=lambda p: p.parent.name)
    def test_identity_follows_the_folder_name(self, path: Path) -> None:
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["$id"] == f"urn:mozg-video:contract:{path.parent.name}"
        assert schema["title"] == path.parent.name

    @pytest.mark.parametrize("path", _schema_paths(), ids=lambda p: p.parent.name)
    def test_version_is_pinned_and_required(self, path: Path) -> None:
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert re.fullmatch(r"\d+\.\d+\.\d+", schema["properties"]["contract_version"]["const"])
        assert "contract_version" in schema["required"]

    @pytest.mark.parametrize("path", _schema_paths(), ids=lambda p: p.parent.name)
    def test_every_object_is_strict(self, path: Path) -> None:
        schema = json.loads(path.read_text(encoding="utf-8"))
        loose = [
            node
            for node in _walk(schema)
            if isinstance(node, dict)
            and node.get("type") == "object"
            and "properties" in node
            and node.get("additionalProperties") is not False
        ]
        assert loose == []

    @pytest.mark.parametrize("path", _schema_paths(), ids=lambda p: p.parent.name)
    def test_every_local_reference_resolves(self, path: Path) -> None:
        schema = json.loads(path.read_text(encoding="utf-8"))
        refs = {n["$ref"] for n in _walk(schema) if isinstance(n, dict) and "$ref" in n}
        defs = {f"#/$defs/{name}" for name in schema.get("$defs", {})}
        assert refs <= defs


class TestGenerationPlan:
    def test_minimal_plan_is_valid(self, validate: Validate, plan: Doc) -> None:
        assert validate("generation-plan", plan) == []

    def test_fully_populated_plan_is_valid(self, validate: Validate, full_plan: Doc) -> None:
        assert validate("generation-plan", full_plan) == []

    def test_a_plan_may_name_the_film_folder_and_the_out_of_a_request(
        self, validate: Validate, plan: Doc
    ) -> None:
        plan["film_folder"] = ".."
        plan["requests"][0]["out"] = "media/takes/shot-01"
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize("word", ["edit", "next_shot", "plates"])
    def test_a_context_may_say_how_the_last_frame_was_made(
        self, validate: Validate, plan: Doc, word: str
    ) -> None:
        plan["requests"][0]["context"] = {"last_frame": word}
        assert validate("generation-plan", plan) == []

    def test_a_context_may_be_empty_and_may_hold_any_of_its_keys_alone(
        self, validate: Validate, plan: Doc
    ) -> None:
        for context in ({}, {"size": "wide"}, {"on_frame": False}, {"prompt_words": 0}):
            plan["requests"][0]["context"] = context
            assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("context", "expected"),
        [
            pytest.param(
                {"shot_id": "s1"}, ":additionalProperties", id="a shot id, links holds it"
            ),
            pytest.param({"lens": "35mm"}, ":additionalProperties", id="an unknown key"),
            pytest.param({"size": ""}, "/size:minLength", id="empty size"),
            pytest.param({"angle": 3}, "/angle:type", id="angle number"),
            pytest.param({"movement": None}, "/movement:type", id="null movement"),
            pytest.param({"on_frame": "yes"}, "/on_frame:type", id="on_frame text"),
            pytest.param({"last_frame": "none"}, "/last_frame:enum", id="unknown last frame"),
            pytest.param({"last_frame": "Edit"}, "/last_frame:enum", id="capital letter"),
            pytest.param({"prompt_parts": "action"}, "/prompt_parts:type", id="parts as text"),
            pytest.param({"prompt_parts": [""]}, "/prompt_parts/0:minLength", id="an empty part"),
            pytest.param({"prompt_parts": [2]}, "/prompt_parts/0:type", id="a part number"),
            pytest.param({"prompt_words": -1}, "/prompt_words:minimum", id="negative words"),
            pytest.param({"prompt_words": 2.5}, "/prompt_words:type", id="fractional words"),
            pytest.param({"prompt_words": "9"}, "/prompt_words:type", id="words as text"),
        ],
    )
    def test_a_malformed_context_is_refused(
        self, validate: Validate, plan: Doc, context: Doc, expected: str
    ) -> None:
        plan["requests"][0]["context"] = context
        assert validate("generation-plan", plan) == [f"requests/0/context{expected}"]

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda d: d.pop("plan_id"), "<root>:required", id="no plan id"),
            pytest.param(
                lambda d: d.update(bogus=1), "<root>:additionalProperties", id="extra key"
            ),
            pytest.param(
                lambda d: d.update(contract_version=EARLIER_VERSION),
                "contract_version:const",
                id="the earlier version",
            ),
            pytest.param(
                lambda d: d.update(contract_version=LATER_VERSION),
                "contract_version:const",
                id="a later version",
            ),
            pytest.param(lambda d: d.update(film_folder=""), "film_folder:minLength", id="no film"),
            pytest.param(lambda d: d.update(film_folder=2), "film_folder:type", id="film number"),
            pytest.param(
                lambda d: d["requests"][0].update(out=""),
                "requests/0/out:minLength",
                id="empty out",
            ),
            pytest.param(
                lambda d: d["requests"][0].update(out=["media"]),
                "requests/0/out:type",
                id="out as list",
            ),
            pytest.param(lambda d: d.update(requests=[]), "requests:minItems", id="no requests"),
            pytest.param(
                lambda d: d["requests"][0].pop("endpoint"), "requests/0:required", id="no endpoint"
            ),
            pytest.param(
                lambda d: d["requests"][0].update(kind="audio"),
                "requests/0/kind:enum",
                id="unknown kind",
            ),
            pytest.param(
                lambda d: d["requests"][0].update(id="shot 01"),
                "requests/0/id:pattern",
                id="id with a space",
            ),
            pytest.param(
                lambda d: d["requests"][0].update(depends_on=["a", "a"]),
                "requests/0/depends_on:uniqueItems",
                id="repeated dependency",
            ),
            pytest.param(
                lambda d: d["requests"][0].update(est_usd=-0.01),
                "requests/0/est_usd:minimum",
                id="negative estimate",
            ),
            pytest.param(
                lambda d: d["requests"][0].update(expect={"duration_s": 0}),
                "requests/0/expect/duration_s:exclusiveMinimum",
                id="zero duration",
            ),
            pytest.param(
                lambda d: d["requests"][0].update(input=["not", "an", "object"]),
                "requests/0/input:type",
                id="input is a list",
            ),
        ],
    )
    def test_broken_plan_is_rejected(
        self, validate: Validate, plan: Doc, mutation: Mutation, expected: str
    ) -> None:
        mutation(plan)
        assert expected in validate("generation-plan", plan)


class TestWhatARequestShowsAndFixes:
    SHOWS = "requests/0/shows"

    @pytest.mark.parametrize(
        "shows",
        [
            pytest.param({}, id="nothing said"),
            pytest.param({"people": []}, id="nobody in the picture"),
            pytest.param({"people": [{"name": "Ana"}]}, id="a person with a name only"),
            pytest.param({"props": [{"name": "the mast"}]}, id="a prop with no size"),
            pytest.param({"place": {"name": "the quay"}}, id="a place with a name only"),
            pytest.param(
                {"props": [{"name": "the mast", "size_cm": 0.5, "size_axis": "width"}]},
                id="a small size",
            ),
            pytest.param(
                {"props": [{"name": "the hull", "size_cm": 100000, "size_axis": "length"}]},
                id="the largest size",
            ),
        ],
    )
    def test_a_request_may_say_what_its_picture_shows(
        self, validate: Validate, plan: Doc, shows: Doc
    ) -> None:
        plan["requests"][0]["shows"] = shows
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize("face", ["out_of_frame", "hidden"])
    def test_a_person_may_have_no_face_in_the_picture(
        self, validate: Validate, plan: Doc, face: str
    ) -> None:
        plan["requests"][0]["shows"] = {"people": [{"name": "Ana", "face": face}]}
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize("axis", ["height", "length", "width"])
    def test_every_axis_of_a_size_is_accepted(
        self, validate: Validate, plan: Doc, axis: str
    ) -> None:
        plan["requests"][0]["shows"] = {"props": [{"name": "x", "size_cm": 9, "size_axis": axis}]}
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("shows", "expected"),
        [
            pytest.param({"bogus": 1}, ["requests/0/shows:additionalProperties"], id="extra key"),
            pytest.param({"people": [{}]}, ["requests/0/shows/people/0:required"], id="no name"),
            pytest.param(
                {"people": [{"name": ""}]},
                ["requests/0/shows/people/0/name:minLength"],
                id="empty name",
            ),
            pytest.param(
                {"people": [{"name": "Ana", "height_cm": 0}]},
                ["requests/0/shows/people/0/height_cm:exclusiveMinimum"],
                id="zero height",
            ),
            pytest.param(
                {"people": [{"name": "Ana", "height_cm": 100001}]},
                ["requests/0/shows/people/0/height_cm:maximum"],
                id="a height past the bound",
            ),
            pytest.param(
                {"people": [{"name": "Ana", "face": "blurred"}]},
                ["requests/0/shows/people/0/face:enum"],
                id="unknown face word",
            ),
            pytest.param(
                {"people": [{"name": "Ana", "face": None}]},
                ["requests/0/shows/people/0/face:enum"],
                id="null face",
            ),
            pytest.param(
                {"people": [{"name": "Ana", "age": 40}]},
                ["requests/0/shows/people/0:additionalProperties"],
                id="extra person key",
            ),
            pytest.param(
                {"props": [{"name": "x", "size_cm": 5}]},
                ["requests/0/shows/props/0:dependentRequired"],
                id="size with no axis",
            ),
            pytest.param(
                {"props": [{"name": "x", "size_axis": "length"}]},
                ["requests/0/shows/props/0:dependentRequired"],
                id="axis with no size",
            ),
            pytest.param(
                {"props": [{"name": "x", "size_cm": 5, "size_axis": "depth"}]},
                ["requests/0/shows/props/0/size_axis:enum"],
                id="unknown axis",
            ),
            pytest.param(
                {"props": [{"name": "x", "size_cm": -1, "size_axis": "width"}]},
                ["requests/0/shows/props/0/size_cm:exclusiveMinimum"],
                id="negative size",
            ),
            pytest.param({"place": {}}, ["requests/0/shows/place:required"], id="place no name"),
            pytest.param(
                {"place": {"name": "x", "lighting": ""}},
                ["requests/0/shows/place/lighting:minLength"],
                id="empty lighting",
            ),
            pytest.param({"people": "Ana"}, ["requests/0/shows/people:type"], id="people as text"),
        ],
    )
    def test_a_shows_that_breaks_the_contract_is_refused(
        self, validate: Validate, plan: Doc, shows: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["shows"] = shows
        assert validate("generation-plan", plan) == expected

    def test_a_request_may_fix_the_picture_of_another(self, validate: Validate, plan: Doc) -> None:
        plan["requests"][0]["fixes"] = "plate-01"
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("fixes", "expected"),
        [
            pytest.param("", ["requests/0/fixes:pattern"], id="empty"),
            pytest.param("has space", ["requests/0/fixes:pattern"], id="a space in the id"),
            pytest.param(3, ["requests/0/fixes:type"], id="a number"),
            pytest.param(None, ["requests/0/fixes:type"], id="null"),
        ],
    )
    def test_a_fixes_that_is_no_request_id_is_refused(
        self, validate: Validate, plan: Doc, fixes: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["fixes"] = fixes
        assert validate("generation-plan", plan) == expected


class TestTakeMotionAndRedraws:
    @pytest.mark.parametrize(
        "motion",
        [
            pytest.param({}, id="nothing said"),
            pytest.param({"action": "she lifts the net"}, id="the action alone"),
            pytest.param(
                {
                    "start_state": "the net lies on the quay",
                    "action": "she lifts the net",
                    "end_state": "the net hangs from her hands",
                    "camera": {"size": "MS", "angle": "eye level", "movement": "static"},
                    "static": True,
                },
                id="everything",
            ),
            pytest.param({"camera": {}}, id="a camera with no words"),
            pytest.param({"camera": {"movement": "push in"}}, id="a moving camera alone"),
            pytest.param({"static": False}, id="static written false"),
        ],
    )
    def test_a_take_may_say_what_it_is_to_do(
        self, validate: Validate, plan: Doc, motion: Doc
    ) -> None:
        plan["requests"][0]["shows"] = {"motion": motion}
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("motion", "expected"),
        [
            pytest.param(
                {"pace": "slow"}, ["requests/0/shows/motion:additionalProperties"], id="extra key"
            ),
            pytest.param(
                {"action": ""}, ["requests/0/shows/motion/action:minLength"], id="empty action"
            ),
            pytest.param(
                {"end_state": 3},
                ["requests/0/shows/motion/end_state:type"],
                id="end state as number",
            ),
            pytest.param(
                {"camera": {"note": "handheld feel"}},
                ["requests/0/shows/motion/camera:additionalProperties"],
                id="the camera note is not carried",
            ),
            pytest.param(
                {"camera": {"size": ""}},
                ["requests/0/shows/motion/camera/size:minLength"],
                id="empty camera size",
            ),
            pytest.param(
                {"static": "yes"}, ["requests/0/shows/motion/static:type"], id="static as text"
            ),
            pytest.param("a slow push", ["requests/0/shows/motion:type"], id="motion as text"),
        ],
    )
    def test_a_motion_that_breaks_the_contract_is_refused(
        self, validate: Validate, plan: Doc, motion: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["shows"] = {"motion": motion}
        assert validate("generation-plan", plan) == expected

    def test_a_request_may_redraw_another(self, validate: Validate, plan: Doc) -> None:
        plan["requests"][0]["redraws"] = "shot-01"
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("redraws", "expected"),
        [
            pytest.param("", ["requests/0/redraws:pattern"], id="empty"),
            pytest.param("has space", ["requests/0/redraws:pattern"], id="a space in the id"),
            pytest.param(3, ["requests/0/redraws:type"], id="a number"),
            pytest.param(None, ["requests/0/redraws:type"], id="null"),
        ],
    )
    def test_a_redraws_that_is_no_request_id_is_refused(
        self, validate: Validate, plan: Doc, redraws: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["redraws"] = redraws
        assert validate("generation-plan", plan) == expected

    def test_a_redraw_is_never_also_a_fix(self, validate: Validate, plan: Doc) -> None:
        plan["requests"][0].update(fixes="plate-01", redraws="plate-01")
        assert validate("generation-plan", plan) == ["requests/0:not"]


JOIN = {
    "id": "j1",
    "with": "shot-02",
    "shot": "SH01",
    "with_shot": "SH02",
    "side": "before",
    "kind": "cut",
    "at_s": 4,
}
LIGHT = {"source": "the low sun", "side": "left"}


def _without(body: Doc, key: str) -> Doc:
    return {name: value for name, value in body.items() if name != key}


class TestJoinsLightMediumAndPremise:
    @pytest.mark.parametrize(
        "join",
        [
            pytest.param(JOIN, id="the required keys alone"),
            pytest.param(
                JOIN
                | {"scene": "quay", "carried": ["the wet coat"], "axis": "b", "light": [LIGHT]},
                id="everything",
            ),
            pytest.param(
                JOIN | {"side": "after", "kind": "continuous", "at_s": 0},
                id="the later side of a continuous joint",
            ),
            pytest.param(JOIN | {"at_s": 2.75}, id="a point between whole seconds"),
        ],
    )
    def test_a_take_may_carry_a_joint_with_a_neighbour(
        self, validate: Validate, plan: Doc, join: Doc
    ) -> None:
        plan["requests"][0]["joins"] = [join]
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("join", "expected"),
        [
            pytest.param(_without(JOIN, "with"), [":required"], id="no neighbour"),
            pytest.param(_without(JOIN, "at_s"), [":required"], id="no point"),
            pytest.param(JOIN | {"id": "has space"}, ["/id:pattern"], id="a space in the id"),
            pytest.param(JOIN | {"with": ""}, ["/with:pattern"], id="an empty neighbour"),
            pytest.param(JOIN | {"shot": ""}, ["/shot:minLength"], id="an empty shot"),
            pytest.param(JOIN | {"side": "middle"}, ["/side:enum"], id="an unknown side"),
            pytest.param(JOIN | {"kind": "dissolve"}, ["/kind:enum"], id="an unknown kind"),
            pytest.param(JOIN | {"at_s": -1}, ["/at_s:minimum"], id="a negative point"),
            pytest.param(JOIN | {"at_s": "4"}, ["/at_s:type"], id="a point as text"),
            pytest.param(JOIN | {"carried": []}, ["/carried:minItems"], id="nothing carried"),
            pytest.param(
                JOIN | {"carried": ["the coat", "the coat"]},
                ["/carried:uniqueItems"],
                id="a state carried twice",
            ),
            pytest.param(JOIN | {"carried": [""]}, ["/carried/0:minLength"], id="an empty state"),
            pytest.param(JOIN | {"axis": "c"}, ["/axis:enum"], id="an unknown camera side"),
            pytest.param(JOIN | {"light": []}, ["/light:minItems"], id="no light source"),
            pytest.param(
                JOIN | {"light": [{"source": "the sun"}]},
                ["/light/0:required"],
                id="a source with no side",
            ),
            pytest.param(JOIN | {"note": "x"}, [":additionalProperties"], id="an extra key"),
        ],
    )
    def test_a_join_that_breaks_the_contract_is_refused(
        self, validate: Validate, plan: Doc, join: Doc, expected: list[str]
    ) -> None:
        plan["requests"][0]["joins"] = [join]
        assert validate("generation-plan", plan) == [f"requests/0/joins/0{e}" for e in expected]

    @pytest.mark.parametrize(
        ("joins", "expected"),
        [
            pytest.param([], ["requests/0/joins:minItems"], id="an empty list"),
            pytest.param("j1", ["requests/0/joins:type"], id="a joint id as text"),
        ],
    )
    def test_joins_that_are_no_list_of_joints_are_refused(
        self, validate: Validate, plan: Doc, joins: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["joins"] = joins
        assert validate("generation-plan", plan) == expected

    def test_only_a_take_carries_joins(self, validate: Validate, plan: Doc) -> None:
        plan["requests"][0].update(kind="image", joins=[JOIN])
        assert validate("generation-plan", plan) == ["requests/0/kind:const"]

    @pytest.mark.parametrize("side", ["left", "right", "front", "back", "above"])
    def test_every_side_of_a_light_source_is_accepted(
        self, validate: Validate, plan: Doc, side: str
    ) -> None:
        plan["requests"][0]["shows"] = {"light": [{"source": "a paraffin lamp", "side": side}]}
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("light", "expected"),
        [
            pytest.param([], ["requests/0/shows/light:minItems"], id="an empty list"),
            pytest.param(
                [LIGHT | {"side": "below"}],
                ["requests/0/shows/light/0/side:enum"],
                id="an unknown side",
            ),
            pytest.param(
                [_without(LIGHT, "source")], ["requests/0/shows/light/0:required"], id="no source"
            ),
            pytest.param(
                [LIGHT | {"source": ""}],
                ["requests/0/shows/light/0/source:minLength"],
                id="an empty source",
            ),
            pytest.param(
                [LIGHT | {"colour": "warm"}],
                ["requests/0/shows/light/0:additionalProperties"],
                id="an extra key",
            ),
            pytest.param("the low sun", ["requests/0/shows/light:type"], id="light as text"),
        ],
    )
    def test_a_light_that_breaks_the_contract_is_refused(
        self, validate: Validate, plan: Doc, light: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["shows"] = {"light": light}
        assert validate("generation-plan", plan) == expected

    @pytest.mark.parametrize(
        "family",
        ["live_action", "animation_2d", "animation_3d", "stop_motion", "painterly", "mixed"],
    )
    def test_every_style_family_is_accepted(
        self, validate: Validate, plan: Doc, family: str
    ) -> None:
        plan["requests"][0]["shows"] = {"medium": {"family": family}}
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("medium", "expected"),
        [
            pytest.param({}, ["requests/0/shows/medium:required"], id="no family"),
            pytest.param(
                {"family": "anime"}, ["requests/0/shows/medium/family:enum"], id="unknown family"
            ),
            pytest.param(
                {"family": "painterly", "era": "1990s"},
                ["requests/0/shows/medium:additionalProperties"],
                id="an extra key",
            ),
            pytest.param("painterly", ["requests/0/shows/medium:type"], id="medium as text"),
        ],
    )
    def test_a_medium_that_breaks_the_contract_is_refused(
        self, validate: Validate, plan: Doc, medium: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["shows"] = {"medium": medium}
        assert validate("generation-plan", plan) == expected

    @pytest.mark.parametrize(
        ("seen_in", "expected"),
        [
            pytest.param("the shop window", [], id="a window"),
            pytest.param("", ["requests/0/shows/people/0/seen_in:minLength"], id="empty"),
            pytest.param(True, ["requests/0/shows/people/0/seen_in:type"], id="a flag"),
        ],
    )
    def test_a_person_may_be_seen_in_a_mirror_or_glass(
        self, validate: Validate, plan: Doc, seen_in: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["shows"] = {"people": [{"name": "Ana", "seen_in": seen_in}]}
        assert validate("generation-plan", plan) == expected

    @pytest.mark.parametrize(
        "premise",
        [
            pytest.param(["reflection"], id="reflection"),
            pytest.param(["one_becomes_many"], id="one becomes many"),
            pytest.param(["strike_break"], id="strike break"),
            pytest.param(["body_part_closeup"], id="body part closeup"),
            pytest.param(["body_part_closeup", "reflection"], id="two classes"),
        ],
    )
    def test_a_shot_may_name_its_premise_classes(
        self, validate: Validate, plan: Doc, premise: list[str]
    ) -> None:
        plan["requests"][0]["premise"] = premise
        assert validate("generation-plan", plan) == []

    @pytest.mark.parametrize(
        ("premise", "expected"),
        [
            pytest.param([], ["requests/0/premise:minItems"], id="no class"),
            pytest.param(
                ["reflection", "reflection"],
                ["requests/0/premise:uniqueItems"],
                id="a class twice",
            ),
            pytest.param(["mirror"], ["requests/0/premise/0:enum"], id="an unknown class"),
            pytest.param("reflection", ["requests/0/premise:type"], id="a class as text"),
        ],
    )
    def test_a_premise_that_breaks_the_contract_is_refused(
        self, validate: Validate, plan: Doc, premise: object, expected: list[str]
    ) -> None:
        plan["requests"][0]["premise"] = premise
        assert validate("generation-plan", plan) == expected


class TestGenerationLedger:
    def test_empty_export_is_valid(self, validate: Validate, ledger: Doc) -> None:
        assert validate("generation-ledger", ledger) == []

    def test_minimal_entry_is_valid(self, validate: Validate, ledger: Doc, entry: Doc) -> None:
        ledger["entries"].append(entry)
        assert validate("generation-ledger", ledger) == []

    def test_fully_populated_entry_is_valid(
        self, validate: Validate, ledger: Doc, full_entry: Doc
    ) -> None:
        ledger["entries"].append(full_entry)
        assert validate("generation-ledger", ledger) == []

    @pytest.mark.parametrize(
        "state",
        [
            "reserved",
            "pending",
            "completed",
            "fetched",
            "verified",
            "refused",
            "failed",
            "cancelled",
            "orphaned",
            "released",
        ],
    )
    def test_every_ledger_state_is_accepted(
        self, validate: Validate, ledger: Doc, entry: Doc, state: str
    ) -> None:
        entry["state"] = state
        ledger["entries"].append(entry)
        assert validate("generation-ledger", ledger) == []

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda e: e.pop("tool_use_id"), "entries/0:required", id="no tool use id"),
            pytest.param(lambda e: e.update(state="done"), "entries/0/state:enum", id="bad state"),
            pytest.param(
                lambda e: e.update(input_sha256=SHA.upper()),
                "entries/0/input_sha256:pattern",
                id="uppercase hash",
            ),
            pytest.param(
                lambda e: e.update(input_sha256="abc"),
                "entries/0/input_sha256:pattern",
                id="short hash",
            ),
            pytest.param(
                lambda e: e.update(usd_charged=-1),
                "entries/0/usd_charged:minimum",
                id="negative charge",
            ),
            pytest.param(
                lambda e: e.update(attempt=0), "entries/0/attempt:minimum", id="attempt zero"
            ),
            pytest.param(
                lambda e: e.update(started_at="yesterday"),
                "entries/0/started_at:pattern",
                id="free-text time",
            ),
            pytest.param(
                lambda e: e.update(started_at="2026-10-19T12:00:00"),
                "entries/0/started_at:pattern",
                id="time without zone",
            ),
            pytest.param(
                lambda e: e.update(bogus=True),
                "entries/0:additionalProperties",
                id="extra entry key",
            ),
            pytest.param(
                lambda e: e.update(files=[{"path": "a.mp4", "bytes": 1}]),
                "entries/0/files/0:required",
                id="file without hash",
            ),
            pytest.param(
                lambda e: e.update(error={"message_redacted": "boom"}),
                "entries/0/error:required",
                id="error without kind",
            ),
            pytest.param(
                lambda e: e.update(links={"clip_id": "x"}),
                "entries/0/links:additionalProperties",
                id="unknown link",
            ),
        ],
    )
    def test_broken_entry_is_rejected(
        self, validate: Validate, ledger: Doc, entry: Doc, mutation: Mutation, expected: str
    ) -> None:
        mutation(entry)
        ledger["entries"].append(entry)
        assert expected in validate("generation-ledger", ledger)

    def test_entries_are_checked_one_by_one(
        self, validate: Validate, ledger: Doc, entry: Doc
    ) -> None:
        broken = copy.deepcopy(entry)
        broken["state"] = "done"
        ledger["entries"].extend([entry, broken])
        assert validate("generation-ledger", ledger) == ["entries/1/state:enum"]

    def test_export_header_needs_its_timestamp(self, validate: Validate, ledger: Doc) -> None:
        ledger.pop("created_at")
        assert validate("generation-ledger", ledger) == ["<root>:required"]

    @pytest.fixture
    def watched(self, ledger: Doc, full_entry: Doc) -> Doc:
        """A ledger whose one file says what was seen in it, where it may be cut, and it is kept."""
        full_entry["files"][0].update(
            observed=[
                {
                    "at_s": 3.96,
                    "subjects": [
                        {
                            "name": "Ana",
                            "id": "ana",
                            "wears": "a grey coat",
                            "holds": {"left": "a rope", "right": "nothing"},
                            "state": "seated",
                            "position": {"screen": "left", "facing": "right"},
                        }
                    ],
                    "props": [{"name": "the boat", "state": "afloat", "where": "at the quay"}],
                    "light": "low sun from the right",
                    "time_of_day": "dusk",
                },
                {"at_s": 1.5},
            ],
            usable=[
                {"from_s": 0.5, "to_s": 4.0, "source": "scan"},
                {"from_s": 1.0, "to_s": 3.0, "source": "judge"},
                {"from_s": 3.0, "to_s": 4.0, "source": "user"},
            ],
            impacts=[{"at_s": 1.21}],
            kept=True,
        )
        ledger["entries"].append(full_entry)
        return ledger

    @staticmethod
    def watched_file(ledger: Doc) -> Doc:
        file: Doc = ledger["entries"][0]["files"][0]
        return file

    def test_a_file_may_carry_what_was_seen_in_it_and_where_it_may_be_cut(
        self, validate: Validate, watched: Doc
    ) -> None:
        assert validate("generation-ledger", watched) == []

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param({"observed": [], "usable": [], "impacts": []}, id="empty lists"),
            pytest.param({"kept": False}, id="a file not kept"),
            pytest.param({"observed": [{"at_s": 0, "subjects": []}]}, id="nobody in the frame"),
        ],
    )
    def test_the_empty_and_negative_forms_are_accepted(
        self, validate: Validate, watched: Doc, change: Doc
    ) -> None:
        self.watched_file(watched).update(change)
        assert validate("generation-ledger", watched) == []

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(
                lambda f: f["observed"][1].pop("at_s"),
                "entries/0/files/0/observed/1:required",
                id="observation without its moment",
            ),
            pytest.param(
                lambda f: f["observed"][0].update(at_s=-0.04),
                "entries/0/files/0/observed/0/at_s:minimum",
                id="moment before the first frame",
            ),
            pytest.param(
                lambda f: f["observed"][0].update(from_s=1),
                "entries/0/files/0/observed/0:additionalProperties",
                id="unknown observation key",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0].pop("name"),
                "entries/0/files/0/observed/0/subjects/0:required",
                id="subject without a name",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0].update(holds={}),
                "entries/0/files/0/observed/0/subjects/0/holds:anyOf",
                id="no hand named",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0]["holds"].update(both="a net"),
                "entries/0/files/0/observed/0/subjects/0/holds:additionalProperties",
                id="a third hand",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0]["position"].pop("screen"),
                "entries/0/files/0/observed/0/subjects/0/position:required",
                id="facing without a screen third",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0]["position"].update(screen="middle"),
                "entries/0/files/0/observed/0/subjects/0/position/screen:enum",
                id="screen word the staging lacks",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0]["position"].update(facing="up"),
                "entries/0/files/0/observed/0/subjects/0/position/facing:enum",
                id="facing word the staging lacks",
            ),
            pytest.param(
                lambda f: f["observed"][0]["subjects"][0].update(wears=""),
                "entries/0/files/0/observed/0/subjects/0/wears:minLength",
                id="empty wardrobe",
            ),
            pytest.param(
                lambda f: f["observed"][0]["props"][0].update(hand="left"),
                "entries/0/files/0/observed/0/props/0:additionalProperties",
                id="unknown prop key",
            ),
            pytest.param(
                lambda f: f["usable"][0].update(source="editor"),
                "entries/0/files/0/usable/0/source:enum",
                id="span set by an unknown source",
            ),
            pytest.param(
                lambda f: f["usable"][1].pop("to_s"),
                "entries/0/files/0/usable/1:required",
                id="open-ended span",
            ),
            pytest.param(
                lambda f: f["impacts"][0].update(at_s=-1),
                "entries/0/files/0/impacts/0/at_s:minimum",
                id="impact before the first frame",
            ),
            pytest.param(
                lambda f: f.update(impacts=[1.21]),
                "entries/0/files/0/impacts/0:type",
                id="onset as a bare number",
            ),
            pytest.param(
                lambda f: f.update(kept="yes"),
                "entries/0/files/0/kept:type",
                id="kept as text",
            ),
        ],
    )
    def test_a_broken_observation_span_or_mark_is_named_by_its_place(
        self, validate: Validate, watched: Doc, mutation: Mutation, expected: str
    ) -> None:
        mutation(self.watched_file(watched))
        assert validate("generation-ledger", watched) == [expected]

    @pytest.fixture
    def measured(self, watched: Doc) -> Doc:
        """A ledger whose one file carries every measure, an extra face and an unread face."""
        self.watched_file(watched)["metrics"] = {
            "faces": [
                {
                    "person": "Ana",
                    "readable": True,
                    "similarity": {"median": 0.71, "min": 0.52},
                    "skin": {"a": 15.2, "b": 18.7, "drift": 2.3, "sheet_drift": 4.1},
                    "flags": ["reflection", "copy_paste"],
                },
                {"readable": True, "skin": {"a": 12.4, "b": 15.1}},
                {"person": "Ana", "readable": False},
            ],
            "audio_follow": {"readable": True, "peak": 0.82, "lag_s": -0.04},
            "lip_offset": {"readable": True, "ms": 40, "peak": 0.61, "person": "Ana"},
            "speaker": [
                {
                    "person": "Ana",
                    "readable": True,
                    "similarity": 0.78,
                    "speech_s": 3.6,
                    "reference": SHA,
                },
                {"person": "Ben", "readable": False, "speech_s": 1.2},
            ],
            "prefilter": {
                "exposure": 0.44,
                "blur": 2.6,
                "warm_share": 0.31,
                "hash": "c3e1f4d0b6a29871",
                "duplicate_of": SHA,
            },
            "speech": {
                "readable": True,
                "windows": [{"from_s": 2.93, "to_s": 3.9, "class": "Babbling", "score": 0.85}],
            },
            "method": [
                {"name": "yunet", "version": "2023mar"},
                {"name": "ffmpeg", "version": "7.1"},
                {"name": "speechbrain/spkrec-ecapa-voxceleb", "version": "0f99f2d0"},
            ],
        }
        return watched

    @staticmethod
    def metrics_of(ledger: Doc) -> Doc:
        metrics: Doc = ledger["entries"][0]["files"][0]["metrics"]
        return metrics

    def test_a_file_may_carry_what_was_measured_in_it(
        self, validate: Validate, measured: Doc
    ) -> None:
        assert validate("generation-ledger", measured) == []

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param({"faces": []}, id="no face found"),
            pytest.param({"audio_follow": {"readable": False}}, id="nothing to follow"),
            pytest.param(
                {"lip_offset": {"readable": False, "peak": 0.12}}, id="a peak under the floor"
            ),
            pytest.param(
                {"lip_offset": {"readable": False, "ms": 170}}, id="an offset nobody trusts"
            ),
            pytest.param({"speaker": []}, id="nobody speaks"),
            pytest.param(
                {"speech": {"readable": True, "planned": "Ana speaks", "windows": []}},
                id="speech planned and none heard",
            ),
            pytest.param({"speech": {"readable": False, "windows": []}}, id="a take with no sound"),
            pytest.param(
                {"speaker": [{"person": "Ana", "readable": False}]},
                id="a speaker with no voice line",
            ),
            pytest.param(
                {"speaker": [{"person": "Ana", "readable": False, "similarity": 0.4}]},
                id="two voices in one take",
            ),
        ],
    )
    def test_a_measure_that_could_not_tell_or_found_nothing_is_accepted(
        self, validate: Validate, measured: Doc, change: Doc
    ) -> None:
        self.metrics_of(measured).update(change)
        assert validate("generation-ledger", measured) == []

    def test_a_file_measured_by_nothing_has_empty_metrics(
        self, validate: Validate, measured: Doc
    ) -> None:
        self.watched_file(measured)["metrics"] = {}
        assert validate("generation-ledger", measured) == []

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(
                lambda m: m["faces"][0].pop("readable"),
                "entries/0/files/0/metrics/faces/0:required",
                id="a face without its reading",
            ),
            pytest.param(
                lambda m: m["faces"][0]["similarity"].update(min=1.2),
                "entries/0/files/0/metrics/faces/0/similarity/min:maximum",
                id="a similarity above one",
            ),
            pytest.param(
                lambda m: m["faces"][0]["similarity"].pop("min"),
                "entries/0/files/0/metrics/faces/0/similarity:required",
                id="a median alone",
            ),
            pytest.param(
                lambda m: m["faces"][0]["skin"].update(drift=-1),
                "entries/0/files/0/metrics/faces/0/skin/drift:minimum",
                id="a drift below nothing",
            ),
            pytest.param(
                lambda m: m["faces"][0]["skin"].update(sheet_drift=-0.1),
                "entries/0/files/0/metrics/faces/0/skin/sheet_drift:minimum",
                id="a distance from the sheet below nothing",
            ),
            pytest.param(
                lambda m: m["prefilter"].update(warm_share=1.2),
                "entries/0/files/0/metrics/prefilter/warm_share:maximum",
                id="a warm share above the whole",
            ),
            pytest.param(
                lambda m: m["faces"][0].update(flags=["extra_face"]),
                "entries/0/files/0/metrics/faces/0/flags/0:enum",
                id="an extra face as a flag",
            ),
            pytest.param(
                lambda m: m["faces"][0].update(flags=["reflection", "reflection"]),
                "entries/0/files/0/metrics/faces/0/flags:uniqueItems",
                id="one flag twice",
            ),
            pytest.param(
                lambda m: m["speech"]["windows"][0].update(score=1.4),
                "entries/0/files/0/metrics/speech/windows/0/score:maximum",
                id="a speech score over one",
            ),
            pytest.param(
                lambda m: m["audio_follow"].pop("lag_s"),
                "entries/0/files/0/metrics/audio_follow:required",
                id="a reading without its lag",
            ),
            pytest.param(
                lambda m: m["lip_offset"].pop("person"),
                "entries/0/files/0/metrics/lip_offset:required",
                id="a reading of nobody's mouth",
            ),
            pytest.param(
                lambda m: m["speaker"][0].pop("reference"),
                "entries/0/files/0/metrics/speaker/0:required",
                id="a voice heard against nothing",
            ),
            pytest.param(
                lambda m: m["speaker"][0].pop("speech_s"),
                "entries/0/files/0/metrics/speaker/0:required",
                id="a voice heard in no seconds",
            ),
            pytest.param(
                lambda m: m["speaker"][1].pop("person"),
                "entries/0/files/0/metrics/speaker/1:required",
                id="a voice of nobody",
            ),
            pytest.param(
                lambda m: m["speaker"][0].update(similarity=1.1),
                "entries/0/files/0/metrics/speaker/0/similarity:maximum",
                id="a voice closer than the same",
            ),
            pytest.param(
                lambda m: m["speaker"][1].update(speech_s=-0.5),
                "entries/0/files/0/metrics/speaker/1/speech_s:minimum",
                id="less speech than none",
            ),
            pytest.param(
                lambda m: m["speaker"][0].update(reference="voice-s02.mp3"),
                "entries/0/files/0/metrics/speaker/0/reference:pattern",
                id="a voice line named by its file",
            ),
            pytest.param(
                lambda m: m["prefilter"].update(hash="C3E1F4D0B6A29871"),
                "entries/0/files/0/metrics/prefilter/hash:pattern",
                id="a hash in capitals",
            ),
            pytest.param(
                lambda m: m["prefilter"].update(exposure=1.5),
                "entries/0/files/0/metrics/prefilter/exposure:maximum",
                id="an exposure past white",
            ),
            pytest.param(
                lambda m: m.update(method=[]),
                "entries/0/files/0/metrics/method:minItems",
                id="measured by nothing named",
            ),
            pytest.param(
                lambda m: m.update(face_similarity=0.7),
                "entries/0/files/0/metrics:additionalProperties",
                id="a bare score",
            ),
        ],
    )
    def test_a_broken_measure_is_named_by_its_place(
        self, validate: Validate, measured: Doc, mutation: Mutation, expected: str
    ) -> None:
        mutation(self.metrics_of(measured))
        assert validate("generation-ledger", measured) == [expected]

    @pytest.mark.parametrize("field", ["screen", "facing"])
    def test_a_position_uses_the_staging_words_of_the_package(
        self, schemas: dict[str, Doc], field: str
    ) -> None:
        observed = schemas["generation-ledger"]["$defs"]["observed_subject"]
        staged = schemas["production-package"]["$defs"]["staged_subject"]

        position = observed["properties"]["position"]["properties"][field]["enum"]
        assert position == staged["properties"][field]["enum"]


class TestProductionPackage:
    def test_minimal_package_is_valid(self, validate: Validate, package: Doc) -> None:
        assert validate("production-package", package) == []

    def test_fully_populated_package_is_valid(self, validate: Validate, full_package: Doc) -> None:
        assert validate("production-package", full_package) == []

    def test_footage_shot_with_its_clip_range_is_valid(
        self, validate: Validate, package: Doc, shot: Doc
    ) -> None:
        shot.update(origin="footage", clip_id="F1", in_s=2.5, out_s=6.5)
        assert validate("production-package", package) == []

    @pytest.mark.parametrize("origin", ["generated", "title", "still"])
    def test_every_non_footage_origin_is_accepted(
        self, validate: Validate, package: Doc, shot: Doc, origin: str
    ) -> None:
        shot["origin"] = origin
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda d: d.pop("brief"), "<root>:required", id="no brief"),
            pytest.param(lambda d: d.pop("tail"), "<root>:required", id="no tail"),
            pytest.param(
                lambda d: d.update(bogus=1), "<root>:additionalProperties", id="extra key"
            ),
            pytest.param(
                lambda d: d.update(contract_version=LATER_VERSION),
                "contract_version:const",
                id="other version",
            ),
            pytest.param(lambda d: d.update(scenes=[]), "scenes:minItems", id="no scenes"),
            pytest.param(lambda d: d.update(shots=[]), "shots:minItems", id="no shots"),
            pytest.param(
                lambda d: d["brief"].update(mode="drawn"), "brief/mode:enum", id="unknown mode"
            ),
            pytest.param(
                lambda d: d["brief"].update(aspect_ratio="16x9"),
                "brief/aspect_ratio:pattern",
                id="aspect ratio spelled with x",
            ),
            pytest.param(
                lambda d: d["brief"].update(language="de"), "brief/language:const", id="not English"
            ),
            pytest.param(
                lambda d: d["brief"].update(runtime_s=0),
                "brief/runtime_s:exclusiveMinimum",
                id="zero runtime",
            ),
            pytest.param(
                lambda d: d["brief"].update(generator_profile="seedance"),
                "brief/generator_profile:pattern",
                id="profile without revision",
            ),
            pytest.param(
                lambda d: d["script"].update(format="markdown"),
                "script/format:const",
                id="script is not Fountain",
            ),
            pytest.param(
                lambda d: d["script"].update(sha256="xyz"),
                "script/sha256:pattern",
                id="bad script hash",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(planned_s="4"),
                "shots/0/planned_s:type",
                id="planned seconds as text",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(planned_s=0),
                "shots/0/planned_s:exclusiveMinimum",
                id="zero planned seconds",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(criticality="critical"),
                "shots/0/criticality:enum",
                id="unknown criticality",
            ),
            pytest.param(
                lambda d: d["shots"][0].pop("fallback"),
                "shots/0:required",
                id="shot without fallback",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(id="SH 1"),
                "shots/0/id:pattern",
                id="id with a space",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(characters=["C1", "C1"]),
                "shots/0/characters:uniqueItems",
                id="repeated character",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(origin="footage"),
                "shots/0:required",
                id="footage shot without clip range",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(clip_id="F1"),
                "shots/0:not",
                id="generated shot carrying a clip",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(in_s=1),
                "shots/0:dependentRequired",
                id="window start without its end",
            ),
            pytest.param(
                lambda d: d["shots"][0].update(origin="title", out_s=3),
                "shots/0:not",
                id="title shot carrying a clip end",
            ),
            pytest.param(
                lambda d: d.update(
                    narration=[
                        {"id": "N1", "shot_id": "SH1", "text": "Hi", "delivery_mode": "singing"}
                    ]
                ),
                "narration/0/delivery_mode:enum",
                id="unknown delivery mode",
            ),
            pytest.param(
                lambda d: d.update(audio_cues=[{"id": "AC1", "kind": "music"}]),
                "audio_cues/0:anyOf",
                id="cue with no place",
            ),
            pytest.param(
                lambda d: d.update(
                    audio_cues=[{"id": "AC1", "kind": "music", "shot_id": "SH1", "intensity": 4}]
                ),
                "audio_cues/0/intensity:maximum",
                id="intensity past 3",
            ),
            pytest.param(
                lambda d: d.update(
                    audio_cues=[{"id": "AC1", "kind": "music", "shot_id": "SH1", "file": ""}]
                ),
                "audio_cues/0/file:minLength",
                id="cue with an empty file",
            ),
            pytest.param(
                lambda d: d["scenes"][0].update(transition="cut"),
                "scenes/0:additionalProperties",
                id="scene with a transition of its own",
            ),
            pytest.param(
                lambda d: d.update(overlays=[{"id": "O1", "kind": "caption", "text": "Hi"}]),
                "overlays/0:anyOf",
                id="overlay with no place",
            ),
            pytest.param(
                lambda d: d.update(
                    overlays=[{"id": "O1", "kind": "banner", "text": "Hi", "shot_id": "SH1"}]
                ),
                "overlays/0/kind:enum",
                id="unknown overlay kind",
            ),
            pytest.param(
                lambda d: d["tail"].update(findings=[{"rule": "SHT-001"}]),
                "tail/findings/0:required",
                id="finding without message",
            ),
            pytest.param(
                lambda d: d["tail"].update(provenance={"input_hashes": {"brief": "short"}}),
                "tail/provenance/input_hashes/brief:pattern",
                id="bad provenance hash",
            ),
        ],
    )
    def test_broken_package_is_rejected(
        self, validate: Validate, package: Doc, mutation: Mutation, expected: str
    ) -> None:
        mutation(package)
        assert expected in validate("production-package", package)

    def test_footage_range_must_be_positive(
        self, validate: Validate, package: Doc, shot: Doc
    ) -> None:
        shot.update(origin="footage", clip_id="F1", in_s=0, out_s=0)
        assert validate("production-package", package) == ["shots/0/out_s:exclusiveMinimum"]


class TestTakesAndWindows:
    @pytest.mark.parametrize(
        "fields",
        [
            pytest.param({"planned_s": 1.935}, id="a fractional length"),
            pytest.param(
                {"take_s": 8, "in_s": 0.4, "out_s": 2.335, "planned_s": 1.935}, id="a trim"
            ),
            pytest.param({"take_s": 10, "song_sync": True}, id="a song-synced take"),
            pytest.param({"take_from": "SH0", "in_s": 3.871, "out_s": 5.806}, id="a reused take"),
        ],
    )
    def test_a_generated_shot_may_carry_a_take_and_a_window(
        self, validate: Validate, package: Doc, shot: Doc, fields: Doc
    ) -> None:
        shot.update(fields)
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            pytest.param({"take_s": 0}, ["shots/0/take_s:minimum"], id="a take of no length"),
            pytest.param({"take_s": 2.5}, ["shots/0/take_s:type"], id="a fractional take"),
            pytest.param(
                {"take_from": "SH0"},
                ["shots/0:required", "shots/0:required"],
                id="a reuse with no window",
            ),
            pytest.param(
                {"take_from": "SH0", "in_s": 0, "out_s": 2, "take_s": 8},
                ["shots/0:not"],
                id="a reuse that asks for a take",
            ),
            pytest.param(
                {"take_from": "SH0", "in_s": 0, "out_s": 2, "song_sync": True},
                ["shots/0:not"],
                id="a reuse that syncs a song",
            ),
            pytest.param({"song_sync": "yes"}, ["shots/0/song_sync:type"], id="sync as text"),
            pytest.param({"out_s": 2}, ["shots/0:dependentRequired"], id="a window end alone"),
        ],
    )
    def test_a_broken_take_or_window_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, fields: Doc, expected: list[str]
    ) -> None:
        shot.update(fields)
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        "fields",
        [{"take_s": 8}, {"take_from": "SH0"}, {"song_sync": True}],
        ids=["take", "reuse", "song sync"],
    )
    @pytest.mark.parametrize("origin", ["footage", "title", "still"])
    def test_only_a_generated_shot_has_a_take(
        self, validate: Validate, package: Doc, shot: Doc, fields: Doc, origin: str
    ) -> None:
        shot.update(origin=origin, **fields)
        if origin == "footage":
            shot.update(clip_id="F1", in_s=0, out_s=4)
        assert "shots/0:not" in validate("production-package", package)

    def test_a_generated_shot_still_names_no_clip(
        self, validate: Validate, package: Doc, shot: Doc
    ) -> None:
        shot.update(clip_id="F1", in_s=0, out_s=4)
        assert validate("production-package", package) == ["shots/0:not"]

    @pytest.mark.parametrize(
        ("tempo", "expected"),
        [
            ({"bpm": 124}, []),
            ({"bpm": 87.5, "beats_per_bar": 3}, []),
            ({"bpm": 0}, ["brief/song/bpm:exclusiveMinimum"]),
            ({"bpm": 120, "beats_per_bar": 0}, ["brief/song/beats_per_bar:minimum"]),
            ({"bpm": 120, "beats_per_bar": 3.5}, ["brief/song/beats_per_bar:type"]),
        ],
        ids=["a tempo", "a waltz", "no tempo", "an empty bar", "half a beat"],
    )
    def test_the_song_may_carry_its_tempo(
        self, validate: Validate, package: Doc, tempo: Doc, expected: list[str]
    ) -> None:
        package["brief"]["song"] = {"file": "song.wav", "length_s": 150.0, **tempo}
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        ("section", "expected"),
        [
            ({"name": "cold open", "start_s": 0, "silent": True}, []),
            ({"name": "intro", "start_s": 0, "silent": False}, []),
            (
                {"name": "cold open", "start_s": 0, "silent": "yes"},
                ["brief/song/sections/0/silent:type"],
            ),
        ],
        ids=["a silent padding", "said to hold music", "silence as text"],
    )
    def test_a_section_may_be_silent(
        self, validate: Validate, package: Doc, section: Doc, expected: list[str]
    ) -> None:
        package["brief"]["song"] = {"file": "song.wav", "length_s": 150.0, "sections": [section]}
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        ("folder", "expected"),
        [("..", []), ("", ["brief/film_folder:minLength"]), (3, ["brief/film_folder:type"])],
        ids=["the film above drama/", "empty", "a number"],
    )
    def test_the_brief_may_name_the_film_folder(
        self, validate: Validate, package: Doc, folder: object, expected: list[str]
    ) -> None:
        package["brief"]["film_folder"] = folder
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        ("generated", "expected"),
        [(True, []), (False, []), ("yes", ["assets/0/generated:type"])],
        ids=["a kept plate", "a photograph", "as text"],
    )
    def test_a_supplied_asset_may_say_a_generator_made_it(
        self, validate: Validate, package: Doc, generated: object, expected: list[str]
    ) -> None:
        package["assets"] = [
            {
                "id": "kept",
                "kind": "plate",
                "source": "user",
                "file": "kept.png",
                "generated": generated,
            }
        ]
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        "view",
        ["front", "three_quarter_left", "three_quarter_right", "profile_left", "profile_right"],
    )
    def test_a_picture_may_say_which_view_of_a_face_it_shows(
        self, validate: Validate, package: Doc, view: str
    ) -> None:
        package["assets"] = [
            {"id": "face", "kind": "face view", "source": "user", "file": "face.png", "view": view}
        ]
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        "view",
        [
            pytest.param("left", id="a side alone"),
            pytest.param("three_quarter", id="no side"),
            pytest.param("back", id="a view of the back"),
            pytest.param("Front", id="capital letter"),
            pytest.param(None, id="null"),
        ],
    )
    def test_a_view_that_is_not_a_word_of_the_contract_is_refused(
        self, validate: Validate, package: Doc, view: object
    ) -> None:
        package["assets"] = [
            {"id": "face", "kind": "face view", "source": "user", "file": "face.png", "view": view}
        ]
        assert validate("production-package", package) == ["assets/0/view:enum"]

    def test_a_reused_take_in_the_manifest_names_its_shot_and_window(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(take_from="SH0", in_s=3.871, out_s=5.806, planned_s=1.935)
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            ({"take_from": "SH0"}, ["shots/0:required", "shots/0:required"]),
            ({"origin": "title", "take_from": "SH0", "in_s": 0, "out_s": 2}, ["shots/0:not"]),
            ({"clip_id": "F1"}, ["shots/0:not"]),
        ],
        ids=[
            "a reuse with no window",
            "a title that reuses a take",
            "a generated shot with a clip",
        ],
    )
    def test_a_broken_manifest_window_is_refused(
        self,
        validate: Validate,
        manifest: Doc,
        manifest_shot: Doc,
        fields: Doc,
        expected: list[str],
    ) -> None:
        manifest_shot.update(fields)
        assert validate("assembly-manifest", manifest) == expected


class TestInserts:
    @pytest.mark.parametrize(
        "fields",
        [
            pytest.param({"insert_over": "SH0", "at_s": 2.5}, id="an insert"),
            pytest.param({"insert_over": "SH0", "at_s": 0, "insert_sound": "own"}, id="own sound"),
            pytest.param(
                {"insert_over": "SH0", "at_s": 3, "take_s": 4, "base_sync": True},
                id="synced to the sound under it",
            ),
            pytest.param({"first_frame": "F1"}, id="a first frame"),
            pytest.param({"first_frame": "F1", "last_frame": "F2"}, id="a first and a last frame"),
            pytest.param(
                {"insert_over": "SH0", "at_s": 1, "take_from": "SH0", "in_s": 6, "out_s": 7.5},
                id="a window of the base's own take",
            ),
        ],
    )
    def test_a_shot_may_be_an_insert_or_open_on_a_frame(
        self, validate: Validate, package: Doc, shot: Doc, fields: Doc
    ) -> None:
        shot.update(fields)
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        ("last_frame", "expected"),
        [
            pytest.param("", "pattern", id="empty"),
            pytest.param("has space", "pattern", id="a space"),
            pytest.param(7, "type", id="a number"),
            pytest.param(None, "type", id="null"),
            pytest.param(["F2"], "type", id="a list"),
        ],
    )
    def test_a_last_frame_that_is_no_asset_id_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, last_frame: object, expected: str
    ) -> None:
        shot.update(first_frame="F1", last_frame=last_frame)
        assert validate("production-package", package) == [f"shots/0/last_frame:{expected}"]

    def test_an_asset_may_be_of_kind_last_frame(
        self, validate: Validate, package: Doc, shot: Doc
    ) -> None:
        shot.update(first_frame="F1", last_frame="F2")
        package["assets"] = [
            {"id": "F1", "kind": "first frame", "source": "generate", "brief": "x"},
            {"id": "F2", "kind": "last frame", "source": "generate", "brief": "x"},
        ]
        assert validate("production-package", package) == []

    def test_footage_may_be_an_insert(self, validate: Validate, package: Doc, shot: Doc) -> None:
        shot.update(origin="footage", clip_id="F1", in_s=0, out_s=2, insert_over="SH0", at_s=4)
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            pytest.param({"insert_over": "SH0"}, ["shots/0:dependentRequired"], id="no place"),
            pytest.param({"at_s": 2}, ["shots/0:dependentRequired"], id="a place with no anchor"),
            pytest.param(
                {"insert_over": "SH0", "at_s": -0.5}, ["shots/0/at_s:minimum"], id="before it"
            ),
            pytest.param(
                {"insert_over": "SH0", "at_s": 1, "insert_sound": "mix"},
                ["shots/0/insert_sound:enum"],
                id="an unknown sound",
            ),
            pytest.param(
                {"insert_sound": "add"}, ["shots/0:dependentRequired"], id="sound on no insert"
            ),
            pytest.param(
                {"base_sync": True}, ["shots/0:dependentRequired"], id="sync on no insert"
            ),
            pytest.param(
                {"insert_over": "SH0", "at_s": 1, "base_sync": True, "song_sync": True},
                ["shots/0:not"],
                id="two sounds to follow",
            ),
            pytest.param(
                {"take_from": "SH0", "in_s": 0, "out_s": 2, "first_frame": "F1"},
                ["shots/0:not"],
                id="a reuse that opens on a frame",
            ),
            pytest.param(
                {"last_frame": "F2"},
                ["shots/0:dependentRequired"],
                id="a last frame with no first frame",
            ),
            pytest.param(
                {"take_from": "SH0", "in_s": 0, "out_s": 2, "last_frame": "F2"},
                ["shots/0:dependentRequired", "shots/0:not"],
                id="a reuse that ends on a frame",
            ),
        ],
    )
    def test_a_broken_insert_or_frame_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, fields: Doc, expected: list[str]
    ) -> None:
        shot.update(fields)
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        "fields",
        [{"base_sync": True}, {"first_frame": "F1"}, {"last_frame": "F2"}],
        ids=["base sync", "first frame", "last frame"],
    )
    @pytest.mark.parametrize("origin", ["footage", "title", "still"])
    def test_only_a_generated_shot_makes_a_request_of_its_own(
        self, validate: Validate, package: Doc, shot: Doc, fields: Doc, origin: str
    ) -> None:
        shot.update(origin=origin, insert_over="SH0", at_s=1, **fields)
        if origin == "footage":
            shot.update(clip_id="F1", in_s=0, out_s=4)
        assert "shots/0:not" in validate("production-package", package)

    def test_an_insert_in_the_manifest_names_its_anchor_place_and_sound(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(insert_over="SH0", at_s=2.5, insert_sound="add")
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            ({"insert_over": "SH0"}, ["shots/0:dependentRequired"]),
            (
                {"insert_over": "SH0", "at_s": 1, "insert_sound": "loud"},
                ["shots/0/insert_sound:enum"],
            ),
            (
                {"insert_over": "SH0", "at_s": 1, "base_sync": True},
                ["shots/0:additionalProperties"],
            ),
        ],
        ids=["no place", "an unknown sound", "a package field"],
    )
    def test_a_broken_manifest_insert_is_refused(
        self,
        validate: Validate,
        manifest: Doc,
        manifest_shot: Doc,
        fields: Doc,
        expected: list[str],
    ) -> None:
        manifest_shot.update(fields)
        assert validate("assembly-manifest", manifest) == expected


SUBJECT = {"id": "C1", "screen": "left", "facing": "right"}
STAGING = {"camera_side": "a", "subjects": [SUBJECT]}
TRACKED_STATE = {"id": "P1", "state": "health", "level": 1}


class TestShotStagingAndTracking:
    @pytest.mark.parametrize(
        "staging",
        [
            pytest.param({"camera_side": "a", "subjects": []}, id="nobody in the frame"),
            pytest.param({"camera_side": "b", "subjects": [SUBJECT]}, id="the other side"),
            pytest.param({**STAGING, "reason": "The door swings shut."}, id="with a reason"),
            pytest.param(
                {"camera_side": "a", "subjects": [SUBJECT, {**SUBJECT, "id": "P1"}]},
                id="two subjects",
            ),
        ],
    )
    def test_a_staging_is_accepted(
        self, validate: Validate, package: Doc, shot: Doc, staging: Doc
    ) -> None:
        shot["staging"] = staging
        assert validate("production-package", package) == []

    @pytest.mark.parametrize("screen", ["left", "center", "right"])
    def test_every_place_across_the_frame_is_accepted(
        self, validate: Validate, package: Doc, shot: Doc, screen: str
    ) -> None:
        shot["staging"] = {"camera_side": "a", "subjects": [{**SUBJECT, "screen": screen}]}
        assert validate("production-package", package) == []

    @pytest.mark.parametrize("facing", ["left", "right", "camera", "away"])
    def test_every_facing_is_accepted(
        self, validate: Validate, package: Doc, shot: Doc, facing: str
    ) -> None:
        shot["staging"] = {"camera_side": "a", "subjects": [{**SUBJECT, "facing": facing}]}
        assert validate("production-package", package) == []

    @pytest.mark.parametrize("turn", ["front", "three_quarter", "profile", "back"])
    def test_every_turn_of_the_face_is_accepted(
        self, validate: Validate, package: Doc, shot: Doc, turn: str
    ) -> None:
        shot["staging"] = {"camera_side": "a", "subjects": [{**SUBJECT, "turn": turn}]}
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        ("turn", "expected"),
        [
            pytest.param("sideways", ["shots/0/staging/subjects/0/turn:enum"], id="unknown turn"),
            pytest.param("Front", ["shots/0/staging/subjects/0/turn:enum"], id="capital letter"),
            pytest.param("", ["shots/0/staging/subjects/0/turn:enum"], id="empty"),
            pytest.param(1, ["shots/0/staging/subjects/0/turn:enum"], id="a number"),
            pytest.param(None, ["shots/0/staging/subjects/0/turn:enum"], id="null"),
        ],
    )
    def test_a_turn_that_is_not_a_word_of_the_contract_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, turn: object, expected: list[str]
    ) -> None:
        shot["staging"] = {"camera_side": "a", "subjects": [{**SUBJECT, "turn": turn}]}
        assert validate("production-package", package) == expected

    @pytest.mark.parametrize(
        "tracked",
        [
            pytest.param([], id="nothing tracked"),
            pytest.param([TRACKED_STATE], id="one state"),
            pytest.param([{**TRACKED_STATE, "level": 0}], id="untouched"),
            pytest.param([{**TRACKED_STATE, "level": 2.0}], id="a whole number with a point"),
            pytest.param(
                [TRACKED_STATE, {**TRACKED_STATE, "state": "integrity"}], id="two states of one id"
            ),
        ],
    )
    def test_tracked_levels_are_accepted(
        self, validate: Validate, package: Doc, shot: Doc, tracked: list[Doc]
    ) -> None:
        shot["tracked"] = tracked
        assert validate("production-package", package) == []

    @pytest.mark.parametrize(
        ("staging", "expected"),
        [
            pytest.param({"subjects": []}, "shots/0/staging:required", id="no camera side"),
            pytest.param({"camera_side": "a"}, "shots/0/staging:required", id="no subjects"),
            pytest.param(
                {**STAGING, "camera_side": "c"}, "shots/0/staging/camera_side:enum", id="side c"
            ),
            pytest.param(
                {**STAGING, "camera_side": "A"}, "shots/0/staging/camera_side:enum", id="side A"
            ),
            pytest.param(
                {**STAGING, "subjects": SUBJECT}, "shots/0/staging/subjects:type", id="no list"
            ),
            pytest.param(
                {**STAGING, "reason": ""}, "shots/0/staging/reason:minLength", id="empty reason"
            ),
            pytest.param(
                {**STAGING, "angle": "low"}, "shots/0/staging:additionalProperties", id="extra"
            ),
            pytest.param(
                {**STAGING, "subjects": [{"id": "C1", "screen": "left"}]},
                "shots/0/staging/subjects/0:required",
                id="subject without facing",
            ),
            pytest.param(
                {**STAGING, "subjects": [{"id": "C1", "facing": "left"}]},
                "shots/0/staging/subjects/0:required",
                id="subject without screen",
            ),
            pytest.param(
                {**STAGING, "subjects": [{"screen": "left", "facing": "left"}]},
                "shots/0/staging/subjects/0:required",
                id="subject without id",
            ),
            pytest.param(
                {**STAGING, "subjects": [{**SUBJECT, "screen": "middle"}]},
                "shots/0/staging/subjects/0/screen:enum",
                id="unknown place",
            ),
            pytest.param(
                {**STAGING, "subjects": [{**SUBJECT, "facing": "up"}]},
                "shots/0/staging/subjects/0/facing:enum",
                id="unknown facing",
            ),
            pytest.param(
                {**STAGING, "subjects": [{**SUBJECT, "id": "C 1"}]},
                "shots/0/staging/subjects/0/id:pattern",
                id="id with a space",
            ),
            pytest.param(
                {**STAGING, "subjects": [{**SUBJECT, "depth": 2}]},
                "shots/0/staging/subjects/0:additionalProperties",
                id="subject with an extra member",
            ),
            pytest.param([STAGING], "shots/0/staging:type", id="a list for the staging"),
            pytest.param(None, "shots/0/staging:type", id="null"),
        ],
    )
    def test_a_malformed_staging_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, staging: object, expected: str
    ) -> None:
        shot["staging"] = staging
        assert validate("production-package", package) == [expected]

    @pytest.mark.parametrize(
        ("tracked", "expected"),
        [
            pytest.param(TRACKED_STATE, "shots/0/tracked:type", id="no list"),
            pytest.param(None, "shots/0/tracked:type", id="null"),
            pytest.param(
                [{"id": "P1", "state": "health"}], "shots/0/tracked/0:required", id="no level"
            ),
            pytest.param([{"id": "P1", "level": 1}], "shots/0/tracked/0:required", id="no state"),
            pytest.param(
                [{"state": "health", "level": 1}], "shots/0/tracked/0:required", id="no id"
            ),
            pytest.param(
                [{**TRACKED_STATE, "level": -1}],
                "shots/0/tracked/0/level:minimum",
                id="a negative level",
            ),
            pytest.param(
                [{**TRACKED_STATE, "level": 1.5}],
                "shots/0/tracked/0/level:type",
                id="a fractional level",
            ),
            pytest.param(
                [{**TRACKED_STATE, "level": "2"}],
                "shots/0/tracked/0/level:type",
                id="a level written as text",
            ),
            pytest.param(
                [{**TRACKED_STATE, "state": ""}],
                "shots/0/tracked/0/state:minLength",
                id="an empty state",
            ),
            pytest.param(
                [{**TRACKED_STATE, "id": "P 1"}],
                "shots/0/tracked/0/id:pattern",
                id="id with a space",
            ),
            pytest.param(
                [{**TRACKED_STATE, "since": "SH0"}],
                "shots/0/tracked/0:additionalProperties",
                id="an extra member",
            ),
        ],
    )
    def test_a_malformed_tracked_list_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, tracked: object, expected: str
    ) -> None:
        shot["tracked"] = tracked
        assert validate("production-package", package) == [expected]


@pytest.fixture
def manifest_shot() -> Doc:
    return {
        "shot_id": "SH1",
        "scene_id": "SC1",
        "order": 1,
        "origin": "generated",
        "status": "planned",
        "planned_s": 4,
    }


@pytest.fixture
def manifest(schemas: dict[str, Doc], manifest_shot: Doc) -> Doc:
    return {
        "contract_version": _pinned(schemas, "assembly-manifest"),
        "manifest_id": "demo-manifest",
        "created_at": "2026-10-19T12:00:00Z",
        "project": {"timeline_fps": 24, "width": 1080, "height": 1920},
        "shots": [manifest_shot],
    }


@pytest.fixture
def manifest_stem(manifest: Doc) -> Doc:
    stem: Doc = {"stem_id": "ST1", "kind": "voice", "status": "planned"}
    manifest["stems"] = [stem]
    return stem


@pytest.fixture
def manifest_cue(manifest: Doc) -> Doc:
    cue: Doc = {
        "cue_id": "CU1",
        "kind": "caption",
        "text": "It is time.",
        "start_s": 0.5,
        "end_s": 2,
        "timing_source": "shot",
    }
    manifest["cues"] = [cue]
    return cue


@pytest.fixture
def full_manifest(manifest: Doc, qc_record: Doc) -> Doc:
    manifest["sources"] = {
        "package_id": "demo-package",
        "plan_id": "demo-plan",
        "ledger_ids": ["L1"],
    }
    manifest["film_folder"] = ".."
    manifest["project"].update(
        name="Keep the light",
        fps_reason="every clip is 24 fps",
        audio_rate=48000,
        language="en",
        platform="instagram_reels",
        loudness_target={"integrated_lufs": -14, "true_peak_dbtp": -1},
        disclosure={"ai_generated": True, "markers": True},
        gap_policy="hold",
        media_root="/work/demo",
        fit="fill",
        take_sound="by_content",
    )
    manifest["shots"][0].update(
        status="ok",
        attempt=2,
        file="plates/sh1.mp4",
        sha256=SHA,
        source_in_frame=0,
        source_out_frame=97,
        transition_in="dissolve",
        audio_content="speech_lipsync",
        generation={
            "provider": "fal",
            "model": "bytedance/seedance-2.5/text-to-video",
            "seed": 42,
            "prompt": "A lighthouse at dusk",
            "reference_ids": ["AS1"],
            "request_id": "req-1",
            "ledger_tool_use_id": "toolu_01",
        },
        continuity_from="SH0",
        criticality="must",
        fallback="black",
        qc=[qc_record],
        note="relay from the last frame of SH0",
    )
    manifest["shots"] += [
        {
            "shot_id": "SH2",
            "scene_id": "SC1",
            "order": 2,
            "origin": "footage",
            "status": "planned",
            "planned_s": 3.5,
            "clip_id": "F1",
            "in_s": 2.5,
            "out_s": 6,
        },
        {
            "shot_id": "SH3",
            "scene_id": "SC2",
            "order": 3,
            "origin": "footage",
            "status": "ok",
            "planned_s": 2,
            "file": "clips/a.mov",
            "sha256": SHA,
            "source_in_frame": 60,
            "source_out_frame": 108,
        },
        {
            "shot_id": "SH4",
            "scene_id": "SC2",
            "order": 4,
            "origin": "title",
            "status": "ok",
            "planned_s": 2,
            "fallback": "skip",
        },
        {
            "shot_id": "SH5",
            "scene_id": "SC2",
            "order": 5,
            "origin": "still",
            "status": "stale",
            "planned_s": 2,
            "file": "stills/end.png",
            "sha256": SHA,
        },
    ]
    manifest["stems"] = [
        {
            "stem_id": "ST1",
            "kind": "voice",
            "status": "ok",
            "file": "voice/n1.wav",
            "sha256": SHA,
            "shot_id": "SH1",
            "offset_s": 0.4,
            "duration_s": 1.4,
            "gain_db": -3,
            "duck_priority": 0,
            "lip_sync": True,
            "voice": {
                "speaker_id": "C1",
                "text": "It is time.",
                "language": "en",
                "voice_id": "v1",
                "model": "eleven_v3",
                "alignment_file": "voice/n1.json",
            },
            "note": "lip-synced to SH1",
        },
        {"stem_id": "ST2", "kind": "music", "status": "planned", "duck_priority": 2},
    ]
    manifest["cues"] = [
        {
            "cue_id": "CU1",
            "kind": "caption",
            "text": "It is time.",
            "shot_id": "SH1",
            "start_s": 0.4,
            "end_s": 1.8,
            "timing_source": "alignment",
            "speaker_id": "C1",
            "stem_id": "ST1",
        },
        {
            "cue_id": "CU2",
            "kind": "title",
            "text": "Keep the light",
            "shot_id": "SH4",
            "start_s": 0,
            "end_s": 2,
            "timing_source": "manual",
        },
    ]
    return manifest


class TestHeightsSizesAndHiddenFaces:
    @pytest.mark.parametrize("height", [0.5, 170, 100000])
    def test_a_character_may_have_a_height(
        self, validate: Validate, full_package: Doc, height: float
    ) -> None:
        full_package["characters"][0]["height_cm"] = height
        assert validate("production-package", full_package) == []

    @pytest.mark.parametrize(
        ("height", "expected"),
        [
            pytest.param(0, ["characters/0/height_cm:exclusiveMinimum"], id="zero"),
            pytest.param(-5, ["characters/0/height_cm:exclusiveMinimum"], id="negative"),
            pytest.param(100001, ["characters/0/height_cm:maximum"], id="past the bound"),
            pytest.param("tall", ["characters/0/height_cm:type"], id="a word"),
            pytest.param(None, ["characters/0/height_cm:type"], id="null"),
        ],
    )
    def test_a_height_that_is_no_length_is_refused(
        self, validate: Validate, full_package: Doc, height: object, expected: list[str]
    ) -> None:
        full_package["characters"][0]["height_cm"] = height
        assert validate("production-package", full_package) == expected

    @pytest.mark.parametrize("axis", ["height", "length", "width"])
    def test_a_prop_may_have_a_size_along_any_axis(
        self, validate: Validate, full_package: Doc, axis: str
    ) -> None:
        full_package["props"][0].update(size_cm=60, size_axis=axis)
        assert validate("production-package", full_package) == []

    def test_a_prop_may_have_no_size_at_all(self, validate: Validate, full_package: Doc) -> None:
        del full_package["props"][0]["size_cm"], full_package["props"][0]["size_axis"]
        assert validate("production-package", full_package) == []

    @pytest.mark.parametrize(
        ("edit", "expected"),
        [
            pytest.param(
                lambda prop: prop.pop("size_axis"),
                ["props/0:dependentRequired"],
                id="a size with no axis",
            ),
            pytest.param(
                lambda prop: prop.pop("size_cm"),
                ["props/0:dependentRequired"],
                id="an axis with no size",
            ),
            pytest.param(
                lambda prop: prop.update(size_cm=0),
                ["props/0/size_cm:exclusiveMinimum"],
                id="zero size",
            ),
            pytest.param(
                lambda prop: prop.update(size_cm=100001),
                ["props/0/size_cm:maximum"],
                id="past the bound",
            ),
            pytest.param(
                lambda prop: prop.update(size_axis="depth"),
                ["props/0/size_axis:enum"],
                id="unknown axis",
            ),
            pytest.param(
                lambda prop: prop.update(size_axis=None),
                ["props/0/size_axis:enum"],
                id="null axis",
            ),
        ],
    )
    def test_a_size_that_breaks_the_contract_is_refused(
        self,
        validate: Validate,
        full_package: Doc,
        edit: Callable[[Doc], object],
        expected: list[str],
    ) -> None:
        edit(full_package["props"][0])
        assert validate("production-package", full_package) == expected

    @pytest.mark.parametrize("face", ["out_of_frame", "hidden"])
    def test_a_staged_subject_may_keep_its_face_from_the_picture(
        self, validate: Validate, package: Doc, shot: Doc, face: str
    ) -> None:
        shot["staging"] = {"camera_side": "a", "subjects": [{**SUBJECT, "face": face}]}
        assert validate("production-package", package) == []

    @pytest.mark.parametrize("face", ["blurred", "Hidden", "", 1, None])
    def test_a_face_that_is_not_a_word_of_the_contract_is_refused(
        self, validate: Validate, package: Doc, shot: Doc, face: object
    ) -> None:
        shot["staging"] = {"camera_side": "a", "subjects": [{**SUBJECT, "face": face}]}
        assert validate("production-package", package) == ["shots/0/staging/subjects/0/face:enum"]


class TestAssemblyManifest:
    def test_minimal_manifest_is_valid(self, validate: Validate, manifest: Doc) -> None:
        assert validate("assembly-manifest", manifest) == []

    def test_fully_populated_manifest_is_valid(
        self, validate: Validate, full_manifest: Doc
    ) -> None:
        assert validate("assembly-manifest", full_manifest) == []

    @pytest.mark.parametrize("fps", [24, 23.976, 29.97, 30, 60])
    def test_any_positive_frame_rate_is_accepted(
        self, validate: Validate, manifest: Doc, fps: float
    ) -> None:
        manifest["project"]["timeline_fps"] = fps
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("policy", ["black", "hold", "title"])
    def test_every_gap_policy_is_accepted(
        self, validate: Validate, manifest: Doc, policy: str
    ) -> None:
        manifest["project"]["gap_policy"] = policy
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("key", ["width", "height"])
    def test_the_picture_size_is_in_whole_pixels(
        self, validate: Validate, manifest: Doc, key: str
    ) -> None:
        manifest["project"][key] = 1080.5
        assert validate("assembly-manifest", manifest) == [f"project/{key}:type"]

    @pytest.mark.parametrize("key", ["width", "height"])
    def test_a_picture_side_of_one_pixel_is_the_smallest_accepted(
        self, validate: Validate, manifest: Doc, key: str
    ) -> None:
        manifest["project"][key] = 1
        assert validate("assembly-manifest", manifest) == []
        manifest["project"][key] = 0
        assert validate("assembly-manifest", manifest) == [f"project/{key}:minimum"]

    @pytest.mark.parametrize(
        ("folder", "expected"),
        [("..", []), ("../MyFilm", []), ("", ["film_folder:minLength"]), (3, ["film_folder:type"])],
        ids=["the film above resolve/", "a sibling folder", "empty", "a number"],
    )
    def test_the_manifest_may_name_the_film_folder(
        self, validate: Validate, manifest: Doc, folder: object, expected: list[str]
    ) -> None:
        manifest["film_folder"] = folder
        assert validate("assembly-manifest", manifest) == expected

    @pytest.mark.parametrize("missing", ["manifest_id", "created_at", "project", "shots"])
    def test_a_missing_top_level_key_is_the_only_complaint(
        self, validate: Validate, manifest: Doc, missing: str
    ) -> None:
        del manifest[missing]
        assert validate("assembly-manifest", manifest) == ["<root>:required"]

    @pytest.mark.parametrize("missing", ["timeline_fps", "width", "height"])
    def test_a_project_needs_its_frame_rate_and_picture_size(
        self, validate: Validate, manifest: Doc, missing: str
    ) -> None:
        del manifest["project"][missing]
        assert validate("assembly-manifest", manifest) == ["project:required"]

    @pytest.mark.parametrize("rate", [8000, 44100, 48000, 96000])
    def test_an_audio_rate_from_8000_hz_up_is_accepted(
        self, validate: Validate, manifest: Doc, rate: int
    ) -> None:
        manifest["project"]["audio_rate"] = rate
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("rate", "keyword"), [(7999, "minimum"), (0, "minimum"), (48000.5, "type")]
    )
    def test_an_audio_rate_below_8000_hz_or_fractional_is_rejected(
        self, validate: Validate, manifest: Doc, rate: float, keyword: str
    ) -> None:
        manifest["project"]["audio_rate"] = rate
        assert validate("assembly-manifest", manifest) == [f"project/audio_rate:{keyword}"]

    @pytest.mark.parametrize("lufs", [-70, -23, -14.5, 0])
    def test_a_loudness_target_from_silence_to_full_scale_is_accepted(
        self, validate: Validate, manifest: Doc, lufs: float
    ) -> None:
        manifest["project"]["loudness_target"] = {"integrated_lufs": lufs}
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("lufs", "limit"), [(-70.1, "minimum"), (-100, "minimum"), (0.1, "maximum"), (5, "maximum")]
    )
    def test_a_loudness_target_off_the_meter_scale_is_rejected(
        self, validate: Validate, manifest: Doc, lufs: float, limit: str
    ) -> None:
        manifest["project"]["loudness_target"] = {"integrated_lufs": lufs}
        assert validate("assembly-manifest", manifest) == [
            f"project/loudness_target/integrated_lufs:{limit}"
        ]

    @pytest.mark.parametrize("peak", [-30, -1, 0])
    def test_a_true_peak_ceiling_up_to_full_scale_is_accepted(
        self, validate: Validate, manifest: Doc, peak: float
    ) -> None:
        manifest["project"]["loudness_target"] = {"integrated_lufs": -14, "true_peak_dbtp": peak}
        assert validate("assembly-manifest", manifest) == []

    def test_a_true_peak_ceiling_above_full_scale_is_rejected(
        self, validate: Validate, manifest: Doc
    ) -> None:
        manifest["project"]["loudness_target"] = {"integrated_lufs": -14, "true_peak_dbtp": 0.1}
        assert validate("assembly-manifest", manifest) == [
            "project/loudness_target/true_peak_dbtp:maximum"
        ]

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda d: d.pop("project"), "<root>:required", id="no project"),
            pytest.param(lambda d: d.pop("shots"), "<root>:required", id="no shots key"),
            pytest.param(lambda d: d.pop("manifest_id"), "<root>:required", id="no id"),
            pytest.param(
                lambda d: d.update(bogus=1), "<root>:additionalProperties", id="extra key"
            ),
            pytest.param(
                lambda d: d.update(contract_version=EARLIER_VERSION),
                "contract_version:const",
                id="other version",
            ),
            pytest.param(lambda d: d.update(shots=[]), "shots:minItems", id="no shots"),
            pytest.param(
                lambda d: d.update(created_at="yesterday"),
                "created_at:pattern",
                id="free-text time",
            ),
            pytest.param(
                lambda d: d.update(manifest_id="demo manifest"),
                "manifest_id:pattern",
                id="id with a space",
            ),
            pytest.param(
                lambda d: d.update(sources={"package_id": "a b"}),
                "sources/package_id:pattern",
                id="source id with a space",
            ),
            pytest.param(
                lambda d: d.update(sources={"plan": "x"}),
                "sources:additionalProperties",
                id="unknown source",
            ),
            pytest.param(
                lambda d: d["project"].pop("timeline_fps"),
                "project:required",
                id="no frame rate",
            ),
            pytest.param(
                lambda d: d["project"].update(timeline_fps=0),
                "project/timeline_fps:exclusiveMinimum",
                id="zero frame rate",
            ),
            pytest.param(
                lambda d: d["project"].update(width=0), "project/width:minimum", id="zero width"
            ),
            pytest.param(
                lambda d: d["project"].update(height=1920.5),
                "project/height:type",
                id="fractional height",
            ),
            pytest.param(
                lambda d: d["project"].update(audio_rate=100),
                "project/audio_rate:minimum",
                id="audio rate too low",
            ),
            pytest.param(
                lambda d: d["project"].update(gap_policy="skip"),
                "project/gap_policy:enum",
                id="skip is a shot fallback and no project gap policy",
            ),
            pytest.param(
                lambda d: d["project"].update(loudness_target={"integrated_lufs": 5}),
                "project/loudness_target/integrated_lufs:maximum",
                id="loudness above full scale",
            ),
            pytest.param(
                lambda d: d["project"].update(loudness_target={"true_peak_dbtp": -1}),
                "project/loudness_target:required",
                id="peak without a loudness",
            ),
            pytest.param(
                lambda d: d["project"].update(disclosure={"markers": True}),
                "project/disclosure:required",
                id="disclosure without its main flag",
            ),
            pytest.param(
                lambda d: d["project"].update(name=""), "project/name:minLength", id="empty name"
            ),
            pytest.param(
                lambda d: d["project"].update(bogus=1),
                "project:additionalProperties",
                id="unknown project key",
            ),
        ],
    )
    def test_broken_manifest_is_rejected(
        self, validate: Validate, manifest: Doc, mutation: Mutation, expected: str
    ) -> None:
        mutation(manifest)
        assert expected in validate("assembly-manifest", manifest)

    def test_shots_are_checked_one_by_one(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        broken = copy.deepcopy(manifest_shot)
        broken.update(shot_id="SH2", order=2, status="done")
        manifest["shots"].append(broken)
        assert validate("assembly-manifest", manifest) == ["shots/1/status:enum"]


class TestAssemblyShots:
    @pytest.mark.parametrize("status", ["planned", "ok", "missing", "refused", "stale"])
    def test_every_status_is_accepted_for_a_shot_with_its_file(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, status: str
    ) -> None:
        manifest_shot.update(status=status, file="plates/sh1.mp4", sha256=SHA)
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("origin", ["generated", "footage", "title", "still"])
    def test_every_origin_is_accepted_when_the_shot_is_missing(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, origin: str
    ) -> None:
        manifest_shot.update(origin=origin, status="missing")
        assert validate("assembly-manifest", manifest) == []

    def test_a_footage_skeleton_names_its_clip_range_and_no_file(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(origin="footage", clip_id="F1", in_s=2.5, out_s=6)
        assert validate("assembly-manifest", manifest) == []

    def test_a_footage_shot_may_say_its_clip_is_graded_and_only_with_a_boolean(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(origin="footage", clip_id="F1", in_s=2.5, out_s=6, graded=True)
        assert validate("assembly-manifest", manifest) == []

        manifest_shot["graded"] = "yes"
        assert "shots/0/graded:type" in validate("assembly-manifest", manifest)

    def test_a_title_card_needs_no_file_even_when_ok(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(origin="title", status="ok")
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("origin", ["generated", "footage", "still"])
    def test_an_ok_shot_with_a_file_but_no_hash_is_rejected(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, origin: str
    ) -> None:
        manifest_shot.update(origin=origin, status="ok", file="a.mp4")
        assert "shots/0:required" in validate("assembly-manifest", manifest)

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda s: s.pop("status"), "shots/0:required", id="no status"),
            pytest.param(lambda s: s.pop("planned_s"), "shots/0:required", id="no planned time"),
            pytest.param(lambda s: s.update(status="done"), "shots/0/status:enum", id="bad status"),
            pytest.param(
                lambda s: s.update(origin="drawn"), "shots/0/origin:enum", id="bad origin"
            ),
            pytest.param(lambda s: s.update(order=0), "shots/0/order:minimum", id="order zero"),
            pytest.param(
                lambda s: s.update(planned_s=0),
                "shots/0/planned_s:exclusiveMinimum",
                id="zero planned seconds",
            ),
            pytest.param(
                lambda s: s.update(shot_id="SH 1"),
                "shots/0/shot_id:pattern",
                id="id with a space",
            ),
            pytest.param(
                lambda s: s.update(attempt=0), "shots/0/attempt:minimum", id="attempt zero"
            ),
            pytest.param(
                lambda s: s.update(sha256=SHA.upper()),
                "shots/0/sha256:pattern",
                id="uppercase hash",
            ),
            pytest.param(lambda s: s.update(file=""), "shots/0/file:minLength", id="empty file"),
            pytest.param(
                lambda s: s.update(status="ok"), "shots/0:required", id="ok without a file"
            ),
            pytest.param(
                lambda s: s.update(status="stale", file="a.mp4"),
                "shots/0:required",
                id="stale without a hash",
            ),
            pytest.param(
                lambda s: s.update(origin="footage"),
                "shots/0:required",
                id="planned footage without a clip range",
            ),
            pytest.param(
                lambda s: s.update(clip_id="F1"),
                "shots/0:not",
                id="generated shot carrying a clip",
            ),
            pytest.param(
                lambda s: s.update(origin="title", in_s=1),
                "shots/0:not",
                id="title card carrying a clip start",
            ),
            pytest.param(
                lambda s: s.update(source_in_frame=0),
                "shots/0:dependentRequired",
                id="source start without its end",
            ),
            pytest.param(
                lambda s: s.update(source_out_frame=48),
                "shots/0:dependentRequired",
                id="source end without its start",
            ),
            pytest.param(
                lambda s: s.update(source_in_frame=0, source_out_frame=0),
                "shots/0/source_out_frame:minimum",
                id="source end at zero",
            ),
            pytest.param(
                lambda s: s.update(source_in_frame=-1, source_out_frame=5),
                "shots/0/source_in_frame:minimum",
                id="source start below zero",
            ),
            pytest.param(
                lambda s: s.update(transition_in="wipe"),
                "shots/0/transition_in:enum",
                id="unknown transition",
            ),
            pytest.param(
                lambda s: s.update(audio_content="music"),
                "shots/0/audio_content:enum",
                id="unknown audio content",
            ),
            pytest.param(
                lambda s: s.update(criticality="critical"),
                "shots/0/criticality:enum",
                id="unknown criticality",
            ),
            pytest.param(
                lambda s: s.update(fallback="freeze"),
                "shots/0/fallback:enum",
                id="unknown fallback",
            ),
            pytest.param(
                lambda s: s.update(continuity_from="SH 0"),
                "shots/0/continuity_from:pattern",
                id="continuity id with a space",
            ),
            pytest.param(
                lambda s: s.update(generation={"seed": 1.5}),
                "shots/0/generation/seed:type",
                id="fractional seed",
            ),
            pytest.param(
                lambda s: s.update(generation={"reference_ids": ["A1", "A1"]}),
                "shots/0/generation/reference_ids:uniqueItems",
                id="repeated reference",
            ),
            pytest.param(
                lambda s: s.update(generation={"cost": 1}),
                "shots/0/generation:additionalProperties",
                id="unknown generation key",
            ),
            pytest.param(
                lambda s: s.update(bogus=1), "shots/0:additionalProperties", id="extra key"
            ),
        ],
    )
    def test_broken_shot_is_rejected(
        self,
        validate: Validate,
        manifest: Doc,
        manifest_shot: Doc,
        mutation: Mutation,
        expected: str,
    ) -> None:
        mutation(manifest_shot)
        assert expected in validate("assembly-manifest", manifest)

    @pytest.mark.parametrize("seed", [0, 42, "a1b2"])
    def test_a_seed_may_be_a_number_or_a_text(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, seed: object
    ) -> None:
        manifest_shot["generation"] = {"seed": seed}
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("missing", "setup"),
        [
            pytest.param("shot_id", {}, id="shot id"),
            pytest.param("scene_id", {}, id="scene id"),
            pytest.param("order", {}, id="order"),
            pytest.param("planned_s", {}, id="planned seconds"),
            pytest.param("origin", {}, id="origin"),
            pytest.param("origin", {"status": "ok"}, id="origin of an ok shot"),
            pytest.param("status", {}, id="status"),
            pytest.param("status", {"origin": "footage"}, id="status of a footage shot"),
        ],
    )
    def test_a_missing_required_key_is_the_only_complaint(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, missing: str, setup: Doc
    ) -> None:
        manifest_shot.update(setup)
        del manifest_shot[missing]
        assert validate("assembly-manifest", manifest) == ["shots/0:required"]

    def test_a_shot_without_an_origin_is_refused_for_the_origin(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        del manifest_shot["origin"]
        manifest_shot["clip_id"] = "F1"
        assert validate("assembly-manifest", manifest) == ["shots/0:required"]

    @pytest.mark.parametrize(
        "have", [{"file": "a.mp4"}, {"sha256": SHA}], ids=["file only", "hash only"]
    )
    def test_an_ok_shot_needs_its_file_and_its_hash_together(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, have: Doc
    ) -> None:
        manifest_shot.update(status="ok", **have)
        assert validate("assembly-manifest", manifest) == ["shots/0:required"]

    @pytest.mark.parametrize(
        ("given", "expected"),
        [
            (("clip_id", "in_s"), ["shots/0:dependentRequired", "shots/0:required"]),
            (("clip_id", "out_s"), ["shots/0:dependentRequired", "shots/0:required"]),
            (("in_s", "out_s"), ["shots/0:required"]),
        ],
        ids=["no end", "no start", "no clip"],
    )
    def test_a_planned_footage_shot_needs_the_whole_clip_range(
        self,
        validate: Validate,
        manifest: Doc,
        manifest_shot: Doc,
        given: tuple[str, str],
        expected: list[str],
    ) -> None:
        values = {"clip_id": "F1", "in_s": 1, "out_s": 3}
        manifest_shot.update(origin="footage", **{key: values[key] for key in given})
        assert validate("assembly-manifest", manifest) == expected

    def test_a_clip_range_may_start_at_zero(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(origin="footage", clip_id="F1", in_s=0, out_s=0.04)
        assert validate("assembly-manifest", manifest) == []

    def test_a_clip_range_cannot_start_before_zero(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(origin="footage", clip_id="F1", in_s=-0.1, out_s=3)
        assert validate("assembly-manifest", manifest) == ["shots/0/in_s:minimum"]

    def test_a_clip_range_cannot_end_at_zero(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(origin="footage", clip_id="F1", in_s=0, out_s=0)
        assert validate("assembly-manifest", manifest) == ["shots/0/out_s:exclusiveMinimum"]

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            *[("transition_in", choice) for choice in ("cut", "continuous", "dissolve")],
            *[("audio_content", choice) for choice in ("none", "ambience", "speech_lipsync")],
            *[("criticality", choice) for choice in ("must", "should", "may")],
            *[("fallback", choice) for choice in ("black", "hold", "title", "skip")],
        ],
    )
    def test_every_listed_choice_is_accepted(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, field: str, value: str
    ) -> None:
        manifest_shot[field] = value
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        "field",
        ["order", "attempt", "source_in_frame", "source_out_frame"],
    )
    def test_counts_are_whole_numbers(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, field: str
    ) -> None:
        manifest_shot.update(source_in_frame=0, source_out_frame=8)
        manifest_shot[field] = 3.5
        assert validate("assembly-manifest", manifest) == [f"shots/0/{field}:type"]


QC_ENUMS = {
    "category": ["picture", "motion", "continuity", "sound", "speech", "technical"],
    "severity": ["fyi", "issue", "blocker"],
    "disposition": ["open", "will_fix", "best_possible", "creative_intent"],
    "source": ["judge", "agent", "user", "check"],
    "decided_by": ["user", "agent", "none"],
}
QC_REQUIRED = ["code", "category", "severity", "disposition", "source", "decided_by"]


@pytest.fixture
def qc_record() -> Doc:
    return {
        "code": "frame_rate_drift",
        "category": "technical",
        "severity": "issue",
        "disposition": "open",
        "source": "check",
        "decided_by": "none",
    }


@pytest.fixture
def validate_qc_record(schemas: dict[str, Doc]) -> Callable[[object], list[str]]:
    """Checks a record against its definition alone, so that the paths start at the record."""
    own = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": schemas["assembly-manifest"]["$defs"],
        "$ref": "#/$defs/qc_record",
    }

    def run(document: object) -> list[str]:
        errors = Draft202012Validator(own).iter_errors(document)
        return sorted(
            f"{'/'.join(map(str, error.absolute_path)) or '<root>'}:{error.validator}"
            for error in errors
        )

    return run


class TestAssemblyQcRecords:
    def test_a_record_of_the_six_required_fields_is_valid(
        self, validate_qc_record: Callable[[object], list[str]], qc_record: Doc
    ) -> None:
        assert validate_qc_record(qc_record) == []

    def test_a_record_may_carry_the_span_the_evidence_and_the_decision_time(
        self, validate_qc_record: Callable[[object], list[str]], qc_record: Doc
    ) -> None:
        qc_record.update(
            from_s=1.5,
            to_s=2,
            evidence="the hand grows a sixth finger",
            decided_at="2026-11-02T10:00:00Z",
        )
        assert validate_qc_record(qc_record) == []

    @pytest.mark.parametrize(
        ("field", "value"),
        [(field, value) for field, values in QC_ENUMS.items() for value in values],
    )
    def test_every_value_of_an_enum_field_is_accepted(
        self,
        validate_qc_record: Callable[[object], list[str]],
        qc_record: Doc,
        field: str,
        value: str,
    ) -> None:
        qc_record[field] = value
        assert validate_qc_record(qc_record) == []

    @pytest.mark.parametrize("field", list(QC_ENUMS))
    def test_a_value_outside_an_enum_is_refused(
        self, validate_qc_record: Callable[[object], list[str]], qc_record: Doc, field: str
    ) -> None:
        qc_record[field] = "warn"
        assert validate_qc_record(qc_record) == [f"{field}:enum"]

    @pytest.mark.parametrize("missing", QC_REQUIRED)
    def test_each_of_the_six_fields_is_required(
        self, validate_qc_record: Callable[[object], list[str]], qc_record: Doc, missing: str
    ) -> None:
        del qc_record[missing]
        assert validate_qc_record(qc_record) == ["<root>:required"]

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda r: r.update(code=""), "code:minLength", id="empty code"),
            pytest.param(lambda r: r.update(from_s=-0.1), "from_s:minimum", id="span before zero"),
            pytest.param(lambda r: r.update(to_s=-1), "to_s:minimum", id="span end before zero"),
            pytest.param(lambda r: r.update(from_s="1"), "from_s:type", id="span start text"),
            pytest.param(lambda r: r.update(evidence=3), "evidence:type", id="evidence number"),
            pytest.param(
                lambda r: r.update(decided_at="yesterday"),
                "decided_at:pattern",
                id="decision time as words",
            ),
            pytest.param(
                lambda r: r.update(level="warn"), "<root>:additionalProperties", id="finding key"
            ),
        ],
    )
    def test_a_malformed_record_is_refused(
        self,
        validate_qc_record: Callable[[object], list[str]],
        qc_record: Doc,
        mutation: Mutation,
        expected: str,
    ) -> None:
        mutation(qc_record)
        assert validate_qc_record(qc_record) == [expected]

    def test_a_shot_may_carry_records(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, qc_record: Doc
    ) -> None:
        manifest_shot["qc"] = [qc_record, {**qc_record, "severity": "blocker", "code": "no_video"}]
        assert validate("assembly-manifest", manifest) == []


class TestAssemblyOneOhSettings:
    @pytest.mark.parametrize("value", ["fill", "fit", "crop"])
    def test_every_fit_is_accepted(self, validate: Validate, manifest: Doc, value: str) -> None:
        manifest["project"]["fit"] = value
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("value", ["by_content", "all", "none"])
    def test_every_take_sound_is_accepted(
        self, validate: Validate, manifest: Doc, value: str
    ) -> None:
        manifest["project"]["take_sound"] = value
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("field", "value"),
        [("fit", "stretch"), ("fit", ""), ("take_sound", "mute"), ("take_sound", True)],
    )
    def test_a_value_the_setting_does_not_know_is_refused(
        self, validate: Validate, manifest: Doc, field: str, value: object
    ) -> None:
        manifest["project"][field] = value
        assert validate("assembly-manifest", manifest) == [f"project/{field}:enum"]

    @pytest.mark.parametrize("sound", ["under", "add", "own", "duck"])
    def test_every_insert_sound_is_accepted(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc, sound: str
    ) -> None:
        manifest_shot.update(insert_over="SH0", at_s=1, insert_sound=sound)
        assert validate("assembly-manifest", manifest) == []

    def test_an_insert_sound_the_contract_does_not_know_is_refused(
        self, validate: Validate, manifest: Doc, manifest_shot: Doc
    ) -> None:
        manifest_shot.update(insert_over="SH0", at_s=1, insert_sound="mute")
        assert validate("assembly-manifest", manifest) == ["shots/0/insert_sound:enum"]

    @pytest.mark.parametrize("ledgers", [["L1"], ["L1", "L2"]])
    def test_the_sources_may_list_several_ledgers(
        self, validate: Validate, manifest: Doc, ledgers: list[str]
    ) -> None:
        manifest["sources"] = {"ledger_ids": ledgers}
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("ledgers", "expected"),
        [
            pytest.param([], "sources/ledger_ids:minItems", id="empty list"),
            pytest.param(["L1", "L1"], "sources/ledger_ids:uniqueItems", id="repeated ledger"),
            pytest.param(["a ledger"], "sources/ledger_ids/0:pattern", id="id with a space"),
            pytest.param("L1", "sources/ledger_ids:type", id="one id as text"),
        ],
    )
    def test_a_malformed_ledger_list_is_refused(
        self, validate: Validate, manifest: Doc, ledgers: object, expected: str
    ) -> None:
        manifest["sources"] = {"ledger_ids": ledgers}
        assert validate("assembly-manifest", manifest) == [expected]


class TestAssemblySoundAcrossCuts:
    def test_a_bed_names_its_scenes_and_may_lead_and_trail(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc
    ) -> None:
        manifest_stem.update(kind="ambience", bed_for=["SC1", "SC3"], lead_s=1, tail_s=0.5)
        assert validate("assembly-manifest", manifest) == []

    def test_a_voice_over_may_lead_its_shot(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc
    ) -> None:
        manifest_stem.update(shot_id="SH1", lead_s=0.5, tail_s=0)
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            pytest.param({"bed_for": ["SC1"], "shot_id": "SH1"}, "stems/0:not", id="bed on a shot"),
            pytest.param({"bed_for": []}, "stems/0/bed_for:minItems", id="no scene"),
            pytest.param({"bed_for": ["SC1", "SC1"]}, "stems/0/bed_for:uniqueItems", id="twice"),
            pytest.param({"bed_for": "SC1"}, "stems/0/bed_for:type", id="one scene as text"),
            pytest.param({"lead_s": -0.5}, "stems/0/lead_s:minimum", id="negative lead"),
            pytest.param({"tail_s": "1"}, "stems/0/tail_s:type", id="tail as text"),
        ],
    )
    def test_a_broken_bed_or_overlap_is_refused(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc, fields: Doc, expected: str
    ) -> None:
        manifest_stem.update(fields)
        assert validate("assembly-manifest", manifest) == [expected]

    def test_the_vocal_stem_of_the_song_names_its_file_and_hash(
        self, validate: Validate, manifest: Doc
    ) -> None:
        manifest["project"]["vocal_stem"] = {"file": "audio/song-vocals.wav", "sha256": SHA}
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("stem", "expected"),
        [
            ({"file": "v.wav"}, "project/vocal_stem:required"),
            ({"file": "v.wav", "sha256": "abc"}, "project/vocal_stem/sha256:pattern"),
            (
                {"file": "v.wav", "sha256": SHA, "gain_db": 0},
                "project/vocal_stem:additionalProperties",
            ),
        ],
        ids=["no hash", "short hash", "extra key"],
    )
    def test_a_broken_vocal_stem_is_refused(
        self, validate: Validate, manifest: Doc, stem: Doc, expected: str
    ) -> None:
        manifest["project"]["vocal_stem"] = stem
        assert validate("assembly-manifest", manifest) == [expected]


class TestAssemblyStems:
    @pytest.mark.parametrize("kind", ["voice", "music", "sfx", "ambience", "native"])
    def test_every_stem_kind_is_accepted(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc, kind: str
    ) -> None:
        manifest_stem["kind"] = kind
        assert validate("assembly-manifest", manifest) == []

    def test_a_planned_stem_needs_no_file(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc
    ) -> None:
        manifest_stem.update(kind="music", duck_priority=2)
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("status", ["ok", "stale"])
    def test_a_stem_that_is_ok_or_stale_with_file_and_hash_is_valid(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc, status: str
    ) -> None:
        manifest_stem.update(status=status, file="voice/n1.wav", sha256=SHA)
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(lambda s: s.pop("kind"), "stems/0:required", id="no kind"),
            pytest.param(lambda s: s.update(kind="podcast"), "stems/0/kind:enum", id="bad kind"),
            pytest.param(lambda s: s.update(status="done"), "stems/0/status:enum", id="bad status"),
            pytest.param(
                lambda s: s.update(stem_id="ST 1"), "stems/0/stem_id:pattern", id="id with a space"
            ),
            pytest.param(
                lambda s: s.update(status="ok"), "stems/0:required", id="ok without a file"
            ),
            pytest.param(
                lambda s: s.update(status="stale", file="a.wav"),
                "stems/0:required",
                id="stale without a hash",
            ),
            pytest.param(
                lambda s: s.update(offset_s=-1), "stems/0/offset_s:minimum", id="negative offset"
            ),
            pytest.param(
                lambda s: s.update(duration_s=0),
                "stems/0/duration_s:exclusiveMinimum",
                id="zero duration",
            ),
            pytest.param(
                lambda s: s.update(gain_db="loud"), "stems/0/gain_db:type", id="gain is a text"
            ),
            pytest.param(
                lambda s: s.update(duck_priority=-1),
                "stems/0/duck_priority:minimum",
                id="negative duck priority",
            ),
            pytest.param(
                lambda s: s.update(lip_sync="yes"), "stems/0/lip_sync:type", id="flag is a text"
            ),
            pytest.param(
                lambda s: s.update(shot_id="SH 1"),
                "stems/0/shot_id:pattern",
                id="shot id with a space",
            ),
            pytest.param(
                lambda s: s.update(voice={"accent": "soft"}),
                "stems/0/voice:additionalProperties",
                id="unknown voice key",
            ),
            pytest.param(
                lambda s: s.update(bogus=1), "stems/0:additionalProperties", id="extra key"
            ),
        ],
    )
    def test_broken_stem_is_rejected(
        self,
        validate: Validate,
        manifest: Doc,
        manifest_stem: Doc,
        mutation: Mutation,
        expected: str,
    ) -> None:
        mutation(manifest_stem)
        assert expected in validate("assembly-manifest", manifest)

    @pytest.mark.parametrize("missing", ["stem_id", "kind", "status"])
    def test_a_missing_required_key_is_the_only_complaint(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc, missing: str
    ) -> None:
        del manifest_stem[missing]
        assert validate("assembly-manifest", manifest) == ["stems/0:required"]

    @pytest.mark.parametrize(
        "have", [{"file": "a.wav"}, {"sha256": SHA}], ids=["file only", "hash only"]
    )
    def test_an_ok_stem_needs_its_file_and_its_hash_together(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc, have: Doc
    ) -> None:
        manifest_stem.update(status="ok", **have)
        assert validate("assembly-manifest", manifest) == ["stems/0:required"]

    def test_the_duck_priority_is_a_whole_number(
        self, validate: Validate, manifest: Doc, manifest_stem: Doc
    ) -> None:
        manifest_stem["duck_priority"] = 1.5
        assert validate("assembly-manifest", manifest) == ["stems/0/duck_priority:type"]


class TestAssemblyCues:
    def test_minimal_cue_is_valid(
        self, validate: Validate, manifest: Doc, manifest_cue: Doc
    ) -> None:
        assert manifest_cue["cue_id"] == "CU1"
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("kind", ["caption", "on_screen_text", "title"])
    def test_every_cue_kind_is_accepted(
        self, validate: Validate, manifest: Doc, manifest_cue: Doc, kind: str
    ) -> None:
        manifest_cue["kind"] = kind
        assert validate("assembly-manifest", manifest) == []

    def test_a_logo_cue_names_its_picture_and_needs_no_text(
        self, validate: Validate, manifest: Doc, manifest_cue: Doc
    ) -> None:
        del manifest_cue["text"]
        manifest_cue.update(
            kind="logo",
            logo={"file": "logo.png", "sha256": "a" * 64, "position": "center", "size": 1},
        )
        assert validate("assembly-manifest", manifest) == []

    def test_a_title_cue_may_fill_a_template(
        self, validate: Validate, manifest: Doc, manifest_cue: Doc
    ) -> None:
        manifest_cue.update(
            kind="title",
            template={"file": "title.setting", "sha256": "b" * 64, "fields": {"place": "Quay"}},
        )
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize("source", ["shot", "estimate", "alignment", "transcription", "manual"])
    def test_every_timing_source_is_accepted(
        self, validate: Validate, manifest: Doc, manifest_cue: Doc, source: str
    ) -> None:
        manifest_cue["timing_source"] = source
        assert validate("assembly-manifest", manifest) == []

    @pytest.mark.parametrize(
        ("mutation", "expected"),
        [
            pytest.param(
                lambda c: c.pop("timing_source"), "cues/0:required", id="no timing source"
            ),
            pytest.param(lambda c: c.pop("end_s"), "cues/0:required", id="no end"),
            pytest.param(
                lambda c: c.update(timing_source="guess"),
                "cues/0/timing_source:enum",
                id="bad timing source",
            ),
            pytest.param(
                lambda c: c.update(kind="subtitle"), "cues/0/kind:enum", id="bad cue kind"
            ),
            pytest.param(lambda c: c.update(text=""), "cues/0/text:minLength", id="empty text"),
            pytest.param(
                lambda c: c.update(cue_id="CU 1"), "cues/0/cue_id:pattern", id="id with a space"
            ),
            pytest.param(
                lambda c: c.update(start_s=-0.1), "cues/0/start_s:minimum", id="negative start"
            ),
            pytest.param(
                lambda c: c.update(end_s=0), "cues/0/end_s:exclusiveMinimum", id="end at zero"
            ),
            pytest.param(
                lambda c: c.update(stem_id="ST 1"),
                "cues/0/stem_id:pattern",
                id="stem id with a space",
            ),
            pytest.param(
                lambda c: c.update(bogus=1), "cues/0:additionalProperties", id="extra key"
            ),
        ],
    )
    def test_broken_cue_is_rejected(
        self,
        validate: Validate,
        manifest: Doc,
        manifest_cue: Doc,
        mutation: Mutation,
        expected: str,
    ) -> None:
        mutation(manifest_cue)
        assert expected in validate("assembly-manifest", manifest)

    @pytest.mark.parametrize(
        "missing", ["cue_id", "kind", "text", "start_s", "end_s", "timing_source"]
    )
    def test_a_missing_required_key_is_the_only_complaint(
        self, validate: Validate, manifest: Doc, manifest_cue: Doc, missing: str
    ) -> None:
        del manifest_cue[missing]
        assert validate("assembly-manifest", manifest) == ["cues/0:required"]
