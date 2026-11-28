"""The data folder a shell pins for the CLI, left where the guard hook finds it."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from falkit.config import CLI_HOME_NAME, HOME_VARIABLE, data_home, hook_home_record
from falkit.errors import FalError
from falkit.text import quoted

LOG = logging.getLogger(__name__)


def _is_temporary(path: str) -> bool:
    return Path(path).is_relative_to(tempfile.gettempdir())


class CliHomePin:
    """The folder of the last CLI run that had FAL_MEDIA_HOME set, which a hook of a session
    without that variable reads instead of its default folder."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env
        self.path = hook_home_record(env).with_name(CLI_HOME_NAME)

    def remember(self) -> None:
        """Records the folder of a pinned run; an unpinned run drops the record, so the guard and
        the CLI keep reading the same folder."""
        if not self._env.get(HOME_VARIABLE, "").strip():
            self.path.unlink(missing_ok=True)
            return
        folder = str(data_home(self._env))
        if _is_temporary(folder) and not _is_temporary(str(self.path)):
            LOG.debug("not recording %s: a temp folder, and the record is a real one", folder)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        scratch = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        scratch.write_text(json.dumps({"data_home": folder, "t": time.time()}), encoding="utf-8")
        scratch.replace(self.path)
        LOG.debug("the CLI pins the data folder %s", folder)

    def recorded(self) -> Path | None:
        """None when no pinned run left a record; a record that cannot be trusted is an error,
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


def hook_env(env: Mapping[str, str]) -> Mapping[str, str]:
    """The environment a hook works in: its own pin wins, else the one the CLI recorded."""
    if env.get(HOME_VARIABLE, "").strip():
        return env
    pinned = CliHomePin(env).recorded()
    if pinned is None:
        return env
    LOG.info("the hook reads %s, as the CLI pinned it", pinned)
    return {**env, HOME_VARIABLE: str(pinned)}
