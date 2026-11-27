"""The two takes of a joint. A joint stays on the requests the export wrote it on, and a redraw
carries none, so each side is followed down its redraw chain to the take that stands for it now."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from falkit.judge_chain import chain_members, chain_root
from falkit.ledger_cli_write import Refusal
from falkit.plan_joins import Join, JoinKind, Joint, joints
from falkit.plan_model import Plan, Step
from falkit.text import quoted

LOG = logging.getLogger(__name__)


def joins_of(plan: Plan, step: Step) -> tuple[Join, ...]:
    """The joins of a take, a redraw's being those of the request its chain starts from."""
    if not isinstance(step, Step):
        raise ValueError(f"step must be a Step, got {quoted(step)}")
    return chain_root(plan, step).joins


def current_take(plan: Plan, step: Step) -> Step:
    """The newest request of the chain of `step`: the last redraw, or the request itself."""
    if not isinstance(step, Step):
        raise ValueError(f"step must be a Step, got {quoted(step)}")
    return chain_members(plan, step)[-1]


@dataclass(frozen=True)
class PairSide:
    """One side of a joint: its entry, the request carrying it, and the take now drawn for it."""

    join: Join
    named: Step
    current: Step
    # The part of the take the cut keeps, in seconds of the file; None where the whole take stands.
    kept: tuple[float, float] | None = None

    @property
    def at_s(self) -> float:
        """Seconds into the take: the out point on the earlier side, the in point on the later.
        A point the cut trimmed away moves to the nearest edge of what it keeps."""
        if self.kept is None:
            return self.join.at_s
        return min(max(self.join.at_s, self.kept[0]), self.kept[1])


@dataclass(frozen=True)
class TakePair:
    """The two takes that meet at a joint, the earlier first; both may be one take's windows."""

    joint: Joint
    earlier: PairSide
    later: PairSide

    @property
    def id(self) -> str:
        return self.joint.id

    @property
    def kind(self) -> JoinKind:
        return self.joint.kind

    @property
    def carried(self) -> tuple[str, ...]:
        """The states both sides carry across the joint; empty when the plan names none."""
        return self.joint.before.carried or ()


def _side(plan: Plan, join: Join, request_id: str) -> PairSide:
    named = plan.step(request_id)
    if named is None:
        # `plan check` refuses a join that names no request, so a loaded plan never gets here.
        raise ValueError(f"joint {quoted(join.id)} names {quoted(request_id)}, which is no request")
    return PairSide(join, named, current_take(plan, named))


def _pair(plan: Plan, joint: Joint) -> TakePair:
    earlier = _side(plan, joint.before, joint.earlier_request)
    later = _side(plan, joint.after, joint.later_request)
    LOG.debug(
        "joint %s: %s (now %s) to %s (now %s)",
        joint.id,
        earlier.named.id,
        earlier.current.id,
        later.named.id,
        later.current.id,
    )
    return TakePair(joint, earlier, later)


def pairs_of(plan: Plan) -> tuple[TakePair, ...]:
    """Every joint of the plan with its two takes, in the order its first side is written."""
    return tuple(_pair(plan, joint) for joint in joints(plan))


def pair_of(plan: Plan, joint_id: str) -> TakePair:
    """The joint of that id with its two takes; refused, with the ids there are, when none is."""
    found = pairs_of(plan)
    for pair in found:
        if pair.id == joint_id:
            return pair
    there = ", ".join(pair.id for pair in found) or "none"
    raise Refusal(f"plan {plan.plan_id} has no joint {quoted(joint_id)}; its joints: {there}")
