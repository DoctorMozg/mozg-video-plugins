"""The capture of get_pricing and get_model_schema answers: whose they are, and what is dropped.
Both answers are UNTESTED against a real fal server; the bodies here follow the evidence at hand.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_ledger_docs import FakeClock
from fal_post_docs import as_blocks, as_plain, as_string, as_structured
from fal_seen_docs import (
    CLIP,
    MUSIC,
    PRICING,
    SCHEMA,
    SECRETS,
    VOICE,
    FlakyStore,
    all_text,
    clip_body,
    music_body,
    price_row,
    pricing_body,
    schema_body,
)
from falkit.seen_capture import AnswerCapture, endpoints_named
from falkit.seen_store import Saved, SeenStore

Shape = Callable[[object], object]
SHAPES: list[Shape] = [as_blocks, as_string, as_structured, as_plain]
SHAPE_IDS = ["text blocks", "json string", "structured content", "plain object"]
SECRET_CASES = [pytest.param(text, core, id=name) for name, (text, core) in SECRETS.items()]
LOGGER = "falkit.seen_capture"
BOTH = {"endpoint_id": f"{MUSIC},{CLIP}"}
BOTH_ROWS = pricing_body(price_row(MUSIC, 0.6, "minutes"), price_row(CLIP, 0.0214, "1000 tokens"))


@pytest.fixture
def capture(seen_store: SeenStore) -> AnswerCapture:
    return AnswerCapture(seen_store)


def kept(seen_store: SeenStore, tool: str = PRICING, endpoint: str = MUSIC) -> list[Saved]:
    return list(seen_store.answers(tool, endpoint))


class TestPricingForOneEndpoint:
    @pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
    def test_the_answer_is_kept_whole_whatever_shape_it_came_in(
        self, capture: AnswerCapture, seen_store: SeenStore, shape: Shape
    ) -> None:
        made = capture.keep(PRICING, {"endpoint_id": MUSIC}, shape(music_body()))

        (found,) = kept(seen_store)
        assert (made, found.body, found.note) == (1, music_body(), "")

    @pytest.mark.parametrize(
        "named",
        [MUSIC, f"  {MUSIC} ", f"{MUSIC},", f"{MUSIC},{MUSIC}", [MUSIC], [MUSIC, 7, None]],
        ids=["plain", "blanks", "trailing comma", "twice", "list", "list with strangers"],
    )
    def test_the_endpoint_is_read_from_the_call_however_it_is_written(
        self, capture: AnswerCapture, seen_store: SeenStore, named: object
    ) -> None:
        made = capture.keep(PRICING, {"endpoint_id": named}, as_blocks(music_body()))

        assert (made, len(kept(seen_store))) == (1, 1)

    def test_the_rows_of_other_endpoints_stay_in_a_body_that_is_kept_as_it_came(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        capture.keep(PRICING, {"endpoint_id": MUSIC}, as_blocks(BOTH_ROWS))

        assert kept(seen_store)[0].body == BOTH_ROWS

    def test_an_answer_for_one_endpoint_is_not_kept_under_another(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        capture.keep(PRICING, {"endpoint_id": MUSIC}, as_blocks(music_body()))

        assert kept(seen_store, endpoint=CLIP) == []


class TestPricingForSeveralEndpoints:
    def test_the_rows_are_split_by_the_endpoint_they_name(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        made = capture.keep(PRICING, BOTH, as_blocks(BOTH_ROWS))

        (music,), (clip,) = kept(seen_store), kept(seen_store, endpoint=CLIP)
        assert made == 2
        assert music.body == {"prices": [price_row(MUSIC, 0.6, "minutes")]}
        assert clip.body == {"prices": [price_row(CLIP, 0.0214, "1000 tokens")]}

    def test_an_endpoint_ids_array_is_split_like_a_comma_list(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        made = capture.keep(PRICING, {"endpoint_ids": [MUSIC, CLIP]}, as_blocks(BOTH_ROWS))

        assert made == 2
        assert len(kept(seen_store)) == len(kept(seen_store, endpoint=CLIP)) == 1

    def test_a_split_answer_says_so_in_its_note(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        capture.keep(PRICING, BOTH, as_blocks(BOTH_ROWS))

        assert (
            kept(seen_store)[0].note
            == "the rows of an answer for 2 endpoints, split by endpoint_id"
        )

    def test_an_endpoint_without_a_row_gets_no_file(
        self, capture: AnswerCapture, seen_store: SeenStore, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            made = capture.keep(PRICING, BOTH, as_blocks(music_body()))

        assert (made, kept(seen_store, endpoint=CLIP)) == (1, [])
        assert f"holds no row for {CLIP}" in caplog.text

    def test_a_bare_list_of_rows_is_split_too(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        rows = [price_row(MUSIC, 0.6, "minutes"), price_row(CLIP, 0.0214, "1000 tokens")]

        made = capture.keep(PRICING, BOTH, as_blocks(rows))

        assert (made, kept(seen_store)[0].body) == (2, {"prices": rows[:1]})

    def test_a_row_that_is_not_an_object_is_left_out(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        row = price_row(MUSIC, 0.6, "minutes")

        made = capture.keep(PRICING, BOTH, as_blocks({"prices": [7, "x", None, row]}))

        assert (made, kept(seen_store)[0].body) == (1, {"prices": [row]})

    def test_several_rows_of_one_endpoint_stay_together(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        rows = [price_row(MUSIC, 0.6, "minutes"), price_row(MUSIC, 0.8, "minutes")]

        capture.keep(PRICING, BOTH, as_blocks({"prices": rows}))

        assert kept(seen_store)[0].body == {"prices": rows}

    @pytest.mark.parametrize(
        "answer",
        [{"result": "ok"}, {"prices": {"a": 1}}, {"prices": "none"}, 5.5, "a plain text"],
        ids=["no prices", "prices an object", "prices a text", "a number", "text"],
    )
    def test_an_answer_that_cannot_be_split_is_dropped_and_the_log_says_so(
        self,
        capture: AnswerCapture,
        seen_store: SeenStore,
        caplog: pytest.LogCaptureFixture,
        answer: object,
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            made = capture.keep(PRICING, BOTH, as_blocks(answer))

        assert made == 0
        assert (kept(seen_store), kept(seen_store, endpoint=CLIP)) == ([], [])
        assert "for 2 endpoints" in caplog.text


class TestSchemas:
    @pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
    def test_the_schema_is_kept_whole_whatever_shape_it_came_in(
        self, capture: AnswerCapture, seen_store: SeenStore, shape: Shape
    ) -> None:
        made = capture.keep(SCHEMA, {"endpoint_id": CLIP}, shape(schema_body()))

        (found,) = kept(seen_store, SCHEMA, CLIP)
        assert (made, found.body) == (1, schema_body())

    def test_a_schema_for_several_endpoints_is_dropped_since_it_cannot_be_split(
        self, capture: AnswerCapture, seen_store: SeenStore, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            made = capture.keep(SCHEMA, BOTH, as_blocks(schema_body()))

        assert (made, kept(seen_store, SCHEMA, CLIP), kept(seen_store, SCHEMA, MUSIC)) == (
            0,
            [],
            [],
        )
        assert "cannot be split" in caplog.text

    def test_a_schema_answer_is_not_split_even_when_it_holds_price_rows(
        self, capture: AnswerCapture, seen_store: SeenStore
    ) -> None:
        made = capture.keep(SCHEMA, BOTH, as_blocks(BOTH_ROWS))

        assert (made, kept(seen_store, SCHEMA, MUSIC), kept(seen_store, SCHEMA, CLIP)) == (
            0,
            [],
            [],
        )

    def test_the_two_tools_keep_apart(self, capture: AnswerCapture, seen_store: SeenStore) -> None:
        capture.keep(PRICING, {"endpoint_id": CLIP}, as_blocks(clip_body()))
        capture.keep(SCHEMA, {"endpoint_id": CLIP}, as_blocks(schema_body()))

        assert (len(kept(seen_store, PRICING, CLIP)), len(kept(seen_store, SCHEMA, CLIP))) == (1, 1)


class TestAnswersThatAreNoBody:
    @pytest.mark.parametrize(
        "response",
        ["rate limited, try later", [{"type": "text", "text": "rate limited, try later"}]],
        ids=["a text", "a text block"],
    )
    def test_text_that_holds_no_json_is_kept_as_text_with_a_note(
        self, capture: AnswerCapture, seen_store: SeenStore, response: object
    ) -> None:
        made = capture.keep(PRICING, {"endpoint_id": MUSIC}, response)

        (found,) = kept(seen_store)
        assert (made, found.readable, found.raw, found.note) == (
            1,
            False,
            "rate limited, try later",
            "the answer holds no JSON object or list",
        )

    @pytest.mark.parametrize(
        "response",
        [None, "", "  \n", [], [{"type": "text", "text": " "}], [{"type": "image"}], 7],
        ids=["none", "empty", "blank", "no blocks", "blank block", "image block", "a number"],
    )
    def test_an_answer_with_nothing_in_it_is_not_kept(
        self, capture: AnswerCapture, seen_store: SeenStore, response: object
    ) -> None:
        made = capture.keep(PRICING, {"endpoint_id": MUSIC}, response)

        assert (made, kept(seen_store)) == (0, [])

    def test_text_for_several_endpoints_is_dropped_since_it_is_nobody_s(
        self, capture: AnswerCapture, seen_store: SeenStore, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            made = capture.keep(PRICING, BOTH, "rate limited, try later")

        assert (made, kept(seen_store), kept(seen_store, endpoint=CLIP)) == (0, [], [])
        assert "is no body" in caplog.text

    @pytest.mark.parametrize(
        "body",
        [
            {"error": "boom"},
            {"error": {"code": 429}, "prices": []},
            {"retry_after_seconds": 30},
            {"retry_after_seconds": 0, "prices": []},
        ],
        ids=["an error", "an error beside prices", "a throttle", "a throttle of nothing"],
    )
    @pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
    def test_an_error_or_a_throttle_is_kept_as_text_and_not_as_a_body(
        self, capture: AnswerCapture, seen_store: SeenStore, body: dict[str, object], shape: Shape
    ) -> None:
        made = capture.keep(PRICING, {"endpoint_id": MUSIC}, shape(body))

        (found,) = kept(seen_store)
        assert (made, found.readable, found.note) == (
            1,
            False,
            "the answer is an error or a throttle, not a body",
        )
        assert json.loads(found.raw) == body

    @pytest.mark.parametrize("empty", [None, "", 0, False, [], {}])
    def test_an_error_field_with_nothing_in_it_does_not_make_the_answer_an_error(
        self, capture: AnswerCapture, seen_store: SeenStore, empty: object
    ) -> None:
        body = {"error": empty, **music_body()}

        capture.keep(PRICING, {"endpoint_id": MUSIC}, as_blocks(body))

        assert kept(seen_store)[0].body == body

    def test_a_run_of_throttles_leaves_the_last_good_body_in_place(
        self, capture: AnswerCapture, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        capture.keep(PRICING, {"endpoint_id": MUSIC}, as_blocks(music_body()))
        throttles = [{"retry_after_seconds": n} for n in range(1, 8)]
        clock.now += 60
        made = [capture.keep(PRICING, {"endpoint_id": MUSIC}, as_blocks(t)) for t in throttles]

        found = kept(seen_store)
        assert made == [1] * 7
        assert [saved.readable for saved in found].count(True) == 1


class TestEndpointsNamed:
    @pytest.mark.parametrize(
        ("tool_input", "expected"),
        [
            ({"endpoint_id": MUSIC}, [MUSIC]),
            ({"endpoint_id": f"{MUSIC},{CLIP}"}, [MUSIC, CLIP]),
            ({"endpoint_id": f" {MUSIC} , {CLIP} "}, [MUSIC, CLIP]),
            ({"endpoint_id": f"{CLIP},{MUSIC},{CLIP}"}, [CLIP, MUSIC]),
            ({"endpoint_id": [MUSIC, CLIP]}, [MUSIC, CLIP]),
            ({"endpoint_id": [MUSIC, 3, None, CLIP]}, [MUSIC, CLIP]),
            ({"endpoint_ids": [MUSIC, CLIP]}, [MUSIC, CLIP]),
            ({"endpoint_ids": [MUSIC, 3, None, CLIP]}, [MUSIC, CLIP]),
            ({"endpoint_id": MUSIC, "endpoint_ids": [CLIP, MUSIC]}, [MUSIC, CLIP]),
            ({"endpoint_ids": 7}, []),
            ({"endpoint_id": f"{MUSIC},,"}, [MUSIC]),
            ({"endpoint_id": ""}, []),
            ({"endpoint_id": 7}, []),
            ({"endpoint_id": None}, []),
            ({"endpoint_id": {"a": 1}}, []),
            ({"other": MUSIC}, []),
            ({}, []),
        ],
        ids=[
            "one",
            "two",
            "blanks",
            "repeated",
            "list",
            "list with strangers",
            "ids array",
            "ids array with strangers",
            "both fields merged",
            "ids a number",
            "empty entries",
            "empty text",
            "a number",
            "none",
            "an object",
            "another field",
            "no input",
        ],
    )
    def test_the_ids_of_the_call_in_order_and_once_each(
        self, tool_input: dict[str, object], expected: list[str]
    ) -> None:
        assert endpoints_named(tool_input) == expected

    @pytest.mark.parametrize(
        "bad", ["../etc/passwd", "a b", "a//b", "/abs", "x\ny", "https://x.y/z?k=1", "café"]
    )
    def test_a_malformed_id_is_dropped_with_a_warning_and_the_good_ones_stay(
        self, bad: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            found = endpoints_named({"endpoint_id": f"{MUSIC},{bad},{CLIP}"})

        assert found == [MUSIC, CLIP]
        assert "is not an endpoint id" in caplog.text

    def test_an_empty_entry_is_no_cause_for_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            endpoints_named({"endpoint_id": f"{MUSIC},,{CLIP}, "})

        assert caplog.text == ""

    def test_no_more_ids_than_a_call_may_name_are_taken(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        names = [f"vendor/model-{n}" for n in range(52)]

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            found = endpoints_named({"endpoint_id": ",".join(names)})

        assert found == names[:50]
        assert "52 endpoints named, only the first 50 are kept" in caplog.text

    def test_the_cap_counts_both_fields_together(self) -> None:
        names = [f"vendor/model-{n}" for n in range(52)]

        found = endpoints_named({"endpoint_id": names[0], "endpoint_ids": names[1:]})

        assert found == names[:50]

    def test_exactly_the_most_ids_are_taken_without_a_word(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        names = [f"vendor/model-{n}" for n in range(50)]

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            found = endpoints_named({"endpoint_id": ",".join(names)})

        assert (found, caplog.text) == (names, "")


class TestRefusals:
    @pytest.mark.parametrize("tool", ["run_model", "search_models", "", None, 3])
    def test_a_tool_that_is_not_kept_is_refused(self, capture: AnswerCapture, tool: object) -> None:
        with pytest.raises(ValueError, match="tool must be one of get_pricing, get_model_schema"):
            capture.keep(tool, {"endpoint_id": MUSIC}, as_blocks(music_body()))  # type: ignore[arg-type]

    @pytest.mark.parametrize("tool_input", [None, "text", ["endpoint_id"], 5])
    def test_a_tool_input_that_is_no_mapping_is_refused(
        self, capture: AnswerCapture, tool_input: object
    ) -> None:
        with pytest.raises(ValueError, match="tool_input must be a mapping"):
            capture.keep(PRICING, tool_input, as_blocks(music_body()))  # type: ignore[arg-type]

    @pytest.mark.parametrize("tool_input", [{}, {"endpoint_id": ""}, {"endpoint_id": "../x"}])
    def test_a_call_that_names_no_usable_endpoint_keeps_nothing(
        self,
        capture: AnswerCapture,
        seen_store: SeenStore,
        caplog: pytest.LogCaptureFixture,
        tool_input: dict[str, object],
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            made = capture.keep(PRICING, tool_input, as_blocks(music_body()))

        assert (made, seen_store.endpoints(PRICING)) == (0, ())
        assert "names no endpoint" in caplog.text


class TestStorageTrouble:
    def test_an_endpoint_that_cannot_be_saved_does_not_stop_the_others(
        self, fal_home: Path, clock: FakeClock, caplog: pytest.LogCaptureFixture
    ) -> None:
        flaky = FlakyStore(fal_home / "seen", clock, frozenset({MUSIC}))

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            made = AnswerCapture(flaky).keep(PRICING, BOTH, as_blocks(BOTH_ROWS))

        assert (made, kept(flaky), len(kept(flaky, endpoint=CLIP))) == (1, [], 1)
        assert f"for {MUSIC} could not be saved: cannot save the answer" in caplog.text

    def test_a_single_endpoint_that_cannot_be_saved_keeps_nothing_and_says_so(
        self, fal_home: Path, clock: FakeClock, caplog: pytest.LogCaptureFixture
    ) -> None:
        flaky = FlakyStore(fal_home / "seen", clock, frozenset({MUSIC}))

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            made = AnswerCapture(flaky).keep(
                PRICING, {"endpoint_id": MUSIC}, as_blocks(music_body())
            )

        assert made == 0
        assert "could not be saved" in caplog.text


class TestNeverASecret:
    @pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
    @pytest.mark.parametrize(("text", "core"), SECRET_CASES)
    def test_a_body_that_carries_a_credential_is_kept_only_as_masked_text(
        self,
        capture: AnswerCapture,
        seen_store: SeenStore,
        shape: Shape,
        text: str,
        core: str,
    ) -> None:
        body = pricing_body(price_row(MUSIC, 0.6, "minutes")) | {"echo": f"seen {text} there"}

        capture.keep(PRICING, {"endpoint_id": MUSIC}, shape(body))

        (found,) = kept(seen_store)
        assert (found.readable, "***" in found.raw) == (False, True)
        assert core not in all_text(seen_store.folder)

    @pytest.mark.parametrize(("text", "core"), SECRET_CASES)
    def test_a_text_answer_that_carries_a_credential_is_masked(
        self, capture: AnswerCapture, seen_store: SeenStore, text: str, core: str
    ) -> None:
        capture.keep(SCHEMA, {"endpoint_id": VOICE}, f"unauthorised: {text}")

        assert core not in all_text(seen_store.folder)

    @pytest.mark.parametrize(("text", "core"), SECRET_CASES)
    def test_a_credential_in_a_split_row_is_masked_under_its_own_endpoint(
        self, capture: AnswerCapture, seen_store: SeenStore, text: str, core: str
    ) -> None:
        rows = pricing_body(
            price_row(MUSIC, 0.6, "minutes") | {"echo": text}, price_row(CLIP, 1, "image")
        )

        capture.keep(PRICING, BOTH, as_blocks(rows))

        assert core not in all_text(seen_store.folder)
        assert [saved.readable for saved in kept(seen_store)] == [False]
        assert [saved.readable for saved in kept(seen_store, endpoint=CLIP)] == [True]
