"""Staging and tracked levels of a shot: the model mirrors the schema, the reader takes both."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import MISSING, fields
from enum import StrEnum
from typing import Any

import pytest
from dramakit.errors import PackageError
from dramakit.package import Package, StagedSubject, Staging, TrackedState
from dramakit.package_loader import read_package
from dramakit.package_terms import CameraSide, Facing, Screen

Json = dict[str, Any]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]

SOURCE = "the harbour package"
DEFINITIONS: dict[type, str] = {
    Staging: "staging",
    StagedSubject: "staged_subject",
    TrackedState: "tracked_state",
}
SUBJECT = {"id": "fisherman", "screen": "left", "facing": "right"}
STAGING = {"camera_side": "b", "subjects": [SUBJECT], "reason": "The boat turns."}
TRACKED = [{"id": "boat", "state": "condition", "level": 2}]


class TestMirrorOfTheSchema:
    @pytest.mark.parametrize("model", DEFINITIONS, ids=lambda model: model.__name__)
    def test_a_class_has_the_fields_of_its_definition_in_the_schema_order(
        self, package_schema: Json, model: type
    ) -> None:
        wanted = package_schema["$defs"][DEFINITIONS[model]]["properties"]

        assert [field.name for field in fields(model)] == list(wanted)

    @pytest.mark.parametrize("model", DEFINITIONS, ids=lambda model: model.__name__)
    def test_a_field_has_no_default_exactly_when_the_schema_requires_it(
        self, package_schema: Json, model: type
    ) -> None:
        required = package_schema["$defs"][DEFINITIONS[model]]["required"]

        assert {
            field.name
            for field in fields(model)
            if field.default is MISSING and field.default_factory is MISSING
        } == set(required)

    @pytest.mark.parametrize(
        ("definition", "member", "words"),
        [
            ("staging", "camera_side", CameraSide),
            ("staged_subject", "screen", Screen),
            ("staged_subject", "facing", Facing),
        ],
    )
    def test_an_enum_lists_the_words_the_schema_closes_the_member_with(
        self, package_schema: Json, definition: str, member: str, words: type[StrEnum]
    ) -> None:
        listed = package_schema["$defs"][definition]["properties"][member]["enum"]

        assert [word.value for word in words] == listed

    def test_a_shot_lists_both_members_where_the_schema_does(self, package_schema: Json) -> None:
        properties = list(package_schema["$defs"]["shot"]["properties"])

        assert properties[properties.index("camera") + 1] == "staging"
        assert properties[properties.index("end_state") + 1] == "tracked"


class TestReadingTheMembers:
    def test_a_shot_without_them_has_no_staging_and_no_levels(
        self, make_package: MakePackage
    ) -> None:
        shot = make_package({"shots[0].staging": None, "shots[0].tracked": None}).shots[0]

        assert (shot.staging, shot.tracked) == (None, ())

    def test_a_staging_is_read_with_its_subjects_and_its_reason(
        self, make_package: MakePackage
    ) -> None:
        shot = make_package({"shots[0].staging": STAGING}).shots[0]

        assert shot.staging == Staging(
            camera_side=CameraSide.B,
            subjects=(StagedSubject(id="fisherman", screen=Screen.LEFT, facing=Facing.RIGHT),),
            reason="The boat turns.",
        )

    def test_a_staging_with_nobody_in_the_frame_has_no_subjects(
        self, make_package: MakePackage
    ) -> None:
        staging = make_package({"shots[0].staging": {"camera_side": "a", "subjects": []}})

        assert staging.shots[0].staging == Staging(camera_side=CameraSide.A, subjects=())

    def test_the_levels_are_read_in_the_order_they_are_written(
        self, make_package: MakePackage
    ) -> None:
        both = [*TRACKED, {"id": "fisherman", "state": "health", "level": 0}]

        shot = make_package({"shots[0].tracked": both}).shots[0]

        assert shot.tracked == (
            TrackedState(id="boat", state="condition", level=2),
            TrackedState(id="fisherman", state="health", level=0),
        )

    def test_a_level_written_with_a_point_is_read_as_whole(self, make_package: MakePackage) -> None:
        shot = make_package({"shots[0].tracked": [{**TRACKED[0], "level": 3.0}]}).shots[0]

        assert shot.tracked[0].level == 3
        assert isinstance(shot.tracked[0].level, int)

    @pytest.mark.parametrize(
        "path",
        [
            "shots[0].staging.future",
            "shots[0].staging.subjects[0].future",
            "shots[0].tracked[0].future",
        ],
    )
    def test_a_member_it_does_not_know_is_ignored_inside_both(
        self, make_document: MakeDocument, path: str
    ) -> None:
        edits = {"shots[0].staging": STAGING, "shots[0].tracked": TRACKED}

        known = read_package(make_document(edits), SOURCE)
        later = read_package(make_document({**edits, path: "later"}), SOURCE)

        assert later.shots[0] == known.shots[0]


class TestWhatItRefuses:
    @pytest.mark.parametrize(
        ("edits", "problem"),
        [
            pytest.param(
                {"shots[0].staging": {**STAGING, "camera_side": "c"}},
                "shots[0].staging.camera_side must be one of ['a', 'b'], got 'c'",
                id="a side that is neither",
            ),
            pytest.param(
                {"shots[0].staging": {"subjects": []}},
                "shots[0].staging.camera_side is missing",
                id="no side",
            ),
            pytest.param(
                {"shots[0].staging": {**STAGING, "subjects": [{**SUBJECT, "screen": "middle"}]}},
                "shots[0].staging.subjects[0].screen must be one of "
                "['left', 'center', 'right'], got 'middle'",
                id="a place across the frame that is none",
            ),
            pytest.param(
                {"shots[0].staging": {**STAGING, "subjects": [{**SUBJECT, "facing": "up"}]}},
                "shots[0].staging.subjects[0].facing must be one of "
                "['left', 'right', 'camera', 'away'], got 'up'",
                id="a facing that is none",
            ),
            pytest.param(
                {
                    "shots[0].staging": {
                        **STAGING,
                        "subjects": [{"screen": "left", "facing": "left"}],
                    }
                },
                "shots[0].staging.subjects[0].id is missing",
                id="a subject without an id",
            ),
            pytest.param(
                {"shots[0].tracked": [{**TRACKED[0], "level": 1.5}]},
                "shots[0].tracked[0].level must be a whole number, got a number",
                id="a fractional level",
            ),
            pytest.param(
                {"shots[0].tracked": [{"id": "boat", "state": "condition"}]},
                "shots[0].tracked[0].level is missing",
                id="no level",
            ),
            pytest.param(
                {"shots[0].tracked": TRACKED[0]},
                "shots[0].tracked must be a list, got an object",
                id="one level, no list",
            ),
        ],
    )
    def test_a_malformed_member_is_refused_with_its_place(
        self, make_document: MakeDocument, edits: dict[str, object], problem: str
    ) -> None:
        with pytest.raises(PackageError, match=re.escape(problem)):
            read_package(make_document(edits), SOURCE)
