"""Command line values the money commands share: dollars, a day, a call id, some words."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from falkit.hook_errors import redacted
from falkit.hook_results import clean_id
from falkit.ledger_events import InvalidEventError, require_day
from falkit.text import quoted
from falkit.validate import require_non_negative, require_positive

Check = Callable[[object, str], float]


def _dollars(text: str, check: Check, wanted: str) -> float:
    try:
        return check(float(text), "amount")
    except ValueError:
        raise argparse.ArgumentTypeError(f"{quoted(text)} is not {wanted}") from None


def positive_usd(text: str) -> float:
    """Dollars above zero, for a cap."""
    return _dollars(text, require_positive, "an amount in dollars above 0")


def usd_amount(text: str) -> float:
    """Dollars, zero allowed, for a charge or a threshold."""
    return _dollars(text, require_non_negative, "an amount in dollars, 0 or more")


def day(text: str) -> str:
    try:
        return require_day(text.strip(), "the day")
    except InvalidEventError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def call_id(text: str) -> str:
    """A tool_use_id or a request id, as typed, without the blanks around it."""
    found = text.strip()
    if not found:
        raise argparse.ArgumentTypeError("the call id needs a name")
    return found


def words(text: str) -> str:
    """A reason or a remark: one line, with keys and url queries masked before it is stored."""
    found = redacted(text)
    if not found:
        raise argparse.ArgumentTypeError("the text needs words")
    return found


def home_folder(text: str) -> Path:
    """Another fal-media home, named by its folder, which must be there."""
    if not text.strip():
        raise argparse.ArgumentTypeError("the home needs the path of its folder")
    found = Path(text.strip()).expanduser()
    if not found.is_dir():
        raise argparse.ArgumentTypeError(f"{quoted(text)} is not a folder")
    return found.resolve()


def request_id(text: str) -> str:
    """A request id as fal makes them; the same rule the hooks use to trust one."""
    found = clean_id(text)
    if found is None:
        raise argparse.ArgumentTypeError(f"{quoted(text)} is not a request id as fal makes them")
    return found
