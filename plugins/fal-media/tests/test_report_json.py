"""The JSON that the report commands print: indented, one trailing newline, ASCII only."""

from __future__ import annotations

import json

import pytest
from falkit.report_json import to_json


class TestToJson:
    def test_a_document_is_indented_and_ends_with_one_newline(self) -> None:
        text = to_json({"a": 1, "b": [True, None]})

        assert text == '{\n  "a": 1,\n  "b": [\n    true,\n    null\n  ]\n}\n'

    @pytest.mark.parametrize("value", ["café", "中文", "\x1b[31m", "line\nbreak", "‮"])
    def test_a_text_from_fal_is_escaped_and_comes_back_whole(self, value: str) -> None:
        text = to_json({"v": value})

        assert text.isascii()
        assert "\x1b" not in text
        assert json.loads(text) == {"v": value}

    def test_the_keys_keep_the_order_they_were_given(self) -> None:
        text = to_json({"z": 1, "a": 2})

        assert text.index('"z"') < text.index('"a"')
