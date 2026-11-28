"""The reply of submit_jobs split by the caller's index; a shape that is unclear matches nothing."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.hook_results import Reply, read_answer, read_reply

LOG = logging.getLogger(__name__)

# UNTESTED: fal's tool description (read 2026-11-28) says each result keeps its index, its
# endpoint_id and its job handles, and that an item may be a definite rejection or uncertain.
# No live batch reply has been seen, so the field names below are guesses read from that text.
_STATUS_KEYS = ("status", "outcome")
_REJECTED = frozenset({"rejected"})


@dataclass(frozen=True)
class ReplyItem:
    """One item of the reply: what it names, and whether it says the request was turned away."""

    index: int
    endpoint: str | None
    reply: Reply
    rejected: bool


@dataclass(frozen=True)
class BatchReply:
    """The items by index; an index that more than one item claims is in `repeated`."""

    items: Mapping[int, ReplyItem]
    repeated: frozenset[int]

    def item(self, index: int) -> ReplyItem | None:
        return None if index in self.repeated else self.items.get(index)

    def shared_request_ids(self) -> frozenset[str]:
        """Request ids that more than one item names: no item can be trusted with them."""
        counts = Counter(
            item.reply.request_id for item in self.items.values() if item.reply.request_id
        )
        return frozenset(found for found, number in counts.items() if number > 1)


def read_batch_reply(response: object) -> BatchReply | None:
    """The items of a reply, or None when it holds no list of objects with a whole `index`."""
    _, body = read_answer(response)
    raw = _item_list(body)
    if raw is None:
        LOG.warning("the submit_jobs reply holds no list of indexed items")
        return None
    items: dict[int, ReplyItem] = {}
    repeated: set[int] = set()
    for entry in raw:
        index = entry.get("index")
        if isinstance(index, bool) or not isinstance(index, int):
            continue
        if index in items:
            repeated.add(index)
        endpoint = entry.get("endpoint_id")
        reply = read_reply(entry)
        items[index] = ReplyItem(
            index,
            endpoint if isinstance(endpoint, str) else None,
            reply,
            _is_rejected(entry, reply),
        )
    return BatchReply(items, frozenset(repeated))


def _item_list(body: object) -> list[Mapping[str, object]] | None:
    """The first list of the reply (it, or one under a key of it) that holds indexed objects."""
    candidates = [body] if isinstance(body, list) else []
    if isinstance(body, Mapping):
        candidates = [value for value in body.values() if isinstance(value, list)]
    for candidate in candidates:
        objects = [entry for entry in candidate if isinstance(entry, Mapping)]
        if any(isinstance(entry.get("index"), int) for entry in objects):
            return objects
    return None


def _is_rejected(entry: Mapping[str, object], reply: Reply) -> bool:
    """A definite rejection says so in words and carries no job; anything else is not one."""
    for key in _STATUS_KEYS:
        value = entry.get(key)
        if isinstance(value, str) and value.strip().lower() in _REJECTED:
            return reply.request_id is None and reply.status_url is None
    return False
