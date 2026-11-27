"""What a health run found: one line per check, a level on each, shown as text or as JSON."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.text import one_line
from dramakit.validate import require_text


class Level(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


_TAGS = {Level.OK: "[ok  ]", Level.WARN: "[warn]", Level.FAIL: "[FAIL]"}
_FIX_INDENT = " " * 7


@dataclass(frozen=True)
class Check:
    name: str
    level: Level
    detail: str
    fix: str | None = None

    def __post_init__(self) -> None:
        require_text(self.name, "the name of a check")
        object.__setattr__(self, "detail", one_line(self.detail))
        if self.fix is not None:
            object.__setattr__(self, "fix", one_line(self.fix))


@dataclass(frozen=True)
class Report:
    title: str
    checks: tuple[Check, ...]

    def __post_init__(self) -> None:
        require_text(self.title, "the title of a report")
        object.__setattr__(self, "checks", tuple(self.checks))

    @classmethod
    def of(cls, title: str, checks: Iterable[Check]) -> Report:
        return cls(title, tuple(checks))

    @property
    def failed(self) -> bool:
        return any(check.level is Level.FAIL for check in self.checks)

    @property
    def warned(self) -> bool:
        return any(check.level is Level.WARN for check in self.checks)

    def exit_code(self, strict: bool = False) -> int:
        """1 when a check failed, or with `strict` when one warned; 0 otherwise."""
        return EXIT_FAILED if self.failed or (strict and self.warned) else EXIT_OK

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
