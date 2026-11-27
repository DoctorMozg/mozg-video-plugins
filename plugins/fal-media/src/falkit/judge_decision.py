"""What follows from an answer: pass, a fix or a redraw, or a flag for the person; and a relip,
which the person alone decides on a take whose picture passed."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Final, Literal

from falkit.judge_answer import Answer
from falkit.judge_motion import BAD_START_KEY
from falkit.judge_standing import (
    MAX_FIXES,
    MAX_REDRAWS,
    FirstFrame,
    Standing,
    fix_blocker,
    redraw_blocker,
    restage_advice,
    standing_of,
)
from falkit.lip_offset import NOT_FOLLOWING, OUTSIDE, Band, LipOffset, LipSyncRules
from falkit.plan_status import PlanStatus

LOG = logging.getLogger(__name__)

Decision = Literal["pass", "fix", "redraw", "flag", "relip"]
QcSeverity = Literal["fyi", "issue", "blocker"]
__all__ = [
    "MAX_FIXES",
    "MAX_REDRAWS",
    "QC_SEVERITY",
    "Decision",
    "Faults",
    "FirstFrame",
    "QcSeverity",
    "RelipOffer",
    "Standing",
    "Verdict",
    "decide",
    "fixes_under_way",
    "relip_offer",
    "relip_verdict",
    "standing_of",
    "verdict_for",
]

# A take is flagged for major faults alone, so a flag blocks only through a failed critical
# question; a major one, a bad start included, is an issue that shows and holds nothing.
QC_SEVERITY: Final[Mapping[str, QcSeverity]] = MappingProxyType(
    {"critical": "blocker", "major": "issue", "minor": "fyi"}
)


def fixes_under_way(decision: object) -> bool:
    """A fix, a redraw or a relip replaces the file, so every finding of its record is fixed."""
    return decision in ("fix", "redraw", "relip")


@dataclass(frozen=True)
class Faults:
    """The failed critical and major questions of an answer, counted by what decides on them."""

    acting: int
    critical: int = 0
    bad_starts: int = 0
    # Those the first frame the take was sent shows too.
    inherited: int = 0
    # A failed framing question that acts: only a first or last frame is asked it as major.
    framing: int = 0
    # Those of the inherited faults that are framing: an edit of the first frame keeps the camera.
    inherited_framing: int = 0
    # A failed question that a reference picture is copied by: an edit would repeat the copy.
    copies: int = 0
    # The tags of the acting faults, which a redraw is compared with the chain's earlier ones by.
    tags: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        counts = (
            self.acting,
            self.critical,
            self.bad_starts,
            self.inherited,
            self.framing,
            self.copies,
        )
        if min(*counts, self.inherited_framing) < 0:
            raise ValueError(f"fault counts must not be negative, got {self}")
        if (
            max(self.critical, self.bad_starts, self.inherited, self.framing, self.copies)
            > self.acting
        ):
            raise ValueError(f"no count of faults can exceed the {self.acting} acting, got {self}")
        if self.inherited_framing > self.inherited:
            raise ValueError(f"the framing among the inherited cannot exceed them, got {self}")

    @classmethod
    def of(cls, answer: Answer) -> Faults:
        acting = answer.acting
        return cls(
            len(acting),
            sum(entry.severity == "critical" for entry in acting),
            sum(entry.question.key == BAD_START_KEY for entry in acting),
            sum(entry.in_first_frame for entry in acting),
            sum(entry.framing for entry in acting),
            sum(entry.in_first_frame and entry.framing for entry in acting),
            sum(entry.copies for entry in acting),
            frozenset(answer.tags()),
        )


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    why: str


def _flag(why: str) -> Verdict:
    return Verdict("flag", why)


def _frame_blocker(faults: Faults, frame: FirstFrame | None) -> str | None:
    """Why a fault the first frame shows cannot be mended there, in a line; None when it can."""
    if faults.inherited == 0:
        return None
    gone = "its first frame is not a picture that this plan makes"
    found = FirstFrame(None, gone, gone) if frame is None else frame
    # A fault of framing needs the camera moved, so its frame is drawn again and not edited.
    redrawn = faults.inherited_framing > 0
    blocker = found.redraw_blocker if redrawn else found.blocker
    if blocker is None:
        return None
    if found.cut:
        # Its take is drawn again whatever the fault, and a cut frame holds that blocker alone.
        cut_from = found.request
        return (
            f"its first frame, cut from {cut_from}, shows the fault too, and {cut_from} cannot "
            f"be drawn again first: {blocker}"
        )
    what = "its first frame" if found.request is None else f"its first frame {found.request}"
    how = "drawn again" if redrawn else "fixed"
    return f"{what} shows the fault too, and cannot be {how} first: {blocker}"


def _mend_first(faults: Faults, frame: FirstFrame | None) -> str:
    """How the first frame is mended before the take is drawn again; empty when it is not."""
    if not faults.inherited:
        return ""
    if frame is not None and frame.cut:
        return f", after a redraw of {frame.request}, the take its first frame is cut from"
    return f", after a {'redraw' if faults.inherited_framing else 'fix'} of its first frame"


def _repeated(faults: Faults, standing: Standing) -> str | None:
    """Why another redraw would only reword: a redraw failed again with no tag the chain had not
    already failed on, so the judge found nothing new to say in the prompt."""
    if not standing.is_redraw or not faults.tags or not faults.tags <= standing.earlier_tags:
        return None
    tags = ", ".join(sorted(faults.tags))
    return (
        f"this redraw failed again on {tags}, as the draw before it did, so another redraw would "
        "only change words; change an input first (the reference pictures, Image 1, the size or "
        f"the endpoint), or flag it for the person; {restage_advice(standing.root)}"
    )


def _redraw(faults: Faults, standing: Standing, reason: str) -> Verdict:
    """A redraw of the request, if its chain, its takers and its first frame allow one."""
    capped = redraw_blocker(standing)
    if capped is not None and standing.redraws_in_chain >= standing.redraw_limit:
        return _flag(f"{capped}; {restage_advice(standing.root)}")
    own = capped or _repeated(faults, standing)
    if own is not None:
        return _flag(own)
    blocked = _frame_blocker(faults, standing.first_frame)
    if blocked is not None:
        return _flag(blocked)
    number = standing.redraws_in_chain + 1
    LOG.info("redraw %d is due: %s", number, reason)
    advice = f"; {restage_advice(standing.root)}" if standing.is_redraw else ""
    return Verdict(
        "redraw",
        f"{reason}, so it is drawn again from its amended prompt "
        f"(redraw {number} of {standing.redraw_limit})"
        f"{_mend_first(faults, standing.first_frame)}{advice}",
    )


def decide(faults: Faults, standing: Standing) -> Verdict:
    """The first rule that fits: pass, flag a bad start, fix a still, redraw, else flag."""
    if faults.acting == 0:
        return Verdict("pass", "no critical or major question failed")
    if faults.bad_starts == faults.acting:
        return _flag("only a dark or garbled start failed; it is for the person, never trimmed")
    if standing.kind == "image":
        if faults.copies:
            return _redraw(
                faults, standing, "a picture that copies its reference, which an edit would repeat"
            )
        if faults.framing:
            # An edit keeps the camera of the picture it repairs, so only a redraw can change it.
            return _redraw(
                faults, standing, "a frame whose framing failed, which an edit cannot mend"
            )
        if not standing.is_redraw and standing.fixes_in_chain < MAX_FIXES:
            blocker = fix_blocker(standing)
            if blocker is not None:
                return _flag(blocker)
            LOG.info(
                "a fix is due: %d acting fault(s), %d fix(es) so far",
                faults.acting,
                standing.fixes_in_chain,
            )
            return Verdict("fix", "a still with a critical or major fault and a fix to spend")
        if standing.is_redraw:
            return _redraw(
                faults,
                standing,
                "a redrawn still with a critical or major fault, which gets no edits",
            )
        spent = (
            f"a still with a critical or major fault and its {standing.fixes_in_chain} fixes spent"
        )
        return _redraw(faults, standing, spent)
    if faults.critical == 0:
        return _flag("a take is drawn again only for a critical fault, and this one has none")
    return _redraw(faults, standing, "a take with a critical fault")


def _unchecked_why(answer: Answer) -> str:
    told = "; ".join(
        f"{entry.question.id} {entry.question.key} ({entry.severity}): "
        f"{entry.evidence or 'no reason'}"
        for entry in answer.unchecked
    )
    return f"a question that decides went unchecked, so the pass would rest on no look: {told}"


def verdict_for(
    answer: Answer,
    status: PlanStatus,
    redraw_limit: int = MAX_REDRAWS,
    earlier_tags: frozenset[str] = frozenset(),
) -> Verdict:
    """The decision for a checked answer about a request of the plan the status was read from.

    A pass over a critical or major question the judge left unverified is a flag instead;
    `earlier_tags` are those the chain's earlier judgements recorded.
    """
    standing = replace(
        standing_of(status, answer.sheet.step, redraw_limit=redraw_limit),
        earlier_tags=earlier_tags,
    )
    return flag_unchecked(decide(Faults.of(answer), standing), answer)


def flag_unchecked(verdict: Verdict, answer: Answer) -> Verdict:
    """A pass over a critical or major question the judge left unverified is a flag instead."""
    if verdict.decision == "pass" and answer.unchecked:
        LOG.info("flagged: %d deciding question(s) unchecked", len(answer.unchecked))
        return _flag(_unchecked_why(answer))
    return verdict


@dataclass(frozen=True)
class RelipOffer:
    """A take whose picture passed and whose lip offset lies outside the widest band, or whose
    mouth does not follow its speech at all (no `ms`)."""

    ms: int | None
    peak: float
    person: str | None
    band: Band

    def describe(self) -> str:
        """In words: `the lip offset is +240 ms (the sound first), outside ...`."""
        who = "" if self.person is None else f" for {self.person}"
        if self.ms is None:
            return (
                f"the mouth does not follow the speech within 300 ms either way{who} "
                f"(peak {self.peak:g})"
            )
        first = "the sound first" if self.ms > 0 else "the sound late"
        return (
            f"the lip offset is {self.ms:+d} ms ({first}){who}, outside the {self.band.name} "
            f"band +{self.band.lead_ms}/-{self.band.lag_ms} ms"
        )


def relip_offer(
    verdict: Verdict, kind: str, offset: LipOffset | None, rules: LipSyncRules
) -> RelipOffer | None:
    """A relip to offer: only a take that passed every picture question, whose lip offset was
    read outside every band or whose mouth does not follow its speech; an offset that cannot
    tell is never one."""
    if verdict.decision != "pass" or kind != "video" or offset is None or offset.peak is None:
        return None
    reading = rules.reading(offset)
    if reading == NOT_FOLLOWING:
        LOG.info("a relip is offered: the mouth does not follow, peak %.3f", offset.peak)
        return RelipOffer(None, offset.peak, offset.person, rules.bands[-1])
    # Outside every band means read: an offset that cannot tell is in no band and not outside.
    if reading != OUTSIDE or offset.ms is None:
        return None
    LOG.info("a relip is offered: the lip offset is %+d ms", offset.ms)
    return RelipOffer(offset.ms, offset.peak, offset.person, rules.bands[-1])


def relip_verdict(offer: RelipOffer, by: str) -> Verdict | None:
    """The relip, on the person's yes to the offer alone; the offset is an UNTESTED measure, so
    nobody else's word spends money on it. None for anyone but the user."""
    if by != "user":
        LOG.info("a relip asked by %s is not decided: only the user says yes to one", by)
        return None
    return Verdict(
        "relip",
        f"the person said yes to a relip: {offer.describe()}, so the take's "
        "lips are synced again to its voice",
    )
