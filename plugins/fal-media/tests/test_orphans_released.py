"""`falkit orphans` for holds that the end of a session freed, until a person settles them."""

from __future__ import annotations

import pytest
from fal_hook_docs import SESSION_ID, VIDEO, input_of, video_call
from fal_ledger_cli_docs import GARBAGE, ODD_NAMES, document_of, objects_at, run
from fal_ledger_docs import NOON, PutRaw, PutRows, budget_row, event
from fal_orphans_docs import an_orphan
from fal_plan_docs import Call, demo_marker
from falkit.cli import build_parser
from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.orphans_cli import OrphansCommand

NONE_LISTED = "no orphans: every reservation got an answer from the hooks"
HEADER = (
    "1 hold(s) freed when their session ended: the person was asked and no answer was "
    "recorded, so each counts for $0.00 now"
)
LINE = (
    "toolu_asked  toy/video  asked 2026-10-24T11:50:00Z  freed 2026-10-24T11:55:00Z  "
    "marker none  worst case $2.10"
)
RISK = [
    "risk: a call that was approved and still ran at fal when its session ended is undercounted "
    "until it is settled. Look each one up on the fal dashboard:",
    "  falkit settle ID --usd X   it ran: set the exact charge",
    "  falkit settle ID --usd 0   it did not run: takes it off this list",
]


def question(
    tool_use_id: str = "toolu_asked", age: float = 600, endpoint: str = VIDEO
) -> list[Event]:
    """The reservation of a question put to the person `age` seconds before the test clock."""
    payload = {**input_of(video_call()), "prompt": tool_use_id}
    return Call(
        tool_use_id, endpoint, payload, "reserved", NOON - age, reserved_usd=2.1, asked=True
    ).rows()


def freed(tool_use_id: str = "toolu_asked", t: float = NOON - 300, **fields: object) -> Event:
    fields.setdefault("at_session_end", True)
    return event(
        "released",
        t,
        tool_use_id=tool_use_id,
        reason=f"released at session end ({SESSION_ID})",
        **fields,
    )


@pytest.fixture
def command(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


class TestTheListing:
    def test_a_freed_hold_is_told_after_the_orphans_with_what_it_risks(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *question(), freed())

        result = run(command)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.splitlines() == [NONE_LISTED, "", HEADER, LINE, "", *RISK]

    def test_it_follows_the_orphans_when_there_are_some(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *an_orphan("toolu_sent"), *question(), freed())

        lines = run(command).out.splitlines()

        assert lines[0].startswith("1 orphan(s)")
        assert lines.index(HEADER) > lines.index("")
        assert lines[-4:] == ["", *RISK][-4:]
        assert lines[lines.index(HEADER) + 1] == LINE

    def test_the_marker_of_the_request_is_shown(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        call = Call(
            "toolu_asked",
            VIDEO,
            {"end_user_id": demo_marker("shot", 1)},
            "reserved",
            NOON - 600,
            asked=True,
        )
        put_rows(budget_row(), *call.rows(), freed())

        assert f"marker {demo_marker('shot', 1)}" in run(command).out

    def test_several_are_listed_in_the_order_of_the_ledger(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(),
            *question("toolu_b"),
            *question("toolu_a"),
            freed("toolu_a"),
            freed("toolu_b"),
        )

        lines = run(command).out.splitlines()

        assert lines[2].startswith("2 hold(s) freed")
        assert [line.split()[0] for line in lines[3:5]] == ["toolu_b", "toolu_a"]

    def test_a_hold_freed_by_hand_is_not_listed(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *question(), freed(at_session_end=False))

        assert run(command).out == f"{NONE_LISTED}\n"

    def test_a_question_that_nobody_freed_stays_among_the_orphans_only(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *question())

        lines = run(command).out.splitlines()

        assert lines[0].startswith("1 orphan(s)")
        assert not [line for line in lines if "hold(s) freed" in line or line.startswith("risk:")]

    def test_the_help_of_the_command_tells_of_the_list(
        self, command: OrphansCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser([command]).parse_args(["orphans", "--help"])

        help_text = " ".join(capsys.readouterr().out.split())
        assert "Holds that the end of a session freed are listed after them" in help_text


class TestWhatTakesAHoldOffTheList:
    def test_a_figure_from_a_person_does(
        self, command: OrphansCommand, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(
            budget_row(),
            *question(),
            freed(),
            event("settled", NOON - 100, tool_use_id="toolu_asked", usd=0),
        )

        assert run(command).out == f"{NONE_LISTED}\n"

    def test_a_release_by_hand_does(self, command: OrphansCommand, put_rows: PutRows) -> None:
        put_rows(budget_row(), *question(), freed(), freed(t=NOON - 100, at_session_end=False))

        assert run(command).out == f"{NONE_LISTED}\n"

    def test_a_result_that_arrives_does_and_the_call_is_counted_again(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(),
            *question(),
            freed(),
            event("completed", NOON - 100, tool_use_id="toolu_asked"),
        )

        assert run(command).out == f"{NONE_LISTED}\n"

    def test_a_status_from_fal_puts_it_back_among_the_orphans(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        status = event("status", NOON - 100, tool_use_id="toolu_asked", status="IN_PROGRESS")
        put_rows(budget_row(), *question(), freed(), status)

        lines = run(command).out.splitlines()

        assert lines[0].startswith("1 orphan(s)")
        assert lines[1].startswith("toolu_asked  toy/video  asked ")
        assert HEADER not in lines


class TestTheJsonList:
    def test_it_holds_the_freed_holds_beside_the_orphans(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *question(), freed())

        document = document_of(run(command, "--json"))

        assert document["orphans"] == []
        assert document["released_at_session_end"] == [
            {
                "tool_use_id": "toolu_asked",
                "endpoint": VIDEO,
                "asked_at": "2026-10-24T11:50:00Z",
                "released_at": "2026-10-24T11:55:00Z",
                "marker": None,
                "worst_case_usd": 2.1,
            }
        ]

    def test_it_is_an_empty_array_when_nothing_was_freed(self, command: OrphansCommand) -> None:
        assert document_of(run(command, "--json"))["released_at_session_end"] == []

    @pytest.mark.parametrize("name", ODD_NAMES)
    def test_a_name_from_fal_is_ascii_and_comes_back_whole(
        self, command: OrphansCommand, put_rows: PutRows, name: str
    ) -> None:
        put_rows(budget_row(), *question(endpoint=f"fal-ai/{name}"), freed())

        result = run(command, "--json")

        assert result.out.isascii()
        [row] = objects_at(document_of(result), "released_at_session_end")
        assert row["endpoint"] == f"fal-ai/{name}"

    @pytest.mark.parametrize("name", ODD_NAMES)
    def test_a_name_from_fal_cannot_break_the_text(
        self, command: OrphansCommand, put_rows: PutRows, name: str
    ) -> None:
        put_rows(budget_row(), *question(endpoint=f"fal-ai/{name}"), freed())

        lines = run(command).out.splitlines()

        assert len([line for line in lines if line.startswith("toolu_asked")]) == 1


class TestADamagedLedger:
    def test_the_freed_holds_that_can_be_read_are_listed_and_the_damage_is_told(
        self, command: OrphansCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(), *question(), freed())
        put_raw(GARBAGE)

        result = run(command)

        assert result.status == EXIT_FAILED
        assert LINE in result.out.splitlines()
        assert "damaged line(s)" in result.err
