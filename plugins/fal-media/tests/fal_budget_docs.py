"""Calls, lines and the day shared by the tests of `falkit budget`."""

from __future__ import annotations

from fal_ledger_docs import ENDPOINT, NOON, utc_day
from fal_plan_docs import Call
from falkit.ledger_events import Event

DAY = 86_400
SET_AT = "2026-10-24T11:00:00Z"
TODAY = utc_day(NOON)
HEAD = f"budget set {SET_AT}: "
FOOT = "charged is firm; held is a worst case that is still counted until the charge is known"
KEY = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
SIGNED = "https://v3.fal.media/files/zebra/clip.mp4?X-Amz-Signature=SECRETSIG0123456789"


def call(tool_use_id: str, state: str, days_ago: int = 0, charged: float = 1.0) -> list[Event]:
    """A call of this state, started `days_ago` days before the test clock, reserved at $2.00."""
    return Call(
        tool_use_id,
        ENDPOINT,
        {"prompt": tool_use_id},
        state=state,
        started=NOON - DAY * days_ago - 60,
        charged_usd=charged,
        reserved_usd=2.0,
    ).rows()


def verified(amount: float, days_ago: int = 0, tool_use_id: str = "toolu_1") -> list[Event]:
    return call(tool_use_id, "verified", days_ago, amount)
