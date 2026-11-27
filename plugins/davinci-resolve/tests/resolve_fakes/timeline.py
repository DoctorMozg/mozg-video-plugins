"""A timeline with its tracks, items and markers, and the media pool items that stand for them."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from resolve_fakes.fusion import FakeComp
from resolve_fakes.items import FakeItem
from resolve_fakes.timecodes import nominal_fps, to_frames, to_timecode

if TYPE_CHECKING:
    from resolve_fakes.pool import FakeFolder
    from resolve_fakes.project import FakeProject

# What Resolve 21.1.1 lists for NormalizeAudioLevel, as read from a timeline.
NORMALISE_MODES = (
    "Sample Peak Program",
    "True Peak",
    "ITU-R BS.1770-1",
    "ITU-R BS.1770-4",
    "ATSC A/85",
    "EBU R128",
    "OP-59",
    "TR-B32",
    "AGCOM 219/09/CSP",
    "Netflix",
    "YouTube",
    "Disney - 2.0",
    "Disney - 5.1+",
    "TencentVideo",
)
# Two enums that share the number, as the real ones do.
EXPORT_EDL = 2.0
EXPORT_CDL = 2.0
NORMALIZE_RELATIVE = 1.0
NORMALIZE_INDEPENDENT = 0.0
# A title inserted without marks lasts five seconds.
DEFAULT_TITLE_SECONDS = 5
# A still appended with no marks lasted 120 frames at 24 fps (sandbox 2026-11-06).
DEFAULT_STILL_SECONDS = 5
IDENTITY_CDL: dict[str, Any] = {
    "Slope": "1 1 1",
    "Offset": "0 0 0",
    "Power": "1 1 1",
    "Saturation": 1.0,
}
# A timeline's own format; it takes effect once useCustomSettings is "1".
CUSTOM_KEY = "useCustomSettings"
RATE_KEY = "timelineFrameRate"
FORMAT_KEYS = ("timelineResolutionWidth", "timelineResolutionHeight", RATE_KEY)
# UNTESTED, a recording stub: the 21.1.1 stub lists these names. Whether a timeline of custom
# settings takes one and reads it back as set is a live check.
SCALING_KEY = "timelineInputResMismatchBehavior"
SCALINGS = ("centerCrop", "scaleToFit", "scaleToCrop", "stretch")
UNSET_MAPPING = '{"track_mapping": {}}'


def _six(values: str) -> str:
    return " ".join(f"{float(value):.6f}" for value in values.split())


class FakeTimeline:
    def __init__(self, name: str, folder: FakeFolder, project: FakeProject) -> None:
        self.name = name
        self.folder = folder
        self.project = project
        self.pool_item = FakeTimelineClip(self)
        self.marks: tuple[int, int] | None = None
        self.items: list[FakeItem] = []
        # Measured on a new timeline (sandbox sweep): one video track, one audio track and no
        # subtitle track.
        self.tracks = {"video": 1, "audio": 1, "subtitle": 0}
        # Measured on 21.1.1.10: A1 of a new timeline reads stereo, and a track added without a
        # subtype reads mono.
        self.audio_subtypes: dict[int, str] = {1: "stereo"}
        self.custom = False
        self.format: dict[str, Any] = {}
        self.track_names: dict[tuple[str, int], str] = {}
        self.markers: dict[int, dict[str, Any]] = {}
        self.linked: list[list[FakeItem]] = []
        self.timecode = ""
        # A speed change that is answered True and then does nothing.
        self.ignore_speed = False
        # Frames by which a retimed clip reports its source end short (Resolve does it at 300%).
        self.end_shortfall = 0

    @property
    def fps(self) -> int:
        """The own rate once set, else the project's: a 30 fps timeline in a 24 fps project starts
        at 108000 (sandbox sweep)."""
        rate = self.format.get(RATE_KEY)
        return self.project.fps if rate is None else nominal_fps(rate)

    def SetSetting(self, key: str, value: str) -> bool:
        """The flow of probe_kit.new_timeline (custom "1", width, height, rate, all True); with a
        clip the size still changes and the rate answers False (sandbox sweep)."""
        if key == CUSTOM_KEY and value == "1" and not self.items:
            self.custom = True
            return True
        if key == SCALING_KEY and value in SCALINGS and self.custom and not self.items:
            self.format[key] = value
            return True
        if key not in FORMAT_KEYS or not self.custom:
            raise AssertionError(f"not measured: SetSetting({key!r}, {value!r}) on this timeline")
        if key == RATE_KEY:
            if self.items:
                return False
            self.format[key] = float(value)
        else:
            self.format[key] = str(value)
        return True

    def GetSetting(self, key: str) -> Any:  # noqa: ANN401
        """The size as text and the rate as a float, as read back; a new timeline inherits the
        project's (sandbox sweep)."""
        if key == SCALING_KEY and key in self.format:
            return self.format[key]
        if key not in FORMAT_KEYS:
            raise AssertionError(f"not measured: GetSetting({key!r}) on a timeline")
        return self.format.get(key, self.project.settings[key])

    def GetName(self) -> str:
        return self.name

    def SetName(self, name: str) -> bool:
        self.name = name
        return True

    def GetStartFrame(self) -> int:
        """A timeline starts at 01:00:00:00, which is 3600 seconds of frames in."""
        return 3600 * self.fps

    def GetEndFrame(self) -> int:
        return max((item.end for item in self.items), default=self.GetStartFrame())

    def GetStartTimecode(self) -> str:
        return "01:00:00:00"

    def SetCurrentTimecode(self, timecode: str) -> bool:
        self.timecode = timecode
        return True

    def GetCurrentTimecode(self) -> str:
        """A fresh timeline has its playhead at the start; a move reads back at once."""
        return self.timecode or self.GetStartTimecode()

    def AddTrack(self, track_type: str, sub_type: str | None = None) -> bool:
        """Measured: a subtype is kept and read back as given, and an audio track added without one
        reads mono (sandbox 2026-11-04)."""
        self.tracks[track_type] += 1
        if track_type == "audio" and sub_type is not None:
            self.audio_subtypes[self.tracks["audio"]] = sub_type
        return True

    def GetTrackSubType(self, track_type: str, index: int) -> str:
        if track_type != "audio" or not 1 <= index <= self.tracks["audio"]:
            raise AssertionError(f"not measured: GetTrackSubType({track_type!r}, {index})")
        return self.audio_subtypes.get(index, "mono")

    def GetTrackCount(self, track_type: str) -> int:
        return self.tracks[track_type]

    def SetTrackName(self, track_type: str, index: int, name: str) -> bool:
        if not 1 <= index <= self.tracks[track_type]:
            return False
        self.track_names[(track_type, index)] = name
        return True

    def GetItemListInTrack(self, track_type: str, index: int) -> list[FakeItem]:
        if not 1 <= index <= self.tracks[track_type]:
            if track_type == "subtitle":
                raise AssertionError(
                    "not measured: GetItemListInTrack of a subtitle track that is absent"
                )
            # Measured: a track that does not exist answers None, though the stub promises a list.
            return None  # type: ignore[return-value]
        kinds = {
            "video": {"video", "transition"},
            "audio": {"audio"},
            "subtitle": {"subtitle"},
        }[track_type]
        found = [i for i in self.items if i.kind in kinds and i.track == index]
        return sorted(found, key=lambda item: item.start)

    def SetClipsLinked(self, items: list[FakeItem], linked: bool) -> bool:
        if linked:
            self.linked.append(list(items))
        return True

    def AddMarker(
        self,
        frame: int,
        color: str,
        name: str,
        note: str,
        duration: int,
        custom: str | None = None,
    ) -> bool:
        if frame < 0 or frame in self.markers:
            return False
        self.markers[frame] = {"color": color, "name": name, "note": note, "duration": duration}
        return True

    def GetMarkers(self) -> dict[int, dict[str, Any]]:
        return dict(self.markers)

    def SetMarkInOut(self, mark_in: int, mark_out: int) -> bool:
        self.marks = (mark_in, mark_out)
        return True

    def ClearMarkInOut(self) -> bool:
        self.marks = None
        return True

    def GetMediaPoolItem(self) -> FakeTimelineClip:
        return self.pool_item

    def GetNormalizeAudioModes(self) -> list[str]:
        return list(NORMALISE_MODES)

    def NormalizeAudioLevel(self, items: list[FakeItem], options: dict[str, Any]) -> bool:
        """Relative True Peak gives every item one new gain; on a timeline that is not open it
        answers True and does nothing."""
        wanted = {
            "normalizationMode": "True Peak",
            "targetLevel": -1.5,
            "setLevelMode": NORMALIZE_RELATIVE,
        }
        if options != wanted:
            raise AssertionError(f"the fake knows only {wanted}, got {options}")
        behaviour = self.project.normalise
        if behaviour == "apply" and self.project.current is self:
            for item in items:
                item.props["AudioVolume"] = self.project.normalise_gain
        return behaviour != "refuse"

    def Export(self, file_name: str, export_type: float, export_subtype: float) -> bool:
        """Only an EDL with colour decisions is known; an existing file is refused."""
        target = Path(file_name)
        if (export_type, export_subtype) != (EXPORT_EDL, EXPORT_CDL) or target.exists():
            return False
        target.write_text(self._edl())
        return True

    def _edl(self) -> str:
        """The first video track only, one event per clip, each with ASC lines at six decimals."""
        lines = [f"TITLE: {self.name}", "FCM: NON-DROP FRAME", ""]
        clips = [i for i in self.GetItemListInTrack("video", 1) if i.kind == "video"]
        for number, item in enumerate(clips, start=1):
            cdl = item.cdl or IDENTITY_CDL
            first, last = (to_timecode(frame, self.fps) for frame in item.source)
            record = f"{to_timecode(item.start, self.fps)} {to_timecode(item.end, self.fps)}"
            lines += [
                f"{number:03d}  AX       V     C        {first} {last} {record}  ",
                "*ASC_SOP "
                + "".join(f"({_six(cdl[key])})" for key in ("Slope", "Offset", "Power")),
                f"*ASC_SAT {float(cdl['Saturation']):.6f}",
                "",
            ]
        return "\n".join(lines)

    def DuplicateTimeline(self, name: str) -> FakeTimeline:
        """Items, links, markers, track names and subtypes come along, each item under a new id
        (measured); a clashing name opens a dialog."""
        copy = self.project.pool.new_timeline(name, self.folder, make_current=False)
        copy.tracks, copy.track_names = dict(self.tracks), dict(self.track_names)
        copy.audio_subtypes = dict(self.audio_subtypes)
        copy.markers = {frame: dict(mark) for frame, mark in self.markers.items()}
        twins = {id(item): item.copy_to(copy) for item in self.items}
        copy.items = [twins[id(item)] for item in self.items]
        copy.linked = [[twins[id(item)] for item in group] for group in self.linked]
        return copy

    def InsertFusionTitleIntoTimeline(self, title: str) -> FakeItem | None:
        """Lands on V1 at the playhead of the open timeline; marks, when set, give its length."""
        first, last = self.marks or (0, DEFAULT_TITLE_SECONDS * self.fps - 1)
        start = to_frames(self.timecode or self.GetStartTimecode(), self.fps)
        length = last - first + 1
        if (
            self.project.current is not self
            or title != "Text+"
            or self.overlaps("video", 1, start, start + length)
        ):
            return None
        item = FakeItem(self, "video", 1, start, start + length, (0, length), title)
        item.comp = FakeComp()
        self.add(item)
        return item

    def add(self, item: FakeItem) -> None:
        self.items.append(item)

    def replace(self, old: FakeItem, new: FakeItem) -> None:
        self.items[self.items.index(old)] = new

    def overlaps(self, kind: str, track: int, start: int, end: int) -> bool:
        return any(
            i.kind == kind and i.track == track and i.start < end and start < i.end
            for i in self.items
        )


@dataclass(frozen=True)
class VideoFile:
    """What Resolve reads from a video file; a test registers one per path before the import."""

    frames: int
    fps: float
    sound: bool = True
    # A picture file: its length on a timeline is set with marks on the pool item, and a clip
    # appended without them lasts DEFAULT_STILL_SECONDS.
    still: bool = False


class SubtitleCue(NamedTuple):
    """One cue of an SRT file, in seconds from its start."""

    start_s: float
    end_s: float
    text: str


class FakeClip:
    def __init__(
        self,
        name: str,
        frames: int,
        path: str | None = None,
        *,
        video: VideoFile | None = None,
        cues: tuple[SubtitleCue, ...] | None = None,
    ) -> None:
        self.name = name
        self.frames = frames
        # Where the file came from; only a clip the fake imported itself knows it.
        self.path = path
        self.video = video
        self.cues = cues
        # UNTESTED: the text an unset mapping reads; a mapping set on the pool clip reads back.
        self.audio_mapping = UNSET_MAPPING
        self.marks: tuple[int, int] | None = None

    def GetName(self) -> str:
        return self.name

    def SetMarkInOut(self, mark_in: int, mark_out: int, mark_type: str | None = None) -> bool:
        self.marks = (mark_in, mark_out)
        return True

    def ClearMarkInOut(self, mark_type: str | None = None) -> bool:
        self.marks = None
        return True

    def GetAudioMapping(self) -> str:
        return self.audio_mapping

    def SetAudioMapping(self, mapping: str) -> bool:
        """Measured: JSON text is taken, read back and heard on an item placed afterwards."""
        try:
            json.loads(mapping)
        except ValueError:
            return False
        self.audio_mapping = mapping
        return True

    def GetClipProperty(self, key: str) -> str | float:
        """A video answers Type, Frames as text, FPS as a float and File Path; an SRT item only
        Type, named without the extension (sandbox sweep)."""
        if key == "File Path" and self.path is not None:
            return self.path
        if self.cues is not None:
            return self._read(key, {"Type": "Subtitle"})
        if self.video is not None:
            sound = self.video.sound
            kind = "Still" if self.video.still else "Video + Audio" if sound else "Video"
            return self._read(
                key,
                {
                    "Type": kind,
                    "Frames": str(self.video.frames),
                    "FPS": self.video.fps,
                },
            )
        if key != "Type":
            raise KeyError(key)
        return "Video + Audio" if self.name.endswith(".mov") else "Audio"

    @staticmethod
    def _read(key: str, known: dict[str, str | float]) -> str | float:
        if key not in known:
            raise KeyError(key)
        return known[key]


class FakeTimelineClip:
    """The media pool item of a timeline: what a nested timeline is appended from."""

    def __init__(self, timeline: FakeTimeline) -> None:
        self.timeline = timeline

    @property
    def name(self) -> str:
        return self.timeline.name

    @property
    def frames(self) -> int:
        return self.timeline.GetEndFrame() - self.timeline.GetStartFrame()

    def GetName(self) -> str:
        return self.name

    def GetClipProperty(self, key: str) -> str:
        if key != "Type":
            raise KeyError(key)
        return "Timeline"
