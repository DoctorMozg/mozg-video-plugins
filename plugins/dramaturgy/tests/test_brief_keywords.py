"""The search words of a brief: the contract allows them, the loader keeps them and the view shows
them, so that an upload text can take its words from the brief."""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.package_loader import reads_version
from dramakit.view_brief import brief_view
from fixtures_package import MakeDocument, MakePackage, PackageErrors


class TestContract:
    @pytest.mark.parametrize(
        "words", [["harbour"], ["harbour", "fishing boat", "morning mist"], []], ids=str
    )
    def test_a_list_of_words_is_accepted(
        self, harbour: Json, package_errors: PackageErrors, words: list[str]
    ) -> None:
        harbour["brief"]["keywords"] = words

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("value", "problem"),
        [
            pytest.param("harbour", "brief/keywords:type", id="one word as text"),
            pytest.param([""], "brief/keywords/0:minLength", id="an empty word"),
            pytest.param([3], "brief/keywords/0:type", id="a number"),
            pytest.param(["harbour", "harbour"], "brief/keywords:uniqueItems", id="a word twice"),
        ],
    )
    def test_anything_else_is_refused(
        self, harbour: Json, package_errors: PackageErrors, value: object, problem: str
    ) -> None:
        harbour["brief"]["keywords"] = value

        assert package_errors(harbour) == [problem]

    def test_the_version_that_brought_them_is_read(self) -> None:
        assert reads_version("0.17.0")
        assert reads_version("0.16.0")
        assert not reads_version("0.27.0")


class TestLoading:
    def test_the_words_are_kept_in_the_order_written(self, make_package: MakePackage) -> None:
        package = make_package({"brief.keywords": ["harbour", "fishing boat"]})

        assert package.brief.keywords == ("harbour", "fishing boat")

    def test_a_brief_without_words_has_none(self, make_package: MakePackage) -> None:
        assert make_package().brief.keywords == ()


class TestView:
    def test_the_brief_view_lists_the_words(
        self, make_package: MakePackage, make_document: MakeDocument
    ) -> None:
        edits = {"brief.keywords": ["harbour", "fishing boat"]}

        view = brief_view(make_package(edits), make_document(edits)["brief"])

        assert "keywords" in view
        assert "fishing boat" in view
