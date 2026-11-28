"""A fix of a still as an edit of the plan document: the new request, and who now takes it."""

from __future__ import annotations

import copy
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from falkit.judge_answer import Answer
from falkit.judge_chain import chain_root, fixes_in_chain, free_id, holders_of, with_calls
from falkit.judge_edit import EDIT_ENDPOINT, EDIT_MAX_IMAGES, edit_settings
from falkit.judge_fix_prompt import reference_role, repair_prompt, sentence_of, sentences_of
from falkit.judge_plan_file import bump_contract
from falkit.judge_repoint import json_object, position_of, repoint, requests_of
from falkit.keep_out import scrub
from falkit.ledger_cli_write import Refusal
from falkit.plan_input import REF_PREFIX, references_in
from falkit.plan_model import Step, id_problem
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import PlanStatus
from falkit.text import quoted

LOG = logging.getLogger(__name__)

Json = dict[str, object]
# Where the fields of the new request come after those the exporter writes first.
_COPIED = ("links", "shows", "out", "priority", "keep_out")
# `fixes` and `shows` came with the 0.4 series of the generation-plan contract.
FIX_CONTRACT = "0.4.0"


@dataclass(frozen=True)
class FixEdit:
    """The plan document with the fix in it, and what else the edit changed."""

    document: Json
    request: Json
    request_id: str
    fields: Json
    prompt: str
    pictures: int
    repointed: tuple[str, ...]
    notes: tuple[str, ...]
    # Takes that already have a call: they keep the old picture and wait for the person's retake.
    kept: tuple[str, ...] = ()


def _kept_images(original: Mapping[str, object], repaired: str | None) -> list[str]:
    """The reference pictures of the original, without the one it was itself repairing."""
    listed = original.get("image_urls")
    if not isinstance(listed, list):
        return []
    drop = None if repaired is None else f"{REF_PREFIX}{repaired}"
    return [each for each in listed if isinstance(each, str) and each != drop]


def _new_id(status: PlanStatus, step: Step) -> str:
    plan = status.plan
    name, _ = free_id(status, chain_root(plan, step), "fix", fixes_in_chain(plan, step) + 1)
    reason = id_problem(name)
    if reason is not None:
        raise Refusal(f"the id {quoted(name)} of the fix {reason}")
    return name


def _request(
    step: Step,
    sentences: Sequence[str],
    original: Json,
    name: str,
    schemas: PlanSchemas,
) -> tuple[Json, tuple[str, ...]]:
    notes: list[str] = []
    kept = _kept_images(step.input, step.fixes)
    room = EDIT_MAX_IMAGES - 1
    if len(kept) > room:
        left = len(kept) - room
        notes.append(f"{left} reference picture(s) left out: the edit takes {EDIT_MAX_IMAGES}")
        kept = kept[:room]
    settings = edit_settings(step.input, schemas)
    notes.extend(settings.notes)
    images = [f"{REF_PREFIX}{step.id}", *kept]
    fields: Json = {
        "prompt": scrub(
            repair_prompt(sentences, [reference_role(step, text) for text in kept]), step.keep_out
        ),
        "image_urls": images,
        **settings.fields,
        "num_images": 1,
    }
    waits = [step.id, *(ref.target for ref in references_in({"image_urls": kept}))]
    request: Json = {
        "id": name,
        "kind": "image",
        "endpoint": EDIT_ENDPOINT,
        "input": fields,
        "depends_on": list(dict.fromkeys(waits)),
        "fixes": step.id,
    }
    request.update({key: copy.deepcopy(original[key]) for key in _COPIED if key in original})
    return request, tuple(notes)


def plan_fix(
    document: Mapping[str, object], status: PlanStatus, answer: Answer, schemas: PlanSchemas
) -> FixEdit:
    """Adds `<root>-fix<n>` right after the judged request and points its takers at it."""
    step = answer.sheet.step
    return fix_picture(document, status, step, sentences_of(answer.acting), schemas)


def plan_user_fix(
    document: Mapping[str, object],
    status: PlanStatus,
    step: Step,
    sentence: str,
    schemas: PlanSchemas,
) -> FixEdit:
    """Adds `<root>-fix<n>` the user asked for, its prompt their sentence; the judge's decision
    is not read, so it works after a flag, a pass or a redraw limit."""
    if not sentence.strip():
        raise Refusal(f"a fix of {step.id} for the user needs the sentence of what to change")
    return fix_picture(document, status, step, [sentence_of(sentence)], schemas, keep_called=True)


def fix_picture(
    document: Mapping[str, object],
    status: PlanStatus,
    step: Step,
    sentences: Sequence[str],
    schemas: PlanSchemas,
    *,
    unmoved: frozenset[str] = frozenset(),
    keep_called: bool = False,
) -> FixEdit:
    """The fix of the picture of `step`, its prompt repairing what each sentence names.

    The requests in `unmoved` keep the picture they took: they are the ones being drawn again.
    With `keep_called` (the user's word) a holder that has a call stays on the old picture and
    is named in the edit instead of stopping it.
    """
    plan = status.plan
    if step.kind != "image":
        raise Refusal(f"{step.id} makes {step.kind}; only a picture is fixed")
    name = _new_id(status, step)
    holders = tuple(each for each in holders_of(plan, step.id) if each.id not in unmoved)
    called = with_calls(status, holders)
    if called and not keep_called:
        raise Refusal(
            f"{', '.join(called)} took the picture of {step.id} and already has a call, so the "
            "picture is not replaced under it; flag the picture for the person"
        )
    edited: Json = copy.deepcopy(dict(document))
    requests = requests_of(edited)
    at = position_of(requests, step.id)
    request, notes = _request(step, sentences, requests[at], name, schemas)
    requests.insert(at + 1, request)
    moved = tuple(each for each in holders if each.id not in called)
    for holder in moved:
        repoint(requests[position_of(requests, holder.id)], step.id, name)
    extra = [note for note in [bump_contract(edited, FIX_CONTRACT, "fixes")] if note is not None]
    LOG.info(
        "fix %s of %s: %d request(s) now take it, %d keep %s",
        name,
        step.id,
        len(moved),
        len(called),
        step.id,
    )
    fields = json_object(request["input"])
    pictures = fields["image_urls"]
    return FixEdit(
        edited,
        request,
        name,
        fields,
        str(fields["prompt"]),
        len(pictures) if isinstance(pictures, list) else 0,
        tuple(h.id for h in moved),
        (*notes, *extra),
        called,
    )
