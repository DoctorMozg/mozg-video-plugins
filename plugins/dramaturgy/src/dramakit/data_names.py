"""The lists of names that models pick too often, as entries: the whole set, then each list."""

from __future__ import annotations

import logging

from dramakit.data_entry import Entry
from dramakit.names import NameList, NameSet
from dramakit.text import counted

LOG = logging.getLogger(__name__)


def names_entries(names: NameSet) -> tuple[Entry, ...]:
    """The set, `llm_defaults.en`, then its lists, `llm_defaults.en/story_prompts`."""
    rows = [_list_entry(names, item) for item in names.lists]
    group = Entry(
        names.id,
        names.what,
        {item.id: _kinds(item) for item in names.lists},
        summary=counted(len(rows), "list"),
        rows=tuple(row.id for row in rows),
    )
    LOG.info("%d lists in the name set %s", len(rows), names.id)
    return (group, *rows)


def _list_entry(names: NameSet, item: NameList) -> Entry:
    kinds = _kinds(item)
    return Entry(
        f"{names.id}/{item.id}",
        item.what,
        kinds,
        summary=", ".join(f"{len(found)} {kind}" for kind, found in kinds.items()),
        evidence=item.evidence,
    )


def _kinds(item: NameList) -> dict[str, tuple[str, ...]]:
    """The names of the list by kind; a kind the list has none of is left out."""
    kinds = {"given": item.given, "family": item.family, "full": item.full}
    return {kind: found for kind, found in kinds.items() if found}
