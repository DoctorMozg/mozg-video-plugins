"""Tells which ledger a command reads, and whether it is the one the hooks write."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from falkit.config import HOME_VARIABLE, data_home, hook_home_record
from falkit.estimate_core import usd
from falkit.ledger import Ledger
from falkit.text import one_line

LOG = logging.getLogger(__name__)


def _is_temporary(path: str) -> bool:
    return Path(path).is_relative_to(tempfile.gettempdir())


class HookHomeRecord:
    """The data folder the hooks last wrote, kept where a changed HOME cannot hide it."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env
        self._path = hook_home_record(env)

    def remember(self) -> None:
        """Writes the folder of this hook run unless the record already names it."""
        # A pinned folder is recorded too: a command run without the pin reads another ledger.
        pinned = bool(self._env.get(HOME_VARIABLE, "").strip())
        folder = str(data_home(self._env))
        if _is_temporary(folder) and not _is_temporary(str(self._path)):
            # A test run in a temp dir would leave a warning on every later call of the user.
            LOG.debug("not recording %s: a temp folder, and the record is a real one", folder)
            return
        if self.recorded_folder() == folder and self.recorded_pin() == pinned:
            return
        document = {
            "data_home": folder,
            "home": self._env.get("HOME", ""),
            "pinned": pinned,
            "t": time.time(),
        }
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        scratch = self._path.with_name(f"{self._path.name}.{os.getpid()}.tmp")
        scratch.write_text(json.dumps(document), encoding="utf-8")
        scratch.replace(self._path)
        LOG.debug("the hooks now write the ledger under %s", folder)

    def recorded_folder(self) -> str | None:
        document = self._read()
        folder = document.get("data_home")
        return folder if isinstance(folder, str) else None

    def recorded_pin(self) -> bool:
        """True where the hooks ran with the data folder set by HOME_VARIABLE."""
        return self._read().get("pinned") is True

    def recorded_home(self) -> str:
        home = self._read().get("home")
        return home if isinstance(home, str) else ""

    def _read(self) -> Mapping[str, object]:
        try:
            document = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            LOG.warning("the hook home record %s is unreadable: %s", self._path, error)
            return {}
        return document if isinstance(document, dict) else {}


class LedgerNotice:
    """The lines a paid or plan command prints about the ledger it is about to read."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env
        self._home = data_home(env)

    def lines(self) -> list[str]:
        found = [self._ledger_line()]
        warning = self._mismatch()
        if warning:
            found.append(warning)
        return found

    def _ledger_line(self) -> str:
        ledger = Ledger(self._home)
        if not ledger.path.is_file():
            return f"falkit: ledger {ledger.path}: none yet (no cap is set here)"
        rows = ledger.path.read_bytes().count(b"\n")
        budget = ledger.snapshot().budget
        cap = "no cap set" if budget is None else f"total cap {usd(budget.total_usd)}"
        return f"falkit: ledger {ledger.path}: {rows} rows, {cap}"

    def _mismatch(self) -> str | None:
        record = HookHomeRecord(self._env)
        hooks = record.recorded_folder()
        if hooks is None or Path(hooks) == self._home:
            return None
        if record.recorded_pin():
            hint, fix = f" ({HOME_VARIABLE} pins it)", f"export {HOME_VARIABLE}={hooks} here"
        else:
            hook_home = record.recorded_home()
            hint = f" (their HOME was {hook_home})" if hook_home else ""
            fix = f"run with the hooks' HOME or set {HOME_VARIABLE}"
        return one_line(
            f"falkit: WARNING the hooks last wrote the ledger under {hooks}{hint}, but this run"
            f" reads {self._home} (HOME={self._env.get('HOME', '')}). The guard and this command"
            f" see different spending and caps; {fix}."
        )
