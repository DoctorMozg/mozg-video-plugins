"""What a session told after a compaction or a resume reads about its fal run."""

from __future__ import annotations

import os
import stat
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_ledger_docs import NOON, FakeClock, budget_row, event, reserved, utc_day
from falkit.config import LEDGER_NAME, LOCK_NAME
from falkit.hook_io import SessionStart
from falkit.hook_start import STATE_PATTERN, FalHome, SessionBriefer, run_states, state_line
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import FileLock

PutRows = Callable[..., None]
RUN_STATE_REFERENCE = (
    Path(__file__).resolve().parents[1] / "skills" / "fal-run" / "references" / "run-state.md"
)
TODAY = utc_day(NOON)
NO_BUDGET = "no budget is set, so the guard denies every billable call"
CLOSING = (
    "The run state holds the plan of record, the delegation and the holds; "
    "`falkit plan status PLAN` and `falkit budget show` give the rest."
)


def held(tool_use_id: str, usd: float, t: float = NOON - 60) -> Event:
    """A call reserved at its worst case and not yet charged."""
    return reserved(tool_use_id, t, usd_reserved=usd)


def write_state(project: Path, task: str, mtime: float) -> Path:
    path = project / ".mz" / "task" / task / "state.md"
    path.parent.mkdir(parents=True)
    path.write_text("schema_version: 2\n", encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


@pytest.fixture
def briefer(fal_home: Path, clock: FakeClock) -> SessionBriefer:
    return SessionBriefer(FalHome(fal_home, pinned=True), clock=clock, day_of=utc_day)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "film"
    folder.mkdir()
    return folder


def lines_of(briefer: SessionBriefer, cwd: Path | None = None) -> list[str]:
    return briefer.brief(SessionStart("compact", None if cwd is None else str(cwd))).split("\n")


def budget_of(briefer: SessionBriefer) -> str:
    return lines_of(briefer)[3]


class TestTheWholeText:
    def test_it_names_the_source_the_home_the_ledger_the_money_and_the_state(
        self, briefer: SessionBriefer, fal_home: Path, put_rows: PutRows, project: Path
    ) -> None:
        put_rows(budget_row(40.0, daily_usd=10.0), held("toolu_1", 2.5))
        state = write_state(project, "2026_10_24_fal_run_harbour", NOON)

        assert lines_of(briefer, project) == [
            "fal-media at session start (compact), read just now:",
            f"data home: {fal_home} (set by FAL_MEDIA_HOME)",
            f"ledger: {fal_home / LEDGER_NAME}",
            f"budget left: $37.50 of $40.00 in total, $7.50 of $10.00 on {TODAY} "
            "(held worst cases count as spent)",
            f"run state: {state}",
            CLOSING,
        ]

    def test_a_long_or_odd_source_is_folded_and_cut(self, briefer: SessionBriefer) -> None:
        text = briefer.brief(SessionStart("re\nsume " + "x" * 40))

        assert text.startswith("fal-media at session start (re sume xxxxxxxxx...), read")

    def test_a_start_without_a_source_names_none(self, briefer: SessionBriefer) -> None:
        assert briefer.brief(SessionStart()).startswith("fal-media at session start, read just")

    def test_reading_adds_no_row_to_the_ledger(
        self, briefer: SessionBriefer, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), held("toolu_1", 1.0))
        before = ledger.path.read_bytes()

        briefer.brief(SessionStart("resume"))

        assert ledger.path.read_bytes() == before

    def test_only_a_start_is_briefed(self, briefer: SessionBriefer) -> None:
        with pytest.raises(ValueError, match="must be a SessionStart"):
            briefer.brief("compact")  # type: ignore[arg-type]


class TestTheHome:
    def test_a_home_the_variable_did_not_name_is_called_the_default(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        briefer = SessionBriefer(FalHome(fal_home, pinned=False), clock=clock, day_of=utc_day)

        assert lines_of(briefer)[1] == f"data home: {fal_home} (the default, FAL_MEDIA_HOME unset)"

    @pytest.mark.parametrize(
        ("env", "pinned"),
        [({"FAL_MEDIA_HOME": "/a"}, True), ({"FAL_MEDIA_HOME": " "}, False), ({}, False)],
        ids=["set", "blank", "unset"],
    )
    def test_the_home_knows_whether_the_variable_named_it(
        self, env: dict[str, str], pinned: bool
    ) -> None:
        assert FalHome.of(Path("/data"), env) == FalHome(Path("/data"), pinned)

    @pytest.mark.parametrize("path", [Path("data"), "/data"], ids=["relative", "text"])
    def test_a_home_must_be_an_absolute_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="absolute Path"):
            FalHome.of(path, {})  # type: ignore[arg-type]

    def test_a_briefer_needs_a_home(self, fal_home: Path) -> None:
        with pytest.raises(ValueError, match="must be a FalHome"):
            SessionBriefer(fal_home)  # type: ignore[arg-type]


class TestTheMoney:
    def test_no_ledger_is_named_and_no_folder_is_made(
        self, briefer: SessionBriefer, fal_home: Path
    ) -> None:
        assert lines_of(briefer)[2] == f"ledger: none yet at {fal_home / LEDGER_NAME}; {NO_BUDGET}"
        assert not fal_home.exists()

    def test_a_ledger_without_a_budget_says_the_guard_denies(
        self, briefer: SessionBriefer, put_rows: PutRows
    ) -> None:
        put_rows(held("toolu_1", 1.0))

        assert budget_of(briefer) == f"budget: {NO_BUDGET}"

    def test_held_and_charged_calls_both_count_as_spent(
        self, briefer: SessionBriefer, put_rows: PutRows
    ) -> None:
        charged = event("settled", NOON - 30, tool_use_id="toolu_2", usd=1.25, reason="dashboard")
        put_rows(budget_row(10.0), held("toolu_1", 2.0), held("toolu_2", 3.0), charged)

        assert budget_of(briefer).startswith("budget left: $6.75 of $10.00 in total, no cap on")

    def test_a_call_of_an_earlier_day_counts_in_the_total_and_not_today(
        self, briefer: SessionBriefer, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(20.0, daily_usd=5.0, t=NOON - 3 * 86400), held("t0", 4.0, NOON - 86400))

        assert budget_of(briefer).startswith(
            f"budget left: $16.00 of $20.00 in total, $5.00 of $5.00 on {TODAY}"
        )

    def test_spending_past_a_cap_says_by_how_much(
        self, briefer: SessionBriefer, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.0, daily_usd=3.0), held("toolu_1", 4.0))

        assert budget_of(briefer).startswith(
            "budget left: none, $1.00 over the $3.00 cap in total, none, $1.00 over the $3.00 cap"
        )

    def test_spending_exactly_the_cap_leaves_nothing(
        self, briefer: SessionBriefer, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(4.0), held("toolu_1", 4.0))

        assert budget_of(briefer).startswith("budget left: $0.00 of $4.00 in total")

    def test_a_damaged_row_is_named_with_the_way_to_find_it(
        self,
        briefer: SessionBriefer,
        put_rows: PutRows,
        put_raw: Callable[[bytes], None],
    ) -> None:
        put_rows(budget_row())
        put_raw(b"not a row\n")

        assert lines_of(briefer)[4] == (
            "the ledger has a damaged or cut-off row; `falkit doctor` names it"
        )

    def test_a_cut_off_last_row_is_named_too(
        self, briefer: SessionBriefer, put_rows: PutRows, put_raw: Callable[[bytes], None]
    ) -> None:
        put_rows(budget_row())
        put_raw(b'{"kind": "res')

        assert "cut-off row" in lines_of(briefer)[4]

    def test_a_sound_ledger_adds_no_such_line(
        self, briefer: SessionBriefer, put_rows: PutRows, project: Path
    ) -> None:
        put_rows(budget_row())

        assert lines_of(briefer, project)[4].startswith("run state:")

    def test_a_ledger_held_by_another_hook_is_not_waited_for(
        self, fal_home: Path, clock: FakeClock, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        briefer = SessionBriefer(
            FalHome(fal_home, pinned=True), clock=clock, day_of=utc_day, lock_seconds=0.0
        )

        with FileLock(fal_home / LOCK_NAME).hold():
            began = time.monotonic()
            lines = lines_of(briefer)
            waited = time.monotonic() - began

        # The briefer's own short wait, not the guard's: a session start must not hang on it.
        assert waited < 1.0
        assert lines[2:4] == [
            f"ledger: {fal_home / LEDGER_NAME}",
            "budget: not read, the ledger was busy",
        ]

    def test_a_ledger_that_cannot_be_read_is_named_with_the_fault(
        self, briefer: SessionBriefer, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        ledger.path.chmod(0)
        try:
            budget = budget_of(briefer)
        finally:
            ledger.path.chmod(stat.S_IRUSR | stat.S_IWUSR)

        assert budget.startswith(f"budget: not read, cannot read the ledger {ledger.path}")


class TestTheRunState:
    def test_the_state_written_last_is_named_with_the_count(self, project: Path) -> None:
        write_state(project, "2026_10_20_fal_run_harbour", NOON - 100)
        newest = write_state(project, "2026_10_19_fal_run_pier", NOON)
        write_state(project, "2026_10_21_fal_run_lamp", NOON - 50)

        assert state_line(str(project)) == f"run state: {newest} (the newest of 3)"

    def test_states_of_other_stages_are_not_ours(self, project: Path) -> None:
        write_state(project, "2026_10_24_drama_shots_harbour", NOON)
        write_state(project, "2026_10_24_resolve_assemble_harbour", NOON)

        assert state_line(str(project)) == f"run state: none under {project / '.mz' / 'task'}"

    def test_a_folder_in_place_of_the_file_is_skipped(self, project: Path) -> None:
        (project / ".mz" / "task" / "2026_10_24_fal_run_a" / "state.md").mkdir(parents=True)

        assert run_states(project) == []

    def test_no_task_folder_means_none(self, project: Path) -> None:
        assert state_line(str(project)) == f"run state: none under {project / '.mz' / 'task'}"

    @pytest.mark.parametrize("cwd", [None, "film", ""], ids=["missing", "relative", "empty"])
    def test_without_an_absolute_working_folder_nothing_is_looked_for(
        self, cwd: str | None
    ) -> None:
        assert state_line(cwd) == (
            "run state: not looked for, the session named no absolute working folder"
        )


class TestTheSkillNamesTheSameFile:
    """fal-run writes the state where the hook looks; a rename on one side alone loses the run."""

    def test_the_reference_names_the_pattern_the_hook_looks_for(self) -> None:
        assert f"`{STATE_PATTERN}`" in RUN_STATE_REFERENCE.read_text(encoding="utf-8")

    def test_a_folder_named_as_the_reference_says_is_found(self, project: Path) -> None:
        text = RUN_STATE_REFERENCE.read_text(encoding="utf-8")
        state = write_state(project, "2026_11_02_fal_run_harbour_v2", NOON)

        assert "`<YYYY_MM_DD>_fal_run_<film_slug>`" in text
        assert run_states(project) == [state]
