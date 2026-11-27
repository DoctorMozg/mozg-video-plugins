"""A fault a short insert hides: the span an insert covers, and whether a fault lies in it."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from falkit.cover_span import COVER_FIELD, Cover
from falkit.journal_rows import Row
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Plan, Step
from falkit.qc_record import QcRecord
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# A finding in one of these states is still to be mended, so it must lie under the insert.
_UNSETTLED = ("open", "will_fix")


def insert_step(plan: Plan, name: str) -> Step:
    """The insert request a verdict names, by its id or by the shot it makes."""
    for step in plan.steps:
        if step.insert is not None and name in (step.id, step.links.shot_id):
            return step
    raise Refusal(
        f"{quoted(name)} is no insert of the plan: --covered-by names a request with `insert`"
    )


def cover_of(step: Step, master_shot: str, kept_from_s: float) -> Cover:
    """The span of the master's file the insert plays over, given where the kept part starts."""
    laid = step.insert
    if laid is None or laid.over != master_shot:
        over = "none" if laid is None else laid.over
        raise Refusal(f"{step.id} is laid over {over}, not over {master_shot}")
    return Cover(
        step.links.shot_id or step.id,
        kept_from_s + laid.at_s,
        kept_from_s + laid.at_s + laid.seconds,
    )


def check_covered(records: Sequence[QcRecord], cover: Cover, name: str) -> None:
    """Refuses where a finding still to be mended lies outside the span, or has no time at all:
    a fault the insert does not hide stays a redo."""
    loose = []
    for record in records:
        if record.disposition not in _UNSETTLED:
            continue
        if record.from_s is None or not cover.holds(record.from_s, record.to_s):
            where = "has no time" if record.from_s is None else f"lies at {record.from_s:g} s"
            loose.append(f"{record.code} {where}")
    if loose:
        raise Refusal(
            f"{cover.insert} plays over {cover.from_s:g} to {cover.to_s:g} s of {name}, and "
            f"{'; '.join(loose)}: a fault the insert does not cover stays a redo"
        )


def cover_in_rows(rows: Sequence[Row], sha256: str) -> Cover | None:
    """The cover the latest verdict of the user or the agent on these bytes gave; None where that
    verdict gave none, so a later pass without an insert takes the cover away."""
    verdicts = [
        row
        for row in rows
        if row.kind == "verdict"
        and row.fields.get("file_sha256") == sha256
        and row.text("by") in ("user", "agent")
    ]
    if not verdicts:
        return None
    return Cover.of_field(max(verdicts, key=lambda row: row.t).fields.get(COVER_FIELD))
