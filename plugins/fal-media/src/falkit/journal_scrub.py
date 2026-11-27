"""Takes what could be a credential, or is too big to read, out of an input before it is kept."""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import urlsplit

MASK: Final = "***"
# Longer than any prompt a model takes; a longer text is something other than a prompt.
MAX_TEXT_CHARS: Final = 20_000

# Compared without case, dashes, underscores and blanks, so `X-Api-Key` and `api_key` meet.
_SECRET_NAMES: Final = frozenset(
    {
        "authorization",
        "proxyauthorization",
        "apikey",
        "xapikey",
        "falkey",
        "key",
        "token",
        "accesstoken",
        "authtoken",
        "secret",
        "clientsecret",
        "password",
        "passwd",
        "cookie",
        "setcookie",
        "credential",
        "credentials",
        "bearer",
    }
)
_NAME_FILLER = re.compile(r"[-_ ]")
_URL = re.compile(r"https?://[^\s\"'<>\\]+", re.IGNORECASE)
_DATA_URI = re.compile(r"\bdata:([\w.+/-]*)(;[\w=.+-]+)*,[^\s\"'<>]*", re.IGNORECASE)
# A header line or a bare bearer token pasted into a text; a plain word `key` in a prompt is no hit.
_HEADER = re.compile(
    r"\b(authorization)\b(\s*[:=]\s*)(?:(?:bearer|basic|key) )?[^\s,;\"']{6,}",
    re.IGNORECASE,
)
_BEARER = re.compile(r"\b(bearer )[\w.~+/=-]{8,}", re.IGNORECASE)
# The shape of a fal key: a uuid-like id, a colon and a long secret.
_FAL_KEY = re.compile(r"(?<![0-9a-f-])[0-9a-f-]{8,}:[\w-]{16,}", re.IGNORECASE)


def is_secret_name(name: str) -> bool:
    """True for the name of a field that holds a credential, such as `Authorization`."""
    return _NAME_FILLER.sub("", name.lower()) in _SECRET_NAMES


def _address(match: re.Match[str]) -> str:
    """The link without user, password, query and fragment; a cut query leaves a mark."""
    link = match.group(0)
    try:
        parts = urlsplit(link)
        host = parts.hostname
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return MASK
    if not host:
        return MASK
    marked = "?" + MASK if parts.query or parts.fragment else ""
    return f"{parts.scheme}://{host}{port}{parts.path}{marked}"


def _inline_data(match: re.Match[str]) -> str:
    return f"data:{match.group(1)};[{len(match.group(0))} characters not kept]"


def scrub_text(text: str) -> str:
    """The text with credentials masked, links cut to their path and big inline data left out."""
    found = _DATA_URI.sub(_inline_data, text)
    found = _URL.sub(_address, found)
    found = _HEADER.sub(rf"\1\2{MASK}", found)
    found = _BEARER.sub(rf"\1{MASK}", found)
    found = _FAL_KEY.sub(MASK, found)
    if len(found) > MAX_TEXT_CHARS:
        return f"{found[:MAX_TEXT_CHARS]}[{len(found) - MAX_TEXT_CHARS} more characters not kept]"
    return found


def scrub(value: object) -> object:
    """A copy of a JSON value that a journal may keep: fields named like a credential are masked."""
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        return {
            str(key): MASK if is_secret_name(str(key)) else scrub(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [scrub(item) for item in value]
    return value
