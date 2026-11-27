"""The clip inventory of a brief: `dvr-probe --json` output or a list of paths, read as clips."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Set
from dataclasses import asdict, dataclass
from pathlib import PurePath
from typing import NamedTuple

from dramakit.errors import DramaError
from dramakit.fields import Fields
from dramakit.footage_source import source_text
from dramakit.package import Clip
from dramakit.strict_json import loads_strict
from dramakit.text import clipped
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

FORMAT_PROBE = "dvr-probe"
FORMAT_LIST = "plain list"

# The contract's ids are at most this long and start with a letter or a digit.
MAX_ID = 128
_NOT_ID_CHARS = re.compile(r"[^A-Za-z0-9_.-]+")
_NOTE_LIMIT = 200

_NOT_FOOTAGE = {"image": "a still picture", "audio": "sound only", "none": "no picture or sound"}
_LIST_REASON = "a plain list carries no duration; probe the file with `dvr-probe --json`"


@dataclass(frozen=True)
class LeftOut:
    """A file that did not become a clip, with the reason."""

    file: str
    reason: str


@dataclass(frozen=True)
class Inventory:
    """The clips of an inventory in the shape of the package, and the files left out of them."""

    format: str
    clips: tuple[Clip, ...]
    not_probed: tuple[LeftOut, ...]
    not_footage: tuple[LeftOut, ...]


def read_inventory(text: str) -> Inventory:
    """The inventory in `text`: `dvr-probe --json` output when it opens a JSON object or list,
    otherwise one path to a line, where blank lines and lines starting with # are skipped.
    """
    body = source_text(text)
    is_json = body.lstrip().startswith(("{", "["))
    inventory = _from_probe(body) if is_json else _from_list(body)
    LOG.info(
        "read an inventory (%s): %d clips, %d not probed, %d not footage",
        inventory.format,
        len(inventory.clips),
        len(inventory.not_probed),
        len(inventory.not_footage),
    )
    return inventory


def clip_record(clip: Clip) -> dict[str, object]:
    """The clip as the `footage` list of the package writes it: what is unset is left out."""
    return {name: value for name, value in asdict(clip).items() if value not in (None, ())}


def inventory_dict(inventory: Inventory, source: str) -> dict[str, object]:
    require_text(source, "source")
    return {
        "source": source,
        "format": inventory.format,
        "footage": [clip_record(clip) for clip in inventory.clips],
        "not_probed": [asdict(each) for each in inventory.not_probed],
        "not_footage": [asdict(each) for each in inventory.not_footage],
    }


class _Facts(NamedTuple):
    kind: str
    duration_s: float | None
    fps: float | None
    has_audio: bool


class _Video(NamedTuple):
    duration_s: float | None
    fps: float | None


class _Entry(NamedTuple):
    path: str
    facts: _Facts | None
    notes: tuple[str, ...]


def free_id(base: str, taken: Set[str]) -> str:
    """`base` when no clip has it, else the first of `base-2`, `base-3` and so on that is free."""
    if not base or len(base) > MAX_ID:
        raise ValueError(f"an id is 1 to {MAX_ID} characters, got {len(base)}")
    found, number = base, 1
    while found in taken:
        number += 1
        tail = f"-{number}"
        found = base[: MAX_ID - len(tail)] + tail
    return found


class _Ids:
    """One id for each file: its stem spelled as an id, and numbered when two files clash."""

    def __init__(self) -> None:
        self._taken: set[str] = set()

    def give(self, file: str) -> str:
        base = _NOT_ID_CHARS.sub("-", PurePath(file).stem).strip("-_.")[:MAX_ID] or "clip"
        found = free_id(base, self._taken)
        self._taken.add(found)
        return found


def _from_list(body: str) -> Inventory:
    lines = (line.strip() for line in body.splitlines())
    files = list(dict.fromkeys(line for line in lines if line and not line.startswith("#")))
    if not files:
        raise DramaError("the inventory lists no files")
    return Inventory(FORMAT_LIST, (), tuple(LeftOut(file, _LIST_REASON) for file in files), ())


def _from_probe(body: str) -> Inventory:
    entries = _distinct(_probe_entries(body))
    if not entries:
        raise DramaError("the inventory lists no files")
    ids = _Ids()
    clips: list[Clip] = []
    not_probed: list[LeftOut] = []
    not_footage: list[LeftOut] = []
    for entry in entries:
        facts = entry.facts
        if facts is None:
            not_probed.append(LeftOut(entry.path, _unprobed(entry.notes)))
        elif facts.kind != "video":
            reason = _NOT_FOOTAGE.get(facts.kind, f"a file of kind {facts.kind!r}")
            not_footage.append(LeftOut(entry.path, reason))
        elif facts.duration_s is None:
            not_probed.append(LeftOut(entry.path, "the probe found no duration"))
        else:
            clips.append(_clip(ids.give(entry.path), entry.path, facts.duration_s, facts))
    return Inventory(FORMAT_PROBE, tuple(clips), tuple(not_probed), tuple(not_footage))


def _clip(clip_id: str, file: str, duration_s: float, facts: _Facts) -> Clip:
    # The container tags are left behind on purpose: phone clips keep their GPS position there.
    return Clip(
        id=clip_id,
        file=file,
        duration_s=round(duration_s, 3),
        fps=None if facts.fps is None else round(facts.fps, 3),
        has_audio=facts.has_audio,
    )


def _unprobed(notes: tuple[str, ...]) -> str:
    if not notes:
        return "the probe gave no facts for the file"
    return "not probed: " + "; ".join(clipped(note, _NOTE_LIMIT) for note in notes)


def _distinct(entries: Iterable[_Entry]) -> list[_Entry]:
    """The entries with a path listed twice kept once, where it was first listed."""
    first: dict[str, _Entry] = {}
    for entry in entries:
        first.setdefault(entry.path, entry)
    return list(first.values())


def _probe_entries(body: str) -> tuple[_Entry, ...]:
    try:
        document = Fields(loads_strict(body), "")
        if not document.has("files"):
            raise DramaError("it has no `files` list")
        return document.items("files", _read_entry)
    except (ValueError, DramaError) as error:
        raise DramaError(
            f"the inventory is not the output of `dvr-probe --json`: {error}"
        ) from error


def _read_entry(entry: Fields) -> _Entry:
    return _Entry(
        path=entry.text("path"),
        facts=entry.maybe_item("facts", _read_facts),
        notes=entry.items("findings", lambda finding: finding.text("message")),
    )


def _read_facts(facts: Fields) -> _Facts:
    video = facts.maybe_item("video", _read_video)
    return _Facts(
        kind=facts.text("kind"),
        duration_s=_first_positive(
            facts.maybe_number("duration_s"), video.duration_s if video else None
        ),
        fps=video.fps if video else None,
        has_audio=facts.has("audio"),
    )


def _read_video(video: Fields) -> _Video:
    return _Video(
        duration_s=video.maybe_number("duration_s"),
        fps=_first_positive(
            video.maybe_item("avg_frame_rate", _rate), video.maybe_item("r_frame_rate", _rate)
        ),
    )


def _rate(rate: Fields) -> float | None:
    return rate.maybe_number("value")


def _first_positive(*values: float | None) -> float | None:
    return next((value for value in values if value is not None and value > 0), None)
