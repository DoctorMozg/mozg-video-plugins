"""`--set FIELD=VALUE`: a field written into the input of a request the command makes."""

from __future__ import annotations

import argparse
import json

SET_HELP = (
    "an input field of the new request as FIELD=VALUE (JSON when it parses, else text); repeat "
    "for several. It goes over what is carried from the master, and the plan check refuses a "
    "field or value the endpoint's schema does not take"
)


def set_field(text: str) -> tuple[str, object]:
    """One `FIELD=VALUE` of the command line; the value is JSON where it parses, else the text."""
    name, equals, raw = text.partition("=")
    if not equals or not name.strip():
        raise argparse.ArgumentTypeError(f"--set takes FIELD=VALUE, got {text!r}")
    try:
        return name.strip(), json.loads(raw)
    except json.JSONDecodeError:
        return name.strip(), raw
