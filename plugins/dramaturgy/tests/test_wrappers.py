"""bin/dramakit and the launcher it starts: the command built, the isolation, the refusals."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import pytest
from dramakit.toolchain import plugin_version

PLUGIN = Path(__file__).resolve().parents[1]
BIN = PLUGIN / "bin"
WRAPPER = BIN / "dramakit"
LAUNCHER = BIN / "_dramakit_run.py"
BASH = shutil.which("bash") or "/bin/bash"
# Stands in for python3: writes the arguments it was started with, one per line, and exits 0.
RECORDING_PYTHON = """#!/bin/sh
printf '%s\\n' "$@"
"""
PRINTS_ARGUMENTS = (
    "import sys\n\n\ndef main(argv):\n    sys.stdout.write(' '.join(argv))\n    return 7\n"
)
PRINTS_FIRST_PATH = (
    "import sys\n\n\ndef main(argv):\n    sys.stdout.write(sys.path[0])\n    return 0\n"
)

LauncherFactory = Callable[[str | None], Path]


class FakeVersion(NamedTuple):
    """Stands in for sys.version_info, which cannot be built by hand."""

    major: int
    minor: int
    micro: int
    releaselevel: str
    serial: int


def run_wrapper(
    *args: str, cwd: Path | None = None, path: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, **env}
    if path is not None:
        environment["PATH"] = path
    return subprocess.run(
        [str(WRAPPER), *args],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        env=environment,
        timeout=60,
        check=False,
    )


def bare_path(folder: Path, *tools: tuple[str, str]) -> str:
    """A PATH of one folder holding bash and the given (name, target) links, and nothing else."""
    folder.mkdir()
    (folder / "bash").symlink_to(BASH)
    for name, target in tools:
        (folder / name).symlink_to(target)
    return str(folder)


class TestWrapper:
    def test_it_is_executable_so_that_it_works_from_the_path(self) -> None:
        assert os.access(WRAPPER, os.X_OK)

    def test_the_version_is_the_one_in_the_manifest_from_any_folder(self, tmp_path: Path) -> None:
        done = run_wrapper("--version", cwd=tmp_path)

        assert (done.returncode, done.stdout, done.stderr) == (
            0,
            f"dramakit {plugin_version()}\n",
            "",
        )

    def test_help_runs_the_real_tool_end_to_end(self) -> None:
        done = run_wrapper("--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: dramakit ")

    def test_it_finds_the_launcher_when_started_by_a_bare_name_from_its_own_folder(self) -> None:
        done = subprocess.run(
            [BASH, "dramakit", "--version"],
            cwd=BIN,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

        assert (done.returncode, done.stdout) == (0, f"dramakit {plugin_version()}\n")

    def test_a_usage_error_comes_back_as_exit_two(self) -> None:
        done = run_wrapper("--no-such-option")

        assert done.returncode == 2
        assert "usage: dramakit " in done.stderr

    def test_a_refusal_of_the_tool_is_passed_on_with_its_status(self, tmp_path: Path) -> None:
        done = run_wrapper("check", str(tmp_path / "missing.json"))

        assert done.returncode == 2
        assert done.stderr.startswith("dramakit: ")

    def test_the_command_is_the_isolated_launcher_with_the_arguments_intact(
        self, tmp_path: Path
    ) -> None:
        recorder = tmp_path / "recorder"
        recorder.write_text(RECORDING_PYTHON)
        recorder.chmod(0o755)

        done = run_wrapper(
            "check",
            "my package.json",
            "",
            path=bare_path(tmp_path / "bare", ("python3", str(recorder))),
        )

        assert done.stdout.splitlines() == [
            "-I",
            "-B",
            f"{BIN}/_dramakit_run.py",
            "check",
            "my package.json",
            "",
        ]

    def test_a_python_path_of_the_caller_does_not_reach_the_tool(self, tmp_path: Path) -> None:
        # Without -I, a json.py on PYTHONPATH comes before the standard library and would run.
        planted = tmp_path / "planted"
        planted.mkdir()
        (planted / "json.py").write_text("raise SystemExit('the planted json ran')\n")

        done = run_wrapper("--version", PYTHONPATH=str(planted))

        assert (done.returncode, done.stdout) == (0, f"dramakit {plugin_version()}\n")

    def test_without_python_it_says_so_and_exits_two(self, tmp_path: Path) -> None:
        done = run_wrapper("--version", path=bare_path(tmp_path / "bare"))

        assert done.returncode == 2
        assert done.stderr == "dramakit: python3 is not on PATH\n"

    def test_a_run_leaves_no_bytecode_beside_the_sources(self, tmp_path: Path) -> None:
        copy = tmp_path / "plugin"
        for part in ("bin", "src", ".claude-plugin"):
            shutil.copytree(
                PLUGIN / part, copy / part, ignore=shutil.ignore_patterns("__pycache__")
            )
        environment = dict(os.environ)
        environment.pop("PYTHONDONTWRITEBYTECODE", None)

        done = subprocess.run(
            [str(copy / "bin" / "dramakit"), "--help"],
            capture_output=True,
            encoding="utf-8",
            env=environment,
            timeout=60,
            check=False,
        )

        assert done.returncode == 0
        assert sorted(copy.rglob("__pycache__")) == []


@pytest.fixture
def toy_launcher(tmp_path: Path) -> LauncherFactory:
    """Builds a copy of the launcher beside a toy `dramakit.app`, so exit codes can be chosen."""

    def build(app_source: str | None) -> Path:
        plugin = tmp_path / "plugin"
        (plugin / "bin").mkdir(parents=True)
        (plugin / "src").mkdir()
        if app_source is not None:
            package = plugin / "src" / "dramakit"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "app.py").write_text(app_source)
        launcher = plugin / "bin" / "_dramakit_run.py"
        shutil.copy(LAUNCHER, launcher)
        return launcher

    return build


def run_launcher(*args: str, launcher: Path = LAUNCHER) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(launcher), *args],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


class TestLauncher:
    def test_it_runs_main_of_the_real_command_line(self) -> None:
        done = run_launcher("--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: dramakit ")

    def test_what_main_returns_is_the_exit_status_and_the_arguments_reach_it(
        self, toy_launcher: LauncherFactory
    ) -> None:
        done = run_launcher("one", "--two", launcher=toy_launcher(PRINTS_ARGUMENTS))

        assert (done.returncode, done.stdout) == (7, "one --two")

    def test_the_plugin_sources_come_first_on_the_path_so_that_no_other_copy_wins(
        self, toy_launcher: LauncherFactory
    ) -> None:
        launcher = toy_launcher(PRINTS_FIRST_PATH)

        done = run_launcher(launcher=launcher)

        assert done.stdout == str(launcher.parents[1] / "src")

    def test_a_package_that_is_missing_is_reported_with_the_folder_it_was_looked_for_in(
        self, toy_launcher: LauncherFactory
    ) -> None:
        launcher = toy_launcher(None)

        done = run_launcher("--help", launcher=launcher)

        assert done.returncode == 2
        assert done.stderr == (
            f"dramakit: cannot load the package from {launcher.parents[1] / 'src'}: "
            "No module named 'dramakit'\n"
        )

    def test_an_import_that_fails_inside_the_package_keeps_its_own_reason(
        self, toy_launcher: LauncherFactory
    ) -> None:
        done = run_launcher(launcher=toy_launcher("from os import a_name_os_lacks\n"))

        assert done.returncode == 2
        assert done.stderr.startswith("dramakit: cannot load the package from ")
        assert "a_name_os_lacks" in done.stderr


@pytest.fixture
def launcher_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The launcher loaded as a module, so that run() can be driven in this process."""
    # run() puts the plugin's sources first on sys.path; the copy keeps that out of other tests.
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("dramakit_run_under_test", LAUNCHER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestInterpreter:
    @pytest.mark.parametrize(
        ("version", "named"),
        [((3, 10, 4, "final", 0), "3.10.4"), ((2, 7, 18, "final", 0), "2.7.18")],
    )
    def test_an_interpreter_older_than_3_11_is_refused_before_anything_is_imported(
        self,
        launcher_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        version: tuple[int, int, int, str, int],
        named: str,
    ) -> None:
        monkeypatch.setattr(sys, "version_info", FakeVersion(*version))

        code = launcher_module.run(["--help"])

        assert code == 2
        assert capsys.readouterr().err == f"dramakit: needs Python 3.11 or newer, found {named}\n"

    def test_the_first_supported_version_is_let_through(
        self,
        launcher_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(sys, "version_info", FakeVersion(3, 11, 0, "final", 0))

        with pytest.raises(SystemExit) as caught:
            launcher_module.run(["--version"])

        assert caught.value.code == 0
        assert capsys.readouterr().out == f"dramakit {plugin_version()}\n"
