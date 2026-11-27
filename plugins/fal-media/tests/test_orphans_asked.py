"""`falkit orphans` for a call the person was asked about and nobody has heard from since."""

from __future__ import annotations

import pytest
from fal_hook_docs import VIDEO, input_of, video_call
from fal_ledger_cli_docs import document_of, run
from fal_ledger_docs import NOON, FakeClock, PutRows, budget_row
from fal_plan_docs import Call
from falkit.command import EXIT_OK
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.orphans_cli import OrphansCommand

ASKED_LINE = (
    "toolu_asked  toy/video  asked 2026-10-24T11:50:00Z  marker none  worst case $2.10  not decided"
)
SENT_LINE = (
    "toolu_sent  toy/video  sent 2026-10-24T11:50:00Z to 2026-10-24T11:53:00Z  "
    "marker none  worst case $2.10  not decided"
)
LAST_OF_THE_ADVICE = (
    "an identical call is refused while an orphan is undecided; "
    "after --billed it asks first, after --release it runs"
)
ASKED_HINT = (
    "a row marked asked was put to the person before it was sent; if it was declined it never "
    "ran, and --release frees it; the end of the session that asked frees it too"
)


def call_of(tool_use_id: str, age: float, *, asked: bool) -> Call:
    """The reservation of the clip of `video_call`, made `age` seconds before the test clock."""
    return Call(
        tool_use_id,
        VIDEO,
        input_of(video_call()),
        "reserved",
        NOON - age,
        reserved_usd=2.1,
        asked=asked,
    )


@pytest.fixture
def command(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


class TestListingAQuestionNobodyAnswered:
    def test_the_row_says_when_the_person_was_asked_and_not_when_it_was_sent(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *call_of("toolu_asked", 600, asked=True).rows())

        result = run(command)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.splitlines()[1] == ASKED_LINE

    def test_a_call_that_was_not_asked_about_keeps_its_window(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *call_of("toolu_sent", 600, asked=False).rows())

        assert run(command).out.splitlines()[1] == SENT_LINE

    def test_both_kinds_are_listed_together_in_the_order_of_the_ledger(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(),
            *call_of("toolu_sent", 900, asked=False).rows(),
            *call_of("toolu_asked", 600, asked=True).rows(),
        )

        lines = run(command).out.splitlines()

        assert lines[0].startswith("2 orphan(s)")
        assert [line.split("  ")[2].split()[0] for line in lines[1:3]] == ["sent", "asked"]
        assert lines[-1] == ASKED_HINT

    def test_a_question_still_within_the_wait_is_not_an_orphan_yet(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *call_of("toolu_asked", 179, asked=True).rows())

        assert run(command).out.startswith("no orphans")

    def test_the_advice_ends_with_what_a_declined_question_means_when_one_is_listed(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *call_of("toolu_asked", 600, asked=True).rows())

        lines = run(command).out.splitlines()

        assert lines[-2:] == [LAST_OF_THE_ADVICE, ASKED_HINT]

    @pytest.mark.parametrize(("asked", "mentioned"), [(True, True), (False, False)])
    def test_the_hint_is_left_out_when_no_listed_call_was_asked(
        self, command: OrphansCommand, put_rows: PutRows, asked: bool, mentioned: bool
    ) -> None:
        put_rows(budget_row(), *call_of("toolu_1", 600, asked=asked).rows())

        assert (ASKED_HINT in run(command).out) is mentioned

    def test_the_hint_is_given_once_however_many_rows_were_asked(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(),
            *call_of("toolu_1", 600, asked=True).rows(),
            *call_of("toolu_2", 500, asked=True).rows(),
        )

        assert run(command).out.count(ASKED_HINT) == 1


class TestTheJsonList:
    def test_each_row_says_whether_the_person_was_asked(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(),
            *call_of("toolu_sent", 900, asked=False).rows(),
            *call_of("toolu_asked", 600, asked=True).rows(),
        )

        orphans = document_of(run(command, "--json"))["orphans"]

        assert isinstance(orphans, list)
        assert [(row["tool_use_id"], row["asked"]) for row in orphans] == [
            ("toolu_sent", False),
            ("toolu_asked", True),
        ]


class TestAQuestionTheGuardPutAndNobodyAnswered:
    def test_it_is_listed_as_asked_once_the_wait_is_over_and_freed_by_release(
        self,
        guard: PreGuard,
        clock: FakeClock,
        command: OrphansCommand,
        put_rows: PutRows,
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))
        guard.judge(video_call())
        before = run(command).out
        clock.now += 180

        listed = run(command).out
        run(command, "--release", "toolu_1", "--reason", "declined in the dialog")

        assert before.startswith("no orphans")
        assert listed.splitlines()[1].startswith("toolu_1  toy/video  asked 2026-10-24T12:00:00Z")
        assert listed.splitlines()[-1] == ASKED_HINT
        assert run(command).out.startswith("no orphans")
