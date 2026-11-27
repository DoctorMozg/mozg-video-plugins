"""The joints between takes: each is written on both of its requests, read and paired here."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, TypeGuard, get_args

from falkit.plan_model import Plan, Step, id_problem
from falkit.plan_shows import ShownLight, read_lights
from falkit.shows_reading import (
    TEXT,
    ShowsError,
    held,
    is_text,
    member,
    object_of,
    refused,
    required,
)
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

JoinSide = Literal["before", "after"]
JOIN_SIDES: tuple[str, ...] = get_args(JoinSide)
JoinKind = Literal["cut", "continuous"]
JOIN_KINDS: tuple[str, ...] = get_args(JoinKind)
CameraSide = Literal["a", "b"]
CAMERA_SIDES: tuple[str, ...] = get_args(CameraSide)
JOIN_FIELDS = (
    "id",
    "with",
    "shot",
    "with_shot",
    "side",
    "kind",
    "at_s",
    "scene",
    "carried",
    "axis",
    "light",
)

_SIDE = f"one of {', '.join(JOIN_SIDES)}"
_KIND = f"one of {', '.join(JOIN_KINDS)}"
_AXIS = f"one of {', '.join(CAMERA_SIDES)}"
_POINT = "a number, 0 or more"
_CARRIED = "a list of at least one non-empty text, all different"


def _is_side(value: object) -> TypeGuard[JoinSide]:
    return isinstance(value, str) and value in JOIN_SIDES


def _is_kind(value: object) -> TypeGuard[JoinKind]:
    return isinstance(value, str) and value in JOIN_KINDS


def _is_axis(value: object) -> TypeGuard[CameraSide]:
    return isinstance(value, str) and value in CAMERA_SIDES


def _is_point(value: object) -> TypeGuard[float]:
    return is_number(value) and value >= 0


def _is_carried(value: object) -> TypeGuard[tuple[str, ...]]:
    return (
        isinstance(value, tuple)
        and bool(value)
        and all(is_text(item) for item in value)
        and len(set(value)) == len(value)
    )


def _held_id(value: str, key: str) -> None:
    problem = id_problem(value) if is_text(value) else "must be a non-empty text"
    if problem is not None:
        raise ShowsError(f"{key} {problem}, got {quoted(value)}")


def _read_id(body: Mapping[str, object], key: str, where: str) -> str:
    found = required(body, key, where, is_text, TEXT)
    problem = id_problem(found)
    if problem is not None:
        raise ShowsError(f"{where}/{key} {problem}, got {quoted(found)}")
    return found


def _read_carried(body: Mapping[str, object], where: str) -> tuple[str, ...] | None:
    if "carried" not in body:
        return None
    value = body["carried"]
    listed = tuple(value) if isinstance(value, list) else value
    if _is_carried(listed):
        return listed
    raise refused(f"{where}/carried", _CARRIED, value)


@dataclass(frozen=True)
class Join:
    """One side of a joint, as the request on that side carries it; the contract's `with` is
    `with_request`, a keyword being no field name.
    """

    id: str
    with_request: str
    shot: str
    with_shot: str
    side: JoinSide
    kind: JoinKind
    # Seconds into the take of this request: the out point of its shot before, the in point after.
    at_s: float
    scene: str | None = None
    carried: tuple[str, ...] | None = None
    axis: CameraSide | None = None
    light: tuple[ShownLight, ...] | None = None

    def __post_init__(self) -> None:
        _held_id(self.id, "id")
        _held_id(self.with_request, "with")
        held(self.shot, is_text, "shot", TEXT)
        held(self.with_shot, is_text, "with_shot", TEXT)
        held(self.side, _is_side, "side", _SIDE)
        held(self.kind, _is_kind, "kind", _KIND)
        held(self.at_s, _is_point, "at_s", _POINT)
        held(self.scene, is_text, "scene", TEXT)
        held(self.carried, _is_carried, "carried", _CARRIED)
        held(self.axis, _is_axis, "axis", _AXIS)
        if self.light == ():
            raise ShowsError("light must hold at least one source, or be left out")

    @classmethod
    def read(cls, raw: object, where: str) -> Join:
        """One entry of `joins`; `where` names its place, such as `requests[2]/joins[0]`."""
        body = object_of(raw, where, JOIN_FIELDS)
        return cls(
            id=_read_id(body, "id", where),
            with_request=_read_id(body, "with", where),
            shot=required(body, "shot", where, is_text, TEXT),
            with_shot=required(body, "with_shot", where, is_text, TEXT),
            side=required(body, "side", where, _is_side, _SIDE),
            kind=required(body, "kind", where, _is_kind, _KIND),
            at_s=required(body, "at_s", where, _is_point, _POINT),
            scene=member(body, "scene", where, is_text, TEXT),
            carried=_read_carried(body, where),
            axis=member(body, "axis", where, _is_axis, _AXIS),
            light=read_lights(body, where),
        )

    def as_dict(self) -> dict[str, object]:
        """The entry as the plan writes it, keys in the order of the contract."""
        found: dict[str, object] = {
            "id": self.id,
            "with": self.with_request,
            "shot": self.shot,
            "with_shot": self.with_shot,
            "side": self.side,
            "kind": self.kind,
            "at_s": self.at_s,
        }
        if self.scene is not None:
            found["scene"] = self.scene
        if self.carried is not None:
            found["carried"] = list(self.carried)
        if self.axis is not None:
            found["axis"] = self.axis
        if self.light is not None:
            found["light"] = [light.as_dict() for light in self.light]
        return found


def read_joins(raw: object, where: str) -> tuple[Join, ...]:
    """The `joins` of one request; the contract wants at least one entry when the key is there."""
    if not isinstance(raw, list) or not raw:
        raise refused(where, "a list of at least one join", raw)
    return tuple(Join.read(item, f"{where}[{place}]") for place, item in enumerate(raw))


@dataclass(frozen=True)
class Joint:
    """A joint seen from both sides: the entry of the shot that ends at it and of the one after."""

    before: Join
    after: Join

    def __post_init__(self) -> None:
        if (self.before.side, self.after.side) != ("before", "after"):
            raise ValueError(
                f"joint {quoted(self.before.id)} needs its before side first and its after side "
                f"second, got {self.before.side} and {self.after.side}"
            )
        if self.before.id != self.after.id:
            raise ValueError(
                f"the two sides of a joint share one id, got {quoted(self.before.id)} and "
                f"{quoted(self.after.id)}"
            )

    @property
    def id(self) -> str:
        return self.before.id

    @property
    def kind(self) -> JoinKind:
        return self.before.kind

    @property
    def earlier_request(self) -> str:
        """The request whose take ends at the joint; the later side names it."""
        return self.after.with_request

    @property
    def later_request(self) -> str:
        """The request whose take starts at the joint; the earlier side names it."""
        return self.before.with_request


@dataclass(frozen=True)
class _Entry:
    step: Step
    place: int
    join: Join

    @property
    def where(self) -> str:
        return f"requests[{self.step.index}]/joins[{self.place}]"


def _entries(steps: Sequence[Step]) -> list[_Entry]:
    return [_Entry(step, place, join) for step in steps for place, join in enumerate(step.joins)]


def _by_id(entries: Sequence[_Entry]) -> dict[str, list[_Entry]]:
    found: dict[str, list[_Entry]] = {}
    for entry in entries:
        found.setdefault(entry.join.id, []).append(entry)
    return found


def _entry_problem(entry: _Entry, requests: Mapping[str, Step]) -> str | None:
    join = entry.join
    if entry.step.kind != "video":
        return f"{entry.where}: the request makes {entry.step.kind}, and only a take joins another"
    if join.shot == join.with_shot:
        return f"{entry.where} joins the shot {quoted(join.shot)} to itself"
    other = requests.get(join.with_request)
    if other is None:
        return f"{entry.where} joins {quoted(join.with_request)}, but no request has that id"
    if other.kind != "video":
        return (
            f"{entry.where} joins {quoted(join.with_request)}, which makes {other.kind}; "
            "only a take joins another"
        )
    return None


def _disagreements(first: _Entry, second: _Entry) -> list[str]:
    """What the two sides of one joint fail to agree on, each as a clause of the contract."""
    one, two = first.join, second.join
    clauses = [
        (
            one.with_request == second.step.id and two.with_request == first.step.id,
            "name each other's request in with",
        ),
        (one.shot == two.with_shot and one.with_shot == two.shot, "name each other's shot"),
        (one.side != two.side, "stand on opposite sides, one before and one after"),
        (one.kind == two.kind, "have the same kind"),
        (one.carried == two.carried, "carry the same states"),
    ]
    places = f"{first.where} and {second.where}"
    return [
        f"the two sides of joint {quoted(one.id)} ({places}) must {clause}"
        for agrees, clause in clauses
        if not agrees
    ]


def _joint_problems(entries: Sequence[_Entry]) -> list[str]:
    first = entries[0]
    if len(entries) == 1:
        return [
            f"{first.where}: the joint {quoted(first.join.id)} has no other side; "
            f"{quoted(first.join.with_request)} carries no join with that id"
        ]
    if len(entries) > 2:
        return [
            f"{first.where}: the joint {quoted(first.join.id)} is written {len(entries)} times; "
            "a joint has two sides, each written once"
        ]
    return _disagreements(first, entries[1])


def join_problems(steps: Sequence[Step]) -> tuple[str, ...]:
    """What breaks the joins of a plan, in file order; empty when every joint has its two sides.
    Both sides of a joint may sit on one request, when two windows of its take meet there.
    """
    requests: dict[str, Step] = {}
    for step in steps:
        requests.setdefault(step.id, step)
    entries = _entries(steps)
    found = [
        problem for entry in entries if (problem := _entry_problem(entry, requests)) is not None
    ]
    if found:
        # A side that names no take cannot be paired, so the pairing would only repeat the fault.
        return tuple(found)
    for sides in _by_id(entries).values():
        found.extend(_joint_problems(sides))
    if found:
        LOG.debug("the joins of the plan do not pair: %d problem(s)", len(found))
    return tuple(found)


def joints(plan: Plan) -> tuple[Joint, ...]:
    """Every joint of a plan whose joins pair, in the order its first side is written."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    problems = join_problems(plan.steps)
    if problems:
        raise ValueError(f"the joins of plan {plan.plan_id} do not pair: {problems[0]}")
    found: list[Joint] = []
    for sides in _by_id(_entries(plan.steps)).values():
        by_side = {entry.join.side: entry.join for entry in sides}
        found.append(Joint(by_side["before"], by_side["after"]))
    return tuple(found)


def joint_of(plan: Plan, joint_id: str) -> Joint | None:
    """The joint of that id seen from both sides; None when the plan has no such joint."""
    if not is_text(joint_id):
        raise ValueError(f"joint_id must be a non-empty text, got {quoted(joint_id)}")
    return next((joint for joint in joints(plan) if joint.id == joint_id), None)
