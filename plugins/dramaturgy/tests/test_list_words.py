"""A short list written as a piece of a sentence."""

from __future__ import annotations

import pytest
from dramakit.list_words import and_list


class TestAndList:
    @pytest.mark.parametrize(
        ("items", "written"),
        [
            pytest.param(["a clip"], "a clip", id="one item stands alone"),
            pytest.param(["a clip", "an in point"], "a clip and an in point", id="two"),
            pytest.param(["x", "y", "z"], "x, y and z", id="three have a comma and an and"),
            pytest.param(["w", "x", "y", "z"], "w, x, y and z", id="four"),
            pytest.param(("x", "y"), "x and y", id="a tuple is a list too"),
            pytest.param(["a, b", "c"], "a, b and c", id="a comma inside an item is kept"),
        ],
    )
    def test_the_items_read_the_way_a_sentence_lists_them(
        self, items: list[str], written: str
    ) -> None:
        assert and_list(items) == written

    @pytest.mark.parametrize(
        ("items", "refusal"),
        [
            pytest.param([], "at least one item", id="no items"),
            pytest.param([""], "item must be a non-empty text", id="an empty item"),
            pytest.param(["x", "   "], "item must be a non-empty text", id="an item of spaces"),
        ],
    )
    def test_a_list_with_nothing_to_say_is_refused(self, items: list[str], refusal: str) -> None:
        with pytest.raises(ValueError, match=refusal):
            and_list(items)
