"""What build stages share: a settings check, the run bin, parking a failed timeline."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Protocol

from dvrkit.errors import ResolveError, require
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession

if TYPE_CHECKING:
    from DaVinciResolveScript import Folder, Timeline

logger = logging.getLogger("dvrkit.stage")


class Connector(Protocol):
    def __call__(self, project_name: str, open_if_needed: bool = ...) -> ResolveSession: ...


def same_setting(actual: object, expected: str) -> bool:
    """Frame rate comes back as 30.0 and was set as 30, so numbers are compared as numbers."""
    if not isinstance(expected, str):
        raise ValueError(f"the expected setting is given as text, got {expected!r}")
    # A missing setting is None, which must never pass for the text "None".
    if actual is None:
        return False
    text = str(actual)
    if text == expected:
        return True
    try:
        return float(text) == float(expected)
    except ValueError:
        return False


def _checked_pairs(expected: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    pairs = tuple(expected)
    seen: set[str] = set()
    for pair in pairs:
        if not (
            isinstance(pair, tuple) and len(pair) == 2 and all(isinstance(p, str) for p in pair)
        ):
            raise ValueError(f"an expected setting is a (key, text) pair, got {pair!r}")
        key = pair[0]
        if not key.strip() or key in seen:
            raise ValueError(f"setting keys must be non-empty and listed once, got {key!r}")
        seen.add(key)
    return pairs


class RunStage:
    """The session and run names of one stage, with the checks and bookkeeping stages repeat."""

    def __init__(
        self, session: ResolveSession, names: RunNames, expected: Sequence[tuple[str, str]]
    ) -> None:
        if not isinstance(names, RunNames):
            raise ValueError(f"names must be a RunNames, got {names!r}")
        self.session = session
        self.names = names
        self._expected = _checked_pairs(expected)

    def check_project_settings(self) -> None:
        """Refuses a project whose settings differ from the expected ones, naming every one."""
        settings: Mapping[str, object] | None = self.session.project.GetSettings()
        if settings is None:
            raise ResolveError("Resolve refused to read the project settings")
        wrong: list[str] = []
        for key, expected in self._expected:
            if key not in settings:
                wrong.append(f"{key} is missing, expected {expected!r}")
            elif not same_setting(settings[key], expected):
                wrong.append(f"{key} is {settings[key]!r}, expected {expected!r}")
        if wrong:
            raise ResolveError(
                f"project {self.session.project_name!r} is not set up as expected: "
                + "; ".join(wrong)
            )
        logger.info(
            "project %r has all %d expected settings",
            self.session.project_name,
            len(self._expected),
        )

    @contextmanager
    def run_bin(self, create: bool) -> Iterator[Folder]:
        """Opens the bin of this run for the block, then goes back to the bin open before."""
        if not isinstance(create, bool):
            raise ValueError(f"create must be True or False, got {create!r}")
        pool = self.session.pool
        root = pool.GetRootFolder()
        name = self.names.bin
        existing = next((f for f in root.GetSubFolderList() if f.GetName() == name), None)
        if create and existing is not None:
            raise ResolveError(f"bin {name!r} already exists: pick a new run name")
        if not create and existing is None:
            raise ResolveError(f"bin {name!r} does not exist: run the stage that creates it first")
        folder = existing
        if folder is None:
            folder = pool.AddSubFolder(root, name)
            require(folder, f"create bin {name!r}")
            logger.info("run bin %r created", name)
        previous = pool.GetCurrentFolder()
        require(pool.SetCurrentFolder(folder), f"open bin {name!r}")
        try:
            yield folder
        finally:
            self._leave(previous)

    def _leave(self, previous: Folder) -> None:
        # A failed block must not be hidden by a second error, so going back only warns.
        try:
            went_back = self.session.pool.SetCurrentFolder(previous)
        except ResolveError as error:
            logger.warning("could not go back to the bin open before the run: %s", error)
            return
        if not went_back:
            logger.warning("could not go back to the bin that was open before the run")

    def park(self, timeline: Timeline, stamp: str | None = None) -> None:
        """A script cannot delete a timeline, so a failed build is renamed to free its name."""
        if timeline is None:
            raise ValueError("park needs the timeline that failed, got None")
        if stamp is not None and not stamp.strip():
            raise ValueError(f"the stamp must not be blank, got {stamp!r}")
        parked = f"{timeline.GetName()} (failed {stamp or time.strftime('%H%M%S')})"
        if timeline.SetName(parked):
            logger.warning("the failed timeline was renamed to %r", parked)
        else:
            logger.error("could not rename the failed timeline to %r; remove it by hand", parked)
