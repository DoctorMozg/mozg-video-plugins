"""The rows of the ledger: which kinds exist, what each must carry, and how a line is read back."""

from __future__ import annotations

import json
from collections.abc import Mapping

import pytest
from fal_ledger_docs import MINIMAL, SHA, event
from falkit import ledger_events
from falkit.config import MANIFEST_PATH as PLUGIN_MANIFEST
from falkit.ledger_events import (
    BILLABLE_TOOLS,
    ERROR_KINDS,
    EVENT_KINDS,
    MAX_LINE_BYTES,
    MAX_URLS,
    PHASES,
    REFUSAL_KINDS,
    SPECS,
    STRIKE_KINDS,
    InvalidEventError,
    build_event,
    decode_event,
    encode_event,
    writer_version,
)

KINDS = [
    "budget",
    "denied",
    "reserved",
    "pending",
    "status",
    "completed",
    "fetched",
    "verified",
    "refused",
    "failed",
    "cancelled",
    "orphaned",
    "released",
    "settled",
    "reviewed",
    "adopted",
    "breaker",
    "note",
]


def minimal_with(kind: str, field: str, value: object) -> dict[str, object]:
    """The smallest valid fields of a kind with one changed; a value of None removes the field."""
    if value is None:
        return {name: v for name, v in MINIMAL[kind].items() if name != field}
    return {**MINIMAL[kind], field: value}


class TestVocabulary:
    def test_the_ledger_knows_eighteen_kinds_of_row(self) -> None:
        assert list(EVENT_KINDS) == KINDS

    def test_every_kind_has_a_specification_and_an_example(self) -> None:
        assert sorted(SPECS) == sorted(KINDS)
        assert sorted(MINIMAL) == sorted(KINDS)

    def test_a_failure_is_seen_on_the_call_or_on_its_result(self) -> None:
        assert PHASES == ("call", "result")

    def test_only_two_tools_spend_money(self) -> None:
        assert BILLABLE_TOOLS == ("run_model", "submit_job")

    def test_the_error_kinds_cover_the_classes_of_the_design(self) -> None:
        assert set(ERROR_KINDS) == {
            "content_policy",
            "model_moderated",
            "no_media_generated",
            "validation",
            "server",
            "timeout",
            "auth",
            "lock",
            "unclassified",
        }

    def test_refusals_and_strikes_are_two_separate_sets_of_error_kinds(self) -> None:
        assert {"content_policy", "model_moderated"} == REFUSAL_KINDS
        assert {"auth", "lock", "unclassified"} == STRIKE_KINDS
        assert REFUSAL_KINDS.isdisjoint(STRIKE_KINDS)
        assert set(ERROR_KINDS) >= (REFUSAL_KINDS | STRIKE_KINDS)


class TestBuildEvent:
    @pytest.mark.parametrize("kind", KINDS)
    def test_the_minimal_row_of_every_kind_is_accepted(self, kind: str) -> None:
        row = event(kind)

        assert row.kind == kind
        assert dict(row.fields) == dict(MINIMAL[kind])

    def test_the_time_is_kept_to_the_millisecond(self) -> None:
        assert event("note", 1730000000.123456).t == 1730000000.123

    @pytest.mark.parametrize("seconds", [0, 5, 0.0004, 253_370_764_800.0])
    def test_a_whole_or_tiny_number_of_seconds_is_a_valid_time(self, seconds: float) -> None:
        assert event("note", seconds).t == round(seconds, 3)

    def test_an_amount_is_stored_as_a_float_whatever_way_it_was_written(self) -> None:
        stored = event("budget", total_usd=50).fields["total_usd"]

        assert isinstance(stored, float)

    @pytest.mark.parametrize(
        "bad",
        [-1, -0.001, float("nan"), float("inf"), True, "10", None, [1.0], 253_370_764_800.5, 1e300],
        ids=[
            "negative",
            "slightly negative",
            "nan",
            "infinity",
            "bool",
            "text",
            "null",
            "list",
            "past the year 9999 begins",
            "absurd",
        ],
    )
    def test_a_time_that_is_not_a_second_count_is_refused(self, bad: object) -> None:
        with pytest.raises(InvalidEventError, match="t must be a time in seconds, 0 or more"):
            build_event("note", bad, MINIMAL["note"])  # type: ignore[arg-type]

    @pytest.mark.parametrize("kind", ["", "Reserved", "reserve", "delete", "v"])
    def test_a_kind_outside_the_eighteen_is_refused_by_name(self, kind: str) -> None:
        with pytest.raises(InvalidEventError, match="is not a ledger event kind"):
            build_event(kind, 1.0, {})

    @pytest.mark.parametrize("name", ["v", "kind", "t"])
    def test_a_field_cannot_take_the_name_of_a_header_field(self, name: str) -> None:
        with pytest.raises(InvalidEventError, match=f"{name} cannot be used as a field name"):
            build_event("note", 1.0, {**MINIMAL["note"], name: 1})

    @pytest.mark.parametrize(
        ("kind", "missing"),
        [
            ("budget", "total_usd"),
            ("denied", "tool"),
            ("denied", "rule"),
            ("denied", "message"),
            ("reserved", "tool_use_id"),
            ("reserved", "tool"),
            ("reserved", "endpoint"),
            ("reserved", "input_sha256"),
            ("reserved", "usd_reserved"),
            ("pending", "tool_use_id"),
            ("status", "status"),
            ("fetched", "files"),
            ("refused", "phase"),
            ("refused", "error"),
            ("failed", "phase"),
            ("failed", "error"),
            ("orphaned", "reason"),
            ("released", "reason"),
            ("settled", "usd"),
            ("reviewed", "tool_use_id"),
            ("reviewed", "file_sha256"),
            ("reviewed", "verdict"),
            ("adopted", "tool_use_id"),
            ("adopted", "plan_id"),
            ("adopted", "step_id"),
            ("adopted", "input_sha256"),
            ("adopted", "reason"),
            ("breaker", "action"),
            ("note", "topic"),
        ],
    )
    def test_a_row_without_a_required_field_is_refused_naming_it(
        self, kind: str, missing: str
    ) -> None:
        fields = {name: value for name, value in MINIMAL[kind].items() if name != missing}

        with pytest.raises(InvalidEventError, match=f"a {kind} event needs {missing}$"):
            build_event(kind, 1.0, fields)

    def test_a_required_field_that_is_null_counts_as_missing(self) -> None:
        with pytest.raises(InvalidEventError, match=r"a settled event needs usd$"):
            build_event("settled", 1.0, {"tool_use_id": "toolu_1", "usd": None})

    def test_an_optional_field_that_is_null_is_dropped_not_stored(self) -> None:
        row = event("pending", request_id=None, status_url="https://queue.example/s")

        assert dict(row.fields) == {
            "tool_use_id": "toolu_1",
            "status_url": "https://queue.example/s",
        }

    def test_an_adoption_may_name_the_fix_whose_call_it_took(self) -> None:
        row = event("adopted", fix_step="plate-fix1")

        assert row.text("fix_step") == "plate-fix1"
        assert "fix_step" not in event("adopted").fields

    def test_an_adoption_may_name_the_redraw_whose_call_it_took(self) -> None:
        row = event("adopted", redraw_step="shot-redraw1")

        assert row.text("redraw_step") == "shot-redraw1"
        assert "redraw_step" not in event("adopted").fields
        assert "fix_step" not in row.fields

    def test_a_field_the_specification_does_not_know_is_kept_as_it_came(self) -> None:
        row = event("note", detail={"seen": [1, 2]})

        assert row.fields["detail"] == {"seen": [1, 2]}

    def test_the_fields_of_a_built_row_cannot_be_changed(self) -> None:
        row = event("note")

        with pytest.raises(TypeError):
            row.fields["topic"] = "other"  # type: ignore[index]


class TestFieldChecks:
    @pytest.mark.parametrize(
        ("kind", "field", "value", "message"),
        [
            ("budget", "total_usd", 0, "total_usd must be a positive number"),
            ("budget", "total_usd", -5, "total_usd must be a positive number"),
            ("budget", "total_usd", "50", "total_usd must be a positive number"),
            ("budget", "total_usd", True, "total_usd must be a positive number"),
            ("budget", "daily_usd", 0, "daily_usd must be a positive number"),
            ("budget", "confirm_above_usd", -1, "confirm_above_usd must be a number, 0 or more"),
            ("budget", "since", "2026-13-01", "since must be a day as YYYY-MM-DD"),
            ("budget", "since", "2026-1-1", "since must be a day as YYYY-MM-DD"),
            ("budget", "since", "20261001", "since must be a day as YYYY-MM-DD"),
            ("budget", "since", "2026-02-30", "since must be a day as YYYY-MM-DD"),
            ("budget", "since", 20261001, "since must be a day as YYYY-MM-DD"),
            ("reserved", "usd_reserved", -0.01, "usd_reserved must be a number, 0 or more"),
            ("reserved", "usd_reserved", float("nan"), "usd_reserved must be a number"),
            ("reserved", "tool", "get_pricing", "tool must be one of run_model, submit_job"),
            ("reserved", "tool_use_id", "  ", "tool_use_id must be a non-empty text"),
            ("reserved", "endpoint", "", "endpoint must be a non-empty text"),
            ("reserved", "input_sha256", "ABC", "input_sha256 must be 64 lowercase hex digits"),
            ("reserved", "input_sha256", SHA.upper(), "input_sha256 must be 64 lowercase hex"),
            ("reserved", "input_sha256", SHA + "0", "input_sha256 must be 64 lowercase hex"),
            ("adopted", "input_sha256", "ABC", "input_sha256 must be 64 lowercase hex digits"),
            ("adopted", "from_file_sha256", "x", "from_file_sha256 must be 64 lowercase hex"),
            ("adopted", "step_id", " ", "step_id must be a non-empty text"),
            ("adopted", "reason", "", "reason must be a non-empty text"),
            ("adopted", "fix_step", "", "fix_step must be a non-empty text"),
            ("adopted", "fix_step", 3, "fix_step must be a non-empty text"),
            ("adopted", "redraw_step", "", "redraw_step must be a non-empty text"),
            ("adopted", "redraw_step", 3, "redraw_step must be a non-empty text"),
            ("reserved", "late", "yes", "late must be true or false"),
            ("reserved", "late", 1, "late must be true or false"),
            ("reserved", "asked", "yes", "asked must be true or false"),
            ("reserved", "asked", 1, "asked must be true or false"),
            ("released", "at_session_end", "yes", "at_session_end must be true or false"),
            ("released", "at_session_end", 1, "at_session_end must be true or false"),
            ("denied", "message", 5, "message must be a text"),
            ("denied", "input_sha256", "x", "input_sha256 must be 64 lowercase hex digits"),
            ("completed", "urls", "http://x", "urls must be a list of objects"),
            ("completed", "urls", [{"path": "a"}], r"urls\[0\].url must be a non-empty text"),
            ("completed", "urls", [{"url": "u"}], r"urls\[0\].path must be a non-empty text"),
            ("completed", "urls", ["u"], r"urls\[0\] must be an object"),
            ("completed", "body", {"a": 1}, "body must be a text"),
            ("fetched", "files", {"a": 1}, "files must be a list of objects"),
            ("fetched", "files", ["a.mp4"], r"files\[0\] must be an object"),
            ("fetched", "files", ({"a": 1},), "files must be a list of objects"),
            ("verified", "files", "a.mp4", "files must be a list of objects"),
            ("failed", "phase", "poll", "phase must be one of call, result"),
            ("verified", "usd_charged", -1, "usd_charged must be a number, 0 or more"),
            ("refused", "phase", "poll", "phase must be one of call, result"),
            ("failed", "phase", None, "a failed event needs phase"),
            ("failed", "error", "boom", "error must be an object"),
            ("failed", "error", {"kind": "boom"}, r"error.kind must be one of content_policy"),
            ("failed", "error", {}, r"error.kind must be one of content_policy"),
            ("failed", "error", {"kind": "server", "x": 1}, "error has unexpected fields: x"),
            ("failed", "error", {"kind": "server", "message_redacted": 4}, "message_redacted"),
            ("failed", "error", {"kind": "server", "loc": "body"}, "error.loc must be a list"),
            (
                "failed",
                "error",
                {"kind": "server", "loc": [True]},
                r"error.loc\[0\] must be a field",
            ),
            ("failed", "error", {"kind": "server", "loc": [-1]}, r"error.loc\[0\] must be a field"),
            (
                "failed",
                "error",
                {"kind": "server", "loc": [1.5]},
                r"error.loc\[0\] must be a field",
            ),
            ("failed", "error", {"kind": "server", "loc": ["a", ""]}, r"error.loc\[1\] must be a"),
            (
                "failed",
                "error",
                {"kind": "server", "loc": ["a", None]},
                r"error.loc\[1\] must be a",
            ),
            ("refused", "error", {"kind": "content_policy", "categories": "x"}, "must be a list"),
            ("refused", "error", {"kind": "content_policy", "categories": [3]}, r"categories\[0\]"),
            ("refused", "error", {"kind": "content_policy", "categories": ["a", " "]}, r"\[1\]"),
            ("settled", "usd", -2, "usd must be a number, 0 or more"),
            ("reviewed", "file_sha256", "ABC", "file_sha256 must be 64 lowercase hex digits"),
            ("reviewed", "file_sha256", SHA.upper(), "file_sha256 must be 64 lowercase hex"),
            ("reviewed", "file_sha256", SHA + "0", "file_sha256 must be 64 lowercase hex"),
            ("reviewed", "verdict", "maybe", "verdict must be one of pass, redo"),
            ("reviewed", "verdict", "PASS", "verdict must be one of pass, redo"),
            ("reviewed", "verdict", True, "verdict must be one of pass, redo"),
            ("breaker", "action", "trip", "action must be one of reset"),
            ("note", "text", 3, "text must be a text"),
        ],
    )
    def test_a_field_of_the_wrong_kind_is_refused_with_its_name(
        self, kind: str, field: str, value: object, message: str
    ) -> None:
        fields = minimal_with(kind, field, value)

        with pytest.raises(InvalidEventError, match=message):
            build_event(kind, 1.0, fields)

    @pytest.mark.parametrize(
        ("kind", "field", "value"),
        [
            ("denied", "usd_worst_case", 0),
            ("budget", "confirm_above_usd", 0),
            ("budget", "since", "2024-02-29"),
            ("budget", "daily_usd", 0.01),
            ("reserved", "usd_reserved", 0),
            ("settled", "usd", 0),
            ("denied", "message", ""),
            ("failed", "error", {"kind": "server", "message_redacted": ""}),
            ("refused", "error", {"kind": "content_policy", "loc": [], "categories": []}),
            ("refused", "error", {"kind": "content_policy", "loc": ["body", "image_urls", 0]}),
            ("refused", "error", {"kind": "content_policy", "categories": ["sexual", "violence"]}),
            (
                "refused",
                "error",
                {"kind": "content_policy", "loc": ["тело", 3], "categories": ["я"]},
            ),
            ("completed", "urls", []),
            ("completed", "body", ""),
            ("fetched", "files", [{"path": "a.mp4", "bytes": 3}]),
        ],
    )
    def test_the_edge_of_what_is_allowed_is_accepted(
        self, kind: str, field: str, value: object
    ) -> None:
        row = build_event(kind, 1.0, {**MINIMAL[kind], field: value})

        assert row.fields[field] == value

    def test_a_list_of_urls_may_hold_the_limit_but_not_one_more(self) -> None:
        urls = [
            {"path": f"images[{n}].url", "url": f"https://cdn.example/{n}.png"}
            for n in range(MAX_URLS)
        ]

        assert len(event("completed", urls=urls).objects("urls")) == MAX_URLS
        with pytest.raises(InvalidEventError, match=f"holds {MAX_URLS + 1} urls"):
            event("completed", urls=[*urls, urls[0]])

    def test_an_error_object_may_leave_the_message_out(self) -> None:
        row = event("failed", error={"kind": "timeout"})

        assert row.maybe_object("error") == {"kind": "timeout"}

    @pytest.mark.parametrize("kind", ["failed", "refused"])
    @pytest.mark.parametrize("phase", PHASES)
    def test_both_phases_are_valid_for_both_failure_rows(self, kind: str, phase: str) -> None:
        assert event(kind, phase=phase).text("phase") == phase


# Every field whose check is "a non-empty text", required or optional.
TEXT_FIELDS = [
    ("denied", "tool"),
    ("denied", "rule"),
    ("denied", "endpoint"),
    ("denied", "tool_use_id"),
    ("reserved", "tool_use_id"),
    ("reserved", "endpoint"),
    ("reserved", "cwd"),
    ("reserved", "marker"),
    ("reserved", "session"),
    ("pending", "tool_use_id"),
    ("pending", "request_id"),
    ("pending", "status_url"),
    ("pending", "response_url"),
    ("pending", "cancel_url"),
    ("pending", "via"),
    ("status", "tool_use_id"),
    ("status", "status"),
    ("status", "request_id"),
    ("status", "via"),
    ("completed", "tool_use_id"),
    ("completed", "request_id"),
    ("completed", "via"),
    ("fetched", "tool_use_id"),
    ("verified", "tool_use_id"),
    ("refused", "tool_use_id"),
    ("refused", "via"),
    ("failed", "tool_use_id"),
    ("failed", "via"),
    ("cancelled", "tool_use_id"),
    ("cancelled", "request_id"),
    ("cancelled", "via"),
    ("orphaned", "tool_use_id"),
    ("orphaned", "reason"),
    ("released", "tool_use_id"),
    ("released", "reason"),
    ("settled", "tool_use_id"),
    ("settled", "reason"),
    ("reviewed", "tool_use_id"),
    ("reviewed", "reason"),
    ("breaker", "reason"),
    ("note", "topic"),
]


class TestTextFields:
    @pytest.mark.parametrize(("kind", "field"), TEXT_FIELDS)
    @pytest.mark.parametrize(
        "bad", ["", "   ", 5, ["a"], True], ids=["empty", "blank", "number", "list", "bool"]
    )
    def test_an_identifier_or_a_reason_must_be_a_non_empty_text(
        self, kind: str, field: str, bad: object
    ) -> None:
        with pytest.raises(InvalidEventError, match=f"{field} must be a non-empty text"):
            build_event(kind, 1.0, {**MINIMAL[kind], field: bad})

    @pytest.mark.parametrize(("kind", "field"), TEXT_FIELDS)
    def test_a_plain_text_is_stored_as_it_came(self, kind: str, field: str) -> None:
        assert build_event(kind, 1.0, {**MINIMAL[kind], field: "ok"}).fields[field] == "ok"

    @pytest.mark.parametrize(
        "kind", ["pending", "status", "completed", "refused", "failed", "cancelled"]
    )
    def test_a_row_that_a_poll_wrote_names_the_poll_in_via(self, kind: str) -> None:
        assert event(kind, via="toolu_poll").text("via") == "toolu_poll"


class TestEncodeEvent:
    def test_a_row_is_one_compact_ascii_line_ending_in_a_newline(self) -> None:
        data = encode_event(event("note", 12.5, text="seen"))

        assert data == (
            b'{"v":1,"w":"%s","kind":"note","t":12.5,"text":"seen","topic":"torn_tail"}\n'
            % writer_version().encode()
        )

    def test_the_header_comes_first_and_the_fields_follow_in_name_order(self) -> None:
        data = encode_event(event("settled", 7.0, usd=2.5, reason="invoice"))

        assert list(json.loads(data)) == ["v", "w", "kind", "t", "reason", "tool_use_id", "usd"]

    def test_the_line_stays_ascii_for_text_in_any_script(self) -> None:
        data = encode_event(event("note", text="\N{CYRILLIC SMALL LETTER ZHE}\N{SNOWMAN}"))

        assert data.isascii()
        assert b"\\u0436\\u2603" in data

    @pytest.mark.parametrize("kind", KINDS)
    def test_every_kind_survives_the_round_trip_unchanged(self, kind: str) -> None:
        row = event(kind, 1234.5)

        assert decode_event(encode_event(row)) == row

    def test_text_with_odd_characters_survives_the_round_trip(self) -> None:
        text = 'quote " backslash \\ newline \n tab \t lone \ud800 snowman \N{SNOWMAN}'
        row = event("note", text=text)

        assert decode_event(encode_event(row)).fields["text"] == text

    def test_a_newline_inside_a_value_never_splits_the_line(self) -> None:
        data = encode_event(event("note", text="first\nsecond\r\nthird"))

        assert data.count(b"\n") == 1

    def test_a_value_json_cannot_hold_is_refused_naming_the_kind(self) -> None:
        row = event("note", extra=float("nan"))

        with pytest.raises(InvalidEventError, match="the note event cannot be written as JSON"):
            encode_event(row)

    def test_a_value_of_an_unknown_type_is_refused_naming_the_kind(self) -> None:
        row = event("note", extra={1, 2})

        with pytest.raises(InvalidEventError, match="the note event cannot be written as JSON"):
            encode_event(row)

    def test_a_row_over_the_size_limit_is_refused_with_both_sizes(self) -> None:
        row = event("note", text="x" * MAX_LINE_BYTES)

        with pytest.raises(
            InvalidEventError, match=rf"is \d+ bytes, over the limit of {MAX_LINE_BYTES}"
        ):
            encode_event(row)

    def test_a_row_just_under_the_size_limit_is_written(self) -> None:
        overhead = len(encode_event(event("note", text="")))
        row = event("note", text="x" * (MAX_LINE_BYTES - overhead))

        assert len(encode_event(row)) == MAX_LINE_BYTES


class TestTheWriterVersion:
    def test_the_row_names_the_falkit_of_the_plugin_manifest(self) -> None:
        manifest = json.loads((PLUGIN_MANIFEST).read_text(encoding="utf-8"))

        data = encode_event(event("note", 1.0, text="seen"))

        assert json.loads(data)["w"] == manifest["version"]

    def test_a_row_a_newer_falkit_wrote_in_a_shape_this_one_refuses_says_to_upgrade(
        self,
    ) -> None:
        line = b'{"v":1,"w":"999.0.0","kind":"adopted","t":5,"tool_use_id":"v1"}'

        with pytest.raises(InvalidEventError) as caught:
            decode_event(line)

        assert str(caught.value).startswith(
            f"the row was written by falkit 999.0.0, newer than this falkit {writer_version()}: "
            "upgrade fal-media to read it (a adopted event needs "
        )

    @pytest.mark.parametrize("written_by", [None, "0.1.0", "not a version"])
    def test_a_broken_row_of_an_older_or_unnamed_writer_is_only_damaged(
        self, written_by: str | None
    ) -> None:
        head = {} if written_by is None else {"w": written_by}
        line = json.dumps({"v": 1, **head, "kind": "adopted", "t": 5}).encode()

        with pytest.raises(InvalidEventError) as caught:
            decode_event(line)

        assert "upgrade" not in str(caught.value)

    def test_a_good_row_of_a_newer_writer_is_read_as_usual(self) -> None:
        row = decode_event(b'{"v":1,"w":"999.0.0","kind":"note","t":5,"topic":"x"}')

        assert (row.kind, dict(row.fields)) == ("note", {"topic": "x"})


class TestDecodeEvent:
    GOOD = b'{"v":1,"kind":"note","t":5,"topic":"x"}'

    def test_a_good_line_with_or_without_its_newline_is_read(self) -> None:
        assert decode_event(self.GOOD) == decode_event(self.GOOD + b"\n")

    def test_the_header_fields_do_not_end_up_among_the_fields(self) -> None:
        row = decode_event(self.GOOD)

        assert (row.kind, row.t, dict(row.fields)) == ("note", 5.0, {"topic": "x"})

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (b"", "the line is not valid JSON"),
            (b"{", "the line is not valid JSON"),
            (b"not json", "the line is not valid JSON"),
            (b'{"v":1,"v":1,"kind":"note","t":1,"topic":"x"}', "appears twice"),
            (b'{"v":1,"kind":"note","t":NaN,"topic":"x"}', "not a finite JSON number"),
            (b"\xff\xfe", "the line is not valid JSON"),
            (b"[1,2]", "the line must hold an object"),
            (b'"text"', "the line must hold an object"),
            (b"null", "the line must hold an object"),
            (b'{"kind":"note","t":1,"topic":"x"}', "the line has the format version None, not 1"),
            (b'{"v":2,"kind":"note","t":1,"topic":"x"}', "the line has the format version 2"),
            (b'{"v":true,"kind":"note","t":1,"topic":"x"}', "the line has the format version True"),
            (b'{"v":"1","kind":"note","t":1,"topic":"x"}', "the line has the format version '1'"),
            (b'{"v":1,"t":1,"topic":"x"}', "the line has no event kind, got None"),
            (b'{"v":1,"kind":7,"t":1,"topic":"x"}', "the line has no event kind, got 7"),
            (b'{"v":1,"kind":"zap","t":1}', "'zap' is not a ledger event kind"),
            (b'{"v":1,"kind":"note","topic":"x"}', "t must be a time in seconds"),
            (b'{"v":1,"kind":"note","t":1}', "a note event needs topic"),
            (b'{"v":1,"kind":"note","t":1,"topic":5}', "topic must be a non-empty text"),
        ],
    )
    def test_a_line_that_is_not_a_valid_row_is_refused_with_the_reason(
        self, data: bytes, message: str
    ) -> None:
        with pytest.raises(InvalidEventError, match=message):
            decode_event(data)

    def test_a_refusal_for_a_huge_value_quotes_only_the_start_of_it(self) -> None:
        data = b'{"v":1,"kind":"' + b"x" * 5000 + b'","t":1}'

        with pytest.raises(InvalidEventError) as caught:
            decode_event(data)

        assert len(str(caught.value)) < 200

    def test_a_row_cut_in_the_middle_is_not_valid_json(self) -> None:
        data = encode_event(event("reserved"))

        with pytest.raises(InvalidEventError, match="the line is not valid JSON"):
            decode_event(data[: len(data) // 2])

    def test_the_error_is_a_value_error_so_callers_can_catch_the_family(self) -> None:
        assert issubclass(InvalidEventError, ValueError)


class TestEventAccessors:
    def test_text_and_number_return_the_stored_values(self) -> None:
        row = event("settled", usd=2.5)

        assert (row.text("tool_use_id"), row.number("usd")) == ("toolu_1", 2.5)

    def test_a_missing_optional_value_comes_back_as_none(self) -> None:
        row = event("pending")

        assert (row.maybe_text("request_id"), row.maybe_number("usd")) == (None, None)
        assert row.maybe_object("error") is None

    def test_a_flag_that_was_not_written_is_false(self) -> None:
        assert event("pending").flag("adopted") is False
        assert event("pending", adopted=True).flag("adopted") is True

    @pytest.mark.parametrize("flag", ["late", "asked"])
    @pytest.mark.parametrize("value", [True, False])
    def test_the_flags_of_a_reservation_survive_a_written_line(
        self, flag: str, value: bool
    ) -> None:
        row = event("reserved", **{flag: value})

        assert decode_event(encode_event(row)).flag(flag) is value

    @pytest.mark.parametrize("value", [True, False])
    def test_a_release_keeps_whether_the_end_of_a_session_made_it(self, value: bool) -> None:
        row = event("released", at_session_end=value)

        assert decode_event(encode_event(row)).flag("at_session_end") is value

    def test_a_release_by_hand_does_not_say_it_was_made_at_a_session_end(self) -> None:
        assert event("released").flag("at_session_end") is False

    def test_a_list_that_was_not_written_is_empty(self) -> None:
        assert event("pending").objects("urls") == ()

    def test_a_written_list_comes_back_as_a_tuple_of_its_objects(self) -> None:
        urls = [{"path": "video.url", "url": "https://cdn.example/a.mp4"}]

        assert event("completed", urls=urls).objects("urls") == tuple(urls)

    def test_the_module_keeps_one_place_for_its_limits(self) -> None:
        assert ledger_events.FORMAT_VERSION == 1
        assert MAX_LINE_BYTES == 256 * 1024
        assert MAX_URLS == 100


def test_specs_hand_out_mappings_that_do_not_overlap_between_required_and_optional() -> None:
    overlaps: Mapping[str, set[str]] = {
        kind: set(required) & set(optional) for kind, (required, optional) in SPECS.items()
    }

    assert {kind: names for kind, names in overlaps.items() if names} == {}
