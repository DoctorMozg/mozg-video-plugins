"""The program as a user starts it: the shipped rules, the real clock and `python3 -m dramakit`."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import dramakit
import pytest
from dramakit.app import COMMANDS, build_command_line, main
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.export_cli import EXIT_EXISTS

SRC = Path(dramakit.__file__).resolve().parents[1]
# Runs `rates list`, then prints the modules of commands and of checks that the run has loaded.
LOADED_BY_RATES = """
import io, sys
from dramakit.app import main
main(["rates", "list", "--json"], io.StringIO(), io.StringIO())
print(*sorted(name for name in sys.modules if name.endswith(("_cli", "check_registry", "subject"))))
"""


def module_run(tmp_path: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    return python_run(tmp_path, "-m", "dramakit", *argv)


def python_run(tmp_path: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    # A directory with nothing in it: the module must be found through PYTHONPATH alone.
    return subprocess.run(
        [sys.executable, "-B", *argv],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


class TestMain:
    def test_the_shipped_rules_can_be_listed(self) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(["rules", "list", "--json"], out, err)

        assert (status, err.getvalue()) == (EXIT_OK, "")
        assert len(json.loads(out.getvalue())["rules"]) > 0

    def test_the_shipped_rates_can_be_listed(self) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(["rates", "list", "--json"], out, err)

        assert (status, err.getvalue()) == (EXIT_OK, "")
        assert "tempo.eleven_v3" in [rate["id"] for rate in json.loads(out.getvalue())["rates"]]

    def test_a_script_can_be_checked_against_the_shipped_rules(self, tmp_path: Path) -> None:
        script = tmp_path / "pier.fountain"
        script.write_text("INT. PIER - DAY\n\n[[a note]]\n\nMara waits.\n", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()

        status = main(["fountain", "lint", str(script), "--json"], out, err)

        assert (status, err.getvalue()) == (EXIT_FAILED, "")
        assert [finding["rule"] for finding in json.loads(out.getvalue())["findings"]] == [
            "SCR-002"
        ]

    def test_a_package_can_be_checked_against_the_shipped_rules(self, examples_dir: Path) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(["check", str(examples_dir / "harbour-morning.json"), "--json"], out, err)

        report = json.loads(out.getvalue())
        assert (status, err.getvalue()) == (EXIT_OK, "")
        assert (report["package_id"], report["summary"]["blocking"]) == ("harbour-morning", 0)

    def test_the_checks_built_are_those_of_the_code(self) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(["health", "--json"], out, err)

        found = {check["name"]: check for check in json.loads(out.getvalue())["checks"]}
        assert (status, err.getvalue()) == (EXIT_OK, "")
        assert found["script checks"]["level"] in ("ok", "warn")
        assert not found["script checks"]["detail"].startswith("0 of ")

    def test_the_streams_and_arguments_of_the_process_are_the_default(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["dramakit", "health"])

        status = main()

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("[ok  ] rules file: ")

    def test_a_refusal_goes_to_the_given_error_stream(self) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(["rules", "show", "XXX-000"], out, err)

        assert (status, out.getvalue()) == (EXIT_USAGE, "")
        assert err.getvalue().startswith("dramakit: there is no rule 'XXX-000'")

    def test_a_missing_command_is_a_usage_error(self) -> None:
        with pytest.raises(SystemExit) as stop:
            main([], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_USAGE

    @pytest.mark.parametrize("name", list(COMMANDS))
    def test_every_command_runs_when_it_is_built_alone(
        self, name: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main([name, "--help"], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_OK
        assert capsys.readouterr().out.startswith(f"usage: dramakit {name} ")

    def test_a_command_the_program_lacks_cannot_be_built_alone(self) -> None:
        with pytest.raises(ValueError, match="dramakit has no command 'nope'; it has rules, rates"):
            build_command_line(only="nope")


class TestHelp:
    @pytest.mark.parametrize(
        ("argv", "shown"),
        [
            ([], "check the shipped data"),
            ([], "list the speech and runtime rates"),
            ([], "check a Fountain script"),
            ([], "run the scripted checks on a production package"),
            ([], "print the continuity of a package, shot by shot"),
            ([], "hold kept takes against the plan, or fit windows to them"),
            ([], "read footage files, or list how a package uses its clips"),
            ([], "propose the clips of a generated package"),
            ([], "keep the list of checks that wait for a person"),
            ([], "export a package, seal it, or measure its voice"),
            ([], "cut a face sheet into pictures of one view each"),
            ([], "show a part of a package as prose Markdown"),
            ([], "print the gates of a package and the skill that asks each"),
            ([], "fill the script fields of a package from its Fountain file"),
            ([], "compare the beats of two packages"),
            ([], "check what the brief of a package leaves open"),
            ([], "list the family, template, profile and name rows"),
            (["rules"], "show one rule with its evidence"),
            (["rules", "list"], "--family"),
            (["rules", "list"], "--check"),
            (["rules", "show"], "rule_id"),
            (["rates"], "show one rate with its evidence"),
            (["rates", "list"], "--group"),
            (["rates", "show"], "rate_id"),
            (["fountain"], "check a script against the rules"),
            (["fountain"], "print a script in one fixed layout"),
            (["fountain", "lint"], "--strict"),
            (["fountain", "lint"], "--mode"),
            (["fountain", "format"], "file"),
            (["check"], "--group"),
            (["check"], "--strict"),
            (["check"], "--json"),
            (["check"], "package"),
            (["health"], "--strict"),
            (["ledger"], "--json"),
            (["ledger"], "package"),
            (["takes"], "list where the kept takes differ from the plan"),
            (["takes"], "fit windows inside the usable stretches of the kept takes"),
            (["takes", "observe"], "--ledger"),
            (["takes", "observe"], "--json"),
            (["takes", "observe"], "package"),
            (["takes", "fit"], "--ledger"),
            (["takes", "fit"], "--json"),
            (["takes", "fit"], "package"),
            (["footage"], "list the clips of a footage inventory"),
            (["footage"], "list the segments of a transcript"),
            (["footage"], "list how the shots of a package use its clips"),
            (["footage", "inventory"], "--json"),
            (["footage", "inventory"], "file"),
            (["footage", "transcript"], "--json"),
            (["footage", "transcript"], "file"),
            (["footage", "coverage"], "--json"),
            (["footage", "coverage"], "package"),
            (["plan"], "--json"),
            (["plan"], "package"),
            (["gates"], "--json"),
            (["gates"], "package"),
            (["script"], "write script.sha256 and script.words"),
            (["script", "fill"], "--json"),
            (["script", "fill"], "package"),
            (["beats"], "list the beats added, removed and changed"),
            (["beats", "compare"], "--json"),
            (["beats", "compare"], "old"),
            (["beats", "compare"], "new"),
            (["brief"], "list the brief questions that have no answer yet"),
            (["brief", "missing"], "--json"),
            (["brief", "missing"], "package"),
            (["queue"], "add an open item to the queue file"),
            (["queue"], "list the items of the queue file"),
            (["queue"], "mark an open item done"),
            (["queue", "add"], "--affects"),
            (["queue", "add"], "--needs"),
            (["queue", "list"], "--open"),
            (["queue", "close"], "id"),
            (["package"], "write a generation plan or an assembly manifest of a package"),
            (["package", "export"], "--generation-plan"),
            (["package", "export"], "--assembly-manifest"),
            (["package", "export"], "--json"),
            (["package", "export"], "package"),
            (["package"], "write tail.provenance of a package from the files on disk"),
            (["package", "seal"], "--json"),
            (["package", "seal"], "package"),
            (["package", "measure-voice"], "folder"),
            (["faces"], "cut the panels of a face sheet into pictures of one view each"),
            (["faces", "crop"], "--asset"),
            (["faces", "crop"], "--grid"),
            (["faces", "crop"], "--views"),
            (["faces", "crop"], "--json"),
            (["faces", "crop"], "package"),
            (["plates"], "measure the picture files of plates"),
            (["plates", "compare"], "--threshold"),
            (["view"], "--out"),
            (["view"], "package"),
            (["view"], "audio"),
            (["data"], "list the entries of one kind of data"),
            (["data"], "show one entry with its values and every source behind it"),
            (["data", "list"], "template"),
            (["data", "list"], "--json"),
            (["data", "show"], "id"),
            (["data", "show"], "--json"),
        ],
    )
    def test_every_level_explains_itself(
        self, argv: list[str], shown: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main([*argv, "--help"], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_OK
        assert " ".join(shown.split()) in " ".join(capsys.readouterr().out.split())


class TestModule:
    def test_a_run_loads_the_code_of_its_own_command_and_of_no_other(self, tmp_path: Path) -> None:
        done = python_run(tmp_path, "-c", LOADED_BY_RATES)

        assert (done.returncode, done.stdout.split()) == (EXIT_OK, ["dramakit.rates_cli"])

    def test_python_runs_the_package_as_a_module(self, tmp_path: Path) -> None:
        done = module_run(tmp_path, "health")

        assert (done.returncode, done.stderr) == (EXIT_OK, "")
        assert "[ok  ] rules file: " in done.stdout

    def test_a_script_is_printed_in_its_layout_by_the_module(self, tmp_path: Path) -> None:
        script = tmp_path / "pier.fountain"
        script.write_text("INT. PIER - DAY\n\n\n\nMara waits.\n", encoding="utf-8")

        done = module_run(tmp_path, "fountain", "format", str(script))

        assert (done.returncode, done.stdout, done.stderr) == (
            EXIT_OK,
            "INT. PIER - DAY\n\nMara waits.\n",
            "",
        )

    def test_the_rates_of_the_shipped_pack_can_be_shown(self, tmp_path: Path) -> None:
        done = module_run(tmp_path, "rates", "show", "tempo.eleven_v3")

        assert (done.returncode, done.stderr) == (EXIT_OK, "")
        assert done.stdout.startswith("tempo.eleven_v3  words per second\n")

    def test_an_item_added_to_a_queue_by_one_process_is_listed_by_another(
        self, tmp_path: Path
    ) -> None:
        queue = str(tmp_path / "queue.md")

        added = module_run(
            tmp_path, "queue", "add", queue, "--plugin", "dramaturgy", "--check", "Run E2."
        )
        listed = module_run(tmp_path, "queue", "list", queue, "--open", "--json")

        assert (added.returncode, added.stdout, listed.returncode) == (
            EXIT_OK,
            "Q1  dramaturgy  open\n    Run E2.\n",
            EXIT_OK,
        )
        assert [item["id"] for item in json.loads(listed.stdout)["items"]] == ["Q1"]

    def test_the_sources_of_a_row_of_the_shipped_profiles_can_be_shown_from_any_folder(
        self, tmp_path: Path
    ) -> None:
        done = module_run(tmp_path, "data", "show", "profile", "seedance-2.5/clip_window", "--json")

        shown = json.loads(done.stdout)
        assert (done.returncode, done.stderr) == (EXIT_OK, "")
        assert (shown["id"], set(shown["values"]["value"])) == (
            "seedance-2.5/clip_window",
            {"low", "high"},
        )
        assert len(shown["evidence"]) > 0

    def test_a_package_is_exported_by_the_module_and_the_file_is_never_replaced(
        self, tmp_path: Path, write_package: Callable[..., Path]
    ) -> None:
        package = write_package()
        plan = tmp_path / "plan.json"

        first = module_run(
            tmp_path, "package", "export", str(package), "--generation-plan", str(plan)
        )
        second = module_run(
            tmp_path, "package", "export", str(package), "--generation-plan", str(plan)
        )

        assert (first.returncode, first.stderr) == (EXIT_OK, "")
        assert json.loads(plan.read_text(encoding="utf-8"))["plan_id"] == "harbour-morning-plan"
        assert (second.returncode, second.stdout) == (EXIT_EXISTS, "")

    def test_the_exit_status_of_the_command_is_the_exit_status_of_the_process(
        self, tmp_path: Path
    ) -> None:
        assert module_run(tmp_path, "rules", "show", "XXX-000").returncode == EXIT_USAGE
