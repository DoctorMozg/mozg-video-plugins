"""Small makers the `data` tests share: entries with sources, groups of rows, and their ids."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from copy import deepcopy
from datetime import date
from typing import Any, NoReturn

from dramakit.cli import EXIT_OK
from dramakit.data_entry import Entry
from dramakit.errors import DataFileError
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.families import Families
from dramakit.families_loader import parse_families
from dramakit.rates import RatePack
from dramakit.rules import RuleRegistry
from dramakit.sources import Sources

Run = Callable[..., tuple[int, str, str]]

CHECKED = date(2026, 10, 19)

SOURCE = Evidence(
    kind=EvidenceKind.DEFINITION,
    source="the design",
    population="every piece",
    n=None,
    verified_on=CHECKED,
)


def entry(entry_id: str = "runtime_s", **changes: object) -> Entry:
    """A row with one source, and the fields the test changes."""
    fields: dict[str, Any] = {
        "id": entry_id,
        "what": "The runtime of a piece.",
        "values": {"social": {"low": 10, "high": 120}},
        "evidence": (SOURCE,),
    }
    return Entry(**{**fields, **changes})


def group(entry_id: str = "gen-a@1", **changes: object) -> Entry:
    """A group of two rows with no source of its own, and the fields the test changes."""
    fields: dict[str, Any] = {
        "id": entry_id,
        "what": "A video generator.",
        "values": {"clip_window": {"low": 4, "high": 30}},
        "rows": ("gen-a/clip_window", "gen-a/speech_audio"),
    }
    return Entry(**{**fields, **changes})


def ids(entries: Sequence[Entry]) -> list[str]:
    return [each.id for each in entries]


def entry_of(entries: Sequence[Entry], entry_id: str) -> Entry:
    """The entry with this id, found without the rules the command uses to find one."""
    return next(each for each in entries if each.id == entry_id)


def exactly(message: str) -> str:
    """The pattern that fits `message` and nothing else, for `pytest.raises(match=...)`."""
    return f"^{re.escape(message)}$"


def failing(message: str) -> Callable[..., NoReturn]:
    """A data source that cannot be read, in place of a loader."""

    def load(*_: object) -> NoReturn:
        raise DataFileError(message)

    return load


def data_references(registry: RuleRegistry) -> list[tuple[str, str]]:
    """The (kind, id) of each family, profile and names row that a rule rests on."""
    named = {
        tuple(reference.split(":", 1)) for rule in registry.rules for reference in rule.rests_on
    }
    return sorted((kind, row) for kind, row in named if kind != "rate")


def with_two_recaps(families_json: Callable[[], dict[str, Any]], pack: RatePack) -> Families:
    """The small table with the recap template at revision 1 beside the one at revision 2."""
    data = families_json()
    older = deepcopy(data["templates"][1])
    older["revision"] = 1
    data["templates"].append(older)
    return parse_families(data, "families.json", pack)


def unshowable_references(run: Run, registry: RuleRegistry, sources: Sources) -> list[str]:
    """The rows a rule rests on that `data show` cannot show under the name the rule gives."""
    return [
        f"{kind}:{row}"
        for kind, row in data_references(registry)
        if run("data", "show", kind, row, sources=sources)[0] != EXIT_OK
    ]


def unshowable_entries(run: Run, kinds: Sequence[str], sources: Sources) -> list[tuple[str, str]]:
    """The entries a listing gives that `data show` cannot show under the id the listing gives."""
    listed = [
        (kind, entry["id"])
        for kind in kinds
        for entry in json.loads(run("data", "list", kind, "--json", sources=sources)[1])["entries"]
    ]
    return [pair for pair in listed if run("data", "show", *pair, sources=sources)[0] != EXIT_OK]
