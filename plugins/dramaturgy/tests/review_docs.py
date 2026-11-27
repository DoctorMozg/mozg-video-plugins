"""Setup the review command tests share: small registries of judged and scripted rules."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pytest
from dramakit.review_answer import Answer
from dramakit.rules import Override, Rule, RuleRegistry, Tier

MakeRule = Callable[..., Rule]

# The three rules the judge of a pass answers, in the order a pass lists them.
IDS = "SCR-009,SCR-029,SCR-033"
RULES = tuple(IDS.split(","))

# Text of the harbour example that a judge can quote, and the place it lies at: counted by
# position as the judge reads `view.json`, and named by the id of the beat as the tail stores it.
BEAT_AT = "script.beats[0].state_change"
BEAT = "script.beats[b1].state_change"
BEAT_QUOTE = f'{BEAT} is "an empty misty harbour becomes a working morning"; nobody acts in it'
# The first beat rewritten (an edit for `make_artifact`), so that BEAT_QUOTE no longer stands.
REWRITTEN = {BEAT_AT: "an empty misty harbour wakes before the town"}
SCRIPT_QUOTE = 'line 3 reads "Mist lies on flat water" and nobody acts'
FIX = "Open on the fisherman already coiling the rope, with the mist behind him."

FAMILIES = ("narrative", "social")
SKILLS = ("drama-script", "drama-shots", "drama-story")


def as_written(path: str) -> str:
    """A canonical form that changes nothing, for the tests that are not about ids."""
    return path


def judged(make_rule: MakeRule, rule_id: str, **changes: object) -> Rule:
    """A rule a reviewer judges: a craft default of drama-story unless `changes` say otherwise."""
    fields: dict[str, object] = {
        "id": rule_id,
        "tier": Tier.CRAFT,
        "check": "reviewer",
        "skill": "drama-story",
        "override": Override.WITH_REASON,
        "statement": f"Statement of {rule_id}.",
    }
    return make_rule(**{**fields, **changes})


def scripted(make_rule: MakeRule, rule_id: str, check: str, **changes: object) -> Rule:
    """A rule a script checks: a craft default that can be overridden, unless `changes` say not."""
    fields: dict[str, object] = {
        "id": rule_id,
        "tier": Tier.CRAFT,
        "check": check,
        "skill": "drama-script",
        "override": Override.WITH_REASON,
        "statement": f"Statement of {rule_id}.",
    }
    return make_rule(**{**fields, **changes})


def registry_of(*rules: Rule) -> RuleRegistry:
    return RuleRegistry(families=FAMILIES, skills=SKILLS, rules=rules)


@pytest.fixture
def review_registry(make_rule: MakeRule) -> RuleRegistry:
    """Judged rules of the three tiers a judge meets, one nobody may override, and two scripted."""
    return registry_of(
        judged(make_rule, "SCR-009", tier=Tier.REVIEWED),
        judged(make_rule, "SCR-029"),
        judged(make_rule, "SCR-031", tier=Tier.REVIEWED, override=Override.NEVER),
        judged(make_rule, "SCR-033", tier=Tier.TASTE),
        scripted(
            make_rule,
            "SHT-001",
            "budget.window",
            tier=Tier.STRUCTURAL,
            override=Override.NEVER,
            skill="drama-shots",
        ),
        scripted(make_rule, "TIM-009", "budget.script_length"),
    )


@pytest.fixture
def pass_registry(make_rule: MakeRule) -> RuleRegistry:
    """One judged rule for each pass of the review, and a scripted one the passes leave alone."""
    return registry_of(
        judged(make_rule, "DLG-009", skill="drama-script", evaluator="speakability"),
        judged(make_rule, "SCR-029", evaluator="general"),
        judged(make_rule, "SCR-033", tier=Tier.TASTE, evaluator="theme-tone"),
        judged(make_rule, "SHT-007", skill="drama-shots", evaluator="generator-linter"),
        judged(make_rule, "SHT-027", skill="drama-shots", evaluator="continuity"),
        scripted(make_rule, "TIM-009", "budget.script_length"),
        judged(make_rule, "TIM-010", skill="drama-shots", evaluator="pacing"),
    )


def good(**changes: object) -> dict[str, object]:
    """A finding of SCR-029 that the artifact of the harbour example backs; `changes` replace."""
    base: dict[str, object] = {
        "rule": "SCR-029",
        "severity": "warning",
        "message": "The first beat spends its opening on the place alone.",
        "quote": BEAT_QUOTE,
        "path": BEAT,
        "fix_kind": "creative",
        "suggested_fix": FIX,
        "refs": ["b1", "s01"],
    }
    return {**base, **changes}


def note(**changes: object) -> dict[str, object]:
    """A defect no rule names, backed by the same text; `changes` replace its members."""
    base: dict[str, object] = {
        "message": "The place is named twice.",
        "quote": BEAT_QUOTE,
        "path": BEAT,
    }
    return {**base, **changes}


def checked(rule: str, result: str = "holds") -> dict[str, str]:
    """The entry of `checked` a judge writes for a rule it went through."""
    return {"rule": rule, "result": result, "evidence": "read the beats of the package"}


def answer_of(
    findings: Sequence[object] = (), entries: Sequence[object] | None = None, **parts: object
) -> Answer:
    """An answer; unless `entries` say otherwise every rule of the pass holds. `parts` are the
    optional members: verdict, no_rule, rubric.
    """
    done: list[object] = list(entries) if entries is not None else [checked(rule) for rule in RULES]
    body: dict[str, object] = {"checked": done, "findings": list(findings), **parts}
    return Answer(done, list(findings), body)


def entries_of(items: Sequence[object]) -> list[dict[str, object]]:
    """The tail entries of a result, which a test reads member by member."""
    found = [item for item in items if isinstance(item, dict)]
    assert len(found) == len(items), "an item of the tail is no JSON object"
    return found
