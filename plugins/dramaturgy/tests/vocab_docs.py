"""Helpers for the tests of the vocabulary checks: run one check by its name, read what it found."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.catalog import Catalog
from dramakit.check_vocab import EVALUATORS
from dramakit.families import Families, FamilyParams, Template
from dramakit.family_terms import CameraVocabulary
from dramakit.findings import Issue
from dramakit.subject import Subject
from issue_docs import paths

MakeSubject = Callable[..., Subject]
places = paths  # test_vocab_profiles.py still reads it under this name

SCRIPT_FILE = "harbour-morning.fountain"


def found(check: str, subject: Subject) -> list[Issue]:
    """What the check of that name finds in the subject."""
    return EVALUATORS[check](subject)


def words_of(issue: Issue) -> str:
    """Everything an issue says, in one text, for a test of what it must not say."""
    return " ".join(part for part in (issue.message, issue.quote, issue.suggested_fix) if part)


def social_catalog(
    make_catalog: Callable[..., Catalog],
    make_families: Callable[..., Families],
    make_params: Callable[..., FamilyParams],
    make_template: Callable[..., Template],
    camera: CameraVocabulary | None = None,
) -> Catalog:
    """The shipped data with a family table made in the test: social, one-act and its own words."""
    changes = {} if camera is None else {"camera": camera}
    families = make_families(
        names=("social",),
        params={"social": make_params(family="social")},
        templates=(make_template(id="one-act", families=("social",)),),
        **changes,
    )
    return make_catalog(families=families)


def add_character(**fields: object) -> dict[str, object]:
    """An edit that declares one more character after the ones the example has."""
    return {"characters": lambda old: [*old, fields]}


def script_with(*cues: str) -> str:
    """A script whose speakers are `cues`, the first on line 5 and each next one three lines on."""
    blocks = ["EXT. HARBOUR PIER - DAWN", "Mist lies on flat water."]
    blocks += [f"{cue}\nA line of speech." for cue in cues]
    return "\n\n".join(blocks) + "\n"


def cue_place(position: int) -> str:
    return f"{SCRIPT_FILE}:{5 + 3 * position}"
