"""The chain of an old request in the old plan: its fixes and redraws, and which call may stand."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

from falkit.file_review import Review
from falkit.journal_calls import JournalCall
from falkit.judge_chain import chain_root
from falkit.ledger_entry import Entry
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus, StepStatus, Take, output_url
from falkit.text import clipped
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

_REASON_CHARS = 80


@dataclass(frozen=True)
class NoStand:
    """Why no call of the old plan may stand for a request; `refused` apart from a plain skip."""

    why: str
    refused: bool = False


def _verdicts(entry: Entry) -> list[Review]:
    """The latest verdict on each file of the call that anybody judged."""
    verdicts: list[Review] = []
    for file in entry.files:
        digest = file.get("sha256")
        review = entry.review_of(digest) if is_sha256(digest) else None
        if review is not None:
            verdicts.append(review)
    return verdicts


@dataclass(frozen=True)
class Stand:
    """What the verdicts on one old call come to."""

    # The clause that says who sent the call back and why; None where nobody did.
    redo: str | None
    # True where the judge or a user passed it: the word that a repair or a redraw has to carry.
    vouched: bool
    # True once anybody, a person or the judge, has said anything about the call.
    judged: bool

    def problem(self, *, chained: bool) -> str | None:
        """Why the call may not stand, as a clause after its name; None where it may."""
        if self.redo is not None:
            return self.redo
        # A fix or a redraw exists because something was wrong, so in a chain somebody vouches.
        if chained and not self.vouched:
            return "was not passed by the judge or by a user"
        return None


def _said(reason: str | None) -> str:
    return clipped(reason or "no reason given", _REASON_CHARS)


def stand_of(entry: Entry, call: JournalCall | None) -> Stand:
    """The ledger holds the verdicts of people; the journal holds the judge's and who said what."""
    verdicts = _verdicts(entry)
    sent_back = next((review for review in verdicts if review.verdict == "redo"), None)
    redo = None if sent_back is None else f"was judged redo: {_said(sent_back.reason)}"
    if call is None:
        return Stand(redo, False, bool(verdicts))
    if redo is None and call.standing() == "redo":
        row = next((r for r in reversed(call.verdicts) if r.text("verdict") == "redo"), None)
        if row is not None:
            redo = f"was judged redo by the {row.text('by')}: {_said(row.text('reason'))}"
    vouched = "pass" in (call.standing("judge"), call.standing("user"))
    return Stand(redo, vouched, bool(verdicts) or call.standing() is not None)


@dataclass(frozen=True)
class Link:
    """One request of a chain in the old plan, with the verified take that stands for it."""

    step: Step
    take: Take
    media: Mapping[str, str] = field(default_factory=dict)

    @property
    def fix_step(self) -> str | None:
        return self.step.id if self.step.fixes is not None else None

    @property
    def redraw_step(self) -> str | None:
        return self.step.id if self.step.redraws is not None else None


@dataclass(frozen=True)
class Counterpart:
    """The request of the old plan that the new one continues, and the takes that may stand in."""

    step: Step
    # The verified takes of the request, its fixes and its redraws, in the order of the file.
    links: tuple[Link, ...]
    # True where the old plan reworked this request, so the call of a fix or redraw may stand in.
    chained: bool = False
    media: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Passed:
    """The call chosen to stand for the request, and where it came from."""

    link: Link
    stand: Stand
    # True where the call is the request's own and not that of a fix or redraw of it.
    is_head: bool

    @property
    def take(self) -> Take:
        return self.link.take

    @property
    def fix_step(self) -> str | None:
        return None if self.is_head else self.link.fix_step

    @property
    def redraw_step(self) -> str | None:
        return None if self.is_head else self.link.redraw_step


class OldChains:
    """Reads the old plan against the journal: which link of a request's chain may stand."""

    def __init__(self, old: PlanStatus, calls: Mapping[str, JournalCall]) -> None:
        self._old = old
        self._calls = calls

    def counterpart(self, step: Step, *, chained: bool) -> Counterpart | NoStand:
        """The request of the old plan with the passed takes that may stand for it, or why none."""
        item = self._old.status_of(step.id)
        if item is None:
            return NoStand("the old plan has no request of this id")
        if (item.step.kind, item.step.endpoint) != (step.kind, step.endpoint):
            return NoStand(
                f"the old request makes {item.step.kind} on {item.step.endpoint}, "
                f"not {step.kind} on {step.endpoint}"
            )
        members = self._chain_of(item) if chained else (item,)
        if len(members) > 1:
            return self._chain_counterpart(item, members)
        return self._plain_counterpart(item)

    def passed(self, step_id: str, found: Counterpart) -> Passed | NoStand:
        """The last call of the chain that may stand, or the refusal that says why none may."""
        problems: list[tuple[str, str]] = []
        for link in reversed(found.links):
            entry = link.take.entry
            stand = stand_of(entry, self._calls.get(entry.tool_use_id))
            problem = stand.problem(chained=found.chained)
            if problem is None:
                return Passed(link, stand, link.step.id == found.step.id)
            problems.append((link.step.id, problem))
        if not found.chained:
            return NoStand(f"the old take {problems[0][1]}", refused=True)
        told = "; ".join(f"{name} {problem}" for name, problem in problems)
        return NoStand(f"no picture of its chain in the old plan passed: {told}", refused=True)

    @staticmethod
    def _plain_counterpart(item: StepStatus) -> Counterpart | NoStand:
        chosen = item.chosen
        if chosen is None:
            return NoStand("the old plan has no call for it")
        if chosen.entry.state != "verified":
            return NoStand(f"its take in the old plan is {chosen.entry.state}")
        if output_url(chosen.entry) is None:
            return NoStand("its take in the old plan has no fetched or recorded output")
        return Counterpart(item.step, (Link(item.step, chosen, item.media),), media=item.media)

    @staticmethod
    def _chain_counterpart(
        item: StepStatus, members: tuple[StepStatus, ...]
    ) -> Counterpart | NoStand:
        links = tuple(
            Link(member.step, member.chosen, member.media)
            for member in members
            if member.chosen is not None
            and member.chosen.entry.state == "verified"
            and output_url(member.chosen.entry) is not None
        )
        if not links:
            return NoStand(
                "no picture of its chain in the old plan has a verified take with an output"
            )
        LOG.debug("chain of %s in the old plan: %s", item.step.id, [link.step.id for link in links])
        return Counterpart(item.step, links, chained=True, media=item.media)

    def _chain_of(self, item: StepStatus) -> tuple[StepStatus, ...]:
        """The request with its fixes and redraws in the old plan, in file order; itself if none."""
        plan = self._old.plan
        reworked = (
            each
            for each in plan.steps
            if (each.fixes or each.redraws) and chain_root(plan, each).id == item.step.id
        )
        found = [item]
        found.extend(
            status for each in reworked if (status := self._old.status_of(each.id)) is not None
        )
        return tuple(found)
