"""`falkit judge relip`: the take's lips synced again to its voice, after the person's yes."""

from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.estimate import Estimate
from falkit.estimate_core import usd
from falkit.estimate_relip import RELIP_ENDPOINT, voice_input
from falkit.judge_actions import FileChoice, file_of, recheck_plan
from falkit.judge_chain import (
    chain_members,
    chain_root,
    free_id,
    holders_of,
    later_in_chain,
    with_calls,
)
from falkit.judge_context import JudgeContext
from falkit.judge_files import JudgedFile
from falkit.judge_plan_file import bump_contract, read_plan_file, replace_plan_file
from falkit.judge_record import filed_record
from falkit.judge_repoint import json_object, position_of, repoint, requests_of
from falkit.ledger_cli_write import Refusal
from falkit.models import UnpricedError
from falkit.plan_input import REF_PREFIX, dependencies_in
from falkit.plan_model import Step, id_problem
from falkit.plan_status import PlanStatus
from falkit.report_json import to_json
from falkit.text import one_line, quoted, shell_word

LOG = logging.getLogger(__name__)

Json = dict[str, object]
# `repairs` came with the 0.8 series of the generation-plan contract.
RELIP_CONTRACT = "0.8.0"
# What the relipped take stands for, where its file goes and who is in it, as the take had them.
_KEPT = ("links", "out", "shows", "priority")


@dataclass(frozen=True)
class RelipOptions:
    as_json: bool
    which: FileChoice = field(default_factory=FileChoice)


@dataclass(frozen=True)
class RelipEdit:
    """The plan document with the relip in it, and who now takes its output."""

    document: Json
    request: Json
    request_id: str
    take: str
    voice: str
    repointed: tuple[str, ...]
    notes: tuple[str, ...]


def require_relip(judged: JudgedFile) -> None:
    """The record beside the take decides relip, which only the person's yes files."""
    filed = filed_record(judged.path, judged.sha256)
    if filed is None:
        raise Refusal(
            f"nothing is relipped: {judged.path.name} has no record; judge it, and file the "
            "person's yes with `falkit judge record ... --relip --by user`"
        )
    if filed.decision != "relip":
        raise Refusal(
            f"nothing is relipped: the record of {judged.path.name} decides {filed.decision}; "
            "only the person's yes, filed with `falkit judge record ... --relip --by user`, "
            "decides a relip"
        )


def _new_id(status: PlanStatus, root: Step, number: int) -> str:
    name, _ = free_id(status, root, "relip", number)
    reason = id_problem(name)
    if reason is not None:
        raise Refusal(f"the id {quoted(name)} of the relip {reason}")
    return name


def plan_relip(document: Json, status: PlanStatus, step: Step) -> RelipEdit:
    """Adds `<root>-relip<n>` right after the take: its video and its voice, synced again."""
    plan = status.plan
    if step.kind != "video":
        raise Refusal(f"{step.id} makes {step.kind}; only a take is relipped")
    voice = voice_input(step)
    if voice is None:
        raise Refusal(
            f"{step.id} speaks in the take's own sound and holds no voice input, so there is no "
            "voice to sync its lips to; a retake is the way"
        )
    if later := later_in_chain(plan, step):
        raise Refusal(f"{', '.join(later)} already stands after {step.id}; judge that one")
    relips = sum(
        1
        for each in chain_members(plan, step)
        if each.repairs is not None and each.repairs.kind == "relip"
    )
    name = _new_id(status, chain_root(plan, step), relips + 1)
    holders = holders_of(plan, step.id)
    if called := with_calls(status, holders):
        raise Refusal(
            f"{', '.join(called)} took the output of {step.id} and already has a call, so it is "
            "not replaced under them; flag it for the person"
        )
    edited: Json = copy.deepcopy(document)
    notes = tuple(note for note in [bump_contract(edited, RELIP_CONTRACT, "repairs")] if note)
    requests = requests_of(edited)
    take = requests[position_of(requests, step.id)]
    sent: Json = {"video_url": f"{REF_PREFIX}{step.id}", "audio_url": voice}
    request: Json = {
        "id": name,
        "kind": "video",
        "endpoint": RELIP_ENDPOINT,
        "input": sent,
        "depends_on": list(dict.fromkeys([step.id, *(r.target for r in dependencies_in(sent))])),
        **{key: copy.deepcopy(take[key]) for key in _KEPT if key in take},
        "repairs": {"kind": "relip", "of": step.id},
    }
    requests.insert(position_of(requests, step.id) + 1, request)
    for holder in holders:
        repoint(requests[position_of(requests, holder.id)], step.id, name)
    LOG.info("relip %s of %s: %d request(s) now take it", name, step.id, len(holders))
    return RelipEdit(
        edited, request, name, step.id, voice, tuple(each.id for each in holders), notes
    )


def priced(ctx: JudgeContext, edit: RelipEdit) -> Estimate:
    """The price of the relip as the plan check reads it; refused where it has none, since the
    check and the guard would refuse the call too."""
    try:
        return ctx.inspected.estimator.estimate(RELIP_ENDPOINT, json_object(edit.request["input"]))
    except UnpricedError as error:
        LOG.warning("the relip %s cannot be priced: %s", edit.request_id, error)
        raise Refusal(
            f"{edit.request_id} is not added, because it cannot be priced: {error}. A lip-sync "
            "is priced by the lengths of its video and its voice, and the length of another "
            "request's output (@ref:) is not known before the call, so the plan check and the "
            "guard would both refuse it; until those lengths are known, a retake is the way"
        ) from error


def relip_text(edit: RelipEdit, estimate: Estimate, plan: Path, layout: str) -> str:
    lines = [
        f"relip added: {edit.request_id} ({RELIP_ENDPOINT}), right after {edit.take}",
        f"  the lips of {edit.take} are synced again to its voice {edit.voice}",
    ]
    if edit.repointed:
        lines.append(f"  now take it instead: {', '.join(edit.repointed)}")
    lines += [f"  note: {note}" for note in edit.notes]
    lines += [
        f"  price: expected {usd(estimate.expected_usd)}, worst case "
        f"{usd(estimate.worst_case_usd)} (one call)",
        f"plan file replaced: {plan} ({layout})",
        f"next: falkit plan check {shell_word(str(plan))}, then send {edit.request_id} through "
        "the guard like any other request",
    ]
    return "\n".join(lines) + "\n"


def relip_document(edit: RelipEdit, estimate: Estimate, plan: Path) -> Json:
    return {
        "request": edit.request_id,
        "endpoint": RELIP_ENDPOINT,
        "repairs": edit.take,
        "voice": edit.voice,
        "repointed": list(edit.repointed),
        "notes": list(edit.notes),
        "price": {
            "expected_usd": estimate.expected_usd,
            "worst_case_usd": estimate.worst_case_usd,
        },
        "plan": str(plan),
    }


def run_relip(ctx: JudgeContext, options: RelipOptions, out: TextIO) -> int:
    if ctx.step.kind != "video":
        raise Refusal(f"{ctx.step.id} makes {ctx.step.kind}; only a take is relipped")
    require_relip(file_of(ctx, options.which))
    original = read_plan_file(ctx.path)
    edit = plan_relip(json_object(original.document), ctx.status, ctx.step)
    estimate = priced(ctx, edit)
    recheck_plan(ctx, edit.document, "relip")
    layout = replace_plan_file(original, edit.document)
    LOG.info("relip %s written to %s", edit.request_id, ctx.path)
    if options.as_json:
        out.write(to_json(relip_document(edit, estimate, ctx.path)))
    else:
        out.write(relip_text(edit, estimate, ctx.path, one_line(layout)))
    return EXIT_OK
