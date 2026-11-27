"""Starting the Resolve application: what a launch needs, and the real way of doing it."""

from __future__ import annotations

import logging
import os
import pwd
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol

from dvrkit.errors import ResolveError

logger = logging.getLogger(__name__)

RESOLVE_PROGRAM = Path("/opt/resolve/bin/resolve")


def account_home() -> Path:
    """The account's home folder from the password database, whatever HOME the session set."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


class Started(Protocol):
    """A Resolve this tool launched; `poll` gives its exit status once it has ended."""

    @property
    def pid(self) -> int: ...

    def poll(self) -> int | None: ...


class Launcher(Protocol):
    def problem(self) -> str | None:
        """Why Resolve cannot be started from here, or None."""
        ...

    def start(self) -> Started:
        """Starts Resolve detached from this process and returns at once."""
        ...


class SystemLauncher:
    """Starts the real application as its desktop launcher does: in a session of its own, under
    the account's home folder."""

    def __init__(
        self,
        program: Path = RESOLVE_PROGRAM,
        environ: Mapping[str, str] | None = None,
        popen: Callable[..., Started] = subprocess.Popen,
        home: Callable[[], Path] = account_home,
    ) -> None:
        self._program = program
        self._environ = dict(os.environ if environ is None else environ)
        self._popen = popen
        self._home = home

    def problem(self) -> str | None:
        if not self._program.is_file() or not os.access(self._program, os.X_OK):
            return f"{self._program} is not an executable file"
        if not self._environ.get("DISPLAY"):
            return "DISPLAY is not set; Resolve needs the desktop session, so run this from it"
        try:
            home = self._account_home()
        except ResolveError as error:
            return str(error)
        if not home.is_dir():
            return f"the account's home folder {home} is not a folder"
        return None

    def _account_home(self) -> Path:
        try:
            return self._home()
        except (KeyError, OSError) as error:
            raise ResolveError(f"the account's home folder cannot be read ({error})") from error

    def _environment(self) -> dict[str, str]:
        """The given environment with the account's HOME: Resolve keeps its projects under it."""
        home = str(self._account_home())
        session = self._environ.get("HOME")
        if session != home:
            # Measured 2026-10-21: under a session HOME Resolve opened an empty project database.
            logger.info("starting Resolve with HOME=%s in place of the session's %s", home, session)
        return {**self._environ, "HOME": home}

    def start(self) -> Started:
        environment = self._environment()
        try:
            # A session of its own, so that a closed terminal or a time limit here spares Resolve.
            return self._popen(
                [str(self._program)],
                cwd=self._program.parent.parent,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as error:
            raise ResolveError(f"could not start {self._program}: {error}") from error
