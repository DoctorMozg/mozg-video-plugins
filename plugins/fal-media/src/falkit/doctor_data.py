"""The doctor's look at what ages: price facts, pinned schemas, tool rows and saved answers."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from falkit.config import MODELS_PATH, PLUGIN_ROOT, SCHEMAS_DIR, STALE_AFTER_DAYS, TOOLS_PATH
from falkit.doctor_finding import MAX_NAMED, Finding, and_more, fail, ok, warn
from falkit.errors import FalError
from falkit.models import Models
from falkit.schemas import PinnedSchemas
from falkit.seen_store import SEEN_TOOLS, SeenStore, scrubbed
from falkit.text import clipped
from falkit.tools import ToolTable

LOG = logging.getLogger(__name__)

_REASON_CHARS = 100
_FILE_CHARS = 120
_PIN_SCRIPT = PLUGIN_ROOT / "scripts" / "pin_schemas.py"
_REINSTALL = "reinstall the plugin, or restore the file from its repository"


@dataclass(frozen=True)
class Kind:
    """One sort of dated data: what the check is called, what its items are, how to mend it."""

    check: str
    noun: str
    refresh: str
    restore: str


PRICES = Kind(
    "prices",
    "price facts",
    "read the page in each fact's source_url again, then set its verified_on (and its value, "
    f"if fal changed it) in {MODELS_PATH}",
    f"{_REINSTALL}: {MODELS_PATH}",
)
SCHEMAS = Kind(
    "schemas",
    "pinned schemas",
    f"run `python3 {_PIN_SCRIPT} --refresh`: it pins them again from fal's public pages, "
    "with no key",
    f"{_REINSTALL}: {SCHEMAS_DIR}, or run `python3 {_PIN_SCRIPT} --refresh`",
)
TOOLS = Kind(
    "tools",
    "tool rows",
    "read the page named as the source of each row again, then set its verified_on in "
    f"{TOOLS_PATH}",
    f"{_REINSTALL}: {TOOLS_PATH}",
)


@dataclass(frozen=True)
class Aged:
    """A fact, a pin or a row older than the limit, with the day it was last checked."""

    name: str
    day: date
    days: int


def _unreadable(kind: Kind, error: FalError) -> Finding:
    LOG.warning("the %s cannot be read: %s", kind.noun, error)
    return fail(
        kind.check,
        f"the {kind.noun} cannot be read: {clipped(str(error), _REASON_CHARS)}",
        kind.restore,
    )


def _aged_finding(kind: Kind, aged: Sequence[Aged], total: int) -> Finding:
    if not aged:
        return ok(kind.check, f"{total} {kind.noun}, none older than {STALE_AFTER_DAYS} days")
    oldest_first = sorted(aged, key=lambda item: (-item.days, item.name))
    named = ", ".join(
        f"{clipped(item.name, _REASON_CHARS)} ({item.day.isoformat()}, {item.days} days old)"
        for item in oldest_first[:MAX_NAMED]
    )
    return warn(
        kind.check,
        f"{len(aged)} of {total} {kind.noun} are older than {STALE_AFTER_DAYS} days, "
        f"so what they say may have changed: {named}{and_more(MAX_NAMED, len(aged))}",
        kind.refresh,
    )


def prices_finding(load: Callable[[], Models], today: date) -> Finding:
    try:
        models = load()
    except FalError as error:
        return _unreadable(PRICES, error)
    aged = [
        Aged(fact.id, fact.verified_on, fact.age_days(today)) for fact in models.stale_facts(today)
    ]
    return _aged_finding(PRICES, aged, len(models.facts()))


def schemas_finding(load: Callable[[], PinnedSchemas], today: date) -> Finding:
    try:
        pinned = load()
        entries = [pinned.entry(endpoint) for endpoint in pinned.endpoints()]
    except FalError as error:
        return _unreadable(SCHEMAS, error)
    # The age comes from the doctor's own day, so the pins and the other data agree on today.
    aged = [Aged(e.endpoint, e.fetched_on, e.age_days(today)) for e in entries if e.is_stale(today)]
    return _aged_finding(SCHEMAS, aged, len(entries))


def tools_finding(load: Callable[[], ToolTable], today: date) -> Finding:
    try:
        table = load()
    except FalError as error:
        return _unreadable(TOOLS, error)
    aged = [Aged(row.name, row.verified_on, row.age_days(today)) for row in table.stale_rows(today)]
    return _aged_finding(TOOLS, aged, len(table.rows()))


def seen_finding(store: SeenStore) -> Finding:
    """Warns of saved answers that cannot be read back; the newest readable one is used anyway."""
    answers = 0
    unreadable: list[str] = []
    try:
        for tool in SEEN_TOOLS:
            audit = store.audit(tool)
            answers += audit.answers
            unreadable.extend(f"{tool}/{entry}" for entry in audit.unreadable)
    except (FalError, OSError) as error:
        LOG.warning("the saved answers cannot be looked through: %s", error)
        return warn(
            "answers",
            f"the saved answers cannot be looked through: {clipped(str(error), _REASON_CHARS)}",
            f"check that you may read the folder {store.folder}",
        )
    if unreadable:
        named = ", ".join(clipped(scrubbed(entry), _FILE_CHARS) for entry in unreadable[:MAX_NAMED])
        return warn(
            "answers",
            f"{len(unreadable)} of {answers + len(unreadable)} saved answers cannot be read: "
            f"{named}{and_more(MAX_NAMED, len(unreadable))}",
            "they are copies of what fal answered and nothing else needs them: delete those "
            f"files under {store.folder}; the Post hook saves a fresh answer on the next call",
        )
    if answers == 0:
        return ok("answers", "no answer of get_pricing or get_model_schema is saved yet")
    return ok("answers", f"{answers} saved answers, all of them can be read")
