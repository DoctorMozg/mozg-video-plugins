"""The media pool: bins of clips, and how clips are placed on the open timeline."""

from __future__ import annotations

import os
import wave
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from resolve_fakes.items import FakeItem
from resolve_fakes.placement import MeasuredPlacer, parse_srt
from resolve_fakes.timeline import FakeClip, FakeTimeline, FakeTimelineClip, VideoFile

if TYPE_CHECKING:
    from resolve_fakes.project import FakeProject


class FakeFolder:
    def __init__(self, name: str) -> None:
        self.name = name
        self.clips: list[FakeClip | FakeTimelineClip] = []
        self.children: list[FakeFolder] = []

    def GetName(self) -> str:
        return self.name

    def GetClipList(self) -> list[FakeClip | FakeTimelineClip]:
        return list(self.clips)

    def GetSubFolderList(self) -> list[FakeFolder]:
        return list(self.children)


class FakePool:
    def __init__(self, project: FakeProject) -> None:
        self.project = project
        self.root = FakeFolder("Master")
        self.current = self.root
        # Lets a test misconfigure an item the moment it is placed.
        self.on_new_item: Callable[[FakeItem], None] | None = None
        # False skips a clip that overlaps or has no track; True places as the sweep measured
        # (see placement.py), the picture with its sound and an overlap trimmed.
        self.measured_placement = False
        # The video files a test lets Resolve read, by absolute path.
        self.files: dict[str, VideoFile] = {}
        # Paths Resolve takes for non-media and skips without a word.
        self.unreadable: set[str] = set()
        # Resolve may answer an import in an order of its own; True reverses the asked one.
        self.reverse_imports = False

    def GetRootFolder(self) -> FakeFolder:
        return self.root

    def GetCurrentFolder(self) -> FakeFolder:
        return self.current

    def SetCurrentFolder(self, folder: FakeFolder) -> bool:
        self.current = folder
        return True

    def AddSubFolder(self, parent: FakeFolder, name: str) -> FakeFolder:
        child = FakeFolder(name)
        parent.children.append(child)
        return child

    def new_timeline(self, name: str, folder: FakeFolder, make_current: bool) -> FakeTimeline:
        """A duplicate name opens a blocking dialog in Resolve, so here it stops the test."""
        if any(t.name == name for t in self.project.timelines):
            raise AssertionError(f"duplicate timeline name {name!r} opens a dialog")
        timeline = FakeTimeline(name, folder, self.project)
        self.project.timelines.append(timeline)
        folder.clips.append(timeline.pool_item)
        if make_current:
            self.project.current = timeline
        return timeline

    def CreateEmptyTimeline(self, name: str) -> FakeTimeline:
        return self.new_timeline(name, self.current, make_current=True)

    def ImportMedia(self, paths: list[str]) -> list[FakeClip]:
        """Clips land in the open bin under their file names; a relative path, a missing file or
        non-media answers nothing and says nothing (ledger media-pool-import-empty-list)."""
        imported = [clip for clip in map(self._import, paths) if clip is not None]
        if self.reverse_imports:
            imported.reverse()
        self.current.clips.extend(imported)
        return imported

    def _import(self, path: str) -> FakeClip | None:
        suffix = Path(path).suffix.lower()
        if suffix not in (".wav", ".srt") and path not in self.files:
            raise AssertionError(
                f"the fake imports only WAV files, SRT files and the video files a test "
                f"registers, got {path}"
            )
        if path in self.unreadable or not os.path.isabs(path) or not Path(path).is_file():
            return None
        if suffix == ".srt":
            cues = parse_srt(Path(path).read_text(encoding="utf-8"))
            if not cues:
                raise AssertionError(f"not measured: an SRT file without cues: {path}")
            return FakeClip(Path(path).stem, 0, cues=cues)
        if suffix == ".wav":
            return FakeClip(Path(path).name, self._wav_frames(path), path)
        video = self.files[path]
        return FakeClip(Path(path).name, video.frames, path, video=video)

    def _wav_frames(self, path: str) -> int:
        try:
            with wave.open(path, "rb") as source:
                frames, rate = source.getnframes(), source.getframerate()
        except wave.Error as error:
            raise AssertionError(f"the fake reads PCM WAV files only: {path}: {error}") from error
        return round(frames * self.project.fps / rate)

    def AppendToTimeline(self, infos: list[dict[str, Any] | FakeClip]) -> list[FakeItem]:
        """Places clips at their record frames. By default one that overlaps or has no track is
        skipped; with `measured_placement` the clips land as `MeasuredPlacer` describes."""
        timeline = self.project.current
        if timeline is None:
            return []
        notify = self.on_new_item or (lambda item: None)
        placer = MeasuredPlacer(timeline, notify)
        placed: list[FakeItem] = []
        for info in infos:
            if isinstance(info, FakeClip) or self.measured_placement:
                placed += placer.append(info)
            else:
                placed += self._skipping(timeline, info, notify)
        return placed

    @staticmethod
    def _skipping(
        timeline: FakeTimeline, info: dict[str, Any], notify: Callable[[FakeItem], None]
    ) -> list[FakeItem]:
        clip: FakeClip = info["mediaPoolItem"]
        kind = "video" if info.get("mediaType") == 1 else "audio"
        track = int(info.get("trackIndex", 1))
        first = int(info.get("startFrame", 0))
        last = int(info.get("endFrame", first + clip.frames))
        start = int(info["recordFrame"])
        length = last - first
        if track > timeline.tracks[kind] or timeline.overlaps(kind, track, start, start + length):
            return []
        item = FakeItem(timeline, kind, track, start, start + length, (first, last), clip.name)
        timeline.add(item)
        notify(item)
        return [item]
