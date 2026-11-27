"""`write freeze`: a checked prompt recorded in the plan with who wrote it, or the code's kept."""

from __future__ import annotations

import copy
import logging
from dataclasses import dataclass

from falkit.config import PLUGIN_ROOT
from falkit.judge_plan_file import bump_contract, read_plan_file, replace_plan_file
from falkit.judge_repoint import json_object, position_of, requests_of
from falkit.ledger_cli_write import Refusal
from falkit.plan_inspect import new_problems
from falkit.plan_provenance import PromptSource
from falkit.plan_sources import PlanSources
from falkit.strict_json import read_json_file
from falkit.write_check import check_prompt
from falkit.write_context import WriteContext
from falkit.write_prompt import sha256_of

LOG = logging.getLogger(__name__)

CONTRACT_PATH = PLUGIN_ROOT / "data" / "contracts" / "generation-plan.schema.json"
# One try, and one more with the reasons; then the code's draft stands.
MAX_ATTEMPTS = 2


@dataclass(frozen=True)
class Frozen:
    """What a freeze did: who wrote the prompt now, and the reasons of a refused try."""

    source: PromptSource
    reasons: tuple[str, ...]
    notes: tuple[str, ...]

    def text(self, step_id: str) -> str:
        if self.source.by == "agent":
            who = f"{self.source.agent} (try {self.source.attempt})"
            return f"{step_id}: the prompt of {who} is in the plan\n"
        lines = [f"{step_id}: the code's draft stands; the writer's prompt was refused twice"]
        lines += [f"  {reason}" for reason in self.reasons]
        return "\n".join(lines) + "\n"


def bundled_contract_version() -> str:
    """The generation-plan version the plugin writes: the one its bundled schema pins."""
    schema = read_json_file(CONTRACT_PATH, "the generation-plan schema")
    version = (
        schema["properties"]["contract_version"]["const"] if isinstance(schema, dict) else None
    )
    if not isinstance(version, str):
        raise ValueError(f"{CONTRACT_PATH} does not pin contract_version to a text")
    return version


def _require_open(context: WriteContext) -> None:
    step = context.step
    if step.prompt_source is not None:
        raise Refusal(
            f"{step.id} has a prompt source already ({step.prompt_source.by}); it is frozen"
        )
    item = context.status.status_of(step.id)
    if item is not None and item.entries:
        raise Refusal(f"{step.id} has a call already, so its prompt is not changed under it")


def _edited(
    document: dict[str, object], step_id: str, prompt: str | None, source: PromptSource
) -> dict[str, object]:
    edited = copy.deepcopy(document)
    requests = requests_of(edited)
    request = requests[position_of(requests, step_id)]
    if prompt is not None:
        json_object(request["input"])["prompt"] = prompt
    request["prompt_source"] = source.as_dict()
    return edited


def freeze_prompt(context: WriteContext, sources: PlanSources, prompt: str, attempt: int) -> Frozen:
    """Records the prompt when it passes the check. A refused first try raises, so the writer
    can try again with the reasons; a refused second try keeps the draft and says so."""
    if not 1 <= attempt <= MAX_ATTEMPTS:
        raise ValueError(f"attempt is 1 to {MAX_ATTEMPTS}, got {attempt}")
    _require_open(context)
    step, draft = context.step, context.draft
    reasons = check_prompt(step, draft, prompt, context.profile)
    if reasons and attempt < MAX_ATTEMPTS:
        raise Refusal(
            f"the prompt of {step.id} is refused (try {attempt} of {MAX_ATTEMPTS}): "
            + "; ".join(reasons)
        )
    original = read_plan_file(context.path)
    digest = sha256_of(draft)
    if reasons:
        LOG.warning(
            "%s: the writer's prompt was refused %d times, the draft stands", step.id, attempt
        )
        source = PromptSource("code", digest)
        document = _edited(original.document, step.id, None, source)
    else:
        source = PromptSource("agent", digest, context.profile.writer, attempt)
        document = _edited(original.document, step.id, prompt, source)
    notes = [
        note
        for note in [bump_contract(document, bundled_contract_version(), "prompt_source")]
        if note
    ]
    added = new_problems(context.inspected, document, sources)
    if added:
        raise Refusal(f"the plan would not check after the freeze: {added[0]}")
    replace_plan_file(original, document)
    return Frozen(source, reasons, tuple(notes))
