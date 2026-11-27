"""PKG-018: until the script exists, the text a reviewer's finding quotes is text of the package."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import RecordedFinding
from dramakit.package_artifact import Artifact
from dramakit.package_inputs import read_artifact, reviewed_findings
from dramakit.package_quotes import Gap, quote_gap
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# What the check can test of "quotes the field and the condition", said in every finding it makes.
EARLY_STAND_IN = (
    "as a stand-in for quoting the field and the condition, a reviewer's finding holds, in double "
    "quotes, text that the package has, as no script exists yet that could hold it instead"
)


def early_quotes(subject: Subject) -> list[Issue]:
    """The quotes of reviewer findings that no text of the package holds, while there is no script
    to hold them; PKG-011 looks a quote up in the package and the script together.
    """
    reviewed = reviewed_findings(subject)
    artifact = read_artifact(subject)
    _require_no_script(artifact)
    issues = [issue for index, recorded in reviewed for issue in _lost(index, recorded, artifact)]
    LOG.debug("%s: %d quotes no text of the package holds", subject.package.package_id, len(issues))
    return issues


def _require_no_script(artifact: Artifact) -> None:
    """The quotes are the check's only while no script exists to be quoted."""
    if artifact.script_read:
        raise Unavailable("the script is read, so each quote is held to it and to the package")
    if artifact.names:
        raise Unavailable(
            "the package names a script file that this run does not read, so a quote may be a "
            "line of it"
        )


def _lost(index: int, recorded: RecordedFinding, artifact: Artifact) -> list[Issue]:
    if recorded.quote is None or recorded.path is None:
        # A finding without a quote or a path is a fault of shape, which PKG-011 tells.
        return []
    gap = quote_gap(recorded.quote, recorded.path, artifact)
    # A quote with no excerpt, or with text under another path, is PKG-011's at every stage.
    if gap is None or gap.kind is not Gap.NOT_FOUND:
        return []
    where = f"tail.findings[{index}].quote"
    lost = shown(gap.detail)
    return [
        Issue(
            where,
            f"The finding of {recorded.rule} quotes {lost}, which is no text of the package, "
            "and the script is not written yet.",
            f"{where} quotes {lost}, which the package does not hold; {EARLY_STAND_IN}",
            FixKind.CREATIVE,
            "Quote the text as the package has it, or judge the rule again if the text has "
            "changed since.",
        )
    ]
