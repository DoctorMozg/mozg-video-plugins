"""The part of a run_model or submit_job call that the guard reads: endpoint, input, marker."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from falkit.errors import FalError
from falkit.request_hash import input_sha256
from falkit.text import clipped, quoted

MAX_MARKER_CHARS = 120
# The two input fields that carry a take's marker: a text where the endpoint has one, else a seed.
TEXT_MARKER: Final = "end_user_id"
SEED_MARKER: Final = "seed"
# Every seed field of a pinned endpoint fits here; a number past it is no marker of ours.
_SEED_LIMIT = 2**64


class BadRequestError(FalError):
    """The call does not carry an endpoint and an input object, so it cannot be priced."""


@dataclass(frozen=True)
class BillableRequest:
    endpoint: str
    payload: Mapping[str, object]
    input_sha256: str
    # `end_user_id` of the input, else its whole-number `seed` as text: the take's marker.
    marker: str | None


def read_request(tool_input: Mapping[str, object]) -> BillableRequest:
    """The request a billable call asks for; a call lacking either part is refused."""
    endpoint = tool_input.get("endpoint_id")
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise BadRequestError(f"endpoint_id must be a non-empty text, got {quoted(endpoint)}")
    payload = tool_input.get("input")
    if not isinstance(payload, Mapping):
        raise BadRequestError(f"input must be a JSON object, got {quoted(payload)}")
    try:
        digest = input_sha256(payload)
    except ValueError as error:
        raise BadRequestError(str(error)) from error
    return BillableRequest(endpoint, payload, digest, read_marker(payload))


def read_marker(payload: Mapping[str, object]) -> str | None:
    """The take's marker of an input: `end_user_id` when it is a real text, else the seed."""
    text = payload.get(TEXT_MARKER)
    if isinstance(text, str) and text.strip():
        return clipped(text, MAX_MARKER_CHARS)
    seed = payload.get(SEED_MARKER)
    if isinstance(seed, bool) or not isinstance(seed, int) or not -_SEED_LIMIT < seed < _SEED_LIMIT:
        return None
    return str(seed)
