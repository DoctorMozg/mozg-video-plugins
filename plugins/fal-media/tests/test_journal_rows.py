"""The rows of the journal: what each kind must hold, and the line that is written and read back."""

from __future__ import annotations

import json

import pytest
from fal_contract_docs import qc_values
from fal_ledger_docs import ENDPOINT, SHA
from falkit.journal_fields import DISPOSITIONS, JournalRowError
from falkit.journal_rows import SCHEMA_VERSION, Head, Row, decode_row, encode_row
from falkit.ledger_events import MAX_LINE_BYTES

# "Morning in the port" in Russian, written with escapes so that no letter looks like a Latin one.
MORNING = "\u0443\u0442\u0440\u043e \u0432 \u043f\u043e\u0440\u0442\u0443"
HEAD = Head("toolu_1", ENDPOINT)
SENT = {"tool": "submit_job", "input": {"prompt": "a quiet street"}, "input_sha256": SHA}
OUTCOME = {"result": "verified"}
VERDICT = {"by": "user", "verdict": "redo", "file_sha256": SHA}
SETTLED = {**VERDICT, "disposition": "will_fix", "codes": ["anatomy", "scale_everyday"]}


def line_of(row: Row) -> dict[str, object]:
    document = json.loads(encode_row(row))
    assert isinstance(document, dict)
    return document


class TestTheLineOfARow:
    def test_a_sent_row_names_its_version_kind_time_call_and_endpoint(self) -> None:
        document = line_of(Row("sent", 12.3456, HEAD, SENT))

        assert document == {
            "v": SCHEMA_VERSION,
            "kind": "sent",
            "t": 12.346,
            "call": "toolu_1",
            "endpoint": ENDPOINT,
            **SENT,
        }

    def test_the_line_has_no_blanks_between_its_parts(self) -> None:
        data = encode_row(Row("sent", 12.3456, HEAD, SENT))

        assert data.startswith(b'{"v":1,"kind":"sent","t":12.346,"call":"toolu_1","endpoint":"')

    def test_the_order_the_fields_were_given_in_does_not_change_the_line(self) -> None:
        first = {"result": "failed", "take": 2, "problems": ["a"]}
        second = {"problems": ["a"], "take": 2, "result": "failed"}

        assert encode_row(Row("outcome", 1.0, HEAD, first)) == encode_row(
            Row("outcome", 1.0, HEAD, second)
        )

    def test_the_head_fields_that_are_known_come_before_the_fields_of_the_kind(self) -> None:
        head = Head("toolu_1", ENDPOINT, "req-1", "/films/harbour", "plan-a", "s01")

        document = line_of(Row("outcome", 1.0, head, OUTCOME))

        assert list(document) == [
            "v",
            "kind",
            "t",
            "call",
            "request_id",
            "film",
            "plan_id",
            "step_id",
            "endpoint",
            "result",
        ]

    def test_a_head_field_that_is_not_known_is_left_out_and_not_written_as_null(self) -> None:
        document = line_of(Row("verdict", 1.0, HEAD, VERDICT))

        assert not {"request_id", "film", "plan_id", "step_id"} & set(document)

    def test_it_is_one_ascii_line_that_ends_with_a_newline(self) -> None:
        fields = {**SENT, "input": {"prompt": f"{MORNING}\n{MORNING} \u202e"}}

        data = encode_row(Row("sent", 1.0, HEAD, fields))

        assert data.endswith(b"\n")
        assert data.count(b"\n") == 1
        assert data.isascii()

    def test_a_row_that_is_written_reads_back_equal(self) -> None:
        head = Head("toolu_1", ENDPOINT, "req-1", "/films/harbour", "plan-a", "s01")
        row = Row("sent", 5.5, head, {**SENT, "input": {"prompt": MORNING, "n": [1, None]}})

        assert decode_row(encode_row(row)) == row

    @pytest.mark.parametrize(
        ("kind", "fields"),
        [("sent", SENT), ("outcome", OUTCOME), ("verdict", VERDICT), ("verdict", SETTLED)],
        ids=["sent", "outcome", "verdict", "verdict-with-qc"],
    )
    def test_every_kind_survives_the_round_trip(self, kind: str, fields: dict[str, object]) -> None:
        row = Row(kind, 7.0, HEAD, fields)

        assert decode_row(encode_row(row)) == row

    def test_a_row_too_long_to_read_back_is_refused(self) -> None:
        fields = {**SENT, "input": {"prompt": "x" * MAX_LINE_BYTES}}

        with pytest.raises(JournalRowError, match="over the limit"):
            encode_row(Row("sent", 1.0, HEAD, fields))

    def test_a_value_that_json_cannot_hold_is_refused(self) -> None:
        fields = {**SENT, "input": {"seconds": float("nan")}}

        with pytest.raises(JournalRowError, match="cannot be written as JSON"):
            encode_row(Row("sent", 1.0, HEAD, fields))

    def test_a_numpy_count_passes_the_check_but_is_refused_as_json(self) -> None:
        np = pytest.importorskip("numpy")
        row = Row("outcome", 1.0, HEAD, {**OUTCOME, "take": np.int64(2)})

        with pytest.raises(JournalRowError, match="cannot be written as JSON"):
            encode_row(row)


class TestWhatEachKindMustHold:
    @pytest.mark.parametrize(
        ("kind", "fields", "missing"),
        [
            ("sent", {"tool": "submit_job", "input": {}}, "input_sha256"),
            ("sent", {"input": {}, "input_sha256": SHA}, "tool"),
            ("outcome", {}, "result"),
            ("verdict", {"by": "user", "verdict": "pass"}, "file_sha256"),
            ("verdict", {"verdict": "pass", "file_sha256": SHA}, "by"),
        ],
    )
    def test_a_missing_field_is_named(
        self, kind: str, fields: dict[str, object], missing: str
    ) -> None:
        with pytest.raises(JournalRowError, match=f"needs .*{missing}"):
            Row(kind, 1.0, HEAD, fields)

    def test_a_field_that_no_kind_knows_is_refused(self) -> None:
        with pytest.raises(JournalRowError, match="unexpected fields: speed"):
            Row("outcome", 1.0, HEAD, {**OUTCOME, "speed": 2})

    def test_a_field_of_another_kind_is_refused(self) -> None:
        with pytest.raises(JournalRowError, match="unexpected fields: reason"):
            Row("sent", 1.0, HEAD, {**SENT, "reason": "x"})

    @pytest.mark.parametrize("kind", ["note", "reviewed", "", None])
    def test_a_kind_that_is_not_one_of_the_three_is_refused(self, kind: object) -> None:
        with pytest.raises(JournalRowError, match="kind must be one of sent, outcome, verdict"):
            Row(kind, 1.0, HEAD, {})  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("fields", "why"),
        [
            ({**SENT, "tool": "check_job"}, "tool must be one of run_model, submit_job"),
            ({**SENT, "input": "a prompt"}, "input must be an object"),
            ({**SENT, "input_sha256": "abc"}, "input_sha256 must be 64 lowercase hex digits"),
            ({**SENT, "asked": "yes"}, "asked must be true or false"),
        ],
    )
    def test_a_sent_row_with_a_wrong_value_is_refused(
        self, fields: dict[str, object], why: str
    ) -> None:
        with pytest.raises(JournalRowError, match=why):
            Row("sent", 1.0, HEAD, fields)

    @pytest.mark.parametrize(
        ("fields", "why"),
        [
            ({"result": "great"}, "result must be one of verified, unplayable, failed, filtered"),
            ({**OUTCOME, "error": "boom"}, "error must be an object"),
            ({**OUTCOME, "error": {"message": "x"}}, r"error\.kind must be a non-empty text"),
            ({**OUTCOME, "files": [3]}, r"files\[0\] must be an object"),
            ({**OUTCOME, "problems": [""]}, r"problems\[0\] must be a non-empty text"),
            ({**OUTCOME, "context": []}, "context must be an object"),
            ({**OUTCOME, "take": 0}, "take must be a whole number, 1 or more"),
            ({**OUTCOME, "take": True}, "take must be a whole number, 1 or more"),
        ],
    )
    def test_an_outcome_row_with_a_wrong_value_is_refused(
        self, fields: dict[str, object], why: str
    ) -> None:
        with pytest.raises(JournalRowError, match=why):
            Row("outcome", 1.0, HEAD, fields)

    def test_a_verdict_row_may_come_from_the_judge(self) -> None:
        row = Row("verdict", 1.0, HEAD, {**VERDICT, "by": "judge", "tags": ["scale", "support"]})

        assert row.text("by") == "judge"

    @pytest.mark.parametrize(
        ("fields", "why"),
        [
            ({**VERDICT, "by": "robot"}, "by must be one of agent, user, judge"),
            ({**VERDICT, "verdict": "maybe"}, "verdict must be one of pass, redo"),
            ({**VERDICT, "file_sha256": "abc"}, "file_sha256 must be 64 lowercase hex digits"),
            ({**VERDICT, "file": 3}, "file must be a non-empty text"),
            ({**VERDICT, "reason": " "}, "reason must be a non-empty text"),
            ({**VERDICT, "tags": "cut"}, "tags must be a list"),
            ({**VERDICT, "tags": [3]}, r"tags\[0\] must be a non-empty text"),
            (
                {**VERDICT, "disposition": "open"},
                "disposition must be one of will_fix, best_possible, creative_intent, got 'open'",
            ),
            ({**VERDICT, "disposition": None}, "disposition must be one of"),
            ({**VERDICT, "codes": "anatomy"}, "codes must be a list"),
            ({**VERDICT, "codes": ["anatomy", " "]}, r"codes\[1\] must be a non-empty text"),
        ],
    )
    def test_a_verdict_row_with_a_wrong_value_is_refused(
        self, fields: dict[str, object], why: str
    ) -> None:
        with pytest.raises(JournalRowError, match=why):
            Row("verdict", 1.0, HEAD, fields)

    def test_a_verdict_row_may_settle_findings_by_their_codes(self) -> None:
        row = Row("verdict", 1.0, HEAD, SETTLED)

        assert (row.text("disposition"), row.fields["codes"]) == (
            "will_fix",
            ["anatomy", "scale_everyday"],
        )

    def test_a_row_states_every_decided_disposition_of_the_contract_and_never_open(self) -> None:
        assert qc_values("disposition") - {"open"} == set(DISPOSITIONS)

    @pytest.mark.parametrize("seconds", [-1.0, float("inf"), "1", True, None])
    def test_a_time_that_is_not_a_number_of_seconds_is_refused(self, seconds: object) -> None:
        with pytest.raises(JournalRowError, match="t must be a number of seconds"):
            Row("outcome", seconds, HEAD, OUTCOME)  # type: ignore[arg-type]

    def test_a_field_is_read_as_text_or_as_an_object_and_otherwise_not_at_all(self) -> None:
        row = Row("sent", 1.0, HEAD, SENT)

        assert row.text("tool") == "submit_job"
        assert row.text("input") is None
        assert row.text("missing") is None
        assert row.mapping("input") == {"prompt": "a quiet street"}
        assert row.mapping("tool") is None

    def test_the_fields_of_a_row_cannot_be_changed_after_it_is_made(self) -> None:
        fields = dict(OUTCOME)
        row = Row("outcome", 1.0, HEAD, fields)
        fields["result"] = "failed"

        assert row.fields["result"] == "verified"
        with pytest.raises(TypeError):
            row.fields["result"] = "failed"  # type: ignore[index]


class TestTheHead:
    @pytest.mark.parametrize("call", ["", "  ", None, 5])
    def test_a_call_id_is_needed(self, call: object) -> None:
        with pytest.raises(JournalRowError, match="call must be a non-empty text"):
            Head(call, ENDPOINT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("endpoint", ["", None])
    def test_an_endpoint_is_needed(self, endpoint: object) -> None:
        with pytest.raises(JournalRowError, match="endpoint must be a non-empty text"):
            Head("toolu_1", endpoint)  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["request_id", "film", "plan_id", "step_id"])
    def test_a_known_field_is_text_and_never_empty(self, name: str) -> None:
        with pytest.raises(JournalRowError, match=f"{name} must be a text or absent"):
            Head("toolu_1", ENDPOINT, **{name: ""})


class TestReadingALine:
    def test_a_line_that_is_not_json_is_refused(self) -> None:
        with pytest.raises(JournalRowError, match="not valid JSON"):
            decode_row(b"this is not a row")

    def test_a_line_that_is_not_utf8_is_refused(self) -> None:
        with pytest.raises(JournalRowError, match="not valid JSON"):
            decode_row(b'{"v":1,"kind":"sent","t":1,"call":"\xff"}')

    @pytest.mark.parametrize("text", ["[]", '"row"', "3", "null"])
    def test_json_that_is_not_an_object_is_refused(self, text: str) -> None:
        with pytest.raises(JournalRowError, match="must be a JSON object"):
            decode_row(text.encode())

    def test_a_row_of_another_version_is_refused(self) -> None:
        document = line_of(Row("outcome", 1.0, HEAD, OUTCOME))
        document["v"] = SCHEMA_VERSION + 1

        with pytest.raises(JournalRowError, match=f"v must be {SCHEMA_VERSION}"):
            decode_row(json.dumps(document).encode())

    def test_a_key_that_repeats_is_refused(self) -> None:
        line = b'{"v":1,"kind":"outcome","kind":"sent","t":1,"call":"c","endpoint":"e"}'

        with pytest.raises(JournalRowError, match="appears twice"):
            decode_row(line)

    @pytest.mark.parametrize("time", ["1", None, True])
    def test_a_time_that_is_not_a_number_is_refused(self, time: object) -> None:
        document = line_of(Row("outcome", 1.0, HEAD, OUTCOME))
        document["t"] = time

        with pytest.raises(JournalRowError, match="t must be a number"):
            decode_row(json.dumps(document).encode())

    def test_a_row_that_lacks_its_call_is_refused(self) -> None:
        document = line_of(Row("outcome", 1.0, HEAD, OUTCOME))
        del document["call"]

        with pytest.raises(JournalRowError, match="call must be a non-empty text"):
            decode_row(json.dumps(document).encode())

    def test_a_field_the_kind_does_not_know_makes_the_line_damaged(self) -> None:
        document = line_of(Row("outcome", 1.0, HEAD, OUTCOME))
        document["speed"] = 2

        with pytest.raises(JournalRowError, match="unexpected fields: speed"):
            decode_row(json.dumps(document).encode())
