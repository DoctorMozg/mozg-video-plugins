"""The values a verification is made of: findings, claim verdicts, what is measured, the verdict."""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from dvrkit.cli_io import PATH_LIMIT
from dvrkit.deliver import Loudness
from dvrkit.errors import ResolveError
from dvrkit.mp4_boxes import Mp4Layout
from dvrkit.platform_specs import GATE_IDS
from dvrkit.probe import MediaFacts
from dvrkit.report import clipped
from dvrkit.validate import require_text

# A finding quotes the file and the page, so each piece is cut to what a line can hold.
MESSAGE_LIMIT = 400
TEXT_LIMIT = 120
# A line names this many unstated fields and counts the rest; the JSON lists them all.
NOT_STATED_SHOWN = 4

Scalar = str | int | float | bool | None
Value = Scalar | tuple[Scalar, ...]


class MeasureError(ResolveError):
    """A measurement could not be made on this file; the message is the reason people read."""


class ToolMissingError(ResolveError):
    """ffprobe or ffmpeg cannot be started, so nothing can be measured and the run ends."""


class Level(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


_SERIOUSNESS = (Level.SKIP, Level.PASS, Level.WARN, Level.FAIL)
TAGS = {Level.PASS: "pass", Level.WARN: "warn", Level.FAIL: "FAIL", Level.SKIP: "skip"}


# ebur128 reports this for silence, for audio shorter than 0.4 s and for sound below its gate.
LUFS_FLOOR = -70.0

# Checked only when a reference of the series is given, after the gate's eight.
SERIES_LOOK = "series_look"
# Checked only when the episode's manifest is given: the level of its music against its files.
THEME_LEVEL = "theme_level"
CHECK_IDS = (*GATE_IDS, SERIES_LOOK, THEME_LEVEL)


def has_loudness(reading: Loudness) -> bool:
    """False when the meter had nothing to measure: its floor is not a loudness."""
    return math.isfinite(reading.integrated) and reading.integrated > LUFS_FLOOR


def worst(levels: Iterable[Level]) -> Level:
    """The most serious level of the lot; skip when there are none, since nothing was judged."""
    return max(levels, key=_SERIOUSNESS.index, default=Level.SKIP)


def json_safe(value: object) -> object:
    """A value JSON can carry: a tuple becomes a list, inf and nan become text."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, tuple | list):
        return [json_safe(item) for item in value]
    return value


def _number_text(value: float) -> str:
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def show(value: object) -> str:
    """A measured or wanted value as a person writes it: 30 and not 30.0, true, -inf, a list."""
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return _number_text(value) if math.isfinite(value) else str(value)
    if isinstance(value, tuple | list):
        return ", ".join(show(item) for item in value)
    return clipped(str(value), TEXT_LIMIT)


@dataclass(frozen=True)
class Finding:
    """One thing a check established; `sources` are the ids of the pages behind the rule."""

    level: Level
    code: str
    message: str
    measured: Value = None
    wanted: Value = None
    sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.level, Level):
            raise ValueError(f"level must be a Level, got {self.level!r}")
        require_text(self.code, "code")
        require_text(self.message, "message")
        object.__setattr__(self, "message", clipped(self.message, MESSAGE_LIMIT))
        object.__setattr__(self, "sources", tuple(self.sources))

    def as_dict(self) -> dict[str, object]:
        return {
            "level": self.level.value,
            "code": self.code,
            "message": self.message,
            "measured": json_safe(self.measured),
            "wanted": json_safe(self.wanted),
            "sources": list(self.sources),
        }


@dataclass(frozen=True)
class CheckResult:
    """The findings of one check, of the gate or the series look; its level is the most serious
    of theirs."""

    id: str
    findings: tuple[Finding, ...]
    # Preset fields of the check that no row states; they were not checked.
    not_stated: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.id not in CHECK_IDS:
            raise ValueError(f"id must be one of {', '.join(CHECK_IDS)}, got {self.id!r}")
        found = tuple(self.findings)
        if not found or not all(isinstance(item, Finding) for item in found):
            raise ValueError("a check needs at least one Finding")
        object.__setattr__(self, "findings", found)
        object.__setattr__(self, "not_stated", tuple(self.not_stated))

    @property
    def level(self) -> Level:
        return worst(finding.level for finding in self.findings)

    @property
    def summary(self) -> str:
        """What decided the level in words; the rules that held are counted when others did not."""
        loud = [f for f in self.findings if f.level in (Level.FAIL, Level.WARN)]
        held = [f for f in self.findings if f.level is Level.PASS]
        quiet = [f for f in self.findings if f.level is Level.SKIP]
        parts = [f.message for f in (loud or held)]
        if loud and held:
            parts.append(f"{len(held)} other rule(s) hold")
        parts.extend(f.message for f in quiet)
        return "; ".join(parts)

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "level": self.level.value,
            "not_stated": list(self.not_stated),
            "findings": [finding.as_dict() for finding in self.findings],
        }


class ClaimStatus(StrEnum):
    VERIFIED = "verified"
    CONTRADICTED = "contradicted"
    UNVERIFIED = "unverified"


@dataclass(frozen=True)
class ClaimResult:
    """The verdict on one statement about the file: same, different or not measurable."""

    key: str
    claimed: Value
    status: ClaimStatus
    measured: Value = None
    reason: str | None = None

    def __post_init__(self) -> None:
        require_text(self.key, "key")
        if not isinstance(self.status, ClaimStatus):
            raise ValueError(f"status must be a ClaimStatus, got {self.status!r}")
        if self.reason is not None:
            object.__setattr__(self, "reason", clipped(require_text(self.reason, "reason")))
        if self.status is ClaimStatus.UNVERIFIED and self.reason is None:
            raise ValueError("an unverified claim needs the reason it could not be measured")

    @property
    def detail(self) -> str:
        """The words after the claim: the reason when there is one, else what was measured."""
        if self.status is ClaimStatus.UNVERIFIED:
            return self.reason or ""
        measured = f"measured {show(self.measured)}"
        return f"{measured} ({self.reason})" if self.reason else measured

    def as_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "claimed": json_safe(self.claimed),
            "status": self.status.value,
            "measured": json_safe(self.measured),
            "reason": self.reason,
        }


@dataclass(frozen=True)
class OpenGop:
    """What the stream says about open GOPs: True or False when the encoder wrote it, else None."""

    open: bool | None
    evidence: str

    def __post_init__(self) -> None:
        if self.open is not None and not isinstance(self.open, bool):
            raise ValueError(f"open must be True, False or None, got {self.open!r}")
        require_text(self.evidence, "evidence")


@dataclass(frozen=True)
class DecodeResult:
    """What a full decode said: ffmpeg's exit status and the first lines it complained with."""

    exit_status: int
    complaints: tuple[str, ...] = ()
    complaint_count: int = 0

    @property
    def clean(self) -> bool:
        return self.exit_status == 0 and self.complaint_count == 0


class Measures(Protocol):
    """Everything that can be measured on one file; each call raises MeasureError when it cannot."""

    def facts(self) -> MediaFacts: ...

    def layout(self) -> Mp4Layout: ...

    def keyframes(self) -> tuple[float, ...]:
        """Presentation times of the keyframes of the first picture, in seconds, ascending."""
        ...

    def open_gop(self) -> OpenGop: ...

    def decode(self) -> DecodeResult: ...

    def loudness(self) -> Loudness: ...


@dataclass(frozen=True)
class Footage:
    """A file and what measures it."""

    path: Path
    measures: Measures


STATUS_WIDTH = max(len(status.name) for status in ClaimStatus)


def _check_line(check: CheckResult, platform: str) -> str:
    line = f"{TAGS[check.level]} {check.id}: {check.summary}"
    # A skipped check has said so already; for the others the unstated fields were not checked.
    if check.not_stated and check.level is not Level.SKIP:
        names = ", ".join(check.not_stated[:NOT_STATED_SHOWN])
        rest = len(check.not_stated) - NOT_STATED_SHOWN
        line += f"; not stated for {platform}: {names}" + (f", and {rest} more" if rest > 0 else "")
    return line


def _claim_line(result: ClaimResult) -> str:
    status = result.status.name.ljust(STATUS_WIDTH)
    return f"  {status}  {result.key} = {show(result.claimed)}: {result.detail}"


@dataclass(frozen=True)
class Verdict:
    """What the run found out about one file."""

    file: Path
    platform: str
    verified_on: date
    checks: tuple[CheckResult, ...]
    claims: tuple[ClaimResult, ...]
    warnings: tuple[Finding, ...]

    @property
    def failed(self) -> bool:
        contradicted = any(item.status is ClaimStatus.CONTRADICTED for item in self.claims)
        return contradicted or any(check.level is Level.FAIL for check in self.checks)

    @property
    def doubtful(self) -> bool:
        """Cause for doubt that only --strict counts: a warning, or a claim nobody could measure."""
        unverified = any(item.status is ClaimStatus.UNVERIFIED for item in self.claims)
        warned = any(check.level is Level.WARN for check in self.checks)
        return unverified or warned or bool(self.warnings)

    def passes(self, strict: bool) -> bool:
        return not (self.failed or (strict and self.doubtful))

    def as_dict(self, strict: bool) -> dict[str, object]:
        return {
            "file": str(self.file),
            "platform": self.platform,
            "preset_verified_on": self.verified_on.isoformat(),
            "ok": self.passes(strict),
            "checks": [check.as_dict() for check in self.checks],
            "claims": [item.as_dict() for item in self.claims],
            "warnings": [warning.as_dict() for warning in self.warnings],
        }

    def as_json(self, strict: bool) -> str:
        # allow_nan=False: a bare NaN or Infinity would make the document invalid JSON.
        return json.dumps(self.as_dict(strict), indent=2, allow_nan=False) + "\n"

    def as_text(self, strict: bool) -> str:
        shown = clipped(repr(str(self.file)), PATH_LIMIT)
        lines = [f"{shown} against {self.platform}, preset verified {self.verified_on}"]
        lines.extend(_check_line(check, self.platform) for check in self.checks)
        lines.extend(
            f"{TAGS[warning.level]} {warning.code}: {warning.message}" for warning in self.warnings
        )
        if self.claims:
            lines.append("claims:")
            lines.extend(_claim_line(item) for item in self.claims)
        lines.append(self._result_line(strict))
        return "\n".join(lines) + "\n"

    def _result_line(self, strict: bool) -> str:
        levels = Counter(check.level for check in self.checks)
        counts = ", ".join(
            f"{levels[level]} {TAGS[level]}"
            for level in (Level.PASS, Level.WARN, Level.FAIL, Level.SKIP)
        )
        verdict = "ok" if self.passes(strict) else "FAILED"
        line = f"result: {verdict}, {len(self.checks)} checks ({counts})"
        if not self.claims:
            return line
        statuses = Counter(item.status for item in self.claims)
        words = ", ".join(f"{statuses[status]} {status.value}" for status in ClaimStatus)
        return f"{line}; {len(self.claims)} claims ({words})"
