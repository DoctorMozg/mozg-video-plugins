"""The data folder a session's shell pins for the CLI, left where that session's hooks find it."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from falkit.config import (
    CLI_HOME_DIR,
    CLI_HOME_KEEP_DAYS,
    HOME_VARIABLE,
    SESSION_VARIABLE,
    data_home,
    hook_home_record,
)
from falkit.errors import FalError
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# The id becomes a file name, so a path separator or a leading dot must never get through.
_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
SECONDS_PER_DAY = 86_400


def _is_temporary(path: str) -> bool:
    return Path(path).is_relative_to(tempfile.gettempdir())


def checked_session(session: str) -> str:
    if not _SAFE_ID.fullmatch(session):
        raise FalError(f"the session id {quoted(session)} is not a safe file name")
    return session


def session_of(raw: str) -> str | None:
    """The session id of a hook input; None when the input names none or is not an object."""
    try:
        document = json.loads(raw)
    except ValueError:
        return None
    found = document.get("session_id") if isinstance(document, dict) else None
    return found if isinstance(found, str) and found else None


class CliHomePin:
    """The folder of the last CLI run of one session that had FAL_MEDIA_HOME set, which the hooks
    of that session read when they have no such variable of their own."""

    def __init__(self, env: Mapping[str, str], session: str) -> None:
        self._env = env
        self._folder = hook_home_record(env).with_name(CLI_HOME_DIR)
        self.path = self._folder / f"{checked_session(session)}.json"

    def remember(self) -> None:
        """Records the folder of a pinned run; an unpinned run drops this session's record only."""
        if not self._env.get(HOME_VARIABLE, "").strip():
            self.path.unlink(missing_ok=True)
            return
        folder = str(data_home(self._env))
        if _is_temporary(folder) and not _is_temporary(str(self.path)):
            LOG.debug("not recording %s: a temp folder, and the record is a real one", folder)
            return
        self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._prune()
        scratch = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        scratch.write_text(json.dumps({"data_home": folder, "t": time.time()}), encoding="utf-8")
        scratch.replace(self.path)
        LOG.debug("the CLI pins the data folder %s for its session", folder)

    def recorded(self) -> Path | None:
        """None when this session left no record; a record that cannot be trusted is an error,
        since the guard would read a folder the CLI does not write."""
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise FalError(f"the CLI home record {self.path} is unreadable: {error}") from error
        folder = document.get("data_home") if isinstance(document, dict) else None
        if not isinstance(folder, str) or not os.path.isabs(folder):
            raise FalError(
                f"the CLI home record {self.path} must name an absolute folder, "
                f"got {quoted(folder)}"
            )
        return Path(folder)

    def _prune(self) -> None:
        """Drops records of sessions long over, so the folder does not grow for ever."""
        cutoff = time.time() - CLI_HOME_KEEP_DAYS * SECONDS_PER_DAY
        for old in self._folder.glob("*.json"):
            try:
                if old != self.path and old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError as error:
                LOG.warning("the old CLI home record %s was not removed: %s", old, error)


def pin_current_session(env: Mapping[str, str]) -> None:
    """Records or clears the pin of the session this CLI run belongs to; a plain terminal has
    none, so it writes nothing."""
    session = env.get(SESSION_VARIABLE, "").strip()
    if session:
        CliHomePin(env, session).remember()


def hook_env(env: Mapping[str, str], session: str | None) -> Mapping[str, str]:
    """The environment a hook works in: its own pin wins, else the one its session's CLI left."""
    if env.get(HOME_VARIABLE, "").strip() or session is None:
        return env
    pinned = CliHomePin(env, session).recorded()
    if pinned is None:
        return env
    LOG.info("the hook reads %s, as the CLI of its session pinned it", pinned)
    return {**env, HOME_VARIABLE: str(pinned)}
