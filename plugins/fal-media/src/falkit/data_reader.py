"""The checks that the readers of the data files share; each refusal names the place in the file."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from urllib.parse import urlsplit

from falkit.errors import FalError
from falkit.text import quoted

_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")


class DataReader:
    """Checks parsed JSON piece by piece and raises `error` with the origin and the place."""

    def __init__(self, origin: str, error: type[FalError]) -> None:
        self._origin = origin
        self._error = error

    def failure(self, where: str, problem: str) -> FalError:
        return self._error(f"{self._origin}: {where}: {problem}")

    def as_object(self, value: object, where: str) -> Mapping[str, object]:
        if not isinstance(value, Mapping):
            raise self.failure(where, f"must be an object, got {quoted(value)}")
        return value

    def require_keys(
        self,
        body: Mapping[str, object],
        where: str,
        required: tuple[str, ...],
        optional: tuple[str, ...] = (),
    ) -> None:
        missing = [key for key in required if key not in body]
        unexpected = sorted(set(body) - set(required) - set(optional))
        problems = []
        if missing:
            problems.append(f"lacks {', '.join(missing)}")
        if unexpected:
            problems.append(f"has unexpected {', '.join(unexpected)}")
        if problems:
            raise self.failure(where, "; ".join(problems))

    def require_text(self, body: Mapping[str, object], key: str, where: str) -> str:
        value = body[key]
        if not isinstance(value, str) or not value.strip():
            raise self.failure(f"{where}/{key}", f"must be a non-empty text, got {quoted(value)}")
        return value

    def optional_text(self, body: Mapping[str, object], key: str, where: str) -> str:
        return self.require_text(body, key, where) if key in body else ""

    def require_choice(
        self, body: Mapping[str, object], key: str, allowed: tuple[str, ...], where: str
    ) -> str:
        value = body[key]
        if value not in allowed:
            raise self.failure(
                f"{where}/{key}", f"must be one of {', '.join(allowed)}, got {quoted(value)}"
            )
        return str(value)

    def require_url(self, body: Mapping[str, object], key: str, where: str) -> str:
        value = body[key]
        if isinstance(value, str) and not any(char.isspace() for char in value):
            try:
                parts = urlsplit(value)
            except ValueError:
                parts = None
            if parts is not None and parts.scheme == "https" and parts.netloc:
                return value
        raise self.failure(
            f"{where}/{key}", f"must be an https address without spaces, got {quoted(value)}"
        )

    def require_day(self, body: Mapping[str, object], key: str, where: str) -> date:
        value = body[key]
        found = _DATE.fullmatch(value) if isinstance(value, str) else None
        if found:
            try:
                return date(int(found[1]), int(found[2]), int(found[3]))
            except ValueError:
                pass
        raise self.failure(
            f"{where}/{key}", f"must be a date written YYYY-MM-DD, got {quoted(value)}"
        )
