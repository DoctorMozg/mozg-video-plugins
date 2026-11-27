"""SHT-064: an insert that shows again the break its base shot shows with a strike."""

from __future__ import annotations

import pytest
from dramakit.check_run import Checker, CheckInputs
from dramakit.check_vocab import EVALUATORS
from dramakit.findings import FixKind, Issue, Severity
from dramakit.rules import RuleRegistry
from dramakit.vocab_insert_strike import insert_strike
from export_docs import Json, MakeSubject
from insert_docs import insert_of, with_inserts
from issue_docs import one, skipped

STRIKE = "He swings the boat hook into the lamp, and the glass bursts."
SHATTERS = "In slow motion the hook meets the lamp, and the glass shatters."


def judged(make_subject: MakeSubject, base: str, insert: str) -> list[Issue]:
    """The check on the example with the action of `s02` and an insert over it with its own."""
    edits: Json = {**with_inserts(insert_of("s02", 1, action=insert)), "shots[1].action": base}
    return insert_strike(make_subject(edits))


class TestARepeatedBreak:
    def test_the_insert_is_told_with_the_strike_and_the_break_of_its_base_shot(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, STRIKE, SHATTERS))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[2].action",
            "Insert 'i1' shows the break ('shatters') that its base shot 's02' already shows with "
            "a strike ('swings'), so the event plays twice.",
            "shots[2].action holds 'shatters', and the action of 's02' holds 'swings' and 'bursts'",
        )
        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "A repeated hit is a classic cut-in: set `at_s` on the moment of impact in the base "
            "shot and frame the insert close on the contact, or let the insert show what the base "
            "shot does not.",
        )

    def test_an_insert_of_the_break_alone_is_a_repeat_too(self, make_subject: MakeSubject) -> None:
        assert one(judged(make_subject, STRIKE, "The lamp bursts in a shower of sparks."))


class TestNoRepeat:
    def test_the_example_has_no_insert(self, make_subject: MakeSubject) -> None:
        assert insert_strike(make_subject()) == []

    @pytest.mark.parametrize(
        ("base", "insert"),
        [
            pytest.param(STRIKE, "His hand tightens on the hook.", id="the insert breaks nothing"),
            pytest.param(
                "The lamp bursts over the pier.", SHATTERS, id="the base shot strikes nothing"
            ),
            pytest.param(
                "He swings the boat hook over the side.",
                SHATTERS,
                id="the base shot breaks nothing",
            ),
        ],
    )
    def test_a_break_shown_once_is_no_finding(
        self, make_subject: MakeSubject, base: str, insert: str
    ) -> None:
        assert judged(make_subject, base, insert) == []

    def test_a_package_with_no_generated_shot_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: insert_strike(subject)) == "no shot of the package is generated"


class TestTheShippedRule:
    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["vocab.insert_strike"] is insert_strike

    def test_a_repeated_break_is_an_info_of_the_shots(
        self, make_subject: MakeSubject, shipped_registry: RuleRegistry
    ) -> None:
        edits: Json = {
            **with_inserts(insert_of("s02", 1, action=SHATTERS)),
            "shots[1].action": STRIKE,
        }
        subject = make_subject(edits)
        checker = Checker(shipped_registry, subject.catalog, EVALUATORS)

        run = checker.run(subject.package, CheckInputs(script=subject.script, groups={"vocab"}))

        assert [(each.rule, each.severity) for each in run.findings if each.rule == "SHT-064"] == [
            ("SHT-064", Severity.INFO)
        ]
