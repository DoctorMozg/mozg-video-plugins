"""The input a refusal flags, read from the error list of fal in an answer or in an error text."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fal_post_docs import (
    SECRET_PROMPT,
    as_blocks,
    as_plain,
    as_string,
    as_structured,
    policy_error,
)
from falkit.flagged import Flagged
from falkit.hook_results import MAX_DETAIL_ITEMS, read_error_text, read_reply

LABELS = ["sexual", "model_moderated"]
FLAGGED = Flagged(("body", "image_urls", 1), tuple(LABELS))
ERROR_LINE = "content_policy_violation at body.image_urls.1: The content could not be processed"


def refusal() -> dict[str, object]:
    """The error list of a refusal that flags the second picture of a list, with two labels."""
    return policy_error(loc=("body", "image_urls", 1), categories=LABELS)


def item(error_type: str, **fields: object) -> dict[str, object]:
    return {"loc": ["body", "x"], "msg": f"{error_type} happened", "type": error_type, **fields}


class TestTheListOfAnAnswer:
    def test_the_place_and_the_labels_of_the_refusal_are_read(self) -> None:
        reply = read_reply(refusal())

        assert (reply.error, reply.flagged) == (ERROR_LINE, FLAGGED)

    @pytest.mark.parametrize("shape", [as_blocks, as_string, as_structured, as_plain])
    def test_every_shape_of_an_answer_gives_the_same(
        self, shape: Callable[[object], object]
    ) -> None:
        assert read_reply(shape(refusal())).flagged == FLAGGED

    def test_a_list_that_is_the_whole_body_is_read_as_well(self) -> None:
        body = refusal()["detail"]

        assert read_reply(json.dumps(body)).flagged == FLAGGED

    def test_the_prompt_that_fal_echoes_is_nowhere_in_what_is_read(self) -> None:
        reply = read_reply(refusal())

        assert SECRET_PROMPT not in repr(reply)

    def test_a_refusal_without_labels_gives_its_place(self) -> None:
        reply = read_reply(policy_error())

        assert reply.flagged == Flagged(("body", "prompt"))

    def test_a_refusal_with_neither_a_place_nor_labels_gives_nothing(self) -> None:
        reply = read_reply(policy_error(loc=()))

        assert reply.error is not None
        assert reply.flagged is None

    def test_the_first_refusal_of_the_list_is_the_one_read(self) -> None:
        first = item("content_policy_violation", loc=["body", "first"], categories=["hate"])
        second = item("content_policy_violation", loc=["body", "second"], categories=["sexual"])
        body = {"detail": [item("missing"), first, second]}

        assert read_reply(body).flagged == Flagged(("body", "first"), ("hate",))

    def test_an_error_of_another_type_gives_no_place_even_if_it_has_one(self) -> None:
        body = {"detail": [item("value_error", categories=["hate"])]}

        reply = read_reply(body)

        assert reply.error is not None
        assert reply.flagged is None

    def test_a_refusal_after_the_errors_that_are_told_is_not_read(self) -> None:
        refused = item("content_policy_violation", categories=["hate"])
        body = {"detail": [item("missing")] * MAX_DETAIL_ITEMS + [refused]}

        reply = read_reply(body)

        assert (reply.error or "").count("missing at") == MAX_DETAIL_ITEMS
        assert reply.flagged is None

    def test_a_list_with_an_item_that_has_no_message_is_no_error_list_at_all(self) -> None:
        broken = item("content_policy_violation", categories=["hate"])
        del broken["msg"]

        reply = read_reply({"detail": [broken]})

        assert (reply.error, reply.flagged) == (None, None)

    @pytest.mark.parametrize(
        "body",
        [
            {"status": "COMPLETED", "error_type": "content_policy_violation", "error": "refused"},
            {"video": {"url": "https://v3.fal.media/files/zebra/clip.mp4"}},
            {"detail": "Not found"},
            {"detail": []},
        ],
        ids=["error fields", "a result", "a text for a list", "an empty list"],
    )
    def test_an_answer_without_an_error_list_flags_nothing(self, body: dict[str, object]) -> None:
        assert read_reply(body).flagged is None

    def test_what_is_no_json_flags_nothing(self) -> None:
        assert read_reply("422 content_policy_violation").flagged is None


class TestTheErrorTextOfAFailedCall:
    def test_a_text_that_is_the_error_body_is_read_like_an_answer(self) -> None:
        reply = read_error_text(json.dumps(refusal()))

        assert (reply.error, reply.flagged) == (ERROR_LINE, FLAGGED)

    @pytest.mark.parametrize(
        "lead_in",
        ["HTTP 422: ", "HTTP 422:", "Error: 422 content_policy_violation\n", "MCP error -32603: "],
    )
    def test_a_lead_in_before_the_body_is_passed_over(self, lead_in: str) -> None:
        reply = read_error_text(lead_in + json.dumps(refusal()))

        assert (reply.error, reply.flagged) == (ERROR_LINE, FLAGGED)

    def test_a_text_that_is_a_bare_list_of_errors_is_read_as_it_stands(self) -> None:
        reply = read_error_text(json.dumps(refusal()["detail"]))

        assert (reply.error, reply.flagged) == (ERROR_LINE, FLAGGED)

    def test_the_echoed_prompt_is_nowhere_in_what_is_read(self) -> None:
        assert SECRET_PROMPT not in repr(read_error_text("HTTP 422: " + json.dumps(refusal())))

    @pytest.mark.parametrize(
        "text",
        [
            "422 content_policy_violation",
            "no error text",
            "",
            "HTTP 500: {not json",
            "HTTP 500: {}",
            '{"detail": "Not found"}',
            "[1, 2]",
            "see {the docs} and then " + json.dumps(refusal()),
        ],
        ids=[
            "plain text",
            "words",
            "empty",
            "broken json",
            "an empty object",
            "a text for a list",
            "a list of numbers",
            "a brace in the lead-in",
        ],
    )
    def test_a_text_without_a_readable_error_body_is_no_error(self, text: str) -> None:
        reply = read_error_text(text)

        assert (reply.error, reply.flagged) == (None, None)
