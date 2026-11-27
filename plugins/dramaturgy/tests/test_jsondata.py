"""Shape checks for decoded JSON: each reader takes its shape and names the place of a fault."""

from __future__ import annotations

import logging
import re
from contextlib import AbstractContextManager
from datetime import date
from enum import StrEnum

import pytest
from dramakit.band import Band
from dramakit.errors import DataFileError, DramaError
from dramakit.evidence import Binds, EvidenceKind
from dramakit.jsondata import (
    as_choice,
    as_choices,
    as_day,
    as_flag,
    as_list,
    as_number,
    as_object,
    as_text,
    as_texts,
    as_whole,
    broken,
    describe,
    guarded,
    optional_number,
    optional_text,
    read_band,
    read_binds,
    read_each,
    read_evidence,
    read_evidence_list,
    read_fact,
)

Json = dict[str, object]
Refusal = AbstractContextManager[pytest.ExceptionInfo[ValueError]]


class Colour(StrEnum):
    RED = "red"
    BLUE = "blue"


def refused(message: str) -> Refusal:
    """Expects a ValueError that says exactly this and nothing more."""
    return pytest.raises(ValueError, match=f"^{re.escape(message)}$")


def refused_with(fragment: str) -> Refusal:
    return pytest.raises(ValueError, match=re.escape(fragment))


def evidence_json(**changes: object) -> Json:
    entry: Json = {
        "kind": "vendor",
        "source": "https://example.test/page",
        "population": "the vendor page, fetched on the day",
        "n": None,
        "verified_on": "2026-10-24",
    }
    entry.update(changes)
    return entry


class TestDescribe:
    @pytest.mark.parametrize(
        ("value", "words"),
        [
            (None, "null"),
            (True, "true or false"),
            (False, "true or false"),
            ({}, "an object"),
            ([], "a list"),
            ("", "text"),
            (0, "a number"),
            (2.5, "a number"),
        ],
    )
    def test_a_value_is_named_by_its_json_kind(self, value: object, words: str) -> None:
        assert describe(value) == words


class TestAsObject:
    def test_an_object_with_its_keys_comes_back_as_it_is(self) -> None:
        value = {"id": "a", "note": "b"}

        assert as_object(value, "the rate", ("id",), ("note",)) is value

    def test_optional_keys_may_be_left_out(self) -> None:
        assert as_object({"id": "a"}, "the rate", ("id",), ("note",)) == {"id": "a"}

    def test_an_empty_object_is_fine_when_nothing_is_required(self) -> None:
        assert as_object({}, "binds", ()) == {}

    @pytest.mark.parametrize("value", [None, [], "text", 3, True])
    def test_anything_but_an_object_is_refused_by_name(self, value: object) -> None:
        with refused(f"the rate must be an object, got {describe(value)}"):
            as_object(value, "the rate", ("id",))

    def test_unknown_keys_are_named_in_order(self) -> None:
        with refused("the rate has unknown keys ['bee', 'zed']"):
            as_object({"id": 1, "zed": 2, "bee": 3}, "the rate", ("id",))

    def test_missing_keys_are_named_in_order(self) -> None:
        with refused("the rate is missing ['id', 'unit']"):
            as_object({}, "the rate", ("unit", "id"))

    def test_a_key_that_may_be_left_out_is_not_reported_missing(self) -> None:
        with refused("the rate has unknown keys ['zed']"):
            as_object({"zed": 1}, "the rate", ("id",), ("note",))


class TestListsAndTexts:
    def test_a_list_comes_back_as_it_is(self) -> None:
        value: list[object] = [1, "a"]

        assert as_list(value, "items") is value

    @pytest.mark.parametrize("value", [None, {}, "ab", 3, (1, 2)], ids=repr)
    def test_anything_but_a_list_is_refused_by_name(self, value: object) -> None:
        with refused(f"items must be a list, got {describe(value)}"):
            as_list(value, "items")

    def test_a_text_comes_back_as_it_is_even_when_empty(self) -> None:
        assert (as_text("a b", "name"), as_text("", "name")) == ("a b", "")

    @pytest.mark.parametrize("value", [None, 3, True, [], {}])
    def test_anything_but_a_text_is_refused_by_name(self, value: object) -> None:
        with refused(f"name must be text, got {describe(value)}"):
            as_text(value, "name")

    def test_texts_come_back_as_a_tuple(self) -> None:
        assert as_texts(["a", "b"], "names") == ("a", "b")

    def test_an_empty_list_of_texts_is_empty(self) -> None:
        assert as_texts([], "names") == ()

    def test_the_item_that_is_no_text_is_named_by_place(self) -> None:
        with refused("names[1] must be text, got a number"):
            as_texts(["a", 3], "names")

    def test_a_text_that_is_no_list_is_refused_as_a_list(self) -> None:
        with refused("names must be a list, got text"):
            as_texts("ab", "names")


class TestOptionalText:
    @pytest.mark.parametrize("obj", [{}, {"note": None}])
    def test_a_missing_or_null_text_is_none(self, obj: Json) -> None:
        assert optional_text(obj, "note", "the rate") is None

    def test_a_text_comes_back(self) -> None:
        assert optional_text({"note": "why"}, "note", "the rate") == "why"

    def test_an_empty_text_is_still_a_text(self) -> None:
        assert optional_text({"note": ""}, "note", "the rate") == ""

    def test_anything_else_is_refused_with_the_place_of_the_key(self) -> None:
        with refused("the rate.note must be text, got a number"):
            optional_text({"note": 3}, "note", "the rate")


class TestNumbers:
    @pytest.mark.parametrize(("value", "number"), [(0, 0.0), (3, 3.0), (-2.5, -2.5), (1e-9, 1e-9)])
    def test_an_integer_or_a_float_is_read_as_a_float(self, value: object, number: float) -> None:
        result = as_number(value, "value")

        assert (result, type(result)) == (number, float)

    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            (True, "true or false"),
            ("3", "text"),
            (None, "null"),
            ([1], "a list"),
            ({}, "an object"),
            (float("nan"), "nan"),
            (float("inf"), "inf"),
            (float("-inf"), "-inf"),
        ],
    )
    def test_anything_but_a_finite_number_is_refused_by_name(
        self, value: object, shown: str
    ) -> None:
        with refused(f"value must be a finite number, got {shown}"):
            as_number(value, "value")

    @pytest.mark.parametrize("obj", [{}, {"low": None}])
    def test_a_missing_or_null_number_is_none(self, obj: Json) -> None:
        assert optional_number(obj, "low", "the rate") is None

    def test_zero_is_a_number_and_not_a_missing_one(self) -> None:
        assert optional_number({"low": 0}, "low", "the rate") == 0.0

    def test_a_faulty_number_is_refused_with_the_place_of_the_key(self) -> None:
        with refused("the rate.low must be a finite number, got text"):
            optional_number({"low": "60"}, "low", "the rate")


class TestChoices:
    def test_a_member_is_read_by_its_value(self) -> None:
        assert as_choice("blue", "colour", Colour) is Colour.BLUE

    def test_an_unknown_word_lists_the_members_in_order(self) -> None:
        with refused("colour must be one of ['red', 'blue'], got 'green'"):
            as_choice("green", "colour", Colour)

    def test_the_member_name_is_no_value(self) -> None:
        with refused_with("colour must be one of"):
            as_choice("RED", "colour", Colour)

    def test_the_refusal_does_not_drag_the_enum_traceback_along(self) -> None:
        with pytest.raises(ValueError, match="colour must be one of") as caught:
            as_choice("green", "colour", Colour)

        assert caught.value.__suppress_context__

    def test_a_choice_that_is_no_text_is_refused_as_text(self) -> None:
        with refused("colour must be text, got a number"):
            as_choice(3, "colour", Colour)

    def test_several_choices_are_read_in_order(self) -> None:
        assert as_choices(["blue", "red"], "colours", Colour) == (Colour.BLUE, Colour.RED)

    def test_no_choices_are_an_empty_tuple(self) -> None:
        assert as_choices([], "colours", Colour) == ()

    def test_the_faulty_choice_is_named_by_place(self) -> None:
        with refused("colours[1] must be one of ['red', 'blue'], got 'pink'"):
            as_choices(["red", "pink"], "colours", Colour)


class TestDays:
    def test_null_is_an_open_day(self) -> None:
        assert as_day(None, "verified_on") is None

    def test_a_written_day_is_a_date(self) -> None:
        assert as_day("2026-10-24", "verified_on") == date(2026, 10, 24)

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            (20261024, "verified_on must be text, got a number"),
            ("", "verified_on must be a day written YYYY-MM-DD, got ''"),
            ("24.10.2026", "verified_on must be a day written YYYY-MM-DD, got '24.10.2026'"),
            ("2026-10-24T10:00", "verified_on must be a day written YYYY-MM-DD, got "),
            ("2026-02-30", "verified_on is not a real calendar day: '2026-02-30'"),
        ],
    )
    def test_anything_else_is_refused(self, value: object, message: str) -> None:
        with refused_with(message):
            as_day(value, "verified_on")


class TestEvidenceEntry:
    def test_an_entry_is_read_field_by_field(self) -> None:
        entry = read_evidence(evidence_json(n=14, note="fetched"), "evidence[0]")

        assert (entry.kind, entry.n, entry.verified_on, entry.note) == (
            EvidenceKind.VENDOR,
            14,
            date(2026, 10, 24),
            "fetched",
        )

    def test_the_note_is_optional_and_the_day_may_be_null(self) -> None:
        entry = read_evidence(evidence_json(verified_on=None), "evidence[0]")

        assert (entry.note, entry.verified_on) == (None, None)

    @pytest.mark.parametrize("n", [None, 1, 14])
    def test_a_sample_size_is_a_whole_number_or_null(self, n: object) -> None:
        assert read_evidence(evidence_json(n=n), "evidence[0]").n == n

    @pytest.mark.parametrize("n", [2.5, True, "14", [1]])
    def test_any_other_sample_size_is_refused_with_its_place(self, n: object) -> None:
        with refused(f"evidence[2].n must be a whole number or null, got {n!r}"):
            read_evidence(evidence_json(n=n), "evidence[2]")

    def test_a_sample_size_the_entry_rejects_is_refused_too(self) -> None:
        with refused_with("the sample size of an evidence entry"):
            read_evidence(evidence_json(n=0), "evidence[0]")

    def test_a_measured_entry_without_a_sample_size_is_refused(self) -> None:
        with refused_with("must give its sample size"):
            read_evidence(evidence_json(kind="measured"), "evidence[0]")

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"kind": "rumour"}, "evidence[0].kind must be one of"),
            ({"source": 3}, "evidence[0].source must be text, got a number"),
            ({"population": None}, "evidence[0].population must be text, got null"),
            ({"verified_on": "yesterday"}, "evidence[0].verified_on must be a day written"),
            ({"note": 3}, "evidence[0].note must be text, got a number"),
            ({"color": "red"}, "evidence[0] has unknown keys ['color']"),
            ({"extra": 1}, "evidence[0] has unknown keys ['extra']"),
            ({"notes": "x"}, "evidence[0] has unknown keys ['notes']"),
            ({"Note": "x"}, "evidence[0] has unknown keys ['Note']"),
        ],
    )
    def test_a_faulty_field_is_named_by_place(self, changes: Json, message: str) -> None:
        with refused_with(message):
            read_evidence(evidence_json(**changes), "evidence[0]")

    def test_a_missing_field_is_named(self) -> None:
        entry = evidence_json()
        del entry["population"]
        del entry["n"]

        with refused("evidence[0] is missing ['n', 'population']"):
            read_evidence(entry, "evidence[0]")


class TestBindsEntry:
    @pytest.mark.parametrize("value", [None, {}])
    def test_nothing_given_binds_nothing(self, value: object) -> None:
        assert read_binds(value) == Binds()

    def test_a_partial_binding_keeps_what_it_has(self) -> None:
        assert read_binds({"model": "eleven_v3", "language": None}) == Binds(model="eleven_v3")

    def test_a_full_binding_is_read(self) -> None:
        value = {"model": "eleven_v3", "language": "en", "voice": "Rachel"}

        assert read_binds(value) == Binds(model="eleven_v3", language="en", voice="Rachel")

    def test_an_unknown_key_is_refused_by_place(self) -> None:
        with refused("binds has unknown keys ['colour']"):
            read_binds({"colour": "red"})

    def test_a_faulty_value_is_refused_by_place(self) -> None:
        with refused("binds.model must be text, got a number"):
            read_binds({"model": 3})

    def test_a_blank_value_is_refused_by_the_binding(self) -> None:
        with refused_with("the voice of a binding must be a non-empty text"):
            read_binds({"voice": " "})

    def test_the_place_can_be_named_by_the_caller(self) -> None:
        with refused("rates[1].binds.model must be text, got a number"):
            read_binds({"model": 3}, "rates[1].binds")

    def test_a_binding_that_is_no_object_is_refused(self) -> None:
        with refused("binds must be an object, got text"):
            read_binds("eleven_v3")


class TestGuarded:
    def test_a_good_read_is_returned_and_nothing_is_recorded(self) -> None:
        problems: list[str] = []

        assert guarded(problems, lambda: 5, 0) == 5
        assert problems == []

    def test_a_fault_is_recorded_and_the_fallback_stands_in(self) -> None:
        problems = ["earlier"]
        fallback: list[object] = []

        result = guarded(problems, lambda: as_list("no", "items"), fallback)

        assert (result, problems) == ([], ["earlier", "items must be a list, got text"])

    def test_a_failure_that_is_no_fault_of_the_file_goes_through(self) -> None:
        def broken_reader() -> int:
            raise KeyError("rules")

        with pytest.raises(KeyError):
            guarded([], broken_reader, 0)


def read_name(raw: object) -> str:
    return as_text(as_object(raw, "the item", ("id",))["id"], "id")


class TestReadEach:
    def test_every_good_item_is_read_in_order(self) -> None:
        problems: list[str] = []

        found = read_each(problems, "rates", [{"id": "b"}, {"id": "a"}], read_name)

        assert (found, problems) == (["b", "a"], [])

    def test_no_items_read_nothing(self) -> None:
        assert read_each([], "rates", [], read_name) == []

    def test_a_faulty_item_is_recorded_with_its_place_and_id_and_the_rest_is_kept(self) -> None:
        problems: list[str] = []
        items: list[object] = [{"id": "a"}, {"id": "b", "colour": 1}, {"id": "c"}]

        found = read_each(problems, "rates", items, read_name)

        assert found == ["a", "c"]
        assert problems == ["rates[1] (b): the item has unknown keys ['colour']"]

    @pytest.mark.parametrize(
        "item",
        [
            pytest.param({"id": 7}, id="id is no text"),
            pytest.param({"idx": "a"}, id="no id"),
            pytest.param("a", id="not an object"),
            pytest.param(None, id="null"),
        ],
    )
    def test_an_item_without_a_readable_id_is_named_by_place_alone(self, item: object) -> None:
        problems: list[str] = []

        read_each(problems, "rates", [item], read_name)

        assert len(problems) == 1
        assert problems[0].startswith("rates[0]: ")

    def test_a_failure_that_is_no_fault_of_the_file_goes_through(self) -> None:
        def broken_reader(raw: object) -> str:
            raise KeyError("id")

        with pytest.raises(KeyError):
            read_each([], "rates", [{}], broken_reader)

    def test_faults_are_added_after_those_already_recorded(self) -> None:
        problems = ["earlier"]

        read_each(problems, "rules", [3], read_name)

        assert problems == ["earlier", "rules[0]: the item must be an object, got a number"]


class TestBroken:
    def test_one_problem_makes_a_message_with_the_file_and_the_count(self) -> None:
        error = broken("en.json", ["rates[0]: wrong"])

        assert str(error) == "en.json breaks its own rules (1 problem(s)): rates[0]: wrong"

    def test_the_error_is_a_data_file_error_of_the_tools(self) -> None:
        assert isinstance(broken("en.json", ["x"]), DataFileError)
        assert isinstance(broken("en.json", ["x"]), DramaError)

    def test_up_to_a_dozen_problems_are_all_listed_without_a_tail(self) -> None:
        message = str(broken("en.json", [f"p{number}" for number in range(12)]))

        assert message.endswith("p10; p11")
        assert "more" not in message

    def test_beyond_a_dozen_the_rest_is_counted(self) -> None:
        message = str(broken("en.json", [f"p{number}" for number in range(13)]))

        assert message.endswith("p11; and 1 more")
        assert "p12" not in message
        assert "(13 problem(s))" in message

    def test_the_count_of_problems_is_logged_with_the_file(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dramakit.jsondata"):
            broken("en.json", ["a", "b"])

        assert [record.getMessage() for record in caplog.records] == ["en.json has 2 problem(s)"]


class TestFlags:
    @pytest.mark.parametrize("flag", [True, False])
    def test_true_and_false_are_flags(self, flag: bool) -> None:
        assert as_flag(flag, "speech") is flag

    @pytest.mark.parametrize(
        ("value", "words"),
        [(0, "a number"), (1, "a number"), ("true", "text"), (None, "null"), ([], "a list")],
    )
    def test_anything_else_is_refused_by_name(self, value: object, words: str) -> None:
        with refused(f"speech must be true or false, got {words}"):
            as_flag(value, "speech")


class TestWholeNumbers:
    @pytest.mark.parametrize("value", [0, 1, 30, -2])
    def test_an_integer_comes_back_as_it_is(self, value: int) -> None:
        assert as_whole(value, "count") == value

    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            (2.5, "2.5"),
            (4.0, "4.0"),
            (True, "true or false"),
            ("3", "text"),
            (None, "null"),
            ([3], "a list"),
        ],
    )
    def test_anything_else_is_refused_and_a_number_is_shown(
        self, value: object, shown: str
    ) -> None:
        with refused(f"count must be a whole number, got {shown}"):
            as_whole(value, "count")


class TestBands:
    def test_a_band_is_read_from_its_two_ends(self) -> None:
        assert read_band({"low": 4, "high": 30.5}, "clip_window") == Band(4, 30.5)

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("4 to 30", "clip_window must be an object, got text"),
            ({"low": 4}, "clip_window is missing ['high']"),
            ({"low": 4, "high": 30, "mid": 9}, "clip_window has unknown keys ['mid']"),
            ({"low": "4", "high": 30}, "clip_window.low must be a finite number, got text"),
            ({"low": 4, "high": None}, "clip_window.high must be a finite number, got null"),
            (
                {"low": 30, "high": 4},
                "clip_window: a band cannot have its low end 30 above its high end 4",
            ),
        ],
    )
    def test_a_faulty_band_is_refused_with_its_place(self, value: object, message: str) -> None:
        with refused(message):
            read_band(value, "clip_window")


class TestEvidenceLists:
    def test_every_entry_is_read_in_order_with_its_place(self) -> None:
        entries = read_evidence_list([evidence_json(note="a"), evidence_json(note="b")], "evidence")

        assert [entry.note for entry in entries] == ["a", "b"]

    def test_an_empty_list_is_left_to_the_owner(self) -> None:
        assert read_evidence_list([], "evidence") == ()

    def test_something_that_is_no_list_is_refused(self) -> None:
        with refused("evidence must be a list, got an object"):
            read_evidence_list({}, "evidence")

    def test_a_faulty_entry_is_named_by_its_index(self) -> None:
        with refused_with("evidence[1].kind must be one of"):
            read_evidence_list([evidence_json(), evidence_json(kind="rumour")], "evidence")


class TestFacts:
    def test_a_row_is_read_as_a_fact(self) -> None:
        fact = read_fact(
            {"what": "the window", "evidence": [evidence_json()]}, "profile.clip_window"
        )

        assert (fact.what, len(fact.evidence)) == ("the window", 1)

    def test_a_faulty_statement_is_named_by_place(self) -> None:
        with refused("profile.clip_window.what must be text, got a number"):
            read_fact({"what": 3, "evidence": [evidence_json()]}, "profile.clip_window")

    def test_a_faulty_entry_is_named_by_place(self) -> None:
        with refused_with("profile.clip_window.evidence[0].source must be text"):
            read_fact({"what": "w", "evidence": [evidence_json(source=3)]}, "profile.clip_window")

    def test_a_row_without_evidence_is_refused_by_the_fact(self) -> None:
        with refused_with("needs at least one evidence entry"):
            read_fact({"what": "the window", "evidence": []}, "profile.clip_window")
