"""The doctor's look at the ledger: the folder, the rows, the budget, the breaker, the orphans."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_ledger_docs import (
    NOON,
    PutRaw,
    PutRows,
    budget_row,
    event,
    failed_call,
    reserved,
)
from fal_seen_docs import FAL_KEY
from falkit.config import BREAKER_STRIKES, TOOLS_PATH
from falkit.doctor_finding import MAX_NAMED, Finding
from falkit.doctor_ledger import (
    HomePin,
    LedgerLook,
    breaker_finding,
    budget_finding,
    home_finding,
    ledger_finding,
    look_at,
    orphans_finding,
    pin_finding,
    project_pin,
    unaudited_finding,
    unaudited_tools,
)
from falkit.ledger_events import encode_event

UID = os.getuid()
GARBAGE = b"this is not a row\n"
CUT_OFF = b'{"v":1,"kind":"bud'
UNREAD = LedgerLook(Path("/nowhere/ledger.jsonl"), None, {}, "cannot read the ledger: gone")
# Tools that already have a row; the made-up names that the tests deny are not among them.
AUDITED = frozenset({"run_model", "submit_job"})


SHARED = ".claude/settings.json"
LOCAL = ".claude/settings.local.json"
# A value of another variable in the same settings, which the doctor must never show.
SECRET = "sk-not-for-the-report"
Settings = Callable[..., Path]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    (folder / ".claude").mkdir(parents=True)
    return folder


@pytest.fixture
def settings(project: Path) -> Settings:
    """Writes one settings file of the project: a document, or raw text as it stands."""

    def write(name: str = SHARED, document: object = None, raw: bytes | None = None) -> Path:
        path = project / name
        path.write_bytes(raw if raw is not None else json.dumps(document).encode())
        return path

    return write


def pinning(home: object, **others: str) -> dict[str, object]:
    return {"env": {"FAL_MEDIA_HOME": home, **others}, "permissions": {"allow": []}}


def unaudited(tool: str, t: float = 100.0) -> bytes:
    return encode_event(event("denied", t, tool=tool, rule="unaudited", message="blocked"))


class TestHome:
    def test_a_folder_that_does_not_exist_yet_is_a_warning_that_changes_nothing(
        self, tmp_path: Path
    ) -> None:
        home = tmp_path / "fal-media"

        found = home_finding(home, UID)

        assert (found.check, found.status) == ("home", "warn")
        assert found.detail == f"{home} does not exist yet"
        assert "falkit budget set" in found.fix
        assert not home.exists()

    @pytest.mark.parametrize("mode", [0o700, 0o500, 0o600])
    def test_a_folder_no_one_else_may_enter_is_ok(self, tmp_path: Path, mode: int) -> None:
        home = tmp_path / "private"
        home.mkdir()
        home.chmod(mode)

        found = home_finding(home, UID)

        assert (found.status, found.detail, found.fix) == ("ok", f"{home} is yours alone", "")
        home.chmod(0o700)

    @pytest.mark.parametrize("mode", [0o750, 0o705, 0o777, 0o770, 0o755, 0o701])
    def test_a_folder_open_to_group_or_others_fails_with_the_command_to_close_it(
        self, tmp_path: Path, mode: int
    ) -> None:
        home = tmp_path / "open home"
        home.mkdir()
        home.chmod(mode)

        found = home_finding(home, UID)

        assert found.status == "fail"
        assert f"is open to other users (mode {mode:04o})" in found.detail
        assert found.fix.startswith(f"close it with `chmod 700 '{home}'`")

    def test_a_folder_of_another_user_fails(self, tmp_path: Path) -> None:
        home = tmp_path / "theirs"
        home.mkdir(mode=0o700)

        found = home_finding(home, UID + 1)

        assert found.status == "fail"
        assert found.detail == f"{home} belongs to user id {UID}, not to you"
        assert "FAL_MEDIA_HOME" in found.fix

    def test_a_file_in_place_of_the_folder_fails(self, tmp_path: Path) -> None:
        home = tmp_path / "a file"
        home.write_text("x", encoding="utf-8")

        found = home_finding(home, UID)

        assert (found.status, found.detail) == ("fail", f"{home} is not a folder")

    def test_a_folder_that_cannot_be_looked_at_fails_with_the_system_reason(
        self, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x", encoding="utf-8")

        found = home_finding(blocker / "inside", UID)

        assert found.status == "fail"
        assert found.detail.startswith(f"cannot look at {blocker}/inside: ")

    def test_control_characters_of_the_path_do_not_reach_the_terminal(self, tmp_path: Path) -> None:
        found = home_finding(tmp_path / "evil\x1b[31m", UID)

        assert "\x1b" not in found.detail


class TestLedger:
    def test_a_ledger_that_does_not_exist_has_no_rows(self, fal_home: Path) -> None:
        found = ledger_finding(look_at(fal_home))

        assert (found.status, found.detail) == ("ok", f"{fal_home}/ledger.jsonl has no rows yet")

    def test_looking_creates_neither_the_folder_nor_the_lock(self, fal_home: Path) -> None:
        look_at(fal_home)

        assert not fal_home.exists()

    def test_a_clean_ledger_counts_its_rows(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(budget_row(), reserved())

        found = ledger_finding(look_at(fal_home))

        assert (found.status, found.detail) == (
            "ok",
            f"{fal_home}/ledger.jsonl has 2 rows, none damaged",
        )

    def test_a_damaged_line_fails_and_names_the_line_and_the_reason(
        self, fal_home: Path, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(GARBAGE)

        found = ledger_finding(look_at(fal_home))

        assert found.status == "fail"
        assert found.detail.startswith(
            "the ledger has 1 damaged line(s) (line 2); the first is line 2: "
        )
        assert "not valid JSON" in found.detail
        assert "falkit does not edit the ledger" in found.fix
        assert "denied until none is left" in found.fix

    def test_a_row_only_a_newer_falkit_reads_asks_for_an_upgrade_not_an_edit(
        self, fal_home: Path, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b'{"v":1,"w":"999.0.0","kind":"adopted","t":5,"tool_use_id":"v1"}\n')

        found = ledger_finding(look_at(fal_home))

        assert found.status == "fail"
        assert "falkit 999.0.0 wrote rows this one cannot read" in found.detail
        assert found.fix.startswith("upgrade fal-media to 999.0.0 or later, which reads them")
        assert "remove" not in found.fix

    def test_a_newer_row_beside_a_broken_one_keeps_the_advice_to_repair(
        self, fal_home: Path, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b'{"v":1,"w":"999.0.0","kind":"adopted","t":5}\n' + GARBAGE)

        found = ledger_finding(look_at(fal_home))

        assert "falkit 999.0.0 wrote rows this one cannot read" in found.detail
        assert "falkit does not edit the ledger" in found.fix

    def test_a_cut_off_last_row_alone_is_a_warning(
        self, fal_home: Path, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(CUT_OFF)

        found = ledger_finding(look_at(fal_home))

        assert found.status == "warn"
        assert found.detail == "the ledger has a cut-off last row (line 2)"
        assert "closes the cut-off one" in found.fix

    def test_a_damaged_line_wins_over_a_cut_off_row(
        self, fal_home: Path, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(GARBAGE + CUT_OFF)

        found = ledger_finding(look_at(fal_home))

        assert found.status == "fail"
        assert "a cut-off last row (line 3)" in found.detail

    def test_a_ledger_that_cannot_be_read_fails_with_the_reason(self, fal_home: Path) -> None:
        (fal_home / "ledger.jsonl").mkdir(parents=True)

        look = look_at(fal_home)
        found = ledger_finding(look)

        assert look.state is None
        assert found.status == "fail"
        assert found.detail.startswith(f"cannot read the ledger {fal_home}/ledger.jsonl: ")
        assert "every billable call is denied" in found.fix

    def test_a_look_that_comes_with_its_own_repair_shows_it(self) -> None:
        look = LedgerLook(Path("ledger.jsonl"), None, {}, "no folder", "set the folder")

        found = ledger_finding(look)

        assert (found.status, found.detail, found.fix) == ("fail", "no folder", "set the folder")


class TestBudget:
    def test_no_budget_fails_and_says_how_to_set_one(self, fal_home: Path) -> None:
        found = budget_finding(look_at(fal_home))

        assert found.status == "fail"
        assert found.detail == "no budget is set, so the guard denies every billable call"
        assert found.fix == "set one with `falkit budget set --total USD [--daily USD]`"

    def test_a_budget_shows_its_caps(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0, daily_usd=10.0, confirm_above_usd=2.0))

        found = budget_finding(look_at(fal_home))

        assert (found.status, found.detail) == ("ok", "total $50.00, daily $10.00, asks from $2.00")

    def test_a_budget_without_a_daily_cap_says_so(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(budget_row(20.0))

        assert "no daily cap" in budget_finding(look_at(fal_home)).detail

    def test_the_latest_budget_is_the_one_shown(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(budget_row(20.0, t=NOON - 7200), budget_row(30.0, t=NOON - 3600))

        assert budget_finding(look_at(fal_home)).detail.startswith("total $30.00")


class TestBreaker:
    def test_a_breaker_that_is_closed_shows_the_failures_so_far(
        self, fal_home: Path, put_rows: PutRows
    ) -> None:
        put_rows(*failed_call("toolu_a", 100.0), *failed_call("toolu_b", 200.0))

        found = breaker_finding(look_at(fal_home))

        assert (found.status, found.detail) == (
            "ok",
            f"closed (2 of {BREAKER_STRIKES} failures in a row)",
        )

    def test_a_breaker_that_is_open_fails_and_says_how_to_close_it(
        self, fal_home: Path, put_rows: PutRows
    ) -> None:
        put_rows(
            *failed_call("toolu_a", 100.0),
            *failed_call("toolu_b", 200.0),
            *failed_call("toolu_c", 300.0),
        )

        found = breaker_finding(look_at(fal_home))

        assert found.status == "fail"
        assert found.detail == (
            "open after 3 failures in a row that point at the sign-in or the account"
        )
        assert found.fix.startswith("check the sign-in (`/mcp`) and the account at fal")
        assert "falkit breaker reset --reason TEXT" in found.fix

    def test_a_reset_closes_it_again(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(
            *failed_call("toolu_a", 100.0),
            *failed_call("toolu_b", 200.0),
            *failed_call("toolu_c", 300.0),
            event("breaker", 400.0, action="reset"),
        )

        assert breaker_finding(look_at(fal_home)).status == "ok"


class TestOrphans:
    def test_no_orphan_is_ok(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(budget_row())

        found = orphans_finding(look_at(fal_home), NOON)

        assert (found.status, found.detail) == ("ok", "no call is waiting for a decision")

    def test_a_reservation_still_inside_its_time_is_not_an_orphan(
        self, fal_home: Path, put_rows: PutRows
    ) -> None:
        put_rows(reserved("toolu_new", NOON - 10))

        assert orphans_finding(look_at(fal_home), NOON).status == "ok"

    def test_a_reservation_past_its_time_is_an_orphan_with_the_money_it_holds(
        self, fal_home: Path, put_rows: PutRows
    ) -> None:
        put_rows(reserved("toolu_old", NOON - 600), reserved("toolu_marked", NOON - 100))
        put_rows(event("orphaned", NOON - 50, tool_use_id="toolu_marked"))

        found = orphans_finding(look_at(fal_home), NOON)

        assert found.status == "warn"
        assert found.detail == (
            "2 call(s) no hook answered (toolu_old, toolu_marked); "
            "fal may have billed them, and $3.00 stays held"
        )
        assert "falkit orphans --release ID --reason TEXT" in found.fix
        assert "falkit orphans --billed ID" in found.fix

    def test_a_released_orphan_is_no_longer_one(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(
            reserved("toolu_old", NOON - 600), event("released", NOON - 10, tool_use_id="toolu_old")
        )

        assert orphans_finding(look_at(fal_home), NOON).status == "ok"

    def test_only_the_first_few_are_named(self, fal_home: Path, put_rows: PutRows) -> None:
        count = MAX_NAMED + 3
        put_rows(*[reserved(f"toolu_{n:02d}", NOON - 600 + n) for n in range(count)])

        found = orphans_finding(look_at(fal_home), NOON)

        assert f"{count} call(s) no hook answered (toolu_00" in found.detail
        assert "toolu_05" not in found.detail
        assert "and 3 more)" in found.detail


class TestUnaudited:
    def test_no_denial_is_ok(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(event("denied", 100.0, tool="run_model", rule="no_budget"))

        found = unaudited_finding(look_at(fal_home), AUDITED)

        assert found.status == "ok"
        assert found.detail == "no tool the guard denied is still waiting for an audit"

    def test_the_tools_are_counted_and_the_most_denied_comes_first(
        self, fal_home: Path, put_raw: PutRaw
    ) -> None:
        put_raw(unaudited("beta") + unaudited("alpha") + unaudited("beta") + unaudited("gamma"))

        found = unaudited_finding(look_at(fal_home), AUDITED)

        assert found.status == "warn"
        assert found.detail == (
            "the guard denied 3 tool(s) as unaudited: "
            "beta (2 times), alpha (1 time), gamma (1 time)"
        )

    def test_the_fix_names_the_file_to_add_the_tool_to_and_what_to_do_about_money(
        self, fal_home: Path, put_raw: PutRaw
    ) -> None:
        put_raw(unaudited("beta"))

        found = unaudited_finding(look_at(fal_home), AUDITED)

        assert str(TOOLS_PATH) in found.fix
        assert "class, source, verified_on, note" in found.fix
        assert "run_model and submit_job" in found.fix

    def test_a_tool_that_has_a_row_since_the_denial_is_left_out(
        self, fal_home: Path, put_raw: PutRaw
    ) -> None:
        put_raw(unaudited("beta") + unaudited("alpha") + unaudited("beta"))

        found = unaudited_finding(look_at(fal_home), AUDITED | {"beta"})

        assert found.status == "warn"
        assert found.detail == "the guard denied 1 tool(s) as unaudited: alpha (1 time)"

    def test_the_warning_goes_away_when_every_denied_tool_has_a_row(
        self, fal_home: Path, put_raw: PutRaw
    ) -> None:
        put_raw(unaudited("beta") + unaudited("alpha"))

        found = unaudited_finding(look_at(fal_home), AUDITED | {"alpha", "beta"})

        assert (found.status, found.fix) == ("ok", "")

    def test_only_the_unaudited_rule_counts(self, fal_home: Path, put_rows: PutRows) -> None:
        put_rows(
            event("denied", 100.0, tool="beta", rule="blocked"),
            event("denied", 101.0, tool="gamma", rule="unaudited"),
        )

        assert unaudited_tools(look_at(fal_home).path.read_bytes()) == {"gamma": 1}

    def test_a_damaged_line_that_mentions_the_rule_is_skipped(
        self, fal_home: Path, put_raw: PutRaw
    ) -> None:
        put_raw(b'{"kind": "denied", "rule": "unaudited"}\n' + unaudited("beta"))

        found = unaudited_finding(look_at(fal_home), AUDITED)

        assert found.detail.startswith("the guard denied 1 tool(s)")

    def test_only_the_first_few_tools_are_named(self, fal_home: Path, put_raw: PutRaw) -> None:
        count = MAX_NAMED + 2
        put_raw(b"".join(unaudited(f"tool_{n:02d}") for n in range(count)))

        found = unaudited_finding(look_at(fal_home), AUDITED)

        assert found.detail.startswith(f"the guard denied {count} tool(s) as unaudited: tool_00")
        assert found.detail.endswith("and 2 more")

    def test_a_tool_name_is_masked_folded_and_cut_before_it_is_shown(
        self, fal_home: Path, put_raw: PutRaw, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", FAL_KEY)
        put_raw(unaudited(f"leak_{FAL_KEY}") + unaudited("evil\x1b[31m" + "z" * 200))

        found = unaudited_finding(look_at(fal_home), AUDITED)

        assert FAL_KEY not in found.detail
        assert "\x1b" not in found.detail
        assert "z" * 60 not in found.detail


class TestWhenTheLedgerCannotBeRead:
    @pytest.mark.parametrize(
        ("name", "check"),
        [
            ("budget", budget_finding),
            ("breaker", breaker_finding),
            ("orphans", lambda look: orphans_finding(look, NOON)),
            ("unaudited", lambda look: unaudited_finding(look, AUDITED)),
        ],
    )
    def test_a_check_that_needs_the_rows_says_it_was_not_made(
        self, name: str, check: Callable[[LedgerLook], Finding]
    ) -> None:
        found = check(UNREAD)

        assert (found.check, found.status) == (name, "warn")
        assert found.detail == "not checked: the ledger cannot be read"


class TestPin:
    def test_no_settings_is_no_pin_and_says_when_one_is_needed(self, project: Path) -> None:
        pin = project_pin(project)

        found = pin_finding(Path("/data/fal"), pin)

        assert (pin.source, found.status) == (None, "ok")
        assert "FAL_MEDIA_HOME" in found.detail
        assert "more than one Claude home" in found.detail

    @pytest.mark.parametrize(
        "document",
        [{}, {"env": {}}, {"env": {"OTHER": "x"}}, {"env": "FAL_MEDIA_HOME"}, [1, 2], "text"],
    )
    def test_settings_without_the_variable_pin_nothing(
        self, project: Path, settings: Settings, document: object
    ) -> None:
        settings(SHARED, document)

        assert project_pin(project) == HomePin(project)

    def test_the_shared_settings_pin_the_home_they_name(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        home = tmp_path / "fal"
        source = settings(SHARED, pinning(str(home)))

        found = pin_finding(home, project_pin(project))

        assert (found.status, found.detail) == ("ok", f"{home} is the home {source} pins")

    def test_the_local_settings_rank_above_the_shared_ones(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        settings(SHARED, pinning(str(tmp_path / "shared")))
        local = settings(LOCAL, pinning(str(tmp_path / "local")))

        pin = project_pin(project)

        assert (pin.source, pin.value) == (local, str(tmp_path / "local"))

    def test_local_settings_without_the_variable_leave_the_shared_pin(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        shared = settings(SHARED, pinning(str(tmp_path / "shared")))
        settings(LOCAL, {"env": {"OTHER": "x"}})

        assert project_pin(project).source == shared

    def test_another_home_fails_and_says_how_to_reach_the_pinned_one(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        pinned = tmp_path / "one ledger"
        source = settings(SHARED, pinning(str(pinned)))

        found = pin_finding(tmp_path / "other", project_pin(project))

        assert found.status == "fail"
        assert found.detail.startswith(f"{source} pins {pinned}, but this shell uses ")
        assert f"export FAL_MEDIA_HOME='{pinned}'" in found.fix
        assert f"start Claude Code in {project}" in found.fix

    @pytest.mark.parametrize("spelled", ["{home}/", "{home}/../fal", "  {home}  "])
    def test_another_spelling_of_the_same_folder_is_the_same_home(
        self, project: Path, settings: Settings, tmp_path: Path, spelled: str
    ) -> None:
        home = tmp_path / "fal"
        settings(SHARED, pinning(spelled.format(home=home)))

        assert pin_finding(home, project_pin(project)).status == "ok"

    def test_a_link_to_the_home_is_the_same_home(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        home = tmp_path / "fal"
        home.mkdir()
        (tmp_path / "link").symlink_to(home)
        settings(SHARED, pinning(str(tmp_path / "link")))

        assert pin_finding(home, project_pin(project)).status == "ok"

    @pytest.mark.parametrize("value", ["fal-media", "~/fal", "", 7, None, ["/data/fal"]])
    def test_a_pin_that_is_no_absolute_path_fails(
        self, project: Path, settings: Settings, value: object
    ) -> None:
        settings(SHARED, pinning(value))

        found = pin_finding(Path("/data/fal"), project_pin(project))

        assert found.status == "fail"
        assert found.detail.endswith("not an absolute path")

    @pytest.mark.parametrize(
        "raw", [b"{not json", b'{"env": {"A": 1, "A": 2}}', b'{"n": NaN}', b"\xff\xfe"]
    )
    def test_settings_that_cannot_be_read_are_a_warning(
        self, project: Path, settings: Settings, raw: bytes
    ) -> None:
        settings(SHARED, raw=raw)

        found = pin_finding(Path("/data/fal"), project_pin(project))

        assert (found.status, found.detail[:13]) == ("warn", "not checked: ")

    def test_only_the_variable_is_read_so_no_other_value_reaches_the_report(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        settings(SHARED, pinning(str(tmp_path / "pinned"), FAL_KEY=SECRET, TOKEN=SECRET))

        found = pin_finding(tmp_path / "other", project_pin(project))

        assert SECRET not in repr(found)
        assert SECRET not in repr(project_pin(project))

    def test_control_characters_of_the_pin_do_not_reach_the_terminal(
        self, project: Path, settings: Settings, tmp_path: Path
    ) -> None:
        settings(SHARED, pinning(str(tmp_path / "evil\x1b[31m")))

        found = pin_finding(tmp_path / "other", project_pin(project))

        assert "\x1b" not in found.detail
