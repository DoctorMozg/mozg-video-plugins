"""`falkit budget` shows the caps against what is charged and held, as text and as a document."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_budget_docs import FOOT, HEAD, KEY, SET_AT, SIGNED, TODAY, call, verified
from fal_ledger_cli_docs import document_of, run
from fal_ledger_docs import ENDPOINT, NOON, PutRows, budget_row, entry_of, event, state_of
from fal_plan_docs import Call
from falkit.budget_cli import BudgetCommand
from falkit.command import EXIT_OK
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_money import made_in
from falkit.settle_cli import SettleCommand

EVERY_CALL = "the caps and the guard count every call of this home, wherever it was made"


@pytest.fixture
def command(ledger: Ledger) -> BudgetCommand:
    return BudgetCommand(lambda: ledger)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "film"
    (folder / "drama").mkdir(parents=True)
    return folder


def made(
    cwd: str | Path | None, tool_use_id: str, amount: float = 1.0, days_ago: int = 0
) -> list[Event]:
    """A verified call whose session recorded this working folder, or none."""
    first, *later = verified(amount, days_ago, tool_use_id)
    if cwd is None:
        return [first, *later]
    return [event(first.kind, first.t, **{**first.fields, "cwd": str(cwd)}), *later]


class TestShowingTheBudget:
    def test_without_a_budget_it_says_so_and_what_has_been_spent(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(*verified(3.2), *call("toolu_2", "pending"))

        result = run(command, "show")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.splitlines() == [
            "no budget is set; set one with `falkit budget set --total USD`",
            "total: no cap; charged $3.20, held $2.00",
            f"today {TODAY}: no cap; charged $3.20, held $2.00",
            FOOT,
            "guard: every billable call is denied: no budget is set",
        ]

    def test_with_a_budget_the_caps_and_the_money_against_them(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(50.0, daily_usd=10.0),
            *verified(3.2, tool_use_id="toolu_1"),
            *call("toolu_2", "pending"),
            *verified(1.0, days_ago=1, tool_use_id="toolu_3"),
        )

        result = run(command, "show")

        assert result.out.splitlines() == [
            f"{HEAD}total $50.00, daily $10.00, asks first from $5.00, counting every call",
            "total: cap $50.00, left $43.80; charged $4.20, held $2.00",
            f"today {TODAY}: cap $10.00, left $4.80; charged $3.20, held $2.00",
            FOOT,
            "guard: billable calls go on; up to $4.80 can still be reserved, "
            "and a call of $5.00 or more, or over half of what is left, asks first",
        ]

    def test_a_budget_without_a_daily_cap_says_no_cap_for_today(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *verified(3.0))

        result = run(command, "show")

        assert result.out.splitlines()[2] == f"today {TODAY}: no cap; charged $3.00, held $0.00"

    def test_the_budget_row_that_came_last_is_the_one_shown(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(20.0, t=NOON - 7200), budget_row(30.0, t=NOON - 3600))

        assert "total $30.00" in run(command, "show").out


class TestChargedAndHeld:
    @pytest.mark.parametrize(
        ("state", "charged", "held"),
        [
            ("reserved", "$0.00", "$2.00"),
            ("pending", "$0.00", "$2.00"),
            ("completed", "$0.00", "$2.00"),
            ("fetched", "$0.00", "$2.00"),
            ("verified", "$1.00", "$0.00"),
            ("cancelled", "$0.00", "$2.00"),
            ("orphaned", "$0.00", "$2.00"),
            ("released", "$0.00", "$0.00"),
            ("failed", "$0.00", "$0.00"),
            ("refused", "$0.00", "$2.00"),
        ],
    )
    def test_each_state_is_counted_the_way_the_charge_rules_say(
        self, command: BudgetCommand, put_rows: PutRows, state: str, charged: str, held: str
    ) -> None:
        put_rows(budget_row(50.0), *call("toolu_1", state))

        assert run(command, "show").out.splitlines()[1].endswith(f"charged {charged}, held {held}")

    def test_a_figure_set_by_hand_is_charged_not_held(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *call("toolu_1", "pending"))
        run(SettleCommand(lambda: ledger), "toolu_1", "--usd", "0.7")

        assert run(command, "show").out.splitlines()[1].endswith("charged $0.70, held $0.00")


class TestTheJsonDocument:
    def test_it_holds_the_caps_the_money_and_the_guard(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(50.0, daily_usd=10.0),
            *verified(3.2, tool_use_id="toolu_1"),
            *call("toolu_2", "pending"),
            *verified(1.0, days_ago=1, tool_use_id="toolu_3"),
        )

        result = run(command, "show", "--json")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert document_of(result) == {
            "budget": {
                "total_usd": 50.0,
                "daily_usd": 10.0,
                "confirm_above_usd": 5.0,
                "since": None,
                "set_at": SET_AT,
            },
            "total": {"cap_usd": 50.0, "charged_usd": 4.2, "held_usd": 2.0, "left_usd": 43.8},
            "today": {
                "day": TODAY,
                "cap_usd": 10.0,
                "charged_usd": 3.2,
                "held_usd": 2.0,
                "left_usd": 4.8,
            },
            "guard": {"open": True, "remaining_usd": 4.8, "confirm_above_usd": 5.0},
            "ledger": {"damaged_lines": [], "cut_off_row": None},
        }

    def test_without_a_budget_the_budget_and_the_caps_are_null(
        self, command: BudgetCommand
    ) -> None:
        document = document_of(run(command, "show", "--json"))

        assert document["budget"] is None
        assert document["total"] == {
            "cap_usd": None,
            "charged_usd": 0.0,
            "held_usd": 0.0,
            "left_usd": None,
        }
        assert document["guard"] == {"open": False, "blockers": ["no budget is set"]}

    @pytest.mark.parametrize(("spent", "left"), [(9.99, 0.01), (0.7, 9.3), (3.3, 6.7)])
    def test_the_left_is_free_of_floating_point_dust(
        self, command: BudgetCommand, put_rows: PutRows, spent: float, left: float
    ) -> None:
        put_rows(budget_row(10.0), *verified(spent))

        total = document_of(run(command, "show", "--json"))["total"]

        assert isinstance(total, dict)
        assert total["left_usd"] == left

    def test_a_negative_left_is_kept_so_a_reader_can_see_how_far_over(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(10.0), *verified(12.5))

        total = document_of(run(command, "show", "--json"))["total"]

        assert isinstance(total, dict)
        assert total["left_usd"] == -2.5

    def test_the_text_is_indented_and_ends_with_a_newline(self, command: BudgetCommand) -> None:
        out = run(command, "show", "--json").out

        assert out.startswith('{\n  "budget"')
        assert out.endswith("}\n")


class TestNothingFromTheCallsIsShown:
    def test_a_signed_address_in_the_ledger_and_a_key_in_the_environment_are_not_printed(
        self, command: BudgetCommand, put_rows: PutRows, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", KEY)
        signed = Call("c1", ENDPOINT, {"prompt": "c1"}, "fetched", url=SIGNED, file_url=SIGNED)
        put_rows(budget_row(50.0), *signed.rows())

        text = run(command, "show")
        document = run(command, "show", "--json")
        setting = run(command, "set", "--total", "60")

        everything = text.out + text.err + document.out + document.err + setting.out + setting.err
        assert "SECRETSIG" not in everything
        assert KEY not in everything


class TestOneProject:
    def test_the_money_is_split_by_where_each_call_was_made(
        self, command: BudgetCommand, put_rows: PutRows, project: Path, tmp_path: Path
    ) -> None:
        put_rows(
            budget_row(50.0),
            *made(project, "toolu_1", 3.0),
            *made(project / "drama", "toolu_2", 2.0, days_ago=1),
            *made(f"{project}-other", "toolu_3", 4.0),
            *made(tmp_path, "toolu_4", 5.0),
            *made(None, "toolu_5", 6.0),
        )

        lines = run(command, "show", "--project", str(project)).out.splitlines()

        assert lines[1:3] == [
            "total: cap $50.00, left $30.00; charged $20.00, held $0.00",
            f"today {TODAY}: no cap; charged $18.00, held $0.00",
        ]
        assert lines[3:6] == [
            f"project {project}: charged $5.00, held $0.00 in 2 call(s); "
            "today: charged $3.00, held $0.00",
            "elsewhere: charged $15.00, held $0.00 in 3 call(s), 1 of them with no folder recorded",
            EVERY_CALL,
        ]
        assert lines[6] == FOOT

    def test_without_the_option_no_split_is_shown(
        self, command: BudgetCommand, put_rows: PutRows, project: Path
    ) -> None:
        put_rows(budget_row(50.0), *made(project, "toolu_1"))

        text = run(command, "show").out
        document = document_of(run(command, "show", "--json"))

        assert "project " not in text
        assert EVERY_CALL not in text
        assert "project" not in document

    def test_left_out_the_folder_is_the_working_one(
        self,
        command: BudgetCommand,
        put_rows: PutRows,
        project: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        put_rows(budget_row(50.0), *made(project / "drama", "toolu_1", 3.0))
        monkeypatch.chdir(project)

        lines = run(command, "show", "--project").out.splitlines()

        assert lines[3].startswith(f"project {project}: charged $3.00, held $0.00 in 1 call(s)")

    def test_a_link_to_the_project_counts_its_calls(
        self, command: BudgetCommand, put_rows: PutRows, project: Path, tmp_path: Path
    ) -> None:
        link = tmp_path / "link"
        link.symlink_to(project)
        put_rows(budget_row(50.0), *made(project, "toolu_1", 3.0), *made(link, "toolu_2", 2.0))

        lines = run(command, "show", "--project", str(link)).out.splitlines()

        assert "charged $5.00, held $0.00 in 2 call(s)" in lines[3]

    def test_a_call_before_the_budget_window_counts_nowhere(
        self, command: BudgetCommand, put_rows: PutRows, project: Path
    ) -> None:
        put_rows(
            budget_row(50.0, since=TODAY),
            *made(project, "toolu_1", 3.0),
            *made(project, "toolu_2", 7.0, days_ago=2),
            *made(None, "toolu_3", 9.0, days_ago=2),
        )

        lines = run(command, "show", "--project", str(project)).out.splitlines()

        assert lines[3].startswith(f"project {project}: charged $3.00, held $0.00 in 1 call(s)")
        assert lines[4] == "elsewhere: charged $0.00, held $0.00 in 0 call(s)"

    def test_a_held_call_is_held_in_its_project(
        self, command: BudgetCommand, put_rows: PutRows, project: Path
    ) -> None:
        first, *later = call("toolu_1", "pending")
        put_rows(
            budget_row(50.0),
            event(first.kind, first.t, **{**first.fields, "cwd": str(project)}),
            *later,
        )

        line = run(command, "show", "--project", str(project)).out.splitlines()[3]

        assert line == (
            f"project {project}: charged $0.00, held $2.00 in 1 call(s); "
            "today: charged $0.00, held $2.00"
        )

    def test_the_document_holds_the_split(
        self, command: BudgetCommand, put_rows: PutRows, project: Path, tmp_path: Path
    ) -> None:
        put_rows(
            budget_row(50.0),
            *made(project, "toolu_1", 3.0),
            *made(project, "toolu_2", 2.0, days_ago=1),
            *made(tmp_path, "toolu_3", 4.0),
            *made(None, "toolu_4", 1.5),
        )

        document = document_of(run(command, "show", "--project", str(project), "--json"))

        assert document["project"] == {
            "folder": str(project),
            "calls": 2,
            "charged_usd": 5.0,
            "held_usd": 0.0,
            "today": {"charged_usd": 3.0, "held_usd": 0.0},
            "elsewhere": {
                "calls": 2,
                "no_folder_calls": 1,
                "charged_usd": 5.5,
                "held_usd": 0.0,
            },
        }
        assert list(document) == ["budget", "total", "today", "project", "guard", "ledger"]

    def test_a_folder_that_does_not_exist_is_refused_before_the_ledger_is_read(
        self, command: BudgetCommand, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            run(command, "show", "--project", str(tmp_path / "typo"))

        assert stopped.value.code == 2
        assert "is not a folder" in capsys.readouterr().err


class TestWhereACallWasMade:
    @pytest.mark.parametrize(
        ("cwd", "inside"),
        [
            ("/work/film", True),
            ("/work/film/", True),
            ("/work/film/drama/export", True),
            ("/work/other/../film/drama", True),
            ("/work/film/../other", False),
            ("/work/film-other", False),
            ("/work", False),
            ("film", False),
            (None, False),
        ],
    )
    def test_a_call_is_inside_when_its_folder_is_the_project_or_below_it(
        self, cwd: str | None, inside: bool
    ) -> None:
        entry = entry_of(state_of(*made(cwd, "toolu_1")))

        assert made_in(Path("/work/film"))(entry) is inside

    @pytest.mark.parametrize("folder", [Path("film"), "/work/film"])
    def test_the_folder_must_be_an_absolute_path(self, folder: object) -> None:
        with pytest.raises(ValueError, match="absolute Path"):
            made_in(folder)  # type: ignore[arg-type]


class TestTheRetakeAllowance:
    WORDS = "Retake up to five shots, no more than $6, through Friday"

    def allowance(self, until: str = "2026-10-30", reason: str = WORDS) -> Event:
        return budget_row(
            50.0,
            allow_usd=6.0,
            allow_tries=5,
            allow_until=until,
            allow_reason=reason,
        )

    def test_its_terms_and_the_users_words_follow_the_caps(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(self.allowance())

        lines = run(command, "show").out.splitlines()

        assert lines[0].startswith(HEAD)
        assert lines[1] == (
            f"retake allowance stands: up to $6.00 in 5 tries until 2026-10-30, in the user's "
            f"words: {self.WORDS}; `falkit plan next --step` counts the tries"
        )

    @pytest.mark.parametrize(("until", "when"), [(TODAY, "stands"), ("2026-10-23", "ended")])
    def test_it_says_whether_it_still_stands(
        self, command: BudgetCommand, put_rows: PutRows, until: str, when: str
    ) -> None:
        put_rows(self.allowance(until))

        assert run(command, "show").out.splitlines()[1].startswith(f"retake allowance {when}: ")

    def test_words_on_several_lines_are_shown_on_one(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(self.allowance(reason="five retakes\nthrough Friday"))

        assert len(run(command, "show").out.splitlines()) == 6

    def test_the_document_carries_it_in_the_budget(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(self.allowance())

        budget = document_of(run(command, "show", "--json"))["budget"]

        assert isinstance(budget, dict)
        assert budget["allowance"] == {
            "usd": 6.0,
            "tries": 5,
            "until": "2026-10-30",
            "reason": self.WORDS,
        }

    def test_a_budget_without_one_has_no_line_and_no_key(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0))

        result = run(command, "show")
        budget = document_of(run(command, "show", "--json"))["budget"]

        assert not any(line.startswith("retake allowance") for line in result.out.splitlines())
        assert isinstance(budget, dict)
        assert "allowance" not in budget
