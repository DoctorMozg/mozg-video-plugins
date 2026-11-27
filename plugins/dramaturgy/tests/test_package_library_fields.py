"""The 0.15 fields of a package: what names a series library item, and the files of a voice."""

from __future__ import annotations

from dataclasses import MISSING, fields

import pytest
from document_edits import Json
from dramakit.package import (
    KeptFile,
    LogoFade,
    OverlayLogo,
    OverlayTemplate,
)
from dramakit.package_terms import LogoPosition, OverlayKind
from fixtures_package import MakeDocument, MakePackage, PackageErrors

Edits = Json

FILE = {"file": "voices/narrator.safetensors", "sha256": "ab" * 32}
LOGO = {
    "library_id": "ferry-logo",
    "position": "top_right",
    "size": 0.2,
    "fade": {"in_s": 0.5, "out_s": 1},
}
TEMPLATE = {"library_id": "ferry-title", "fields": {"place": "the quay"}}
LOGO_OVERLAY = {
    "id": "mark",
    "kind": "logo",
    "range_s": {"start_s": 0, "end_s": 3},
    "logo": LOGO,
}
TITLE_WITHOUT_TEXT = {"id": "head", "kind": "title", "range_s": {"start_s": 0, "end_s": 3}}
FILLED: Edits = {
    "audio_cues[0].library_id": "ferry-theme",
    "characters[1].voice.embedding": FILE,
    "characters[1].voice.reference_line": {"file": "voices/line.wav", "sha256": "cd" * 32},
    "overlays[0].kind": "title",
    "overlays[0].template": TEMPLATE,
    "overlays": lambda overlays: [*overlays, LOGO_OVERLAY],
}


def required_of(model: type) -> set[str]:
    return {
        field.name
        for field in fields(model)
        if field.default is MISSING and field.default_factory is MISSING
    }


class TestTheModelMirrorsTheSchema:
    @pytest.mark.parametrize(
        ("model", "path"),
        [
            pytest.param(KeptFile, ("$defs", "kept_file"), id="kept file"),
            pytest.param(
                OverlayTemplate, ("$defs", "overlay", "properties", "template"), id="template"
            ),
            pytest.param(OverlayLogo, ("$defs", "overlay", "properties", "logo"), id="logo"),
            pytest.param(
                LogoFade,
                ("$defs", "overlay", "properties", "logo", "properties", "fade"),
                id="fade",
            ),
        ],
    )
    def test_a_class_has_the_members_of_its_definition(
        self, package_schema: Json, model: type, path: tuple[str, ...]
    ) -> None:
        node: Json = package_schema
        for step in path:
            node = node[step]

        assert [field.name for field in fields(model)] == list(node["properties"])
        assert required_of(model) == set(node.get("required", []))

    def test_the_positions_are_the_words_of_the_schema_in_their_order(
        self, package_schema: Json
    ) -> None:
        logo = package_schema["$defs"]["overlay"]["properties"]["logo"]

        assert logo["properties"]["position"]["enum"] == [each.value for each in LogoPosition]

    def test_the_kinds_of_an_overlay_are_the_words_of_the_schema(
        self, package_schema: Json
    ) -> None:
        kinds = package_schema["$defs"]["overlay"]["properties"]["kind"]["enum"]

        assert kinds == [each.value for each in OverlayKind]


class TestAPackageThatNamesLibraryItems:
    def test_it_fits_the_schema(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        assert package_errors(make_document(FILLED)) == []

    def test_each_member_is_read_as_written(self, make_package: MakePackage) -> None:
        package = make_package(FILLED)

        voice = package.characters[1].voice
        assert voice is not None
        assert voice.embedding == KeptFile(file=FILE["file"], sha256=FILE["sha256"])
        assert voice.reference_line is not None
        assert voice.reference_line.file == "voices/line.wav"
        assert package.audio_cues[0].library_id == "ferry-theme"
        title, mark = package.overlays
        assert title.template == OverlayTemplate(
            library_id="ferry-title", fields={"place": "the quay"}
        )
        assert (mark.kind, mark.text, mark.logo) == (
            OverlayKind.LOGO,
            "",
            OverlayLogo(
                library_id="ferry-logo",
                position=LogoPosition.TOP_RIGHT,
                size=0.2,
                fade=LogoFade(in_s=0.5, out_s=1),
            ),
        )

    def test_a_footage_clip_names_its_library_footage(self, make_package: MakePackage) -> None:
        package = make_package({"footage[0].library_id": "harbour-establishing"}, base="kitchen")

        assert package.footage[0].library_id == "harbour-establishing"

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_a_package_that_stands_alone_names_none(
        self, make_package: MakePackage, base: str
    ) -> None:
        package = make_package(base=base)

        assert {each.library_id for each in package.audio_cues} <= {None}
        assert {each.template or each.logo for each in package.overlays} <= {None}
        assert {
            (each.voice.embedding, each.voice.reference_line)
            for each in package.characters
            if each.voice
        } <= {(None, None)}

    @pytest.mark.parametrize("version", ["0.1.0", "0.13.0", "0.14.0"])
    def test_a_package_of_an_earlier_minor_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({"contract_version": version})

        assert package.contract_version == version


class TestWhatTheSchemaRefuses:
    @pytest.mark.parametrize(
        ("edits", "error"),
        [
            pytest.param(
                {"overlays[0]": {**LOGO_OVERLAY, "text": "Ferry"}},
                "overlays/0:not",
                id="a logo with text",
            ),
            pytest.param(
                {
                    "overlays[0]": {
                        key: value for key, value in LOGO_OVERLAY.items() if key != "logo"
                    }
                },
                "overlays/0:required",
                id="a logo overlay with no logo",
            ),
            pytest.param({"overlays[0].logo": LOGO}, "overlays/0:not", id="a caption with a logo"),
            pytest.param(
                {
                    "overlays[0]": {
                        "id": "head",
                        "kind": "title",
                        "range_s": {"start_s": 0, "end_s": 2},
                    }
                },
                "overlays/0:required",
                id="a title with no text",
            ),
            pytest.param(
                {"overlays[0]": {**LOGO_OVERLAY, "template": TEMPLATE}},
                "overlays/0:not",
                id="a logo that is also a template",
            ),
            pytest.param(
                {"overlays[0]": {**LOGO_OVERLAY, "logo": {**LOGO, "position": "middle"}}},
                "overlays/0/logo/position:enum",
                id="a position the contract lacks",
            ),
            pytest.param(
                {"overlays[0]": {**LOGO_OVERLAY, "logo": {**LOGO, "size": 1.5}}},
                "overlays/0/logo/size:maximum",
                id="a logo wider than the frame",
            ),
            pytest.param(
                {"overlays[0]": {**LOGO_OVERLAY, "logo": {**LOGO, "fade": {}}}},
                "overlays/0/logo/fade:minProperties",
                id="a fade with no side",
            ),
            pytest.param(
                {"overlays[0].template": {"fields": {"place": "the quay"}}},
                "overlays/0/template:required",
                id="a template that names no library item",
            ),
            pytest.param(
                {"characters[1].voice.embedding": {"file": "voices/n.safetensors"}},
                "characters/1/voice/embedding:required",
                id="a voice file with no hash",
            ),
        ],
    )
    def test_a_member_outside_its_place_is_refused(
        self, make_document: MakeDocument, package_errors: PackageErrors, edits: Edits, error: str
    ) -> None:
        assert error in package_errors(make_document(edits))
