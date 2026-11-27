"""Fixtures for the review data: defaults to change, a small file to edit, the shipped file."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.gates import Question
from dramakit.review_data import RUBRIC_ROWS, ExcerptRule, ReviewData, Rubric, RuntimeClass
from dramakit.review_loader import load_review, parse_review

MakeClass = Callable[..., RuntimeClass]
MakeRubric = Callable[..., Rubric]
MakeReview = Callable[..., ReviewData]
MakeExcerpts = Callable[..., ExcerptRule]


def asked() -> list[Json]:
    """The one question every class of the small review file puts; gate ids are held to a plan."""
    return [{"gates": ["G1"]}]


def row_json(**changes: object) -> Json:
    """A row of the file with its statement and one source; a keyword adds or replaces a key."""
    entry = {
        "kind": "definition",
        "source": "contracts/production-package/schema.json",
        "population": "every package",
        "n": None,
        "verified_on": "2026-10-19",
    }
    return {"what": "A row of the review file.", "evidence": [entry]} | changes


@pytest.fixture
def make_class(make_evidence: Callable[..., Evidence]) -> MakeClass:
    def make(**changes: object) -> RuntimeClass:
        fields: dict[str, object] = {
            "seconds": 30,
            "joins": ("general",),
            "audition": False,
            "questions": (Question(("G1",)),),
            "fact": Fact("The shortest class.", (make_evidence(),)),
        }
        return RuntimeClass(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_rubric(make_evidence: Callable[..., Evidence]) -> MakeRubric:
    def make(**changes: object) -> Rubric:
        fields: dict[str, object] = {
            "ship_from": 20,
            "revise_from": 15,
            "guarded": (1, 4),
            "facts": {name: Fact(f"The {name} row.", (make_evidence(),)) for name in RUBRIC_ROWS},
        }
        return Rubric(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_excerpts(make_evidence: Callable[..., Evidence]) -> MakeExcerpts:
    def make(**changes: object) -> ExcerptRule:
        fields: dict[str, object] = {
            "rule": "SCR-039",
            "least": 2,
            "fact": Fact("Two lines.", (make_evidence(),)),
        }
        return ExcerptRule(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_review(
    make_class: MakeClass, make_rubric: MakeRubric, make_evidence: Callable[..., Evidence]
) -> MakeReview:
    """Three classes: general at 30 s, pacing at 60 s, two passes and an audition at 120 s."""

    def make(**changes: object) -> ReviewData:
        fields: dict[str, object] = {
            "fallback": "general",
            "assignment": Fact("Who reads what.", (make_evidence(),)),
            "classes": (
                make_class(),
                make_class(seconds=60, joins=("pacing",)),
                make_class(seconds=120, joins=("theme-tone", "continuity"), audition=True),
            ),
            "rubric": make_rubric(),
            "labels": (),
            "excerpts": (),
        }
        return ReviewData(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def review_json() -> Callable[[], Json]:
    """Decoded JSON of the small review file that `make_review` builds; a test edits its copy."""

    def make() -> Json:
        return {
            "assignment": {"fallback": "general"} | row_json(what="Who reads what."),
            "classes": [
                {"seconds": 30, "joins": ["general"], "audition": False, "questions": asked()}
                | row_json(),
                {"seconds": 60, "joins": ["pacing"], "audition": False, "questions": asked()}
                | row_json(),
                {
                    "seconds": 120,
                    "joins": ["theme-tone", "continuity"],
                    "audition": True,
                    "questions": asked(),
                }
                | row_json(),
            ],
            "rubric": {
                "ship_from": {"value": 20} | row_json(),
                "revise_from": {"value": 15} | row_json(),
                "guarded_criteria": {"value": [1, 4]} | row_json(),
            },
            "labels": [],
            "excerpts": [],
        }

    return make


@pytest.fixture
def small_review(review_json: Callable[[], Json]) -> ReviewData:
    return parse_review(review_json(), "the small review")


@pytest.fixture(scope="session")
def shipped_review() -> ReviewData:
    return load_review()
