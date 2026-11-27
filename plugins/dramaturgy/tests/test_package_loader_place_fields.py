"""Reading the location fields of 0.10.0: each source of light with its side, the close detail."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from dramakit.errors import PackageError
from dramakit.package import Light, Location, Package
from dramakit.package_loader import read_package
from dramakit.package_terms import LightSide

Json = dict[str, Any]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]
PackageErrors = Callable[[object], list[str]]

SOURCE = "the harbour package"
PLACE = "locations[0]"
SUN: Json = {"source": "low sun", "side": "left"}
LAMP: Json = {"source": "paraffin lamp", "side": "above"}
OLDER_MINORS = ["0.1.0", "0.9.0"]


def harbour(package: Package) -> Location:
    return package.locations[0]


class TestTheLightOfAPlace:
    @pytest.mark.parametrize("side", list(LightSide), ids=lambda member: member.value)
    def test_every_side_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, side: LightSide
    ) -> None:
        package = make_package({f"{PLACE}.light": [{"source": "low sun", "side": side.value}]})

        assert harbour(package).light == (Light(source="low sun", side=side),)

    def test_several_are_read_in_the_order_written(self, make_package: MakePackage) -> None:
        package = make_package({f"{PLACE}.light": [LAMP, SUN]})

        assert harbour(package).light == (
            Light(source="paraffin lamp", side=LightSide.ABOVE),
            Light(source="low sun", side=LightSide.LEFT),
        )

    @pytest.mark.parametrize(
        "edits",
        [{}, {f"{PLACE}.light": None}, {f"{PLACE}.light": []}],
        ids=["absent", "null", "empty"],
    )
    def test_a_place_that_names_none_leaves_its_light_to_the_free_text(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        place = harbour(make_package(edits))

        assert (place.light, place.lighting) == (
            (),
            "low sun through thin mist, cool shadows, warm highlights",
        )

    def test_a_light_written_twice_is_kept_for_pkg_001_to_report(
        self, make_package: MakePackage
    ) -> None:
        assert len(harbour(make_package({f"{PLACE}.light": [SUN, SUN]})).light) == 2

    @pytest.mark.parametrize("word", ["Left", "behind", "below", ""])
    def test_another_side_is_refused_with_its_place_and_the_sides_there_are(
        self, make_document: MakeDocument, word: str
    ) -> None:
        document = make_document({f"{PLACE}.light": [SUN, {"source": "lamp", "side": word}]})

        with pytest.raises(
            PackageError,
            match=re.escape(
                f"{PLACE}.light[1].side must be one of "
                f"['left', 'right', 'front', 'back', 'above'], got {word!r}"
            ),
        ):
            read_package(document, SOURCE)

    @pytest.mark.parametrize(
        ("light", "message"),
        [
            pytest.param({"side": "left"}, f"{PLACE}.light[0].source is missing", id="no source"),
            pytest.param({"source": "low sun"}, f"{PLACE}.light[0].side is missing", id="no side"),
            pytest.param(
                {"source": 3, "side": "left"}, f"{PLACE}.light[0].source must be text", id="number"
            ),
            pytest.param("low sun from the left", f"{PLACE}.light[0] must be an object", id="text"),
        ],
    )
    def test_a_light_that_is_not_whole_is_refused_with_its_place(
        self, make_document: MakeDocument, light: object, message: str
    ) -> None:
        document = make_document({f"{PLACE}.light": [light]})

        with pytest.raises(PackageError, match=re.escape(message)):
            read_package(document, SOURCE)

    def test_a_single_light_that_is_no_list_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{PLACE}.light": SUN})

        with pytest.raises(PackageError, match=re.escape(f"{PLACE}.light must be a list")):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", OLDER_MINORS)
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({f"{PLACE}.light": [SUN], "contract_version": version})

        assert harbour(package).light == (Light(source="low sun", side=LightSide.LEFT),)


class TestTheCloseDetailOfAPlace:
    def test_it_is_read_as_written(self, make_package: MakePackage) -> None:
        package = make_package({f"{PLACE}.close_spec": "wet stone of the quay edge"})

        assert harbour(package).close_spec == "wet stone of the quay edge"

    @pytest.mark.parametrize("edits", [{}, {f"{PLACE}.close_spec": None}], ids=["absent", "null"])
    def test_a_place_that_names_none_has_none(self, make_package: MakePackage, edits: Json) -> None:
        assert harbour(make_package(edits)).close_spec is None

    @pytest.mark.parametrize("value", [1, ["wet stone"], {"text": "wet stone"}])
    def test_a_detail_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument, value: object
    ) -> None:
        document = make_document({f"{PLACE}.close_spec": value})

        with pytest.raises(PackageError, match=re.escape(f"{PLACE}.close_spec must be text")):
            read_package(document, SOURCE)


class TestTheSchemaOfThePlaceFields:
    def test_a_place_with_lights_and_a_close_detail_fits(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        edits = {f"{PLACE}.light": [SUN, LAMP], f"{PLACE}.close_spec": "wet stone"}

        assert package_errors(make_document(edits)) == []

    @pytest.mark.parametrize(
        ("edits", "error"),
        [
            pytest.param({f"{PLACE}.light": [SUN, SUN]}, "light:uniqueItems", id="twice"),
            pytest.param(
                {f"{PLACE}.light": [{"source": "low sun", "side": "below"}]},
                "light/0/side:enum",
                id="no such side",
            ),
            pytest.param(
                {f"{PLACE}.light": [{**SUN, "colour": "amber"}]},
                "light/0:additionalProperties",
                id="another key",
            ),
            pytest.param(
                {f"{PLACE}.light": [{"source": "", "side": "left"}]},
                "light/0/source:minLength",
                id="empty source",
            ),
            pytest.param({f"{PLACE}.close_spec": ""}, "close_spec:minLength", id="empty detail"),
        ],
    )
    def test_what_the_schema_refuses_is_named_at_its_place(
        self, make_document: MakeDocument, package_errors: PackageErrors, edits: Json, error: str
    ) -> None:
        assert package_errors(make_document(edits)) == [f"locations/0/{error}"]
