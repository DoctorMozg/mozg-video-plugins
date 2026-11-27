"""What becomes of a pair: the take its faults go to, and whether that take is drawn again."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from falkit.judge_fix_prompt import sentence_of
from falkit.judge_pair_frames import Side
from falkit.judge_pair_record import PairAnswer, PairVerdict
from falkit.judge_standing import MAX_REDRAWS, Standing, redraw_blocker
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# Off until the pair judge has been checked on the labelled pairs.
PAIR_REDRAWS_ON = False
_LEADS: dict[Side, str] = {
    "earlier": "By the end of the shot",
    "later": "From the start of the shot",
}


@dataclass(frozen=True)
class PairStanding:
    """What the plan and the earlier take's own record say, apart from the answer."""

    earlier: Standing
    later: Standing
    # The tags of the critical and major faults the earlier take's own record holds.
    earlier_broke: frozenset[str] = frozenset()

    def of(self, side: Side) -> Standing:
        return self.earlier if side == "earlier" else self.later


def fault_side(answer: PairAnswer, earlier_broke: frozenset[str]) -> tuple[Side, tuple[str, ...]]:
    """The later take, so what was accepted earlier is kept; the earlier one when its own record
    holds a fault of the same kind, with the kinds they share."""
    shared = tuple(tag for tag in answer.tags() if tag in earlier_broke)
    return ("earlier" if shared else "later"), shared


def _whose(answer: PairAnswer, side: Side, shared: tuple[str, ...]) -> str:
    sheet = answer.sheet
    if side == "earlier":
        return (
            f"the faults go to the earlier take {sheet.earlier.step.id}, whose own record holds "
            f"{', '.join(shared)} faults too"
        )
    return f"the faults go to the later take {sheet.later.step.id}"


def decide_pair(
    answer: PairAnswer,
    standing: PairStanding,
    redraws_on: bool | None = None,
    refusal: str | None = None,
) -> PairVerdict:
    """Pass, redraw the take the faults go to, or flag; `redraws_on` defaults to the switch, and
    `refusal` is why the plan edit of the redraw was refused, which makes the pair a blocker."""
    if not isinstance(answer, PairAnswer):
        raise ValueError(f"answer must be a PairAnswer, got {quoted(answer)}")
    if not answer.acting:
        return PairVerdict("pass", "no critical or major pair question failed")
    side, shared = fault_side(answer, standing.earlier_broke)
    whose = _whose(answer, side, shared)
    if not (PAIR_REDRAWS_ON if redraws_on is None else redraws_on):
        LOG.info("pair redraws are off: joint %s is flagged", answer.sheet.pair.id)
        return PairVerdict(
            "flag",
            f"{whose}; pair redraws stay off until the labelled pairs are measured, so the "
            "faults are for the person",
            side,
        )
    taken = standing.of(side)
    blocker = redraw_blocker(taken) or refusal
    if blocker is not None:
        LOG.warning("joint %s is a blocker: %s", answer.sheet.pair.id, blocker)
        return PairVerdict(
            "flag",
            f"{whose}, and no redraw can be made ({blocker}), so the pair is a blocker for the "
            "person",
            side,
            blocker=True,
        )
    number = taken.redraws_in_chain + 1
    LOG.info("pair redraw %d is due at joint %s, %s side", number, answer.sheet.pair.id, side)
    return PairVerdict(
        "redraw",
        f"{whose}, drawn again with what must carry across (redraw {number} of {MAX_REDRAWS})",
        side,
    )


def redraw_sentences(answer: PairAnswer, side: Side) -> tuple[str, ...]:
    """What the take drawn again must show: the plan's carried states, then the judge's fixes."""
    carried = [text.strip().rstrip(".") for text in answer.sheet.pair.carried if text.strip()]
    found = [sentence_of(f"{_LEADS[side]}: {'; '.join(carried)}")] if carried else []
    found += [sentence_of(entry.fix) for entry in answer.acting if entry.fix is not None]
    return tuple(found)
