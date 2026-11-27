"""What the open project holds and whether it was ever saved, which decide what a switch may
leave behind (traps python-load-project-replaces and python-new-project-unlisted)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError
from dvrkit.session import UNTITLED
from dvrkit.validate import is_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProjectState:
    """The open project as a switch sees it: its name, whether it is listed, what it holds."""

    name: str
    listed: bool
    timelines: int
    clips: int
    bins: int

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise ValueError(f"the project name must be a text, got {self.name!r}")
        if not isinstance(self.listed, bool):
            raise ValueError(f"listed must be True or False, got {self.listed!r}")
        for field in ("timelines", "clips", "bins"):
            value = getattr(self, field)
            if not is_whole(value) or value < 0:
                raise ValueError(f"{field} must be a whole number, 0 or more, got {value!r}")

    @property
    def holds(self) -> list[str]:
        """What the project holds that a switch would leave behind; empty for an empty project."""
        found = [f"it holds {self.timelines} timeline(s)"] if self.timelines else []
        # A timeline is a media pool item too, so it is counted here as well.
        pool = (("item", self.clips), ("bin", self.bins))
        return found + [f"its media pool holds {count} {what}(s)" for what, count in pool if count]

    @property
    def empty(self) -> bool:
        """No timeline, clip or bin: a switch loses nothing, whatever the project is called."""
        return not (self.timelines or self.clips or self.bins)

    @property
    def never_saved(self) -> bool:
        return self.name == UNTITLED and not self.listed


def _listed(value: object, what: str) -> list[object]:
    if not isinstance(value, list):
        raise ResolveError(f"Resolve gave {value!r} for {what}, not a list")
    return value


def read_state(resolve: Resolve) -> ProjectState:
    """Reads the open project; an answer that is missing or of the wrong kind is a ResolveError,
    so a switch never decides on a guess."""
    try:
        manager = resolve.GetProjectManager()
        project = manager.GetCurrentProject()
        if project is None:
            raise ResolveError("no project is open in Resolve")
        name = project.GetName()
        names = _listed(manager.GetProjectListInCurrentFolder(), "the project list")
        timelines = project.GetTimelineCount()
        root = project.GetMediaPool().GetRootFolder()
        # The clips of the root alone: any bin is an objection of its own.
        clips = _listed(root.GetClipList(), "the clips of the media pool")
        bins = _listed(root.GetSubFolderList(), "the bins of the media pool")
    except ResolveError:
        raise
    except Exception as error:
        # A dead handle raises plain TypeError or AttributeError.
        raise ResolveError(
            f"Resolve stopped answering while the open project was read "
            f"({type(error).__name__}: {error})"
        ) from error
    if not isinstance(name, str) or not is_whole(timelines) or timelines < 0:
        raise ResolveError(f"Resolve gave {name!r} and {timelines!r} for the name and timelines")
    state = ProjectState(name, name in names, int(timelines), len(clips), len(bins))
    LOG.info("open project: %s", state)
    return state
