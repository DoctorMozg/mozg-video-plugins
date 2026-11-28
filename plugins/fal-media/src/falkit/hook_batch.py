"""The requests of a submit_jobs call, each with the ledger key under which its job is held."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from falkit.billable_request import BadRequestError, BillableRequest, read_request
from falkit.text import quoted

BATCH_TOOL: Final = "submit_jobs"
# The ledger knows each job of a batch as a submit_job of its own.
ITEM_TOOL: Final = "submit_job"
# Documented by fal's tool description, read 2026-11-28: 1 to 8 requests in one call.
MAX_BATCH_REQUESTS: Final = 8
_CLEAN_SUBMISSION_KEY = re.compile(r"[A-Za-z0-9._-]{1,64}")


@dataclass(frozen=True)
class BatchItem:
    """One request of a batch: its caller-given index, its ledger key and what it asks for."""

    index: int
    key: str
    request: BillableRequest


def item_key(tool_use_id: str, index: int, submission_key: object = None) -> str:
    """The ledger key of one job; a plain submission key rides along, an odd one is left out."""
    key = f"{tool_use_id}:{index}"
    if isinstance(submission_key, str) and _CLEAN_SUBMISSION_KEY.fullmatch(submission_key):
        key += f":{submission_key}"
    return key


def read_batch(tool_use_id: str, tool_input: Mapping[str, object]) -> tuple[BatchItem, ...]:
    """The requests of a submit_jobs input in the order sent; anything unclear refuses the batch."""
    requests = tool_input.get("requests")
    if not isinstance(requests, list) or not 1 <= len(requests) <= MAX_BATCH_REQUESTS:
        raise BadRequestError(
            f"requests must be a list of 1 to {MAX_BATCH_REQUESTS} items, got {quoted(requests)}"
        )
    items: list[BatchItem] = []
    seen: set[int] = set()
    for position, raw in enumerate(requests):
        if not isinstance(raw, Mapping):
            raise BadRequestError(f"requests[{position}] must be an object, got {quoted(raw)}")
        index = raw.get("index")
        if isinstance(index, bool) or not isinstance(index, int):
            raise BadRequestError(
                f"requests[{position}].index must be a whole number, got {quoted(index)}"
            )
        if index in seen:
            raise BadRequestError(f"index {index} is used by more than one request")
        seen.add(index)
        try:
            request = read_request(raw)
        except BadRequestError as error:
            raise BadRequestError(f"item {index}: {error}") from error
        items.append(
            BatchItem(index, item_key(tool_use_id, index, raw.get("submission_key")), request)
        )
    return tuple(items)
