"""Which try at a request a call is, and the file name that follows from it: `<request>-t<N>`."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from falkit.fetch_files import MAX_STEM_CHARS, NUMBER_CHARS, safe_stem
from falkit.ledger_entry import Entry
from falkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

# A name this naming made: the stem and the number of the try, then the number of the file of a call
# that made several, the `.last` of a saved last frame, and the suffix.
_NAMED = re.compile(r"(?P<stem>.+-t(?P<attempt>[1-9][0-9]*))(?:-[0-9]+)?(?:\.last)?\.[A-Za-z0-9]+")


@dataclass(frozen=True)
class Taken:
    """A try at a request whose files a call of the ledger already holds in a folder."""

    folder: Path
    attempt: int


def attempt_stem(step_id: str, attempt: int) -> str:
    """The file name, without its suffix, of the files of the `attempt`-th call of a request."""
    require_text(step_id, "step_id")
    suffix = f"-t{require_whole(attempt, 'attempt', 1)}"
    # The cut leaves room for the `-1` to `-100` that a call with several files adds.
    room = MAX_STEM_CHARS - NUMBER_CHARS - len(suffix)
    return safe_stem(step_id)[:room].rstrip("._-") + suffix


def rank_of(call: Entry, calls: Iterable[Entry]) -> int:
    """The place of a call among the calls of its request, oldest first, from 1; refused and
    failed calls count, so that a name stands for one row of the ledger.
    """
    ordered = sorted({each.tool_use_id: each for each in calls}.values(), key=_age)
    places = [each.tool_use_id for each in ordered]
    if call.tool_use_id not in places:
        raise ValueError(f"the call {call.tool_use_id} is not one of the calls of its request")
    return places.index(call.tool_use_id) + 1


def attempt_of(step_id: str, call: Entry, calls: Iterable[Entry]) -> int:
    """The number of the try a call is: the one in the names of its files, else its place."""
    require_text(step_id, "step_id")
    for file in call.files:
        taken = _taken_by(step_id, file.get("path"))
        if taken is not None:
            return taken.attempt
    return rank_of(call, calls)


def taken_before(step_id: str, call: Entry, entries: Iterable[Entry]) -> tuple[Taken, ...]:
    """The tries of a request that calls older than `call` have files of, by the names the ledger
    recorded. A request whose input was edited loses the link to its older calls (only a Seedance
    call carries a marker that ties it to its request), but their files keep their numbers.
    """
    require_text(step_id, "step_id")
    found: list[Taken] = []
    for entry in entries:
        if _age(entry) >= _age(call):
            continue
        for file in entry.files:
            taken = _taken_by(step_id, file.get("path"))
            if taken is not None:
                found.append(taken)
    LOG.debug("request %s: %d older file(s) hold a number of a try", step_id, len(found))
    return tuple(found)


def _age(entry: Entry) -> tuple[float, str]:
    return (entry.started_at, entry.tool_use_id)


def _taken_by(step_id: str, recorded: object) -> Taken | None:
    if not isinstance(recorded, str) or not recorded.strip():
        return None
    path = Path(os.path.normpath(recorded))
    named = _NAMED.fullmatch(path.name)
    if named is None:
        return None
    attempt = int(named["attempt"])
    # The name must be the one this request would give, not that of another whose id starts alike.
    if named["stem"] != attempt_stem(step_id, attempt):
        return None
    return Taken(path.parent, attempt)
