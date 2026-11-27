"""Colour decisions read back from an EDL export, the one place that shows what SetCDL stored."""

from __future__ import annotations

import logging
import math
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError, require

if TYPE_CHECKING:
    from DaVinciResolveScript import CDL, Timeline

    from dvrkit.session import ResolveSession

logger = logging.getLogger("dvrkit.cdl_edl")

Rgb = tuple[float, float, float]
# Resolve writes six decimals, so a value that came back is only comparable to that precision.
DECIMALS = 6
MATCH_TOLERANCE = 1e-6
_SOP = re.compile(r"\s*\*ASC_SOP\s*\(([^()]*)\)\s*\(([^()]*)\)\s*\(([^()]*)\)\s*")
_SAT = re.compile(r"\s*\*ASC_SAT\s+(\S+)\s*")


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _finite(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"{token!r} is not finite")
    return value


def _triple(text: str, line: int) -> Rgb:
    tokens = text.split()
    if len(tokens) != 3:
        raise ValueError(f"EDL line {line}: expected three numbers, got {text!r}")
    try:
        red, green, blue = (_finite(token) for token in tokens)
    except ValueError as error:
        raise ValueError(f"EDL line {line}: {text!r} is not three finite numbers") from error
    return red, green, blue


def _spaced(values: Sequence[float]) -> str:
    return " ".join(f"{value:.{DECIMALS}f}" for value in values)


@dataclass(frozen=True)
class Cdl:
    """Slope, offset and power per channel plus saturation, as one node of a clip carries them."""

    slope: Rgb = (1.0, 1.0, 1.0)
    offset: Rgb = (0.0, 0.0, 0.0)
    power: Rgb = (1.0, 1.0, 1.0)
    saturation: float = 1.0

    def __post_init__(self) -> None:
        # A NaN would compare as "no difference" with anything, which blinds every check.
        for name, triple in (("slope", self.slope), ("offset", self.offset), ("power", self.power)):
            if (
                not isinstance(triple, tuple)
                or len(triple) != 3
                or not all(_is_finite_number(value) for value in triple)
            ):
                raise ValueError(f"{name} must be a tuple of three finite numbers, got {triple!r}")
        if not _is_finite_number(self.saturation):
            raise ValueError(f"saturation must be a finite number, got {self.saturation!r}")

    @classmethod
    def shifted_by(cls, offset: float) -> Cdl:
        """One offset on all three channels and nothing else: an exposure change on a log
        timeline such as DaVinci Intermediate."""
        return cls(offset=(offset, offset, offset))

    def as_resolve(self, node_index: int) -> CDL:
        if not isinstance(node_index, int) or isinstance(node_index, bool) or node_index < 1:
            raise ValueError(f"node_index counts from 1, got {node_index!r}")
        return {
            "NodeIndex": node_index,
            "Slope": _spaced(self.slope),
            "Offset": _spaced(self.offset),
            "Power": _spaced(self.power),
            "Saturation": self.saturation,
        }

    def differences(self, other: Cdl) -> list[str]:
        """What differs beyond the precision an EDL carries; empty for the same decision."""
        if not isinstance(other, Cdl):
            raise ValueError(f"differences compares with another Cdl, got {other!r}")
        pairs = (
            ("slope", self.slope, other.slope),
            ("offset", self.offset, other.offset),
            ("power", self.power, other.power),
            ("saturation", (self.saturation,), (other.saturation,)),
        )
        return [
            f"{name} {_spaced(mine)} against {_spaced(theirs)}"
            for name, mine, theirs in pairs
            if any(abs(a - b) > MATCH_TOLERANCE for a, b in zip(mine, theirs, strict=True))
        ]


def parse_edl(text: str) -> list[Cdl]:
    """The colour decision of every event, in listed order; a half-written pair is an error."""
    if not isinstance(text, str):
        raise ValueError(f"the EDL must be text, got {type(text).__name__}")
    found: list[Cdl] = []
    pending: tuple[Rgb, Rgb, Rgb] | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        sop, sat = _SOP.fullmatch(line), _SAT.fullmatch(line)
        if sop:
            if pending is not None:
                raise ValueError(
                    f"EDL line {number}: an ASC_SOP follows another with no ASC_SAT between"
                )
            pending = (
                _triple(sop.group(1), number),
                _triple(sop.group(2), number),
                _triple(sop.group(3), number),
            )
        elif sat:
            if pending is None:
                raise ValueError(f"EDL line {number}: an ASC_SAT with no ASC_SOP before it")
            try:
                saturation = _finite(sat.group(1))
            except ValueError as error:
                raise ValueError(
                    f"EDL line {number}: {sat.group(1)!r} is not a finite number"
                ) from error
            found.append(Cdl(*pending, saturation))
            pending = None
    if pending is not None:
        raise ValueError("the EDL ends on an ASC_SOP with no ASC_SAT")
    return found


def _read_export(target: Path, timeline_name: str) -> str:
    if not target.is_file():
        raise ResolveError(
            f"Resolve answered the EDL export of {timeline_name!r} but wrote no file"
        )
    try:
        # Clip names in a comment line need not be valid UTF-8, and no decision lives there.
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise ResolveError(f"the EDL of {timeline_name!r} could not be read: {error}") from error
    if not text.strip():
        raise ResolveError(
            f"Resolve answered the EDL export of {timeline_name!r} but wrote an empty file"
        )
    return text


class CdlReader:
    """Exports a timeline as an EDL into a scratch folder and reads its colour decisions."""

    def __init__(self, session: ResolveSession) -> None:
        self._session = session

    def read(self, timeline: Timeline) -> list[Cdl]:
        """One entry per clip of the first video track, in timeline order; the open timeline
        stays open (measured)."""
        if timeline is None:
            raise ValueError("read needs a timeline, got None")
        name = timeline.GetName()
        resolve = self._session.resolve
        with tempfile.TemporaryDirectory(prefix="cdl-edl-") as folder:
            target = Path(folder) / "colour.edl"
            # The export refuses an existing file, so the scratch folder holds nothing else.
            require(
                timeline.Export(str(target), resolve.EXPORT_EDL, resolve.EXPORT_CDL),
                f"export the EDL of {name!r}",
            )
            text = _read_export(target, name)
        try:
            decisions = parse_edl(text)
        except ValueError as error:
            logger.error("the EDL of %r could not be read: %s", name, error)
            raise ResolveError(f"the EDL of {name!r} could not be read: {error}") from error
        logger.info("%d colour decisions read from %r", len(decisions), name)
        return decisions
