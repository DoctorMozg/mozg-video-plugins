"""`falkit ledger show`: the calls of the ledger one to a line, with the sums, never repairing."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_ledger_cli_docs import (
    CUT_OFF,
    GARBAGE,
    ODD_NAMES,
    RecordingLock,
    document_of,
    file_bytes,
    object_at,
    objects_at,
    run,
)
from fal_ledger_docs import ENDPOINT, NOON, FakeClock, PutRaw, PutRows, budget_row, utc_day
from fal_plan_docs import Call
from falkit.cli import main
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand
from falkit.ledger_entry import ENTRY_STATES

SIGNED = "https://v3.fal.media/files/zebra/clip.mp4?X-Amz-Signature=SECRETSIG0123456789"
DAY = 86400.0

# Two days old and finished; an hour old and unanswered; a minute old and out; released today.
FINISHED = Call("c1", ENDPOINT, {"prompt": "c1"}, "verified", started=NOON - 2 * DAY)
ORPHAN = Call("c2", ENDPOINT, {"prompt": "c2"}, "orphaned", started=NOON - 3600)
OUT = Call("c3", ENDPOINT, {"prompt": "c3"}, "pending", started=NOON - 60)
DROPPED = Call("c4", ENDPOINT, {"prompt": "c4"}, "released", started=NOON - 30)

LINE_C1 = (
    f"c1  verified  {ENDPOINT}  reserved $2.00  charged $1.00  "
    "from 2026-10-22T12:00:00Z to 2026-10-22T12:00:02Z  request req-c1"
)
LINE_C2 = f"c2  orphaned  {ENDPOINT}  reserved $2.00  held $2.00  from 2026-10-24T11:00:00Z, open"
LINE_C3 = (
    f"c3  pending  {ENDPOINT}  reserved $2.00  held $2.00  "
    "from 2026-10-24T11:59:00Z, open  request req-c3"
)
LINE_C4 = (
    f"c4  released  {ENDPOINT}  reserved $2.00  charged $0.00  "
    "from 2026-10-24T11:59:30Z to 2026-10-24T11:59:31Z  reason not on the dashboard"
)
ALL_TOTALS = "4 of 4 call(s) shown: reserved $8.00, charged $1.00, held $4.00"


@pytest.fixture
def command(ledger: Ledger) -> LedgerCommand:
    return LedgerCommand(lambda: ledger)


ROWS = [budget_row(50.0), *FINISHED.rows(), *ORPHAN.rows(), *OUT.rows(), *DROPPED.rows()]
# Whatever is added to the file after these rows lands on the next line.
NEXT_LINE = len(ROWS) + 1


@pytest.fixture
def four_calls(put_rows: PutRows) -> None:
    put_rows(*ROWS)


def lines_of(command: LedgerCommand, *argv: str) -> list[str]:
    result = run(command, "show", *argv)
    assert (result.status, result.err) == (EXIT_OK, "")
    return result.out.splitlines()


@pytest.mark.usefixtures("four_calls")
class TestTheListing:
    def test_every_call_has_a_line_in_the_order_it_began_and_the_sums_close_the_list(
        self, command: LedgerCommand
    ) -> None:
        assert lines_of(command) == [LINE_C1, LINE_C2, LINE_C3, LINE_C4, ALL_TOTALS]

    def test_the_list_follows_the_file_not_the_clock(
        self, command: LedgerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*Call("c0", ENDPOINT, {"prompt": "c0"}, "pending", started=NOON - 3 * DAY).rows())

        found = lines_of(command)

        assert [line.split("  ")[0] for line in found[:-1]] == ["c1", "c2", "c3", "c4", "c0"]

    def test_a_state_keeps_only_the_calls_in_it_and_the_sums_follow(
        self, command: LedgerCommand
    ) -> None:
        assert lines_of(command, "--state", "pending") == [
            LINE_C3,
            "1 of 4 call(s) shown: reserved $2.00, charged $0.00, held $2.00",
        ]

    def test_a_day_keeps_the_calls_that_began_on_it_or_later(self, command: LedgerCommand) -> None:
        assert lines_of(command, "--since", "2026-10-24") == [
            LINE_C2,
            LINE_C3,
            LINE_C4,
            "3 of 4 call(s) shown: reserved $6.00, charged $0.00, held $4.00",
        ]

    def test_the_first_day_of_the_oldest_call_keeps_it(self, command: LedgerCommand) -> None:
        assert lines_of(command, "--since", "2026-10-22")[0] == LINE_C1

    def test_a_state_and_a_day_must_both_hold(self, command: LedgerCommand) -> None:
        assert lines_of(command, "--state", "verified", "--since", "2026-10-24") == [
            "no call matches",
            "0 of 4 call(s) shown: reserved $0.00, charged $0.00, held $0.00",
        ]

    @pytest.mark.parametrize("state", ENTRY_STATES)
    def test_every_state_of_the_ledger_can_be_asked_for(
        self, command: LedgerCommand, state: str
    ) -> None:
        result = run(command, "show", "--state", state)

        assert result.status == EXIT_OK

    def test_a_day_after_the_last_call_matches_nothing_and_that_is_no_error(
        self, command: LedgerCommand
    ) -> None:
        assert lines_of(command, "--since", "2099-01-01")[0] == "no call matches"


class TestWithNothingInTheLedger:
    def test_a_ledger_that_does_not_exist_yet_lists_nothing(
        self, command: LedgerCommand, ledger: Ledger
    ) -> None:
        assert lines_of(command) == [
            "no call matches",
            "0 of 0 call(s) shown: reserved $0.00, charged $0.00, held $0.00",
        ]
        assert not ledger.path.exists()

    def test_a_budget_alone_is_no_call(self, command: LedgerCommand, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0))

        assert lines_of(command)[0] == "no call matches"


class TestTheDocument:
    @pytest.mark.usefixtures("four_calls")
    def test_the_calls_and_the_sums_and_a_clean_bill_for_the_file(
        self, command: LedgerCommand
    ) -> None:
        result = run(command, "show", "--state", "pending", "--json")

        document = document_of(result)
        assert (result.status, result.err) == (EXIT_OK, "")
        assert [call["tool_use_id"] for call in objects_at(document, "calls")] == ["c3"]
        assert document["totals"] == {
            "shown": 1,
            "of": 4,
            "reserved_usd": 2.0,
            "charged_usd": 0.0,
            "held_usd": 2.0,
        }
        assert document["ledger"] == {"damaged_lines": [], "cut_off_row": None}

    @pytest.mark.usefixtures("four_calls")
    def test_a_call_in_the_document_has_the_figures_and_times_of_its_line(
        self, command: LedgerCommand
    ) -> None:
        document = document_of(run(command, "show", "--json"))

        assert objects_at(document, "calls")[0] == {
            "tool_use_id": "c1",
            "state": "verified",
            "endpoint": ENDPOINT,
            "usd_reserved": 2.0,
            "usd_charged": 1.0,
            "usd_counted": 1.0,
            "started_at": "2026-10-22T12:00:00Z",
            "ended_at": "2026-10-22T12:00:02Z",
            "request_id": "req-c1",
            "marker": None,
            "release_reason": None,
        }

    @pytest.mark.usefixtures("four_calls")
    def test_a_released_call_in_the_document_says_why_it_was_released(
        self, command: LedgerCommand
    ) -> None:
        document = document_of(run(command, "show", "--json", "--state", "released"))

        [released] = objects_at(document, "calls")
        assert released["release_reason"] == "not on the dashboard"

    def test_an_empty_ledger_gives_an_empty_list_in_the_document(
        self, command: LedgerCommand
    ) -> None:
        document = document_of(run(command, "show", "--json"))

        assert document["calls"] == []
        assert object_at(document, "totals")["of"] == 0


class TestTheLedgerIsOnlyRead:
    @pytest.mark.usefixtures("four_calls")
    def test_the_file_is_the_same_after_a_listing(
        self, command: LedgerCommand, ledger: Ledger
    ) -> None:
        before = file_bytes(ledger)

        run(command, "show")
        run(command, "show", "--json")

        assert file_bytes(ledger) == before

    @pytest.mark.usefixtures("four_calls")
    def test_the_lock_is_taken_for_the_read_and_given_back_before_anything_is_printed(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        lock = RecordingLock()
        command = LedgerCommand(lambda: Ledger(fal_home, clock=clock, lock=lock, day_of=utc_day))

        run(command, "show")

        assert lock.diary == ["taken", "given back"]


class TestNamesFromFal:
    @pytest.mark.parametrize("name", ODD_NAMES)
    def test_the_document_is_ascii_and_the_name_comes_back_whole(
        self, command: LedgerCommand, put_rows: PutRows, name: str
    ) -> None:
        put_rows(*Call("c1", f"fal-ai/{name}", {"prompt": "c1"}).rows())

        result = run(command, "show", "--json")

        assert result.out.isascii()
        assert objects_at(document_of(result), "calls")[0]["endpoint"] == f"fal-ai/{name}"


class TestTheDayRule:
    def test_a_day_is_cut_by_the_rule_of_the_ledger_not_by_utc(
        self, fal_home: Path, clock: FakeClock, put_rows: PutRows
    ) -> None:
        # 20:00 UTC on the 24th is already the 25th for a ledger whose days run nine hours ahead.
        evening = Call("c1", ENDPOINT, {"prompt": "c1"}, "pending", started=NOON + 8 * 3600)
        ahead = Ledger(fal_home, clock=clock, day_of=lambda t: utc_day(t + 9 * 3600))
        put_rows(budget_row(50.0), *evening.rows())

        found = lines_of(LedgerCommand(lambda: ahead), "--since", "2026-10-25")

        assert found[0].startswith("c1  pending")


@pytest.mark.usefixtures("four_calls")
class TestADamagedLedger:
    def test_the_calls_that_can_be_read_are_shown_and_the_damage_is_told(
        self, command: LedgerCommand, put_raw: PutRaw
    ) -> None:
        put_raw(GARBAGE)

        result = run(command, "show")

        assert result.status == EXIT_FAILED
        assert result.out.splitlines() == [LINE_C1, LINE_C2, LINE_C3, LINE_C4, ALL_TOTALS]
        assert result.err == (
            f"falkit: the ledger has 1 damaged line(s) (line {NEXT_LINE}), so what is shown may "
            "be incomplete. falkit never repairs the ledger: run `falkit doctor`\n"
        )

    def test_the_damage_is_in_the_document_too(
        self, command: LedgerCommand, put_raw: PutRaw
    ) -> None:
        put_raw(GARBAGE)

        document = document_of(run(command, "show", "--json"))

        damaged = objects_at(object_at(document, "ledger"), "damaged_lines")
        assert [line["line"] for line in damaged] == [NEXT_LINE]

    def test_the_file_is_not_repaired(
        self, command: LedgerCommand, ledger: Ledger, put_raw: PutRaw
    ) -> None:
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        run(command, "show")

        assert file_bytes(ledger) == before

    def test_a_cut_off_last_row_is_told_but_is_no_failure(
        self, command: LedgerCommand, put_raw: PutRaw
    ) -> None:
        put_raw(CUT_OFF)

        result = run(command, "show")

        assert result.status == EXIT_OK
        assert f"a cut-off last row (line {NEXT_LINE})" in result.err


class TestNothingSecretIsShown:
    def test_a_signed_address_or_a_url_with_a_query_in_the_ledger_is_not_printed(
        self, command: LedgerCommand, put_rows: PutRows
    ) -> None:
        signed = Call("c1", ENDPOINT, {"prompt": "c1"}, "fetched", url=SIGNED, file_url=SIGNED)
        put_rows(budget_row(50.0), *signed.rows())

        text = run(command, "show")
        document = run(command, "show", "--json")

        assert "SECRETSIG" not in text.out + text.err + document.out + document.err


class TestOnTheCommandLine:
    @pytest.mark.usefixtures("four_calls")
    def test_main_prints_the_list(
        self, command: LedgerCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        status = main(["ledger", "show"], commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.splitlines()[-1] == ALL_TOTALS

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["ledger"], "the following arguments are required: action"),
            (["ledger", "show", "--state", "lost"], "invalid choice: 'lost'"),
            (["ledger", "show", "--since", "yesterday"], "must be a day as YYYY-MM-DD"),
            (["ledger", "show", "--since", "2026-13-01"], "must be a day as YYYY-MM-DD"),
            (["ledger", "show", "--since"], "expected one argument"),
            (["ledger", "show", "extra"], "unrecognized arguments: extra"),
            (["ledger", "list"], "invalid choice: 'list'"),
        ],
        ids=[
            "no action",
            "unknown state",
            "word for a day",
            "month 13",
            "day missing",
            "stray word",
            "unknown action",
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser_and_nothing_is_read(
        self,
        command: LedgerCommand,
        ledger: Ledger,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err
        assert not ledger.path.exists()
