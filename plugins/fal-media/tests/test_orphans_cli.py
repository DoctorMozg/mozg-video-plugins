"""`falkit orphans`: the calls no hook answered are listed as text and as a document."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_ledger_cli_docs import ODD_NAMES, document_of, file_bytes, objects_at, run
from fal_ledger_docs import ENDPOINT, NOON, PutRows, budget_row, reserved
from fal_orphans_docs import LINE, SECRET, a_call, an_orphan
from fal_plan_docs import CALL_STATES, Call, demo_marker
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.config import RESERVATION_TTL_SECONDS
from falkit.ledger import Ledger
from falkit.orphans_cli import OrphansCommand

H3_CLIP = "minimax/h3-max/image-to-video"
NO_MARKER_ADVICE = (
    "  marker none: the input had neither (a call made outside a plan, or before seeds marked "
    "takes), so find the call by its endpoint, the sent time and the request id only"
)
H3_SEED = 1561522259


@pytest.fixture
def command(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


class TestListingOrphans:
    def test_an_empty_ledger_has_none(self, command: OrphansCommand) -> None:
        result = run(command)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out == "no orphans: every reservation got an answer from the hooks\n"

    def test_an_orphan_is_told_with_its_window_marker_and_worst_case(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        result = run(command)

        assert result.status == EXIT_OK
        assert result.out.splitlines()[:2] == [
            "1 orphan(s): reservations that no hook answered within 180 s; "
            "each is counted at its worst case",
            LINE,
        ]

    def test_it_ends_with_how_to_decide(self, command: OrphansCommand, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        lines = run(command).out.splitlines()

        assert lines[2] == ""
        assert lines[3].startswith("decide each one on the fal dashboard")
        assert [line.split()[1] for line in lines[4:8]] == ["orphans", "settle", "orphans", "note"]
        assert lines[-1] == (
            "an identical call is refused while an orphan is undecided; "
            "after --billed it asks first, after --release it runs"
        )

    def test_a_marked_orphan_and_a_reservation_past_the_limit_are_both_listed_in_order(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(50.0),
            *an_orphan("toolu_1", age=900),
            *a_call("toolu_2", "reserved", age=400).rows(),
        )

        lines = run(command).out.splitlines()

        assert lines[0].startswith("2 orphan(s)")
        assert [line.split("  ")[0] for line in lines[1:3]] == ["toolu_1", "toolu_2"]

    @pytest.mark.parametrize("state", [state for state in CALL_STATES if state != "orphaned"])
    def test_a_call_a_hook_answered_is_not_an_orphan(
        self, command: OrphansCommand, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call("toolu_1", state, age=0.0).rows())

        assert run(command).out.startswith("no orphans")

    @pytest.mark.parametrize(
        ("age", "listed"),
        [
            (RESERVATION_TTL_SECONDS - 0.1, False),
            (RESERVATION_TTL_SECONDS, True),
            (RESERVATION_TTL_SECONDS + 0.1, True),
        ],
    )
    def test_a_reservation_becomes_an_orphan_at_the_limit(
        self, command: OrphansCommand, put_rows: PutRows, age: float, listed: bool
    ) -> None:
        put_rows(budget_row(50.0), reserved("toolu_1", NOON - age, usd_reserved=2.0))

        assert run(command).out.startswith("1 orphan(s)") is listed

    def test_a_call_without_a_marker_says_none(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("toolu_1", "orphaned", 600, marker=None).rows())

        assert "  marker none  " in run(command).out

    def test_an_h3_max_call_without_a_seed_has_no_marker_so_the_advice_says_how_to_find_it(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        call = Call(
            "toolu_h3",
            H3_CLIP,
            {"prompt": "waves", "prompt_expansion_mode": "balanced"},
            state="orphaned",
            started=NOON - 600,
            reserved_usd=0.42,
        )
        put_rows(budget_row(50.0), *call.rows())

        lines = run(command).out.splitlines()

        assert lines[1].startswith(f"toolu_h3  {H3_CLIP}  sent ")
        assert "  marker none  " in lines[1]
        assert NO_MARKER_ADVICE in lines

    def test_the_document_has_no_marker_for_an_h3_max_call(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        call = Call("toolu_h3", H3_CLIP, {"prompt": "waves"}, state="orphaned", started=NOON - 600)
        put_rows(budget_row(50.0), *call.rows())

        orphans = objects_at(document_of(run(command, "--json")), "orphans")

        assert [(row["endpoint"], row["marker"]) for row in orphans] == [(H3_CLIP, None)]

    def test_an_h3_max_call_with_a_seed_shows_the_seed_as_its_marker(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        sent = {"prompt": "waves", "seed": H3_SEED}
        call = Call("toolu_h3", H3_CLIP, sent, state="orphaned", started=NOON - 600)
        put_rows(budget_row(50.0), *call.rows())

        lines = run(command).out.splitlines()

        assert f"  marker {H3_SEED}  " in lines[1]
        assert "as the seed where the endpoint has none" in lines[3]

    def test_a_decided_orphan_shows_the_charge_that_was_set(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())
        run(command, "--billed", "toolu_1")

        assert run(command).out.splitlines()[1].endswith("worst case $2.00  charge set at $2.00")

    def test_text_from_the_ledger_stays_on_one_line(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        call = Call("toolu_1", "fal-ai/x\ty", {"end_user_id": "a\nb\tc"}, state="orphaned")
        put_rows(budget_row(50.0), *replace(call, started=NOON - 600).rows())

        assert "  fal-ai/x y  sent " in run(command).out
        assert "  marker a b c  " in run(command).out


class TestTheJsonList:
    def test_the_document_holds_the_window_the_worst_case_and_the_ledger_state(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        result = run(command, "--json")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert document_of(result) == {
            "reservation_ttl_seconds": 180.0,
            "orphans": [
                {
                    "tool_use_id": "toolu_1",
                    "endpoint": ENDPOINT,
                    "started_at": "2026-10-24T11:50:00Z",
                    "window_ends_at": "2026-10-24T11:53:00Z",
                    "marker": demo_marker("shot", 1),
                    "worst_case_usd": 2.0,
                    "settled_usd": None,
                    "asked": False,
                }
            ],
            "released_at_session_end": [],
            "ledger": {"damaged_lines": [], "cut_off_row": None},
        }

    @pytest.mark.parametrize("name", ODD_NAMES)
    def test_a_name_from_fal_is_ascii_and_comes_back_whole(
        self, command: OrphansCommand, put_rows: PutRows, name: str
    ) -> None:
        call = Call("toolu_1", f"fal-ai/{name}", {"prompt": "x"}, "orphaned", started=NOON - 600)
        put_rows(budget_row(50.0), *call.rows())

        result = run(command, "--json")

        assert result.out.isascii()
        assert objects_at(document_of(result), "orphans")[0]["endpoint"] == f"fal-ai/{name}"

    def test_an_empty_list_is_an_empty_array(self, command: OrphansCommand) -> None:
        assert document_of(run(command, "--json"))["orphans"] == []

    def test_the_text_is_indented_and_ends_with_a_newline(self, command: OrphansCommand) -> None:
        out = run(command, "--json").out

        assert out.startswith('{\n  "reservation_ttl_seconds"')
        assert out.endswith("}\n")


class TestWhatIsKeptAndShown:
    @pytest.mark.parametrize("option", ["--billed", "--release"])
    def test_a_key_or_an_address_query_in_the_reason_is_not_stored_and_not_shown(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows, option: str
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        result = run(
            command,
            option,
            "toolu_1",
            "--reason",
            f"key {SECRET} at https://queue.fal.run/x/requests/1?token=TOPSECRET99",
        )

        shown = result.out + result.err + file_bytes(ledger).decode()
        assert result.status == EXIT_OK
        assert "abcdef0123456789" not in shown
        assert "TOPSECRET99" not in shown


class TestOnTheCommandLine:
    def test_main_lists_the_orphans(
        self, command: OrphansCommand, put_rows: PutRows, capsys: pytest.CaptureFixture[str]
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        status = main(["orphans"], commands=(command,))

        assert status == EXIT_OK
        assert LINE in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["orphans", "--release", "a", "--billed", "b"], "not allowed with argument"),
            (["orphans", "--release"], "expected one argument"),
            (["orphans", "--billed"], "expected one argument"),
            (["orphans", "--release", " ", "--reason", "x"], "the call id needs a name"),
            (["orphans", "--billed", "a", "--reason", " "], "the text needs words"),
            (["orphans", "extra"], "unrecognized arguments"),
        ],
        ids=[
            "both",
            "release without id",
            "billed without id",
            "blank id",
            "blank reason",
            "stray",
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser(
        self,
        command: OrphansCommand,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["--reason", "x"], "--reason goes with --release or --billed"),
            (["--json", "--billed", "toolu_1"], "--json is for the list of orphans"),
            (["--json", "--release", "toolu_1", "--reason", "x"], "--json is for the list"),
        ],
    )
    def test_options_that_do_not_go_together_are_a_usage_error_and_write_nothing(
        self,
        command: OrphansCommand,
        ledger: Ledger,
        put_rows: PutRows,
        argv: list[str],
        complaint: str,
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())
        before = file_bytes(ledger)

        result = run(command, *argv)

        assert result.status == EXIT_USAGE
        assert complaint in result.err
        assert file_bytes(ledger) == before
