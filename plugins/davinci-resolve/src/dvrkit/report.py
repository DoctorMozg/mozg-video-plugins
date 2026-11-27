"""What a doctor run found, one line per check with a level on each, as text or JSON; and the
small text helpers every message is made with: one line, cut, quoted, listed."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from dvrkit.validate import require_whole


class Level(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


_TAGS = {Level.OK: "[ok  ]", Level.WARN: "[warn]", Level.FAIL: "[FAIL]", Level.SKIP: "[skip]"}
_FIX_INDENT = " " * 7
_SERIOUSNESS = (Level.OK, Level.SKIP, Level.WARN, Level.FAIL)
# What Resolve sends back can be endless, so a line made from it is cut to this many characters.
MAX_MESSAGE = 240
# A value quoted in a message is cut here, so one hostile string cannot push the rest off the line.
QUOTE_LIMIT = 60


def worst(levels: Iterable[Level]) -> Level:
    """The most serious level of the lot; OK when there are none."""
    return max(levels, key=_SERIOUSNESS.index, default=Level.OK)


def one_line(text: str) -> str:
    """Folds whitespace and shows control characters as `?`: Resolve's names are data."""
    return "".join(char if char.isprintable() else "?" for char in " ".join(text.split()))


def clipped(text: str, limit: int = MAX_MESSAGE) -> str:
    """`one_line`, cut to `limit` characters with an ellipsis as the last one."""
    if limit < 2:
        raise ValueError(f"limit must be at least 2, got {limit}")
    text = one_line(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def quoted(value: object) -> str:
    """A value as a message shows it: short, on one line, whatever the document holds there."""
    if isinstance(value, int) and value.bit_length() > 64:
        # repr refuses integers of thousands of digits.
        return f"an integer of {value.bit_length()} bits"
    if value is None or isinstance(value, str | int | float):
        return clipped(repr(value), QUOTE_LIMIT)
    return f"a {type(value).__name__}"


def and_more(total: int, shown: int, lead: str = "") -> str:
    """` and 3 more` for the entries a message left out; nothing when it showed them all."""
    require_whole(total, "total")
    require_whole(shown, "shown")
    return f"{lead} and {total - shown} more" if total > shown else ""


def capped(items: Sequence[str], limit: int, separator: str = ", ") -> str:
    """The first `limit` entries, then how many more there are: `a, b and 2 more`."""
    _require_entries(items)
    require_whole(limit, "limit", least=1)
    # After a semicolon the "and" keeps one of its own, as in "a; b; and 2 more".
    lead = ";" if separator.startswith(";") else ""
    return separator.join(items[:limit]) + and_more(len(items), limit, lead)


def and_list(items: Sequence[str]) -> str:
    """`a`, `a and b` or `a, b and c`; a list with nothing in it has no wording."""
    _require_entries(items)
    if not items:
        raise ValueError("items must hold at least one entry")
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def joined_or_none(parts: Iterable[str], separator: str) -> str:
    """The parts joined by `separator`; a part the file did not state reads as `none`."""
    return separator.join(part or "none" for part in parts)


def _require_entries(items: object) -> None:
    # A bare string is a sequence of letters and would be listed as such.
    if isinstance(items, str) or not isinstance(items, Sequence):
        raise ValueError(f"items must be a list or tuple of texts, got {type(items).__name__}")


@dataclass(frozen=True)
class Check:
    name: str
    level: Level
    detail: str
    fix: str | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a check needs a name")
        object.__setattr__(self, "detail", one_line(self.detail))
        if self.fix is not None:
            object.__setattr__(self, "fix", one_line(self.fix))


@dataclass(frozen=True)
class Report:
    title: str
    checks: tuple[Check, ...]

    @property
    def failed(self) -> bool:
        return any(check.level is Level.FAIL for check in self.checks)

    @property
    def exit_code(self) -> int:
        """1 when any check failed; warnings and skipped checks do not fail a run."""
        return 1 if self.failed else 0

    def summary(self) -> str:
        counts = Counter(check.level for check in self.checks)
        return f"{self.title}: " + ", ".join(f"{counts[level]} {level.value}" for level in Level)

    def render(self) -> str:
        lines: list[str] = []
        for check in self.checks:
            lines.append(f"{_TAGS[check.level]} {check.name}: {check.detail}")
            if check.fix:
                lines.append(f"{_FIX_INDENT}fix: {check.fix}")
        lines.append(self.summary())
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        checks = [
            {
                "name": check.name,
                "level": check.level.value,
                "detail": check.detail,
                "fix": check.fix,
            }
            for check in self.checks
        ]
        return {"title": self.title, "ok": not self.failed, "checks": checks}

    def as_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2)
