"""A take whose request changed after its call: found through the journal, judged as it was sent."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from falkit.journal_calls import JournalCall, join
from falkit.journal_rows import Row
from falkit.journal_store import JournalFactory
from falkit.judge_sent_input import LinkTracer, restored
from falkit.judge_sheet import prompt_of
from falkit.plan_input import MARKER_FIELD, planned_input
from falkit.plan_model import Step
from falkit.plan_status import StepStatus
from falkit.text import clipped

LOG = logging.getLogger(__name__)

_PROMPT_CHARS = 200


@dataclass(frozen=True)
class SentRequest:
    """A call that no longer matches its request, and what the journal holds of what it sent."""

    call: str
    # The prompt as it was sent; None where no journal row of the call holds it.
    prompt: str | None
    # The prompt of the request in the plan now.
    current: str | None
    # The input the call sent, with each reference as the link it stood for; empty when unknown.
    sent_input: Mapping[str, object] = field(default_factory=dict)
    # The sent input in plan forms, when every link of it is explained; None otherwise.
    restored: Mapping[str, object] | None = None
    endpoint: str | None = None
    # What the plan changed since the call apart from the prompt: the endpoint, input fields.
    changed: tuple[str, ...] = ()
    untraced: int = 0

    @property
    def reworded(self) -> bool:
        return self.prompt is not None and self.prompt != self.current

    @property
    def note(self) -> str:
        if self.prompt is None and not self.sent_input:
            return (
                f"{self.call} no longer matches its request and the journal holds no row of what "
                "it sent, so it is judged against the request as the plan has it now"
            )
        if self.reworded:
            text = (
                f"the prompt of the request was reworded after {self.call} was sent, so the take "
                "is judged against the request as it was sent: "
                f"{clipped(self.prompt or '', _PROMPT_CHARS)}"
            )
        else:
            text = (
                f"{self.call} no longer matches its request, though its prompt is the one that "
                "was sent: something else in the request's input changed after the call"
            )
        if self.changed:
            text += (
                f"; it was sent with other {', '.join(self.changed)} than the plan has now, "
                "and is judged with those"
            )
        if self.untraced:
            text += (
                f"; {self.untraced} link(s) of what it sent are in neither the ledger nor the "
                "upload records, so its other inputs are taken as the plan has them now"
            )
        return text


def as_sent(step: Step, sent: SentRequest | None) -> Step:
    """The request as its call sent it: whole when every link is explained, else its prompt."""
    if sent is None:
        return step
    if sent.restored is not None:
        return replace(step, endpoint=sent.endpoint or step.endpoint, input=dict(sent.restored))
    if sent.prompt is None or not sent.reworded:
        return step
    return replace(step, input={**step.input, "prompt": sent.prompt})


class SentCalls:
    """The rows and calls of the journal, read once and only when a lookup needs them."""

    def __init__(self, journal: JournalFactory) -> None:
        self._journal = journal
        self._rows: tuple[Row, ...] | None = None
        self._calls: Mapping[str, JournalCall] | None = None

    @property
    def rows(self) -> tuple[Row, ...]:
        """Empty where the journal cannot be read, so no decision written in it counts."""
        if self._rows is None:
            try:
                self._rows = self._journal().read().rows
            except Exception:
                # The journal is evidence beside the ledger; a judgement goes on without it.
                LOG.warning("the journal could not be read for the judge", exc_info=True)
                self._rows = ()
        return self._rows

    @property
    def calls(self) -> Mapping[str, JournalCall]:
        if self._calls is None:
            self._calls = {call.call: call for call in join(self.rows)}
        return self._calls

    def get(self, call: str) -> JournalCall | None:
        return self.calls.get(call)

    def of_step(self, plan_id: str, step_id: str, take: int | None) -> JournalCall | None:
        """The newest fetched call the journal ties to the request, or the one of try `take`."""
        found = [
            (_take_of(call), call)
            for call in self.calls.values()
            if call.plan_id == plan_id
            and call.step_id == step_id
            and call.result == "verified"
            and (take is None or _take_of(call) == take)
        ]
        if not found:
            return None
        return max(found, key=lambda each: (each[0] or 0, each[1].started))[1]


def _take_of(call: JournalCall) -> int | None:
    for row in reversed(call.outcomes):
        number = row.fields.get("take")
        if isinstance(number, int) and not isinstance(number, bool):
            return number
    return None


def sent_by(
    calls: SentCalls, item: StepStatus, call: str, tracer: LinkTracer | None = None
) -> SentRequest | None:
    """None for a call that is one of the request's own takes: the plan's request is as it was."""
    if any(take.entry.tool_use_id == call for take in item.takes):
        return None
    found = calls.get(call)
    if found is None:
        return SentRequest(call, None, prompt_of(item.step))
    row = found.sent
    raw = None if row is None else row.fields.get("input")
    sent_input: Mapping[str, object] = raw if isinstance(raw, Mapping) else {}
    back = None if not sent_input or tracer is None else restored(sent_input, tracer)
    whole = None if back is None or back.untraced else back.input
    return SentRequest(
        call,
        found.prompt,
        prompt_of(item.step),
        sent_input,
        whole,
        found.endpoint,
        () if whole is None else _changed(item, found.endpoint, whole),
        0 if back is None else len(back.untraced),
    )


def _changed(item: StepStatus, endpoint: str, sent: Mapping[str, object]) -> tuple[str, ...]:
    """The endpoint and the input fields that differ, leaving out the prompt and the marker."""
    step = item.step
    # The take's marker differs from call to call by design; on H3 it is the seed.
    left_out = {"prompt", MARKER_FIELD, *(() if item.slot is None else (item.slot.field,))}
    keys = sorted(set(step.input) | set(sent))
    fields = [key for key in keys if key not in left_out and step.input.get(key) != sent.get(key)]
    return (*(("endpoint",) if endpoint != step.endpoint else ()), *fields)


def looked_for(plan_id: str, item: StepStatus, outputs: Mapping[str, str]) -> str:
    """What a search found nothing for, and the way round it: a plan with the old prompt."""
    planned = planned_input(item.step, outputs, item.next_marker, item.media)
    if planned.unresolved or planned.unrecorded:
        waits = ", ".join((*planned.unresolved, *planned.unrecorded))
        asked = f"its input waits for {waits}, so it has no request hash yet"
    else:
        asked = f"the request hash looked for was {planned.sha256}"
    return (
        f"{asked}, and no fetched call of {item.step.id} in plan {plan_id} is in the journal. "
        "If its prompt was reworded after the call, judge with a backup of the plan that still "
        "has the old prompt, or name the take with --file PATH"
    )
