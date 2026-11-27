"""An allowance recorded once in the brief stands for the per-round waivers it replaces: a covered
rule that finds the allowed thing writes an info note, a hit on another thing still fires.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from document_edits import Json
from dramakit.decisions import DecisionBook
from dramakit.findings import Severity
from dramakit.plan_locations import beat_scene_places
from dramakit.review_gate import GateBasis, GateResult, run_gate
from dramakit.review_rules import named_rules
from dramakit.rules import RuleRegistry
from fixtures_package import MakeSubject, PackageErrors
from fixtures_review import MakeReview, MakeRubric
from fixtures_review import make_class as make_class  # the fixture
from fixtures_review import make_review as make_review  # the fixture
from fixtures_review import make_rubric as make_rubric  # the fixture
from fixtures_review import shipped_review as shipped_review  # the fixture
from issue_docs import one
from review_docs import MakeRule, answer_of, checked, judged, registry_of
from vocab_docs import found

LIKENESS = "vocab.likeness_risk"

JudgeGate = Callable[[dict[str, object], dict[str, object]], GateResult]
BRAND_RULE = "SHT-035"
OWNER = "the client's own Arden Coupe, badge in frame"
ALLOWANCE = {"rules": [BRAND_RULE], "covers": "Arden", "words": OWNER, "on": "2026-11-12"}
VEHICLES = "vocab.vehicle_motion"
RIDING = {"shots[1].action": "The black car speeds past the pier."}


def with_allowance(**changes: object) -> dict[str, object]:
    return {"brief.allowances": [{**ALLOWANCE, **changes}]}


def brand_finding(brand: str) -> dict[str, object]:
    path = "shots[0].action"
    return {
        "rule": BRAND_RULE,
        "severity": "warning",
        "message": f"A {brand} badge is a real brand in frame.",
        "quote": f'{path} reads "a {brand} badge on the grille"',
        "path": path,
    }


@pytest.fixture
def judge_gate(
    make_rule: MakeRule,
    make_artifact: MakeArtifact,
    make_review: MakeReview,
    make_rubric: MakeRubric,
) -> JudgeGate:
    registry: RuleRegistry = registry_of(judged(make_rule, BRAND_RULE, skill="drama-shots"))

    def run(edits: dict[str, object], finding: dict[str, object]) -> GateResult:
        basis = GateBasis(
            rules=named_rules(registry, BRAND_RULE),
            artifact=make_artifact({"shots[0].action": "a Arden badge on the grille", **edits}),
            decisions=DecisionBook([]),
            review=make_review(rubric=make_rubric(guarded=(1, 4, 7, 11))),
        )
        return run_gate(basis, answer_of([finding], [checked(BRAND_RULE)]))

    return run


class TestTheBriefRecordsAnAllowance:
    def test_the_schema_accepts_the_field(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"]["allowances"] = [ALLOWANCE]

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("missing", ["rules", "covers", "words", "on"])
    def test_an_entry_names_its_rules_thing_words_and_day(
        self, harbour: Json, package_errors: PackageErrors, missing: str
    ) -> None:
        harbour["brief"]["allowances"] = [{k: v for k, v in ALLOWANCE.items() if k != missing}]

        assert package_errors(harbour) == ["brief/allowances/0:required"]

    def test_the_package_reads_it(self, make_subject: MakeSubject) -> None:
        (read,) = make_subject(with_allowance()).package.brief.allowances

        assert (read.rules, read.covers, read.words) == ((BRAND_RULE,), "Arden", OWNER)

    def test_a_day_that_does_not_exist_is_refused(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Exception, match="calendar day"):
            make_subject(with_allowance(on="2026-02-30"))


class TestAJudgedRuleMeetsAnAllowedThing:
    def test_an_allowed_brand_is_an_info_note_naming_the_allowance(
        self, judge_gate: JudgeGate
    ) -> None:
        result = judge_gate(with_allowance(), brand_finding("Arden"))

        (entry,) = result.accepted
        assert entry["severity"] == Severity.INFO.value
        assert "allowed by the brief: Arden" in str(entry["message"])
        assert "suggested_fix" not in entry

    def test_an_unrelated_brand_still_fires(self, judge_gate: JudgeGate) -> None:
        edits = {**with_allowance(), "shots[0].action": "a Rolex badge on the grille"}

        result = judge_gate(edits, brand_finding("Rolex"))

        (entry,) = result.accepted
        assert entry["severity"] == Severity.WARNING.value
        assert "allowed by the brief" not in str(entry["message"])

    def test_without_an_allowance_the_brand_fires(self, judge_gate: JudgeGate) -> None:
        (entry,) = judge_gate({}, brand_finding("Arden")).accepted

        assert entry["severity"] == Severity.WARNING.value


class TestAScriptedRuleMeetsAnAllowedThing:
    def test_an_allowed_place_mismatch_is_info(self, make_subject: MakeSubject) -> None:
        edits = {
            "scenes[1].location_id": "market",
            "brief.allowances": [{**ALLOWANCE, "rules": ["SHT-033"], "covers": "sc2"}],
        }

        issue = one(beat_scene_places(make_subject(edits)))

        assert issue.at_most is Severity.INFO
        assert "allowed by the brief: sc2" in issue.message

    def test_a_mismatch_the_allowance_does_not_name_still_fires(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "scenes[1].location_id": "market",
            "brief.allowances": [{**ALLOWANCE, "rules": ["SHT-033"], "covers": "sc1"}],
        }

        assert one(beat_scene_places(make_subject(edits))).at_most is None

    def test_an_allowed_vehicle_move_keeps_a_warning_with_the_restage(
        self, make_subject: MakeSubject
    ) -> None:
        allowance = {**ALLOWANCE, "rules": ["SHT-092"], "covers": "car"}
        subject = make_subject({**RIDING, "brief.allowances": [allowance]})

        issue = one(found(VEHICLES, subject))

        assert issue.at_most is None
        assert "allows" in issue.message
        assert "allowed by the brief: car" in issue.message
        assert "locked-off prop" in (issue.suggested_fix or "")
        assert "two cuts" in (issue.suggested_fix or "")

    def test_an_allowed_likeness_is_info_and_another_one_still_fires(
        self, make_subject: MakeSubject
    ) -> None:
        action = "A man who looks like Tom Hanks mends a net."
        allowance = {**ALLOWANCE, "rules": ["SHT-022"], "covers": "Tom Hanks"}

        edits = {"shots[1].action": action, "brief.allowances": [allowance]}
        elsewhere = {**edits, "shots[1].action": action.replace("Tom Hanks", "Meryl Streep")}

        allowed = one(found(LIKENESS, make_subject(edits)))
        other = one(found(LIKENESS, make_subject(elsewhere)))

        assert allowed.at_most is Severity.INFO
        assert other.at_most is None
