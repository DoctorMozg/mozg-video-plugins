"""dvr-init apply: what an approval allows, and what makes the tool refuse."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import DiskMachine
from dvrkit.init_apply import Applier, ApplyReport, Outcome, Result, Writer, parse_approval
from dvrkit.init_files import write_with_backup
from dvrkit.init_items import Item, Plan, State
from dvrkit.init_plan import Planner

ROOTS = ("/mnt/render/reels",)
STAMP = "20261019-140501"
Applying = Callable[..., ApplyReport]
Planning = Callable[..., Plan]


def fixed_clock() -> datetime:
    return datetime(2026, 10, 19, 14, 5, 1, tzinfo=UTC)


def digest_of(plan: Plan, item_id: str) -> str:
    item = plan.item(item_id)
    assert item is not None
    assert item.digest is not None
    return item.digest


def text_of(plan: Plan, item_id: str) -> str:
    item = plan.item(item_id)
    assert item is not None
    assert item.to_write is not None
    return item.to_write


def approve_all(plan: Plan) -> dict[str, str]:
    """What a person gives after reading the plan: the digest of every item that changes."""
    return {item.id: item.digest for item in plan.items if item.digest is not None}


def outcomes(report: ApplyReport) -> list[Outcome]:
    return [result.outcome for result in report.results]


@pytest.fixture
def planning(disk: DiskMachine) -> Planning:
    def plan(scope: str = "local", roots: tuple[str, ...] = ROOTS) -> Plan:
        return Planner(disk.sources).plan(scope, roots)

    return plan


@pytest.fixture
def applying(disk: DiskMachine) -> Applying:
    def apply(
        approvals: dict[str, str],
        scope: str = "local",
        roots: tuple[str, ...] = ROOTS,
        *,
        write: Writer | None = None,
    ) -> ApplyReport:
        applier = Applier(disk.sources, clock=fixed_clock, write=write or write_with_backup)
        return applier.apply(scope, roots, approvals)

    return apply


class TestApproved:
    def test_every_approved_item_is_written_exactly_as_it_was_planned(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        plan = planning()

        report = applying(approve_all(plan))

        assert outcomes(report) == [Outcome.APPLIED, Outcome.APPLIED]
        assert report.exit_code == 0
        assert disk.config_file.read_text() == text_of(plan, "config")
        assert disk.local_file.read_text() == text_of(plan, "permissions")

    def test_a_new_file_has_nothing_to_keep_aside(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        report = applying(approve_all(planning()))

        assert [result.backup for result in report.results] == [None, None]
        assert sorted(path.name for path in disk.local_file.parent.iterdir()) == [
            "settings.local.json"
        ]

    def test_what_was_written_is_what_a_new_plan_finds_in_place(
        self, planning: Planning, applying: Applying
    ) -> None:
        applying(approve_all(planning()))

        assert [item.state for item in planning().items] == [State.SAME, State.SAME]

    def test_an_existing_file_is_kept_aside_under_a_stamped_name_before_it_is_replaced(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        disk.local_file.parent.mkdir()
        before = json.dumps({"model": "opus"}, indent=4)
        disk.local_file.write_text(before)

        report = applying(approve_all(planning()))

        kept = disk.local_file.with_name(f"settings.local.json.bak-{STAMP}")
        assert report.results[1].backup == kept
        assert kept.read_text() == before
        assert json.loads(disk.local_file.read_text())["model"] == "opus"
        assert "permissions" in json.loads(disk.local_file.read_text())

    def test_the_items_are_approved_one_by_one(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        plan = planning()

        report = applying({"permissions": digest_of(plan, "permissions")})

        assert outcomes(report) == [Outcome.SKIPPED, Outcome.APPLIED]
        assert report.results[0].note == "not approved"
        assert report.exit_code == 0
        assert not disk.config_file.exists()
        assert disk.local_file.exists()

    def test_nothing_approved_writes_nothing(self, disk: DiskMachine, applying: Applying) -> None:
        report = applying({})

        assert outcomes(report) == [Outcome.SKIPPED, Outcome.SKIPPED]
        assert report.exit_code == 0
        assert not disk.config_file.exists()
        assert not disk.local_file.exists()

    def test_a_second_run_finds_everything_in_place_and_keeps_nothing_aside(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        approvals = approve_all(planning())
        applying(approvals)

        report = applying(approvals)

        assert outcomes(report) == [Outcome.SAME, Outcome.SAME]
        assert report.exit_code == 0
        assert report.results[1].note == "every rule is in place already"
        assert [path.name for path in disk.local_file.parent.iterdir()] == ["settings.local.json"]

    def test_the_user_scope_writes_to_the_account_and_not_to_the_project(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        report = applying(approve_all(planning("user")), "user")

        assert outcomes(report) == [Outcome.APPLIED, Outcome.APPLIED]
        assert (disk.home / ".claude" / "settings.json").exists()
        assert not (disk.project / ".claude").exists()


class TestRefusals:
    def test_an_approval_of_a_file_that_changed_since_the_plan_is_refused(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        approvals = approve_all(planning())
        disk.local_file.parent.mkdir()
        edited = json.dumps({"model": "sonnet"})
        disk.local_file.write_text(edited)

        report = applying(approvals)

        assert outcomes(report) == [Outcome.APPLIED, Outcome.REFUSED]
        assert report.exit_code == 1
        assert disk.local_file.read_text() == edited
        note = report.results[1].note
        assert approvals["permissions"] in note
        assert "changed since the plan" in note

    def test_a_digest_that_matches_nothing_is_refused_and_writes_nothing(
        self, disk: DiskMachine, applying: Applying
    ) -> None:
        report = applying({"config": "0" * 16, "permissions": "f" * 16})

        assert outcomes(report) == [Outcome.REFUSED, Outcome.REFUSED]
        assert report.exit_code == 1
        assert not disk.config_file.exists()
        assert not disk.local_file.exists()

    def test_the_digest_of_another_item_does_not_approve_this_one(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        plan = planning()

        report = applying({"permissions": digest_of(plan, "config")})

        assert outcomes(report) == [Outcome.SKIPPED, Outcome.REFUSED]
        assert not disk.local_file.exists()

    def test_a_render_folder_that_differs_from_the_plans_is_refused(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        approvals = approve_all(planning())

        report = applying(approvals, roots=("/mnt/render/other",))

        assert outcomes(report) == [Outcome.REFUSED, Outcome.APPLIED]
        assert not disk.config_file.exists()

    def test_a_scope_that_differs_from_the_plans_is_refused(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        approvals = approve_all(planning())

        report = applying(approvals, "user")

        assert outcomes(report) == [Outcome.APPLIED, Outcome.REFUSED]
        assert not (disk.home / ".claude" / "settings.json").exists()
        assert not disk.local_file.exists()

    def test_a_blocked_item_is_refused_with_its_reason_whatever_was_approved(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        disk.local_file.parent.mkdir()
        disk.local_file.write_text("{not json")
        approvals = {"config": digest_of(planning(), "config"), "permissions": "a" * 16}

        report = applying(approvals)

        assert outcomes(report) == [Outcome.APPLIED, Outcome.REFUSED]
        assert report.exit_code == 1
        assert report.results[1].note.startswith(str(disk.local_file))
        assert disk.local_file.read_text() == "{not json"

    def test_an_item_the_plan_does_not_have_is_an_error_and_nothing_is_written(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        approvals = {"config": digest_of(planning(), "config"), "nothing": "0" * 16}

        expected = r"^cannot approve nothing: the plan has config, permissions"
        with pytest.raises(ValueError, match=expected):
            applying(approvals)

        assert not disk.config_file.exists()

    def test_every_unknown_item_is_named_in_the_order_it_was_given(
        self, applying: Applying
    ) -> None:
        with pytest.raises(ValueError, match=r"^cannot approve b, a: "):
            applying({"b": "0" * 16, "a": "0" * 16})


class TestFailures:
    def test_a_write_that_fails_is_reported_and_the_next_item_still_goes(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        def write(path: Path, text: str, stamp: str) -> Path | None:
            if path == disk.config_file:
                raise PermissionError(13, "Permission denied")
            return None

        report = applying(approve_all(planning()), write=write)

        assert outcomes(report) == [Outcome.FAILED, Outcome.APPLIED]
        assert report.exit_code == 1
        assert report.results[0].note == (
            f"cannot write {disk.config_file}: [Errno 13] Permission denied"
        )

    def test_a_bug_in_the_writer_is_not_taken_for_a_failed_write(
        self, planning: Planning, applying: Applying
    ) -> None:
        def write(path: Path, text: str, stamp: str) -> Path | None:
            raise RuntimeError("a bug")

        with pytest.raises(RuntimeError, match="a bug"):
            applying(approve_all(planning()), write=write)

    def test_the_writer_gets_the_path_the_proposed_text_and_the_stamp(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        plan = planning()
        calls: list[tuple[Path, str, str]] = []

        def write(path: Path, text: str, stamp: str) -> Path | None:
            calls.append((path, text, stamp))
            return None

        applying(approve_all(plan), write=write)

        assert calls == [
            (disk.config_file, text_of(plan, "config"), STAMP),
            (disk.local_file, text_of(plan, "permissions"), STAMP),
        ]


class TestReport:
    def test_the_text_says_what_happened_to_each_item(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        disk.local_file.parent.mkdir()
        disk.local_file.write_text("{}")
        plan = planning()

        text = applying({"permissions": digest_of(plan, "permissions")}).render()

        assert text.splitlines() == [
            f"apply: scope local, project {disk.project}",
            "",
            f"[skipped] config: {disk.config_file}",
            "          not approved",
            "",
            f"[applied] permissions: {disk.local_file}",
            f"          earlier file kept as {disk.local_file}.bak-{STAMP}",
            "",
            "apply: 1 applied, 0 same, 1 skipped, 0 refused, 0 failed",
        ]

    def test_a_new_file_is_said_to_have_had_no_predecessor(
        self, planning: Planning, applying: Applying
    ) -> None:
        text = applying(approve_all(planning())).render()
        assert "          created; there was no earlier file to keep" in text

    def test_a_refusal_and_a_failure_are_tagged_and_counted(
        self, planning: Planning, applying: Applying
    ) -> None:
        def write(path: Path, text: str, stamp: str) -> Path | None:
            raise PermissionError(13, "Permission denied")

        approvals = approve_all(planning())
        approvals["permissions"] = "0" * 16

        text = applying(approvals, write=write).render()

        assert "[FAILED ] config:" in text
        assert "[REFUSED] permissions:" in text
        assert text.splitlines()[-1] == "apply: 0 applied, 0 same, 0 skipped, 1 refused, 1 failed"

    def test_json_carries_the_outcome_of_every_item(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        plan = planning()
        report = applying({"config": digest_of(plan, "config")})

        data = json.loads(report.as_json())

        assert (data["scope"], data["project_dir"], data["ok"]) == (
            "local",
            str(disk.project),
            True,
        )
        assert data["results"] == [
            {
                "id": "config",
                "path": str(disk.config_file),
                "outcome": "applied",
                "note": "",
                "backup": None,
                "digest": digest_of(plan, "config"),
            },
            {
                "id": "permissions",
                "path": str(disk.local_file),
                "outcome": "skipped",
                "note": "not approved",
                "backup": None,
                "digest": digest_of(plan, "permissions"),
            },
        ]

    def test_json_says_when_a_run_did_not_go_through(self, applying: Applying) -> None:
        data = json.loads(applying({"config": "0" * 16}).as_json())
        assert data["ok"] is False


class TestReportText:
    @staticmethod
    def item_at(path: Path) -> Item:
        return Item("config", "title", path, State.CREATE, after="{}\n")

    def test_long_names_and_notes_are_cut(self) -> None:
        plan = Plan("local", Path("/" + "p" * 500), ())
        result = Result(self.item_at(Path("/" + "x" * 500)), Outcome.FAILED, "n" * 500)

        lines = ApplyReport(plan, (result,)).render().splitlines()

        assert all(len(line) < 300 for line in lines)
        assert [lines[0][-1], lines[2][-1], lines[3][-1]] == ["…", "…", "…"]

    def test_a_note_is_one_line_without_control_characters(self) -> None:
        result = Result(self.item_at(Path("/x")), Outcome.REFUSED, "first\nsecond\x1b[0m")
        assert result.note == "first second?[0m"

    def test_the_backup_is_in_the_json_of_a_replaced_file(
        self, disk: DiskMachine, planning: Planning, applying: Applying
    ) -> None:
        disk.local_file.parent.mkdir()
        disk.local_file.write_text("{}")

        data = json.loads(applying(approve_all(planning())).as_json())

        kept = disk.local_file.with_name(f"settings.local.json.bak-{STAMP}")
        assert data["results"][1]["backup"] == str(kept)


class TestParseApproval:
    @pytest.mark.parametrize(
        ("given", "expected"),
        [
            ("config=0123456789abcdef", ("config", "0123456789abcdef")),
            ("permissions=ffffffffffffffff", ("permissions", "ffffffffffffffff")),
            ("run-script2=0000000000000000", ("run-script2", "0000000000000000")),
        ],
    )
    def test_an_item_and_its_digest_are_told_apart(
        self, given: str, expected: tuple[str, str]
    ) -> None:
        assert parse_approval(given) == expected

    @pytest.mark.parametrize(
        "given",
        [
            "",
            "config",
            "config=",
            "=0123456789abcdef",
            "config=0123456789abcde",
            "config=0123456789abcdef0",
            "config=0123456789ABCDEF",
            "config=0123456789abcdeg",
            "Config=0123456789abcdef",
            "1config=0123456789abcdef",
            "config =0123456789abcdef",
            "config=0123456789abcdef\n",
            "a=0123456789abcdef=b",
        ],
    )
    def test_anything_else_is_refused(self, given: str) -> None:
        with pytest.raises(ValueError, match=r"^an approval is ITEM=DIGEST"):
            parse_approval(given)
