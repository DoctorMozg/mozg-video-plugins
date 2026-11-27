"""The ledger's row of a pick between two passed takes of a request: offered, or applied on the
user's word. It rides on a note row, as the candidates do, so an older falkit reads no damage."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeGuard

from falkit.journal_fields import REVIEWERS
from falkit.ledger_record import RecordError, items
from falkit.text import quoted
from falkit.validate import is_sha256

PICK_TOPIC = "pick"


@dataclass(frozen=True)
class TakePick:
    """The latest pick of a request; `take` is None where the two orders gave no pick."""

    plan_id: str
    step_id: str
    # The codes of the two sheets answered, the earlier try first in the first.
    sheets: tuple[str, ...]
    take: str | None
    sha256: str | None
    over: tuple[str, ...]
    both_orders: bool
    applied: bool
    why: str
    by: str

    @property
    def holds(self) -> bool:
        """Both orders named the take, so the user may apply it."""
        return self.take is not None and self.both_orders


def _text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _texts(value: object) -> tuple[str, ...] | None:
    """The texts of a list of texts; None for anything else."""
    if not isinstance(value, list) or not all(_text(each) for each in value):
        return None
    return tuple(value)


def _take_problem(
    take: object, sha: object, over: tuple[str, ...] | None, sole: bool
) -> str | None:
    if (take is None) != (sha is None) or (
        take is not None and not (_text(take) and is_sha256(sha))
    ):
        return "take and sha256 are both set, or both left out"
    if over is None or take in over or (take is None and over):
        return "over names the other takes of a pick, and nothing for no pick"
    # Only the user's keep of a request's one take has no other take to name.
    if take is not None and not over and not sole:
        return "over names the other takes of a pick, and nothing for no pick"
    return None


def pick_of_row(fields: Mapping[str, object]) -> TakePick:
    """The pick a note row holds; ValueError says why the row cannot be one."""
    plan_id, step_id, why, by = (fields.get(name) for name in ("plan_id", "step_id", "why", "by"))
    take, sha, both, applied = (
        fields.get(name) for name in ("take", "sha256", "both_orders", "applied")
    )
    sheets, over = _texts(fields.get("sheets")), _texts(fields.get("over"))
    if not (_text(plan_id) and _text(step_id) and _text(why)):
        raise ValueError("plan_id, step_id and why must be texts")
    # A pick the user made with `review --keep` answered no sheet.
    if sheets is None or (len(sheets) != 2 and not (by == "user" and not sheets)):
        raise ValueError("sheets must name the two sheets answered")
    problem = _take_problem(take, sha, over, by == "user" and not sheets)
    if problem is not None or over is None:
        raise ValueError(problem)
    if not isinstance(both, bool) or not isinstance(applied, bool):
        raise ValueError("both_orders and applied must be true or false")
    if by not in REVIEWERS:
        raise ValueError(f"by must be one of {', '.join(REVIEWERS)}")
    if applied and (take is None or not both or by != "user"):
        raise ValueError("only the user applies a pick, and only one both orders named")
    return TakePick(
        plan_id,
        step_id,
        sheets,
        take if _text(take) else None,
        sha if is_sha256(sha) else None,
        over,
        both,
        applied,
        why,
        str(by),
    )


def pick_fields(pick: TakePick) -> dict[str, object]:
    """The fields of the note row that records the pick, topic aside."""
    return {
        "plan_id": pick.plan_id,
        "step_id": pick.step_id,
        "sheets": list(pick.sheets),
        "take": pick.take,
        "sha256": pick.sha256,
        "over": list(pick.over),
        "both_orders": pick.both_orders,
        "applied": pick.applied,
        "why": pick.why,
        "by": pick.by,
    }


def picks_from_record(value: object) -> dict[tuple[str, str], TakePick]:
    """The picks a checkpoint kept, as `pick_fields` wrote each."""
    found: dict[tuple[str, str], TakePick] = {}
    for each in items(value, "picks"):
        if not isinstance(each, dict):
            raise RecordError(f"a pick must be an object, got {quoted(each)}")
        try:
            pick = pick_of_row(each)
        except ValueError as error:
            raise RecordError(f"a pick cannot be read back: {error}") from error
        found[(pick.plan_id, pick.step_id)] = pick
    return found
