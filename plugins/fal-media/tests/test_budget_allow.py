"""`falkit budget allow`: a retake allowance in the user's words, kept on the budget row."""

from __future__ import annotations

import pytest
from fal_budget_docs import KEY, TODAY
from fal_ledger_cli_docs import rows_of_kind, run
from fal_ledger_docs import NOON, PutRows, budget_row, event, state_of
from falkit.budget_cli import BudgetCommand
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_entry import Allowance
from falkit.ledger_events import ALLOWANCE_FIELDS, Event, InvalidEventError, build_event

WORDS = "Retake up to five shots, no more than $6, through Friday"
ALLOW = ("allow", "--usd", "6", "--tries", "5", "--until", "2026-10-30", "--reason", WORDS)
ALLOWED: dict[str, object] = {
    "allow_usd": 6.0,
    "allow_tries": 5,
    "allow_until": "2026-10-30",
    "allow_reason": WORDS,
}


def with_allowance(**fields: object) -> Event:
    """A budget row of $50.00 that carries these allowance fields, all of them by default."""
    return event("budget", NOON - 3600, total_usd=50.0, **(fields or ALLOWED))


@pytest.fixture
def command(ledger: Ledger) -> BudgetCommand:
    return BudgetCommand(lambda: ledger)


def allowed(*, until: str = "2026-10-30", tries: str = "5", usd: str = "6") -> tuple[str, ...]:
    return ("allow", "--usd", usd, "--tries", tries, "--until", until, "--reason", WORDS)


class TestTheRow:
    def test_the_allowance_rides_on_the_budget_row(self) -> None:
        row = build_event("budget", 1.0, {"total_usd": 50.0, **ALLOWED})

        assert {name: row.fields[name] for name in ALLOWANCE_FIELDS} == ALLOWED

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("allow_usd", 0),
            ("allow_usd", -1.0),
            ("allow_tries", 0),
            ("allow_tries", True),
            ("allow_tries", 1.5),
            ("allow_tries", "3"),
            ("allow_until", "2026-02-30"),
            ("allow_until", "Friday"),
            ("allow_reason", "  "),
            ("allow_reason", 5),
        ],
    )
    def test_a_field_that_is_not_what_it_says_is_refused(self, name: str, value: object) -> None:
        with pytest.raises(InvalidEventError, match=name):
            build_event("budget", 1.0, {"total_usd": 50.0, **ALLOWED, name: value})


class TestTheState:
    def test_the_latest_budget_carries_the_allowance(self) -> None:
        budget = state_of(with_allowance(**{**ALLOWED, "allow_tries": 3})).budget

        assert budget is not None
        assert budget.allowance == Allowance(6.0, 3, "2026-10-30", WORDS)

    def test_a_budget_row_without_it_has_none(self) -> None:
        state = state_of(budget_row(50.0))

        assert state.budget is not None
        assert state.budget.allowance is None
        assert state.anomalies == []

    def test_a_later_budget_replaces_it_as_a_whole(self) -> None:
        state = state_of(with_allowance(), budget_row(80.0, t=200.0))

        assert state.budget is not None
        assert state.budget.allowance is None

    @pytest.mark.parametrize("left_out", ALLOWANCE_FIELDS)
    def test_part_of_an_allowance_is_none_of_it_and_is_reported(self, left_out: str) -> None:
        part = {name: value for name, value in ALLOWED.items() if name != left_out}

        state = state_of(with_allowance(**part))

        assert state.budget is not None
        assert state.budget.allowance is None
        assert len(state.anomalies) == 1
        assert "without the rest of an allowance" in state.anomalies[0]


class TestAllowing:
    def test_it_restates_the_caps_and_adds_the_allowance(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, daily_usd=10.0, confirm_above_usd=2.0, since="2026-10-01"))

        result = run(command, *ALLOW)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert dict(rows_of_kind(ledger, "budget")[-1].fields) == {
            "total_usd": 50.0,
            "daily_usd": 10.0,
            "confirm_above_usd": 2.0,
            "since": "2026-10-01",
            **ALLOWED,
        }

    def test_it_says_what_was_allowed_in_whose_words_and_that_the_caps_stay(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=5.0))

        lines = run(command, *ALLOW).out.splitlines()

        assert lines[:3] == [
            "retake allowance set: up to $6.00 in 5 tries until 2026-10-30",
            f"in the user's words: {WORDS}",
            "the caps stay: total $50.00, no daily cap, asks first from $5.00, counting every call",
        ]
        assert lines[3].startswith("guard: ")

    def test_a_new_allowance_says_which_one_it_replaces(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(with_allowance())

        lines = run(command, *allowed(tries="2", usd="3")).out.splitlines()

        assert "replaces: up to $6.00 in 5 tries until 2026-10-30" in lines

    def test_an_allowance_may_end_today(self, command: BudgetCommand, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0))

        assert run(command, *allowed(until=TODAY)).status == EXIT_OK

    def test_keys_in_the_words_are_masked_before_they_are_kept(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0))

        run(
            command,
            "allow",
            "--usd",
            "6",
            "--tries",
            "5",
            "--until",
            "2026-10-30",
            "--reason",
            f"go on, the key is {KEY}",
        )

        reason = rows_of_kind(ledger, "budget")[-1].text("allow_reason")
        assert reason.startswith("go on, the key is ")
        assert KEY not in reason


class TestRefusals:
    def test_without_a_budget_nothing_is_written(
        self, command: BudgetCommand, ledger: Ledger
    ) -> None:
        result = run(command, *ALLOW)

        assert result.status == EXIT_REFUSED
        assert "no budget is set" in result.err
        assert rows_of_kind(ledger, "budget") == []

    def test_an_allowance_that_ended_before_today_is_refused(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0))

        result = run(command, *allowed(until="2026-10-23"))

        assert result.status == EXIT_REFUSED
        assert f"would end on 2026-10-23, before today ({TODAY})" in result.err
        assert len(rows_of_kind(ledger, "budget")) == 1

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            *(
                (allowed(tries=count), "is not a whole number of tries above 0")
                for count in ("0", "-1", "two", "1.5", "")
            ),
            *(
                (ALLOW[: ALLOW.index(name)] + ALLOW[ALLOW.index(name) + 2 :], name)
                for name in ("--usd", "--tries", "--until", "--reason")
            ),
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser_and_writes_nothing(
        self,
        command: BudgetCommand,
        ledger: Ledger,
        argv: tuple[str, ...],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(["budget", *argv], commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err
        assert rows_of_kind(ledger, "budget") == []


class TestSettingTheCapsAgain:
    def test_a_new_budget_ends_the_allowance_and_says_so(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(with_allowance())

        result = run(command, "set", "--total", "80")

        assert result.status == EXIT_OK
        assert (
            "the retake allowance (up to $6.00 in 5 tries until 2026-10-30) ends with it; "
            "`falkit budget allow` records a new one from the user's words"
        ) in result.out.splitlines()
        assert not set(ALLOWANCE_FIELDS) & set(rows_of_kind(ledger, "budget")[-1].fields)
