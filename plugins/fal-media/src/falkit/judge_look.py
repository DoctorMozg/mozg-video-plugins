"""The medium question of a sheet: the signs of another medium for the film's style family, as
`data/medium_signals.json` lists them, and how many must show together before it fails."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.plan_shows import FAMILIES, ShownMedium
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

MEDIUM_SIGNALS_PATH = PLUGIN_ROOT / "data" / "medium_signals.json"
SCHEMA_VERSION = 1
UNJUDGED_FAMILY = "mixed"
_TOP_KEYS = ("schema_version", "decided_on", "what", "needed", "conjunction", "definitions")
_FAMILY_KEYS = ("family", "made_as", "other", "signs")
_SOURCE_KEYS = ("url", "fetched_on", "quote")
# An animated or painted film may repeat a pattern on purpose; filmed live action does not.
_PATTERN_FAMILIES = frozenset({"live_action"})
_PATTERN = (
    " Fail too, whatever the count, on a crack, scratch or damage pattern that repeats one stamp "
    "in several places, and on a person rendered as a smooth CG figure among the filmed people "
    "and places of the references."
)


class MediumSignalsError(FalError):
    """The medium signals' data file breaks a rule of its own format."""


@dataclass(frozen=True)
class FamilySigns:
    """What a family is made as, what another medium looks like to it, and the signs of that."""

    made_as: str
    other: str
    signs: tuple[str, ...]


@dataclass(frozen=True)
class MediumLook:
    """The medium question's words, before the sheet gives it a key and a weight."""

    ask: str
    look_for: str


@dataclass(frozen=True)
class MediumSignals:
    """The signs of each family but the mixed one, and how many must meet before a fail."""

    decided_on: date
    needed: int
    families: Mapping[str, FamilySigns]

    @classmethod
    def parse(cls, document: object, origin: str = "medium signals data") -> MediumSignals:
        return _Reader(origin).signals(document)

    @classmethod
    def load(cls, path: Path = MEDIUM_SIGNALS_PATH) -> MediumSignals:
        try:
            document = read_json_file(path, "medium signals data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("medium signals data %s cannot be read: %s", path, error)
            raise MediumSignalsError(str(error)) from error
        found = cls.parse(document, str(path))
        LOG.debug("medium signals data %s: %d families", path, len(found.families))
        return found

    def look(self, medium: ShownMedium) -> MediumLook | None:
        """The question for the film's medium; None for a mixed one, where any medium may show."""
        if not isinstance(medium, ShownMedium):
            raise ValueError(f"medium must be a ShownMedium, got {quoted(medium)}")
        signs = self.families.get(medium.family)
        if signs is None:
            return None
        listed = "; ".join(f"({number}) {sign}" for number, sign in enumerate(signs.signs, 1))
        look_for = (
            f"Look for these signs of a picture that looks {signs.other}: {listed}. Fail only "
            f"when at least {self.needed} of them show together, and name each one seen in the "
            "evidence; fewer are no fault, as one or two of them show in its own medium too."
        )
        if medium.family in _PATTERN_FAMILIES:
            look_for += _PATTERN
        return MediumLook(
            f"Is the picture made as {signs.made_as} throughout, with nothing in it that looks "
            f"{signs.other}?",
            look_for,
        )


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, MediumSignalsError)

    def signals(self, document: object) -> MediumSignals:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", (*_TOP_KEYS, "families"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "what", "the file")
        conjunction = self.as_object(top["conjunction"], "conjunction")
        self.require_keys(conjunction, "conjunction", ("source", "quote"))
        self.require_text(conjunction, "source", "conjunction")
        self.require_text(conjunction, "quote", "conjunction")
        definitions = top["definitions"]
        if not isinstance(definitions, list) or not definitions:
            raise self.failure("definitions", f"must be a list, got {quoted(definitions)}")
        for index, raw in enumerate(definitions):
            where = f"definitions[{index}]"
            body = self.as_object(raw, where)
            self.require_keys(body, where, ("name", *_SOURCE_KEYS))
            self.require_text(body, "name", where)
            self._source(body, where)
        families = self._families(top["families"])
        needed = top["needed"]
        fewest = min(len(each.signs) for each in families.values())
        if not is_whole(needed) or not 1 < needed <= fewest:
            raise self.failure(
                "needed", f"must be a whole number from 2 to {fewest}, got {quoted(needed)}"
            )
        return MediumSignals(self.require_day(top, "decided_on", "the file"), needed, families)

    def _source(self, body: Mapping[str, object], where: str) -> None:
        self.require_url(body, "url", where)
        self.require_day(body, "fetched_on", where)
        self.require_text(body, "quote", where)

    def _families(self, raw: object) -> dict[str, FamilySigns]:
        if not isinstance(raw, list):
            raise self.failure("families", f"must be a list, got {quoted(raw)}")
        allowed = tuple(family for family in FAMILIES if family != UNJUDGED_FAMILY)
        found: dict[str, FamilySigns] = {}
        for index, item in enumerate(raw):
            where = f"families[{index}]"
            body = self.as_object(item, where)
            self.require_keys(body, where, _FAMILY_KEYS)
            family = self.require_choice(body, "family", allowed, where)
            if family in found:
                raise self.failure(where, f"{family} is listed twice")
            signs = body["signs"]
            if not isinstance(signs, list) or not all(
                isinstance(sign, str) and sign.strip() for sign in signs
            ):
                raise self.failure(
                    f"{where}/signs", f"must be a list of texts, got {quoted(signs)}"
                )
            found[family] = FamilySigns(
                self.require_text(body, "made_as", where),
                self.require_text(body, "other", where),
                tuple(signs),
            )
        missing = [family for family in allowed if family not in found]
        if missing:
            raise self.failure("families", f"lacks {', '.join(missing)}")
        return found


@lru_cache(maxsize=1)
def shipped_medium_signals() -> MediumSignals:
    """The signs that came with the plugin, read once per process."""
    return MediumSignals.load()
