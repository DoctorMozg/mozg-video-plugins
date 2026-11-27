"""The reader of fal's answers: every shape Claude Code hands over, and what it takes from them.
Both shapes are measured (2.1.302); the field names of fal are UNTESTED against a live server."""

from __future__ import annotations

import json

import pytest
from fal_hook_docs import real_payload
from falkit.hook_results import (
    OutputLink,
    Reply,
    clean_id,
    clean_url,
    read_answer,
    read_reply,
    request_id_in_url,
)

REQUEST = "8f8b6a4e-1111-2222-3333-444455556666"
QUEUE = "https://queue.fal.run/toy/video/requests"
OUTPUT = "https://v3.fal.media/files/zebra/clip.mp4"
# The shape fal's MCP server gives: the original, percent-encoded, inside a resizing link.
PREVIEW = (
    "https://refinery.fal.media/url/https%3A%2F%2Fv3.fal.media%2Ffiles%2Fzebra%2Fplate.png"
    "/tr:w-768,h-768,c-at_max,q-75/preview.webp"
)
PROMPT = "a quiet street, SECRET-PROMPT-7731"
ECHOING = {"request_id": REQUEST, "recipe": {"input": {"prompt": PROMPT}}}


def blocks(body: object) -> list[dict[str, str]]:
    return [{"type": "text", "text": json.dumps(body)}]


def recorded(name: str) -> object:
    return json.loads(real_payload(name))["tool_response"]


def nested(depth: int, leaf: object) -> object:
    """A dict inside a dict, `depth` levels deep, with the leaf at the bottom."""
    return leaf if depth == 0 else {"a": nested(depth - 1, leaf)}


def nested_lists(depth: int, leaf: object) -> str:
    """JSON of a list inside a list, `depth` levels deep, with the leaf at the bottom."""
    return "[" * depth + json.dumps(leaf) + "]" * depth


def very_deep(depth: int) -> dict[str, object]:
    """Deeper than the recursion limit, so it is built in a loop and not by a function."""
    node: dict[str, object] = {}
    for _ in range(depth):
        node = {"a": node}
    return node


class TestRecordedShapes:
    def test_the_answer_of_a_tool_without_an_output_schema_is_a_list_of_text_blocks(self) -> None:
        reply = read_reply(recorded("post_text_blocks.json"))

        assert reply.readable
        assert (reply.request_id, reply.status_url) == (
            "req-0001",
            "https://example.invalid/status/1",
        )

    def test_the_answer_of_a_tool_with_an_output_schema_is_a_json_string(self) -> None:
        reply = read_reply(recorded("post_structured_string.json"))

        assert reply.readable
        assert (reply.request_id, reply.status_url) == (
            "req-0002",
            "https://example.invalid/status/2",
        )

    def test_the_recipe_echo_of_a_recorded_answer_is_not_part_of_the_text(self) -> None:
        reply = read_reply(recorded("post_text_blocks.json"))

        assert "recipe" not in reply.text
        assert "prompt" not in reply.text


class TestOtherShapes:
    def test_structured_content_is_preferred_over_the_text_next_to_it(self) -> None:
        answer = {
            "content": blocks({"request_id": "from-text"}),
            "structuredContent": {"request_id": "from-structure"},
        }

        assert read_reply(answer).request_id == "from-structure"

    @pytest.mark.parametrize("structured", [["x"], "text", 5, None])
    def test_structured_content_that_is_not_an_object_is_passed_over(
        self, structured: object
    ) -> None:
        answer = {"structuredContent": structured, "content": blocks({"request_id": REQUEST})}

        assert read_reply(answer).request_id == REQUEST

    def test_a_result_object_with_content_blocks_is_read_through_them(self) -> None:
        answer = {"content": blocks({"status": "COMPLETED"}), "isError": False}

        assert read_reply(answer).status == "completed"

    def test_a_plain_object_is_the_answer_itself(self) -> None:
        assert read_reply({"request_id": REQUEST}).request_id == REQUEST

    def test_a_plain_object_with_content_that_is_not_blocks_is_the_answer_itself(self) -> None:
        answer = {"content": "not a list", "request_id": REQUEST}

        assert read_reply(answer).request_id == REQUEST

    def test_a_json_string_inside_a_json_string_is_opened_once_more(self) -> None:
        twice = json.dumps(json.dumps({"request_id": REQUEST}))

        assert read_reply(twice).request_id == REQUEST

    def test_three_layers_of_quoting_are_not_unpacked(self) -> None:
        thrice = json.dumps(json.dumps(json.dumps({"request_id": REQUEST})))

        reply = read_reply(thrice)

        assert (reply.readable, reply.request_id) == (False, None)

    def test_the_first_text_block_that_holds_json_decides_and_the_text_keeps_every_block(
        self,
    ) -> None:
        answer = [
            {"type": "text", "text": "Submitted."},
            {"type": "text", "text": json.dumps({"request_id": REQUEST})},
            {"type": "text", "text": json.dumps({"request_id": "later"})},
        ]

        reply = read_reply(answer)

        assert reply.request_id == REQUEST

    def test_blocks_that_are_not_text_are_skipped(self) -> None:
        answer = [
            {"type": "image", "data": "AAAA", "mimeType": "image/png"},
            {"type": "text"},
            {"type": "text", "text": 5},
            "stray",
            {"type": "text", "text": json.dumps({"request_id": REQUEST})},
        ]

        assert read_reply(answer).request_id == REQUEST

    def test_text_that_is_not_json_is_kept_as_it_is_and_not_called_readable(self) -> None:
        reply = read_reply([{"type": "text", "text": "Job queued, check back later"}])

        assert reply == Reply(text="Job queued, check back later")

    @pytest.mark.parametrize("raw", ["42", '"text"', "null", "true", "1.5"])
    def test_a_json_value_that_is_neither_object_nor_list_is_no_answer(self, raw: str) -> None:
        assert read_reply(raw) == Reply(text=raw)

    @pytest.mark.parametrize("response", [None, 5, 1.5, True, [], [[]], [None]])
    def test_nothing_usable_gives_an_empty_reply(self, response: object) -> None:
        assert read_reply(response) == Reply()

    def test_an_empty_object_is_readable_but_says_nothing(self) -> None:
        reply = read_reply({})

        assert reply.readable
        assert (reply.status, reply.error, reply.links) == (None, None, ())

    def test_an_object_that_repeats_a_key_is_not_read_because_it_says_two_things(self) -> None:
        reply = read_reply('{"request_id": "first", "request_id": "second"}')

        assert (reply.readable, reply.request_id) == (False, None)

    def test_not_a_number_is_not_read(self) -> None:
        assert not read_reply('{"seed": NaN}').readable

    def test_an_answer_nested_beyond_what_the_parser_allows_is_text_and_not_a_crash(self) -> None:
        raw = "[" * 200_000 + "]" * 200_000

        assert read_reply(raw) == Reply(text=raw)

    def test_an_answer_nested_a_little_is_read_but_cut_in_the_stored_text(self) -> None:
        reply = read_reply(json.dumps(nested(40, "leaf")))

        assert reply.readable
        assert "leaf" not in reply.text
        assert '"..."' in reply.text

    def test_the_stored_text_keeps_twelve_levels_and_cuts_what_lies_below(self) -> None:
        kept = read_reply(json.dumps(nested(12, "leaf"))).text
        cut = read_reply(json.dumps(nested(13, "leaf"))).text

        assert "leaf" in kept
        assert "leaf" not in cut
        assert '"..."' in cut

    def test_a_value_that_cannot_be_written_back_as_json_falls_back_to_the_raw_text(self) -> None:
        reply = read_reply({"content": 7, "when": {1, 2}})

        assert reply.readable
        assert reply.text == ""


class TestReadAnswer:
    @pytest.mark.parametrize(
        ("response", "text"),
        [
            (json.dumps(ECHOING), json.dumps(ECHOING)),
            (blocks(ECHOING), json.dumps(ECHOING)),
            (
                [{"type": "text", "text": "words"}, *blocks(ECHOING)],
                "words\n" + json.dumps(ECHOING),
            ),
            ({"content": blocks(ECHOING)}, json.dumps(ECHOING)),
            ({"structuredContent": ECHOING}, ""),
            (ECHOING, ""),
        ],
        ids=[
            "json string",
            "text blocks",
            "words before json",
            "result object",
            "structured",
            "object",
        ],
    )
    def test_the_json_of_an_answer_comes_back_whole_with_the_echoes_in_it(
        self, response: object, text: str
    ) -> None:
        assert read_answer(response) == (text, ECHOING)

    def test_a_list_is_a_body_when_it_arrives_as_text(self) -> None:
        assert read_answer(json.dumps([1, {"a": 2}])) == ('[1, {"a": 2}]', [1, {"a": 2}])

    @pytest.mark.parametrize(
        ("response", "text"),
        [
            ("rate limited", "rate limited"),
            ([{"type": "text", "text": "rate limited"}], "rate limited"),
            ("5", "5"),
            (None, ""),
            (7, ""),
            ([], ""),
        ],
        ids=["words", "text block", "a bare number", "none", "a number", "no blocks"],
    )
    def test_an_answer_without_a_body_keeps_its_text_and_has_no_body(
        self, response: object, text: str
    ) -> None:
        assert read_answer(response) == (text, None)

    def test_the_reply_drops_the_echoes_that_the_answer_keeps(self) -> None:
        assert "prompt" in json.dumps(read_answer(blocks(ECHOING))[1])
        assert "prompt" not in read_reply(blocks(ECHOING)).text


class TestFields:
    def test_the_request_id_and_the_three_urls_come_from_the_top_of_the_answer(self) -> None:
        reply = read_reply(
            {
                "request_id": REQUEST,
                "status_url": f"{QUEUE}/{REQUEST}/status",
                "response_url": f"{QUEUE}/{REQUEST}",
                "cancel_url": f"{QUEUE}/{REQUEST}/cancel",
            }
        )

        assert reply.request_id == REQUEST
        assert reply.status_url == f"{QUEUE}/{REQUEST}/status"
        assert reply.response_url == f"{QUEUE}/{REQUEST}"
        assert reply.cancel_url == f"{QUEUE}/{REQUEST}/cancel"

    def test_an_id_a_few_levels_down_is_found_when_the_top_has_none(self) -> None:
        assert read_reply({"job": {"meta": {"request_id": REQUEST}}}).request_id == REQUEST

    def test_the_outer_id_wins_over_an_inner_one(self) -> None:
        reply = read_reply({"job": {"request_id": "inner"}, "request_id": "outer"})

        assert reply.request_id == "outer"

    def test_an_id_that_only_the_echo_of_the_request_holds_is_not_taken(self) -> None:
        reply = read_reply({"recipe": {"request_id": "echoed"}, "input": {"request_id": "x"}})

        assert reply.request_id is None

    def test_an_id_inside_a_list_is_found(self) -> None:
        assert read_reply({"jobs": [{"request_id": REQUEST}]}).request_id == REQUEST

    def test_an_id_is_found_down_to_the_sixth_level_and_not_below(self) -> None:
        assert read_reply(nested(5, {"request_id": REQUEST})).request_id == REQUEST
        assert read_reply(nested(6, {"request_id": REQUEST})).request_id is None

    def test_a_blank_id_is_skipped_for_the_next_one(self) -> None:
        reply = read_reply({"request_id": "  ", "job": {"request_id": REQUEST}})

        assert reply.request_id == REQUEST

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("COMPLETED", "completed"),
            ("completed", "completed"),
            ("  In_Progress ", "in_progress"),
            ("IN_QUEUE", "in_queue"),
        ],
    )
    def test_a_status_is_read_without_regard_to_case_or_padding(
        self, raw: str, expected: str
    ) -> None:
        assert read_reply({"status": raw}).status == expected

    def test_a_status_one_level_down_is_read_and_two_levels_down_is_not(self) -> None:
        assert read_reply({"job": {"status": "COMPLETED"}}).status == "completed"
        assert read_reply({"job": {"inner": {"status": "COMPLETED"}}}).status is None

    def test_a_status_inside_the_echo_is_not_the_status_of_the_job(self) -> None:
        assert read_reply({"recipe": {"status": "completed"}}).status is None

    def test_a_status_is_folded_to_a_line_and_cut(self) -> None:
        status = read_reply({"status": "A\nB " + "x" * 200}).status

        assert status is not None
        assert len(status) == 60
        assert status.startswith("a b x")

    def test_a_status_that_is_not_text_is_no_status(self) -> None:
        assert read_reply({"status": 5}).status is None

    @pytest.mark.parametrize(
        ("status", "completed"),
        [
            ("COMPLETED", True),
            ("completed", True),
            ("already_completed", False),
            ("complete", False),
            ("in_progress", False),
        ],
    )
    def test_only_the_word_completed_means_completed(self, status: str, completed: bool) -> None:
        assert read_reply({"status": status}).completed is completed


class TestIdsAndUrls:
    @pytest.mark.parametrize(
        "value", [REQUEST, "req-0001", "a", "A1._:-x", "a" * 200, f"  {REQUEST}  "]
    )
    def test_an_id_made_of_usual_characters_is_accepted(self, value: str) -> None:
        assert clean_id(value) == value.strip()

    @pytest.mark.parametrize(
        "value",
        ["", " ", "a" * 201, "a b", "a/b", "-abc", ".abc", "a\nb", None, 5, ["a"]],
    )
    def test_anything_else_is_not_trusted_as_the_key_of_a_job(self, value: object) -> None:
        assert clean_id(value) is None

    def test_an_id_that_fails_the_check_leaves_the_reply_without_one(self) -> None:
        assert read_reply({"request_id": "not an id"}).request_id is None

    @pytest.mark.parametrize(
        "value",
        [
            OUTPUT,
            "http://example.com/a",
            f"  {OUTPUT}  ",
            "https://example.com/a?b=c#d",
            "https://x.y",
        ],
    )
    def test_an_http_url_of_plain_ascii_is_accepted(self, value: str) -> None:
        assert clean_url(value) == value.strip()

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "ftp://example.com/a",
            "javascript:alert(1)",
            "data:text/plain;base64,AAAA",
            "file:///etc/passwd",
            "https://",
            "example.com/a",
            "https://example.com/a b",
            "https://example.com/a\nb",
            "https://example.com/\N{CYRILLIC SMALL LETTER YA}",
            "https://example.com/" + "a" * 2048,
            "https://example.com/" + "a" * (2049 - len("https://example.com/")),
            "https://example.com/a\x07b",
            "https://[::1/a",
            None,
            5,
            ["https://example.com"],
        ],
    )
    def test_anything_else_is_not_kept_as_a_url(self, value: object) -> None:
        assert clean_url(value) is None

    def test_a_url_of_exactly_the_longest_length_is_accepted(self) -> None:
        url = "https://example.com/" + "a" * (2048 - len("https://example.com/"))

        assert clean_url(url) == url

    def test_a_queue_url_that_fails_the_check_leaves_the_reply_without_it(self) -> None:
        assert read_reply({"status_url": "queue.fal.run/x"}).status_url is None

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            (f"{QUEUE}/{REQUEST}/status", REQUEST),
            (f"{QUEUE}/{REQUEST}", REQUEST),
            (f"{QUEUE}/{REQUEST}/cancel", REQUEST),
            (f"{QUEUE}/{REQUEST}/status?logs=1", REQUEST),
            ("https://queue.fal.run/fal-ai/x/requests/req-9/response", "req-9"),
            ("https://queue.fal.run/fal-ai/x/requests/", None),
            ("https://queue.fal.run/fal-ai/x/", None),
            ("https://queue.fal.run/fal-ai/x/requests/-bad", None),
            ("not a url /requests/abc", None),
            (None, None),
            (7, None),
        ],
    )
    def test_the_id_of_a_job_is_read_from_the_url_that_names_it(
        self, url: object, expected: str | None
    ) -> None:
        assert request_id_in_url(url) == expected


class TestLinks:
    def test_the_url_of_an_output_file_is_listed_with_the_place_it_was_found_in(self) -> None:
        reply = read_reply({"video": {"url": OUTPUT, "content_type": "video/mp4"}, "seed": 7})

        assert reply.links == (OutputLink("video.url", OUTPUT),)

    def test_paths_name_keys_and_list_positions(self) -> None:
        body = {
            "images": [{"url": OUTPUT + "1"}, {"url": OUTPUT + "2"}],
            "a": {"b": [OUTPUT + "3"]},
        }

        paths = [link.path for link in read_reply(body).links]

        assert paths == ["images[0].url", "images[1].url", "a.b[0]"]

    def test_a_json_list_at_the_top_has_paths_that_start_with_a_position(self) -> None:
        reply = read_reply(json.dumps([{"url": OUTPUT}]))

        assert reply.links == (OutputLink("[0].url", OUTPUT),)

    def test_a_list_of_blocks_is_text_and_not_an_answer_made_of_lists(self) -> None:
        assert read_reply([{"url": OUTPUT}]).links == ()

    def test_the_urls_of_the_queue_are_not_output(self) -> None:
        body = {
            "status_url": f"{QUEUE}/x/status",
            "response_url": f"{QUEUE}/x",
            "cancel_url": f"{QUEUE}/x/cancel",
            "logs_url": "https://QUEUE.FAL.RUN/toy/video/requests/x/logs",
            "video": {"url": OUTPUT},
        }

        assert read_reply(body).links == (OutputLink("video.url", OUTPUT),)

    @pytest.mark.parametrize("key", ["status_url", "response_url", "cancel_url"])
    def test_the_queue_urls_are_left_out_wherever_their_keys_stand(self, key: str) -> None:
        body = {"job": {key: "https://files.example.com/not-queue"}}

        assert read_reply(body).links == ()

    @pytest.mark.parametrize("echo", ["recipe", "input", "payload"])
    def test_what_the_user_sent_comes_back_in_the_echo_and_is_not_output(self, echo: str) -> None:
        body = {echo: {"image_url": "https://user.example.com/mine.png"}, "video": {"url": OUTPUT}}

        assert read_reply(body).links == (OutputLink("video.url", OUTPUT),)

    def test_the_preview_that_fal_s_mcp_server_adds_to_a_finished_image_is_not_output(
        self,
    ) -> None:
        body = {
            "status": "COMPLETED",
            "result": {"images": [{"url": OUTPUT}]},
            "media": [{"url": OUTPUT}],
            "previews": [{"preview_url": PREVIEW}],
        }

        assert read_reply(body).links == (OutputLink("result.images[0].url", OUTPUT),)

    def test_a_preview_url_beside_an_output_is_left_out(self) -> None:
        body = {"image": {"url": OUTPUT, "preview_url": PREVIEW}}

        assert read_reply(body).links == (OutputLink("image.url", OUTPUT),)

    def test_the_same_url_twice_is_listed_once_under_the_first_place(self) -> None:
        body = {"video": {"url": OUTPUT}, "copy": {"url": OUTPUT}}

        assert read_reply(body).links == (OutputLink("video.url", OUTPUT),)

    def test_the_urls_stay_in_the_order_of_the_answer(self) -> None:
        urls = [f"https://v3.fal.media/files/{n}.png" for n in range(5)]

        found = read_reply({"images": [{"url": url} for url in urls]}).links

        assert [link.url for link in found] == urls

    def test_the_list_stops_at_the_most_a_ledger_row_may_hold(self) -> None:
        body = {"images": [{"url": f"https://v3.fal.media/files/{n}.png"} for n in range(150)]}

        assert len(read_reply(body).links) == 100

    @pytest.mark.parametrize(
        "value",
        [
            "ftp://example.com/a.mp4",
            "https://example.com/a b.mp4",
            "data:image/png;base64,AAAA",
            "just words",
            "",
            5,
            None,
            True,
        ],
    )
    def test_a_value_that_is_not_an_http_url_is_not_output(self, value: object) -> None:
        assert read_reply({"video": {"url": value}}).links == ()

    def test_a_url_is_found_down_to_the_twelfth_level_and_not_below(self) -> None:
        assert len(read_reply(nested(12, OUTPUT)).links) == 1
        assert read_reply(nested(13, OUTPUT)).links == ()

    def test_a_level_of_a_list_counts_as_deep_as_a_level_of_an_object(self) -> None:
        assert len(read_reply(nested_lists(12, OUTPUT)).links) == 1
        assert read_reply(nested_lists(13, OUTPUT)).links == ()

    @pytest.mark.parametrize("host", ["queue.fal.run", "QUEUE.FAL.RUN", "Queue.Fal.Run:443"])
    def test_a_url_of_the_queue_is_not_output_however_its_host_is_written(self, host: str) -> None:
        assert read_reply({"link": f"https://{host}/fal-ai/x/requests/1"}).links == ()

    def test_a_long_path_is_cut_and_an_empty_key_still_gets_a_path(self) -> None:
        long_key = "k" * 300
        reply = read_reply({long_key: OUTPUT, "": OUTPUT + "2"})

        assert [len(link.path) for link in reply.links] == [120, 1]
        assert reply.links[1].path == "?"

    def test_the_urls_of_an_error_are_documentation_and_not_output(self) -> None:
        body = {
            "detail": [
                {
                    "loc": ["body"],
                    "msg": "m",
                    "type": "missing",
                    "url": "https://docs.fal.ai/errors#missing",
                }
            ]
        }

        assert read_reply(body).links == ()

    def test_an_answer_that_names_an_error_lists_no_output_even_next_to_one(self) -> None:
        body = {"error": "boom", "video": {"url": OUTPUT}}

        assert read_reply(body).links == ()


class TestErrors:
    def test_an_error_text_is_an_error(self) -> None:
        assert read_reply({"error": "the model fell over"}).error == "error: the model fell over"

    def test_an_error_type_is_an_error_and_both_are_told(self) -> None:
        reply = read_reply({"error": "Request timed out", "error_type": "request_timeout"})

        assert reply.error == "error: Request timed out error_type: request_timeout"

    def test_a_flat_error_of_fal_with_a_detail_text_keeps_the_text(self) -> None:
        reply = read_reply({"detail": "Request timed out", "error_type": "request_timeout"})

        assert reply.error == "error_type: request_timeout detail: Request timed out"

    def test_an_error_text_and_a_typed_list_are_both_told(self) -> None:
        body = {
            "error": "boom",
            "detail": [{"loc": [], "msg": "Field required", "type": "missing"}],
        }

        assert read_reply(body).error == "error: boom missing: Field required"

    def test_a_status_of_failure_with_a_text_tells_the_text_and_not_the_status(self) -> None:
        assert read_reply({"status": "failed", "error": "boom"}).error == "error: boom"

    def test_an_error_nested_beyond_what_json_can_write_is_still_an_error(self) -> None:
        reply = read_reply({"error": very_deep(50_000)})

        assert reply.readable
        assert reply.error == "error:"

    def test_an_error_that_is_an_object_is_written_out(self) -> None:
        reply = read_reply({"error": {"code": 7, "message": "bad"}})

        assert reply.error == 'error: {"code":7,"message":"bad"}'

    @pytest.mark.parametrize("empty", [None, "", False, [], {}])
    def test_an_empty_error_field_is_no_error(self, empty: object) -> None:
        assert (
            read_reply({"error": empty, "error_type": empty, "video": {"url": OUTPUT}}).error
            is None
        )

    def test_a_completed_status_with_an_error_in_the_body_is_an_error_all_the_same(self) -> None:
        reply = read_reply({"status": "COMPLETED", "error": "boom", "error_type": "x_error"})

        assert reply.completed
        assert reply.error == "error: boom error_type: x_error"

    def test_the_error_list_of_fal_is_told_as_one_line_per_error(self) -> None:
        body = {
            "detail": [
                {
                    "loc": ["body", "prompt"],
                    "msg": "The content could not be processed",
                    "type": "content_policy_violation",
                    "url": "https://docs.fal.ai/errors#content_policy_violation",
                    "input": PROMPT,
                },
                {"loc": [], "msg": "Field required", "type": "missing"},
            ]
        }

        reply = read_reply(body)

        assert reply.error == (
            "content_policy_violation at body.prompt: The content could not be processed "
            "missing: Field required"
        )

    def test_the_input_that_fal_echoes_in_an_error_never_reaches_the_reply(self) -> None:
        body = {"detail": [{"loc": ["body"], "msg": "m", "type": "missing", "input": PROMPT}]}

        reply = read_reply(body)

        assert PROMPT not in (reply.error or "")
        assert PROMPT not in reply.text

    def test_a_bare_list_of_errors_is_an_error_too(self) -> None:
        body = [{"loc": ["body"], "msg": "Image too small", "type": "image_too_small"}]

        reply = read_reply(json.dumps(body))

        assert reply.error == "image_too_small at body: Image too small"

    def test_only_the_first_few_errors_of_a_long_list_are_told(self) -> None:
        items = [{"loc": [n], "msg": f"m{n}", "type": "missing"} for n in range(9)]

        reply = read_reply({"detail": items})

        assert (reply.error or "").count("missing at") == 5

    @pytest.mark.parametrize(
        "detail",
        [
            "Not found",
            [],
            [{"loc": ["body"], "type": "missing"}],
            [{"loc": ["body"], "msg": "no type here"}],
            [{"loc": ["body"], "msg": "m", "type": "missing"}, "stray"],
            {"msg": "m", "type": "missing"},
        ],
    )
    def test_a_detail_that_is_not_fals_list_of_typed_errors_is_no_error_on_its_own(
        self, detail: object
    ) -> None:
        assert read_reply({"detail": detail}).error is None

    def test_a_list_of_results_that_only_look_a_little_like_errors_is_no_error(self) -> None:
        results = [{"type": "text", "text": "hello"}, {"type": "image", "url": OUTPUT}]

        assert read_reply(results).error is None

    @pytest.mark.parametrize("status", ["failed", "FAILED", "error", "Error"])
    def test_a_status_of_failure_is_an_error_even_without_a_text(self, status: str) -> None:
        assert read_reply({"status": status}).error == f"status: {status.lower()}"

    @pytest.mark.parametrize("status", ["completed", "in_queue", "in_progress", "cancelled"])
    def test_the_usual_statuses_are_no_error(self, status: str) -> None:
        assert read_reply({"status": status}).error is None

    def test_an_error_key_inside_the_output_is_no_error_of_the_job(self) -> None:
        body = {"result": {"error": "the text of the model said error"}, "video": {"url": OUTPUT}}

        reply = read_reply(body)

        assert reply.error is None
        assert reply.links == (OutputLink("video.url", OUTPUT),)

    def test_a_very_long_error_is_cut(self) -> None:
        reply = read_reply({"error": "x " * 5000})

        assert len(reply.error or "") == 2000


class TestStoredText:
    @pytest.mark.parametrize("echo", ["recipe", "input", "payload"])
    def test_the_echo_of_the_request_is_cut_out_at_any_depth(self, echo: str) -> None:
        body = {"job": {echo: {"prompt": PROMPT}, "ok": 1}, echo: {"prompt": PROMPT}, "seed": 7}

        text = read_reply(body).text

        assert PROMPT not in text
        assert json.loads(text) == {"job": {"ok": 1}, "seed": 7}

    def test_the_text_is_compact_json_of_what_remains(self) -> None:
        assert read_reply({"a": 1, "b": [1, 2]}).text == '{"a":1,"b":[1,2]}'

    def test_an_answer_that_is_not_json_keeps_its_own_text(self) -> None:
        assert read_reply(
            [{"type": "text", "text": "line one"}, {"type": "text", "text": "two"}]
        ).text == ("line one\ntwo")

    def test_text_that_is_ascii_stays_ascii_so_that_a_ledger_row_stays_small(self) -> None:
        text = read_reply({"caption": "caf\N{LATIN SMALL LETTER E WITH ACUTE}"}).text

        assert text.isascii()
        assert json.loads(text) == {"caption": "caf\N{LATIN SMALL LETTER E WITH ACUTE}"}
