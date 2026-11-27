"""The verbs of a touch that has an effect, as `data/contact_verbs.json` lists them by class."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

CONTACT_VERBS_PATH = PLUGIN_ROOT / "data" / "contact_verbs.json"
SCHEMA_VERSION = 1
_CLASS_KEYS = ("name", "breaks", "source", "url", "fetched_on", "left_out", "verbs")
_WORD = re.compile(r"[a-z]+")
# A listed word right after one of these is a noun or an adjective: the crack, a cracked web.
_BEFORE_A_NOUN = frozenset(
    {"a", "an", "the", "every", "each", "its", "his", "her", "their", "my", "your", "our"}
)


class ContactVerbsError(FalError):
    """The contact verbs' data file breaks a rule of its own format."""


@dataclass(frozen=True)
class ContactWords:
    """The verbs of a text that name a touch, as written and once each; `breaks` if one breaks."""

    words: tuple[str, ...]
    breaks: bool


@dataclass(frozen=True)
class ContactVerbs:
    """Each written form of a listed verb, and whether its class breaks what it touches."""

    decided_on: date
    breaking: Mapping[str, bool]

    @classmethod
    def parse(cls, document: object, origin: str = "contact verbs data") -> ContactVerbs:
        return _Reader(origin).verbs(document)

    @classmethod
    def load(cls, path: Path = CONTACT_VERBS_PATH) -> ContactVerbs:
        try:
            document = read_json_file(path, "contact verbs data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("contact verbs data %s cannot be read: %s", path, error)
            raise ContactVerbsError(str(error)) from error
        found = cls.parse(document, str(path))
        LOG.debug("contact verbs data %s: %d form(s)", path, len(found.breaking))
        return found

    def found_in(self, text: str) -> ContactWords | None:
        """The listed verbs the text holds as whole words, none read as a noun; None for none."""
        if not isinstance(text, str):
            raise ValueError(f"text must be a text, got {quoted(text)}")
        said = _WORD.findall(text.lower())
        words = tuple(
            dict.fromkeys(
                word
                for before, word in zip(["", *said], said, strict=False)
                if word in self.breaking and before not in _BEFORE_A_NOUN
            )
        )
        if not words:
            return None
        return ContactWords(words, any(self.breaking[word] for word in words))


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, ContactVerbsError)

    def verbs(self, document: object) -> ContactVerbs:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "decided_on", "what", "classes"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "what", "the file")
        classes = top["classes"]
        if not isinstance(classes, list) or not classes:
            raise self.failure("classes", f"must be a list of classes, got {quoted(classes)}")
        breaking: dict[str, bool] = {}
        for index, raw in enumerate(classes):
            self._class(raw, f"classes[{index}]", breaking)
        return ContactVerbs(self.require_day(top, "decided_on", "the file"), breaking)

    def _class(self, raw: object, where: str, breaking: dict[str, bool]) -> None:
        body = self.as_object(raw, where)
        self.require_keys(body, where, _CLASS_KEYS)
        for key in ("name", "source", "left_out"):
            self.require_text(body, key, where)
        self.require_url(body, "url", where)
        self.require_day(body, "fetched_on", where)
        breaks = body["breaks"]
        if not isinstance(breaks, bool):
            raise self.failure(f"{where}/breaks", f"must be true or false, got {quoted(breaks)}")
        verbs = self.as_object(body["verbs"], f"{where}/verbs")
        if not verbs:
            raise self.failure(f"{where}/verbs", "must name at least one verb")
        for verb, forms in verbs.items():
            if not isinstance(forms, list) or not forms:
                raise self.failure(
                    f"{where}/verbs/{verb}", f"must list its forms, got {quoted(forms)}"
                )
            for form in forms:
                if not isinstance(form, str) or not _WORD.fullmatch(form):
                    raise self.failure(
                        f"{where}/verbs/{verb}",
                        f"a form is one lowercase word, got {quoted(form)}",
                    )
                # One form in two classes would leave it open whether it breaks.
                if form in breaking:
                    raise self.failure(f"{where}/verbs/{verb}", f"{quoted(form)} is listed twice")
                breaking[form] = breaks


@lru_cache(maxsize=1)
def shipped_contact_verbs() -> ContactVerbs:
    """The verbs that came with the plugin, read once per process."""
    return ContactVerbs.load()
