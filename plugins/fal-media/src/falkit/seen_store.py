"""The get_pricing and get_model_schema answers that the Post hook saved, a private file each."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from falkit.clock import Clock
from falkit.config import SEEN_KEEP_BODIES, SEEN_KEEP_RAW, SEEN_MAX_BODY_BYTES, seen_home
from falkit.errors import FalError
from falkit.hook_errors import MASK, redacted
from falkit.ledger_file import FILE_MODE, FOLDER_MODE
from falkit.ledger_money import DayOf, local_day
from falkit.moments import file_time, saved_time
from falkit.schemas_index import ENDPOINT_ID, require_endpoint
from falkit.strict_json import loads_strict
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

PRICING_TOOL = "get_pricing"
SCHEMA_TOOL = "get_model_schema"
SEEN_TOOLS = (PRICING_TOOL, SCHEMA_TOOL)
FORMAT = 1
# A text kept instead of a body is cut to what a person can read at a glance.
MAX_RAW_CHARS = 4_000
KEY_VARIABLE = "FAL_KEY"
# A key shorter than this would also mask ordinary words, so it is not searched for.
_MIN_KEY_CHARS = 8
_AUDIT_REASON_CHARS = 80

_SEPARATOR = "__"
_BODY_SUFFIX = ".json"
_RAW_SUFFIX = ".raw.json"
_PART_SUFFIX = ".part"
_ENVELOPE = ("format", "tool", "endpoint", "day", "saved_at", "note")

# What a key or a header looks like inside an answer; one hit makes the answer a masked text.
# The id:secret form is fal's key format, the rest are the usual carriers of a credential.
_LEAKS = (
    re.compile(r"\bbearer\s+[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(
        r"\bauthorization\b[\"']?\s*[:=]\s*[\"']?(?:[A-Za-z]+\s+)?[^\s\"',}]{6,}", re.IGNORECASE
    ),
    re.compile(r"[0-9a-f-]{8,}:[\w-]{16,}", re.IGNORECASE),
    re.compile(
        r"[?&](?:x-goog-signature|x-amz-signature|signature|sig|token|access_token|api_key|key)="
        r"[^&\s\"']{8,}",
        re.IGNORECASE,
    ),
)


class SeenStorageError(FalError):
    """A saved answer cannot be written; nothing half-written is left behind."""


@dataclass(frozen=True)
class Saved:
    """One kept answer: its JSON body as it came, or the masked text of one that held none."""

    tool: str
    endpoint: str
    day: date
    saved_at: str
    body: object | None
    raw: str
    note: str
    name: str

    @property
    def readable(self) -> bool:
        return self.body is not None


@dataclass(frozen=True)
class SeenAudit:
    """What a look through the saved answers of one tool found."""

    endpoints: int
    answers: int
    unreadable: tuple[str, ...]


def _require_tool(tool: object) -> str:
    if tool not in SEEN_TOOLS:
        raise ValueError(f"tool must be one of {', '.join(SEEN_TOOLS)}, got {quoted(tool)}")
    return str(tool)


def folder_name(endpoint: str) -> str:
    """`vendor/model/name` becomes `vendor__model__name`; the pinned schemas are named alike."""
    return require_endpoint(endpoint).replace("/", _SEPARATOR)


def endpoint_of(name: str) -> str | None:
    """The endpoint a folder is named for; None for a name `folder_name` cannot have made."""
    candidate = name.replace(_SEPARATOR, "/")
    if not ENDPOINT_ID.fullmatch(candidate) or folder_name(candidate) != name:
        return None
    return candidate


def _known_keys() -> tuple[str, ...]:
    found = os.environ.get(KEY_VARIABLE, "").strip()
    return (found,) if len(found) >= _MIN_KEY_CHARS else ()


def holds_secret(text: str) -> bool:
    """Whether the text holds the key of this account, or anything shaped like a key or header."""
    return any(key in text for key in _known_keys()) or any(rx.search(text) for rx in _LEAKS)


def scrubbed(text: str) -> str:
    """The text on one line with every key, header and signed address masked, cut to a note."""
    for key in _known_keys():
        text = text.replace(key, MASK)
    for pattern in _LEAKS:
        text = pattern.sub(MASK, text)
    return redacted(text, MAX_RAW_CHARS)


class SeenStore:
    """A folder with a subfolder for each tool and endpoint; every answer is a file of its own."""

    def __init__(self, folder: Path, clock: Clock = time.time, day_of: DayOf = local_day) -> None:
        if not isinstance(folder, Path) or not folder.is_absolute():
            raise ValueError(f"folder must be an absolute Path, got {quoted(folder)}")
        self._folder = folder
        self._clock = clock
        self._day_of = day_of

    @classmethod
    def at_default_home(cls) -> SeenStore:
        """The store that the hooks and the commands share."""
        return cls(seen_home())

    @property
    def folder(self) -> Path:
        return self._folder

    def save(
        self, tool: str, endpoint: str, body: object | None, raw: str = "", note: str = ""
    ) -> Path:
        """Keeps one answer: its JSON body whole when it may be, else the masked text of it."""
        place = self._folder / _require_tool(tool) / folder_name(endpoint)
        if body is not None and not isinstance(body, dict | list):
            raise ValueError(f"body must be a JSON object, a list or None, got {quoted(body)}")
        if not isinstance(raw, str) or not isinstance(note, str):
            raise ValueError("raw and note must be texts")
        now = self._clock()
        kept, text, reason = self._fitted(body, raw, note)
        envelope: dict[str, object] = {
            "format": FORMAT,
            "tool": tool,
            "endpoint": endpoint,
            "day": self._day_of(now),
            "saved_at": saved_time(now),
            "note": reason,
        }
        envelope.update({"body": kept} if kept is not None else {"raw": text})
        stamp = file_time(now)
        suffix = _BODY_SUFFIX if kept is not None else _RAW_SUFFIX
        path = self._write(
            place, f"{envelope['day']}.{stamp}-{secrets.token_hex(3)}{suffix}", envelope
        )
        self._prune(place, raw=kept is None, newest=path.name)
        LOG.info("kept the %s answer for %s as %s", tool, endpoint, path.name)
        return path

    def endpoints(self, tool: str) -> tuple[str, ...]:
        """The endpoints that have a folder of saved answers of the tool, sorted."""
        place = self._folder / _require_tool(tool)
        try:
            names = [entry.name for entry in place.iterdir() if entry.is_dir()]
        except FileNotFoundError:
            return ()
        except OSError as error:
            LOG.warning("cannot list the saved answers in %s: %s", place, error)
            return ()
        return tuple(sorted(found for name in names if (found := endpoint_of(name)) is not None))

    def answers(self, tool: str, endpoint: str) -> Iterator[Saved]:
        """The saved answers of an endpoint, newest first; a file that cannot be read is skipped."""
        place = self._folder / _require_tool(tool) / folder_name(endpoint)
        for name in self._names(place):
            saved = self._read(place / name, tool, endpoint)
            if saved is not None:
                yield saved

    def audit(self, tool: str) -> SeenAudit:
        """Counts the saved answers of the tool and names the files that cannot be read back."""
        endpoints = self.endpoints(tool)
        answers = 0
        unreadable: list[str] = []
        for endpoint in endpoints:
            place = self._folder / tool / folder_name(endpoint)
            for name in self._names(place):
                try:
                    self._load(place / name, tool, endpoint)
                except (OSError, ValueError) as error:
                    unreadable.append(
                        f"{endpoint}/{name}: {clipped(str(error), _AUDIT_REASON_CHARS)}"
                    )
                else:
                    answers += 1
        return SeenAudit(len(endpoints), answers, tuple(unreadable))

    @staticmethod
    def _fitted(body: object | None, raw: str, note: str) -> tuple[object | None, str, str]:
        """What goes into the file: the body if it may, else a masked text and the reason."""
        if body is None:
            return None, scrubbed(raw), note
        text = json.dumps(body, indent=2, ensure_ascii=True)
        if holds_secret(text):
            LOG.warning("an answer looks like it holds a key or header; a masked text is kept")
            return None, scrubbed(text), _joined(note, "masked: the answer looked like a secret")
        if len(text) > SEEN_MAX_BODY_BYTES:
            LOG.warning(
                "an answer of %d bytes is over the cap of %d", len(text), SEEN_MAX_BODY_BYTES
            )
            over = f"the body of {len(text)} bytes is over the cap of {SEEN_MAX_BODY_BYTES}"
            return None, scrubbed(text), _joined(note, over)
        return body, "", note

    @staticmethod
    def _write(place: Path, name: str, envelope: dict[str, object]) -> Path:
        """Writes beside the final name and renames, so a reader never meets a half-written file."""
        final, part = place / name, place / (name + _PART_SUFFIX)
        try:
            _private_folder(place)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
            with os.fdopen(os.open(part, flags, FILE_MODE), "w", encoding="utf-8") as handle:
                os.fchmod(handle.fileno(), FILE_MODE)
                handle.write(json.dumps(envelope, indent=2, ensure_ascii=True) + "\n")
            os.replace(part, final)
        except OSError as error:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
            raise SeenStorageError(
                f"cannot save the answer in {place}: {error.strerror or error}"
            ) from error
        return final

    @staticmethod
    def _names(place: Path) -> list[str]:
        try:
            found = [entry.name for entry in place.iterdir() if entry.is_file()]
        except FileNotFoundError:
            return []
        except OSError as error:
            LOG.warning("cannot list the saved answers in %s: %s", place, error)
            return []
        return sorted((name for name in found if name.endswith(_BODY_SUFFIX)), reverse=True)

    def _prune(self, place: Path, raw: bool, newest: str) -> None:
        """Drops the oldest answers of the kind beyond the count kept, never the one just kept."""
        kept = SEEN_KEEP_RAW if raw else SEEN_KEEP_BODIES
        same_kind = [name for name in self._names(place) if name.endswith(_RAW_SUFFIX) == raw]
        for name in (name for name in same_kind[kept:] if name != newest):
            try:
                (place / name).unlink()
            except OSError as error:
                LOG.warning("cannot remove the old answer %s: %s", name, error)

    @staticmethod
    def _load(path: Path, tool: str, endpoint: str) -> Saved:
        """Reads one file back; a file far over the cap, not JSON or not an envelope raises."""
        if path.stat().st_size > 2 * SEEN_MAX_BODY_BYTES:
            raise ValueError("the file is far over the cap")
        return _saved_from(
            loads_strict(path.read_text(encoding="utf-8")), path.name, tool, endpoint
        )

    @classmethod
    def _read(cls, path: Path, tool: str, endpoint: str) -> Saved | None:
        try:
            return cls._load(path, tool, endpoint)
        except (OSError, ValueError) as error:
            LOG.warning("the saved answer %s cannot be read: %s", path.name, error)
            return None


def _joined(first: str, second: str) -> str:
    return f"{first}; {second}" if first else second


def _private_folder(path: Path) -> None:
    """Makes the folder and any missing one above it, each for the user alone."""
    missing: list[Path] = []
    level = path
    while not level.exists():
        missing.append(level)
        level = level.parent
    for folder in reversed(missing):
        try:
            folder.mkdir(mode=FOLDER_MODE)
        except FileExistsError:
            continue
        # The umask can only narrow the mode given to mkdir; this makes it exact.
        folder.chmod(FOLDER_MODE)


def _saved_from(document: object, name: str, tool: str, endpoint: str) -> Saved:
    """Reads one envelope; anything that is not exactly what `save` writes raises ValueError."""
    if not isinstance(document, dict):
        raise ValueError("the file does not hold an object")
    missing = [key for key in _ENVELOPE if key not in document]
    if missing:
        raise ValueError(f"the envelope lacks {', '.join(missing)}")
    if document["format"] != FORMAT:
        raise ValueError(f"the format is {quoted(document['format'])}, not {FORMAT}")
    if document["tool"] != tool or document["endpoint"] != endpoint:
        raise ValueError(f"the file is for {quoted(document['endpoint'])}, not {quoted(endpoint)}")
    day, saved_at, note = document["day"], document["saved_at"], document["note"]
    if not isinstance(day, str) or not isinstance(saved_at, str) or not isinstance(note, str):
        raise ValueError("day, saved_at and note must be texts")
    body, raw = document.get("body"), document.get("raw")
    if (body is None) == (raw is None) or not isinstance(body, dict | list | None):
        raise ValueError("the file must hold exactly one of a body and a raw text")
    if raw is not None and not isinstance(raw, str):
        raise ValueError("the raw text must be a text")
    return Saved(tool, endpoint, date.fromisoformat(day), saved_at, body, raw or "", note, name)
