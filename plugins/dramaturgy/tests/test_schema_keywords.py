"""How a message of the contract validator names the value that broke a keyword."""

from __future__ import annotations

import pytest
from dramakit.schema_keywords import shown
from dramakit.text import SHOWN_LIMIT


class TestShown:
    @pytest.mark.parametrize(
        ("value", "named"),
        [
            pytest.param(True, "true", id="true"),
            pytest.param(False, "false", id="false"),
            pytest.param(None, "null", id="null"),
            pytest.param({}, "an object of 0 members", id="an empty object"),
            pytest.param({"a": 1}, "an object of 1 member", id="an object"),
            pytest.param([], "an array of 0 items", id="an empty array"),
            pytest.param([1, 2], "an array of 2 items", id="an array"),
            pytest.param(3, "3", id="a whole number"),
            pytest.param(2.5, "2.5", id="a fraction"),
            pytest.param("wide", "'wide'", id="text is quoted"),
            pytest.param("it's", '"it\'s"', id="an apostrophe changes the quotes"),
        ],
    )
    def test_a_value_is_named_by_its_kind_or_quoted(self, value: object, named: str) -> None:
        assert shown(value) == named

    @pytest.mark.parametrize(
        ("text", "named"),
        [
            pytest.param("12\n", "'12\\n'", id="a newline"),
            pytest.param("a\N{NO-BREAK SPACE}b", "'a\\xa0b'", id="a no-break space"),
            pytest.param("a\tb", "'a\\tb'", id="a tab"),
            pytest.param("a\x1bb", "'a\\x1bb'", id="a control character"),
        ],
    )
    def test_whitespace_and_controls_in_text_are_spelled_out(self, text: str, named: str) -> None:
        assert shown(text) == named

    def test_a_quoted_text_of_the_limit_is_named_whole(self) -> None:
        text = "x" * (SHOWN_LIMIT - 2)

        assert shown(text) == repr(text)

    def test_one_character_past_the_limit_leaves_out_the_middle(self) -> None:
        result = shown("x" * (SHOWN_LIMIT - 1))

        assert result == "'" + "x" * 28 + "..." + "x" * 27 + "'"
        assert len(result) == SHOWN_LIMIT

    def test_a_long_text_keeps_its_start_and_its_end(self) -> None:
        result = shown("start" + "-" * 100 + "end")

        assert result == "'start" + "-" * 23 + "..." + "-" * 24 + "end'"

    def test_a_trailing_newline_of_a_long_text_stays_in_view(self) -> None:
        assert shown("y" * 100 + "\n").endswith("\\n'")
