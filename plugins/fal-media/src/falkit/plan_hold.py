"""The requests a judged output holds: each takes by `@ref:` a picture, or cuts from a fetched
take (`@tail:`, `@part:`, `@frame:`), whose file has an open finding."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Final

from falkit.journal_rows import Row
from falkit.media_links import fetched_source
from falkit.plan_input import dependencies_in, references_in
from falkit.plan_status import PlanStatus, StepStatus, Take
from falkit.qc_record import FileQc, file_qc
from falkit.text import quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

# The QC of the file with these bytes; a test hands in its own so no file or journal is needed.
QcReader = Callable[[Path, str], FileQc]


@dataclass(frozen=True)
class Hold:
    """A request held by an output it takes: the request that made it, its file and the finding."""

    step_id: str
    source: str
    file: str
    code: str

    @property
    def reason(self) -> str:
        return f"held by {Path(self.file).name}: {self.code}"


NO_HOLDS: Final[Mapping[str, Hold]] = MappingProxyType({})


def _fetched_picture(status: PlanStatus, step_id: str, image: int | None) -> tuple[str, str] | None:
    """The path and sha256 of the file `@ref:` of this request gives, if it is a fetched picture."""
    item = status.status_of(step_id)
    if item is None or item.step.kind != "image" or item.chosen is None:
        return None
    # `@ref:` gives the links of the fetched files that have one, so the one numbered is taken.
    linked = [file for file in item.chosen.entry.files if _has_url(file)]
    if len(linked) < (image or 1):
        return None
    file = linked[(image or 1) - 1]
    path, sha256 = file.get("path"), file.get("sha256")
    if isinstance(path, str) and path and is_sha256(sha256):
        return path, str(sha256)
    return None


def _has_url(file: Mapping[str, object]) -> bool:
    url = file.get("url")
    return isinstance(url, str) and bool(url)


def _sources_in(step_input: Mapping[str, object]) -> tuple[tuple[str, bool, int | None], ...]:
    """Each request the input takes output of, in order, whether by `@ref:` or by a cut, and
    the picture number of an `@ref:`."""
    by_ref = {ref.path for ref in references_in(step_input)}
    return tuple(
        (each.target, each.path in by_ref, each.image) for each in dependencies_in(step_input)
    )


def holds_of(status: PlanStatus, qc_of: QcReader) -> Mapping[str, Hold]:
    """Every request held now, by id, with the first output of its input that holds it. A request
    that fixes a picture is not held by that picture's own findings."""
    if not isinstance(status, PlanStatus):
        raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
    holding: dict[tuple[str, bool, int | None], tuple[str, str] | None] = {}
    found: dict[str, Hold] = {}
    for item in status.steps:
        for taken in _sources_in(item.step.input):
            # An edit exists to repair the findings of the picture it starts from.
            if taken[0] == item.step.fixes:
                continue
            if taken not in holding:
                holding[taken] = _holding(status, *taken, qc_of)
            held = holding[taken]
            if held is not None:
                found[item.step.id] = Hold(item.step.id, taken[0], *held)
                break
    if found:
        LOG.info("held until a finding is decided: %s", ", ".join(found))
    return MappingProxyType(found)


def _holding(
    status: PlanStatus, step_id: str, by_ref: bool, image: int | None, qc_of: QcReader
) -> tuple[str, str] | None:
    """The file taken and the code of the finding that holds what takes it, if any."""
    if by_ref:
        fetched = _fetched_picture(status, step_id, image)
    else:
        # A cut comes from the fetched file the media are cut from, whatever kind it is.
        source = status.sources.get(step_id)
        fetched = None if source is None else (source.path, source.sha256)
    if fetched is None:
        return None
    path, sha256 = fetched
    record = qc_of(Path(path), sha256).held_by
    if record is None:
        return None
    LOG.info("%s: %s holds what takes it (%s, %s)", step_id, record.code, record.severity, path)
    return path, record.code


def journal_qc(rows: Iterable[Row]) -> QcReader:
    """Reads the QC of each file from the judge records beside it and these journal rows."""
    kept = tuple(rows)

    def read(file: Path, sha256: str) -> FileQc:
        return file_qc(file, sha256, kept)

    return read


def mark_held(status: PlanStatus, qc_of: QcReader) -> PlanStatus:
    """The status with each take that a finding holds marked, so that the request stands on a take
    the cut can use, as the ledger export marks it; the files other requests cut from follow."""
    if not isinstance(status, PlanStatus):
        raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
    steps = tuple(_marked(item, qc_of) for item in status.steps)
    sources = dict(status.sources)
    for before, after in zip(status.steps, steps, strict=True):
        if after is before or after.chosen is before.chosen:
            continue
        source = None if after.chosen is None else fetched_source(after.chosen.entry)
        if source is None:
            sources.pop(after.step.id, None)
        else:
            sources[after.step.id] = source
    return replace(status, steps=steps, sources=sources)


def _marked(item: StepStatus, qc_of: QcReader) -> StepStatus:
    # With one take there is nothing to choose between.
    if len(item.takes) < 2:
        return item
    return replace(
        item, takes=tuple(replace(take, held=_is_held(take, qc_of)) for take in item.takes)
    )


def _is_held(take: Take, qc_of: QcReader) -> bool:
    for record in take.entry.files:
        path, sha256 = record.get("path"), record.get("sha256")
        if isinstance(path, str) and is_sha256(sha256) and qc_of(Path(path), str(sha256)).held_by:
            LOG.info("%s: take %s is held by a finding", path, take.entry.tool_use_id)
            return True
    return False
