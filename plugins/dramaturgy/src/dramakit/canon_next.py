"""CAN-018: an episode of a series that asks for a next card names the next episode on it."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded, shown

LOG = logging.getLogger(__name__)


def next_card(subject: Subject) -> list[Issue]:
    """CAN-018: when `format.next_card` is set and the bible lists the episode after this one, the
    call to action names it by number, and by title where the bible gives one.
    """
    canon = subject.series
    if not canon.bible.format.next_card:
        raise Unavailable("the series does not set format.next_card")
    following = canon.bible.episode(canon.episode + 1)
    if following is None:
        raise Unavailable(f"the bible lists no episode {canon.episode + 1} after this one")
    call = subject.brief.call_to_action
    wanted = _wanted(following.number, following.title)
    if call is None:
        return [_issue("brief.call_to_action", "has no call to action", wanted, None)]
    named = _names_number(call.text, following.number)
    titled = following.title is None or folded(following.title) in folded(call.text)
    LOG.debug("next card of episode %d: number %s, title %s", canon.episode, named, titled)
    if named and titled:
        return []
    return [_issue("brief.call_to_action.text", "does not name it", wanted, call.text)]


def _names_number(text: str, number: int) -> bool:
    return re.search(rf"(?:episode|ep\.?|e|part|#)\s*0*{number}\b", text, re.IGNORECASE) is not None


def _wanted(number: int, title: str | None) -> str:
    return f"episode {number}" if title is None else f"episode {number}, {shown(title)}"


def _issue(path: str, what: str, wanted: str, text: str | None) -> Issue:
    held = "none" if text is None else shown(text)
    return Issue(
        path,
        f"The series asks each episode to end on a card for the next one, and this episode {what} "
        f"of {wanted}.",
        f"format.next_card is true and the bible lists {wanted}; the call to action is {held}",
        FixKind.CREATIVE,
        f"Propose a call to action that names {wanted} and ask the user to approve it at the "
        "brief gate (`dramakit series open` prints it), or ask the owner to unset next_card.",
    )
