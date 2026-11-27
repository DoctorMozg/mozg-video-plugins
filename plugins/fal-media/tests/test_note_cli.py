"""`falkit note`: a request id or an output address that no hook could read is written down."""

from __future__ import annotations

import pytest
from fal_ledger_cli_docs import file_bytes, rows_of_kind, run
from fal_ledger_docs import ENDPOINT, PutRows, budget_row, event
from fal_note_docs import FILE, NEXT_FETCH, OTHER_FILE, SECRET, a_call
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_state import HAND_NOTE_TOPIC
from falkit.note_cli import NoteCommand


@pytest.fixture
def command(ledger: Ledger) -> NoteCommand:
    return NoteCommand(lambda: ledger)


class TestMarkingACallFailed:
    @pytest.mark.parametrize("state", ["pending", "orphaned"])
    def test_a_call_still_out_ends_failed_with_the_remark_as_its_reason(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state))

        result = run(command, "toolu_1", "--failed", "--text", "422 audio_duration_too_short")

        assert (result.status, result.err) == (EXIT_OK, "")
        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.state, entry.error_message) == ("failed", "422 audio_duration_too_short")
        assert "falkit settle toolu_1 --usd 0" in result.out

    def test_a_call_that_has_finished_is_refused_and_nothing_is_written(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--failed")

        assert result.status != EXIT_OK
        assert "only a call still out" in result.err
        assert file_bytes(ledger) == before

    def test_it_cannot_be_combined_with_a_request_id(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("pending"))

        result = run(command, "toolu_1", "--failed", "--request-id", "req-abc")

        assert result.status != EXIT_OK
        assert ledger.snapshot().entries["toolu_1"].state == "pending"


class TestRecordingARequestId:
    @pytest.mark.parametrize("state", ["reserved", "orphaned"])
    def test_the_call_goes_on_as_pending_and_the_row_says_how(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state))

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert (result.status, result.err) == (EXIT_OK, "")
        rows = rows_of_kind(ledger, "note")
        assert [dict(row.fields) for row in rows] == [
            {"topic": HAND_NOTE_TOPIC, "entry": "toolu_1", "request_id": "req-abc"}
        ]
        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.state, entry.request_id) == ("pending", "req-abc")

    def test_the_output_says_what_was_noted_what_changed_and_what_to_do_next(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert result.out.splitlines()[:3] == [
            f"noted for toolu_1 ({ENDPOINT}): request id req-abc",
            "toolu_1 is now pending (it was orphaned)",
            "next: check_job and get_job_result for req-abc, then falkit fetch toolu_1 --out DIR",
        ]

    def test_a_pending_call_that_has_no_request_id_yet_stays_pending(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("reserved")[:1], event("pending", tool_use_id="toolu_1"))

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert result.out.splitlines()[1] == "toolu_1 stays pending"
        assert ledger.snapshot().entries["toolu_1"].request_id == "req-abc"

    def test_the_call_can_be_named_by_a_request_id_it_already_has(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        result = run(command, "req-toolu_1", "--output", FILE)

        assert result.status == EXIT_OK
        assert ledger.snapshot().entries["toolu_1"].urls[0].url == FILE

    def test_the_request_id_is_found_again_by_the_ledger_afterwards(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))
        run(command, "toolu_1", "--request-id", "req-abc")

        found = ledger.snapshot().find("req-abc")

        assert found is not None
        assert found.tool_use_id == "toolu_1"

    def test_the_ledger_replays_without_complaint_afterwards(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))
        run(command, "toolu_1", "--request-id", "req-abc", "--output", FILE)

        assert ledger.snapshot().anomalies == []


class TestRecordingOutputAddresses:
    def test_a_finished_call_without_a_link_gets_one_and_can_be_fetched(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        result = run(command, "toolu_1", "--output", FILE)

        assert [dict(row.fields) for row in rows_of_kind(ledger, "note")] == [
            {
                "topic": HAND_NOTE_TOPIC,
                "entry": "toolu_1",
                "urls": [{"path": "dashboard[0]", "url": FILE}],
            }
        ]
        assert result.out.splitlines()[:3] == [
            f"noted for toolu_1 ({ENDPOINT}): 1 output address(es)",
            "toolu_1 stays completed",
            NEXT_FETCH,
        ]

    def test_several_addresses_are_kept_in_the_order_given_and_each_once(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        run(command, "toolu_1", "--output", FILE, "--output", OTHER_FILE, "--output", FILE)

        urls = ledger.snapshot().entries["toolu_1"].urls
        assert [(link.path, link.url) for link in urls] == [
            ("dashboard[0]", FILE),
            ("dashboard[1]", OTHER_FILE),
        ]

    @pytest.mark.parametrize("state", ["reserved", "pending", "orphaned", "released", "failed"])
    def test_an_address_makes_the_call_completed_from_a_state_with_no_result(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state))

        result = run(command, "toolu_1", "--output", FILE)

        assert result.status == EXIT_OK
        assert result.out.splitlines()[1] == f"toolu_1 is now completed (it was {state})"
        assert ledger.snapshot().entries["toolu_1"].state == "completed"

    def test_a_request_id_and_an_address_together_make_one_row_and_the_call_completed(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_1", "--request-id", "req-abc", "--output", FILE)

        assert len(rows_of_kind(ledger, "note")) == 1
        assert result.out.splitlines()[0] == (
            f"noted for toolu_1 ({ENDPOINT}): request id req-abc and 1 output address(es)"
        )
        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.state, entry.request_id) == ("completed", "req-abc")

    def test_the_query_and_the_fragment_of_an_address_are_not_stored_and_not_shown(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        result = run(command, "toolu_1", "--output", f"{FILE}?X-Signature={SECRET}#part")

        assert result.status == EXIT_OK
        shown = result.out + result.err + file_bytes(ledger).decode()
        assert "abcdef0123456789" not in shown
        assert "X-Signature" not in shown
        assert ledger.snapshot().entries["toolu_1"].urls[0].url == FILE
        assert f"stored without its query or port: {FILE}" in result.out

    def test_an_address_stored_as_given_raises_no_such_line(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        assert "stored without" not in run(command, "toolu_1", "--output", FILE).out

    def test_the_blanks_around_an_address_do_not_matter(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        run(command, "toolu_1", "--output", f"  {FILE}  ")

        assert ledger.snapshot().entries["toolu_1"].urls[0].url == FILE


class TestTheNextStep:
    def test_a_call_with_addresses_can_still_get_a_remark(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed", url=FILE))

        result = run(command, "toolu_1", "--text", "checked on the dashboard")

        assert result.status == EXIT_OK
        assert result.out.splitlines()[2] == NEXT_FETCH
        assert ledger.snapshot().entries["toolu_1"].urls[0].url == FILE

    def test_a_finished_call_with_no_address_is_sent_to_read_its_result_again(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        result = run(command, "toolu_1", "--text", "no link in the reply")

        assert result.out.splitlines()[2] == (
            "next: check_job and get_job_result for req-toolu_1, then "
            "falkit fetch toolu_1 --out DIR"
        )

    def test_a_call_that_made_no_file_is_not_sent_to_fetch_even_if_it_has_addresses(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(50.0),
            *a_call("completed", url=FILE),
            event("released", tool_use_id="toolu_1"),
        )

        result = run(command, "toolu_1", "--text", "x")

        assert result.out.splitlines()[2].startswith("next: check_job and get_job_result")

    def test_a_call_with_no_id_and_no_address_is_told_to_record_them_when_known(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_1", "--text", "still looking")

        assert result.out.splitlines()[2] == (
            "next: record the request id or the output address when they are known"
        )


class TestARemark:
    def test_a_remark_alone_is_written_and_changes_nothing_else(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_1", "--text", "saw it on the dashboard, queued")

        assert [dict(row.fields) for row in rows_of_kind(ledger, "note")] == [
            {
                "topic": HAND_NOTE_TOPIC,
                "entry": "toolu_1",
                "text": "saw it on the dashboard, queued",
            }
        ]
        assert result.out.splitlines()[:2] == [
            f"noted for toolu_1 ({ENDPOINT}): a remark",
            "toolu_1 stays orphaned",
        ]
        assert ledger.snapshot().entries["toolu_1"].state == "orphaned"

    def test_a_key_in_the_remark_is_masked_before_it_is_stored(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_1", "--text", f"key {SECRET} was on screen")

        shown = result.out + result.err + file_bytes(ledger).decode()
        assert "abcdef0123456789" not in shown
        assert rows_of_kind(ledger, "note")[0].text("text") == "key *** was on screen"


class TestOnTheCommandLine:
    def test_main_records_the_note(
        self, command: NoteCommand, put_rows: PutRows, capsys: pytest.CaptureFixture[str]
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        status = main(["note", "toolu_1", "--request-id", "req-abc"], commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("noted for toolu_1")

    def test_a_note_that_says_nothing_is_a_usage_error_and_writes_nothing(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1")

        assert result.status == EXIT_USAGE
        assert result.err == "falkit: note something: --request-id, --output, --text or --failed\n"
        assert file_bytes(ledger) == before

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["note"], "the following arguments are required"),
            (["note", " ", "--text", "x"], "the call id needs a name"),
            (["note", "a", "--request-id", ""], "is not a request id as fal makes them"),
            (["note", "a", "--request-id", "has space"], "is not a request id as fal makes them"),
            (["note", "a", "--request-id=-lead"], "is not a request id as fal makes them"),
            (["note", "a", "--request-id", "x" * 201], "is not a request id as fal makes them"),
            (["note", "a", "--text", " "], "the text needs words"),
            (["note", "a", "--output"], "expected one argument"),
            (["note", "a", "b", "--text", "x"], "unrecognized arguments"),
        ],
        ids=[
            "nothing",
            "blank call",
            "empty id",
            "space in id",
            "leading dash",
            "long id",
            "blank text",
            "output without value",
            "second call",
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser_and_writes_nothing(
        self,
        command: NoteCommand,
        ledger: Ledger,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err
        assert file_bytes(ledger) == b""
