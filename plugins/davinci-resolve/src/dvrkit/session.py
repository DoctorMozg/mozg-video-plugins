"""A checked connection to the running Resolve: the project name is compared on every access."""

from __future__ import annotations

import importlib
import logging
import os
import re
import sys
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from dvrkit.dialogs import DialogProbe, DialogStreak, X11DialogProbe
from dvrkit.errors import ResolveError, require
from dvrkit.guard_config import load_config
from dvrkit.stamps import COMPACT_FORMAT
from dvrkit.validate import require_non_negative, require_positive

if TYPE_CHECKING:
    from DaVinciResolveScript import MediaPool, Project, Resolve, Timeline

logger = logging.getLogger(__name__)

SCRIPTING_MODULES = Path("/opt/resolve/Developer/Scripting/Modules")
PAGES = frozenset({"media", "cut", "edit", "fusion", "color", "fairlight", "deliver"})
UNTITLED = "Untitled Project"
BACKUP_SUFFIX = ".drp"
_UNSAFE_FILENAME_CHARS = re.compile(r"[^\w.-]+")


class ScriptingModule(Protocol):
    def scriptapp(self, app: str) -> Resolve | None: ...


Loader = Callable[[Path | None], ScriptingModule]


def load_scripting(modules_dir: Path | None = None) -> ScriptingModule:
    """Imports Blackmagic's loader, adding its folder to sys.path when the import fails."""
    try:
        return cast(ScriptingModule, importlib.import_module("DaVinciResolveScript"))
    except ImportError:
        logger.debug("DaVinciResolveScript is not on sys.path; trying Resolve's own folder")
    folder = modules_dir if modules_dir is not None else _modules_from_environment()
    if str(folder) not in sys.path:
        sys.path.append(str(folder))
    try:
        return cast(ScriptingModule, importlib.import_module("DaVinciResolveScript"))
    except ImportError as error:
        raise ResolveError(
            f"DaVinciResolveScript is not importable from {folder}: "
            "run with PYTHONPATH=/opt/resolve/Developer/Scripting/Modules, or use ResolvePython"
        ) from error


def _modules_from_environment() -> Path:
    """The folder Blackmagic documents in RESOLVE_SCRIPT_API, else the Linux install path."""
    api = os.environ.get("RESOLVE_SCRIPT_API", "")
    return Path(api) / "Modules" if api else SCRIPTING_MODULES


def connect_resolve(modules_dir: Path | None = None, loader: Loader = load_scripting) -> Resolve:
    """The raw Resolve object; a refusal here usually means Resolve is not running."""
    scripting = loader(modules_dir)
    try:
        resolve = scripting.scriptapp("Resolve")
    except Exception as error:
        raise ResolveError(
            f"Resolve did not answer ({error}): is it running, and is External scripting "
            "not None in Preferences > System > General?"
        ) from error
    if resolve is None:
        raise ResolveError(
            "Resolve did not answer: is it running, and is External scripting not None "
            "in Preferences > System > General?"
        )
    return resolve


def archive_problem(path: Path) -> str | None:
    """Why a file is no project backup, or None; a .drp is a zip archive that holds project.xml."""
    try:
        if path.stat().st_size == 0:
            return "the file is empty"
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except FileNotFoundError:
        return "the file is missing"
    except (zipfile.BadZipFile, OSError) as error:
        return f"not a readable zip archive ({error})"
    return None if "project.xml" in names else "no project.xml inside"


def _set_aside(path: Path) -> Path | None:
    """Renames a failed backup, since the backup gate counts every non-empty .drp as a backup."""
    if not path.exists():
        return None
    aside = path.with_name(f"{path.name}.failed-{time.time_ns()}")
    try:
        path.rename(aside)
    except OSError as error:
        logger.warning("could not set aside the failed backup %s: %s", path, error)
        return None
    return aside


def _file_part(text: str) -> str:
    """A piece of a file name: no separators, so a name cannot point out of its folder."""
    return _UNSAFE_FILENAME_CHARS.sub("_", text).strip("._")


class ResolveSession:
    """Everything a build touches goes through here, so the project is compared on each access."""

    def __init__(
        self,
        resolve: Resolve,
        project_name: str,
        dialogs: DialogProbe | None = None,
        backup_dir: Path | None = None,
    ) -> None:
        if not project_name.strip():
            raise ValueError("a session needs the name of the project it is allowed to change")
        if project_name == UNTITLED:
            # Reported: SaveProject on the never-saved project opens a dialog (traps ledger).
            raise ValueError(f"a session cannot be bound to {UNTITLED!r}; load a saved project")
        self._resolve = resolve
        self.project_name = project_name
        self._dialogs = dialogs if dialogs is not None else X11DialogProbe()
        self._backup_dir = backup_dir

    @classmethod
    def connect(
        cls,
        project_name: str,
        open_if_needed: bool = False,
        modules_dir: Path | None = None,
        loader: Loader = load_scripting,
    ) -> ResolveSession:
        """Attaches to Resolve and, only when asked, switches to the named project."""
        session = cls(connect_resolve(modules_dir, loader), project_name)
        if open_if_needed:
            session.open_project()
        return session

    def open_project(self) -> None:
        """Opens the named project, saving the one that is open first."""
        manager = self._resolve.GetProjectManager()
        current = manager.GetCurrentProject()
        current_name = current.GetName() if current is not None else None
        if current_name == self.project_name:
            return
        if current_name not in (None, UNTITLED):
            logger.info("saving %r before switching to %r", current_name, self.project_name)
            if not manager.SaveProject():
                raise ResolveError(f"could not save {current_name!r}; not switching projects")
        loaded = manager.LoadProject(self.project_name)
        if loaded is None or loaded.GetName() != self.project_name:
            raise ResolveError(f"could not open project {self.project_name!r}")
        logger.info("opened project %r", self.project_name)

    @property
    def resolve(self) -> Resolve:
        return self._resolve

    @property
    def dialogs(self) -> DialogProbe:
        return self._dialogs

    @property
    def project(self) -> Project:
        project = self._resolve.GetProjectManager().GetCurrentProject()
        current = project.GetName() if project is not None else None
        if current != self.project_name:
            raise ResolveError(
                f"the open project is {current!r}, not {self.project_name!r}; nothing was changed"
            )
        return project

    @property
    def pool(self) -> MediaPool:
        return self.project.GetMediaPool()

    def find_timeline(self, name: str) -> Timeline | None:
        project = self.project
        for index in range(1, project.GetTimelineCount() + 1):
            timeline = project.GetTimelineByIndex(index)
            if timeline is not None and timeline.GetName() == name:
                return timeline
        return None

    def require_timeline(self, name: str) -> Timeline:
        timeline = self.find_timeline(name)
        if timeline is None:
            raise ResolveError(f"timeline {name!r} is not in project {self.project_name!r}")
        return timeline

    def assert_timelines_free(self, names: list[str]) -> None:
        """A name is never reused: a clash opens a blocking dialog, and overwriting is not ours."""
        taken = [name for name in names if self.find_timeline(name) is not None]
        if taken:
            raise ResolveError(f"timeline name(s) already exist: {', '.join(taken)}")

    def activate(self, timeline: Timeline) -> None:
        if not self.project.SetCurrentTimeline(timeline):
            raise ResolveError(f"could not open timeline {timeline.GetName()!r}")
        current = self.project.GetCurrentTimeline()
        if current is None or current.GetName() != timeline.GetName():
            raise ResolveError(f"timeline {timeline.GetName()!r} did not become the current one")

    def open_page(self, page: str) -> None:
        """Some calls fail on the page a render leaves Resolve on, so the page is read back."""
        if page not in PAGES:
            raise ValueError(f"unknown page {page!r}; Resolve has {', '.join(sorted(PAGES))}")
        require(self._resolve.OpenPage(page), f"open the {page} page")
        shown = self._resolve.GetCurrentPage()
        if shown != page:
            raise ResolveError(f"Resolve shows the {shown!r} page, not {page!r}")

    def save(self) -> None:
        """SaveProject saves whichever project is open, so the name is compared first."""
        project = self.project
        if not self._resolve.GetProjectManager().SaveProject():
            raise ResolveError(f"SaveProject failed for {project.GetName()!r}")

    def backup(self, label: str, stamp: str | None = None) -> Path:
        """Saves, then exports the project to a new .drp; ArchiveProject would crash Resolve."""
        part = _file_part(label)
        if not part:
            raise ValueError(f"the backup label {label!r} leaves nothing for a file name")
        directory = self._backup_dir if self._backup_dir is not None else load_config().backup_dir
        stamp = stamp if stamp is not None else time.strftime(COMPACT_FORMAT)
        name = f"{_file_part(self.project_name) or 'project'}_{part}_{_file_part(stamp)}"
        target = directory / f"{name}{BACKUP_SUFFIX}"
        if target.exists():
            raise ResolveError(f"backup target already exists: {target}")
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.save()
        manager = self._resolve.GetProjectManager()
        exported = manager.ExportProject(self.project_name, str(target), True)
        problem = "ExportProject refused it" if not exported else archive_problem(target)
        if problem:
            aside = _set_aside(target)
            kept = f"; the file was set aside as {aside}" if aside else ""
            raise ResolveError(f"the backup {target} is not usable: {problem}{kept}")
        logger.info("backup written: %s (%d bytes)", target, target.stat().st_size)
        return target

    def wait_until(
        self, done: Callable[[], bool], timeout_s: float, what: str, poll_s: float = 0.5
    ) -> None:
        """Polls until done() holds; gives up on a timeout, a stuck dialog or a blind check."""
        require_positive(timeout_s, "timeout_s")
        require_non_negative(poll_s, "poll_s")
        deadline = time.monotonic() + timeout_s
        streak = DialogStreak()
        while not done():
            if time.monotonic() > deadline:
                raise ResolveError(f"timed out after {timeout_s:.0f} s waiting for {what}")
            if streak.update(self._dialogs.is_open()):
                raise ResolveError(
                    f"a dialog is open in Resolve while waiting for {what}: dismiss it and rerun"
                )
            time.sleep(poll_s)
