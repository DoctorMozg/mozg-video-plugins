"""Text from a package as the plan checks compare it."""

from __future__ import annotations

import pytest
from dramakit.plan_text import compared


class TestCompared:
    @pytest.mark.parametrize(
        ("text", "word"),
        [
            ("wide", "wide"),
            ("Wide", "wide"),
            ("  wide  ", "wide"),
            ("MEDIUM CLOSE-UP", "medium close-up"),
            ("medium\n  close-up", "medium close-up"),
            ("Straße", "strasse"),
            ("wide\x07", "wide\x07"),
        ],
    )
    def test_a_word_is_one_line_in_lower_case(self, text: str, word: str) -> None:
        assert compared(text) == word

    @pytest.mark.parametrize("text", [None, "", " ", "\t\n  "])
    def test_no_word_is_none(self, text: str | None) -> None:
        assert compared(text) is None
