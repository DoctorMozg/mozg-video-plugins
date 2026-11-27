"""The strict readers every spec file is read with, and the error they raise."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from typing import NoReturn, cast
from urllib.parse import urlsplit

from dvrkit.errors import ResolveError
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict

MAX_URL = 300
MAX_TEXT = 80
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# The characters RFC 3986 allows in a URL; anything else must be percent-encoded.
_URL_CHARS = re.compile(r"[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+")


class PlatformSpecsError(ResolveError):
    """The specs file, a row in it or a lookup in it breaks the rules; the message names the row."""


def fail(where: str, message: str) -> NoReturn:
    raise PlatformSpecsError(f"{where}: {message}")


def shown(value: object, limit: int = 80) -> str:
    return clipped(repr(value), limit)


def line_of(value: object, label: str, where: str, limit: int) -> str:
    if not isinstance(value, str):
        fail(where, f"{label} must be a string, got {shown(value)}")
    if not value.strip():
        fail(where, f"{label} is empty")
    if value != value.strip() or not value.isprintable():
        fail(where, f"{label} must be one trimmed line of printable characters")
    if len(value) > limit:
        fail(where, f"{label} is {len(value)} characters, the limit is {limit}")
    return value


def words_of(value: object, label: str, where: str, limit: int) -> str:
    """Our own words go into the digest as they are, so they stay ASCII and free of code quotes."""
    text = line_of(value, label, where, limit)
    if not text.isascii():
        fail(where, f"{label} must be ASCII")
    if "`" in text:
        fail(where, f"{label} must not contain a backtick")
    return text


def choice_of(value: object, allowed: Sequence[str], label: str, where: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        fail(where, f"{label} {shown(value)} is not one of {', '.join(allowed)}")
    return value


def object_of(
    value: object, keys: frozenset[str], where: str, optional: frozenset[str] = frozenset()
) -> dict[str, object]:
    if not isinstance(value, dict):
        fail(where, "must be an object")
    missing, extra = sorted(keys - set(value)), sorted(set(value) - keys - optional)
    if missing or extra:
        fail(where, f"keys differ from the schema: missing {missing}, unexpected {extra}")
    return cast("dict[str, object]", value)


def list_of(value: object, label: str, where: str) -> list[object]:
    if not isinstance(value, list):
        fail(where, f"{label} must be a list")
    return value


def date_of(value: object, label: str, where: str) -> date:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        fail(where, f"{label} must be a date written YYYY-MM-DD, got {shown(value)}")
    try:
        return date.fromisoformat(value)
    except ValueError:
        fail(where, f"{label} {value!r} is not a real calendar date")


def url_of(value: object, where: str) -> str:
    text = line_of(value, "source_url", where, MAX_URL)
    try:
        parts = urlsplit(text)
        host, user = parts.hostname, parts.username
    except ValueError:
        fail(where, f"source_url {shown(text)} is not a URL")
    if parts.scheme != "https" or not host or " " in text:
        fail(where, f"source_url {shown(text)} must be an https URL with a host")
    if user is not None:
        fail(where, "source_url must not carry a user name or password")
    if not _URL_CHARS.fullmatch(text):
        fail(where, f"source_url {shown(text)} holds a character a URL cannot carry")
    return text


def bool_of(raw: object, where: str) -> bool:
    if not isinstance(raw, bool):
        fail(where, f"value must be true or false, got {shown(raw)}")
    return raw


def parse_json(text: str) -> object:
    try:
        return loads_strict(text)
    except ValueError as error:
        raise PlatformSpecsError(f"the platform specs are not valid JSON: {error}") from error
