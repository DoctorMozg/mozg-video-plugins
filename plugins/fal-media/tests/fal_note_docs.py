"""Calls and addresses shared by the tests of `falkit note`."""

from __future__ import annotations

from dataclasses import replace

from fal_ledger_docs import ENDPOINT, NOON
from fal_plan_docs import Call
from falkit.ledger_events import Event

SECRET = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
FILE = "https://v3.fal.media/files/zebra/clip.mp4"
OTHER_FILE = "https://v3.fal.media/files/zebra/audio.mp3"
NEXT_FETCH = "next: falkit fetch toolu_1 --out DIR"


def a_call(state: str, tool_use_id: str = "toolu_1", url: str | None = None) -> list[Event]:
    """A call of this state whose reply named no output address unless `url` is given."""
    call = Call(tool_use_id, ENDPOINT, {"prompt": tool_use_id}, state=state, started=NOON - 900)
    return replace(call, url=url).rows()
