"""Starting the real application: what it checks first and how it is launched."""

from __future__ import annotations

import logging
import pwd
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from dvrkit.errors import ResolveError
from dvrkit.launcher import SystemLauncher, account_home

ACCOUNT_HOME = Path("/home/me")


class RecordingPopen:
    """Stands for subprocess.Popen: remembers the call and hands back a process that runs."""

    class Handle:
        pid = 777

        def poll(self) -> int | None:
            return None

    def __init__(self, error: OSError | None = None) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self._error = error

    def __call__(self, args: list[str], **kwargs: Any) -> RecordingPopen.Handle:  # noqa: ANN401
        self.calls.append((args, kwargs))
        if self._error is not None:
            raise self._error
        return self.Handle()


def at_home() -> Path:
    return ACCOUNT_HOME


@pytest.fixture
def program(tmp_path: Path) -> Path:
    path = tmp_path / "install" / "bin" / "resolve"
    path.parent.mkdir(parents=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "me"
    folder.mkdir()
    return folder


class TestSystemLauncher:
    def test_the_program_is_started_detached_in_a_session_of_its_own(self, program: Path) -> None:
        popen = RecordingPopen()
        environ = {"DISPLAY": ":0", "HOME": str(ACCOUNT_HOME)}

        started = SystemLauncher(program, environ, popen, at_home).start()

        assert started.pid == 777
        [(args, kwargs)] = popen.calls
        assert args == [str(program)]
        assert kwargs == {
            "cwd": program.parent.parent,
            "env": environ,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "start_new_session": True,
        }

    def test_the_environment_is_copied_when_the_launcher_is_made(self, program: Path) -> None:
        popen = RecordingPopen()
        environ = {"DISPLAY": ":0"}
        launcher = SystemLauncher(program, environ, popen, at_home)
        environ["DISPLAY"] = ":9"

        launcher.start()

        assert popen.calls[0][1]["env"] == {"DISPLAY": ":0", "HOME": str(ACCOUNT_HOME)}

    def test_the_real_install_is_the_default_program(self) -> None:
        popen = RecordingPopen()

        SystemLauncher(environ={}, popen=popen, home=at_home).start()

        assert popen.calls[0][0] == ["/opt/resolve/bin/resolve"]
        assert popen.calls[0][1]["cwd"] == Path("/opt/resolve")

    def test_a_start_that_the_system_refuses_is_a_resolve_error(self, program: Path) -> None:
        popen = RecordingPopen(OSError("Permission denied"))
        launcher = SystemLauncher(program, {}, popen, at_home)

        with pytest.raises(ResolveError, match=f"could not start {program}: Permission denied"):
            launcher.start()

    def test_a_program_that_can_run_and_a_display_leave_no_problem(
        self, program: Path, home: Path
    ) -> None:
        assert SystemLauncher(program, {"DISPLAY": ":0"}, home=lambda: home).problem() is None

    def test_a_missing_program_is_the_problem(self, tmp_path: Path) -> None:
        launcher = SystemLauncher(tmp_path / "bin" / "resolve", {"DISPLAY": ":0"})

        assert launcher.problem() == f"{tmp_path}/bin/resolve is not an executable file"

    def test_a_file_that_cannot_run_is_the_problem(self, program: Path) -> None:
        program.chmod(0o644)

        assert "is not an executable file" in (
            SystemLauncher(program, {"DISPLAY": ":0"}).problem() or ""
        )

    def test_a_folder_is_not_a_program(self, tmp_path: Path) -> None:
        assert SystemLauncher(tmp_path, {"DISPLAY": ":0"}).problem() is not None

    @pytest.mark.parametrize("environ", [{}, {"DISPLAY": ""}], ids=["unset", "empty"])
    def test_no_display_is_the_problem(self, program: Path, environ: dict[str, str]) -> None:
        problem = SystemLauncher(program, environ).problem()

        assert (
            problem == "DISPLAY is not set; Resolve needs the desktop session, so run this from it"
        )

    def test_the_process_environment_is_used_when_none_is_given(
        self, program: Path, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DISPLAY", ":1")
        assert SystemLauncher(program, home=lambda: home).problem() is None

        monkeypatch.delenv("DISPLAY")
        assert SystemLauncher(program, home=lambda: home).problem() is not None


class TestAccountHome:
    """A session may set its own HOME; Resolve under it opens an empty project database."""

    def test_the_session_home_is_replaced_by_the_accounts(
        self, program: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        popen = RecordingPopen()
        environ = {"DISPLAY": ":0", "HOME": "/home/me/agent-home", "LANG": "C.UTF-8"}

        with caplog.at_level(logging.INFO, logger="dvrkit.launcher"):
            SystemLauncher(program, environ, popen, at_home).start()

        assert popen.calls[0][1]["env"] == {**environ, "HOME": str(ACCOUNT_HOME)}
        assert f"HOME={ACCOUNT_HOME} in place of the session's /home/me/agent-home" in caplog.text

    def test_the_default_home_comes_from_the_password_database_not_the_environment(
        self, program: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HOME", "/home/me/agent-home")
        monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_dir="/home/acct"))
        popen = RecordingPopen()

        SystemLauncher(program, {"DISPLAY": ":0", "HOME": "/home/me/agent-home"}, popen).start()

        assert account_home() == Path("/home/acct")
        assert popen.calls[0][1]["env"]["HOME"] == "/home/acct"

    def test_a_home_the_password_database_does_not_hold_is_the_problem(self, program: Path) -> None:
        def unknown() -> Path:
            raise KeyError("getpwuid(): uid not found: 1000")

        launcher = SystemLauncher(program, {"DISPLAY": ":0"}, RecordingPopen(), unknown)

        assert launcher.problem() == (
            "the account's home folder cannot be read ('getpwuid(): uid not found: 1000')"
        )
        with pytest.raises(ResolveError, match="the account's home folder cannot be read"):
            launcher.start()

    def test_a_home_that_is_no_folder_is_the_problem(self, program: Path, tmp_path: Path) -> None:
        missing = tmp_path / "gone"

        problem = SystemLauncher(program, {"DISPLAY": ":0"}, home=lambda: missing).problem()

        assert problem == f"the account's home folder {missing} is not a folder"

    def test_a_home_that_cannot_be_read_starts_nothing(self, program: Path) -> None:
        def unreadable() -> Path:
            raise OSError("no such account")

        popen = RecordingPopen()

        with pytest.raises(ResolveError, match=r"cannot be read \(no such account\)"):
            SystemLauncher(program, {"DISPLAY": ":0"}, popen, unreadable).start()

        assert popen.calls == []
