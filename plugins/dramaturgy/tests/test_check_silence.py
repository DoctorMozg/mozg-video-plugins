"""No scripted rule passes a package silently for want of a subject: it is skipped or it finds."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

import pytest
from bare_docs import BARE, SILENT_SCRIPT
from dramakit.check_registry import EVALUATORS
from dramakit.rules import Rule, RuleRegistry
from dramakit.subject import Subject, Unavailable
from package_docs import MakeDocument, MakeSourced, MakeSubject, judging, sourced_maker

Swept = dict[str, dict[str, "Run"]]


class Outcome(StrEnum):
    SKIPPED = "skipped"
    FOUND = "found"
    SILENT = "silent"


class Run(NamedTuple):
    outcome: Outcome
    reason: str


# A rule that passes an emptied package is one whose subject no package lacks, and says so here.
SILENT_BY_DESIGN = {
    "DLG-001": "counts the spoken words of the script, and none is a count the band judges",
    "CHR-026": "reads the style line of the brief, which no list of records empties",
    "DLG-012": "reads every line of the script for speech without a speaker",
    "PKG-005": "compares the provenance with the brief, and no list of records empties either",
    "PKG-007": "looks up the profiles the brief names, and every package has a brief",
    "SCR-001": "parses the script file, and every package has one",
    "SCR-002": "looks for notes and timings in the script file, and every package has one",
    "SCR-003": "reads the action lines of the script file, and every package has one",
    "SCR-004": "reads the action lines of the script file, and every package has one",
    "TIM-004": "compares the runtime of the brief with its family, and every brief has both",
}

# Both contract examples, each with every list of records emptied and a script nobody speaks in.
EXAMPLES = ("harbour", "kitchen")


@pytest.fixture
def make_sourced(
    make_subject: MakeSubject, make_document: MakeDocument, examples_dir: Path
) -> MakeSourced:
    return sourced_maker(make_subject, make_document, examples_dir)


@pytest.fixture
def scripted(shipped_registry: RuleRegistry) -> list[Rule]:
    return [rule for rule in shipped_registry.rules if rule.runnable]


@pytest.fixture
def swept(shipped_registry: RuleRegistry, scripted: list[Rule], make_sourced: MakeSourced) -> Swept:
    """What each scripted rule does on each emptied example: rule id, then example, then run."""
    reviewed = [rule.id for rule in shipped_registry.rules if not rule.runnable]
    subjects = {
        base: judging(make_sourced(BARE, base=base, script=SILENT_SCRIPT), *reviewed)
        for base in EXAMPLES
    }
    return {
        rule.id: {base: run_check(rule, subject) for base, subject in subjects.items()}
        for rule in scripted
    }


def run_check(rule: Rule, subject: Subject) -> Run:
    try:
        issues = EVALUATORS[rule.check](subject)
    except Unavailable as reason:
        return Run(Outcome.SKIPPED, str(reason))
    return Run(Outcome.FOUND if issues else Outcome.SILENT, "")


def rules_with(swept: Swept, outcome: Outcome) -> set[str]:
    return {
        rule for rule, runs in swept.items() if any(run.outcome is outcome for run in runs.values())
    }


class TestWhatIsSwept:
    def test_every_scripted_rule_has_a_check_to_run(self, scripted: list[Rule]) -> None:
        assert [rule.id for rule in scripted if rule.check not in EVALUATORS] == []

    def test_each_scripted_rule_runs_on_each_example(
        self, scripted: list[Rule], swept: Swept
    ) -> None:
        assert {rule: list(runs) for rule, runs in swept.items()} == {
            rule.id: list(EXAMPLES) for rule in scripted
        }


class TestAPackageWithoutItsSubject:
    def test_a_rule_that_passes_it_silently_is_named_with_its_reason(self, swept: Swept) -> None:
        silent = rules_with(swept, Outcome.SILENT)

        assert sorted(silent - SILENT_BY_DESIGN.keys()) == [], (
            "these rules pass an emptied package without judging it: raise Unavailable with the "
            "reason when their subject is absent, or name them in SILENT_BY_DESIGN"
        )

    def test_a_skip_says_what_the_package_lacks(self, swept: Swept) -> None:
        unexplained = [
            (rule, base)
            for rule, runs in swept.items()
            for base, run in runs.items()
            if run.outcome is Outcome.SKIPPED and len(run.reason.split()) < 3
        ]

        assert unexplained == []


class TestTheRulesNamedAsSilentByDesign:
    def test_each_is_a_scripted_rule(self, scripted: list[Rule]) -> None:
        assert sorted(SILENT_BY_DESIGN.keys() - {rule.id for rule in scripted}) == []

    def test_each_does_pass_an_emptied_example_silently(self, swept: Swept) -> None:
        stale = sorted(SILENT_BY_DESIGN.keys() - rules_with(swept, Outcome.SILENT))

        assert stale == [], "these rules skip or find on an emptied example now: drop them here"

    def test_each_gives_a_reason_of_a_few_words(self) -> None:
        assert sorted(rule for rule, why in SILENT_BY_DESIGN.items() if len(why.split()) < 5) == []
