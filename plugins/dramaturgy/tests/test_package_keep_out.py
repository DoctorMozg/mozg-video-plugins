"""Reading `keep_out` on a place, a scene and a shot: the things the owner wants out of the
picture, each with the sentence that says what is there.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from dramakit.errors import PackageError
from dramakit.keep_out import KeepOut
from dramakit.package import Package
from dramakit.package_loader import read_package
from keep_out_docs import ABOVE, LAMP_OUT

Json = dict[str, Any]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]
PackageErrors = Callable[[object], list[str]]

LAMP = KeepOut(what="lamp", instead=ABOVE)
PLACES = [
    pytest.param("locations[0]", id="place"),
    pytest.param("scenes[0]", id="scene"),
    pytest.param("shots[0]", id="shot"),
]


def kept_out(package: Package, where: str) -> tuple[KeepOut, ...]:
    if where.startswith("locations"):
        return package.locations[0].keep_out
    if where.startswith("scenes"):
        return package.scenes[0].keep_out
    return package.shots[0].keep_out


class TestReadingKeepOut:
    @pytest.mark.parametrize("where", PLACES)
    def test_an_entry_is_read_as_written(self, make_package: MakePackage, where: str) -> None:
        package = make_package({f"{where}.keep_out": [LAMP_OUT]})

        assert kept_out(package, where) == (LAMP,)

    @pytest.mark.parametrize("where", PLACES)
    @pytest.mark.parametrize("edits", [{}, {"keep_out": None}, {"keep_out": []}], ids=str)
    def test_one_that_names_none_keeps_none_out(
        self, make_package: MakePackage, where: str, edits: Json
    ) -> None:
        package = make_package({f"{where}.{key}": value for key, value in edits.items()})

        assert kept_out(package, where) == ()

    def test_a_list_that_is_no_list_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"shots[0].keep_out": "lamp"})

        with pytest.raises(PackageError, match=re.escape("shots[0].keep_out must be a list")):
            read_package(document, "the package")

    def test_an_entry_that_names_the_thing_it_keeps_out_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        entry = {"what": "lamp", "instead": "No lamp is there."}
        document = make_document({"locations[0].keep_out": [entry]})

        with pytest.raises(
            PackageError, match=re.escape("locations[0].keep_out[0]: instead names")
        ):
            read_package(document, "the package")


class TestTheSchemaOfKeepOut:
    @pytest.mark.parametrize("where", PLACES)
    def test_an_entry_fits(
        self, make_document: MakeDocument, package_errors: PackageErrors, where: str
    ) -> None:
        assert package_errors(make_document({f"{where}.keep_out": [LAMP_OUT]})) == []

    @pytest.mark.parametrize(
        ("entry", "error"),
        [
            pytest.param({"what": "lamp"}, "0:required", id="no instead"),
            pytest.param({"instead": ABOVE}, "0:required", id="no what"),
            pytest.param({**LAMP_OUT, "why": "ugly"}, "0:additionalProperties", id="another key"),
            pytest.param({"what": "", "instead": ABOVE}, "0/what:minLength", id="empty what"),
        ],
    )
    def test_what_the_schema_refuses_is_named_at_its_place(
        self, make_document: MakeDocument, package_errors: PackageErrors, entry: Json, error: str
    ) -> None:
        found = package_errors(make_document({"locations[0].keep_out": [entry]}))

        assert found == [f"locations/0/keep_out/{error}"]
