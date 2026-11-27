"""What the prompt writers are told about each model, from `data/writer_profiles.json`."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

PROFILES_PATH = PLUGIN_ROOT / "data" / "writer_profiles.json"
SCHEMA_VERSION = 1
WRITERS = ("stills-writer", "takes-writer")


class WriterProfileError(FalError):
    """The writer profile data cannot be read or breaks its shape."""


@dataclass(frozen=True)
class WriterProfile:
    """One model: the agent that writes for it, the longest rewrite and the rules of its prompts."""

    model: str
    writer: str
    endpoints: tuple[str, ...]
    max_chars: int
    max_chars_note: str
    notes_file: str
    rules: tuple[str, ...]

    def covers(self, endpoint: str) -> bool:
        return any(endpoint == each or endpoint.startswith(f"{each}/") for each in self.endpoints)


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, WriterProfileError)

    def profiles(self, document: object) -> tuple[WriterProfile, ...]:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "what", "profiles"))
        if top["schema_version"] != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}")
        rows = self.as_object(top["profiles"], "profiles")
        return tuple(self._profile(model, body) for model, body in rows.items())

    def _profile(self, model: str, raw: object) -> WriterProfile:
        where = f"profiles/{model}"
        body = self.as_object(raw, where)
        keys = ("writer", "endpoints", "max_chars", "max_chars_note", "notes_file", "rules")
        self.require_keys(body, where, keys)
        writer = self.require_choice(body, "writer", WRITERS, where)
        chars = body["max_chars"]
        if not is_whole(chars) or chars < 1:
            raise self.failure(f"{where}/max_chars", "must be a whole number above 0")
        notes_file = self.require_text(body, "notes_file", where)
        if not (PLUGIN_ROOT / notes_file).is_file():
            raise self.failure(f"{where}/notes_file", f"{notes_file} is not a file of the plugin")
        return WriterProfile(
            model,
            writer,
            self._texts(body["endpoints"], f"{where}/endpoints"),
            chars,
            self.require_text(body, "max_chars_note", where),
            notes_file,
            self._texts(body["rules"], f"{where}/rules"),
        )

    def _texts(self, raw: object, where: str) -> tuple[str, ...]:
        if not isinstance(raw, list) or not raw:
            raise self.failure(where, "must be a list of at least one text")
        for item in raw:
            if not isinstance(item, str) or not item.strip():
                raise self.failure(where, "must hold non-empty texts only")
        return tuple(raw)


def load_profiles(path: Path = PROFILES_PATH) -> tuple[WriterProfile, ...]:
    try:
        document = read_json_file(path, "writer profile data")
    except (StrictJsonError, OSError) as error:
        LOG.warning("writer profile data %s cannot be read: %s", path, error)
        raise WriterProfileError(str(error)) from error
    return _Reader(str(path)).profiles(document)


@lru_cache(maxsize=1)
def shipped_profiles() -> tuple[WriterProfile, ...]:
    return load_profiles()


def profile_for(endpoint: str) -> WriterProfile | None:
    """The profile of the model an endpoint belongs to; None for a model no writer knows."""
    return next((each for each in shipped_profiles() if each.covers(endpoint)), None)
