"""The typed package: it mirrors the schema, finds items by id and orders shots as they play."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import MISSING, FrozenInstanceError, fields
from enum import StrEnum
from typing import Any

import pytest
from dramakit.package import (
    PACKAGE_LAYOUT,
    Asset,
    AudioCue,
    Beat,
    Brief,
    Camera,
    Character,
    CharacterVoice,
    Clip,
    IdentityAnchors,
    Light,
    Location,
    NarrationLine,
    Overlay,
    Package,
    Prop,
    Provenance,
    RecordedFinding,
    Scene,
    ScriptMap,
    Shot,
    StagedSubject,
    Staging,
    Tail,
    TimeRange,
    TrackedState,
)
from dramakit.package_terms import (
    FirstFrameSource,
    LightSide,
    Premise,
    StateScope,
    StyleFamily,
)

Json = dict[str, Any]
MakePackage = Callable[..., Package]

# Each model class beside the path of its definition in the schema.
DEFINITIONS: dict[type, tuple[str, ...]] = {
    Brief: ("brief",),
    ScriptMap: ("script",),
    Beat: ("beat",),
    Character: ("character",),
    IdentityAnchors: ("character", "properties", "identity_anchors"),
    CharacterVoice: ("character", "properties", "voice"),
    Location: ("location",),
    Light: ("light",),
    Prop: ("prop",),
    Asset: ("asset",),
    Clip: ("clip",),
    Scene: ("scene",),
    Shot: ("shot",),
    Camera: ("shot", "properties", "camera"),
    Staging: ("staging",),
    StagedSubject: ("staged_subject",),
    TrackedState: ("tracked_state",),
    NarrationLine: ("narration_line",),
    AudioCue: ("audio_cue",),
    TimeRange: ("range",),
    Overlay: ("overlay",),
    Tail: ("tail",),
    Provenance: ("tail", "properties", "provenance"),
    RecordedFinding: ("finding",),
}
SECTION_CLASSES: dict[str, type] = {
    "brief": Brief,
    "script": ScriptMap,
    "characters": Character,
    "locations": Location,
    "props": Prop,
    "assets": Asset,
    "footage": Clip,
    "scenes": Scene,
    "shots": Shot,
    "narration": NarrationLine,
    "audio_cues": AudioCue,
    "overlays": Overlay,
    "tail": Tail,
}


def definition(schema: Json, path: tuple[str, ...]) -> Json:
    node: Json = schema["$defs"]
    for step in path:
        node = node[step]
    return node


class TestMirrorOfTheSchema:
    @pytest.mark.parametrize("model", DEFINITIONS, ids=lambda model: model.__name__)
    def test_a_class_has_the_fields_of_its_definition_in_the_schema_order(
        self, package_schema: Json, model: type
    ) -> None:
        wanted = definition(package_schema, DEFINITIONS[model])["properties"]

        assert [field.name for field in fields(model)] == list(wanted)

    @pytest.mark.parametrize("model", DEFINITIONS, ids=lambda model: model.__name__)
    def test_a_field_has_no_default_exactly_when_the_schema_requires_it(
        self, package_schema: Json, model: type
    ) -> None:
        required = definition(package_schema, DEFINITIONS[model]).get("required", [])

        assert {
            field.name
            for field in fields(model)
            if field.default is MISSING and field.default_factory is MISSING
        } == set(required)

    def test_the_package_has_the_top_level_properties_in_the_schema_order(
        self, package_schema: Json
    ) -> None:
        assert [field.name for field in fields(Package)] == list(package_schema["properties"])

    def test_the_package_requires_what_the_schema_requires(self, package_schema: Json) -> None:
        required = {
            field.name
            for field in fields(Package)
            if field.default is MISSING and field.default_factory is MISSING
        }

        assert required == set(package_schema["required"])


class TestTheWordsOfTheSchema:
    @pytest.mark.parametrize(
        ("path", "terms"),
        [
            pytest.param(
                ("shot", "properties", "first_frame_source"), FirstFrameSource, id="source"
            ),
            pytest.param(("shot", "properties", "premise", "items"), Premise, id="premise"),
            pytest.param(("tracked_state", "properties", "scope"), StateScope, id="scope"),
            pytest.param(("light", "properties", "side"), LightSide, id="light side"),
            pytest.param(("style_family",), StyleFamily, id="style family"),
        ],
    )
    def test_an_enum_holds_the_words_of_the_schema_in_their_order(
        self, package_schema: Json, path: tuple[str, ...], terms: type[StrEnum]
    ) -> None:
        assert definition(package_schema, path)["enum"] == [member.value for member in terms]


class TestLayout:
    def test_the_sections_come_in_the_order_of_the_package(self) -> None:
        assert list(PACKAGE_LAYOUT) == [field.name for field in fields(Package)]

    @pytest.mark.parametrize(("section", "model"), SECTION_CLASSES.items())
    def test_a_section_lists_the_fields_of_its_class(self, section: str, model: type) -> None:
        assert list(PACKAGE_LAYOUT[section]) == [field.name for field in fields(model)]

    @pytest.mark.parametrize("section", ["contract_version", "package_id"])
    def test_a_plain_member_has_no_fields(self, section: str) -> None:
        assert PACKAGE_LAYOUT[section] == ()

    def test_the_layout_cannot_be_changed(self) -> None:
        with pytest.raises(TypeError):
            PACKAGE_LAYOUT["extra"] = ()  # type: ignore[index]


class TestBrief:
    @pytest.mark.parametrize(
        ("edits", "wordless"),
        [
            pytest.param({}, False, id="not said"),
            pytest.param({"brief.wordless": False}, False, id="false"),
            pytest.param({"brief.wordless": True}, True, id="true"),
            pytest.param(
                {"brief.constraints": ["Wordless: no speech, no voice-over."]},
                False,
                id="a constraint that says wordless is only text",
            ),
        ],
    )
    def test_a_brief_is_wordless_when_its_wordless_field_says_so(
        self, make_package: MakePackage, edits: Json, wordless: bool
    ) -> None:
        brief = make_package(edits).brief

        assert (brief.wordless, brief.is_wordless) == (wordless, wordless)


class TestLookups:
    def test_the_items_of_a_section_are_a_tuple(self, make_package: MakePackage) -> None:
        package = make_package()

        assert isinstance(package.shots, tuple)
        assert isinstance(package.script.beats, tuple)

    def test_a_package_cannot_be_changed(self, make_package: MakePackage) -> None:
        with pytest.raises(FrozenInstanceError):
            make_package().package_id = "other"  # type: ignore[misc]

    def test_an_item_is_found_by_its_id(self, make_package: MakePackage) -> None:
        package = make_package()

        assert package.shot("s03") is package.shots[2]
        assert package.scene("sc2") is package.scenes[1]
        assert package.beat("b2") is package.script.beats[1]
        assert package.character("fisherman") is package.characters[0]
        assert package.location("harbour") is package.locations[0]

    def test_a_clip_is_found_by_its_id(self, make_package: MakePackage) -> None:
        package = make_package(base="kitchen")

        assert package.clip(package.footage[0].id) is package.footage[0]

    def test_a_prop_is_found_by_its_id(self, make_package: MakePackage) -> None:
        package = make_package({"props": [{"id": "rope", "name": "Rope"}]})

        assert package.prop("rope") is package.props[0]

    @pytest.mark.parametrize(
        "name", ["shot", "scene", "beat", "character", "location", "prop", "clip"]
    )
    def test_an_id_that_is_not_there_gives_none(self, make_package: MakePackage, name: str) -> None:
        assert getattr(make_package(), name)("nowhere") is None

    def test_the_lookups_are_made_once(self, make_package: MakePackage) -> None:
        package = make_package()

        assert package.shot("s01") is package.shot("s01")


class TestPlayOrder:
    @pytest.fixture
    def shuffled(self, make_package: MakePackage) -> Package:
        # Neither the order of the list nor the order of the ids is the order of play.
        shots = [
            {"id": "w", "scene_id": "sc2", "order": 4},
            {"id": "z", "scene_id": "sc1", "order": 1},
            {"id": "x", "scene_id": "sc2", "order": 3},
            {"id": "y", "scene_id": "sc1", "order": 2},
        ]
        return make_package({"shots": lambda old: [{**old[0], **shot} for shot in shots]})

    def test_all_shots_come_by_their_order_number(self, shuffled: Package) -> None:
        assert [shot.id for shot in shuffled.in_play_order()] == ["z", "y", "x", "w"]

    def test_the_main_line_of_a_scene_comes_by_the_order_number(self, shuffled: Package) -> None:
        assert [shot.id for shot in shuffled.timeline.main_line_of("sc2")] == ["x", "w"]

    def test_a_scene_without_shots_has_none(self, shuffled: Package) -> None:
        assert shuffled.timeline.main_line_of("nowhere") == ()
