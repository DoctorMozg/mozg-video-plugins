"""The project, its manager and the application object, as far as the sweep measured them."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from resolve_fakes.archive import DRP
from resolve_fakes.pool import FakePool
from resolve_fakes.render import FakeMediaStorage, FakeRenderApi, FakeUi
from resolve_fakes.timecodes import nominal_fps, to_frames
from resolve_fakes.timeline import (
    EXPORT_CDL,
    EXPORT_EDL,
    NORMALIZE_INDEPENDENT,
    NORMALIZE_RELATIVE,
    FakeClip,
    FakeTimeline,
)

if TYPE_CHECKING:
    from PIL import Image

# The pages OpenPage was called with in the capability sweep; each took and read back.
MEASURED_PAGES = ("edit", "color", "deliver")
MOUNTED_VOLUME = "/home/user/Videos"
# A vertical HLG project, which is what the sweep and the phone-footage reel ran on.
DEFAULT_SETTINGS: dict[str, Any] = {
    "timelineResolutionWidth": "1080",
    "timelineResolutionHeight": "1920",
    "timelineFrameRate": 30.0,
    "colorScienceMode": "davinciYRGBColorManagedv2",
    "isAutoColorManage": "0",
    "colorSpaceInput": "Rec.2100 HLG",
    "colorSpaceTimeline": "DaVinci WG/Intermediate",
    "colorSpaceOutput": "Rec.709 Gamma 2.2",
    "outputDRT": "DaVinci",
}
# The sandbox sweep of 2026-10-17: a new project is 1920x1080 at 24 fps. Its colour is not measured.
NEW_PROJECT_SETTINGS: dict[str, Any] = {
    **DEFAULT_SETTINGS,
    "timelineResolutionWidth": "1920",
    "timelineResolutionHeight": "1080",
    "timelineFrameRate": 24.0,
}
UNTITLED = "Untitled Project"


def as_api(fake: object) -> Any:  # noqa: ANN401
    """Hands a fake to code typed against Resolve's stubs, which describe native classes."""
    return fake


def project_at(rate: float, **settings: str) -> FakeProject:
    """A fake project at a frame rate; further settings replace the defaults one by one."""
    return FakeProject("p", {**DEFAULT_SETTINGS, "timelineFrameRate": rate, **settings})


class FakeProject(FakeRenderApi):
    def __init__(
        self,
        name: str,
        settings: dict[str, Any] | None = None,
        ui: FakeUi | None = None,
    ) -> None:
        merged = dict(DEFAULT_SETTINGS if settings is None else settings)
        size = (int(merged["timelineResolutionWidth"]), int(merged["timelineResolutionHeight"]))
        super().__init__(nominal_fps(float(merged["timelineFrameRate"])), size)
        self.name = name
        self.ui = ui if ui is not None else FakeUi()
        self.settings = merged
        self.pool = FakePool(self)
        self.timelines: list[FakeTimeline] = []
        self.current: FakeTimeline | None = None
        self.accepts_timeline = True
        # What a still shows, by timeline and frame from its start; pixel tests replace it.
        self.render: Callable[[FakeTimeline, int], Image.Image] = self._black_frame
        # What an export does to the file: "image" writes it, "nothing" answers True and writes
        # none, "empty" writes zero bytes.
        self.still_writes = "image"
        self.still_refused = False
        self.stills: list[Path] = []
        # The folder Resolve reads LUTs from, and the names (relative to it) its list held at
        # the last refresh.
        self.lut_root: Path | None = None
        self.known_luts: set[str] = set()
        # What the normaliser does: "apply" gives every item `normalise_gain`, "nothing" answers
        # True and changes none, "refuse" answers False.
        self.normalise = "apply"
        self.normalise_gain = 5.8

    def _black_frame(self, timeline: FakeTimeline, frame: int) -> Image.Image:
        from PIL import Image  # only the tests that save a still need Pillow

        return Image.new("RGB", self.size)

    def GetName(self) -> str:
        return self.name

    def RefreshLUTList(self) -> bool:
        root = self.lut_root
        self.known_luts = (
            set()
            if root is None
            else {p.relative_to(root).as_posix() for p in root.rglob("*.cube")}
        )
        return True

    def ExportCurrentFrameAsStill(self, path: str) -> bool:
        """Writes the frame under the playhead of the open timeline; an existing path is refused."""
        target, timeline = Path(path), self.current
        # Measured: the Deliver page, where a render leaves Resolve, answers False.
        if timeline is None or self.still_refused or target.exists() or self.ui.page == "deliver":
            return False
        frame = to_frames(timeline.timecode or timeline.GetStartTimecode(), self.fps)
        if self.still_writes == "image":
            self.render(timeline, frame - timeline.GetStartFrame()).save(target)
        elif self.still_writes == "empty":
            target.write_bytes(b"")
        self.stills.append(target)
        return True

    def GetSettings(self) -> dict[str, Any]:
        return dict(self.settings)

    def GetMediaPool(self) -> FakePool:
        return self.pool

    def GetTimelineCount(self) -> int:
        return len(self.timelines)

    def GetTimelineByIndex(self, index: int) -> FakeTimeline | None:
        return self.timelines[index - 1] if 1 <= index <= len(self.timelines) else None

    def SetCurrentTimeline(self, timeline: FakeTimeline) -> bool:
        if self.accepts_timeline:
            self.current = timeline
        return self.accepts_timeline

    def GetCurrentTimeline(self) -> FakeTimeline | None:
        return self.current


class FakeManager:
    """The project manager; `events` records the saves, loads, creations and exports in order.
    `projects` is the list Resolve shows: an open project that was never saved is not in it."""

    def __init__(self, projects: dict[str, FakeProject], current: str | None) -> None:
        self.projects = projects
        self.current = projects[current] if current else None
        self.events: list[str] = []
        self.save_ok = True
        self.export_ok = True
        self.export_writes = True
        self.export_bytes = DRP
        self.export_leaves_partial = False

    def GetCurrentProject(self) -> FakeProject | None:
        return self.current

    def SaveProject(self) -> bool:
        self.events.append("save")
        # Measured: a new project is listed only once it has been saved.
        if self.save_ok and self.current is not None:
            self.projects.setdefault(self.current.name, self.current)
        return self.save_ok

    def LoadProject(self, name: str) -> FakeProject | None:
        """Replaces the open project; one that was never saved is gone, as measured."""
        self.events.append(f"load {name}")
        project = self.projects.get(name)
        if project is not None:
            self.current = project
        return project

    def CreateProject(self, name: str) -> FakeProject | None:
        """Opens a new project in place of the open one; a listed name gives None."""
        self.events.append(f"create {name}")
        if name in self.projects:
            return None
        # The page belongs to Resolve, so the new project shares the one on screen.
        shown = self.current.ui if self.current is not None else None
        self.current = FakeProject(name, NEW_PROJECT_SETTINGS, ui=shown)
        return self.current

    def GetProjectListInCurrentFolder(self) -> list[str]:
        return list(self.projects)

    def ExportProject(self, name: str, path: str, with_stills: bool) -> bool:
        self.events.append("export")
        if self.export_writes and (self.export_ok or self.export_leaves_partial):
            Path(path).write_bytes(self.export_bytes)
        return self.export_ok


class FakeResolve:
    """The application object; the identity values default to what Studio 21.1.1.10 reported."""

    COMPOSITE_NORMAL = 0.0
    COMPOSITE_SOFTLIGHT = 17.0
    DYNAMIC_ZOOM_EASE_IN_AND_OUT = 3.0
    RETIME_OPTICAL_FLOW = 3.0
    # Speed Warp Better is 5 and Speed Warp Faster 6, as the real constants read.
    MOTION_EST_SPEED_WARP_BETTER = 5.0
    EXPORT_EDL = EXPORT_EDL
    EXPORT_CDL = EXPORT_CDL
    NORMALIZE_AUDIO_SET_LEVEL_RELATIVE = NORMALIZE_RELATIVE
    NORMALIZE_AUDIO_SET_LEVEL_INDEPENDENT = NORMALIZE_INDEPENDENT

    def __init__(
        self,
        manager: FakeManager,
        ui: FakeUi | None = None,
        *,
        product: str = "DaVinci Resolve Studio",
        build: str = "21.1.1.10",
        studio: bool = True,
        volumes: list[str] | None = None,
    ) -> None:
        self.manager = manager
        # The page is Resolve's, so the application and its open project read the same one.
        shared = manager.current.ui if manager.current is not None else FakeUi()
        self.ui = ui if ui is not None else shared
        self.product = product
        self.build = build
        self.studio = studio
        self.storage = FakeMediaStorage([MOUNTED_VOLUME] if volumes is None else volumes)

    def GetProductName(self) -> str:
        return self.product

    def GetVersionString(self) -> str:
        return self.build

    def IsStudio(self) -> bool:
        return self.studio

    def GetMediaStorage(self) -> FakeMediaStorage:
        return self.storage

    def OpenPage(self, pageName: str) -> bool:
        if pageName not in MEASURED_PAGES:
            raise AssertionError(f"the fake has not measured the page {pageName}")
        self.ui.page = pageName
        return True

    def GetCurrentPage(self) -> str:
        return self.ui.page

    def GetProjectManager(self) -> FakeManager:
        return self.manager


def untitled_resolve(saved: tuple[str, ...] = ()) -> FakeResolve:
    """Resolve just started: an empty Untitled Project that was never saved, beside `saved`."""
    listed = {name: FakeProject(name) for name in saved}
    manager = FakeManager(listed, None)
    manager.current = FakeProject(UNTITLED, NEW_PROJECT_SETTINGS)
    return FakeResolve(manager)


def make_resolve(project_name: str, bins: dict[str, dict[str, int]] | None = None) -> FakeResolve:
    """A project open in a Resolve whose root holds one bin per key, with clip frame counts."""
    ui = FakeUi()
    project = FakeProject(project_name, ui=ui)
    for bin_name, clips in (bins or {}).items():
        folder = project.pool.AddSubFolder(project.pool.root, bin_name)
        folder.clips = [FakeClip(name, frames) for name, frames in clips.items()]
    return FakeResolve(FakeManager({project_name: project}, project_name), ui)
