"""Reads the answer of a fal tool out of what Claude Code hands a hook, whatever shape it has."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from falkit.answer_paths import PREVIEW_KEYS
from falkit.flagged import Flagged
from falkit.ledger_events import MAX_URLS
from falkit.strict_json import loads_strict
from falkit.text import clipped, one_line

LOG = logging.getLogger(__name__)

# Claude Code 2.1.302 hands a list of content blocks (no output schema) or a JSON string (schema).
# Every fal field name here comes from fal's docs and is UNTESTED against a live server.
COMPLETED = "completed"
FAILED_STATUSES = frozenset({"failed", "error"})
MAX_ID_CHARS = 200
MAX_URL_CHARS = 2_048
MAX_PATH_CHARS = 120
MAX_STATUS_CHARS = 60
MAX_ERROR_CHARS = 2_000
MAX_DETAIL_ITEMS = 5
# Ids sit near the top of an answer; a status is in the answer itself or one level below.
LOOKUP_DEPTH = 6
STATUS_DEPTH = 2
WALK_DEPTH = 12

# What the user sent comes back inside the answer, and the queue urls are not output either.
_ECHOES = frozenset({"recipe", "input", "payload"})
_QUEUE_URL_KEYS = frozenset({"status_url", "response_url", "cancel_url"})
_QUEUE_HOST = "queue.fal.run"
_ERROR_KEYS = ("error", "error_type")
# The type of the item of fal's error list that carries the place and the labels of a refusal.
_POLICY_TYPE = "content_policy_violation"
_ID_PATTERN = rf"[A-Za-z0-9][A-Za-z0-9._:-]{{0,{MAX_ID_CHARS - 1}}}"
_ID = re.compile(_ID_PATTERN)
_REQUEST_IN_URL = re.compile(rf"/requests/({_ID_PATTERN})")


@dataclass(frozen=True)
class OutputLink:
    """A link to a file the job made, and where in the answer it was found."""

    path: str
    url: str


@dataclass(frozen=True)
class Reply:
    """What the ledger can use of one answer; `text` is the answer itself, cleared of echoes."""

    text: str = ""
    readable: bool = False
    request_id: str | None = None
    status_url: str | None = None
    response_url: str | None = None
    cancel_url: str | None = None
    status: str | None = None
    links: tuple[OutputLink, ...] = ()
    error: str | None = None
    flagged: Flagged | None = None

    @property
    def completed(self) -> bool:
        return self.status == COMPLETED


def read_reply(response: object) -> Reply:
    """Takes an answer of any shape; what cannot be read is left empty and never guessed."""
    text, body = read_answer(response)
    if body is None:
        LOG.info("the answer holds no JSON object or list (%d characters of text)", len(text))
        return Reply(text=text)
    status = _status(body)
    error = _error(body, status)
    return Reply(
        text=_dump(_trimmed(body, WALK_DEPTH)),
        readable=True,
        request_id=clean_id(_first_text(body, "request_id", LOOKUP_DEPTH)),
        status_url=clean_url(_first_text(body, "status_url", LOOKUP_DEPTH)),
        response_url=clean_url(_first_text(body, "response_url", LOOKUP_DEPTH)),
        cancel_url=clean_url(_first_text(body, "cancel_url", LOOKUP_DEPTH)),
        status=status,
        links=() if error is not None else _links(body),
        error=error,
        flagged=_flagged(body),
    )


def read_error_text(text: str) -> Reply:
    """The error text of a failed call read as an answer; a lead-in like `HTTP 422:` may precede."""
    reply = read_reply(text)
    if reply.error is None and "{" in text:
        return read_reply(text[text.index("{") :])
    return reply


def clean_id(value: object) -> str | None:
    """A request id as fal makes them; anything else, long or odd, is not trusted as a key."""
    if not isinstance(value, str):
        return None
    found = value.strip()
    return found if _ID.fullmatch(found) else None


def clean_url(value: object) -> str | None:
    """An http(s) url of plain ASCII without blanks, short enough for a ledger row."""
    if not isinstance(value, str):
        return None
    found = value.strip()
    if not found or len(found) > MAX_URL_CHARS or not found.isascii():
        return None
    if any(char.isspace() or not char.isprintable() for char in found):
        return None
    try:
        parts = urlsplit(found)
    except ValueError:
        return None
    return found if parts.scheme in ("http", "https") and parts.hostname else None


def request_id_in_url(url: object) -> str | None:
    """The id in a queue url such as https://queue.fal.run/<endpoint>/requests/<id>/status."""
    found = clean_url(url)
    match = None if found is None else _REQUEST_IN_URL.search(found)
    return None if match is None else match.group(1)


def read_answer(response: object) -> tuple[str, object | None]:
    """The raw text of an answer, kept for one that holds no JSON, and the JSON it holds whole."""
    if isinstance(response, str):
        return response, _parse(response)
    if isinstance(response, list):
        return _from_blocks(response)
    if isinstance(response, Mapping):
        structured = response.get("structuredContent")
        if isinstance(structured, Mapping):
            return "", dict(structured)
        content = response.get("content")
        if isinstance(content, list):
            text, body = _from_blocks(content)
            if body is not None:
                return text, body
        return "", dict(response)
    return "", None


def _from_blocks(blocks: list[object]) -> tuple[str, object | None]:
    texts = [
        block["text"]
        for block in blocks
        if isinstance(block, Mapping)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    ]
    joined = "\n".join(texts)
    for text in texts:
        body = _parse(text)
        if body is not None:
            return joined, body
    return joined, None


def _parse(text: str) -> object | None:
    """The object or list a text holds; a string that holds JSON itself is opened once more."""
    value: object = text
    for _ in range(2):
        if not isinstance(value, str):
            break
        try:
            value = loads_strict(value)
        except ValueError:
            return None
    return value if isinstance(value, dict | list) else None


def _dump(value: object) -> str:
    try:
        return json.dumps(value, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError):
        return ""


def _trimmed(node: object, depth: int) -> object:
    """The answer without the echoes, which hold the prompt of the user, and cut when too deep."""
    if depth < 0:
        return "..."
    if isinstance(node, Mapping):
        return {
            key: _trimmed(value, depth - 1) for key, value in node.items() if key not in _ECHOES
        }
    if isinstance(node, list):
        return [_trimmed(item, depth - 1) for item in node]
    return node


def _children(node: object) -> list[object]:
    if isinstance(node, Mapping):
        return [value for key, value in node.items() if key not in _ECHOES]
    if isinstance(node, list):
        return list(node)
    return []


def _first_text(body: object, key: str, depth: int) -> str | None:
    """The first non-blank text under `key`; the outer objects are searched before the inner."""
    level = [body]
    for _ in range(depth):
        for node in level:
            value = node.get(key) if isinstance(node, Mapping) else None
            if isinstance(value, str) and value.strip():
                return value
        level = [child for node in level for child in _children(node)]
    return None


def _status(body: object) -> str | None:
    found = _first_text(body, "status", STATUS_DEPTH)
    return None if found is None else one_line(found)[:MAX_STATUS_CHARS].lower()


def _links(body: object) -> tuple[OutputLink, ...]:
    found: dict[str, str] = {}

    def walk(node: object, path: str, depth: int) -> None:
        if depth > WALK_DEPTH or len(found) >= MAX_URLS:
            return
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key not in _ECHOES and key not in _QUEUE_URL_KEYS and key not in PREVIEW_KEYS:
                    walk(value, f"{path}.{key}" if path else str(key), depth + 1)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]", depth + 1)
        elif (link := _output_url(node)) is not None:
            found.setdefault(link, path)

    walk(body, "", 0)
    # A key can be empty, and a ledger row refuses an empty path.
    return tuple(
        OutputLink(clipped(path, MAX_PATH_CHARS) or "?", url) for url, path in found.items()
    )


def _output_url(value: object) -> str | None:
    """A url of the answer that is not one of the queue's own; `hostname` is lower-cased."""
    link = clean_url(value)
    return None if link is None or urlsplit(link).hostname == _QUEUE_HOST else link


def _error(body: object, status: str | None) -> str | None:
    """The error an answer carries as one text; None for a result or an ordinary status."""
    found: list[str] = []
    typed = _typed_lines(_error_list(body))
    if isinstance(body, Mapping):
        found = [f"{key}: {_flat(body[key])}" for key in _ERROR_KEYS if _filled(body.get(key))]
        detail = body.get("detail")
        if typed:
            found += typed
        elif found and _filled(detail):
            found.append(f"detail: {_flat(detail)}")
    else:
        found = typed
    if not found and status in FAILED_STATUSES:
        found = [f"status: {status}"]
    return clipped(" ".join(found), MAX_ERROR_CHARS) if found else None


def _error_list(body: object) -> object:
    """Where fal's error list sits: under `detail` of an object, or the body itself."""
    return body.get("detail") if isinstance(body, Mapping) else body


def _typed_items(value: object) -> list[Mapping[str, object]]:
    """fal's error list: objects with `type` and `msg`, the first few; any other value is none."""
    if not isinstance(value, list):
        return []
    if not all(isinstance(item, Mapping) and "type" in item and "msg" in item for item in value):
        return []
    return [item for item in value[:MAX_DETAIL_ITEMS] if isinstance(item, Mapping)]


def _typed_lines(value: object) -> list[str]:
    """The lines of fal's error list. The `input` echo is left out on purpose."""
    return [_typed_line(item) for item in _typed_items(value)]


def _flagged(body: object) -> Flagged | None:
    """The place and the labels that the first refusal of fal's error list gives."""
    for item in _typed_items(_error_list(body)):
        if item["type"] == _POLICY_TYPE:
            return Flagged.from_record(item)
    return None


def _typed_line(item: Mapping[str, object]) -> str:
    where = item.get("loc")
    place = ".".join(str(part) for part in where) if isinstance(where, list) else ""
    return f"{_flat(item['type'])}{' at ' + place if place else ''}: {_flat(item['msg'])}"


def _filled(value: object) -> bool:
    return value not in (None, "", [], {}, False)


def _flat(value: object) -> str:
    return value if isinstance(value, str) else _dump(value)
