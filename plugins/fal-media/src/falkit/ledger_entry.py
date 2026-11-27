"""What the ledger knows about one billable call, and about the budget and the damage around it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, get_args

from falkit.file_review import Review
from falkit.flagged import Flagged

EntryState = Literal[
    "reserved",
    "pending",
    "completed",
    "fetched",
    "verified",
    "refused",
    "failed",
    "cancelled",
    "orphaned",
    "released",
]
ENTRY_STATES: tuple[EntryState, ...] = get_args(EntryState)

# The call is out and nobody knows how it ended.
IN_FLIGHT_STATES: frozenset[str] = frozenset({"reserved", "pending", "orphaned"})
# No hook has seen a reply: the call may not have been sent at all.
UNANSWERED_STATES: frozenset[str] = frozenset({"reserved", "orphaned"})
# The job ran and made something, whatever happened to the files after.
RESULT_STATES: frozenset[str] = frozenset({"completed", "fetched", "verified"})
# A submit that ends in one of these may still have queued the job, so its price stays held.
AMBIGUOUS_ERRORS: frozenset[str] = frozenset({"timeout", "unclassified"})


@dataclass(frozen=True)
class OutputUrl:
    """A link to a file the job made, and where in the reply it was found."""

    path: str
    url: str


@dataclass(frozen=True)
class Entry:
    """One billable call, as the rows about it add up. The rows are the truth, not this object."""

    tool_use_id: str
    tool: str
    endpoint: str
    input_sha256: str
    usd_reserved: float
    started_at: float
    state: EntryState = "reserved"
    ended_at: float | None = None
    request_id: str | None = None
    status_url: str | None = None
    response_url: str | None = None
    cancel_url: str | None = None
    marker: str | None = None
    cwd: str | None = None
    session: str | None = None
    late: bool = False
    asked: bool = False
    last_status: str | None = None
    urls: tuple[OutputUrl, ...] = ()
    files: tuple[Mapping[str, object], ...] = ()
    # The latest verdict on each of the files above, kept apart so that a fetch cannot lose it.
    reviews: tuple[Review, ...] = ()
    verified_usd: float | None = None
    settled_usd: float | None = None
    error_kind: str | None = None
    error_phase: str | None = None
    error_message: str | None = None
    # What fal said of the input it flagged, kept for a content refusal only.
    error_flagged: Flagged | None = None
    reason: str | None = None
    settle_reason: str | None = None
    # The end of a session freed the hold, and no person has looked the call up since.
    released_unchecked: bool = False
    # What the endpoint's own rewriter made of the prompt, when its answer said so.
    expanded_prompt: str | None = None
    # Files made on this machine from the files above, as the contract holds them.
    derived: tuple[Mapping[str, object], ...] = ()

    @property
    def in_flight(self) -> bool:
        return self.state in IN_FLIGHT_STATES

    @property
    def unanswered_ask(self) -> bool:
        """The person was asked about the call and no hook has seen it since: it may be declined."""
        return self.asked and self.state in UNANSWERED_STATES

    @property
    def has_result(self) -> bool:
        return self.state in RESULT_STATES

    @property
    def flagged_sentence(self) -> str | None:
        """Whose filter flagged which input, while the call stands refused; None if fal said not."""
        if self.error_flagged is None or self.error_kind is None or self.state != "refused":
            return None
        return self.error_flagged.sentence(self.error_kind)

    @property
    def failed_free(self) -> bool:
        """The call was turned away before any work: a clear error on the call itself."""
        if self.state not in ("refused", "failed") or self.error_phase != "call":
            return False
        if self.tool == "run_model":
            # A synchronous run does its work before it answers, so only a bad request is free.
            return self.error_kind == "validation"
        return self.error_kind not in AMBIGUOUS_ERRORS

    def review_of(self, sha256: str) -> Review | None:
        """The verdict on the file with these bytes, or None where nobody judged it."""
        return next((review for review in self.reviews if review.sha256 == sha256), None)


@dataclass(frozen=True)
class Adoption:
    """A passed call that stands for a request of another plan file whose wording changed, or a
    lone call made outside any plan that stands for it on the user's word."""

    tool_use_id: str
    plan_id: str
    step_id: str
    # Of the request's input as the new plan sends it, take marker aside; the adoption holds for it.
    input_sha256: str
    # The plan file the call came from; all three are None for a lone call.
    from_plan_id: str | None
    from_file_sha256: str | None
    from_file: str | None
    reason: str
    at: float
    # The repairing request whose call stands for the request when the old plan fixed that picture.
    fix_step: str | None = None
    # The redrawing request whose call stands for it when the old plan drew that request again.
    redraw_step: str | None = None

    def __post_init__(self) -> None:
        named = (self.from_plan_id, self.from_file_sha256, self.from_file)
        given = [each is not None for each in named]
        if any(given) and not all(given):
            raise ValueError("an adoption names its old plan file in full, or none of it")

    @property
    def lone(self) -> bool:
        """The call was made outside any plan and stands by the user's word alone."""
        return self.from_file is None

    @property
    def origin(self) -> str:
        """Where the call came from, as a person reads it: the old plan file, or a lone call."""
        source = "a lone call" if self.from_file is None else self.from_file
        return source if self.via is None else f"{source}, {self.via}"

    @property
    def via(self) -> str | None:
        """Which request of the old chain the call is of, as `fix s1-fix1`; None for the request."""
        if self.fix_step is not None:
            return f"fix {self.fix_step}"
        if self.redraw_step is not None:
            return f"redraw {self.redraw_step}"
        return None


@dataclass(frozen=True)
class Allowance:
    """Retakes the user allowed in their own words: money, tries and a last day, all of them."""

    usd: float
    tries: int
    until: str
    reason: str


@dataclass(frozen=True)
class UnheardAsk:
    """A question the guard refused to put where nobody would see it, and the person's later yes."""

    call: str
    endpoint: str
    input_sha256: str
    denied_at: float
    approved_at: float | None = None


# Takes made of each key request as candidates for a pick; 1 opts out, and no row means the default.
CANDIDATE_COUNTS: tuple[int, ...] = (1, 2, 3)
DEFAULT_CANDIDATES = 2


@dataclass(frozen=True)
class Candidates:
    """The user's count of candidate takes for the key requests of one plan file, by its bytes."""

    plan_id: str
    plan_sha256: str
    keys: tuple[str, ...]
    n: int
    at: float


@dataclass(frozen=True)
class Budget:
    """The caps the person set. The latest budget row replaces the earlier ones as a whole."""

    total_usd: float
    daily_usd: float | None
    confirm_above_usd: float
    since: str | None
    set_at: float
    allowance: Allowance | None = None


@dataclass(frozen=True)
class DamagedLine:
    """A line of the ledger that is not a valid row, kept by size and hash instead of by text."""

    line_number: int
    length: int
    sha256: str
    reason: str
    # The later falkit that wrote it, when an upgrade is all that is needed to read it.
    newer_writer: str | None = None


# "billed" is an orphan that a person found paid for, whose result nobody has recorded.
DuplicateKind = Literal["in_flight", "finished", "billed", "error"]


@dataclass(frozen=True)
class Duplicate:
    """An earlier call with the same endpoint and input, and what it means for a new one."""

    kind: DuplicateKind
    entry: Entry
