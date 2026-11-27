"""The doctor's checks together: their order, the lines a broken setup changes, and their limits."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path

import pytest
from fal_doctor_docs import (
    CHECK_ORDER,
    TODAY,
    Changes,
    FakeRunner,
    damage,
    machine,
    printed,
    raising,
    runner_with,
    runner_without,
    tree_state,
)
from fal_journal_docs import GARBAGE, put_raw
from fal_ledger_docs import PutRaw, PutRows, budget_row, event, failed_call, reserved
from fal_seen_docs import FAL_KEY, MUSIC, PRICING, music_body
from fal_upload_records_docs import put_raw as put_upload_raw
from falkit import doctor_checks
from falkit.doctor_checks import Checkup, Probes
from falkit.doctor_finding import Finding
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.models import ModelDataError
from falkit.seen_store import SeenStore
from falkit.upload_records import UploadRecords

ALL_OK = dict.fromkeys(CHECK_ORDER, "ok")
LATER = timedelta(days=200)


@pytest.fixture
def ready(fal_home: Path, put_rows: PutRows) -> Path:
    """A data home with a budget in its ledger, which is all a machine in order needs."""
    put_rows(budget_row())
    return fal_home


def run(probes: Probes) -> list[Finding]:
    return Checkup(probes).run()


def statuses(probes: Probes) -> dict[str, str]:
    return {found.check: found.status for found in run(probes)}


def finding(probes: Probes, check: str) -> Finding:
    return next(found for found in run(probes) if found.check == check)


class TestAMachineInOrder:
    def test_every_check_has_a_line_in_the_order_of_the_report(self, ready: Path) -> None:
        assert [found.check for found in run(machine(ready))] == CHECK_ORDER

    def test_every_line_is_ok(self, ready: Path) -> None:
        assert statuses(machine(ready)) == ALL_OK

    def test_the_programs_asked_are_exactly_these_three_with_the_version_flag(
        self, ready: Path
    ) -> None:
        probes = machine(ready)

        run(probes)

        assert isinstance(probes.runner, FakeRunner)
        assert probes.runner.calls == [
            ("claude", "--version"),
            ("ffprobe", "-version"),
            ("ffmpeg", "-version"),
        ]


class TestWhatABrokenSetupChanges:
    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param({"python": (3, 10, 4)}, {"python": "fail"}, id="old python"),
            pytest.param(
                {"runner": runner_with(claude=printed("2.1.200"))},
                {"claude": "fail"},
                id="old claude",
            ),
            pytest.param(
                {"runner": runner_with(claude=printed("no number"))},
                {"claude": "warn"},
                id="unreadable claude",
            ),
            pytest.param({"runner": runner_without("claude")}, {"claude": "warn"}, id="no claude"),
            pytest.param(
                {"runner": runner_without("ffprobe")}, {"ffprobe": "fail"}, id="no ffprobe"
            ),
            pytest.param({"runner": runner_without("ffmpeg")}, {"ffmpeg": "warn"}, id="no ffmpeg"),
            pytest.param({"uid": os.getuid() + 1}, {"home": "fail"}, id="a home of somebody else"),
            pytest.param(
                {"today": lambda: TODAY + LATER},
                {"prices": "warn", "schemas": "warn", "tools": "warn"},
                id="data a long time later",
            ),
        ],
    )
    def test_only_the_line_of_the_broken_part_changes(
        self, ready: Path, change: Changes, expected: dict[str, str]
    ) -> None:
        assert statuses(machine(ready, **change)) == {**ALL_OK, **expected}

    def test_a_key_in_the_environment_is_one_warning_and_the_key_is_never_shown(
        self, ready: Path
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(ready), "FAL_KEY": FAL_KEY}

        findings = run(machine(ready, env=env))

        assert {f.check: f.status for f in findings} == {**ALL_OK, "key": "warn"}
        assert FAL_KEY not in repr(findings)

    def test_a_data_home_that_does_not_exist_yet_has_no_budget(self, fal_home: Path) -> None:
        found = statuses(machine(fal_home))

        assert found == {**ALL_OK, "home": "warn", "budget": "fail"}

    def test_a_damaged_ledger_fails_on_its_own_line_and_the_rest_is_still_read(
        self, ready: Path, put_raw: PutRaw
    ) -> None:
        put_raw(b"this is not a row\n")

        assert statuses(machine(ready)) == {**ALL_OK, "ledger": "fail"}

    def test_an_open_breaker_fails(self, ready: Path, put_rows: PutRows) -> None:
        put_rows(
            *failed_call("toolu_a", 100.0),
            *failed_call("toolu_b", 200.0),
            *failed_call("toolu_c", 300.0),
        )

        assert statuses(machine(ready)) == {**ALL_OK, "breaker": "fail"}

    def test_a_reservation_nobody_answered_is_an_orphan_warning(
        self, ready: Path, put_rows: PutRows
    ) -> None:
        put_rows(reserved("toolu_old", 100.0))

        assert statuses(machine(ready)) == {**ALL_OK, "orphans": "warn"}

    def test_a_tool_the_guard_denied_as_unaudited_is_a_warning(
        self, ready: Path, put_rows: PutRows
    ) -> None:
        put_rows(event("denied", 100.0, tool="brand_new_tool", rule="unaudited"))

        found = finding(machine(ready), "unaudited")

        assert found.status == "warn"
        assert "brand_new_tool (1 time)" in found.detail

    def test_a_denied_tool_that_has_a_row_by_now_is_no_warning(
        self, ready: Path, put_rows: PutRows
    ) -> None:
        put_rows(event("denied", 100.0, tool="run_model", rule="unaudited"))

        assert statuses(machine(ready)) == ALL_OK

    def test_a_saved_answer_that_cannot_be_read_is_a_warning(self, ready: Path) -> None:
        store = SeenStore(ready / "seen")
        store.save(PRICING, MUSIC, music_body())
        damage(store, PRICING, MUSIC)

        assert statuses(machine(ready)) == {**ALL_OK, "answers": "warn"}

    def test_an_upload_record_that_cannot_be_read_is_a_warning_on_its_own_line(
        self, ready: Path, upload_records: UploadRecords
    ) -> None:
        put_upload_raw(upload_records, b"this is not a record\n")

        found = finding(machine(ready), "uploads")

        assert found.status == "warn"
        assert "the first is line 1: the line is not valid JSON" in found.detail
        assert statuses(machine(ready)) == {**ALL_OK, "uploads": "warn"}

    def test_a_journal_that_cannot_be_read_is_a_warning_on_its_own_line(
        self, ready: Path, journal: Journal
    ) -> None:
        put_raw(journal, GARBAGE)

        found = finding(machine(ready), "journal")

        assert found.status == "warn"
        assert "the first is line 1" in found.detail
        assert statuses(machine(ready)) == {**ALL_OK, "journal": "warn"}

    @pytest.mark.parametrize(("pinned", "status"), [(True, "ok"), (False, "fail")])
    def test_the_project_settings_pin_is_compared_with_the_home_in_use(
        self, ready: Path, tmp_path: Path, pinned: bool, status: str
    ) -> None:
        project = tmp_path / "project"
        (project / ".claude").mkdir(parents=True)
        home = ready if pinned else tmp_path / "another home"
        settings = {"env": {"FAL_MEDIA_HOME": str(home)}}
        (project / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

        found = statuses(machine(ready, project=project))

        assert found == {**ALL_OK, "pin": status}


class TestARelativeDataHome:
    @pytest.fixture
    def found(self) -> dict[str, Finding]:
        env = {"FAL_MEDIA_HOME": "relative/folder"}
        return {f.check: f for f in run(machine(Path("/unused"), env=env))}

    def test_the_home_and_the_ledger_fail_with_the_same_advice(
        self, found: dict[str, Finding]
    ) -> None:
        assert found["home"].status == "fail"
        assert found["ledger"].status == "fail"
        assert "must be an absolute path" in found["home"].detail
        assert found["home"].fix == found["ledger"].fix
        assert "FAL_MEDIA_HOME" in found["home"].fix

    @pytest.mark.parametrize(
        "check",
        ["pin", "budget", "breaker", "orphans", "unaudited", "uploads", "journal", "answers"],
    )
    def test_what_needs_the_folder_says_it_was_not_checked(
        self, found: dict[str, Finding], check: str
    ) -> None:
        assert found[check].status == "warn"
        assert found[check].detail.startswith("not checked")

    @pytest.mark.parametrize("check", ["python", "claude", "ffprobe", "ffmpeg", "prices", "tools"])
    def test_what_does_not_need_the_folder_is_still_checked(
        self, found: dict[str, Finding], check: str
    ) -> None:
        assert found[check].status == "ok"


class TestACheckThatBreaks:
    def broken(self, ready: Path) -> Probes:
        return machine(ready, models=raising(RuntimeError("the table fell over")))

    def test_it_becomes_a_warning_and_names_the_reason(self, ready: Path) -> None:
        found = finding(self.broken(ready), "prices")

        assert found.status == "warn"
        assert found.detail == "could not be checked: the table fell over"
        assert "run falkit doctor again" in found.fix

    def test_every_other_check_still_runs(self, ready: Path) -> None:
        assert statuses(self.broken(ready)) == {**ALL_OK, "prices": "warn"}

    def test_a_reason_that_is_empty_is_replaced_by_the_kind_of_the_error(self, ready: Path) -> None:
        found = finding(machine(ready, models=raising(RuntimeError())), "prices")

        assert found.detail == "could not be checked: RuntimeError"

    def test_a_broken_look_at_the_ledger_breaks_only_the_checks_that_read_it(
        self, ready: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def look_at(home: Path) -> object:
            raise RuntimeError("the ledger look broke")

        monkeypatch.setattr(doctor_checks, "look_at", look_at)

        assert statuses(machine(ready)) == {
            **ALL_OK,
            "ledger": "warn",
            "budget": "warn",
            "breaker": "warn",
            "orphans": "warn",
            "unaudited": "warn",
        }

    def test_data_that_cannot_be_read_is_a_failure_and_not_a_broken_check(
        self, ready: Path
    ) -> None:
        probes = machine(ready, models=raising(ModelDataError("price data x is not valid JSON")))

        assert finding(probes, "prices").status == "fail"


class TestWhatTheCheckupLeavesAlone:
    def test_a_home_that_does_not_exist_is_not_made(self, fal_home: Path) -> None:
        run(machine(fal_home))

        assert not fal_home.exists()

    def test_nothing_in_a_home_that_exists_changes(self, ready: Path) -> None:
        SeenStore(ready / "seen").save(PRICING, MUSIC, music_body())
        before = tree_state(ready)

        run(machine(ready))

        assert tree_state(ready) == before

    def test_a_run_does_not_wait_for_a_hook_that_holds_the_ledger(
        self, ready: Path, ledger: Ledger
    ) -> None:
        with ledger.locked():
            found = statuses(machine(ready))

        assert found == ALL_OK
