# Editing and authoring OTIO as data

<!-- toc:start -->

## Contents

- What the module does
- What it refuses
- The module
- Authoring a file from scratch
- Checks that ran

<!-- toc:end -->

`otio_edit.py` changes the OTIO JSON that Resolve writes, or writes a new file, without touching Resolve. It is the edit-by-file route for cuts that the editing API does not offer. The Resolve-facing script that exports, edits, imports and compares is in `references/otio-roundtrip.md`. The Resolve measurements cited below come from the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10).

## What the module does

- `load(path)` and `save(data, path)`. `save` opens the file with mode `x`, so an existing file is never overwritten.
- `ripple_delete(data, start, end)` returns a deep copy without the record frames `[start, end)` on every track. Later items and markers move up by the cut length. A clip cut at its head gets its in-point advanced by the cut times its speed. A clip cut in the middle becomes two, and the second half gets a new `Link Group ID` shared by its tracks. A trailing gap is dropped, since Resolve never writes one.
- `pieces_after_cut(items, start, end)` is the same arithmetic over `(start, duration)` pairs read from the API. The round-trip script uses it as the plan.
- `authored_timeline(name, media, cuts, start=None)` builds V1 and A1 with the same cuts in the `Clip.2` shape.

## What it refuses

`ValueError`, with nothing edited, for: a file that is not an OTIO `Timeline`; a track child other than a clip or a gap (a transition, for one); a duration that is not a whole number of frames; markers on a track or on a clip, which the module does not move; a speed of 0 or below (a freeze or a reverse); a cut that lands between two source frames of a retimed clip; a cut that reaches past the longest track; `start` not below `end`.

## The module

Checked offline on 2026-10-19: `ruff` and `mypy --strict` pass, and the cases under "Checks that ran" hold. The module never touches Resolve and its output has not been imported into Resolve: UNTESTED as an import.

```python
"""Edits on the OTIO JSON that Resolve writes. No Resolve contact, so it runs and tests anywhere."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple

Json = dict[str, Any]
CLIPS = ("Clip.1", "Clip.2")
SUPPORTED = (*CLIPS, "Gap.1")


class Piece(NamedTuple):
    """An item as it should read after the cut, with the original it came from."""

    start: int
    duration: int
    origin: int
    skipped: int  # record frames cut off the head of the original; 0 when the head is intact


class Media(NamedTuple):
    path: str  # absolute and bare: the files that imported on Studio had no file:// prefix
    frames: int
    rate: float


class Cut(NamedTuple):
    name: str
    first: int  # in-point in media frames
    frames: int


class Start(NamedTuple):
    frame: int  # timeline.GetStartFrame(), never a remembered 86400 or 108000
    rate: float  # the timeline's rate, not the media's


def load(path: Path) -> Json:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not str(data.get("OTIO_SCHEMA", "")).startswith("Timeline."):
        raise ValueError(f"{path} is not an OTIO timeline")
    return data


def save(data: Json, path: Path) -> None:
    """Mode 'x' fails on an existing file, so a second run never overwrites the first."""
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)


def _length(child: Json) -> int:
    if child["OTIO_SCHEMA"] not in SUPPORTED:
        raise ValueError(f"{child['OTIO_SCHEMA']} on a track is not supported")
    frames = child["source_range"]["duration"]["value"]
    if frames != int(frames):
        raise ValueError(f"{child.get('name')!r} lasts {frames} frames, not a whole number")
    return int(frames)


def _speed(clip: Json) -> float:
    """Source frames used per record frame; Resolve writes a retime as a LinearTimeWarp effect."""
    for effect in clip.get("effects", []):
        if str(effect.get("OTIO_SCHEMA", "")).startswith("LinearTimeWarp"):
            if effect["time_scalar"] <= 0:
                raise ValueError(f"{clip.get('name')!r} plays backwards or frozen")
            return float(effect["time_scalar"])
    return 1.0


def _span(first: int, length: int, start: int, end: int) -> tuple[int, int, int]:
    """Of the item [first, first + length): frames kept before the cut [start, end), frames
    of it that precede what survives after the cut, and frames kept after the cut."""
    last = first + length
    return (
        max(0, min(last, start) - first),
        max(first, end) - first,
        max(0, last - max(first, end)),
    )


def pieces_after_cut(items: Sequence[tuple[int, int]], start: int, end: int) -> list[Piece]:
    """(start, duration) of items as the API reports them, mapped through the cut."""
    pieces: list[Piece] = []
    for origin, (first, length) in enumerate(items):
        head, skipped, tail = _span(first, length, start, end)
        if head:
            pieces.append(Piece(first, head, origin, 0))
        if tail:
            pieces.append(Piece(max(first, end) - (end - start), tail, origin, skipped))
    return pieces


class _Cutter:
    def __init__(self, start: int, end: int, free_link: int) -> None:
        self.start, self.end, self._free_link = start, end, free_link
        self._links: dict[int, int] = {}

    def track(self, track: Json) -> list[Json]:
        if track.get("markers"):
            raise ValueError(f"track {track.get('name')!r} carries markers; they are not moved")
        kept: list[Json] = []
        position = 0
        for child in track["children"]:
            length = _length(child)
            head, skipped, tail = _span(position, length, self.start, self.end)
            position += length
            if head and tail:
                second = copy.deepcopy(child)
                self._trim(second, skipped, tail)
                self._relink(second)
                self._trim(child, 0, head)
                kept += [child, second]
            elif head or tail:
                if (head or tail) < length:
                    self._trim(child, skipped if tail else 0, head or tail)
                kept.append(child)
        while kept and kept[-1]["OTIO_SCHEMA"] == "Gap.1":
            kept.pop()  # Resolve never writes a trailing gap
        return kept

    def markers(self, markers: list[Json]) -> list[Json]:
        """Markers inside the cut go with it; later ones move up by its length."""
        kept = []
        for marker in markers:
            at = marker["marked_range"]["start_time"]
            if at["value"] < self.start:
                kept.append(marker)
            elif at["value"] >= self.end:
                at["value"] -= self.end - self.start
                kept.append(marker)
        return kept

    @staticmethod
    def _trim(child: Json, skipped: int, length: int) -> None:
        """Keeps `length` frames that begin `skipped` record frames into the child."""
        if child.get("markers"):
            raise ValueError(f"{child.get('name')!r} carries markers; they are not moved")
        source = child["source_range"]
        if skipped and child["OTIO_SCHEMA"] in CLIPS:
            advance = skipped * _speed(child)
            if abs(advance - round(advance)) > 1e-6:  # 30 * 0.1 is 3.0000000000000004
                raise ValueError(f"the cut lands between source frames of {child.get('name')!r}")
            source["start_time"]["value"] += round(advance)
        source["duration"]["value"] = float(length)

    def _relink(self, clip: Json) -> None:
        """A split makes two clips from one; the second gets a link group shared by its tracks."""
        ids = clip.get("metadata", {}).get("Resolve_OTIO", {})
        if isinstance(ids.get("Link Group ID"), int):
            ids["Link Group ID"] = self._links.setdefault(
                ids["Link Group ID"], self._free_link + len(self._links)
            )


def ripple_delete(data: Json, start: int, end: int) -> Json:
    """A copy without record frames [start, end) on every track; later items and markers move up."""
    if not 0 <= start < end:
        raise ValueError(f"the cut needs 0 <= start < end, got {start} and {end}")
    edited = copy.deepcopy(data)
    stack = edited["tracks"]
    longest = max(sum(_length(c) for c in track["children"]) for track in stack["children"])
    if end > longest:
        raise ValueError(f"the cut ends at {end} but the longest track has {longest} frames")
    links = [
        c.get("metadata", {}).get("Resolve_OTIO", {}).get("Link Group ID", 0)
        for track in stack["children"]
        for c in track["children"]
    ]
    cutter = _Cutter(start, end, max(links, default=0) + 1)
    for track in stack["children"]:
        track["children"] = cutter.track(track)
    stack["markers"] = cutter.markers(stack.get("markers", []))
    return edited


def _time(frames: float, rate: float) -> Json:
    return {"OTIO_SCHEMA": "RationalTime.1", "rate": rate, "value": frames}


def _range(first: float, frames: float, rate: float) -> Json:
    return {
        "OTIO_SCHEMA": "TimeRange.1",
        "start_time": _time(first, rate),
        "duration": _time(frames, rate),
    }


def authored_timeline(
    name: str, media: Media, cuts: Sequence[Cut], start: Start | None = None
) -> Json:
    """V1 and A1 with the same cuts, in the Clip.2 shape that imported online."""
    if not cuts:
        raise ValueError("a timeline needs at least one cut")
    for cut in cuts:
        if cut.first < 0 or cut.frames < 1 or cut.first + cut.frames > media.frames:
            raise ValueError(
                f"cut {cut.name!r} does not fit the {media.frames} frames of the media"
            )

    def clip(cut: Cut) -> Json:
        reference = {
            "OTIO_SCHEMA": "ExternalReference.1",
            "target_url": media.path,
            "available_range": _range(0, media.frames, media.rate),
        }
        return {
            "OTIO_SCHEMA": "Clip.2",
            "name": cut.name,
            "source_range": _range(cut.first, cut.frames, media.rate),
            "active_media_reference_key": "DEFAULT_MEDIA",
            "media_references": {"DEFAULT_MEDIA": reference},
        }

    tracks = [
        {"OTIO_SCHEMA": "Track.1", "name": n, "kind": kind, "children": [clip(c) for c in cuts]}
        for n, kind in (("V1", "Video"), ("A1", "Audio"))
    ]
    stack = {"OTIO_SCHEMA": "Stack.1", "name": "tracks", "children": tracks}
    timeline: Json = {"OTIO_SCHEMA": "Timeline.1", "name": name, "tracks": stack}
    if start is not None:
        timeline["global_start_time"] = _time(start.frame, start.rate)
    return timeline
```

## Authoring a file from scratch

```python
media = Media("/abs/path/clip.mov", 2184, 30000 / 1001)  # path, frames in the file, its rate
cuts = [Cut("authored-a", 30, 60), Cut("authored-b", 300, 30), Cut("authored-c", 600, 60)]
save(authored_timeline("authored-clip2", media, cuts), Path("authored.otio"))
```

Called with the media path, rate and cuts of a sweep probe, the output equals, key for key, the file that probe wrote on every run (21 copies, one checksum), and Resolve imported that file online with audio on 2026-10-17. Its lengths were converted to the project rate on import (rules in `references/otio-roundtrip.md`). `Start(frame, rate)` adds `global_start_time`: pass `timeline.GetStartFrame()` and the rate of that timeline. Whether Resolve honours it for a generated file is UNTESTED.

## Checks that ran

All on 2026-10-19, offline, in a scratch folder outside the repository. The harness is not shipped; these cases are the specification if the module is ported into a project's tests.

- A per-frame oracle over 4000 random layouts of clips, gaps, retimes (0.5, 1, 2, 4) and markers. 3828 were cut and every frame of every track matched; 172 were refused at a fractional source frame. The input was never modified.
- The Resolve-written OTIO of the sweep cut at (20, 100): the retimed clip's in-point moved from 120 to 140 and 50 frames stayed. A cut at (10, 20) split the first clip and gave both tracks the same new link group. A cut over the marker dropped it. A cut of the last clip left no trailing gap.
- Refusals: `(5, 5)`, `(-1, 3)`, `(0, 10000)`, a transition, clip markers, a freeze, a speed of 0.7 at a cut that lands between source frames, a list instead of a timeline, an existing target on `save`.
- The generator against the file of that probe: equal.
- Not covered: an import. The structure of the edit (a trim, plus a split made from a copied clip) imported on 2026-10-17, with in-points 14, 44 and 119 for the planned 15, 45 and 120.
