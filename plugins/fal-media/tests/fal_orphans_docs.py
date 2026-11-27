"""Calls and lines shared by the tests of `falkit orphans`."""

from __future__ import annotations

from fal_ledger_docs import ENDPOINT, NOON
from fal_plan_docs import Call, demo_marker
from falkit.ledger_events import Event

SECRET = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
LINE = (
    "toolu_1  fal-ai/test/video  sent 2026-10-24T11:50:00Z to 2026-10-24T11:53:00Z  "
    f"marker {demo_marker('shot', 1)}  worst case $2.00  not decided"
)


def a_call(
    tool_use_id: str, state: str, age: float, marker: str | None = demo_marker("shot", 1)
) -> Call:
    """A call of this state that was sent `age` seconds before the test clock."""
    payload = {"prompt": tool_use_id}
    return Call(
        tool_use_id,
        ENDPOINT,
        payload if marker is None else {**payload, "end_user_id": marker},
        state=state,
        started=NOON - age,
        reserved_usd=2.0,
    )


def an_orphan(tool_use_id: str = "toolu_1", age: float = 600.0) -> list[Event]:
    return a_call(tool_use_id, "orphaned", age).rows()
