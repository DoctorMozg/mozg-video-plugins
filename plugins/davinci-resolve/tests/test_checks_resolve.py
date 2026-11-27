"""Resolve and guard-setting judgements: what each check says for each state it can find."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.backup_gate import Backup, BackupStatus
from dvrkit.checks_resolve import (
    judge_backup,
    judge_build,
    judge_config,
    judge_project,
    judge_render_roots,
    judge_scripting,
)
from dvrkit.guard_config import GuardConfig
from dvrkit.readings import Read, ResolveFacts, Silent, Unread
from dvrkit.report import Level
from dvrkit.session import UNTITLED
from ledger_factory import make_trap

HERE = "21.1.1.10"
FACTS = ResolveFacts(
    product="DaVinci Resolve Studio",
    build=HERE,
    studio=True,
    project="real",
    page="edit",
    volumes=("/home/user/Videos",),
)


class TestScripting:
    def test_an_answering_studio_is_ok_and_named_with_its_build(self) -> None:
        check = judge_scripting(Read(FACTS), dialog_open=False)

        assert (check.level, check.detail) == (Level.OK, "DaVinci Resolve Studio 21.1.1.10 answers")

    def test_a_resolve_that_is_not_studio_is_a_warning(self) -> None:
        check = judge_scripting(Read(replace(FACTS, studio=False)), dialog_open=False)

        assert check.level is Level.WARN
        assert "not Studio" in check.detail

    def test_no_answer_fails_with_the_reason_and_a_fix(self) -> None:
        check = judge_scripting(Unread("Resolve did not answer (refused)"), dialog_open=False)

        assert check.level is Level.FAIL
        assert check.detail == "Resolve did not answer (refused)"
        assert check.fix is not None
        assert "External scripting" in check.fix

    def test_silence_says_the_window_may_be_blocked_and_not_that_scripting_is_off(self) -> None:
        check = judge_scripting(Silent("no answer within 15 s"), dialog_open=False)

        assert check.level is Level.FAIL
        assert check.detail == "no answer within 15 s"
        assert check.fix is not None
        assert "dismiss it" in check.fix
        assert "External scripting" not in check.fix

    @pytest.mark.parametrize(
        "facts",
        [Read(FACTS), Unread("anything"), Silent("quiet")],
        ids=["read", "unread", "silent"],
    )
    def test_an_open_dialog_means_the_call_is_not_even_tried(
        self, facts: Read[ResolveFacts] | Unread
    ) -> None:
        check = judge_scripting(facts, dialog_open=True)

        assert check.level is Level.SKIP
        assert "dialog" in check.detail


class TestProject:
    def test_a_saved_project_is_ok_with_its_page(self) -> None:
        check = judge_project(FACTS)

        assert (check.level, check.detail) == (Level.OK, "'real' is open on the edit page")

    def test_the_untitled_project_is_refused_with_the_reason(self) -> None:
        check = judge_project(replace(FACTS, project=UNTITLED))

        assert check.level is Level.WARN
        assert "sessions refuse it" in check.detail
        assert check.fix is not None
        assert "save it under a name" in check.fix

    def test_no_open_project_is_a_warning(self) -> None:
        check = judge_project(replace(FACTS, project=None))

        assert (check.level, check.detail) == (Level.WARN, "no project is open")

    def test_without_resolve_there_is_nothing_to_judge(self) -> None:
        assert judge_project(None).level is Level.SKIP


class TestBuild:
    def test_entries_checked_on_this_build_make_it_ok(self) -> None:
        ledger = Read(
            (make_trap("a", (HERE, "confirmed")), make_trap("b", (HERE, "gone")), make_trap("c"))
        )

        check = judge_build(FACTS, ledger)

        assert (check.level, check.detail) == (
            Level.OK,
            "2 ledger entries were checked on build 21.1.1.10 (1 gone here)",
        )

    def test_an_entry_that_is_gone_on_this_build_counts_as_checked_here(self) -> None:
        ledger = Read((make_trap("a", (HERE, "gone")), make_trap("b", (HERE, "gone"))))

        check = judge_build(FACTS, ledger)

        assert (check.level, check.detail) == (
            Level.OK,
            "2 ledger entries were checked on build 21.1.1.10 (2 gone here)",
        )

    @pytest.mark.parametrize("build", ["21.1.1.10b", "Beta 3", "21", "", "21.1.1.10.2.3"])
    def test_a_build_that_is_not_a_dotted_number_cannot_be_compared(self, build: str) -> None:
        check = judge_build(replace(FACTS, build=build), Read((make_trap("a", (HERE, "gone")),)))

        assert check.level is Level.WARN
        assert f"the build {build!r}" in check.detail
        assert "cannot be compared" in check.detail

    def test_a_build_nothing_was_checked_on_is_a_warning_with_the_other_builds_counted(
        self,
    ) -> None:
        # Two entries from other builds and three never checked: the counts differ on purpose.
        ledger = Read(
            (
                *(make_trap(f"older{i}", ("21.2.0.4", "confirmed")) for i in range(2)),
                *(make_trap(f"never{i}") for i in range(3)),
            )
        )

        check = judge_build(replace(FACTS, build="21.3.0.1"), ledger)

        assert check.level is Level.WARN
        assert "no ledger entry was checked on build 21.3.0.1 (2 were checked on other builds)" in (
            check.detail
        )
        assert check.fix == "run dvr-doctor probe-build to list what to verify"

    def test_an_unreadable_ledger_is_a_failure(self) -> None:
        check = judge_build(FACTS, Unread("the ledger is not valid JSON"))

        assert check.level is Level.FAIL
        assert "the ledger is not valid JSON" in check.detail

    def test_without_resolve_there_is_no_build_to_compare(self) -> None:
        assert judge_build(None, Read(())).level is Level.SKIP


def config(**changes: object) -> GuardConfig:
    base = GuardConfig(
        backup_dir=Path("/home/user/ResolveBackups"),
        render_roots=(Path("/home/user/Videos/renders"),),
        backup_max_age=1800.0,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


class TestConfig:
    def test_a_good_config_is_summed_up(self) -> None:
        check = judge_config(Read(config()))

        assert (check.level, check.detail) == (
            Level.OK,
            "backups go to /home/user/ResolveBackups and count for 30 min; 1 render root(s)",
        )

    def test_a_broken_config_fails_because_the_guard_then_denies_everything(self) -> None:
        check = judge_config(Unread("/h/config.json is not valid JSON: Expecting value"))

        assert check.level is Level.FAIL
        assert check.detail.startswith("/h/config.json is not valid JSON")
        assert "rule G14" in check.detail
        assert check.fix is not None
        assert "defaults apply" in check.fix


class TestRenderRoots:
    def test_roots_inside_a_volume_are_ok(self) -> None:
        check = judge_render_roots(config(), FACTS)

        assert (check.level, check.detail) == (
            Level.OK,
            "1 render root(s), all under a Media Storage volume",
        )

    def test_a_root_that_is_the_volume_itself_is_inside_it(self) -> None:
        check = judge_render_roots(config(render_roots=(Path("/home/user/Videos"),)), FACTS)

        assert check.level is Level.OK

    def test_a_folder_that_merely_shares_the_text_prefix_is_outside(self) -> None:
        check = judge_render_roots(config(render_roots=(Path("/home/user/Videos2/out"),)), FACTS)

        assert check.level is Level.WARN
        assert "/home/user/Videos2/out" in check.detail

    def test_only_the_roots_outside_every_volume_are_named(self) -> None:
        roots = (Path("/home/user/Videos/a"), Path("/mnt/other"), Path("/tmp/r"))

        check = judge_render_roots(config(render_roots=roots), FACTS)

        assert check.level is Level.WARN
        assert "/mnt/other, /tmp/r" in check.detail
        assert "/home/user/Videos/a" not in check.detail
        assert "blocking dialog" in check.detail

    def test_any_of_several_volumes_will_do(self) -> None:
        facts = replace(FACTS, volumes=("/mnt/a", "/mnt/b"))

        check = judge_render_roots(config(render_roots=(Path("/mnt/b/out"),)), facts)

        assert check.level is Level.OK

    def test_no_roots_is_a_warning_that_lists_the_volumes_to_choose_from(self) -> None:
        check = judge_render_roots(config(render_roots=()), FACTS)

        assert check.level is Level.WARN
        assert "rule G6" in check.detail
        assert "/home/user/Videos" in check.detail

    def test_no_roots_and_no_answer_from_resolve_still_warns(self) -> None:
        check = judge_render_roots(config(render_roots=()), None)

        assert check.level is Level.WARN
        assert "volumes: unknown" in check.detail

    def test_a_resolve_with_no_volumes_at_all_says_none_and_not_an_empty_list(self) -> None:
        facts = replace(FACTS, volumes=())

        empty = judge_render_roots(config(render_roots=()), facts)
        outside = judge_render_roots(config(), facts)

        assert "volumes: none" in empty.detail
        assert "Media Storage volume (none): /home/user/Videos/renders" in outside.detail

    def test_roots_cannot_be_compared_when_resolve_does_not_answer(self) -> None:
        check = judge_render_roots(config(), None)

        assert check.level is Level.SKIP
        assert "not compared" in check.detail

    def test_without_a_config_there_is_nothing_to_judge(self) -> None:
        assert judge_render_roots(None, FACTS).level is Level.SKIP


def backup_status(age: float | None, fresh: bool) -> BackupStatus:
    newest = Backup(Path("/b/real_20261019.drp"), age) if age is not None else None
    return BackupStatus(newest, fresh)


class TestBackup:
    def test_a_fresh_backup_is_ok_with_its_name_and_age(self) -> None:
        check = judge_backup(config(), backup_status(300.0, fresh=True))

        assert (check.level, check.detail) == (
            Level.OK,
            "newest backup real_20261019.drp is 5 min old (limit 30 min)",
        )
        assert check.fix is None

    def test_an_old_backup_warns_that_the_guard_will_deny_changes(self) -> None:
        check = judge_backup(config(), backup_status(3 * 3600.0, fresh=False))

        assert check.level is Level.WARN
        assert "is 3 h old, the limit is 30 min" in check.detail
        assert "rule G7" in check.detail
        assert check.fix == "run dvr-backup"

    def test_no_backup_at_all_names_the_folder(self) -> None:
        check = judge_backup(config(), backup_status(None, fresh=False))

        assert check.level is Level.WARN
        assert "no .drp backup in /home/user/ResolveBackups" in check.detail
        assert "rule G7" in check.detail
        assert check.fix == "run dvr-backup"

    @pytest.mark.parametrize(
        ("settings", "status"),
        [(None, backup_status(1.0, True)), (config(), None), (None, None)],
        ids=["no config", "no status", "neither"],
    )
    def test_without_the_inputs_there_is_nothing_to_judge(
        self, settings: GuardConfig | None, status: BackupStatus | None
    ) -> None:
        assert judge_backup(settings, status).level is Level.SKIP
