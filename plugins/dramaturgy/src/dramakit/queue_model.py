"""The review queue: checks that wait for a person, and what can be done to the list of them."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from dramakit.errors import DramaError
from dramakit.text import folded, is_blank, shown

LOG = logging.getLogger(__name__)

OPEN: Final = "open"
DONE: Final = "done"

ITEM_ID: Final = re.compile(r"Q[0-9]+")
PLUGIN: Final = re.compile(r"[a-z][a-z0-9-]*")
# What an item holds back: ids of rules, data rows and results, with the dots and slashes those use.
AFFECTED: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@/:+-]*")

# How many ids a message lists when it says what the queue holds.
_LISTED: Final = 8

# The text above the table of a queue file that the tool starts.
NEW_HEAD: Final = (
    "# Review queue",
    "",
    "Human checks collected during the build. A result that depends on one stays unreviewed "
    "until it is done.",
    "`Affects` lists the ids of the rules, data rows and results that stay unreviewed while the "
    "item is open.",
    "",
)


def require_item_id(value: str) -> str:
    if not ITEM_ID.fullmatch(value):
        raise ValueError(f"an item id is Q and a number, such as Q3, got {value!r}")
    return value


def _require_cell(text: str, what: str, *, required: bool) -> None:
    if required and is_blank(text):
        raise ValueError(f"{what} must be a non-empty text, got {text!r}")
    if text != text.strip():
        raise ValueError(f"{what} must not start or end with a space, got {text!r}")
    if "\n" in text or "\r" in text:
        raise ValueError(f"{what} must be a single line, got {text!r}")
    if "\\|" in text:
        raise ValueError(f"{what} cannot hold a backslash right before a pipe, got {text!r}")


def _distinct(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


@dataclass(frozen=True)
class QueueItem:
    """One row: what a person must check, what it waits for and which results it holds back."""

    id: str
    plugin: str
    check: str
    status: str
    needs: str = ""
    affects: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_item_id(self.id)
        _require_cell(self.plugin, f"the plugin of {self.id}", required=True)
        _require_cell(self.check, f"the check of {self.id}", required=True)
        _require_cell(self.status, f"the status of {self.id}", required=True)
        _require_cell(self.needs, f"what {self.id} needs", required=False)
        if [token for token in self.affects if not AFFECTED.fullmatch(token)]:
            raise ValueError(f"what {self.id} affects must be ids, got {list(self.affects)!r}")

    @property
    def is_open(self) -> bool:
        return self.status == OPEN

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "plugin": self.plugin,
            "check": self.check,
            "needs": self.needs,
            "affects": list(self.affects),
            "status": self.status,
        }


@dataclass(frozen=True)
class ReviewQueue:
    """The items of a queue file, and the lines around the table that stay as they were found."""

    items: tuple[QueueItem, ...] = ()
    head: tuple[str, ...] = NEW_HEAD
    tail: tuple[str, ...] = ()
    newline: str = "\n"

    def __post_init__(self) -> None:
        ids = [item.id for item in self.items]
        repeated = sorted({each for each in ids if ids.count(each) > 1})
        if repeated:
            raise ValueError(f"an item id can stand once in a queue, got {repeated} twice")

    def get(self, item_id: str) -> QueueItem:
        require_item_id(item_id)
        for item in self.items:
            if item.id == item_id:
                return item
        raise DramaError(f"{item_id} is not in the queue, which holds {self._span()}")

    def next_id(self) -> str:
        """One past the highest number used, so an item deleted by hand never has its id reused."""
        highest = max((int(item.id[1:]) for item in self.items), default=0)
        return f"Q{highest + 1}"

    def add(
        self, plugin: str, check: str, needs: Sequence[str] = (), affects: Sequence[str] = ()
    ) -> tuple[ReviewQueue, QueueItem]:
        """The queue with a new open item at the end, and that item."""
        if not PLUGIN.fullmatch(plugin):
            raise ValueError(f"the plugin must be a name such as fal-media, got {plugin!r}")
        text = check.strip()
        _require_cell(text, "the check", required=True)
        twin = self._open_twin(text)
        if twin is not None:
            raise DramaError(f"that check is already open as {twin.id}: {shown(twin.check)}")
        item = QueueItem(
            self.next_id(), plugin, text, OPEN, ", ".join(self._known(needs)), _distinct(affects)
        )
        LOG.info("queued %s for %s", item.id, plugin)
        return replace(self, items=(*self.items, item)), item

    def close(self, item_id: str) -> tuple[ReviewQueue, QueueItem]:
        """The queue with one open item done, and that item."""
        item = self.get(item_id)
        if item.status == DONE:
            raise DramaError(f"{item_id} is already {DONE}")
        if not item.is_open:
            raise DramaError(
                f"{item_id} has the status {shown(item.status)}; only {OPEN} can be closed"
            )
        closed = replace(item, status=DONE)
        items = tuple(closed if each.id == item_id else each for each in self.items)
        LOG.info("closed %s", item_id)
        return replace(self, items=items), closed

    def select(
        self, *, open_only: bool = False, affecting: str | None = None
    ) -> tuple[QueueItem, ...]:
        """The items that are open, when asked, and that hold back the result with this id."""
        if affecting is not None and not AFFECTED.fullmatch(affecting):
            raise ValueError(
                f"an id to look for must be like PKG-009 or tempo.eleven_v3, got {affecting!r}"
            )
        return tuple(
            item
            for item in self.items
            if (item.is_open or not open_only) and (affecting is None or affecting in item.affects)
        )

    def _open_twin(self, check: str) -> QueueItem | None:
        wanted = folded(check)
        return next(
            (item for item in self.items if item.is_open and folded(item.check) == wanted), None
        )

    def _known(self, needs: Sequence[str]) -> tuple[str, ...]:
        wanted = _distinct(require_item_id(each) for each in needs)
        unknown = [each for each in wanted if each not in {item.id for item in self.items}]
        if unknown:
            raise DramaError(
                f"cannot wait for {', '.join(unknown)}: the queue holds {self._span()}"
            )
        return wanted

    def _span(self) -> str:
        if not self.items:
            return "no items"
        ids = sorted((item.id for item in self.items), key=lambda each: int(each[1:]))
        more = len(ids) - _LISTED
        return ", ".join(ids[:_LISTED]) + (f" and {more} more" if more > 0 else "")
