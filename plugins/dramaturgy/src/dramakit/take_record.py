"""The takes a ledger export records for the shots of a package: the file kept for each shot,
what it shows at the out point of a window, and the stretches of it that may be cut."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final, TypeVar, cast

from dramakit.contract_schema import bundled_contract
from dramakit.errors import DramaError
from dramakit.jsondata import as_list, as_number, as_text
from dramakit.package_takes import Take
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

CONTRACT: Final = "generation-ledger"
# A take with no probe has no frame length, so an out point may lie this far from its frame.
_UNPROBED_FRAME_S: Final = 0.05
# A file with many breaks is mended in rounds; the first three say what is wrong with it.
_SHOWN_BREAKS: Final = 3

T = TypeVar("T")


class LedgerExportError(DramaError):
    """A ledger export cannot be read or breaks its contract; the message says where."""


@dataclass(frozen=True)
class Span:
    """A stretch of a take that may be cut into the film, and who set it: scan, judge or user."""

    from_s: float
    to_s: float
    source: str


@dataclass(frozen=True)
class Observation:
    """What a take shows at one out point: the contract's `observation` object as written."""

    at_s: float
    frame: Mapping[str, object]


@dataclass(frozen=True)
class KeptTake:
    """The file the user kept for a shot. A list the export leaves out is None, unlike ()."""

    shot_id: str
    request: str | None
    path: str
    sha256: str
    length_s: float | None
    frame_s: float | None
    verdict: str | None
    observed: tuple[Observation, ...] | None
    usable: tuple[Span, ...] | None
    impacts: tuple[float, ...] | None

    def observed_at(self, at_s: float) -> Observation | None:
        """What the take shows at this second: the nearest observation within a frame of it."""
        slack = _UNPROBED_FRAME_S if self.frame_s is None else self.frame_s
        near = [each for each in self.observed or () if abs(each.at_s - at_s) <= slack]
        return min(near, key=lambda each: abs(each.at_s - at_s), default=None)


class TakeRecord:
    """The kept takes of one ledger export, by the id of the shot each was made for."""

    def __init__(self, ledger_id: str, takes: Mapping[str, KeptTake]) -> None:
        self.ledger_id = ledger_id
        self.takes: Mapping[str, KeptTake] = MappingProxyType(dict(takes))

    def kept(self, shot_id: str) -> KeptTake | None:
        return self.takes.get(shot_id)

    def end_of(self, take: Take) -> Observation | None:
        """What a window's take shows at the window's out point; a reuse reads its owner's file."""
        if not isinstance(take, Take):
            raise ValueError(f"take must be a Take, got {take!r}")
        kept = self.takes.get(take.owner.id)
        found = None if kept is None else kept.observed_at(take.out_s)
        LOG.debug(
            "%s: %s at %.3f s of the take of %s", take.shot.id, found, take.out_s, take.owner.id
        )
        return found


def read_take_record(path: Path) -> TakeRecord:
    """Reads the file `falkit ledger export` writes, held to the generation-ledger contract."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    try:
        document = read_json_file(path, "the ledger export")
    except (StrictJsonError, OSError) as error:
        raise LedgerExportError(str(error)) from error
    breaks = bundled_contract(CONTRACT).validate(document)
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        more = len(breaks) - _SHOWN_BREAKS
        raise LedgerExportError(
            f"the ledger export {path} breaks the {CONTRACT} contract: {shown}"
            + (f"; and {more} more" if more > 0 else "")
        )
    # The contract makes the document an object, with every member below of its stated type.
    found = _takes(cast(dict[str, object], document))
    LOG.info("ledger export %s: %d shot(s) with a kept take", path, len(found.takes))
    return found


def _takes(document: dict[str, object]) -> TakeRecord:
    takes: dict[str, KeptTake] = {}
    for entry in _objects(document["entries"]):
        links = entry.get("links")
        shot_id = links.get("shot_id") if isinstance(links, dict) else None
        if not isinstance(shot_id, str):
            continue
        request = entry.get("step_id")
        for file in _objects(entry.get("files", [])):
            if file.get("kept") is not True:
                continue
            if shot_id in takes:
                raise LedgerExportError(
                    f"shot {shot_id} has two kept files, {takes[shot_id].path} and "
                    f"{file['path']}, and the contract allows one"
                )
            takes[shot_id] = _kept(shot_id, request if isinstance(request, str) else None, file)
    return TakeRecord(as_text(document["ledger_id"], "ledger_id"), takes)


def _objects(value: object) -> list[dict[str, object]]:
    return [item for item in as_list(value, "a list of the export") if isinstance(item, dict)]


def _listed(
    file: dict[str, object], key: str, read: Callable[[dict[str, object]], T]
) -> tuple[T, ...] | None:
    return None if key not in file else tuple(read(each) for each in _objects(file[key]))


def _kept(shot_id: str, request: str | None, file: dict[str, object]) -> KeptTake:
    probe = file.get("probe")
    probed = probe if isinstance(probe, dict) else {}
    length = probed.get("duration_s")
    length_s = None if length is None else as_number(length, "probe.duration_s")
    frames = probed.get("frames")
    frame_s = None
    if length_s and isinstance(frames, int) and frames > 0:
        frame_s = length_s / frames
    review = file.get("review")
    return KeptTake(
        shot_id=shot_id,
        request=request,
        path=as_text(file["path"], "path"),
        sha256=as_text(file["sha256"], "sha256"),
        length_s=length_s,
        frame_s=frame_s,
        verdict=as_text(review["verdict"], "review.verdict") if isinstance(review, dict) else None,
        observed=_listed(file, "observed", _observation),
        usable=_listed(file, "usable", _span),
        impacts=_listed(file, "impacts", lambda each: as_number(each["at_s"], "impacts.at_s")),
    )


def _observation(found: dict[str, object]) -> Observation:
    return Observation(as_number(found["at_s"], "observed.at_s"), MappingProxyType(found))


def _span(found: dict[str, object]) -> Span:
    seconds = as_number(found["from_s"], "usable.from_s"), as_number(found["to_s"], "usable.to_s")
    return Span(*seconds, as_text(found["source"], "usable.source"))
