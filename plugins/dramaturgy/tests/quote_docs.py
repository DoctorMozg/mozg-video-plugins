"""Reviewer findings to record in an example, and the subjects that look at the quotes in them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from artifact_docs import MakeArtifact
from dramakit.catalog import Catalog
from dramakit.package_artifact import Artifact
from dramakit.subject import Subject
from package_docs import Json, MakeDocument, MakeSubject, judging
from stage_docs import cut, subject_at

Judged = Callable[..., Subject]
EarlySubject = Callable[..., Subject]

# PKG-009 and PKG-010 are decided by a reviewer; PKG-003 is decided by a script.
REVIEWED = ("PKG-009", "PKG-010")
MESSAGE = "The idea needs more time than the 16 seconds there are."
IDEA = 'brief.idea reads "a fisherman coils his rope, steps into his blue boat"'
NO_REVIEWER_FINDING = "records no finding of a rule that a reviewer decides"
SOUND = {
    "rule": "PKG-009",
    "message": MESSAGE,
    "quote": f"{IDEA}, and the beats ask for 25 seconds of action",
    "path": "brief.idea",
}


def recording(*more: Json, **changes: object) -> Json:
    """The edit that records findings after the first one the harbour example holds: the first,
    from `changes` (index 1), and one more for each dict in `more`; each is `SOUND` with its
    changes. The findings the example records after its first stay behind them.
    """
    added = [{**SOUND, **each} for each in (changes, *more)]
    return {"tail.findings": lambda old: [*old[:1], *added, *old[1:]]}


@pytest.fixture
def judged(make_subject: MakeSubject, make_artifact: MakeArtifact) -> Judged:
    """The subject of a run whose registry has a reviewer decide PKG-009 and PKG-010, and that
    has read the package and the script as a reviewer does.
    """

    def make(edits: Json | None = None, *, base: str = "harbour") -> Subject:
        subject = judging(make_subject(edits, base=base), *REVIEWED)
        return replace(subject, artifact=make_artifact(edits, base=base))

    return make


@pytest.fixture
def early(make_document: MakeDocument, shipped_catalog: Catalog) -> EarlySubject:
    """The subject of a run up to a stage, whose package records findings (see `recording`).
    Only the package file is read, as the script is not written yet; the package is cut to the
    stage unless `whole` leaves it as complete as the example, which names its script file.
    """

    def make(stage: str, *more: Json, whole: bool = False, **changes: object) -> Subject:
        document = make_document(recording(*more, **changes))
        document = document if whole else cut(document, stage)
        subject = judging(subject_at(document, stage, shipped_catalog), *REVIEWED)
        return replace(subject, artifact=Artifact.of(document, None))

    return make
