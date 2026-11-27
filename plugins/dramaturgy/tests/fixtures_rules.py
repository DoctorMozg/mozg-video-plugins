"""Fixtures for findings, evidence, rules and the registry that holds them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date

import pytest
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.findings import Finding, FixKind, Issue, Severity, Status
from dramakit.rules import Override, Rule, RuleRegistry, Tier
from dramakit.rules_loader import DEFAULT_PATH, load_registry, parse_registry

TODAY = date(2026, 10, 19)

Registry = dict[str, object]


@pytest.fixture
def today() -> date:
    return TODAY


@pytest.fixture
def make_issue() -> Callable[..., Issue]:
    """An issue of the camera-word check at line 3 of a script, with a creative fix."""

    def make(**changes: object) -> Issue:
        base = Issue(
            "pier.fountain:3",
            'An action line gives a camera direction: "pans"',
            "pier.fountain: an action line names no shot, move or lens",
            FixKind.CREATIVE,
            "Say what is in the scene.",
        )
        return replace(base, **changes)  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_finding(make_issue: Callable[..., Issue]) -> Callable[..., Finding]:
    """The finding that the default issue makes, of any severity: the tier does not cap it here."""

    def make(severity: Severity = Severity.WARNING, **changes: object) -> Finding:
        issue = make_issue()
        base = Finding(
            rule="SCR-004",
            tier="craft_default",
            severity=severity,
            message=issue.message,
            quote=issue.quote,
            skill="drama-script",
            path=issue.path,
            fix_kind=issue.fix_kind,
            suggested_fix=issue.suggested_fix,
            status=Status.VERIFIED,
        )
        return replace(base, **changes)  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_evidence() -> Callable[..., Evidence]:
    def make(**changes: object) -> Evidence:
        base = Evidence(
            kind=EvidenceKind.DEFINITION,
            source="contracts/production-package/schema.json",
            population="every package",
            n=None,
            verified_on=TODAY,
        )
        return replace(base, **changes)  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_rule(make_evidence: Callable[..., Evidence]) -> Callable[..., Rule]:
    def make(**changes: object) -> Rule:
        structural = changes.get("tier", Tier.STRUCTURAL) is Tier.STRUCTURAL
        fields: dict[str, object] = {
            "id": "TIM-001",
            "tier": Tier.STRUCTURAL,
            "statement": "A scene lasts exactly as long as its shots added together.",
            "check": "budget.scene_sum" if structural else "reviewer",
            "skill": "drama-shots",
            "override": Override.NEVER if structural else Override.WITH_REASON,
            "evidence": (make_evidence(),),
        }
        return Rule(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_registry(make_rule: Callable[..., Rule]) -> Callable[..., RuleRegistry]:
    def make(**changes: object) -> RuleRegistry:
        base = RuleRegistry(
            families=("narrative", "social"),
            skills=("drama-shots", "drama-story"),
            rules=(make_rule(),),
        )
        return replace(base, **changes)  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_check_rule(make_rule: Callable[..., Rule]) -> Callable[..., Rule]:
    """A rule of a craft default, or of the tier given, with the check and the id as keywords."""

    def make(
        rule_id: str = "SHT-011",
        check: str = "plan.uniform",
        tier: Tier = Tier.CRAFT,
        **changes: object,
    ) -> Rule:
        override = Override.WITH_REASON if tier in (Tier.CRAFT, Tier.TASTE) else Override.NEVER
        fields: dict[str, object] = {
            "id": rule_id,
            "tier": tier,
            "check": check,
            "override": override,
        }
        return make_rule(**{**fields, **changes})

    return make


@pytest.fixture
def registry_json() -> Callable[[], Registry]:
    """Decoded JSON of a small valid registry; a test edits the copy it gets."""

    def make() -> Registry:
        return {
            "families": ["narrative", "social"],
            "skills": ["drama-shots", "drama-story"],
            "rules": [
                {
                    "id": "SCR-002",
                    "tier": "craft_default",
                    "statement": "Beats keep to the pace of their family.",
                    "check": "reviewer",
                    "skill": "drama-story",
                    "override": "with_reason",
                    "applies_to": ["narrative"],
                    "modes": ["generated", "mixed"],
                    "binds": {"model": "seedance-2.5", "language": "en"},
                    "evidence": [
                        {
                            "kind": "measured",
                            "source": "prompt experiment",
                            "population": "Opus, 18 samples",
                            "n": 18,
                            "verified_on": None,
                            "note": "compliance, not quality",
                        }
                    ],
                },
                {
                    "id": "TIM-001",
                    "tier": "structural_invariant",
                    "statement": "A scene lasts exactly as long as its shots added together.",
                    "check": "budget.scene_sum",
                    "skill": "drama-shots",
                    "override": "never",
                    "evidence": [
                        {
                            "kind": "definition",
                            "source": "contracts/production-package/schema.json",
                            "population": "every package",
                            "n": None,
                            "verified_on": "2026-10-19",
                        }
                    ],
                },
            ],
        }

    return make


@pytest.fixture(scope="session")
def shipped_registry() -> RuleRegistry:
    return load_registry()


@pytest.fixture(scope="session")
def shipped_text() -> str:
    return DEFAULT_PATH.read_text(encoding="utf-8")


@pytest.fixture
def small_registry(registry_json: Callable[[], Registry]) -> RuleRegistry:
    return parse_registry(registry_json(), "the small registry")
