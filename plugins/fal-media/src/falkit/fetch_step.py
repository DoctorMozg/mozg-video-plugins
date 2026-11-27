"""Names the call of one request of a generation plan, by the matching `falkit plan status` uses."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from falkit.expect import Expect
from falkit.fetch_attempt import Taken, attempt_stem, rank_of, taken_before
from falkit.fetch_record import NotFetchableError
from falkit.ledger import LedgerFactory
from falkit.media_links import links_for
from falkit.plan_loader import read_plan
from falkit.plan_schema import PlanSchemas, SchemasFactory
from falkit.plan_status import status_as_sent
from falkit.text import clipped, quoted
from falkit.upload_records import UploadRecords, UploadRecordsFactory
from falkit.validate import require_text

LOG = logging.getLogger(__name__)

_IDS_SHOWN = 8
_ID_CHARS = 40


@dataclass(frozen=True)
class StepCall:
    """The call that stands for a request of the plan, what the request promised, and where the
    plan has its files go.
    """

    tool_use_id: str
    expect: Expect
    step_id: str
    # The folder the plan names for the request; None while it names none.
    folder: Path | None
    # The place of the call among the calls of the request in the ledger, oldest first, from 1.
    rank: int
    # The tries that older calls already hold files of.
    taken: tuple[Taken, ...]
    # What the journal files with the outcome: the plan, its film folder and the shot's context.
    plan_id: str = ""
    film: str | None = None
    context: Mapping[str, object] | None = None

    def attempt_in(self, directory: Path) -> int:
        """The number of this try when its files go to `directory`: its place among the calls, or
        the one after the last try whose files lie there already, when that is later.
        """
        held = max((each.attempt for each in self.taken if each.folder == directory), default=0)
        return max(self.rank, held + 1)

    def stem_in(self, directory: Path) -> str:
        """The default name of its files in `directory`: `<request>-t<N>`."""
        return attempt_stem(self.step_id, self.attempt_in(directory))


@dataclass(frozen=True)
class StepCalls:
    """Every call of a request that the ledger holds for it, oldest first, and which one stands
    for the request: a result, else a job still out, else a failure.
    """

    calls: tuple[StepCall, ...]
    standing: str
    # The model endpoint of the request.
    endpoint: str = ""

    @property
    def chosen(self) -> StepCall:
        return next(each for each in self.calls if each.tool_use_id == self.standing)


class StepFinder:
    """Matches a plan to the ledger the way the plan commands do, to find the call of a request."""

    def __init__(
        self,
        ledger: LedgerFactory,
        schemas: SchemasFactory,
        uploads: UploadRecordsFactory = UploadRecords.at_default_home,
    ) -> None:
        # Each is opened when a lookup needs it, so a wrong option fails before any of them.
        self._ledger = ledger
        self._schemas = schemas
        self._uploads = uploads

    def find(self, path: Path, step_id: str) -> StepCalls:
        """The calls of the request; a request without one raises NotFetchableError."""
        wanted = require_text(step_id, "step_id")
        plan = read_plan(path)
        schemas = PlanSchemas(self._schemas())
        links = links_for(plan, self._uploads)
        state = self._ledger().snapshot()
        status = status_as_sent(plan, state, schemas, links)
        resolved = status.plan
        # The plan id and the asked id come from a file and a command line: cut before shown.
        named, asked = quoted(resolved.plan_id), quoted(wanted)
        found = status.status_of(wanted)
        if found is None:
            ids = ", ".join(clipped(step.id, _ID_CHARS) for step in resolved.steps[:_IDS_SHOWN])
            more = ", ..." if len(resolved.steps) > _IDS_SHOWN else ""
            raise ValueError(
                f"the plan {named} has no request {asked}; its requests are {ids}{more}"
            )
        chosen = found.chosen
        if chosen is None:
            LOG.info("request %s of plan %s has no call in the ledger", asked, named)
            hint = (
                "; the calls marked for it were made with another input, "
                "and `falkit plan status` shows them"
                if found.altered
                else ""
            )
            raise NotFetchableError(
                f"the request {asked} has no call in the ledger yet, so there is "
                f"nothing to fetch{hint}"
            )
        LOG.info(
            "request %s of plan %s has %d call(s), %s stands for it",
            asked,
            named,
            len(found.takes),
            chosen.entry.tool_use_id,
        )
        film = resolved.film()
        context = found.step.context
        calls = tuple(
            StepCall(
                take.entry.tool_use_id,
                found.step.expect,
                found.step.id,
                resolved.folder_of(found.step),
                rank_of(take.entry, found.entries),
                taken_before(found.step.id, take.entry, state.entries.values()),
                resolved.plan_id,
                None if film is None else str(film),
                None if context is None else context.as_dict(),
            )
            for take in sorted(found.takes, key=lambda each: each.entry.started_at)
        )
        return StepCalls(calls, chosen.entry.tool_use_id, found.step.endpoint)
