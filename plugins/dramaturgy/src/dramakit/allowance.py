"""Something the brief itself asks for, which a rule would flag again in every round of review.

The owner's words are recorded once, at brief level; a rule that finds the allowed thing says so
in an info note instead of asking for a ruling, and a hit on anything else still fires.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from dramakit.fields import Fields
from dramakit.findings import Issue, Severity
from dramakit.text import clipped
from dramakit.validate import require_date, require_text

LOG = logging.getLogger(__name__)

_RULE_ID = re.compile(r"[A-Z]{3}-[0-9]{3}")
_WORDS_SHOWN = 80


@dataclass(frozen=True, kw_only=True)
class Allowance:
    """The rules it covers, the thing it covers, the owner's words and the day they were said."""

    rules: tuple[str, ...]
    covers: str
    words: str
    on: str

    def __post_init__(self) -> None:
        if not self.rules:
            raise ValueError(f"an allowance of {self.covers!r} must name at least one rule")
        for rule in self.rules:
            if not _RULE_ID.fullmatch(rule):
                raise ValueError(f"a rule id looks like SHT-035, got {rule!r}")
        require_text(self.covers, "what an allowance covers")
        require_text(self.words, "the owner's words of an allowance")
        require_date(self.on, "the day of an allowance")

    def covers_thing(self, ids: Iterable[str], text: str) -> bool:
        """Whether the thing is one of the ids, or is named, as a whole phrase, in the text."""
        wanted = self.covers.casefold()
        if any(each.casefold() == wanted for each in ids):
            return True
        words = r"\s+".join(re.escape(word) for word in wanted.split())
        return re.search(rf"(?<!\w){words}(?!\w)", text.casefold()) is not None

    @property
    def note(self) -> str:
        said = clipped(self.words, _WORDS_SHOWN)
        return f"allowed by the brief: {self.covers}, the owner said {said!r} on {self.on}"


def read_allowance(fields: Fields) -> Allowance:
    return Allowance(
        rules=fields.texts("rules"),
        covers=fields.text("covers"),
        words=fields.text("words"),
        on=fields.text("on"),
    )


def allowed(
    allowances: Sequence[Allowance], rule: str, ids: Iterable[str] = (), text: str = ""
) -> Allowance | None:
    """The first allowance that covers the rule and the thing the ids or the text name."""
    ids = tuple(ids)
    for each in allowances:
        if rule in each.rules and each.covers_thing(ids, text):
            LOG.info("%s: %s", rule, each.note)
            return each
    return None


def allow_issue(
    issue: Issue, rule: str, allowances: Sequence[Allowance], ids: Iterable[str], text: str = ""
) -> Issue:
    """The issue as an info note naming the allowance, when one covers it; else as it is."""
    found = allowed(allowances, rule, ids, text)
    if found is None:
        return issue
    return replace(
        issue,
        message=f"{issue.message} ({found.note})",
        fix_kind=None,
        suggested_fix=None,
        at_most=Severity.INFO,
    )
