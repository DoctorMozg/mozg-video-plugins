"""An entry of the `data` command: what it holds, how its values become JSON, how an id finds it."""

from __future__ import annotations

import json
import re
from enum import Enum
from types import MappingProxyType
from typing import Any

import pytest
from data_docs import SOURCE, entry, exactly, group, ids
from dramakit.band import Band
from dramakit.data_entry import Entry, find_entry, jsonable
from dramakit.family_terms import Deadline, Placement
from dramakit.package_terms import TextMode


class Level(Enum):
    LOW = 3


JSON_DATA = [
    pytest.param(None, None, id="nothing"),
    pytest.param(True, True, id="a flag"),
    pytest.param(3, 3, id="a whole number"),
    pytest.param(2.5, 2.5, id="a decimal"),
    pytest.param("text", "text", id="a text"),
    pytest.param(Band(4, 30), {"low": 4, "high": 30}, id="a dataclass"),
    pytest.param(Deadline(seconds=3), {"seconds": 3, "share": None}, id="a member left unset"),
    pytest.param(
        Placement("catalyst", Band(0.1, 0.2)),
        {"stage": "catalyst", "share": {"low": 0.1, "high": 0.2}},
        id="a dataclass in a dataclass",
    ),
    pytest.param((1, 2), [1, 2], id="a tuple"),
    pytest.param([Band(1, 2)], [{"low": 1, "high": 2}], id="a list of dataclasses"),
    pytest.param({"a": Band(1, 2)}, {"a": {"low": 1, "high": 2}}, id="a mapping"),
    pytest.param({TextMode.BALANCED: 1}, {"balanced": 1}, id="a mapping named by an enum"),
    pytest.param(TextMode.BALANCED, "balanced", id="an enum that is a text"),
    pytest.param(Level.LOW, 3, id="an enum that is not"),
    pytest.param({}, {}, id="an empty mapping"),
    pytest.param([], [], id="an empty list"),
]

NOT_DATA = [
    pytest.param({1, 2}, id="a set, whose order changes with the hash seed"),
    pytest.param(frozenset({"a"}), id="a frozen set"),
    pytest.param(object(), id="an object"),
    pytest.param(Band, id="a class, not an instance"),
    pytest.param(b"bytes", id="bytes"),
    pytest.param({"stages": [{"hook"}]}, id="a set deep inside"),
]

ROWS = [entry("runtime_s"), entry("camera"), entry("one-act@1", aliases=("one-act",))]


class TestJsonable:
    @pytest.mark.parametrize(("value", "data"), JSON_DATA)
    def test_a_value_becomes_the_data_that_json_holds(self, value: object, data: object) -> None:
        assert jsonable(value) == data

    def test_an_enum_becomes_a_plain_text(self) -> None:
        assert type(jsonable(TextMode.BALANCED)) is str

    def test_a_read_only_mapping_becomes_a_plain_dict(self) -> None:
        assert type(jsonable(MappingProxyType({"a": 1}))) is dict

    def test_what_comes_out_survives_a_round_trip_through_json_text(self) -> None:
        value = {TextMode.BALANCED: [Band(1, 2), Deadline(share=0.1)], "stages": ("a", "b")}

        data = jsonable(value)

        assert json.loads(json.dumps(data)) == data

    @pytest.mark.parametrize("value", NOT_DATA)
    def test_what_json_cannot_hold_in_a_fixed_order_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="cannot be shown as data"):
            jsonable(value)

    def test_a_name_that_is_not_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="a name of data must be text, got 1"):
            jsonable({1: "a"})


class TestEntry:
    def test_a_row_keeps_its_sources(self) -> None:
        assert entry().evidence == (SOURCE,)

    def test_a_group_keeps_its_rows_and_has_no_sources(self) -> None:
        made = group()

        assert (made.rows, made.evidence) == (("gen-a/clip_window", "gen-a/speech_audio"), ())

    @pytest.mark.parametrize(
        "changes",
        [
            pytest.param({"evidence": ()}, id="a row without a source"),
            pytest.param({"rows": ("gen-a/clip_window",)}, id="sources and rows together"),
        ],
    )
    def test_it_is_a_row_with_sources_or_a_group_of_rows_and_nothing_between(
        self, changes: dict[str, Any]
    ) -> None:
        with pytest.raises(ValueError, match="runtime_s is a row with evidence or a group of rows"):
            entry(**changes)

    @pytest.mark.parametrize("field", ["id", "what"])
    @pytest.mark.parametrize("blank", ["", "   ", None])
    def test_the_id_and_the_statement_are_never_blank(self, field: str, blank: object) -> None:
        changes: dict[str, Any] = {field: blank}

        with pytest.raises(ValueError, match="must be a non-empty text"):
            entry(**changes)

    def test_its_own_id_is_not_an_alias_of_it(self) -> None:
        with pytest.raises(ValueError, match="runtime_s lists its own id among its aliases"):
            entry(aliases=("runtime_s",))

    def test_the_values_are_json_data(self) -> None:
        assert entry(values={"social": Band(10, 120)}).values == {
            "social": {"low": 10, "high": 120}
        }

    def test_the_values_cannot_be_changed_afterwards(self) -> None:
        made = entry()

        with pytest.raises(TypeError):
            made.values["ad"] = 1  # type: ignore[index]

    def test_values_that_are_not_named_are_refused(self) -> None:
        with pytest.raises(ValueError, match="the values of runtime_s must be named"):
            entry(values=[1, 2])

    def test_values_json_cannot_hold_are_refused_when_the_entry_is_made(self) -> None:
        with pytest.raises(ValueError, match="cannot be shown as data"):
            entry(values={"stages": {"hook"}})

    def test_a_row_may_have_no_value_at_all(self) -> None:
        assert entry(values={}).values == {}

    def test_aliases_given_as_a_list_are_kept_as_a_tuple(self) -> None:
        assert entry(aliases=["a", "b"]).aliases == ("a", "b")

    def test_it_is_frozen(self) -> None:
        made: Entry = entry()

        with pytest.raises(AttributeError):
            made.id = "other"  # type: ignore[misc]


class TestFindEntry:
    @pytest.mark.parametrize(
        ("requested", "found"),
        [
            pytest.param("runtime_s", "runtime_s", id="an id"),
            pytest.param("camera", "camera", id="the last but one"),
            pytest.param("one-act@1", "one-act@1", id="an id with a revision"),
            pytest.param("one-act", "one-act@1", id="an alias"),
        ],
    )
    def test_an_id_or_an_alias_finds_its_entry(self, requested: str, found: str) -> None:
        assert find_entry("family", ROWS, requested).id == found

    def test_an_alias_that_fits_two_entries_is_refused_with_both(self) -> None:
        rows = [*ROWS, entry("one-act@2", aliases=("one-act",))]
        message = "'one-act' fits several template entries, one-act@1, one-act@2; name one of them"

        with pytest.raises(ValueError, match=exactly(message)):
            find_entry("template", rows, "one-act")

    def test_an_id_and_an_alias_of_another_entry_that_spell_the_same_are_ambiguous(self) -> None:
        rows = [entry("one-act", aliases=("act",)), entry("one-act@1", aliases=("one-act",))]

        with pytest.raises(ValueError, match="fits several"):
            find_entry("template", rows, "one-act")

    @pytest.mark.parametrize("requested", ["runtime", "Runtime_s", " runtime_s", "runtime_s ", ""])
    def test_a_name_that_is_not_exact_is_refused_with_the_ids(self, requested: str) -> None:
        message = (
            f"there is no family entry {requested!r}; the ids are runtime_s, camera, one-act@1"
        )

        with pytest.raises(ValueError, match=exactly(message)):
            find_entry("family", ROWS, requested)

    @pytest.mark.parametrize(
        ("count", "tail"),
        [(13, "e11 and 1 more"), (20, "e11 and 8 more")],
    )
    def test_a_long_list_of_ids_is_cut_after_twelve(self, count: int, tail: str) -> None:
        rows = [entry(f"e{number}") for number in range(count)]

        with pytest.raises(ValueError, match=rf"the ids are e0, e1, e2, .*{tail}"):
            find_entry("profile", rows, "missing")

    def test_a_cut_list_sends_the_reader_to_the_listing_of_the_kind(self) -> None:
        rows = [entry(f"e{number}") for number in range(13)]
        sent_to = re.escape("(`dramakit data list profile` prints them all)")

        with pytest.raises(ValueError, match=sent_to):
            find_entry("profile", rows, "missing")

    def test_a_list_that_is_not_cut_does_not_send_the_reader_anywhere(self) -> None:
        rows = [entry(f"e{number}") for number in range(12)]

        with pytest.raises(ValueError, match=r"e10, e11$"):
            find_entry("profile", rows, "missing")

    def test_a_kind_without_entries_says_so_instead_of_listing_nothing(self) -> None:
        message = "there is no profile entry 'gen-a'; the data holds none"

        with pytest.raises(ValueError, match=exactly(message)):
            find_entry("profile", [], "gen-a")

    def test_the_kind_is_never_blank(self) -> None:
        with pytest.raises(ValueError, match="the kind of data must be a non-empty text"):
            find_entry(" ", ROWS, "camera")

    def test_the_ids_of_the_entries_are_what_a_message_lists(self) -> None:
        assert ids(ROWS) == ["runtime_s", "camera", "one-act@1"]
