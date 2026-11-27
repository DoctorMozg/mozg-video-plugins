"""dvr-init command line: what each command prints, how it exits and how it refuses."""

from __future__ import annotations

import io
import json
import logging
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import SETUP_HOME, DiskMachine, FakeFiles
from dvrkit.init_cli import PROG, build_parser, execute, main
from dvrkit.init_sources import InitSources
from resolve_fakes.host import FakeHost

MakeSources = Callable[..., InitSources]
USER_FILE = Path(SETUP_HOME) / ".claude.json"
LOCAL_FILE = Path("/work/reel/.claude/settings.local.json")
VENDOR = "/opt/resolve/bin/ResolveMCP"
ROOT = "/mnt/render/reels"


def run_all(argv: list[str], sources: InitSources) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), sources, out, err)
    return code, out.getvalue(), err.getvalue()


def run(argv: list[str], sources: InitSources) -> tuple[int, str]:
    code, out, _ = run_all(argv, sources)
    return code, out


def parse_fails(argv: list[str]) -> int | str | None:
    with pytest.raises(SystemExit) as stop:
        build_parser().parse_args(argv)
    return stop.value.code


@pytest.mark.usefixtures("healthy")
class TestDetect:
    def test_a_healthy_machine_prints_the_report_then_the_findings_and_exits_zero(
        self, make_sources: MakeSources
    ) -> None:
        code, out = run(["detect"], make_sources())

        lines = out.splitlines()
        assert code == 0
        assert lines[0] == "[ok  ] process: Resolve is running (pid 4242)"
        assert lines[13] == "detect: 13 ok, 0 warn, 0 fail, 0 skip"
        assert lines[14] == "Media Storage volumes: /home/user/Videos, /mnt/render"
        assert lines[-1] == "MCP registrations of Resolve's server: none found"
        assert out.endswith("\n")

    def test_a_failed_check_exits_one_and_still_prints_everything(
        self, make_sources: MakeSources
    ) -> None:
        stopped = FakeHost(processes=[], listeners=[])

        code, out = run(["detect"], make_sources(host=stopped))

        assert code == 1
        assert "[FAIL] ports: nothing listens on port 1144" in out
        assert "config file: " in out

    def test_a_registration_of_the_vendors_server_is_listed_as_not_used_by_the_plugin(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        server = {"type": "stdio", "command": VENDOR}
        claude_files.files[USER_FILE] = json.dumps({"mcpServers": {"davinci_resolve": server}})

        _, out = run(["detect"], make_sources())

        assert "1 found; the plugin does not use them" in out
        assert "the guard watches it" in out
        assert "claude mcp remove" not in out

    def test_a_registration_the_guard_cannot_see_comes_with_its_removal(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        server = {"type": "stdio", "command": VENDOR}
        claude_files.files[USER_FILE] = json.dumps({"mcpServers": {"studio": server}})

        _, out = run(["detect"], make_sources())

        assert "NOT watched by the guard" in out
        assert out.splitlines()[-1].endswith("or remove it: claude mcp remove studio -s user")

    def test_json_carries_the_same_findings(self, make_sources: MakeSources) -> None:
        code, out = run(["detect", "--json"], make_sources())

        report = json.loads(out)
        assert code == 0
        assert (report["title"], report["ok"]) == ("detect", True)
        assert report["volumes"] == ["/home/user/Videos", "/mnt/render"]
        assert report["mcp"] == {"registrations": [], "problems": []}
        assert out.endswith("\n")

    def test_the_json_of_a_failed_run_says_so_and_exits_one(
        self, make_sources: MakeSources
    ) -> None:
        stopped = FakeHost(processes=[], listeners=[])

        code, out = run(["detect", "--json"], make_sources(host=stopped))

        assert code == 1
        assert json.loads(out)["ok"] is False


class TestPlan:
    def test_a_fresh_machine_gets_the_rules_and_leaves_the_config_alone(
        self, make_sources: MakeSources
    ) -> None:
        code, out, err = run_all(["plan"], make_sources())

        lines = out.splitlines()
        assert code == 0
        assert err == ""
        assert lines[0] == "plan: scope local, project /work/reel"
        assert "[same   ] config: " in out
        assert f"[create ] permissions: {LOCAL_FILE}" in out
        assert lines[-1] == "plan: 1 create, 0 update, 1 same, 0 blocked"
        assert out.endswith("\n")

    def test_a_render_folder_is_proposed_with_the_way_to_approve_it(
        self, make_sources: MakeSources
    ) -> None:
        code, out = run(["plan", "--render-root", ROOT], make_sources())

        assert code == 0
        assert "[create ] config: " in out
        assert re.search(r"approve with: config=[0-9a-f]{16}\n", out)
        assert f'+    "{ROOT}"' in out.splitlines()

    def test_the_folders_keep_the_order_they_were_given_in(self, make_sources: MakeSources) -> None:
        argv = ["plan", "--json", "--render-root", "/mnt/render/b", "--render-root"]
        _, out = run([*argv, "/home/user/Videos/a"], make_sources())

        diff = json.loads(out)["items"][0]["diff"]
        assert diff.index("/mnt/render/b") < diff.index("/home/user/Videos/a")

    def test_the_user_scope_plans_the_settings_of_the_account(
        self, make_sources: MakeSources
    ) -> None:
        _, out = run(["plan", "--scope", "user", "--json"], make_sources())

        data = json.loads(out)
        assert data["scope"] == "user"
        assert data["items"][1]["path"] == f"{SETUP_HOME}/.claude/settings.json"

    def test_json_carries_every_item_and_whether_the_plan_is_clean(
        self, make_sources: MakeSources
    ) -> None:
        code, out = run(["plan", "--json", "--render-root", ROOT], make_sources())

        data = json.loads(out)
        assert code == 0
        assert [item["id"] for item in data["items"]] == ["config", "permissions"]
        assert [item["state"] for item in data["items"]] == ["create", "create"]
        assert data["ok"] is True

    def test_a_blocked_item_exits_one_and_is_still_printed(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        claude_files.files[LOCAL_FILE] = "{not json"

        code, out = run(["plan"], make_sources())

        assert code == 1
        assert "[BLOCKED] permissions: " in out

    def test_a_folder_outside_the_volumes_is_blocked(self, make_sources: MakeSources) -> None:
        code, out = run(["plan", "--render-root", "/tmp/renders"], make_sources())

        assert code == 1
        assert "outside Resolve's Media Storage volumes" in out


class TestApply:
    @staticmethod
    def digests(disk: DiskMachine, *options: str) -> dict[str, str]:
        """What a person reads off the plan: the digest of every item that changes."""
        _, out = run(["plan", "--json", *options], disk.sources)
        items = json.loads(out)["items"]
        return {item["id"]: item["digest"] for item in items if item["digest"]}

    @staticmethod
    def approvals(digests: dict[str, str]) -> list[str]:
        return [
            part for item, digest in digests.items() for part in ("--approve", f"{item}={digest}")
        ]

    def test_the_approved_items_are_written_and_the_report_is_printed(
        self, disk: DiskMachine
    ) -> None:
        options = ["--render-root", ROOT]
        digests = self.digests(disk, *options)

        code, out, err = run_all(["apply", *options, *self.approvals(digests)], disk.sources)

        assert (code, err) == (0, "")
        assert out.splitlines()[-1] == "apply: 2 applied, 0 same, 0 skipped, 0 refused, 0 failed"
        assert json.loads(disk.config_file.read_text()) == {"render_roots": [ROOT]}
        assert "permissions" in json.loads(disk.local_file.read_text())

    def test_json_reports_what_happened_to_every_item(self, disk: DiskMachine) -> None:
        digests = self.digests(disk)

        code, out = run(["apply", "--json", *self.approvals(digests)], disk.sources)

        data = json.loads(out)
        assert code == 0
        assert [(r["id"], r["outcome"]) for r in data["results"]] == [
            ("config", "same"),
            ("permissions", "applied"),
        ]

    def test_an_item_that_is_not_approved_is_left_alone(self, disk: DiskMachine) -> None:
        options = ["--render-root", ROOT]
        digests = self.digests(disk, *options)

        code, out = run(
            ["apply", *options, "--approve", f"permissions={digests['permissions']}"],
            disk.sources,
        )

        assert code == 0
        assert "[skipped] config: " in out
        assert not disk.config_file.exists()

    def test_a_digest_that_does_not_match_is_refused_with_exit_one(self, disk: DiskMachine) -> None:
        code, out = run(["apply", "--approve", "permissions=" + "0" * 16], disk.sources)

        assert code == 1
        assert "[REFUSED] permissions: " in out
        assert not disk.local_file.exists()

    def test_the_options_of_apply_must_be_those_of_the_plan(self, disk: DiskMachine) -> None:
        digests = self.digests(disk, "--render-root", ROOT)

        code, out = run(
            ["apply", "--render-root", "/mnt/render/other", *self.approvals(digests)], disk.sources
        )

        assert code == 1
        assert "[REFUSED] config: " in out
        assert not disk.config_file.exists()

    def test_the_options_of_the_plan_carry_over_to_apply(self, disk: DiskMachine) -> None:
        options = ["--scope", "user", "--render-root", ROOT]
        digests = self.digests(disk, *options)

        code, _ = run(["apply", *options, *self.approvals(digests)], disk.sources)

        assert code == 0
        assert json.loads(disk.config_file.read_text()) == {"render_roots": [ROOT]}
        assert (disk.home / ".claude" / "settings.json").exists()
        assert not disk.local_file.exists()

    def test_an_item_the_plan_does_not_have_is_a_usage_error_and_writes_nothing(
        self, disk: DiskMachine
    ) -> None:
        digests = self.digests(disk)
        argv = ["apply", *self.approvals(digests), "--approve", "nothing=" + "0" * 16]

        code, out, err = run_all(argv, disk.sources)

        assert code == 2
        assert out == ""
        assert err == f"{PROG}: cannot approve nothing: the plan has config, permissions\n"
        assert not disk.local_file.exists()

    def test_two_different_digests_for_one_item_are_a_usage_error(self, disk: DiskMachine) -> None:
        argv = ["apply", "--approve", "config=" + "0" * 16, "--approve", "config=" + "1" * 16]

        code, out, err = run_all(argv, disk.sources)

        assert (code, out) == (2, "")
        assert err == f"{PROG}: 'config' is approved with two different digests\n"

    def test_the_same_approval_given_twice_counts_once(self, disk: DiskMachine) -> None:
        digests = self.digests(disk)
        once = self.approvals(digests)

        code, _ = run(["apply", *once, *once], disk.sources)

        assert code == 0
        assert disk.local_file.exists()

    def test_at_least_one_approval_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert parse_fails(["apply"]) == 2
        assert "--approve" in capsys.readouterr().err

    @pytest.mark.parametrize("given", ["config", "config=", "config=abc", "Config=" + "0" * 16])
    def test_a_malformed_approval_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str], given: str
    ) -> None:
        assert parse_fails(["apply", "--approve", given]) == 2
        assert "an approval is ITEM=DIGEST" in capsys.readouterr().err


class TestParser:
    def test_a_command_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert parse_fails([]) == 2
        assert "required: command" in capsys.readouterr().err

    def test_the_help_names_every_command(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert parse_fails(["--help"]) == 0
        shown = capsys.readouterr().out
        assert shown.startswith(f"usage: {PROG} ")
        assert all(command in shown for command in ("detect", "plan", "apply"))

    def test_verbose_comes_before_the_command(self) -> None:
        args = build_parser().parse_args(["-v", "detect"])
        assert (args.verbose, args.command, args.json) == (True, "detect", False)

    def test_json_is_not_a_global_option(self) -> None:
        assert parse_fails(["--json", "detect"]) == 2

    def test_the_project_folder_is_chosen_later_unless_given(self) -> None:
        assert build_parser().parse_args(["detect"]).project_dir is None

    def test_a_plan_asks_for_the_local_scope_and_no_folder_unless_told_otherwise(self) -> None:
        args = build_parser().parse_args(["plan"])
        assert (args.scope, args.render_root, args.json) == ("local", None, False)

    @pytest.mark.parametrize(
        "command", [["plan"], ["apply", "--approve", "config=" + "0" * 16]], ids=["plan", "apply"]
    )
    def test_the_retired_run_script_option_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str], command: list[str]
    ) -> None:
        assert parse_fails([*command, "--allow-run-script"]) == 2
        assert "unrecognized arguments: --allow-run-script" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("command", "description"),
        [
            (
                "detect",
                "Run the doctor's checks and list the volumes, the config file and any "
                "Resolve MCP server registered by hand.",
            ),
            ("plan", "Show the settings this setup would add, as diffs, each with its approval."),
            (
                "apply",
                "Write the planned items you approve; the options must be those of the plan.",
            ),
        ],
    )
    def test_a_command_is_described_by_a_sentence_that_keeps_its_capitals(
        self, capsys: pytest.CaptureFixture[str], command: str, description: str
    ) -> None:
        assert parse_fails([command, "--help"]) == 0
        assert description in " ".join(capsys.readouterr().out.split())

    def test_render_folders_are_collected_in_order(self) -> None:
        argv = ["plan", "--render-root", "/b", "--render-root", "/a"]
        assert build_parser().parse_args(argv).render_root == ["/b", "/a"]

    @pytest.mark.parametrize("scope", ["", "global", "LOCAL"])
    def test_a_scope_other_than_the_three_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str], scope: str
    ) -> None:
        assert parse_fails(["plan", "--scope", scope]) == 2
        assert "invalid choice" in capsys.readouterr().err

    def test_approvals_are_collected_as_item_and_digest(self) -> None:
        digest = "0123456789abcdef"
        args = build_parser().parse_args(["apply", "--approve", f"config={digest}"])
        assert args.approve == [("config", digest)]

    def test_the_project_folder_is_chosen_the_same_way_for_a_plan(self, tmp_path: Path) -> None:
        args = build_parser().parse_args(["plan", "--project-dir", str(tmp_path)])
        assert args.project_dir == tmp_path

    def test_a_given_project_folder_is_kept_as_an_absolute_path(self, tmp_path: Path) -> None:
        args = build_parser().parse_args(["detect", "--project-dir", str(tmp_path)])
        assert args.project_dir == tmp_path

    def test_a_relative_project_folder_is_made_absolute_from_the_current_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "reel").mkdir()
        monkeypatch.chdir(tmp_path)
        args = build_parser().parse_args(["detect", "--project-dir", "reel/../reel/."])
        assert args.project_dir == tmp_path / "reel"

    def test_a_link_to_a_folder_is_not_resolved(self, tmp_path: Path) -> None:
        (tmp_path / "real").mkdir()
        (tmp_path / "link").symlink_to(tmp_path / "real")
        args = build_parser().parse_args(["detect", "--project-dir", str(tmp_path / "link")])
        assert args.project_dir == tmp_path / "link"

    def test_a_leading_tilde_is_the_home_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "reel").mkdir()
        monkeypatch.setenv("HOME", str(tmp_path))
        args = build_parser().parse_args(["detect", "--project-dir", "~/reel"])
        assert args.project_dir == tmp_path / "reel"

    @pytest.mark.parametrize("given", ["", "   "])
    def test_an_empty_project_folder_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str], given: str
    ) -> None:
        assert parse_fails(["detect", "--project-dir", given]) == 2
        assert "needs a folder" in capsys.readouterr().err

    def test_a_folder_that_does_not_exist_is_a_usage_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        missing = str(tmp_path / "nowhere")
        assert parse_fails(["detect", "--project-dir", missing]) == 2
        assert f"{missing!r} is not a folder" in capsys.readouterr().err

    def test_a_file_is_not_a_project_folder(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "notes.txt").write_text("x")
        assert parse_fails(["detect", "--project-dir", str(tmp_path / "notes.txt")]) == 2
        assert "is not a folder" in capsys.readouterr().err


class TestMain:
    @pytest.fixture
    def asked_for(
        self, monkeypatch: pytest.MonkeyPatch, make_sources: MakeSources, healthy: None
    ) -> list[Path]:
        """Swaps the real sources for the fake machine; lists the folder each call asked for."""
        asked: list[Path] = []

        def system(cls: type[InitSources], project_dir: Path) -> InitSources:
            asked.append(project_dir)
            return make_sources()

        monkeypatch.setattr(InitSources, "system", classmethod(system))
        return asked

    @pytest.fixture
    def logging_calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    def test_it_runs_the_real_sources_and_returns_the_exit_code(
        self,
        asked_for: list[Path],
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["detect"])

        assert code == 0
        assert "detect: 13 ok" in capsys.readouterr().out

    def test_without_an_option_the_current_folder_is_the_project(
        self,
        asked_for: list[Path],
        logging_calls: list[dict[str, Any]],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)

        main(["detect"])

        assert asked_for == [Path.cwd()]
        assert Path.cwd().samefile(tmp_path)

    def test_the_project_option_names_the_folder(
        self, asked_for: list[Path], logging_calls: list[dict[str, Any]], tmp_path: Path
    ) -> None:
        main(["detect", "--project-dir", str(tmp_path)])

        assert asked_for == [tmp_path]

    def test_a_current_folder_that_is_gone_is_refused_with_exit_two(
        self,
        asked_for: list[Path],
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def gone() -> Path:
            raise FileNotFoundError(2, "No such file or directory")

        monkeypatch.setattr(Path, "cwd", staticmethod(gone))

        code = main(["detect"])

        assert code == 2
        assert asked_for == []
        assert capsys.readouterr().err == (
            f"{PROG}: cannot tell the current folder ([Errno 2] No such file or directory); "
            "pass --project-dir\n"
        )

    def test_the_arguments_default_to_the_command_line(
        self,
        asked_for: list[Path],
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("sys.argv", [PROG, "detect", "--json"])

        assert main() == 0
        assert json.loads(capsys.readouterr().out)["title"] == "detect"

    def test_only_bugs_reach_stderr_unless_verbose_is_asked_for(
        self, asked_for: list[Path], logging_calls: list[dict[str, Any]]
    ) -> None:
        main(["detect"])
        main(["-v", "detect"])

        assert [call["level"] for call in logging_calls] == [logging.ERROR, logging.DEBUG]

    def test_the_log_goes_to_stderr_and_not_into_the_report(
        self, asked_for: list[Path], logging_calls: list[dict[str, Any]]
    ) -> None:
        main(["detect"])

        assert logging_calls[0]["stream"] is sys.stderr

    def test_a_plan_runs_through_main(
        self,
        asked_for: list[Path],
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["plan", "--render-root", ROOT])

        assert code == 0
        assert capsys.readouterr().out.startswith("plan: scope local, project /work/reel")

    def test_a_refusal_of_apply_goes_to_stderr_with_exit_two(
        self,
        asked_for: list[Path],
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["apply", "--approve", "nothing=" + "0" * 16])

        shown = capsys.readouterr()
        assert code == 2
        assert shown.out == ""
        assert shown.err == f"{PROG}: cannot approve nothing: the plan has config, permissions\n"
