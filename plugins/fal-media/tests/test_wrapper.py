"""bin/falkit and the launcher it starts: the command built, the limit, the refusals."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
BIN = PLUGIN / "bin"
WRAPPER = BIN / "falkit"
LAUNCHER = BIN / "_falkit_run.py"
BASH = shutil.which("bash") or "/bin/bash"
# Stands in for `timeout`: records its arguments and exits with the code the test asks for.
TIMEOUT_STUB = """#!/bin/sh
printf '%s\\n' "$@" > "$STUB_ARGS"
exit "${STUB_EXIT:-0}"
"""
# Stands in for python3 in a run that has to hit the time limit.
SLEEPING_PYTHON = """#!/bin/sh
exec sleep 30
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


def write_stub(folder: Path, name: str, text: str) -> None:
    stub = folder / name
    stub.write_text(text)
    stub.chmod(0o755)


def run_wrapper(
    *args: str, path: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, **env}
    if path is not None:
        environment["PATH"] = path
    return subprocess.run(
        [str(WRAPPER), *args],
        capture_output=True,
        encoding="utf-8",
        env=environment,
        timeout=30,
        check=False,
    )


@pytest.fixture
def stub_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "stubs"
    folder.mkdir()
    return folder


@pytest.fixture
def stubbed_timeout(stub_dir: Path, tmp_path: Path) -> Path:
    """Puts a recording `timeout` first on PATH; returns the file it writes its arguments to."""
    write_stub(stub_dir, "timeout", TIMEOUT_STUB)
    return tmp_path / "args.txt"


@pytest.fixture
def stubbed_path(stub_dir: Path, stubbed_timeout: Path) -> dict[str, str]:
    """The environment that makes the wrapper call the stubbed `timeout`."""
    return {
        "path": f"{stub_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_ARGS": str(stubbed_timeout),
    }


class TestWrapper:
    def test_it_is_executable_so_that_it_works_from_the_path(self) -> None:
        assert os.access(WRAPPER, os.X_OK)

    def test_help_runs_the_real_tool_end_to_end(self) -> None:
        done = run_wrapper("--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: falkit ")

    def test_the_version_is_the_one_in_the_manifest(self) -> None:
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())

        done = run_wrapper("--version")

        assert (done.returncode, done.stdout) == (0, f"falkit {manifest['version']}\n")

    def test_it_finds_the_launcher_when_started_by_a_bare_name_from_its_own_folder(self) -> None:
        done = subprocess.run(
            [BASH, "falkit", "--help"],
            cwd=BIN,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )

        assert done.returncode == 0
        assert done.stdout.startswith("usage: falkit ")

    def test_a_usage_error_comes_back_as_exit_two(self) -> None:
        done = run_wrapper("--no-such-option")

        assert done.returncode == 2
        assert "usage: falkit " in done.stderr

    def test_the_command_is_the_isolated_launcher_under_the_default_limit(
        self, stubbed_path: dict[str, str], stubbed_timeout: Path
    ) -> None:
        done = run_wrapper("estimate", "--plan", "p.json", **stubbed_path)

        assert done.returncode == 0
        assert stubbed_timeout.read_text().splitlines() == [
            "-k",
            "5",
            "1800",
            "python3",
            "-I",
            "-B",
            f"{BIN}/_falkit_run.py",
            "estimate",
            "--plan",
            "p.json",
        ]

    def test_arguments_with_spaces_and_empty_ones_reach_the_tool_intact(
        self, stubbed_path: dict[str, str], stubbed_timeout: Path
    ) -> None:
        run_wrapper("my plan.json", "", "-x", **stubbed_path)

        assert stubbed_timeout.read_text().splitlines()[-3:] == ["my plan.json", "", "-x"]

    def test_the_limit_can_be_changed_from_the_environment(
        self, stubbed_path: dict[str, str], stubbed_timeout: Path
    ) -> None:
        run_wrapper("ledger", FALKIT_TIMEOUT="7", **stubbed_path)

        assert stubbed_timeout.read_text().splitlines()[2] == "7"

    @pytest.mark.parametrize("code", [0, 1, 2, 3, 75, 137])
    def test_the_exit_status_of_the_tool_is_passed_on_without_a_comment(
        self, stubbed_path: dict[str, str], code: int
    ) -> None:
        done = run_wrapper("ledger", STUB_EXIT=str(code), **stubbed_path)

        assert done.returncode == code
        assert done.stderr == ""

    def test_a_run_that_hits_the_limit_names_it(self, stubbed_path: dict[str, str]) -> None:
        done = run_wrapper("fetch", STUB_EXIT="124", FALKIT_TIMEOUT="9", **stubbed_path)

        assert done.returncode == 124
        assert done.stderr == "falkit: no result within 9 s\n"

    def test_a_python_that_never_finishes_is_stopped_at_the_limit(self, stub_dir: Path) -> None:
        write_stub(stub_dir, "python3", SLEEPING_PYTHON)
        started = time.monotonic()

        done = run_wrapper(
            "fetch", path=f"{stub_dir}{os.pathsep}{os.environ['PATH']}", FALKIT_TIMEOUT="1"
        )

        assert done.returncode == 124
        assert done.stderr == "falkit: no result within 1 s\n"
        assert time.monotonic() - started < 10

    def test_without_python_it_says_so_and_exits_two(self, tmp_path: Path) -> None:
        bare = tmp_path / "bare"
        bare.mkdir()
        (bare / "bash").symlink_to(BASH)

        done = run_wrapper("--version", path=str(bare))

        assert done.returncode == 2
        assert done.stderr == "falkit: python3 is not on PATH\n"

    def test_without_the_timeout_command_the_tool_still_runs(self, tmp_path: Path) -> None:
        bare = tmp_path / "bare"
        bare.mkdir()
        (bare / "bash").symlink_to(BASH)
        (bare / "python3").symlink_to(sys.executable)

        done = run_wrapper("--help", path=str(bare), FALKIT_TIMEOUT="1")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: falkit ")

    def test_a_run_leaves_no_bytecode_beside_the_sources(self, tmp_path: Path) -> None:
        copy = tmp_path / "plugin"
        for part in ("bin", "src", "data", ".claude-plugin"):
            shutil.copytree(
                PLUGIN / part, copy / part, ignore=shutil.ignore_patterns("__pycache__")
            )
        environment = dict(os.environ)
        environment.pop("PYTHONDONTWRITEBYTECODE", None)

        done = subprocess.run(
            [str(copy / "bin" / "falkit"), "--help"],
            capture_output=True,
            encoding="utf-8",
            env=environment,
            timeout=30,
            check=False,
        )

        assert done.returncode == 0
        assert sorted(copy.rglob("__pycache__")) == []


@pytest.fixture
def toy_launcher(tmp_path: Path) -> LauncherFactory:
    """Builds a copy of the launcher beside a toy `falkit.cli`, so exit codes can be chosen."""

    def build(cli_source: str | None) -> Path:
        plugin = tmp_path / "plugin"
        (plugin / "bin").mkdir(parents=True)
        (plugin / "src").mkdir()
        if cli_source is not None:
            package = plugin / "src" / "falkit"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "cli.py").write_text(cli_source)
        launcher = plugin / "bin" / "_falkit_run.py"
        shutil.copy(LAUNCHER, launcher)
        return launcher

    return build


def run_launcher(*args: str, launcher: Path = LAUNCHER) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(launcher), *args],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


class TestLauncher:
    def test_it_runs_main_of_the_real_command_line(self) -> None:
        done = run_launcher("--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: falkit ")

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
            f"falkit: cannot load the package from {launcher.parents[1] / 'src'}: "
            "No module named 'falkit'\n"
        )

    def test_an_import_that_fails_inside_the_package_keeps_its_own_reason(
        self, toy_launcher: LauncherFactory
    ) -> None:
        done = run_launcher(launcher=toy_launcher("from os import a_name_os_lacks\n"))

        assert done.returncode == 2
        assert done.stderr.startswith("falkit: cannot load the package from ")
        assert "a_name_os_lacks" in done.stderr


@pytest.fixture
def launcher_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The launcher loaded as a module, so that run() can be driven in this process."""
    # run() puts the plugin's sources first on sys.path; the copy keeps that out of other tests.
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("falkit_run_under_test", LAUNCHER)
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
        assert capsys.readouterr().err == f"falkit: needs Python 3.11 or newer, found {named}\n"

    def test_the_first_supported_version_is_let_through(
        self,
        launcher_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(sys, "version_info", FakeVersion(3, 11, 0, "final", 0))

        with pytest.raises(SystemExit) as caught:
            launcher_module.run(["--help"])

        assert caught.value.code == 0
        assert capsys.readouterr().out.startswith("usage: falkit ")
