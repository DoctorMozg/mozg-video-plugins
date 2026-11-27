"""Reads the reply of `wait_for_jobs`: each job it hands back, as the answer a poll would give."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.hook_results import Reply, clean_id, read_answer, read_reply

LOG = logging.getLogger(__name__)

WAIT_TOOL = "wait_for_jobs"
# What a poll of the job would say; the job's `media` list and its hints only repeat the result.
_POLL_FIELDS = (
    "request_id",
    "status_url",
    "response_url",
    "cancel_url",
    "status",
    "result",
    "error",
    "error_type",
    "detail",
)


@dataclass(frozen=True)
class WaitedJob:
    """One job of the reply; `fileable` is set for a job that ended with a result or an error."""

    request_id: str
    endpoint: str | None
    reply: Reply
    fileable: bool


def read_waited(response: object) -> tuple[WaitedJob, ...] | None:
    """The jobs of a reply; None when the reply holds no job list. A job that cannot be read is
    left out, because its neighbours are still good."""
    _, body = read_answer(response)
    jobs = body.get("jobs") if isinstance(body, Mapping) else None
    if not isinstance(jobs, list):
        return None
    return tuple(job for item in jobs if (job := _job(item)) is not None)


def _job(item: object) -> WaitedJob | None:
    if not isinstance(item, Mapping):
        LOG.warning("a job of the wait_for_jobs reply is not an object and is skipped")
        return None
    request_id = clean_id(item.get("request_id"))
    if request_id is None:
        LOG.warning("a job of the wait_for_jobs reply names no usable request id and is skipped")
        return None
    reply = read_reply({key: item[key] for key in _POLL_FIELDS if key in item})
    endpoint = item.get("endpoint_id")
    # The reply's own `terminal` and `has_result` decide; a status word is not trusted for them.
    fileable = item.get("terminal") is True and (
        item.get("has_result") is True or reply.error is not None
    )
    return WaitedJob(request_id, endpoint if isinstance(endpoint, str) else None, reply, fileable)
