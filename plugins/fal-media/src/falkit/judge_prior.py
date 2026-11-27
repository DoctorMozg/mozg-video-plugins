"""The prior of a take: the law, steps and likely failures the judge writes before it answers.
Source: PhyMetric (NeurIPS 2026), where a plausibility question asked alone fell to about chance."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.judge_motion import CONTACT_KEY
from falkit.judge_sheet import Sheet
from falkit.plan_motion import ShownMotion
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import one_line, quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

FIXED_SIZES_PATH = PLUGIN_ROOT / "data" / "fixed_sizes.json"
SIZES_SCHEMA_VERSION = 1
PRIOR_KEY = "prior"
# The railings, doors and steps in view, against which `scale_everyday` sizes what stands near.
ARCHITECTURE_FIELD = "architecture"
PRIOR_FIELDS = ("law", "sequence", "failures", ARCHITECTURE_FIELD)
# Asked only where the sheet asks whether a touch comes before its effect.
CONTACT_FIELD = "contact"
_SIZE_KEYS = ("name", "size", "quote", "source", "url", "fetched_on")
_EXAMPLE = (
    f'"{PRIOR_KEY}": {{"law": "the cup falls once the hand lets go of it", '
    '"sequence": ["the hand opens", "the cup drops", "it hits the floor and stops"], '
    '"failures": ["the cup floats", "the cup passes through the hand"], '
    f'"{ARCHITECTURE_FIELD}": ["the railing behind her, its top 1.07 m up, at her depth"]'
)


class FixedSizesError(FalError):
    """The fixed sizes' data file breaks a rule of its own format."""


@dataclass(frozen=True)
class FixedSize:
    """The usual size of a fixed part of a place, as a building standard sets it."""

    name: str
    size: str
    source: str
    url: str
    fetched_on: date

    def as_document(self) -> dict[str, object]:
        return {
            "name": self.name,
            "size": self.size,
            "source": self.source,
            "url": self.url,
            "fetched_on": self.fetched_on.isoformat(),
        }


class _SizesReader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, FixedSizesError)

    def sizes(self, document: object) -> tuple[FixedSize, ...]:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "decided_on", "what", "sizes"))
        version = top["schema_version"]
        if not is_whole(version) or version != SIZES_SCHEMA_VERSION:
            raise self.failure(
                "schema_version", f"must be {SIZES_SCHEMA_VERSION}, got {quoted(version)}"
            )
        self.require_day(top, "decided_on", "the file")
        self.require_text(top, "what", "the file")
        rows = top["sizes"]
        if not isinstance(rows, list) or not rows:
            raise self.failure("sizes", f"must be a list of sizes, got {quoted(rows)}")
        return tuple(self._size(row, f"sizes[{index}]") for index, row in enumerate(rows))

    def _size(self, raw: object, where: str) -> FixedSize:
        body = self.as_object(raw, where)
        self.require_keys(body, where, _SIZE_KEYS)
        self.require_text(body, "quote", where)
        return FixedSize(
            name=self.require_text(body, "name", where),
            size=self.require_text(body, "size", where),
            source=self.require_text(body, "source", where),
            url=self.require_url(body, "url", where),
            fetched_on=self.require_day(body, "fetched_on", where),
        )


def read_fixed_sizes(document: object, origin: str = "fixed sizes data") -> tuple[FixedSize, ...]:
    return _SizesReader(origin).sizes(document)


def load_fixed_sizes(path: Path = FIXED_SIZES_PATH) -> tuple[FixedSize, ...]:
    try:
        document = read_json_file(path, "fixed sizes data")
    except (StrictJsonError, OSError) as error:
        LOG.warning("fixed sizes data %s cannot be read: %s", path, error)
        raise FixedSizesError(str(error)) from error
    return read_fixed_sizes(document, str(path))


@lru_cache(maxsize=1)
def shipped_fixed_sizes() -> tuple[FixedSize, ...]:
    """The sizes that came with the plugin, read once per process."""
    return load_fixed_sizes()


@dataclass(frozen=True)
class Prior:
    """What the take should show by physics, written by the judge before its answers."""

    law: str
    sequence: tuple[str, ...]
    failures: tuple[str, ...]
    # Empty when no fixed part of a known size is in view.
    architecture: tuple[str, ...]
    # The cell or large frame where the touch is first seen, or the judge's word that none is.
    contact: str | None = None

    def as_document(self) -> dict[str, object]:
        found: dict[str, object] = {
            "law": self.law,
            "sequence": list(self.sequence),
            "failures": list(self.failures),
            ARCHITECTURE_FIELD: list(self.architecture),
        }
        if self.contact is not None:
            found[CONTACT_FIELD] = self.contact
        return found


def fields_of(sheet: Sheet) -> tuple[str, ...]:
    """The fields the prior of this sheet holds: the contact frame where the touch is asked."""
    asks_contact = any(question.key == CONTACT_KEY for question in sheet.questions)
    return (*PRIOR_FIELDS, CONTACT_FIELD) if asks_contact else PRIOR_FIELDS


def _motion_of(sheet: Sheet) -> ShownMotion | None:
    shows = sheet.step.shows
    return None if shows is None else shows.motion


def _motion_line(motion: ShownMotion | None) -> str:
    said = (
        ()
        if motion is None
        else (("start", motion.start_state), ("action", motion.action), ("end", motion.end_state))
    )
    parts = [f"{name}: {one_line(value)}" for name, value in said if value is not None]
    if not parts:
        return "  the plan gives no motion for the take: work from the prompt alone"
    return f"  the plan's motion: {'; '.join(parts)}"


def prior_lines(sheet: Sheet) -> list[str]:
    """The block of a take's sheet that asks for the prior; a picture's sheet has none."""
    if sheet.layout is None:
        return []
    contact = CONTACT_FIELD in fields_of(sheet)
    lines = [
        "prior: before the questions, write what the take must show by physics, from the prompt "
        f'and the plan\'s motion; give it first in the answer, as "{PRIOR_KEY}"',
        _motion_line(_motion_of(sheet)),
        "  law: the physical law that governs the action, in one sentence",
        "  sequence: what happens, in order, as a list of short steps",
        "  failures: what a video generator is likely to get wrong in this action, as a list, each "
        "a fault a frame can show",
        f"  {ARCHITECTURE_FIELD}: the fixed parts of the place in view whose size a building "
        "standard sets, each with that size and what stands at its depth, as a list; [] when none "
        "is in view. Usual sizes:",
        *(f"    {size.name}: {size.size} ({size.source})" for size in shipped_fixed_sizes()),
    ]
    if contact:
        lines.append(
            "  contact: the frame where what strikes, pushes or throws first touches the thing it "
            "acts on, cited as a cell or a large frame such as I1.2, or none when no frame shows "
            "the touch"
        )
    example = _EXAMPLE + (', "contact": "I1.2"}' if contact else "}")
    lines += [
        "  then answer each question against the prior: a step the take skips, or a listed failure "
        "it shows, fails the question that asks about it",
        f"  for example {example}",
    ]
    return lines


def prior_document(sheet: Sheet) -> dict[str, object] | None:
    """What the prior block asks for, for the JSON sheet; None on a picture's sheet."""
    if sheet.layout is None:
        return None
    motion = _motion_of(sheet)
    return {
        "key": PRIOR_KEY,
        "fields": list(fields_of(sheet)),
        "motion": None if motion is None else motion.as_dict(),
        "fixed_sizes": [size.as_document() for size in shipped_fixed_sizes()],
    }


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _texts(value: object, *, may_be_empty: bool = False) -> tuple[str, ...] | None:
    """A list of texts, each with something in it; None for anything else."""
    if not isinstance(value, list) or not (value or may_be_empty):
        return None
    found = tuple(text for text in (_text(each) for each in value) if text is not None)
    return found if len(found) == len(value) else None


def prior_notes(sheet: Sheet, raw: object) -> list[str]:
    """What the prior leaves out or carries beyond the sheet's fields, which refuses nothing."""
    if sheet.layout is None or not isinstance(raw, Mapping):
        return []
    fields = fields_of(sheet)
    notes = []
    extra = sorted(str(key) for key in raw if key not in fields)
    if extra:
        notes.append(f"{PRIOR_KEY} has fields nobody reads, ignored: {', '.join(extra)}")
    if CONTACT_FIELD in fields and _text(raw.get(CONTACT_FIELD)) is None:
        notes.append(
            f"{PRIOR_KEY}.{CONTACT_FIELD} is left out, read as no frame where the touch is "
            "first seen"
        )
    return notes


def read_prior(sheet: Sheet, raw: object) -> tuple[Prior | None, list[str]]:
    """The prior as the judge wrote it, and every problem with it."""
    if sheet.layout is None:
        return None, [f"{PRIOR_KEY} is for a take: a picture has none, leave it out"]
    fields = fields_of(sheet)
    if not isinstance(raw, Mapping):
        return None, [f"{PRIOR_KEY} must be an object with {', '.join(fields)}, got {quoted(raw)}"]
    problems = []
    law = _text(raw.get("law"))
    if law is None:
        problems.append(f"{PRIOR_KEY}.law is needed: one sentence that names the law of the action")
    sequence = _texts(raw.get("sequence"))
    if sequence is None:
        problems.append(
            f"{PRIOR_KEY}.sequence is needed: a list of the steps, in order, each a text"
        )
    failures = _texts(raw.get("failures"))
    if failures is None:
        problems.append(
            f"{PRIOR_KEY}.failures is needed: a list of the faults a generator is likely to make, "
            "each a text"
        )
    architecture = _texts(raw.get(ARCHITECTURE_FIELD), may_be_empty=True)
    if architecture is None:
        problems.append(
            f"{PRIOR_KEY}.{ARCHITECTURE_FIELD} is needed: a list of the fixed parts in view with "
            "their sizes, each a text, or [] when none is in view"
        )
    # The contact frame only locates a fault for the reader; a verdict stands without it.
    contact = _text(raw.get(CONTACT_FIELD)) if CONTACT_FIELD in fields else None
    if problems or law is None or sequence is None or failures is None or architecture is None:
        return None, problems
    LOG.debug("the prior of %s names %d step(s)", sheet.step.id, len(sequence))
    return Prior(law, sequence, failures, architecture, contact), []
