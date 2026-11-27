"""The checks that every data file reader shares: what they accept, and how they refuse."""

from __future__ import annotations

from datetime import date

import pytest
from falkit.data_reader import DataReader
from falkit.errors import FalError


class DemoError(FalError):
    """The error a reader under test raises."""


@pytest.fixture
def reader() -> DataReader:
    return DataReader("demo.json", DemoError)


class TestFailure:
    def test_the_message_names_the_file_the_place_and_the_problem(self, reader: DataReader) -> None:
        error = reader.failure("tools/run", "is odd")

        assert (type(error), str(error)) == (DemoError, "demo.json: tools/run: is odd")


class TestAsObject:
    def test_an_object_is_given_back_as_it_is(self, reader: DataReader) -> None:
        body = {"a": 1}

        assert reader.as_object(body, "top") is body

    @pytest.mark.parametrize("value", [[], "text", 5, None, True])
    def test_anything_else_is_refused_with_what_was_found(
        self, reader: DataReader, value: object
    ) -> None:
        with pytest.raises(DemoError, match=r"^demo.json: top: must be an object, got "):
            reader.as_object(value, "top")

    def test_the_value_found_is_quoted_so_data_cannot_break_the_line(
        self, reader: DataReader
    ) -> None:
        with pytest.raises(DemoError) as caught:
            reader.as_object("a\nb" + "c" * 100, "top")

        message = str(caught.value)
        assert "\n" not in message
        assert message.startswith("demo.json: top: must be an object, got 'a\\nbcc")
        assert message.endswith("...")


class TestRequireKeys:
    def test_exactly_the_required_keys_pass(self, reader: DataReader) -> None:
        reader.require_keys({"a": 1, "b": 2}, "top", ("a", "b"))

    def test_optional_keys_may_be_there_or_not(self, reader: DataReader) -> None:
        reader.require_keys({"a": 1}, "top", ("a",), ("b",))
        reader.require_keys({"a": 1, "b": 2}, "top", ("a",), ("b",))

    @pytest.mark.parametrize(
        ("body", "problem"),
        [
            ({"a": 1}, "lacks b"),
            ({}, "lacks a, b"),
            ({"a": 1, "b": 2, "z": 3, "y": 4}, "has unexpected y, z"),
            ({"a": 1, "z": 3}, "lacks b; has unexpected z"),
        ],
        ids=["missing one", "missing all", "unexpected sorted", "both problems"],
    )
    def test_a_missing_or_unexpected_key_is_named(
        self, reader: DataReader, body: dict[str, int], problem: str
    ) -> None:
        with pytest.raises(DemoError) as caught:
            reader.require_keys(body, "top", ("a", "b"))

        assert str(caught.value) == f"demo.json: top: {problem}"


class TestTexts:
    def test_a_text_is_given_back_untrimmed(self, reader: DataReader) -> None:
        assert reader.require_text({"k": " a b "}, "k", "top") == " a b "

    @pytest.mark.parametrize("value", ["", "  \n", 5, None, ["x"]])
    def test_a_blank_or_non_text_value_is_refused_at_its_key(
        self, reader: DataReader, value: object
    ) -> None:
        with pytest.raises(DemoError, match=r"^demo.json: top/k: must be a non-empty text, got "):
            reader.require_text({"k": value}, "k", "top")

    def test_an_optional_text_that_is_absent_is_empty(self, reader: DataReader) -> None:
        assert reader.optional_text({}, "k", "top") == ""

    def test_an_optional_text_that_is_there_must_be_a_real_text(self, reader: DataReader) -> None:
        assert reader.optional_text({"k": "hi"}, "k", "top") == "hi"
        with pytest.raises(DemoError, match=r"top/k: must be a non-empty text"):
            reader.optional_text({"k": ""}, "k", "top")


class TestChoice:
    def test_a_listed_value_is_given_back(self, reader: DataReader) -> None:
        assert reader.require_choice({"k": "b"}, "k", ("a", "b"), "top") == "b"

    @pytest.mark.parametrize("value", ["c", "", None, 1, ["a"]])
    def test_an_unlisted_value_is_refused_with_the_choices(
        self, reader: DataReader, value: object
    ) -> None:
        with pytest.raises(DemoError, match=r"top/k: must be one of a, b, got "):
            reader.require_choice({"k": value}, "k", ("a", "b"), "top")


class TestUrl:
    def test_an_https_address_is_given_back(self, reader: DataReader) -> None:
        address = "https://fal.ai/mcp?x=1#top"

        assert reader.require_url({"u": address}, "u", "top") == address

    @pytest.mark.parametrize(
        "value",
        [
            "http://fal.ai/mcp",
            "ftp://fal.ai",
            "https://",
            "fal.ai/mcp",
            "https://fal.ai/a b",
            "https://[::1",
            "",
            5,
            None,
        ],
        ids=[
            "plain http",
            "ftp",
            "no host",
            "no scheme",
            "space",
            "broken bracket",
            "empty",
            "number",
            "null",
        ],
    )
    def test_anything_but_an_https_address_without_spaces_is_refused(
        self, reader: DataReader, value: object
    ) -> None:
        with pytest.raises(DemoError, match=r"top/u: must be an https address without spaces"):
            reader.require_url({"u": value}, "u", "top")


class TestDay:
    def test_a_written_date_is_read(self, reader: DataReader) -> None:
        assert reader.require_day({"d": "2026-10-24"}, "d", "top") == date(2026, 10, 24)

    @pytest.mark.parametrize(
        "value",
        [
            "2026-02-30",
            "2026-13-01",
            "2026-1-1",
            "24-10-2026",
            " 2026-10-24",
            "2026-10-24 ",
            "",
            20261024,
            None,
        ],
        ids=[
            "no such day",
            "no such month",
            "short parts",
            "other order",
            "leading space",
            "trailing space",
            "empty",
            "number",
            "null",
        ],
    )
    def test_anything_but_a_real_day_written_year_month_day_is_refused(
        self, reader: DataReader, value: object
    ) -> None:
        with pytest.raises(DemoError, match=r"top/d: must be a date written YYYY-MM-DD, got "):
            reader.require_day({"d": value}, "d", "top")
