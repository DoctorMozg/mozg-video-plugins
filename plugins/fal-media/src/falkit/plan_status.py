"""Where each request of a plan stands: calls matched by (endpoint, input_sha256), or adopted."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import product
from typing import Protocol

from falkit.ledger_derived import has_file_for
from falkit.ledger_entry import Adoption, Entry
from falkit.ledger_money import Totals, totals_of
from falkit.ledger_pick import TakePick
from falkit.ledger_state import LedgerState
from falkit.media_links import FetchedSource, MediaResolver, fetched_source
from falkit.plan_defaults import resolve_plan
from falkit.plan_input import (
    MarkerSlot,
    MediaUse,
    PlannedInput,
    media_in,
    parse_marker,
    planned_input,
    ref_key,
)
from falkit.plan_model import Plan, Step
from falkit.plan_order import waits_for
from falkit.plan_schema import PlanSchemas

LOG = logging.getLogger(__name__)

PLANNED = "planned"
# How well a take stands for its request: a verified file beats a fetched one, and so on down.
_STANDING = {"verified": 4, "fetched": 3, "completed": 2}
_IN_FLIGHT_STANDING = 1


def output_urls(entry: Entry) -> list[str]:
    """The links of a call's pictures in order: the fetched files', else the job's outputs."""
    fetched = [file.get("url") for file in entry.files]
    links = [url for url in fetched if isinstance(url, str) and url]
    return links or [output.url for output in entry.urls]


def output_url(entry: Entry) -> str | None:
    """The link that `@ref:` gives to later requests: the fetched file's, else the first output."""
    links = output_urls(entry)
    return links[0] if links else None


@dataclass(frozen=True)
class Take:
    """A ledger entry that is a try at a request; `attempt` is set where the marker names one."""

    entry: Entry
    attempt: int | None
    # Set for a call that was made for another plan file and stands for this request by adoption.
    adopted: Adoption | None = None
    # True where the user applied a pick that names this call as the kept take of the request.
    kept: bool = False
    # True where a finding that nobody accepted holds the file, so the cut does not use it.
    held: bool = False

    @property
    def passed(self) -> bool:
        """Some file of the call has the verdict pass: the latest verdict of a file stands."""
        shas = (record.get("sha256") for record in self.entry.files)
        reviews = (self.entry.review_of(sha) for sha in shas if isinstance(sha, str))
        return any(review is not None and review.verdict == "pass" for review in reviews)

    @property
    def sent_back(self) -> bool:
        """Some file of the call has the verdict redo."""
        shas = (record.get("sha256") for record in self.entry.files)
        reviews = (self.entry.review_of(sha) for sha in shas if isinstance(sha, str))
        return any(review is not None and review.verdict == "redo" for review in reviews)

    @property
    def standing(self) -> tuple[int, int, int, int, int, float]:
        """A take no finding holds, then the one an applied pick names, then a passed one, then the
        fuller result, then the newer try. A take sent back does not stand while a passed one does.
        The ledger export and `dvr-manifest bind` cut from the same take."""
        rank = _STANDING.get(self.entry.state, _IN_FLIGHT_STANDING if self.entry.in_flight else 0)
        return (
            int(not self.held),
            int(self.kept and not self.sent_back),
            int(self.passed),
            rank,
            self.attempt or 0,
            self.entry.started_at,
        )


def best_take(takes: Iterable[Take]) -> Take | None:
    """The try that stands for the request: a result, else a job still out, else a failure."""
    return max(takes, key=lambda take: take.standing, default=None)


@dataclass(frozen=True)
class StepStatus:
    """A request of the plan with every ledger entry that belongs to it."""

    step: Step
    takes: tuple[Take, ...]
    altered: tuple[Entry, ...]
    waiting_for: tuple[str, ...]
    next_attempt: int | None
    # Its local forms by their text: the address of the upload each stands for, or none yet.
    media: Mapping[str, str] = field(default_factory=dict)
    unrecorded: tuple[str, ...] = ()
    # Where its endpoint takes a take's marker; None for an endpoint that takes none.
    slot: MarkerSlot | None = None

    @property
    def next_marker(self) -> str | int | None:
        """The marker the next take writes into its input, by which the ledger finds it again."""
        if self.slot is None or self.next_attempt is None:
            return None
        return self.slot.value(self.step.id, self.next_attempt)

    @property
    def chosen(self) -> Take | None:
        return best_take(self.takes)

    @property
    def state(self) -> str:
        chosen = self.chosen
        return PLANNED if chosen is None else chosen.entry.state

    @property
    def entries(self) -> tuple[Entry, ...]:
        return (*(take.entry for take in self.takes), *self.altered)

    @property
    def in_flight(self) -> bool:
        """A job of this request is out, whether or not its input is still the planned one."""
        return any(entry.in_flight for entry in self.entries)

    @property
    def money(self) -> Totals:
        return totals_of(self.entries)


@dataclass(frozen=True)
class PlanStatus:
    """The plan against the ledger: its requests, the calls that match none, the ledger's damage."""

    plan: Plan
    steps: tuple[StepStatus, ...]
    ad_hoc: tuple[Entry, ...]
    outputs: Mapping[str, str] = field(default_factory=dict)
    damaged_lines: int = 0
    cut_off_row: bool = False
    # False when the upload records have a line that could not be read, so an upload may be unseen.
    uploads_intact: bool = True
    # What the checks found wrong with the input of a request, by id; the ledger knows none of it.
    input_problems: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # The file a `@tail:` of a request is cut from: the fetched file of its best take, by id.
    sources: Mapping[str, FetchedSource] = field(default_factory=dict)
    # Takes made of each key request as candidates for a pick; 1 until the user's count is read.
    candidates: int = 1
    # The latest pick between passed takes of a request, by its id, offered or applied.
    picks: Mapping[str, TakePick] = field(default_factory=dict)
    # Whether the ledger holds a call that names a request id, the plan's own or not: a
    # re-exported plan may carry no request of that id while the ledger holds its paid calls.
    has_calls_named: Callable[[str], bool] = field(
        default=lambda step_id: False, compare=False, repr=False
    )

    def status_of(self, step_id: str) -> StepStatus | None:
        return next((item for item in self.steps if item.step.id == step_id), None)

    @property
    def in_flight(self) -> bool:
        return any(item.in_flight for item in self.steps)

    @property
    def money(self) -> Totals:
        return totals_of(entry for item in self.steps for entry in item.entries)

    @property
    def ad_hoc_money(self) -> Totals:
        return totals_of(self.ad_hoc)


def takes_wanted(item: StepStatus, candidates: int) -> int:
    """The calls a request is planned to get: the count for a key request whose takes carry a
    marker, so each is told apart; one for any other."""
    if item.step.key is None or item.slot is None:
        return 1
    return max(1, candidates)


def candidate_calls(item: StepStatus, candidates: int) -> tuple[Entry, ...]:
    """The calls of a request that are its planned takes: the first ones, by when each began."""
    ordered = sorted(item.entries, key=lambda entry: (entry.started_at, entry.tool_use_id))
    return tuple(ordered[: takes_wanted(item, candidates)])


def seeded_takes(
    plan: Plan, slots: Mapping[str, MarkerSlot], entries: Iterable[Entry]
) -> dict[tuple[str, str], tuple[str, int]]:
    """The seed markers of the ledger that a take of the plan sent, to that request and take."""
    held: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        if entry.marker is not None:
            held[entry.endpoint].add(entry.marker)
    found: dict[tuple[str, str], tuple[str, int]] = {}
    for step in plan.steps:
        slot = slots.get(step.endpoint)
        markers = held.get(step.endpoint)
        if slot is None or slot.seeds is None or not markers:
            continue
        # Takes are numbered on from the highest one found, so none lies past the endpoint's count.
        for attempt in range(1, len(markers) + 1):
            try:
                seed = str(slot.value(step.id, attempt))
            except ValueError:
                LOG.debug("request %s cannot carry a marker for take %d", step.id, attempt)
                break
            if seed in markers:
                found[(step.endpoint, seed)] = (step.id, attempt)
    return found


def _names(pick: TakePick, entry: Entry) -> bool:
    """The pick names this call and the bytes of one of its files."""
    return entry.tool_use_id == pick.take and any(
        record.get("sha256") == pick.sha256 for record in entry.files
    )


def _is_verified(takes: Sequence[Take]) -> bool:
    best = best_take(takes)
    return best is not None and best.entry.state == "verified"


@dataclass(frozen=True)
class Seen:
    """A request as the walk reaches it: what it would send, the takes it has, the calls taken."""

    step: Step
    # The input without a take marker, which is the one an adoption is tied to.
    sent: PlannedInput
    takes: tuple[Take, ...]
    claimed: Collection[str]
    # True where a request of the plan fixes or redraws this one: the plan keeps a chain of its own.
    reworked: bool = False


class Adopter(Protocol):
    """Names, request by request, the passed call of another plan file that stands for it."""

    def propose(self, seen: Seen) -> Adoption | None: ...


@dataclass(frozen=True)
class _Linked:
    """The local forms of a step: the addresses each was uploaded under, and those not yet."""

    # Every address of each form, the newest first; a call may have sent any of them.
    addresses: Mapping[str, tuple[str, ...]]
    unrecorded: tuple[str, ...]

    @property
    def urls(self) -> dict[str, str]:
        """The newest address of each form: the one the next call is sent under."""
        return {text: found[0] for text, found in self.addresses.items()}

    def variants(self) -> Iterator[dict[str, str]]:
        """Each way the forms could have been addressed, the newest addresses first."""
        texts = list(self.addresses)
        for chosen in product(*(self.addresses[text] for text in texts)):
            yield dict(zip(texts, chosen, strict=True))


class _Matcher:
    """Walks the requests in file order, so each finds its calls with the outputs found before."""

    def __init__(
        self,
        plan: Plan,
        state: LedgerState,
        slots: Mapping[str, MarkerSlot],
        media: MediaResolver | None = None,
        adopter: Adopter | None = None,
    ) -> None:
        self._plan = plan
        self._state = state
        self._slots = slots
        self._media = media
        self._adopter = adopter
        self._entries = tuple(state.entries.values())
        self._seeded = seeded_takes(plan, slots, self._entries)
        # Calls a user linked to this plan whose markers were written before markers were scoped.
        self._linked_calls = state.links_of(plan.plan_id)
        self._legacy: Mapping[str, MarkerSlot] = {
            endpoint: slot.scoped(None) for endpoint, slot in slots.items()
        }
        self._legacy_seeded = seeded_takes(plan, self._legacy, self._entries)
        self._index: dict[tuple[str, str], list[Entry]] = defaultdict(list)
        self._attempts: dict[tuple[str, str], set[int]] = defaultdict(set)
        for entry in self._entries:
            self._index[(entry.endpoint, entry.input_sha256)].append(entry)
            named = self._named(entry)
            if named is not None:
                self._attempts[(named[0], entry.endpoint)].add(named[1])
        self._claimed: set[str] = set()
        self._outputs: dict[str, str] = {}
        # What a `@tail:` is cut from: the fetched file of the best take of each request so far.
        self._sources: dict[str, FetchedSource] = {}
        self._linked: dict[int, _Linked] = {}

    def run(self) -> PlanStatus:
        takes = {step.index: self._takes_of(step) for step in self._plan.steps}
        altered = self._altered()
        verified = {step.id for step in self._plan.steps if _is_verified(takes[step.index])}
        steps = tuple(
            StepStatus(
                step,
                tuple(takes[step.index]),
                tuple(altered[step.index]),
                tuple(dep for dep in waits_for(step) if dep not in verified),
                self._next_attempt(step),
                self._linked[step.index].urls,
                self._linked[step.index].unrecorded,
                self._slots.get(step.endpoint),
            )
            for step in self._plan.steps
        )
        used = {entry.tool_use_id for item in steps for entry in item.entries}
        ad_hoc = tuple(entry for entry in reversed(self._entries) if entry.tool_use_id not in used)
        LOG.info(
            "plan %s against the ledger: %d of %d request(s) have calls, %d call(s) are ad hoc",
            self._plan.plan_id,
            sum(1 for item in steps if item.entries),
            len(steps),
            len(ad_hoc),
        )
        return PlanStatus(
            self._plan,
            steps,
            ad_hoc,
            dict(self._outputs),
            len(self._state.damaged),
            self._state.torn_tail is not None,
            sources=dict(self._sources),
            picks=self._state.picks_of(self._plan.plan_id),
            has_calls_named=self._has_calls_named,
        )

    def _has_calls_named(self, step_id: str) -> bool:
        """Whether a ledger call is marked for a request of this id, as `run` matches them."""
        if any(owner == step_id for owner, _ in self._attempts):
            return True
        for endpoint, slot in self._slots.items():
            markers = {entry.marker for entry in self._entries if entry.endpoint == endpoint}
            if slot.seeds is None or not markers:
                continue
            try:
                takes = range(1, len(markers) + 1)
                if any(str(slot.value(step_id, take)) in markers for take in takes):
                    return True
            except ValueError:
                LOG.debug("request %s cannot carry a marker on %s", step_id, endpoint)
        return False

    def _takes_of(self, step: Step) -> list[Take]:
        linked = self._linked[step.index] = self._link(step)
        takes: list[Take] = []
        for attempt in self._attempts_of(step):
            for planned in self._planned(step, attempt, linked):
                takes += self._claim(step, planned, attempt)
            if self._linked_calls and attempt is not None:
                for planned in self._planned(step, attempt, linked, self._legacy):
                    takes += self._claim(step, planned, attempt, self._linked_calls)
        takes += self._adopted(step, takes, linked)
        takes = self._with_kept(step, takes)
        self._remember_output(step, takes)
        return takes

    def _with_kept(self, step: Step, takes: list[Take]) -> list[Take]:
        """The take the user's applied pick names stands for the request over every other."""
        pick = self._state.picks_of(self._plan.plan_id).get(step.id)
        if pick is None or not pick.applied or pick.take is None:
            return takes
        return [replace(take, kept=_names(pick, take.entry)) for take in takes]

    def _link(self, step: Step) -> _Linked:
        """The upload of each local form of a step, asked for once."""
        addresses: dict[str, tuple[str, ...]] = {}
        unrecorded: list[str] = []
        for use in media_in(step.input):
            if use.text in addresses or use.text in unrecorded:
                continue
            found = self._uploads_of(use)
            if found:
                addresses[use.text] = found
            else:
                unrecorded.append(use.text)
        return _Linked(addresses, tuple(unrecorded))

    def _uploads_of(self, use: MediaUse) -> tuple[str, ...]:
        # A malformed form, or no way to look, leaves the form unrecorded rather than sent as text.
        if use.form is None or self._media is None:
            return ()
        return self._media.urls_of(use.form, self._sources)

    def _planned(
        self,
        step: Step,
        attempt: int | None,
        linked: _Linked,
        slots: Mapping[str, MarkerSlot] | None = None,
    ) -> Iterator[PlannedInput]:
        """The inputs the request could have had at this take, one for each address the bytes of
        its local forms went up under; none where no call could have sent it."""
        try:
            by = self._slots if slots is None else slots
            marker = None if attempt is None else by[step.endpoint].value(step.id, attempt)
        except ValueError:
            LOG.debug("request %s cannot carry a marker for take %d", step.id, attempt)
            return
        for urls in linked.variants():
            planned = planned_input(step, self._outputs, marker, urls)
            if not (planned.unresolved or planned.unrecorded):
                yield planned

    def _claim(
        self,
        step: Step,
        planned: PlannedInput,
        attempt: int | None,
        only: frozenset[str] | None = None,
    ) -> list[Take]:
        """The calls with this input that no earlier request has taken; `only` limits them."""
        found = self._index.get((step.endpoint, planned.sha256), ())
        free = [
            entry
            for entry in found
            if entry.tool_use_id not in self._claimed
            and (only is None or entry.tool_use_id in only)
        ]
        self._claimed.update(entry.tool_use_id for entry in free)
        return [Take(entry, attempt) for entry in free]

    def _adopted(self, step: Step, own: Sequence[Take], linked: _Linked) -> list[Take]:
        """The passed calls of another plan file that stand for the request: held, then proposed."""
        held = self._state.adoptions_of(self._plan.plan_id, step.id)
        if not held and self._adopter is None:
            return []
        sent = planned_input(step, self._outputs, None, linked.urls)
        found: list[Take] = []
        if not (sent.unresolved or sent.unrecorded):
            # An adoption holds only for the input it was made for; any other wording voids it.
            # The bytes may have gone up again since, so any address of them is the same input.
            made_for = {planned.sha256 for planned in self._planned(step, None, linked)}
            for adoption in held:
                if adoption.input_sha256 in made_for:
                    found += self._adopt(step, adoption)
        if self._adopter is not None:
            reworked = any(step.id in (each.fixes, each.redraws) for each in self._plan.steps)
            seen = Seen(step, sent, (*own, *found), self._claimed, reworked)
            proposal = self._adopter.propose(seen)
            if proposal is not None:
                found += self._adopt(step, proposal)
        return found

    def _adopt(self, step: Step, adoption: Adoption) -> list[Take]:
        entry = self._state.entry(adoption.tool_use_id)
        if entry is None or entry.state != "verified":
            LOG.warning(
                "adopted call %s is not a verified call of the ledger", adoption.tool_use_id
            )
            return []
        if entry.tool_use_id in self._claimed and not has_file_for(entry, step.id):
            LOG.info(
                "adopted call %s already stands for a request, so %s is left",
                entry.tool_use_id,
                step.id,
            )
            return []
        self._claimed.add(entry.tool_use_id)
        named = self._named(entry)
        attempt = named[1] if named is not None and named[0] == step.id else None
        return [Take(entry, attempt, adoption)]

    def _remember_output(self, step: Step, takes: Sequence[Take]) -> None:
        best = best_take(takes)
        links = [] if best is None else output_urls(best.entry)
        for number, url in enumerate(links, 1):
            self._outputs[ref_key(step.id, number)] = url
        source = None if best is None else fetched_source(best.entry)
        if source is not None:
            self._sources[step.id] = source

    def _named(self, entry: Entry) -> tuple[str, int] | None:
        """The request and take a call's marker names; a seed is looked up, not read."""
        slots: Mapping[str, MarkerSlot] = self._slots
        seeded = self._seeded
        if entry.tool_use_id in self._linked_calls:
            slots, seeded = self._legacy, self._legacy_seeded
        slot = slots.get(entry.endpoint)
        if slot is None:
            return parse_marker(entry.marker)
        if slot.seeds is None:
            return slot.named(entry.marker)
        return seeded.get((entry.endpoint, entry.marker or ""))

    def _attempts_of(self, step: Step) -> Sequence[int | None]:
        slot = self._slots.get(step.endpoint)
        if slot is None:
            return [None]
        marked = sorted(self._attempts[(step.id, step.endpoint)])
        # Calls made before the seed marked a take carry none, and still stand for the request.
        return marked if slot.seeds is None else [None, *marked]

    def _altered(self) -> dict[int, list[Entry]]:
        """Calls marked for a request, on its endpoint, whose input is no longer the planned one."""
        found: dict[int, list[Entry]] = defaultdict(list)
        for entry in self._entries:
            named = self._named(entry)
            step = None if named is None else self._plan.step(named[0])
            if step is None or step.endpoint != entry.endpoint or step.endpoint not in self._slots:
                continue
            if entry.tool_use_id not in self._claimed:
                found[step.index].append(entry)
        return found

    def _next_attempt(self, step: Step) -> int | None:
        if step.endpoint not in self._slots:
            return None
        return max(self._attempts[(step.id, step.endpoint)], default=0) + 1


def build_status(
    plan: Plan,
    state: LedgerState,
    slots: Mapping[str, MarkerSlot],
    media: MediaResolver | None = None,
    *,
    adopter: Adopter | None = None,
) -> PlanStatus:
    """Matches the ledger's calls to the requests; `slots` says where each endpoint takes a marker.

    Local forms become their upload addresses before hashing; one with none has no call to match.
    """
    return _Matcher(plan, state, slots, media, adopter).run()


def status_as_sent(
    plan: Plan,
    state: LedgerState,
    schemas: PlanSchemas,
    media: MediaResolver | None = None,
    *,
    adopter: Adopter | None = None,
) -> PlanStatus:
    """The ledger against the plan as `plan next` sends it, so the calls it made are found."""
    # A plan that was resolved before resolves to itself, so a checked plan may come here too.
    resolved = resolve_plan(plan, schemas).plan
    return build_status(resolved, state, schemas.marked(resolved), media, adopter=adopter)
