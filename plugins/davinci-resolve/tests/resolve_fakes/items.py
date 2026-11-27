"""A clip on a timeline and the node graph behind it, as far as the sweep measured them."""

from __future__ import annotations

import itertools
import json
import math
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from resolve_fakes.fusion import FakeComp
    from resolve_fakes.timeline import FakeClip, FakeTimeline

# The treatment keys a picture clip reports before anything is set on it; audio reports none.
PICTURE_TREATMENT_DEFAULTS: dict[str, Any] = {
    "DynamicZoomEnabled": False,
    "DynamicZoomEase": 0,
    "RetimeProcess": 0,
    "MotionEstimation": 0,
}


# Measured: an item's id is a UUID string that a hand move to another track keeps and
# DuplicateTimeline replaces (sandbox 2026-11-04). Each fake clip, a replacement too, gets its own.
UNIQUE_IDS = (str(uuid.UUID(int=number)) for number in itertools.count(1))


class StaleHandle(RuntimeError):
    """An item was used after Resolve replaced it; the real API answers such a call with None."""


class FakeItem:
    def __init__(
        self,
        timeline: FakeTimeline,
        kind: str,
        track: int,
        start: int,
        end: int,
        source: tuple[int, int],
        clip: str,
    ) -> None:
        self.timeline = timeline
        self.kind = kind
        self.track = track
        self.start = start
        self.end = end
        self.source = source
        self.clip = clip
        self.speed = 100.0
        self.props: dict[str, Any] = {}
        self.fades = {"FadeIn": 0, "FadeOut": 0}
        self.color = ""
        self.flags: list[str] = []
        self.name = clip
        self.enabled = True
        self.stale = False
        # Keys the item answers False to, and keys it answers True to without storing.
        # "LUT", "CDL", "Fades" and "Enabled" name those calls.
        self.refuse: set[str] = set()
        self.ignore: set[str] = set()
        # The Fusion composition of a title, and a switch to make its export fail.
        self.comp: FakeComp | None = None
        # Compositions ImportFusionComp added after the first.
        self.imported: list[FakeComp] = []
        self.export_ok = True
        # The node graph: one node, its LUT, and what SetCDL stored (None until it is called).
        self.nodes = 1
        self.lut = ""
        self.cdl: dict[str, Any] | None = None
        # Local colour versions by name; what a new version starts from is not measured, so the
        # LUT and the CDL above stay shared by all of them.
        self.versions = ["Version 1"]
        self.version = "Version 1"
        self.unique_id = next(UNIQUE_IDS)
        # A channel mapping set on the item itself; None leaves it with its pool clip's.
        self.channel_mapping: str | None = None
        # Calls the fake answers that no sweep measured, for a test to see; each is a live check.
        self.untested: list[str] = []

    def copy_to(self, timeline: FakeTimeline, source: tuple[int, int] | None = None) -> FakeItem:
        """The same item on another timeline, or a replacement of itself after a speed change."""
        twin = FakeItem(
            timeline, self.kind, self.track, self.start, self.end, source or self.source, self.clip
        )
        twin.speed = self.speed
        twin.props, twin.fades = dict(self.props), dict(self.fades)
        twin.color, twin.flags, twin.name = self.color, list(self.flags), self.name
        twin.enabled, twin.channel_mapping = self.enabled, self.channel_mapping
        twin.refuse, twin.ignore = set(self.refuse), set(self.ignore)
        twin.comp, twin.export_ok = self.comp, self.export_ok
        twin.nodes, twin.lut, twin.cdl = self.nodes, self.lut, self.cdl
        return twin

    def check_live(self) -> None:
        if self.stale:
            raise StaleHandle(f"{self.name} was replaced by a speed change")

    def GetType(self) -> str:
        self.check_live()
        if self.kind == "subtitle":
            # The recipes note says "generator" on the free edition; the spelling here is unknown.
            raise AssertionError("not measured: GetType of a subtitle item")
        return self.kind.title()

    def GetName(self) -> str:
        self.check_live()
        return self.name

    def GetUniqueId(self) -> str:
        """Measured: a UUID string (sandbox 2026-11-04)."""
        self.check_live()
        return self.unique_id

    def GetMediaPoolItem(self) -> FakeClip | None:
        """Measured: it answers on audio items (sandbox 2026-11-04). The fake gives the pool clip of
        the name the item was placed with and cannot tell two clips of one name apart."""
        from resolve_fakes.timeline import FakeClip

        self.check_live()
        folders, found = [self.timeline.project.pool.root], []
        while folders:
            folder = folders.pop()
            folders += folder.children
            found += [c for c in folder.clips if isinstance(c, FakeClip) and c.name == self.clip]
        if len(found) > 1:
            raise AssertionError(f"not modelled: {len(found)} pool clips named {self.clip!r}")
        return found[0] if found else None

    def GetLinkedItems(self) -> list[FakeItem]:
        """Measured: an item appended as audio only or as video only links to nothing (sandbox
        2026-11-04). What a picture appended with its sound answers is UNTESTED."""
        self.check_live()
        partners = [
            other
            for group in self.timeline.linked
            if any(member is self for member in group)
            for other in group
            if other is not self
        ]
        if partners:
            self.untested.append("GetLinkedItems of an item linked to another")
        return partners

    def SetSourceAudioChannelMapping(self, mapping: str) -> bool:
        """Measured: JSON text is taken and read back; text that is no JSON, or an empty object,
        answers False and leaves the mapping alone (sandbox sweep)."""
        self.check_live()
        try:
            parsed = json.loads(mapping)
        except ValueError:
            return False
        if not parsed:
            return False
        self.channel_mapping = mapping
        return True

    def GetSourceAudioChannelMapping(self) -> str:
        """A mapping set on the item reads back (sandbox sweep); what an item without one of its own
        answers is UNTESTED, and the fake gives its pool clip's."""
        self.check_live()
        if self.channel_mapping is not None:
            return self.channel_mapping
        self.untested.append("GetSourceAudioChannelMapping of an item without its own")
        clip = self.GetMediaPoolItem()
        return "" if clip is None else clip.GetAudioMapping()

    def SetName(self, name: str) -> bool:
        self.check_live()
        self.name = name
        return True

    def GetStart(self, subframePrecision: bool = False) -> float:
        self.check_live()
        return float(self.start)

    def GetEnd(self, subframePrecision: bool = False) -> float:
        self.check_live()
        return float(self.end)

    def GetDuration(self, subframePrecision: bool = False) -> float:
        self.check_live()
        return float(self.end - self.start)

    def GetSourceStartFrame(self) -> int:
        """Measured: an audio item counts timeline frames here, not samples (sandbox 2026-11-04)."""
        self.check_live()
        return self.source[0]

    def GetSourceEndFrame(self) -> int:
        self.check_live()
        return self.source[1]

    def GetSpeed(self) -> dict[str, float]:
        self.check_live()
        return {"Percentage": self.speed}

    def SetSpeed(self, options: dict[str, float]) -> bool:
        """Keeps the timeline length and stretches the source range; a freeze holds the last one."""
        self.check_live()
        if self.timeline.ignore_speed:
            return True
        percent = float(options["Percentage"])
        first, last = self.source
        length = self.end - self.start
        if percent == 0:
            source = (last - 1, last - 1)
        else:
            consumed = math.floor(length * percent / 100 + 0.5)
            source = (first, first + consumed - self.timeline.end_shortfall)
        fresh = self.copy_to(self.timeline, source)
        fresh.speed = percent
        self.timeline.replace(self, fresh)
        self.stale = True
        return True

    def SetProperties(self, properties: dict[str, Any]) -> bool:
        self.check_live()
        if self.refuse & set(properties):
            return False
        self.props.update({k: v for k, v in properties.items() if k not in self.ignore})
        return True

    def GetProperties(self) -> dict[str, Any]:
        self.check_live()
        picture = PICTURE_TREATMENT_DEFAULTS if self.kind == "video" else {}
        return {"AudioVolume": 0.0, **picture, **self.props}

    def SetFades(self, fades: dict[str, int]) -> bool:
        """Measured on an audio item: both ends alike (9/9) and one end alone (24/0), which held
        after DuplicateTimeline and a save. Two lengths, neither 0, ran on a video item alone."""
        self.check_live()
        lengths = (fades.get("FadeIn", 0), fades.get("FadeOut", 0))
        if self.kind == "audio" and 0 not in lengths and lengths[0] != lengths[1]:
            self.untested.append(f"SetFades {fades} on an audio item")
        if "Fades" in self.refuse:
            return False
        if "Fades" not in self.ignore:
            self.fades.update(fades)
        return True

    def GetFades(self) -> dict[str, int]:
        self.check_live()
        return dict(self.fades)

    def SetClipColor(self, color: str) -> bool:
        self.check_live()
        self.color = color
        return True

    def GetClipColor(self) -> str:
        self.check_live()
        return self.color

    def SetClipEnabled(self, enabled: bool) -> bool:
        """Measured on an audio item: False read back False and the item rendered silent. That the
        call answers True was not recorded (UNTESTED)."""
        self.check_live()
        if "Enabled" in self.refuse:
            return False
        if "Enabled" not in self.ignore:
            self.enabled = enabled
        return True

    def GetClipEnabled(self) -> bool:
        self.check_live()
        return self.enabled

    def AddFlag(self, color: str) -> bool:
        self.check_live()
        self.flags.append(color)
        return True

    def AddVersion(self, name: str, version_type: int) -> bool:
        """A local version of a new name becomes the current one."""
        self.check_live()
        if version_type != 0 or name in self.versions:
            return False
        self.versions.append(name)
        self.version = name
        return True

    def GetVersionNameList(self, version_type: int) -> list[str]:
        self.check_live()
        return list(self.versions) if version_type == 0 else []

    def GetCurrentVersion(self) -> dict[str, Any]:
        self.check_live()
        return {"versionName": self.version, "versionType": 0}

    def GetNodeGraph(self, layer_index: int | None = None) -> FakeGraph:
        self.check_live()
        return FakeGraph(self)

    def SetCDL(self, cdl: Mapping[str, Any]) -> bool:
        """Node 1 and three numbers per group are taken; another node or fewer are refused."""
        self.check_live()
        if "CDL" in self.refuse or int(cdl["NodeIndex"]) not in range(1, self.nodes + 1):
            return False
        if any(len(str(cdl[key]).split()) != 3 for key in ("Slope", "Offset", "Power")):
            return False
        if "CDL" not in self.ignore:
            self.cdl = dict(cdl)
        return True

    def GetFusionCompCount(self) -> int:
        self.check_live()
        return (0 if self.comp is None else 1) + len(self.imported)

    def GetFusionCompByIndex(self, index: int) -> FakeComp | None:
        self.check_live()
        comps = [] if self.comp is None else [self.comp]
        comps += self.imported
        return comps[index - 1] if 1 <= index <= len(comps) else None

    def ImportFusionComp(self, path: str) -> FakeComp | None:
        """Adds the composition of a file to the item and makes it the one in use."""
        from resolve_fakes.fusion import FakeComp

        self.check_live()
        comp = FakeComp.from_text(Path(path).read_text(encoding="utf-8"))
        if comp is not None:
            self.imported.append(comp)
        return comp

    def ExportFusionComp(self, path: str, index: int) -> bool:
        """Writes a stand-in file; Resolve would overwrite one, which the tools never ask for."""
        self.check_live()
        if self.comp is None or index != 1 or not self.export_ok:
            return False
        Path(path).write_text("comp")
        return True

    def AddTransition(self, options: dict[str, Any]) -> FakeItem | None:
        """A transition is an item of its own on the track, centred on the cut at the item's end."""
        self.check_live()
        duration = int(options["duration"])
        place = (options.get("position"), options.get("alignment"))
        # Centred on the cut at the end of a picture (the dissolves), or a fade that lies wholly
        # inside the item at its start or its end (a still's fades, sandbox 2026-11-06).
        starts = {
            ("end", "center"): self.end - duration // 2,
            ("start", "right"): self.start,
            ("end", "left"): self.end - duration,
        }
        if place not in starts:
            return None
        start = starts[place]
        transition = FakeItem(
            self.timeline,
            "transition",
            self.track,
            start,
            start + duration,
            (0, 0),
            str(options["type"]),
        )
        self.timeline.add(transition)
        return transition


class FakeGraph:
    """The node graph of one item; a LUT must be in Resolve's list, which a refresh refills."""

    def __init__(self, item: FakeItem) -> None:
        self._item = item

    def GetNumNodes(self) -> int:
        self._item.check_live()
        return self._item.nodes

    def SetLUT(self, node_index: int, lut_path: str) -> bool:
        """An empty path clears the node; an unlisted path is refused and the node stays."""
        item = self._item
        item.check_live()
        known = item.timeline.project.known_luts
        if node_index not in range(1, item.nodes + 1) or "LUT" in item.refuse:
            return False
        if lut_path and lut_path not in known:
            return False
        if "LUT" not in item.ignore:
            item.lut = lut_path
        return True

    def GetLUT(self, node_index: int) -> str:
        self._item.check_live()
        if node_index not in range(1, self._item.nodes + 1):
            raise AssertionError(
                f"GetLUT({node_index}) on {self._item.nodes} node(s): "
                "what Resolve answers is not measured"
            )
        return self._item.lut
