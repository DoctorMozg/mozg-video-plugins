"""The path edits that the package tests make to a decoded document."""

from __future__ import annotations

import re
from typing import Any

import pytest
from document_edits import edited

DOCUMENT: dict[str, Any] = {
    "brief": {"family": "social", "runtime_s": 16},
    "shots": [{"id": "s01", "planned_s": 4}, {"id": "s02", "planned_s": 4}],
}


class TestEdited:
    def test_a_nested_field_is_replaced(self) -> None:
        assert edited(DOCUMENT, {"brief.runtime_s": 30})["brief"]["runtime_s"] == 30

    def test_an_item_of_a_list_is_reached_by_its_index(self) -> None:
        assert edited(DOCUMENT, {"shots[1].planned_s": 9})["shots"][1] == {
            "id": "s02",
            "planned_s": 9,
        }

    def test_a_whole_item_is_replaced(self) -> None:
        assert edited(DOCUMENT, {"shots[0]": {"id": "x"}})["shots"][0] == {"id": "x"}

    def test_a_new_field_is_created(self) -> None:
        assert edited(DOCUMENT, {"shots[0].camera": {"size": "wide"}})["shots"][0]["camera"] == {
            "size": "wide"
        }

    def test_none_stands_for_a_field_that_is_not_set(self) -> None:
        assert edited(DOCUMENT, {"brief.family": None})["brief"]["family"] is None

    def test_a_callable_gets_the_old_value(self) -> None:
        result = edited(DOCUMENT, {"shots": lambda shots: [*shots, {"id": "s03"}]})

        assert [shot["id"] for shot in result["shots"]] == ["s01", "s02", "s03"]

    def test_a_callable_on_a_missing_field_gets_none(self) -> None:
        assert (
            edited(DOCUMENT, {"brief.tone": lambda old: old or "calm"})["brief"]["tone"] == "calm"
        )

    def test_a_callable_on_an_item_of_a_list_gets_the_old_item(self) -> None:
        result = edited(DOCUMENT, {"shots[1]": lambda old: {**old, "planned_s": 6}})

        assert result["shots"][1] == {"id": "s02", "planned_s": 6}

    def test_edits_are_made_in_the_order_given(self) -> None:
        result = edited(DOCUMENT, {"shots[0]": {"id": "x"}, "shots[0].id": "y"})

        assert result["shots"][0] == {"id": "y"}

    def test_the_document_is_left_as_it_was(self) -> None:
        edited(DOCUMENT, {"brief.runtime_s": 1, "shots[0].planned_s": 1})

        assert DOCUMENT["brief"]["runtime_s"] == 16
        assert DOCUMENT["shots"][0]["planned_s"] == 4

    def test_no_edit_is_a_copy(self) -> None:
        copy = edited(DOCUMENT, {})

        assert copy == DOCUMENT
        assert copy is not DOCUMENT
        assert copy["shots"] is not DOCUMENT["shots"]

    @pytest.mark.parametrize("path", ["", "shots[x]", "shots.0", "[0]", "brief..family", "a b"])
    def test_a_path_that_is_not_one_is_refused(self, path: str) -> None:
        with pytest.raises(ValueError, match="is not a path"):
            edited(DOCUMENT, {path: 1})

    @pytest.mark.parametrize("path", ["shots[5].id", "missing.field", "brief.runtime_s.deep"])
    def test_a_path_that_leads_nowhere_is_refused_with_the_path(self, path: str) -> None:
        with pytest.raises(ValueError, match=rf"cannot edit '{re.escape(path)}'"):
            edited(DOCUMENT, {path: 1})
