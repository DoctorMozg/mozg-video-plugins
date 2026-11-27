"""The issue a listing check raises: where it stands, what is wrong and the text it quotes."""

from __future__ import annotations

from pubkit.findings import FixKind, Issue, Severity
from pubkit.text import clipped

QUOTE_SHOWN = 80
_EMPTY = "(empty)"


def issue_at(
    path: str, message: str, text: str, at_most: Severity | None = None, fix: str | None = None
) -> Issue:
    """An issue at `path` quoting the start of `text`; `at_most` caps a milder fault, and `fix`
    is a creative fix, since a listing is rewritten by a writer, not by a machine."""
    return Issue(
        path,
        message,
        clipped(text, QUOTE_SHOWN) if text.strip() else _EMPTY,
        FixKind.CREATIVE if fix else None,
        fix,
        at_most,
    )
