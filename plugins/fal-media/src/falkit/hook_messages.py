"""The texts of the questions and refusals that the money rules give to the model and the user."""

from __future__ import annotations

from collections.abc import Sequence

from falkit.billable_request import BillableRequest
from falkit.config import APPROVAL_TTL_SECONDS, RESERVATION_TTL_SECONDS
from falkit.estimate import Estimate
from falkit.estimate_core import usd
from falkit.ledger_entry import Entry
from falkit.ledger_money import CapOverrun, Confirmation
from falkit.plan_input import PlanForm
from falkit.text import quoted

# More than this many forms are counted rather than listed; the first ones are enough to find them.
_FORMS_SHOWN = 3


def overrun_message(overrun: CapOverrun) -> str:
    spent = overrun.spent
    return (
        f"The {overrun.cap} cap of {usd(overrun.limit_usd)} would be broken: {usd(spent.usd)} is "
        f"already counted ({usd(spent.held_usd)} held at worst case, {usd(spent.charged_usd)} "
        f"charged) and this call adds up to {usd(overrun.cost_usd)}. Ask the user to raise the "
        "cap with `falkit budget set`, or to settle old reservations."
    )


def confirmation_message(confirmation: Confirmation, cost: float) -> str:
    if confirmation.reason == "threshold":
        return (
            f"This call costs up to {usd(cost)}, at or above the confirmation threshold of "
            f"{usd(confirmation.limit_usd)}."
        )
    return (
        f"This call costs up to {usd(cost)}, more than half of the "
        f"{usd(confirmation.remaining_usd)} that remains."
    )


def unresolved_forms_message(forms: Sequence[PlanForm]) -> str:
    """The words that refuse a call whose input still holds strings that only a plan resolves."""
    if not forms:
        raise ValueError("forms must hold at least one plan form")
    shown = ", ".join(f"{form.path} ({quoted(form.text)})" for form in forms[:_FORMS_SHOWN])
    if len(forms) > _FORMS_SHOWN:
        shown += f" and {len(forms) - _FORMS_SHOWN} more"
    holds = "a plan form that was" if len(forms) == 1 else f"{len(forms)} plan forms that were"
    return (
        f"The input holds {holds} never resolved, so fal would get it as plain text: {shown}. "
        "A plan form is resolved by falkit, never by hand: run `falkit plan next PLAN` and send "
        "the input it prints, unchanged (for a local file it names the upload to make first). "
        "Nothing was reserved."
    )


def ask_message(
    tool: str, request: BillableRequest, estimate: Estimate, asks: list[tuple[str, str]]
) -> str:
    head = (
        f"{tool} on {request.endpoint}: up to {usd(estimate.worst_case_usd)} "
        f"(expected {usd(estimate.expected_usd)})."
    )
    return " ".join([head, *(text for _, text in asks)])


def unheard_ask_instruction(call: str, mode: str) -> str:
    """What the agent does with a question the guard refused to put where nobody would see it."""
    return (
        f"In {mode} mode the question of a hook reaches nobody, so the call is refused. Put the "
        "question above to the user with AskUserQuestion, options Approve and Reject. Only on "
        f"Approve run `falkit allow-once {call}` and send the identical call again within "
        f"{APPROVAL_TTL_SECONDS / 60:g} minutes; on Reject, or with no answer, do not."
    )


def asked_again_message(tool: str, request: BillableRequest, held: Entry) -> str:
    return (
        f"{tool} on {request.endpoint}: up to {usd(held.usd_reserved)}. This call was put to the "
        "person already and holds that amount until it is answered."
    )


def unanswered_ask_refusal(earlier: Entry) -> tuple[str, str]:
    """The rule and the words that refuse a repeat of a call the person was asked about."""
    call = earlier.tool_use_id
    if earlier.state == "orphaned":
        return "duplicate_orphaned", (
            f"An identical call ({call}) was put to the person and no reply was recorded: it was "
            "declined or it is running. Ask which. If it was declined, `falkit orphans --release "
            f"{call} --reason TEXT` frees it, and so does the end of the session that asked; if "
            "it was approved, check the fal dashboard. Do not resubmit."
        )
    return "duplicate_in_flight", (
        f"An identical call ({call}) was put to the person and has no answer yet; do not "
        "resubmit it. If it was declined, the end of the session that asked frees it, and "
        f"`falkit orphans` can release it once {RESERVATION_TTL_SECONDS:g} s have passed since "
        "it was asked."
    )
