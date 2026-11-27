"""Pointing the takers of an output at another: every form that takes it, and the waits."""

from __future__ import annotations

import pytest
from fal_plan_docs import Json
from falkit.judge_repoint import (
    json_object,
    position_of,
    repoint,
    requests_of,
    retarget,
    swap_target,
)
from falkit.ledger_cli_write import Refusal


class TestRetarget:
    @pytest.mark.parametrize(
        ("text", "moved"),
        [
            ("@ref:old", "@ref:new"),
            ("@tail:old:1.5", "@tail:new:1.5"),
            ("@part:old:0:2", "@part:new:0:2"),
            ("@frame:old:4.5", "@frame:new:4.5"),
            ("@frame:old:0", "@frame:new:0"),
            ("@ref:old#2", "@ref:new#2"),
        ],
    )
    def test_each_form_that_takes_an_output_follows_it(self, text: str, moved: str) -> None:
        assert retarget(text, "old", "new") == moved

    @pytest.mark.parametrize(
        "text",
        [
            *[
                "@ref:older#2",
                "@ref:old#x#2",
                "@ref:older",
                "@ref:other",
                "@tail:older:1",
                "@part:older:0:2",
                "@frame:older:2",
            ],
            *["old", "@file:old", "", "@frame:old", "@FRAME:old:2"],
        ],
    )
    def test_a_name_that_only_starts_like_the_old_one_stays(self, text: str) -> None:
        assert retarget(text, "old", "new") == text

    @pytest.mark.parametrize("text", ["@tail:other:old", "@frame:other:old"])
    def test_the_id_after_the_seconds_is_not_a_target(self, text: str) -> None:
        assert retarget(text, "old", "new") == text


class TestSwapTarget:
    def test_it_reaches_into_lists_and_objects_at_any_depth(self) -> None:
        value = {
            "a": ["@ref:old", {"b": "@tail:old:2"}],
            "c": "@part:old:0:1",
            "d": "text",
            "e": {"first_frame_url": "@frame:old:3"},
        }

        assert swap_target(value, "old", "new") == {
            "a": ["@ref:new", {"b": "@tail:new:2"}],
            "c": "@part:new:0:1",
            "d": "text",
            "e": {"first_frame_url": "@frame:new:3"},
        }

    def test_what_is_not_a_string_stays(self) -> None:
        assert swap_target({"n": 4, "f": 1.5, "t": True, "z": None}, "old", "new") == {
            "n": 4,
            "f": 1.5,
            "t": True,
            "z": None,
        }

    def test_the_value_given_is_not_changed(self) -> None:
        value = {"a": ["@ref:old"]}

        swap_target(value, "old", "new")

        assert value == {"a": ["@ref:old"]}


class TestRepoint:
    def holder(self, **changes: object) -> Json:
        body: Json = {
            "id": "taker",
            "input": {"image_urls": ["@ref:old", "@ref:other"]},
            "depends_on": ["old", "other"],
        }
        return body | changes

    def test_the_input_and_the_wait_both_move(self) -> None:
        taker = self.holder()

        repoint(taker, "old", "new")

        assert taker["input"] == {"image_urls": ["@ref:new", "@ref:other"]}
        assert taker["depends_on"] == ["new", "other"]

    def test_the_new_output_takes_the_place_of_the_old_one_in_the_list(self) -> None:
        taker = self.holder(depends_on=["first", "old", "last"])

        repoint(taker, "old", "new")

        assert taker["depends_on"] == ["first", "new", "last"]

    def test_a_request_that_did_not_wait_for_the_old_one_waits_for_the_new_one(self) -> None:
        taker = self.holder(depends_on=[])

        repoint(taker, "old", "new")

        assert taker["depends_on"] == ["new"]

    def test_a_request_with_no_waits_at_all_gets_one(self) -> None:
        taker = self.holder()
        del taker["depends_on"]

        repoint(taker, "old", "new")

        assert taker["depends_on"] == ["new"]

    def test_a_wait_is_never_listed_twice(self) -> None:
        taker = self.holder(depends_on=["new", "old"])

        repoint(taker, "old", "new")

        assert taker["depends_on"] == ["new"]

    def test_a_tail_of_a_take_follows_the_redraw_of_it(self) -> None:
        taker = self.holder(input={"image_urls": ["@tail:old:1.5"]})

        repoint(taker, "old", "new")

        assert taker["input"] == {"image_urls": ["@tail:new:1.5"]}

    def test_an_input_that_is_no_object_becomes_an_empty_one(self) -> None:
        taker = self.holder(input="text")

        repoint(taker, "old", "new")

        assert taker["input"] == {}


class TestFindingRequests:
    def test_the_list_is_the_one_in_the_document(self) -> None:
        document: Json = {"requests": [{"id": "a"}, {"id": "b"}]}

        requests_of(document).append({"id": "c"})

        assert [each["id"] for each in document["requests"]] == ["a", "b", "c"]  # type: ignore[attr-defined]

    @pytest.mark.parametrize("document", [{}, {"requests": "x"}, {"requests": [{"id": "a"}, 4]}])
    def test_a_document_with_no_list_of_requests_is_refused(self, document: Json) -> None:
        with pytest.raises(Refusal, match="no list of requests to edit"):
            requests_of(document)

    def test_a_request_is_found_by_its_id(self) -> None:
        assert position_of([{"id": "a"}, {"id": "b"}], "b") == 1

    def test_a_request_that_is_gone_says_the_file_changed(self) -> None:
        with pytest.raises(Refusal, match="no request 'c'; it changed since it was read"):
            position_of([{"id": "a"}], "c")

    def test_json_object_is_the_object_or_an_empty_one(self) -> None:
        assert json_object({"a": 1}) == {"a": 1}
        assert json_object([1]) == {}
        assert json_object(None) == {}
