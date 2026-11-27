"""Runs the hook command the way Claude Code does: a payload on stdin, a code and two texts out."""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import date
from typing import NamedTuple

from fal_hook_docs import TODAY, encoded
from falkit.hook_main import main


class Ran(NamedTuple):
    code: int
    out: str
    err: str


Hook = Callable[..., Ran]


class FrozenDate(date):
    """A calendar that stands still, so prices stay fresh however long the tests live."""

    @classmethod
    def today(cls) -> FrozenDate:
        return cls(TODAY.year, TODAY.month, TODAY.day)


def run_hook(payload: object, *argv: str, env: dict[str, str] | None = None) -> Ran:
    """Feeds a payload (an object to encode, or the bytes or text as they are) to the hook."""
    if isinstance(payload, dict):
        stdin = io.BytesIO(encoded(payload).encode("utf-8"))
    elif isinstance(payload, bytes):
        stdin = io.BytesIO(payload)
    else:
        stdin = io.BytesIO(str(payload).encode("utf-8"))
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv) or ["pre"], stdin=stdin, stdout=out, stderr=err, env=env)
    return Ran(code, out.getvalue(), err.getvalue())
