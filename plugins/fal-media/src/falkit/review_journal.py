"""The `verdict` row of the journal: who judged a file, what was said, what it settles."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from falkit.cover_span import COVER_FIELD, Cover
from falkit.file_review import VERDICTS
from falkit.journal_fields import DISPOSITIONS_OF, SOURCES
from falkit.journal_rows import Head
from falkit.journal_scrub import scrub_text
from falkit.journal_store import JournalFactory
from falkit.ledger_entry import Entry
from falkit.text import quoted

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Judgement:
    """One verdict on one fetched file, with the call it belongs to."""

    entry: Entry
    verdict: str
    file_sha256: str
    file_name: str
    by: str
    reason: str | None = None
    tags: tuple[str, ...] = ()
    # The QC decision the verdict makes, and the codes of the findings it covers.
    disposition: str | None = None
    codes: tuple[str, ...] = ()
    # The stretches of a take the user keeps, in seconds of the file, and who set them.
    usable: tuple[tuple[float, float], ...] = ()
    usable_source: str = "user"
    # The joint a pair judgement is about; None for a verdict on the file alone.
    join: str | None = None
    # The insert that hides the fault a pass leaves in the take, with the span it covers.
    covered: Cover | None = None

    def __post_init__(self) -> None:
        if self.by not in SOURCES:
            raise ValueError(f"by must be one of {', '.join(SOURCES)}, got {self.by!r}")
        if self.verdict not in VERDICTS:
            raise ValueError(
                f"verdict must be one of {', '.join(VERDICTS)}, got {quoted(self.verdict)}"
            )
        check_disposition(self.verdict, self.disposition)
        check_codes(self.codes)
        if self.usable_source not in ("user", "agent", "measure", "kept"):
            raise ValueError(
                f"usable_source must be user, agent, measure or kept, got {self.usable_source!r}"
            )


def check_disposition(verdict: str, disposition: str | None) -> None:
    """A pass closes a finding as best_possible or creative_intent; a redo leaves it will_fix."""
    allowed = DISPOSITIONS_OF[verdict]
    if disposition is not None and disposition not in allowed:
        raise ValueError(
            f"a {verdict} verdict takes the disposition {' or '.join(allowed)}, "
            f"got {quoted(disposition)}"
        )


def check_codes(codes: tuple[str, ...]) -> None:
    blank = [code for code in codes if not isinstance(code, str) or not code.strip()]
    if blank:
        raise ValueError(f"a code must be a non-empty text, got {quoted(blank[0])}")


def journal_verdict(journal: JournalFactory, judged: Judgement) -> str | None:
    """Appends the verdict row; the text of the fault when it could not, for a note to the user."""
    fields: dict[str, object] = {
        "by": judged.by,
        "verdict": judged.verdict,
        "file_sha256": judged.file_sha256,
        "file": judged.file_name,
    }
    if judged.reason is not None:
        fields["reason"] = scrub_text(judged.reason)
    if judged.tags:
        fields["tags"] = list(judged.tags)
    if judged.disposition is not None:
        fields["disposition"] = judged.disposition
    if judged.codes:
        fields["codes"] = list(dict.fromkeys(judged.codes))
    if judged.usable:
        fields["usable"] = [{"from_s": start, "to_s": end} for start, end in judged.usable]
        # Left out for the user's own stretch, so such a row stays readable by an older falkit.
        if judged.usable_source != "user":
            fields["usable_source"] = judged.usable_source
    if judged.join is not None:
        fields["join"] = judged.join
    if judged.covered is not None:
        fields[COVER_FIELD] = judged.covered.as_field()
    entry = judged.entry
    try:
        journal().add(
            "verdict", Head(entry.tool_use_id, entry.endpoint, request_id=entry.request_id), fields
        )
    except Exception as error:
        # The ledger holds the verdict already; the journal is only the evidence beside it.
        LOG.warning("the journal did not take the verdict on %s", entry.tool_use_id, exc_info=True)
        return str(error) or type(error).__name__
    LOG.info(
        "%s: the %s verdict of the %s is in the journal",
        entry.tool_use_id,
        judged.verdict,
        judged.by,
    )
    return None
